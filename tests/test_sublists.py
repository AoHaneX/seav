"""The sub-lists of an item (acquis, réalisations, technologies, liens...): a CV chooses them one by one, nothing it did
not choose is ever printed, and a library that gains items never changes a CV (offscreen, no window)."""

from __future__ import annotations

import copy
import io
import zipfile

import pytest

from seav import checks, cv_manager, docx_export, engine, itemkinds, model, translations


@pytest.fixture
def docs(workspace):
    """(profile, cv) of the demo CV « web », both normalised, as the engine loads them."""
    documents = engine.load_documents("web")
    return model.normalise_profile(documents["profil"]), model.normalise_cv(documents["cv"])


def add(profile, kind, texts=None, **fields):
    return itemkinds.add(profile, kind, {**fields, **(texts or {})})


def ids_of(profile, identifier, field):
    return [row["id"] for row in itemkinds.describe(itemkinds.get(profile, identifier))[field]]


def html_of(profile, cv, layout):
    return engine.render_html("web", documents={"profil": profile, "cv": cv}, layout=layout)


def docx_text(profile, cv):
    context = model.resolve_composed(profile, cv, "ats")
    with zipfile.ZipFile(io.BytesIO(docx_export.build(context))) as package:
        return package.read("word/document.xml").decode("utf-8")


@pytest.fixture
def master(docs):
    """A formation of five acquis and two technologies, in the library; the CV chooses two acquis."""
    profile, cv = docs
    formation = add(
        profile,
        "formation",
        {
            "acquis": [f"Acquis numéro {n}" for n in range(1, 6)],
            "technologies": ["Technologie-Alpha", "Technologie-Omega"],
        },
        titre="Master informatique",
        organisme="Université Test",
    )
    acquis = ids_of(profile, formation.id, "acquis")
    cv["formations"].append(formation.id)
    cv["sous_formations"] = {formation.id: [acquis[3], acquis[0]]}
    return profile, model.normalise_cv(cv), formation.id, acquis


def test_a_formation_with_five_acquis_prints_the_two_the_cv_chose_in_its_order(master):
    profile, cv, identifier, _ = master
    model.validate(profile, {"web": cv})
    for layout in ("graphique", "ats"):
        formation = model.resolve_composed(profile, cv, layout)["formations"][-1]
        assert formation["acquis"] == ["Acquis numéro 4", "Acquis numéro 1"]
        assert formation["technologies"] == [] and formation["travaux"] == []  # chosen: nothing else of the item


def test_what_a_cv_did_not_choose_is_in_no_html_and_no_word_file(master):
    profile, cv, identifier, _ = master
    for layout in ("visuel", "ats"):
        html = html_of(profile, cv, layout)
        assert "Acquis numéro 4" in html and "Acquis numéro 1" in html
        for left_out in ("Acquis numéro 2", "Acquis numéro 3", "Acquis numéro 5", "Technologie-Omega"):
            assert left_out not in html, (layout, left_out)
    word = docx_text(profile, cv)
    assert "Acquis numéro 4" in word and "Acquis numéro 2" not in word and "Technologie-Omega" not in word


def test_a_library_that_gains_a_sub_item_never_changes_the_cv(master):
    profile, cv, identifier, acquis = master
    before = copy.deepcopy(cv)
    itemkinds.add(profile, "formation.acquis", {"texte": "Acquis tout neuf"}, parent=identifier)
    followed = model.propagate(profile, {"web": cv}, previous=None)["web"]
    assert followed == before
    assert "Acquis tout neuf" not in html_of(profile, followed, "ats")


def test_a_sub_item_that_leaves_the_library_leaves_the_cv_and_never_dangles(master):
    profile, cv, identifier, acquis = master
    itemkinds.remove(profile, acquis[0])
    followed = model.propagate(profile, {"web": cv})["web"]
    assert followed["sous_formations"] == {identifier: [acquis[3]]}
    model.validate(profile, {"web": followed})
    itemkinds.remove(profile, identifier)  # the formation itself
    followed = model.propagate(profile, {"web": followed})["web"]
    assert identifier not in followed["sous_formations"] and identifier not in followed["formations"]
    model.validate(profile, {"web": followed})


def test_a_dangling_sub_item_is_refused_with_its_place_in_the_sentence(master):
    profile, cv, identifier, _ = master
    cv["sous_formations"][identifier].append("sou-inconnu")
    with pytest.raises(model.ModelError, match="sou-inconnu"):
        model.validate(profile, {"web": cv})
    cv["sous_formations"] = {"for-nulle-part": []}
    with pytest.raises(model.ModelError, match="for-nulle-part"):
        model.validate(profile, {"web": cv})


def test_two_cvs_and_two_formats_choose_the_same_source_each_its_own_way(master):
    profile, cv, identifier, acquis = master
    other = copy.deepcopy(cv)
    other["id"] = "autre"
    other["sous_formations"] = {identifier: [acquis[1]]}
    other["formats"]["ats"]["formations"] = list(cv["formations"])  # the ATS page of the other CV has its own choice
    other["formats"]["ats"]["sous_formations"] = {identifier: [acquis[2], acquis[4]]}
    model.validate(profile, {"web": cv, "autre": other})
    texts = {
        (name, layout): model.resolve_composed(profile, one, layout)["formations"][-1]["acquis"]
        for name, one in (("web", cv), ("autre", other))
        for layout in ("graphique", "ats")
    }
    assert texts[("web", "graphique")] == texts[("web", "ats")] == ["Acquis numéro 4", "Acquis numéro 1"]
    assert texts[("autre", "graphique")] == ["Acquis numéro 2"]
    assert texts[("autre", "ats")] == ["Acquis numéro 3", "Acquis numéro 5"]


def test_a_format_can_have_its_own_sub_selection_and_go_back_to_the_shared_one(master):
    profile, cv, identifier, acquis = master
    model.make_separate(profile, cv, "formation", "ats")
    assert cv["formats"]["ats"]["sous_formations"] == cv["sous_formations"]
    cv["formats"]["ats"]["sous_formations"] = {identifier: [acquis[2]]}
    assert model.resolve_composed(profile, cv, "ats")["formations"][-1]["acquis"] == ["Acquis numéro 3"]
    assert model.resolve_composed(profile, cv, "graphique")["formations"][-1]["acquis"][0] == "Acquis numéro 4"
    model.make_shared(cv, "formation")
    assert "sous_formations" not in cv["formats"]["ats"]


def test_a_project_prints_its_chosen_realisations_technologies_and_links_only(docs):
    profile, cv = docs
    project = add(profile, "projet", nom="Moteur de recherche", type="Perso", description="Un moteur.")
    for kind, texts in (
        ("projet.realisations", ["Indexation", "Classement", "Interface"]),
        ("projet.technologies", ["Rust", "SQLite", "Tantivy"]),
        ("projet.resultats", ["10 000 requêtes par seconde"]),
    ):
        for text in texts:
            itemkinds.add(profile, kind, {"texte": text}, parent=project.id)
    for label, url in (("Code", "https://example.com/code"), ("Démo", "https://example.com/demo")):
        itemkinds.add(profile, "projet.liens", {"texte": label, "url": url}, parent=project.id)
    described = itemkinds.describe(itemkinds.get(profile, project.id))

    def pick(field, *positions):
        return [described[field][n]["id"] for n in positions]

    cv["projets"].append(project.id)
    cv["sous_projets"] = {
        project.id: [*pick("realisations", 2, 0), *pick("technologies", 1), *pick("liens", 1)],
    }
    cv = model.normalise_cv(cv)
    model.validate(profile, {"web": cv})
    printed = next(
        p for p in model.resolve_composed(profile, cv, "graphique")["projets"] if p["nom"] == "Moteur de recherche"
    )
    assert printed["realisations"] == ["Interface", "Indexation"]
    assert printed["stack"] == "SQLite"  # the technologies the CV chose take the place of the free text
    assert printed["resultats"] == [] and printed["liens"] == [{"label": "Démo", "url": "https://example.com/demo"}]
    html = html_of(profile, cv, "visuel")
    for left_out in ("Classement", "Rust", "Tantivy", "10 000 requêtes", "example.com/code"):
        assert left_out not in html
    assert "https://example.com/demo" in html and "Interface" in html
    assert "Classement" not in docx_text(profile, cv)


def test_a_project_without_technologies_keeps_printing_its_free_text(docs):
    profile, cv = docs
    printed = model.resolve_composed(profile, cv, "graphique")["projets"]
    assert printed and all(
        p["stack"] == profile["projets"][key]["stack"] for p, key in zip(printed, cv["projets"], strict=True)
    )


def test_an_experience_prints_the_realisations_and_technologies_the_cv_chose(docs):
    profile, cv = docs
    experience = profile["experiences"][0]
    for kind, text in (("experience.realisations", "Migration réussie"), ("experience.technologies", "Kubernetes")):
        itemkinds.add(profile, kind, {"texte": text}, parent=experience["id"])
    wanted = ids_of(profile, experience["id"], "realisations")
    cv["sous_experiences"] = {experience["id"]: wanted}
    cv = model.normalise_cv(cv)
    printed = model.resolve_composed(profile, cv, "ats")["experiences"][0]
    assert printed["realisations"] == ["Migration réussie"] and printed["technologies"] == []
    assert "Kubernetes" not in html_of(profile, cv, "ats") and "Migration réussie" in html_of(profile, cv, "ats")


def test_seven_missions_with_four_chosen_print_four(docs):
    profile, cv = docs
    experience = profile["experiences"][0]
    for n in range(7):
        itemkinds.add(profile, "mission", {"texte": f"Mission de test {n}"}, parent=experience["id"])
    seven = [key for key, text in experience["missions"].items() if text.startswith("Mission de test")]
    next(item for item in cv["experiences"] if item["id"] == experience["id"])["missions"] = [
        seven[5],
        seven[1],
        seven[0],
        seven[3],
    ]
    printed = model.resolve_composed(profile, cv, "ats")["experiences"][0]["missions"]
    assert printed == ["Mission de test 5", "Mission de test 1", "Mission de test 0", "Mission de test 3"]
    html = html_of(profile, cv, "ats")
    assert "Mission de test 2" not in html and "Mission de test 6" not in html


def test_the_leak_check_names_the_sub_items_the_cv_does_not_print(master):
    profile, cv, identifier, _ = master
    names = checks.hidden_items(profile, cv, "ats").items
    left_out = {text for item in names for text in item.texts}
    assert {"Acquis numéro 2", "Acquis numéro 3", "Acquis numéro 5"} <= left_out
    assert "Acquis numéro 4" not in left_out
    leaked = checks.find_leaks(checks.hidden_items(profile, cv, "ats"), "texte Acquis numéro 3 imprimé")
    assert leaked  # and a page that prints one of them is caught


def test_the_sub_items_survive_a_save_and_a_reload(workspace, master):
    profile, cv, identifier, acquis = master
    ws = model.load_workspace(workspace)
    ws.libraries["fr"]["formations"] = profile["formations"]
    ws.cvs["web"] = cv
    model.save_workspace(workspace, ws)
    again = engine.load_documents("web")
    assert ids_of(again["profil"], identifier, "acquis") == acquis
    assert again["cv"]["sous_formations"] == {identifier: [acquis[3], acquis[0]]}


def test_an_old_file_has_no_sub_list_and_is_written_back_without_one(docs):
    profile, cv = docs
    assert all(field not in item for item in profile["formations"] for field in model.SUBLISTS["formations"])
    assert "sous_formations" not in cv and "sous_projets" not in cv
    assert model.normalise_profile(profile) == profile and model.normalise_cv(cv) == cv


def test_a_bare_text_in_a_hand_edited_file_becomes_an_item_and_an_empty_list_is_dropped(docs):
    profile, _ = docs
    raw = copy.deepcopy(profile)
    raw["formations"][0]["acquis"] = ["Premier", "Second"]
    raw["formations"][0]["technologies"] = []
    shaped = model.normalise_profile(raw)
    assert [item["texte"] for item in shaped["formations"][0]["acquis"]] == ["Premier", "Second"]
    assert "technologies" not in shaped["formations"][0]
    assert all(item["id"] == "" for item in shaped["formations"][0]["acquis"])
    assert all(item["id"].startswith("sou-") for item in model.ensure_ids(shaped)["formations"][0]["acquis"])


def test_a_chosen_item_that_waits_for_a_confirmation_blocks_the_final_export_like_the_others(docs):
    from seav import suivi

    profile, cv = docs
    item = itemkinds.add(
        profile, "formation.acquis", {"texte": "Ajouté par un assistant"}, parent=profile["formations"][0]["id"]
    )
    suivi.put(profile, item.id, statut=suivi.PENDING, origine="assistant")
    cv["sous_formations"] = {profile["formations"][0]["id"]: [item.id]}
    assert any(row["id"] == item.id for row in suivi.pending_for_cv(profile, cv))


def test_tout_afficher_chooses_every_sub_item_in_library_order(master):
    profile, cv, identifier, acquis = master
    cv_manager.select_everything(profile, cv)
    assert cv["sous_formations"][identifier] == acquis + ids_of(profile, identifier, "technologies")
    assert "sous_projets" not in cv  # nothing to choose: nothing written


def test_a_copy_in_another_language_brings_the_sub_items_and_the_links(workspace):
    ws = model.load_workspace(workspace)
    libraries = {"fr": ws.libraries["fr"], "en": model.normalise_library({}, "en")}
    project_key = next(iter(libraries["fr"]["projets"]))
    itemkinds.add(libraries["fr"], "projet.technologies", {"texte": "Go"}, parent=project_key)
    itemkinds.add(
        libraries["fr"], "projet.liens", {"texte": "Code", "url": "https://example.com/x"}, parent=project_key
    )
    created = translations.create_version(libraries, ("fr", project_key), "en")
    copy_texts = [(name, item["texte"]) for name, item in model.sub_items(created.holder, "projets")]
    assert ("technologies", "Go") in copy_texts and ("liens", "Code") in copy_texts
    assert all(item["id"] != "" for _, item in model.sub_items(created.holder, "projets"))
