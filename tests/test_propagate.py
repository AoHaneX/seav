"""model.propagate: what a CV keeps, loses and gains when the profile is edited (pure)."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from seav import model
from seav.workspace import DEMO, ensure_workspace


@pytest.fixture
def loaded(tmp_path: Path):
    return model.load_model(ensure_workspace(tmp_path / "SeaV", DEMO))


def edited(loaded):
    """(deep copy of the profile to edit, the cvs, the profile as it was)."""
    return copy.deepcopy(loaded[0]), loaded[1], loaded[0]


@pytest.mark.parametrize("use_previous", [True, False])
def test_an_unchanged_profile_gives_equal_cvs_and_the_same_bytes(loaded, use_previous):
    profile, cvs = loaded

    result = model.propagate(profile, cvs, profile if use_previous else None)

    assert result == cvs
    assert {key: model.dumps(cv) for key, cv in result.items()} == {key: model.dumps(cv) for key, cv in cvs.items()}


def test_arguments_are_never_modified_and_the_result_shares_nothing(loaded):
    profile, cvs, before = edited(loaded)
    profile["formations"].pop(0)
    snapshot = copy.deepcopy((profile, cvs, before))

    result = model.propagate(profile, cvs, before)
    result["web"]["formations"].append("x")
    result["web"]["experiences"][0]["missions"].append("x")

    assert (profile, cvs, before) == snapshot


def test_a_removed_formation_language_and_experience_leave_every_cv(loaded):
    profile, cvs, before = edited(loaded)
    gone = {"for-2", "lan-3", "exp-2"}
    profile["formations"] = [item for item in profile["formations"] if item["id"] != "for-2"]
    profile["langues"] = [item for item in profile["langues"] if item["id"] != "lan-3"]
    profile["experiences"] = [item for item in profile["experiences"] if item["id"] != "exp-2"]

    result = model.propagate(profile, cvs, before)

    for cv in result.values():
        assert not gone & (set(cv["formations"]) | set(cv["langues"]) | {entry["id"] for entry in cv["experiences"]})
        assert cv["formations"] == ["for-1", "for-3"]
    model.validate(profile, result)


def test_removed_missions_groups_projects_and_listed_items_leave_every_selection(loaded):
    profile, cvs, before = edited(loaded)
    profile = model.ensure_ids(profile)
    profile["certifications"] = [model.blank_item("certifications", "cer-1")]
    cvs = copy.deepcopy(cvs)
    cvs["web"]["certifications"] = ["cer-1"]
    before = copy.deepcopy(profile)
    del profile["experiences"][0]["missions"]["tests"]
    del profile["competences"]["#2"]
    del profile["projets"]["quiz"]
    profile["certifications"] = []

    result = model.propagate(profile, cvs, before)

    for cv in result.values():
        assert "tests" not in cv["experiences"][0]["missions"]
        assert "#2" not in cv["competences"] and "quiz" not in cv["projets"]
    assert result["web"]["certifications"] == []
    assert "certifications" not in result["generaliste"]  # a CV without a list keeps showing "all"
    model.validate(profile, result)


def test_new_formations_languages_and_experiences_stay_hidden_in_every_cv(loaded):
    """V3 (ADR 0015): the profile never adds anything to a CV by itself, whatever the kind."""
    profile, cvs, before = edited(loaded)
    profile["formations"].append(model.blank_item("formations", "for-new"))
    profile["langues"].insert(0, model.blank_item("langues", "lan-new"))
    experience = model.blank_item("experiences", "exp-new")
    experience["missions"] = {"m1": "Une mission", "m2": "Une autre"}
    profile["experiences"].append(experience)

    result = model.propagate(profile, cvs, before)

    assert result == cvs  # nothing was gained, nothing was lost
    for cv in result.values():
        assert "for-new" not in cv["formations"] and "lan-new" not in cv["langues"]
        assert all(entry["id"] != "exp-new" for entry in cv["experiences"])
    model.validate(profile, result)


@pytest.mark.parametrize("use_previous", [True, False])
def test_the_new_item_rule_does_not_depend_on_previous_for_the_required_lists(loaded, use_previous):
    profile, cvs, before = edited(loaded)
    profile["formations"].append(model.blank_item("formations", "for-new"))

    result = model.propagate(profile, cvs, before if use_previous else None)

    assert all(cv["formations"] == ["for-1", "for-2", "for-3"] for cv in result.values())


def test_a_cv_keeps_its_own_order_when_the_profile_is_reordered(loaded):
    profile, cvs, before = edited(loaded)
    cvs = copy.deepcopy(cvs)
    cvs["web"]["langues"] = ["lan-2", "lan-1"]
    profile["langues"].reverse()
    profile["experiences"].reverse()

    result = model.propagate(profile, cvs, before)

    assert result["generaliste"]["langues"] == cvs["generaliste"]["langues"]
    assert result["generaliste"]["experiences"] == cvs["generaliste"]["experiences"]
    assert result["web"]["langues"] == ["lan-2", "lan-1"]


def test_a_new_item_is_not_appended_even_to_a_cv_that_shows_everything(loaded):
    profile, cvs, before = edited(loaded)
    cvs = copy.deepcopy(cvs)
    cvs["web"]["formations"] = ["for-1", "for-3"]  # for-2 is hidden on purpose
    profile["formations"].append(model.blank_item("formations", "for-new"))

    result = model.propagate(profile, cvs, before)

    assert result["web"]["formations"] == ["for-1", "for-3"]
    assert result["generaliste"]["formations"] == ["for-1", "for-2", "for-3"]


def test_new_optional_items_and_chips_do_not_show_up_in_a_cv_that_had_no_list(loaded):
    """A missing list means "everything": the list is written down first so that the new item stays hidden."""
    profile, cvs, before = edited(loaded)
    profile = model.ensure_ids(profile)
    before = copy.deepcopy(profile)
    group = next(iter(profile["competences"]))
    profile["competences"][group]["elements"].append({"id": "chip-new", "texte": "Nouveau"})
    profile["certifications"] = [model.blank_item("certifications", "cer-1")]
    assert "certifications" not in cvs["generaliste"]

    result = model.propagate(profile, cvs, before)

    assert result["generaliste"]["certifications"] == []
    old_chips = [chip["id"] for chip in before["competences"][group]["elements"]]
    assert result["generaliste"]["pastilles"][group] == old_chips
    assert "chip-new" not in result["generaliste"]["pastilles"][group]
    model.validate(profile, result)


def test_new_missions_groups_projects_and_listed_items_stay_hidden(loaded):
    profile, cvs, before = edited(loaded)
    cvs = copy.deepcopy(cvs)
    cvs["web"]["certifications"] = []
    profile["experiences"][0]["missions"]["nouvelle"] = "Une mission"
    profile["competences"]["#9"] = {"titre": "Neuf", "elements": []}
    profile["projets"]["neuf"] = {**model.PROJECT_SPEC, "nom": "Neuf"}
    profile["certifications"] = [model.blank_item("certifications", "cer-1")]

    result = model.propagate(profile, cvs, before)

    for cv in result.values():
        assert "nouvelle" not in cv["experiences"][0]["missions"]
        assert "#9" not in cv["competences"] and "neuf" not in cv["projets"]
    assert result["web"]["certifications"] == []
    assert result["generaliste"]["certifications"] == []  # no list meant "all": it is written down, new one hidden
    model.validate(profile, result)
