"""Per-format selections (E4): overrides under `formats.<format>.<kind>`, chip lists, resolution, propagation, removal."""

from __future__ import annotations

import copy

import pytest

from seav import checks, model, suivi


@pytest.fixture
def profile(workspace):
    return model.load_profile(workspace)


@pytest.fixture
def cv(workspace):
    return model.load_cv(workspace, "web")


def ids_of(items):
    return [item["id"] if "id" in item else item["nom"] for item in items]


# ---------------------------------------------------------------------------- reading and writing overrides


def test_a_format_without_override_uses_the_shared_list_and_one_with_it_uses_its_own(cv):
    assert model.selection(cv, "ats", "projets") == cv["projets"] == model.selection(cv, "graphique", "projets")
    assert model.selection(cv, "ats", "certifications") is None
    assert model.selection(cv, "ats", "certifications", "tout") == "tout"

    cv["formats"]["ats"]["projets"] = ["portfolio"]

    assert model.selection(cv, "ats", "projets") == ["portfolio"]
    assert model.selection(cv, "visuel", "projets") == cv["projets"]  # engine layout names work too


def test_making_a_section_separate_copies_the_shared_list_and_making_it_shared_drops_both_overrides(profile, cv):
    assert not model.is_separate(cv, "projets")

    model.make_separate(profile, cv, "projets")

    assert model.is_separate(cv, "projets") and cv["formats"]["ats"]["projets"] == cv["projets"]
    assert cv["formats"]["ats"]["projets"] is not cv["projets"]  # a copy: editing one never edits the other
    cv["formats"]["graphique"]["projets"] = ["meteo"]
    model.make_shared(cv, "projets")
    assert not model.is_separate(cv, "projets") and "projets" not in cv["formats"]["graphique"]


def test_a_section_with_several_selections_is_separate_for_all_of_them(profile, cv):
    model.make_separate(profile, cv, "competences")

    assert set(model.SECTION_SELECTIONS["competences"]) == {"competences", "pastilles"}
    assert cv["formats"]["ats"]["competences"] == cv["competences"] and cv["formats"]["ats"]["pastilles"] == {}
    model.make_shared(cv, "competences")
    assert "competences" not in cv["formats"]["ats"] and "pastilles" not in cv["formats"]["ats"]


def test_separate_optional_sections_start_from_everything_in_profile_order(profile, cv):
    profile["certifications"] = [model.blank_item("certifications", f"cer-{n}") | {"titre": f"C{n}"} for n in (1, 2)]

    model.make_separate(profile, cv, "certifications")

    assert cv["formats"]["ats"]["certifications"] == ["cer-1", "cer-2"] and "certifications" not in cv


def test_making_separate_twice_keeps_what_the_format_already_chose(profile, cv):
    cv["formats"]["ats"]["projets"] = ["meteo"]

    model.make_separate(profile, cv, "projets")

    assert cv["formats"]["ats"]["projets"] == ["meteo"]


# ----------------------------------------------------------------------------------------- normalising


def test_normalising_orders_the_keys_and_keeps_overrides_after_the_sections(profile, cv):
    cv["formats"]["ats"] = {"projets": ["meteo"], "rubriques": cv["formats"]["ats"]["rubriques"], "extra": 1}

    shown = model.normalise_cv(cv)

    assert list(shown["formats"]["ats"]) == ["rubriques", "projets", "extra"]
    assert model.normalise_cv(shown) == shown  # idempotent


def test_a_bare_key_means_an_empty_selection(cv):
    cv["pastilles"] = None
    cv["formats"]["ats"]["langues"] = None

    shown = model.normalise_cv(cv)

    assert shown["pastilles"] == {} and shown["formats"]["ats"]["langues"] == []


def test_an_existing_v2_cv_without_overrides_is_unchanged_by_normalising(workspace):
    for cv_id in model.cv_ids(workspace):
        cv = model.load_cv(workspace, cv_id)
        assert model.normalise_cv(cv) == cv
        assert not any(key in cv["formats"][layout] for layout in model.FORMATS for key in model.FORMAT_SELECTIONS)


# ------------------------------------------------------------------------------------------ validating


def problems(profile, cv):
    return model.check(profile, {"web": cv})


def test_an_unknown_id_in_a_format_override_is_reported_with_the_file_and_the_format(profile, cv):
    cv["formats"]["ats"]["projets"] = ["meteo", "fantome"]
    cv["formats"]["graphique"]["formations"] = ["for-404"]

    found = problems(profile, cv)

    assert any("cvs/web.yaml / format ats" in line and "« fantome »" in line for line in found)
    assert any("format graphique" in line and "« for-404 »" in line for line in found)


def test_a_duplicate_in_an_override_and_a_bad_type_are_reported(profile, cv):
    cv["formats"]["ats"]["langues"] = ["lan-1", "lan-1"]
    cv["formats"]["graphique"]["projets"] = "meteo"

    found = problems(profile, cv)

    assert any("format ats" in line and "en double" in line for line in found)
    assert any("format graphique" in line and "invalide" in line for line in found)


def test_override_experiences_and_missions_are_checked_against_the_profile(profile, cv):
    cv["formats"]["ats"]["experiences"] = [{"id": "exp-1", "missions": ["scripts", "inconnue"]}, {"id": "exp-9"}]

    found = problems(profile, cv)

    assert any("expérience exp-1" in line and "« inconnue »" in line for line in found)
    assert any("« exp-9 »" in line for line in found)


def test_chip_lists_are_checked_in_the_cv_and_in_the_overrides(profile, cv):
    cv["pastilles"] = {"#1": ["ele-1", "ele-5"], "#99": ["x"]}
    cv["formats"]["ats"]["pastilles"] = {"#1": ["zzz"]}

    found = problems(profile, cv)

    assert any("« ele-5 »" in line and "pastilles de #1" in line for line in found)
    assert any("« #99 »" in line for line in found)
    assert any("format ats" in line and "« zzz »" in line for line in found)
    cv["pastilles"] = {"#1": ["ele-2", "ele-1"]}
    cv["formats"]["ats"]["pastilles"] = {}
    assert problems(profile, cv) == []


def test_valid_overrides_are_accepted(profile, cv):
    model.make_separate(profile, cv, "projets")
    model.make_separate(profile, cv, "experiences")
    cv["formats"]["ats"]["projets"].reverse()

    assert problems(profile, cv) == []


# ------------------------------------------------------------------------------------------ resolving


def resolved(profile, cv, layout, key):
    return [item["nom"] for item in model.resolve_composed(profile, cv, layout)[key]]


def test_resolve_prints_each_format_from_its_own_list_when_it_has_one(profile, cv):
    cv["formats"]["ats"]["projets"] = ["meteo"]
    shared = [profile["projets"][i]["nom"] for i in cv["projets"]]

    assert resolved(profile, cv, "ats", "projets") == [profile["projets"]["meteo"]["nom"]]
    assert resolved(profile, cv, "visuel", "projets") == shared


def test_resolve_honours_an_ats_only_list_of_formations_languages_and_experience_missions(profile, cv):
    cv["formats"]["ats"]["formations"] = ["for-2"]
    cv["formats"]["ats"]["langues"] = ["lan-2", "lan-1"]
    cv["formats"]["ats"]["experiences"] = [{"id": "exp-1", "missions": ["tests"]}]

    ats = model.resolve_composed(profile, cv, "ats")
    graphic = model.resolve_composed(profile, cv, "visuel")

    assert [row["titre"] for row in ats["formations"]] == [profile["formations"][1]["titre"]]
    assert [row["nom"] for row in ats["langues"]] == ["Anglais", "Français"]
    assert len(ats["experiences"]) == 1 and len(ats["experiences"][0]["missions"]) == 1
    assert len(graphic["formations"]) == 3 and len(graphic["experiences"]) == 3


def test_resolve_prints_only_the_chosen_chips_in_their_order_and_all_when_a_group_has_no_list(profile, cv):
    every = [chip["texte"] for chip in profile["competences"]["#1"]["elements"]]
    cv["pastilles"] = {"#1": ["ele-3", "ele-1"]}

    groups = model.resolve_composed(profile, cv, "ats")["competences"]
    first = next(group for group in groups if group["titre"] == profile["competences"]["#1"]["titre"])
    other = next(group for group in groups if group["titre"] == profile["competences"]["#2"]["titre"])

    assert first["elements"] == [every[2], every[0]]
    assert len(other["elements"]) == len(profile["competences"]["#2"]["elements"])
    cv["formats"]["ats"]["pastilles"] = {"#1": ["ele-4"]}
    ats = model.resolve_composed(profile, cv, "ats")["competences"]
    assert next(g for g in ats if g["titre"] == first["titre"])["elements"] == [every[3]]
    graphic = model.resolve_composed(profile, cv, "visuel")["competences"]
    assert next(g for g in graphic if g["titre"] == first["titre"])["elements"] == [every[2], every[0]]


def test_resolve_with_optional_kinds_an_absent_list_shows_them_all_and_an_override_can_hide_some(profile, cv):
    profile["certifications"] = [model.blank_item("certifications", f"cer-{n}") | {"titre": f"C{n}"} for n in (1, 2)]

    assert [c["titre"] for c in model.resolve_composed(profile, cv, "ats")["certifications"]] == ["C1", "C2"]
    cv["formats"]["ats"]["certifications"] = ["cer-2"]
    assert [c["titre"] for c in model.resolve_composed(profile, cv, "ats")["certifications"]] == ["C2"]
    assert [c["titre"] for c in model.resolve_composed(profile, cv, "visuel")["certifications"]] == ["C1", "C2"]
    cv["formats"]["ats"]["certifications"] = []
    assert model.resolve_composed(profile, cv, "ats")["certifications"] == []


def _links(profile, *names):
    profile["liens"] = [
        model.blank_item("liens", f"lie-{name}") | {"label": name, "url": f"https://example.org/{name}"}
        for name in names
    ]


def printed_links(profile, cv, fmt):
    return [link["label"] for link in model.resolve_composed(profile, cv, fmt)["liens"]]


def test_a_cv_prints_every_link_until_it_lists_some_then_its_own_list_in_its_order_per_format(profile, cv):
    _links(profile, "a", "b", "c")
    assert printed_links(profile, cv, "ats") == ["a", "b", "c"] and "liens" not in cv

    cv["liens"] = ["lie-c", "lie-a"]
    cv["formats"]["ats"]["liens"] = ["lie-b"]
    assert printed_links(profile, cv, "visuel") == ["c", "a"] and printed_links(profile, cv, "ats") == ["b"]

    profile["liens"][2]["masquer_graphique"] = True  # the flag of the profile still wins in that format
    assert printed_links(profile, cv, "visuel") == ["a"]


def test_a_link_that_is_gone_is_skipped_not_an_error_but_a_double_or_a_bad_type_is_refused(profile, cv):
    _links(profile, "a")
    cv["liens"] = ["lie-a", "lie-deleted-in-another-language"]  # the links are common: another editor may delete one

    assert printed_links(profile, cv, "visuel") == ["a"]
    model.validate(profile, {"web": cv})
    cv["liens"] = ["lie-a", "lie-a"]
    with pytest.raises(model.ModelError, match="en double"):
        model.validate(profile, {"web": cv})
    cv["liens"] = "lie-a"
    with pytest.raises(model.ModelError, match="invalide"):
        model.validate(profile, {"web": cv})


def test_a_link_a_cv_does_not_list_is_a_hidden_item_for_the_checks_and_is_not_shown_for_the_follow_up(profile, cv):
    _links(profile, "alpha", "beta")
    cv["liens"] = ["lie-alpha"]

    hidden = [item.name for item in checks.hidden_items(profile, cv, "ats").items]
    assert any("beta" in name for name in hidden) and not any("alpha" in name for name in hidden)
    assert {"lie-alpha"} <= suivi.visible_ids(profile, cv) and "lie-beta" not in suivi.visible_ids(profile, cv)


def test_the_links_of_a_cv_are_a_separate_choice_like_the_other_lists(profile, cv):
    _links(profile, "a", "b")
    model.make_separate(profile, cv, "liens")

    assert cv["formats"]["ats"]["liens"] == ["lie-a", "lie-b"] and model.is_separate(cv, "liens")
    assert list(model.normalise_cv(cv)["formats"]["ats"]).index("liens") > 0  # (written after the sections)
    model.make_shared(cv, "liens")
    assert not model.is_separate(cv, "liens")


# ------------------------------------------------------------------------------------------ propagating


def test_propagate_purges_what_the_profile_lost_from_overrides_and_chip_lists(profile, cv):
    cv["pastilles"] = {"#1": ["ele-1", "ele-2"], "#2": ["ele-5"]}
    cv["formats"]["ats"].update(projets=["meteo", "portfolio"], pastilles={"#1": ["ele-3"]}, langues=["lan-3"])
    new = copy.deepcopy(profile)
    del new["projets"]["meteo"]
    del new["competences"]["#2"]
    new["competences"]["#1"]["elements"] = [c for c in new["competences"]["#1"]["elements"] if c["id"] != "ele-2"]
    new["langues"] = [row for row in new["langues"] if row["id"] != "lan-3"]

    followed = model.propagate(new, {"web": cv}, profile)["web"]

    assert followed["formats"]["ats"]["projets"] == ["portfolio"]
    assert followed["formats"]["ats"]["langues"] == []
    assert followed["pastilles"] == {"#1": ["ele-1"]}
    assert followed["formats"]["ats"]["pastilles"] == {"#1": ["ele-3"]}
    model.validate(new, {"web": followed})


def test_propagate_adds_no_new_formation_to_the_shared_or_the_override_list(profile, cv):
    cv["formats"]["ats"]["formations"] = ["for-1", "for-2", "for-3"]
    new = copy.deepcopy(profile)
    new["formations"].append(model.blank_item("formations", "for-9"))

    followed = model.propagate(new, {"web": cv}, profile)["web"]

    assert followed["formations"] == ["for-1", "for-2", "for-3"]
    assert followed["formats"]["ats"]["formations"] == ["for-1", "for-2", "for-3"]  # (ADR 0015: nothing is added)


def test_a_formation_hidden_in_one_format_only_stays_hidden_there(profile, cv):
    cv["formats"]["ats"]["formations"] = ["for-1", "for-3"]  # for-2 hidden in the ATS format only
    new = copy.deepcopy(profile)
    new["nom"] = "Autre"

    followed = model.propagate(new, {"web": cv}, profile)["web"]

    assert followed["formats"]["ats"]["formations"] == ["for-1", "for-3"] and "for-2" in followed["formations"]


def test_a_new_project_chip_and_mission_stay_hidden_everywhere(profile, cv):
    model.make_separate(profile, cv, "projets")
    cv["pastilles"] = {"#1": ["ele-1"]}
    new = copy.deepcopy(profile)
    new["projets"]["neuf"] = model.PROJECT_SPEC | {"nom": "Neuf"}
    new["competences"]["#1"]["elements"].append({"id": "ele-neuf", "texte": "Rust"})
    new["experiences"][0]["missions"]["neuve"] = "Une mission."

    followed = model.propagate(new, {"web": cv}, profile)["web"]

    assert "neuf" not in followed["projets"] and "neuf" not in followed["formats"]["ats"]["projets"]
    assert followed["pastilles"] == {"#1": ["ele-1"]}
    assert "neuve" not in followed["experiences"][0]["missions"]


def test_a_cv_without_overrides_gets_none_from_propagate(profile, cv):
    assert model.propagate(profile, {"web": cv}, profile)["web"] == cv


# -------------------------------------------------------------------------------------------- saving


def test_a_cv_with_overrides_survives_a_save_and_a_reload_unchanged(workspace, profile, cv):
    model.make_separate(profile, cv, "projets")
    cv["formats"]["ats"]["projets"].reverse()
    cv["pastilles"] = {"#1": ["ele-2"]}
    cvs = {cv_id: model.load_cv(workspace, cv_id) for cv_id in model.cv_ids(workspace)} | {"web": cv}

    model.save_model(workspace, profile, cvs)

    assert model.load_cv(workspace, "web") == model.normalise_cv(cv)
    before = (workspace / "cvs" / "web.yaml").read_bytes()
    model.save_model(workspace, *model.load_model(workspace))
    assert (workspace / "cvs" / "web.yaml").read_bytes() == before


def test_save_model_deletes_only_the_files_it_is_told_to_and_atomically(workspace, profile):
    cvs = {cv_id: model.load_cv(workspace, cv_id) for cv_id in model.cv_ids(workspace)}
    del cvs["web"]

    model.save_model(workspace, profile, cvs, removed=["web"])

    assert model.cv_ids(workspace) == ["generaliste", "backend", "logiciel"]


def test_save_model_without_removed_never_deletes_a_cv_file(workspace, profile):
    cvs = {cv_id: model.load_cv(workspace, cv_id) for cv_id in model.cv_ids(workspace)}
    del cvs["web"]

    model.save_model(workspace, profile, cvs)

    assert (workspace / "cvs" / "web.yaml").exists()


def test_a_cv_cannot_be_saved_and_removed_at_once_nor_removed_with_a_bad_id(workspace, profile):
    cvs = {cv_id: model.load_cv(workspace, cv_id) for cv_id in model.cv_ids(workspace)}

    with pytest.raises(model.ModelError, match="enregistré et supprimé"):
        model.save_model(workspace, profile, cvs, removed=["web"])
    with pytest.raises(model.ModelError):
        model.save_model(workspace, profile, cvs, removed=["../profil"])
    assert (workspace / "cvs" / "web.yaml").exists() and (workspace / "profil.yaml").exists()


def test_propagate_takes_a_deleted_link_out_of_the_lists_and_never_holds_a_new_one_back(profile, cv):
    _links(profile, "a", "b")
    cv["liens"], cv["formats"]["ats"]["liens"] = ["lie-a"], ["lie-b"]
    new = copy.deepcopy(profile)
    new["liens"] = [new["liens"][0], model.blank_item("liens", "lie-n") | {"label": "n"}]

    followed = model.propagate(new, {"web": cv}, profile)["web"]

    assert followed["liens"] == ["lie-a"] and followed["formats"]["ats"]["liens"] == []
    del cv["liens"], cv["formats"]["ats"]["liens"]  # no list = all of them, so the new link shows (not held back)
    followed = model.propagate(new, {"web": cv}, profile)["web"]
    assert "liens" not in followed and "liens" not in followed["formats"]["ats"]
    assert printed_links(new, followed, "ats") == ["a", "n"]


def test_a_library_document_without_links_does_not_empty_the_lists_of_links(profile, cv):
    cv["liens"] = ["lie-a"]
    library_only = {key: value for key, value in profile.items() if key != "liens"}

    assert model.propagate(library_only, {"web": cv}, None)["web"]["liens"] == ["lie-a"]
