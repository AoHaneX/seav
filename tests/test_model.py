"""The v2 data model: ids, normalisation, validation, files (round trip, newer formats) and resolve."""

from __future__ import annotations

import base64
import copy
import hashlib
import re
import shutil
from pathlib import Path

import pytest
import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from test_render_golden import GOLDEN

from seav import appearance_model, engine, model
from seav.workspace import DEMO, FONT, STYLES, TEMPLATES, ensure_workspace


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A seeded v2 workspace (the starter), not bound to the engine."""
    return ensure_workspace(tmp_path / "SeaV", DEMO)


@pytest.fixture
def loaded(root):
    return model.load_model(root)


def render_resolved(profile, cv, layout, theme):
    """What the engine will do with `resolve`: the same Jinja environment, fed with the resolved context."""
    font = base64.b64encode(FONT.read_bytes()).decode("ascii")
    font_face = (
        '@font-face{font-family:"Chakra Petch";font-style:normal;font-weight:700;'
        f'src:url("data:font/ttf;base64,{font}") format("truetype");}}'
    )
    context = model.resolve_composed(profile, cv, layout)
    assert not context["photo_id"]  # the starter files carry no picture: the page has none to print
    look = appearance_model.plan(cv.get("apparence"), layout)  # a graphic page with no look still has its clean header
    css = (STYLES / f"{layout}.css").read_text(encoding="utf-8")
    if set(context["sections"]) & set(model.EXTRA_SECTION_IDS):
        css += (STYLES / f"{layout}-rubriques.css").read_text(encoding="utf-8")
    if look.models_css:
        css += (STYLES / "visuel-modeles.css").read_text(encoding="utf-8")
    css = engine.scale_font_sizes(css, engine.read_text_scale(theme, layout)) + look.css
    env = Environment(
        loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]), undefined=StrictUndefined
    )
    return env.get_template(f"{layout}.html").render(
        **context,
        brouillon=True,
        font_face=font_face,
        theme=theme,
        css=css,
        body_extra=look.body_classes,
        photo=None,
        single_column=look.single_column,
    )


# ------------------------------------------------------------------------------------------------ ids


def test_new_id_has_the_kind_prefix_and_eight_hex_digits():
    for kind, prefix in model.ID_PREFIXES.items():
        assert re.fullmatch(rf"{prefix}-[0-9a-f]{{8}}", model.new_id(kind)), kind


def test_new_id_never_returns_an_existing_id(monkeypatch):
    answers = iter(["aaaaaaaa", "aaaaaaaa", "bbbbbbbb", "cccccccc"])
    monkeypatch.setattr(model.secrets, "token_hex", lambda size: next(answers))

    assert model.new_id("lien", {"lie-aaaaaaaa"}) == "lie-bbbbbbbb"
    assert model.new_id("lien", ["lie-aaaaaaaa", "lie-bbbbbbbb"]) == "lie-cccccccc"


def test_new_id_is_unique_over_many_draws():
    taken: set[str] = set()
    for _ in range(2000):
        taken.add(model.new_id("experience", taken))

    assert len(taken) == 2000


def test_new_id_rejects_an_unknown_kind():
    with pytest.raises(ValueError, match="inconnu"):
        model.new_id("n-importe-quoi")


def test_ensure_ids_only_fills_the_missing_ones_and_puts_the_id_first(loaded):
    profile, _ = loaded
    profile = copy.deepcopy(profile)
    profile["liens"].append({"label": "Blog", "url": "https://example.com/blog"})
    profile["certifications"] = [{"nom": "Une certification"}, {"id": "cer-1", "nom": "Autre"}]
    before = [item["id"] for item in profile["liens"][:2]]

    model.ensure_ids(profile)

    assert [item["id"] for item in profile["liens"][:2]] == before
    assert next(iter(profile["liens"][2])) == "id"
    assert re.fullmatch(r"lie-[0-9a-f]{8}", profile["liens"][2]["id"])
    assert profile["certifications"][1]["id"] == "cer-1"
    assert re.fullmatch(r"cer-[0-9a-f]{8}", profile["certifications"][0]["id"])


def test_ids_of_a_save_are_unique_per_kind(root, loaded):
    profile, cvs = loaded
    profile = copy.deepcopy(profile)
    profile["langues"] += [{"nom": "Italien", "niveau": "A1"} for _ in range(50)]

    saved, _ = model.save_model(root, profile, cvs)

    ids = [item["id"] for item in saved["langues"]]
    assert len(ids) == len(set(ids)) == 53


# ------------------------------------------------------------------------------------ normalisation


def test_normalise_fills_defaults_and_keeps_the_canonical_key_order():
    profile = model.normalise_profile({"nom": "Alex", "liens": [{"url": "https://x.example"}]})

    assert list(profile)[:3] == ["format_version", "nom", "localisation"]
    assert profile["format_version"] == model.FORMAT_VERSION
    for key in ("certifications", "centres_interet", "competences_transversales", "complements", "a_confirmer"):
        assert profile[key] == []
    assert profile["liens"][0] == {
        "id": "",
        "label": "",
        "url": "https://x.example",
        "masquer_ats": False,
        "masquer_graphique": False,
    }


def test_normalise_is_idempotent_and_does_not_modify_its_input(loaded):
    profile, cvs = loaded
    snapshot = copy.deepcopy(profile)

    once = model.normalise_profile(profile)

    assert profile == snapshot
    assert model.normalise_profile(once) == once
    assert model.normalise_cv(cvs["web"]) == cvs["web"]


def test_normalise_coerces_quoted_numbers_and_none_but_keeps_unknown_keys():
    cv = model.normalise_cv({"id": "x", "ordre": "3", "max_pages": " 2 ", "titre": None, "inconnu": {"a": [1]}})

    assert (cv["ordre"], cv["max_pages"], cv["titre"]) == (3, 2, "")
    assert cv["inconnu"] == {"a": [1]}
    assert list(cv)[-1] == "inconnu"
    profile = model.normalise_profile(
        {"telephone": 612345678, "reste": ["x"], "competences": {1: {"elements": "a\nb\n"}}}
    )
    assert profile["telephone"] == "612345678"
    assert profile["reste"] == ["x"]
    assert profile["competences"] == {
        "1": {"titre": "", "elements": [{"id": "", "texte": "a"}, {"id": "", "texte": "b"}]}
    }


def test_normalise_cv_always_has_both_formats_with_default_sections():
    cv = model.normalise_cv({"id": "x"})

    assert cv["formats"]["graphique"]["rubriques"] == list(model.DEFAULT_GRAPHIC_SECTIONS)
    assert cv["formats"]["ats"]["rubriques"] == list(model.DEFAULT_ATS_SECTIONS)


def test_per_format_overrides_added_later_survive_normalisation():
    cv = model.normalise_cv({"id": "x", "formats": {"ats": {"rubriques": ["profil"], "competences": ["a"]}, "pdf": {}}})

    assert cv["formats"]["ats"] == {"rubriques": ["profil"], "competences": ["a"]}
    assert cv["formats"]["pdf"] == {}


# ------------------------------------------------------------------------------------- validation


def check(loaded, edit):
    profile, cvs = copy.deepcopy(loaded[0]), copy.deepcopy(loaded[1])
    edit(profile, cvs)
    return model.check(model.normalise_profile(profile), {key: model.normalise_cv(cv) for key, cv in cvs.items()})


def test_the_starter_is_a_valid_model(loaded):
    assert model.check(*loaded) == []
    model.validate(*loaded)


def test_duplicate_ids_are_reported_with_the_file_and_the_kind(loaded):
    found = check(loaded, lambda p, c: p["langues"][1].update(id=p["langues"][0]["id"]))

    assert "profil.yaml : « langues » : l’identifiant « lan-1 » est utilisé deux fois." in found


def test_a_missing_id_is_reported(loaded):
    found = check(loaded, lambda p, c: p["formations"][2].update(id=""))

    assert "profil.yaml : « formations » n°3 n’a pas d’identifiant." in found


def test_the_same_id_may_exist_in_two_kinds(loaded):
    assert check(loaded, lambda p, c: p["liens"][0].update(id="lan-1")) == []


def test_a_cv_pointing_to_an_unknown_item_names_the_file_and_the_id(loaded):
    def edit(profile, cvs):
        cvs["web"]["projets"].append("fantome")
        cvs["web"]["langues"].append("lan-99")
        cvs["backend"]["experiences"][0]["missions"].append("nope")
        cvs["logiciel"]["experiences"].append({"id": "exp-9", "missions": []})
        cvs["generaliste"]["formations"][0] = "for-77"
        cvs["generaliste"]["competences"][0] = "#99"

    found = check(loaded, edit)

    assert "cvs/web.yaml : le projet « fantome » n’existe pas dans le profil." in found
    assert "cvs/web.yaml : la langue « lan-99 » n’existe pas dans le profil." in found
    assert "cvs/backend.yaml / expérience exp-1 : la mission « nope » n’existe pas dans le profil." in found
    assert "cvs/logiciel.yaml : l’expérience « exp-9 » n’existe pas dans le profil." in found
    assert "cvs/generaliste.yaml : la formation « for-77 » n’existe pas dans le profil." in found
    assert "cvs/generaliste.yaml : le groupe de compétences « #99 » n’existe pas dans le profil." in found


def test_duplicates_in_a_selection_are_refused(loaded):
    found = check(loaded, lambda p, c: c["web"]["projets"].append(c["web"]["projets"][0]))

    assert found == ["cvs/web.yaml : le projet en double ['bibliotheque']."]


def test_a_cv_is_checked_for_template_pages_sections_and_name(loaded):
    def edit(profile, cvs):
        cvs["web"]["template"] = "autre.html"
        cvs["web"]["max_pages"] = 9
        cvs["web"]["formats"]["ats"]["rubriques"] = ["profil", "profil", "magie"]
        cvs["backend"]["id"] = "autre"

    found = "\n".join(check(loaded, edit))

    assert "cvs/web.yaml : « template » doit être visuel.html ou ats.html." in found
    assert "cvs/web.yaml : le nombre de pages maximum est un entier de 1 à 5." in found
    assert "cvs/web.yaml / format ats : rubriques inconnues ['magie']." in found
    assert "cvs/web.yaml / format ats : rubriques dupliquées ['profil']." in found
    assert "cvs/backend.yaml : « id » ('autre') doit être le nom du fichier (backend)." in found


def test_a_cv_id_must_be_a_slug():
    profile = model.normalise_profile({})
    cv = model.normalise_cv({"id": "../evil"})

    assert "cvs/../evil.yaml : l’identifiant du CV" in "\n".join(model.check(profile, {"../evil": cv}))


def test_types_and_experience_fields_are_checked(loaded):
    def edit(profile, cvs):
        profile["experiences"][0]["affichage"] = "tableau"
        profile["experiences"][1]["missions"] = {"x": ["pas un texte"]}
        profile["projets"]["budget"]["masquer_ats"] = ["oups"]
        profile["nom"] = {"a": 1}
        profile["certifications"] = ["texte seul"]

    found = "\n".join(check(loaded, edit))

    assert "« affichage » doit être missions ou description" in found
    assert "le texte d’une mission n’est pas valide" in found
    assert "« projets » budget : « masquer_ats » n’a pas le bon format." in found
    assert "profil.yaml : « nom » n’a pas le bon format." in found
    assert "« certifications » n°1 n’est pas une fiche valide." in found


def test_validate_raises_a_model_error_listing_every_problem(loaded):
    profile, cvs = copy.deepcopy(loaded[0]), copy.deepcopy(loaded[1])
    cvs["web"]["projets"] = ["x", "y"]

    with pytest.raises(model.ModelError) as error:
        model.validate(profile, cvs)

    assert str(error.value).count("n’existe pas dans le profil") == 2


# ------------------------------------------------------------------------------------------ files


def test_load_model_returns_the_cvs_sorted_by_ordre_then_id(root):
    for cv_id, ordre in (("web", 1), ("backend", 1), ("generaliste", 7), ("logiciel", 0)):
        path = root / "cvs" / f"{cv_id}.yaml"
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        document["ordre"] = ordre
        path.write_text(yaml.safe_dump(document, allow_unicode=True), encoding="utf-8")

    expected = ["logiciel", "backend", "web", "generaliste"]
    assert model.cv_ids(root) == expected
    assert list(model.load_model(root)[1]) == expected


def test_the_starter_round_trips_to_the_same_bytes(root, loaded):
    before = {path: path.read_bytes() for path in [root / "profil.yaml", *sorted((root / "cvs").glob("*.yaml"))]}

    model.save_model(root, *loaded)
    model.save_model(root, *model.load_model(root))

    assert {path: path.read_bytes() for path in before} == before
    assert not list(root.rglob("*.tmp"))


def test_saved_files_are_utf8_with_lf_endings_and_no_anchors(root, loaded):
    profile = copy.deepcopy(loaded[0])
    shared = {"nom": "Alpha"}
    profile["certifications"] = [{"id": "cer-1", "a": shared, "b": shared}]

    model.save_model(root, profile, loaded[1])

    raw = (root / "profil.yaml").read_bytes()
    assert b"\r\n" not in raw and b"&id" not in raw and b"*id" not in raw
    assert raw.startswith(b"format_version: 3\n")
    raw.decode("utf-8")


def test_save_model_gives_ids_to_new_items_and_returns_the_saved_model(root, loaded):
    profile = copy.deepcopy(loaded[0])
    profile["langues"].append({"nom": "Italien", "niveau": "A1"})

    saved, _ = model.save_model(root, profile, loaded[1])

    assert re.fullmatch(r"lan-[0-9a-f]{8}", saved["langues"][-1]["id"])
    assert model.load_profile(root)["langues"][-1]["id"] == saved["langues"][-1]["id"]


def test_save_model_refuses_an_invalid_model_and_writes_nothing(root, loaded):
    profile, cvs = copy.deepcopy(loaded[0]), copy.deepcopy(loaded[1])
    profile["nom"] = "Changé"
    cvs["web"]["projets"].append("fantome")
    before = {path: path.read_bytes() for path in root.rglob("*.yaml")}

    with pytest.raises(model.ModelError, match="fantome"):
        model.save_model(root, profile, cvs)

    assert {path: path.read_bytes() for path in root.rglob("*.yaml")} == before


def test_a_crash_while_writing_leaves_the_previous_file_whole(root, loaded, monkeypatch):
    profile = copy.deepcopy(loaded[0])
    profile["nom"] = "Nouveau nom"
    before = (root / "profil.yaml").read_bytes()

    def failing_replace(source, destination):
        raise OSError("disque plein")

    monkeypatch.setattr(model.os, "replace", failing_replace)
    with pytest.raises(OSError, match="disque plein"):
        model.save_model(root, profile, loaded[1])

    assert (root / "profil.yaml").read_bytes() == before
    assert not list(root.rglob("*.tmp"))


def test_save_cv_and_save_profile_write_one_file_each(root, loaded):
    profile, cvs = loaded
    cv = copy.deepcopy(cvs["web"])
    cv["titre"] = "Nouveau titre"
    profile = copy.deepcopy(profile)
    profile["methode"] = "Autre méthode"

    model.save_cv(root, cv)
    model.save_profile(root, profile)

    assert model.load_cv(root, "web")["titre"] == "Nouveau titre"
    assert model.load_profile(root)["methode"] == "Autre méthode"
    assert model.load_cv(root, "backend") == cvs["backend"]


def test_load_cv_refuses_a_path_like_id(root):
    with pytest.raises(model.ModelError, match="Identifiant de CV invalide"):
        model.load_cv(root, "..\\profil")


def test_a_cv_file_whose_id_differs_from_its_name_is_refused(root):
    shutil.copy(root / "cvs" / "web.yaml", root / "cvs" / "copie.yaml")

    with pytest.raises(model.ModelError, match="doit être le nom du fichier"):
        model.load_model(root)


def test_a_missing_id_in_a_cv_file_is_filled_with_the_file_name(root):
    path = root / "cvs" / "web.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    del document["id"]
    path.write_text(yaml.safe_dump(document, allow_unicode=True), encoding="utf-8")

    assert model.load_cv(root, "web")["id"] == "web"


@pytest.mark.parametrize("name", ["profil.yaml", "cvs/web.yaml"])
def test_a_newer_format_is_refused_and_nothing_is_written(root, loaded, name):
    path = root / name
    text = path.read_text(encoding="utf-8").replace("format_version: 3", "format_version: 4", 1)
    path.write_text(text, encoding="utf-8")
    before = {item: item.read_bytes() for item in root.rglob("*.yaml")}

    with pytest.raises(model.FormatVersionError, match="plus récente.*n’a pas été modifié"):
        model.load_model(root)
    with pytest.raises(model.FormatVersionError):
        model.save_model(root, *loaded)

    assert {item: item.read_bytes() for item in root.rglob("*.yaml")} == before


def test_save_model_with_previous_writes_only_the_files_that_changed_but_refuses_on_any_newer_file(root, loaded):
    profile, cvs = copy.deepcopy(loaded[0]), copy.deepcopy(loaded[1])
    web = root / "cvs" / "web.yaml"
    web.write_bytes(b"# a note of the user\n" + web.read_bytes())  # not canonical: only an untouched file keeps it
    before = {path: path.read_bytes() for path in root.rglob("*.yaml")}
    profile["nom"] = "Alex MARTIN"

    model.save_model(root, profile, cvs, previous=loaded)

    after = {path: path.read_bytes() for path in root.rglob("*.yaml")}
    assert [path.name for path in after if after[path] != before[path]] == ["profil.yaml"]
    backend = root / "cvs" / "backend.yaml"
    backend.write_bytes(backend.read_bytes().replace(b"format_version: 3", b"format_version: 4"))
    profile["nom"] = "Autre"
    with pytest.raises(model.FormatVersionError):  # a newer file refuses the whole save, even an unchanged one
        model.save_model(root, profile, cvs, previous=(model.load_profile(root), cvs))
    assert model.load_profile(root)["nom"] == "Alex MARTIN"


@pytest.mark.parametrize("content", ["nom: Alex\n", "format_version: deux\n", "- une liste\n", "a: [\n", ""])
def test_a_file_without_a_usable_format_is_refused_in_french(root, content):
    (root / "profil.yaml").write_text(content, encoding="utf-8")

    with pytest.raises(model.ModelError, match="profil.yaml"):
        model.load_profile(root)


def test_an_old_format_number_is_refused(root):
    (root / "profil.yaml").write_text("format_version: 1\nnom: Alex\n", encoding="utf-8")

    with pytest.raises(model.ModelError, match="ancien format"):
        model.load_profile(root)


def test_a_missing_profile_is_reported_in_french(tmp_path):
    with pytest.raises(model.ModelError, match="profil.yaml est introuvable"):
        model.load_profile(tmp_path)


def test_unknown_keys_and_the_new_empty_lists_round_trip_untouched(root, loaded):
    profile = copy.deepcopy(loaded[0])
    profile["certifications"] = [
        {"id": "cer-1", "titre": "Certif", "organisme": "", "date": "", "url": "", "annee": 2024}
    ]
    profile["centres_interet"] = [{"id": "cen-1", "texte": "Escalade"}]
    profile["competences_transversales"] = [{"id": "tra-1", "texte": "Écoute"}]
    profile["complements"] = [{"id": "cpl-1", "titre": "Permis", "texte": "B"}]
    profile["cle_inconnue"] = {"x": [1, 2]}
    cvs = copy.deepcopy(loaded[1])
    cvs["web"]["cle_cv"] = "gardée"

    model.save_model(root, profile, cvs)
    again_profile, again_cvs = model.load_model(root)

    for key in ("certifications", "centres_interet", "competences_transversales", "complements", "cle_inconnue"):
        assert again_profile[key] == profile[key]
    assert again_cvs["web"]["cle_cv"] == "gardée"


# ---------------------------------------------------------------------------------------- resolve


def test_resolve_gives_the_templates_everything_for_one_layout(loaded):
    profile, cvs = loaded
    context = model.resolve_composed(profile, cvs["generaliste"], "visuel")

    assert context["nom"] == profile["nom"]
    assert context["titre"] == cvs["generaliste"]["titre"]
    assert context["sections"] == cvs["generaliste"]["formats"]["graphique"]["rubriques"]
    assert [item["poste"] for item in context["experiences"]][:2] == [
        "Assistant développeur Python",
        "Stagiaire développeur web",
    ]
    first = context["experiences"][0]
    assert first["affichage"] == "missions"
    assert len(first["missions"]) == 7
    assert first["missions"][0].startswith("Écriture de petits scripts")
    assert [group["titre"] for group in context["competences"]][:3] == [
        "Python et programmation",
        "Web et API",
        "Bases de données",
    ]
    assert [project["nom"] for project in context["projets"]][:2] == ["Suivi de budget", "Bibliothèque de quartier"]
    assert [item["nom"] for item in context["langues"]] == ["Français", "Anglais", "Espagnol"]


def test_resolve_follows_the_order_of_the_cv_selection(loaded):
    profile, cvs = copy.deepcopy(loaded[0]), copy.deepcopy(loaded[1])
    cv = cvs["web"]
    cv["experiences"][0]["missions"] = ["tests", "scripts"]
    cv["projets"] = ["quiz", "budget"]
    cv["experiences"] = list(reversed(cv["experiences"]))

    context = model.resolve_composed(profile, cv, "ats")

    assert [item["poste"] for item in context["experiences"]][-1] == "Assistant développeur Python"
    assert [m[:12] for m in context["experiences"][-1]["missions"]] == ["Ajout de tes", "Écriture de "]
    assert [project["nom"] for project in context["projets"]] == ["Quiz de culture générale", "Suivi de budget"]


def test_resolve_filters_links_and_projects_per_layout(loaded):
    profile, cvs = copy.deepcopy(loaded[0]), loaded[1]
    profile["liens"][1]["masquer_graphique"] = True

    visual = model.resolve_composed(profile, cvs["web"], "visuel")
    graphic = model.resolve_composed(profile, cvs["web"], "graphique")
    ats = model.resolve_composed(profile, cvs["web"], "ats")

    assert visual == graphic
    assert [link["label"] for link in visual["liens"]] == ["Portfolio"]
    assert [link["label"] for link in ats["liens"]] == ["LinkedIn"]
    portfolio = next(project for project in ats["projets"] if project["nom"] == "Mon portfolio")
    assert portfolio["visible"] is False
    assert next(p for p in visual["projets"] if p["nom"] == "Mon portfolio")["visible"] is True


def test_resolve_hides_empty_projects_and_formations(loaded):
    profile = copy.deepcopy(loaded[0])
    profile["projets"]["quiz"].update(nom="", type="", description="", stack="")
    profile["formations"][0].update(titre="", organisme="", periode="", detail="")

    context = model.resolve_composed(profile, loaded[1]["web"] | {"projets": ["quiz"]}, "visuel")

    assert [project["visible"] for project in context["projets"]] == [False]
    assert [item["visible"] for item in context["formations"]] == [False, True, True]


def test_resolve_does_not_modify_its_arguments_and_returns_independent_lists(loaded):
    profile, cvs = copy.deepcopy(loaded[0]), copy.deepcopy(loaded[1])
    snapshot = copy.deepcopy((profile, cvs))

    context = model.resolve_composed(profile, cvs["web"], "visuel")
    context["sections"].append("x")
    context["competences"][0]["elements"].append("y")

    assert (profile, cvs) == snapshot


def test_resolve_rejects_an_unknown_layout_and_a_dangling_reference(loaded):
    profile, cvs = copy.deepcopy(loaded[0]), copy.deepcopy(loaded[1])

    with pytest.raises(ValueError, match="Format inconnu"):
        model.resolve_composed(profile, cvs["web"], "pdf")
    cvs["web"]["langues"].append("lan-404")
    with pytest.raises(model.ModelError, match="lan-404"):
        model.resolve_composed(profile, cvs["web"], "ats")


def test_default_layout_follows_the_cv_template(loaded):
    assert model.default_layout(loaded[1]["generaliste"]) == "visuel"
    assert model.default_layout(loaded[1]["web"]) == "ats"


@pytest.mark.parametrize(("name", "layout"), list(GOLDEN))
def test_the_resolved_context_prints_the_exact_html_of_the_first_version(loaded, name, layout):
    profile, cvs = loaded
    theme = (DEMO / "styles" / "theme.css").read_text(encoding="utf-8")

    html = render_resolved(profile, cvs[name], layout, theme)

    assert hashlib.sha256(html.encode("utf-8")).hexdigest() == GOLDEN[(name, layout)]


# ---------------------------------------------------------------------- review of the first build


def read_all(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


def test_a_failed_save_part_way_puts_the_files_already_replaced_back(root, loaded, monkeypatch):
    """Deleting a group used by the CVs: the profile is written first and a CV write then fails."""
    profile, cvs = copy.deepcopy(loaded)
    del profile["competences"]["#2"]
    for cv in cvs.values():
        cv["competences"] = [key for key in cv["competences"] if key != "#2"]
    before = read_all(root)
    real_replace, calls = model.os.replace, []

    def replace(source, destination, *args, **kwargs):
        calls.append(destination)
        if len(calls) == 3:
            raise PermissionError("verrouillé")
        return real_replace(source, destination, *args, **kwargs)

    monkeypatch.setattr(model.os, "replace", replace)

    with pytest.raises(PermissionError):
        model.save_model(root, profile, cvs)

    monkeypatch.undo()
    assert read_all(root) == before  # no half-saved workspace, no temporary file left
    assert model.load_model(root) == loaded


def test_a_failed_save_removes_the_files_it_created(root, loaded, monkeypatch):
    profile, cvs = copy.deepcopy(loaded)
    cvs["nouveau"] = {**copy.deepcopy(cvs["web"]), "id": "nouveau", "ordre": 9}
    before = read_all(root)
    real_replace = model.os.replace

    def replace(source, destination, *args, **kwargs):
        if Path(destination).name == "nouveau.yaml":
            raise PermissionError("verrouillé")
        return real_replace(source, destination, *args, **kwargs)

    monkeypatch.setattr(model.os, "replace", replace)
    profile["nom"] = "Autre Nom"

    with pytest.raises(PermissionError):
        model.save_model(root, profile, cvs)

    monkeypatch.undo()
    assert read_all(root) == before


@pytest.mark.parametrize("bad", ["con", "nul", "com1", "lpt9", "a" * 65, "A", "a b", "../x", ""])
def test_a_cv_id_is_a_short_slug_and_never_a_windows_device_name(bad):
    assert not model.valid_cv_id(bad)


def test_valid_cv_ids():
    assert all(model.valid_cv_id(value) for value in ("web", "mon-cv-2", "a" * 64, "console", "com10"))


def test_a_stray_file_in_the_cvs_folder_is_named_in_the_error(root):
    shutil.copy2(root / "cvs" / "web.yaml", root / "cvs" / "web - Copie.yaml")

    with pytest.raises(model.ModelError, match=r"cvs/web - Copie\.yaml : le nom du fichier est invalide.*renommez-le"):
        model.load_model(root)


def test_a_yaml_syntax_error_is_explained_in_french_with_its_position(root):
    (root / "profil.yaml").write_text("format_version: 3\nnom: [pas fermé\n", encoding="utf-8")

    with pytest.raises(model.ModelError) as error:
        model.load_profile(root)

    assert "profil.yaml n’est pas un YAML valide (ligne" in str(error.value)
    assert "<byte string>" not in str(error.value) and "expected" not in str(error.value)


def test_a_bare_yaml_date_is_a_text_like_in_v1():
    profile = model.normalise_profile(
        {"formations": [{"id": "for-1", "periode": __import__("datetime").date(2025, 9, 1)}]}
    )

    assert profile["formations"][0]["periode"] == "2025-09-01"


# ------------------------------------------------------------------- E3: chips, new kinds, helpers


def with_new_kinds(profile):
    """A copy of the profile that holds one item of each new kind."""
    profile = copy.deepcopy(profile)
    profile["certifications"] = [
        {
            "id": "cer-1",
            "titre": "Certification A",
            "organisme": "Organisme A",
            "date": "2024",
            "url": "https://example.com/a",
        },
        {"id": "cer-2", "titre": "Certification B", "organisme": "", "date": "", "url": ""},
    ]
    profile["centres_interet"] = [{"id": "cen-1", "texte": "Escalade"}, {"id": "cen-2", "texte": "Photo"}]
    profile["competences_transversales"] = [{"id": "tra-1", "texte": "Écoute"}]
    profile["complements"] = [{"id": "cpl-1", "titre": "Permis", "texte": "B"}]
    return profile


def test_the_new_sections_are_known_with_their_labels_and_are_not_default():
    assert model.EXTRA_SECTION_IDS == ("certifications", "centres_interet", "competences_transversales", "complements")
    assert model.SECTION_IDS == (*model.BASE_SECTION_IDS, *model.EXTRA_SECTION_IDS)
    assert [model.SECTION_LABELS[section] for section in model.EXTRA_SECTION_IDS] == [
        "Certifications",
        "Centres d’intérêt",
        "Compétences transversales",
        "Informations complémentaires",
    ]
    assert not set(model.EXTRA_SECTION_IDS) & (set(model.DEFAULT_GRAPHIC_SECTIONS) | set(model.DEFAULT_ATS_SECTIONS))


def test_suggested_language_levels_cover_cefr_and_the_usual_words():
    assert model.LANGUAGE_LEVELS[:6] == ("A1", "A2", "B1", "B2", "C1", "C2")
    assert {"langue maternelle", "bilingue", "courant", "intermédiaire", "notions"} <= set(model.LANGUAGE_LEVELS)


def test_chips_are_normalised_to_id_and_text_and_unknown_chip_keys_are_kept():
    profile = model.normalise_profile(
        {"competences": {"a": {"elements": ["Python", None, 3, {"id": "ele-1", "texte": None, "note": "x"}]}}}
    )

    assert profile["competences"]["a"]["elements"] == [
        {"id": "", "texte": "Python"},
        {"id": "", "texte": "3"},
        {"id": "ele-1", "texte": "", "note": "x"},
    ]


def test_ensure_ids_gives_chips_ids_that_are_unique_in_the_whole_profile(loaded):
    profile = copy.deepcopy(loaded[0])
    profile["competences"]["#1"]["elements"].append({"id": "", "texte": "Nouveau"})
    profile["competences"]["#2"]["elements"].append({"id": "", "texte": "Autre"})

    model.ensure_ids(profile)

    chips = [chip["id"] for group in profile["competences"].values() for chip in group["elements"]]
    assert len(chips) == len(set(chips))
    assert re.fullmatch(r"ele-[0-9a-f]{8}", profile["competences"]["#1"]["elements"][-1]["id"])
    assert list(profile["competences"]["#1"]["elements"][-1]) == ["id", "texte"]
    assert profile["competences"]["#1"]["elements"][0]["id"] == "ele-1"  # existing ids never change


def test_a_chip_without_id_a_duplicate_chip_id_and_a_non_chip_are_reported(loaded):
    profile = copy.deepcopy(loaded[0])
    groups = profile["competences"]
    groups["#1"]["elements"][0]["id"] = ""
    groups["#2"]["elements"][0]["id"] = groups["#3"]["elements"][0]["id"]
    groups["#4"]["elements"][0] = "Texte nu"

    found = model.check(profile, loaded[1])

    assert any("un élément n’a pas d’identifiant" in line for line in found)
    assert any(f"« {groups['#3']['elements'][0]['id']} » est utilisé deux fois" in line for line in found)
    assert any("l’élément n°1 n’est pas valide" in line for line in found)


def test_new_kinds_get_ids_and_are_validated(loaded):
    profile = with_new_kinds(loaded[0])
    profile["certifications"][1]["id"] = ""
    profile["complements"][0]["texte"] = 5

    found = model.check(profile, loaded[1])

    assert any("« certifications » n°2 n’a pas d’identifiant" in line for line in found)
    assert any("« texte » n’a pas le bon format" in line for line in found)
    model.ensure_ids(profile)
    assert re.fullmatch(r"cer-[0-9a-f]{8}", profile["certifications"][1]["id"])


@pytest.mark.parametrize(
    ("url", "valid"),
    [
        ("", True),
        ("  ", True),
        ("https://example.com/x", True),
        (" HTTP://Example.com ", True),
        ("javascript:alert(1)", False),
        ("ftp://example.com", False),
        ("example.com", False),
        ("//example.com", False),
        ("mailto:a@b.c", False),
    ],
)
def test_url_rule_accepts_only_http_and_https(url, valid):
    assert (model.url_problem(url) is None) is valid


def test_a_certification_with_another_kind_of_address_is_refused_in_french(loaded):
    profile = with_new_kinds(loaded[0])
    profile["certifications"][0]["url"] = "javascript:alert(1)"

    found = model.check(profile, loaded[1])

    assert len(found) == 1 and "https:// ou http://" in found[0] and "cer-1" in found[0]


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "data:text/html,<b>x</b>",
        "file:///C:/Windows/win.ini",
        "vbscript:msgbox(1)",
        "C:\\dossier\\cv.pdf",
    ]
    + [" JavaScript:alert(1)", "java\tscript:alert(1)", "java\nscript:alert(1)"],
)
def test_links_projects_and_github_refuse_an_address_that_is_not_a_web_address(loaded, url):
    for edit, where in (
        (lambda p: p["liens"][0].update(url=url), "liens"),
        (lambda p: next(iter(p["projets"].values())).update(url=url), "projets"),
        (lambda p: p.update(github=url), "github"),
    ):
        profile = copy.deepcopy(loaded[0])
        edit(profile)
        found = model.check(profile, loaded[1])
        assert len(found) == 1 and where in found[0] and "seules les adresses web" in found[0], (where, found)


@pytest.mark.parametrize(
    "url", ["", "https://example.com/x", "HTTP://x.fr", "github.com/x", "www.site.fr/page", "/relatif"]
)
def test_old_addresses_without_a_scheme_stay_accepted_so_that_no_workspace_becomes_unreadable(loaded, url):
    profile = copy.deepcopy(loaded[0])
    profile["liens"][0]["url"] = url
    profile["github"] = url

    assert model.check(profile, loaded[1]) == []
    assert model.address_problem(url) is None


def test_resolve_never_prints_an_address_that_is_not_a_web_address(loaded):
    profile, cvs = copy.deepcopy(loaded[0]), loaded[1]
    profile["liens"][0].update(url="javascript:alert(1)", masquer_ats=False, masquer_graphique=False)
    profile["github"] = "file:///C:/Windows/win.ini"
    for project in profile["projets"].values():
        project["url"] = "data:text/html,x"

    for layout in ("visuel", "ats"):
        resolved = model.resolve_composed(profile, cvs["web"], layout)
        assert resolved["liens"][0]["url"] == "" and resolved["github"] == ""
        assert {project["url"] for project in resolved["projets"]} == {""}
        assert "javascript:" not in render_resolved(profile, cvs["web"], layout, "")


def test_a_cv_may_list_ids_of_the_new_kinds_and_an_unknown_one_is_refused(loaded):
    profile, cvs = with_new_kinds(loaded[0]), copy.deepcopy(loaded[1])
    cvs["web"]["certifications"] = ["cer-2", "cer-1"]
    cvs["web"]["centres_interet"] = None  # a bare `centres_interet:` in the file

    cvs = {key: model.normalise_cv(cv) for key, cv in cvs.items()}

    assert cvs["web"]["centres_interet"] == []
    assert "certifications" not in cvs["generaliste"]  # absent stays absent: it means "all of them"
    assert model.check(profile, cvs) == []
    cvs["web"]["complements"] = ["cpl-9"]
    cvs["web"]["competences_transversales"] = ["tra-1", "tra-1"]
    found = model.check(profile, cvs)
    assert any("l’information complémentaire « cpl-9 » n’existe pas dans le profil" in line for line in found)
    assert any("la compétence transversale en double" in line for line in found)


def test_a_cv_with_such_lists_round_trips_and_an_absent_list_is_not_written(root, loaded):
    profile, cvs = with_new_kinds(loaded[0]), copy.deepcopy(loaded[1])
    cvs["web"]["certifications"] = ["cer-2"]

    model.save_model(root, profile, cvs)
    again_profile, again_cvs = model.load_model(root)

    assert again_cvs["web"]["certifications"] == ["cer-2"]
    assert "certifications" not in again_cvs["generaliste"]
    assert "certifications" not in (root / "cvs" / "generaliste.yaml").read_text(encoding="utf-8")
    assert again_profile == model.normalise_profile(again_profile)


def test_resolve_shows_every_item_of_a_kind_unless_the_cv_lists_ids(loaded):
    profile, cvs = with_new_kinds(loaded[0]), copy.deepcopy(loaded[1])
    cv = cvs["web"]

    everything = model.resolve_composed(profile, cv, "ats")
    cv["certifications"] = ["cer-2"]
    cv["centres_interet"] = ["cen-2", "cen-1"]
    cv["complements"] = []
    chosen = model.resolve_composed(profile, cv, "ats")

    assert [item["titre"] for item in everything["certifications"]] == ["Certification A", "Certification B"]
    assert everything["certifications"][0] == {
        "titre": "Certification A",
        "organisme": "Organisme A",
        "date": "2024",
        "url": "https://example.com/a",
        "competences": [],
    }
    assert everything["centres_interet"] == ["Escalade", "Photo"]
    assert everything["competences_transversales"] == ["Écoute"]
    assert everything["complements"] == [{"titre": "Permis", "texte": "B"}]
    assert [item["titre"] for item in chosen["certifications"]] == ["Certification B"]
    assert chosen["centres_interet"] == ["Photo", "Escalade"]  # the CV's order
    assert chosen["complements"] == []
    assert chosen["competences_transversales"] == ["Écoute"]


def test_resolve_leaves_out_empty_items_and_never_gives_a_link_that_is_not_http(loaded):
    profile = with_new_kinds(loaded[0])
    profile["certifications"].append({"id": "cer-3", "titre": "", "organisme": "", "date": "", "url": "https://x.y"})
    profile["certifications"][0]["url"] = "javascript:alert(1)"  # never validated here: resolve is defensive
    profile["centres_interet"].append({"id": "cen-3", "texte": "  "})
    profile["complements"].append({"id": "cpl-2", "titre": "", "texte": ""})

    context = model.resolve_composed(profile, loaded[1]["web"], "visuel")

    assert [item["titre"] for item in context["certifications"]] == ["Certification A", "Certification B"]
    assert context["certifications"][0]["url"] == ""
    assert context["centres_interet"] == ["Escalade", "Photo"]
    assert len(context["complements"]) == 1


def test_resolve_gives_skill_elements_as_plain_texts(loaded):
    context = model.resolve_composed(*loaded[:1], loaded[1]["generaliste"], "ats")

    assert all(isinstance(text, str) for group in context["competences"] for text in group["elements"])
    assert context["competences"][0]["elements"][:2] == ["Python", "programmation orientée objet"]


def test_used_ids_lists_every_kind_of_id_of_a_profile(loaded):
    profile = with_new_kinds(loaded[0])

    used = model.used_ids(profile)

    assert set(used) == set(model.ID_PREFIXES)
    assert {"exp-1", "exp-2", "exp-3"} == used["experience"]
    assert {"scripts", "tests"} <= used["mission"]
    assert {"#1", "#8"} <= used["competence"] and {"budget", "quiz"} <= used["projet"]
    assert {"ele-1", "ele-2"} <= used["element"]
    assert used["certification"] == {"cer-1", "cer-2"} and used["interet"] == {"cen-1", "cen-2"}
    assert used["transversale"] == {"tra-1"} and used["complement"] == {"cpl-1"}
    assert used["lien"] == {"lie-1", "lie-2"}


def test_new_id_with_the_ids_in_use_and_the_deleted_ones_never_repeats(loaded, monkeypatch):
    reserved = {"ele-aaaaaaaa"}  # an id the editor deleted since the last save
    answers = iter(["aaaaaaaa", "bbbbbbbb"])
    monkeypatch.setattr(model.secrets, "token_hex", lambda size: next(answers))

    identifier = model.new_id("element", model.used_ids(loaded[0])["element"] | reserved)

    assert identifier == "ele-bbbbbbbb"


def test_blank_item_has_the_defaults_of_its_shape_with_the_id_first():
    assert model.blank_item("certifications", "cer-1") == {
        "id": "cer-1",
        "titre": "",
        "organisme": "",
        "date": "",
        "url": "",
    }
    experience = model.blank_item("experiences", "exp-9")
    assert list(experience)[:3] == ["id", "poste", "entreprise"]
    assert experience["affichage"] == "missions" and experience["missions"] == {}
    experience["missions"]["x"] = "y"
    assert model.blank_item("experiences", "exp-10")["missions"] == {}  # never a shared default
    assert model.normalise_profile({"liens": [model.blank_item("liens", "lie-9")]})["liens"][0]["masquer_ats"] is False


# ------------------------------------------------------------------------------------- type, provenance, date (the library of CVs)


def test_the_library_keys_of_a_cv_are_optional_and_a_cv_of_before_stays_as_it_was(loaded):
    assert all(not {"type", "provenance", "cree"} & set(cv) for cv in loaded[1].values())
    assert "type" not in model.normalise_cv({"id": "x", "type": "reference"})  # the default is written as nothing
    kept = model.normalise_cv({"id": "x", "type": "unique", "provenance": "assistant", "cree": "2026-12-28T10:00:00"})
    assert (kept["type"], kept["provenance"], kept["cree"]) == ("unique", "assistant", "2026-12-28T10:00:00")
    assert model.normalise_cv(kept) == kept
    assert check(loaded, lambda p, c: c["web"].update(type="unique", provenance="assistant", cree="2026-12-28")) == []


def test_a_wrong_type_provenance_or_date_is_reported_in_french(loaded):
    for key, value in (("type", "brouillon"), ("provenance", "robot"), ("cree", "hier")):
        found = check(loaded, lambda p, c: c["web"].update({key: value}))  # noqa: B023 - run at once
        assert any(f"« {key} »" in line for line in found), key


def test_the_library_keys_survive_a_save_and_a_load(workspace):
    cv = model.load_cv(workspace, "web") | {"type": "unique", "provenance": "assistant", "cree": "2026-12-28T10:00:00"}
    model.save_cv(workspace, cv)
    again = model.load_cv(workspace, "web")
    assert (again["type"], again["provenance"], again["cree"]) == ("unique", "assistant", "2026-12-28T10:00:00")
    model.save_cv(workspace, again | {"type": "reference"})
    assert "type" not in model.load_cv(workspace, "web")
