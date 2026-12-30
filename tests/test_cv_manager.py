"""The set of CVs (pure logic): names, ids, new / duplicated / moved / removed CVs, row texts, row order, novelty."""

from __future__ import annotations

import copy

import pytest

from seav import cv_manager, model


@pytest.fixture
def profile(workspace):
    return model.load_profile(workspace)


@pytest.fixture
def cvs(workspace):
    return {cv_id: model.load_cv(workspace, cv_id) for cv_id in model.cv_ids(workspace)}


def test_names_are_validated_in_french_and_compared_without_case_accents_or_spaces_noise():
    others = ["Généraliste", "Web"]
    assert cv_manager.name_problem("Backend", others) is None
    assert "nom" in cv_manager.name_problem("   ", others)
    assert "trop long" in cv_manager.name_problem("x" * 61, others)
    assert cv_manager.name_problem("x" * 60, others) is None
    assert "caractère" in cv_manager.name_problem("Web\x00", others)
    assert "déjà" in cv_manager.name_problem("  généraliste ", others)
    assert "déjà" in cv_manager.name_problem("WEB", others)
    assert cv_manager.name_problem("Web  Dev", others) is None  # inner spaces collapse; not a duplicate of "Web"
    assert cv_manager.clean_name("  Web   Dev ") == "Web Dev"


def test_an_id_is_a_valid_slug_that_collides_with_nothing():
    assert cv_manager.slug("Développeur web") == "developpeur-web"
    assert cv_manager.slug("  !!  ") == "cv"
    assert len(cv_manager.slug("a" * 200)) <= cv_manager.ID_STEM_LENGTH
    assert cv_manager.new_id("Développeur web", []) == "developpeur-web"
    assert cv_manager.new_id("Web", ["web"]) == "web-2"
    assert cv_manager.new_id("Web", ["web", "web-2", "web-3"]) == "web-4"
    for name in ("CON", "nul", "com1", "Aux", "???", "é", "a" * 200):  # Windows device names and odd names
        assert model.valid_cv_id(cv_manager.new_id(name, []))


def test_a_copy_name_never_repeats_a_name_and_stays_within_the_limit():
    assert cv_manager.copy_name("Web", ["Web"]) == "Web (copie)"
    assert cv_manager.copy_name("Web", ["Web", "web (copie)"]) == "Web (copie 2)"
    assert cv_manager.copy_name("Web", ["Web", "Web (copie)", "Web (copie 2)"]) == "Web (copie 3)"
    assert cv_manager.copy_name("Web (copie)", ["Web", "Web (copie)"]) == "Web (copie 2)"  # not "Web (copie) (copie)"
    assert cv_manager.copy_name("Web (copie 2)", ["Web", "Web (copie)", "Web (copie 2)"]) == "Web (copie 3)"
    long = cv_manager.copy_name("x" * 60, ["x" * 60])
    assert cv_manager.name_problem(long, ["x" * 60]) is None


def test_the_display_name_falls_back_to_the_id_of_an_old_file(cvs):
    assert cv_manager.names(cvs)["web"] == cvs["web"]["nom"] or cvs["web"]["nom"] == ""
    assert cv_manager.display_name({"id": "vieux", "nom": "  "}) == "vieux"
    assert list(cv_manager.names(cvs)) == list(cvs)


def test_a_blank_cv_selects_nothing_and_is_valid(profile):
    cv = cv_manager.blank_cv(profile, "cyber", "  Cyber  sécurité ", 5)

    assert (cv["id"], cv["nom"], cv["titre"], cv["ordre"]) == ("cyber", "Cyber sécurité", "Cyber sécurité", 5)
    assert cv["experiences"] == [] and cv["competences"] == [] and cv["projets"] == []
    assert cv["formations"] == [] and cv["langues"] == []
    assert all(cv[key] == [] for key in model.OPTIONAL_REFERENCES)  # a missing list would mean "everything"
    assert cv["accroche"] == "" and cv["max_pages"] == 1
    assert model.normalise_cv(cv) == cv
    model.validate(profile, {"cyber": cv})


def test_a_duplicate_copies_everything_under_another_id_and_name_without_sharing_state(cvs):
    source = cvs["web"]
    source["formats"]["ats"]["projets"] = list(source["projets"][:1])  # an override travels with the copy
    before = copy.deepcopy(source)

    cv = cv_manager.duplicate_cv(source, "web-2", "Web (copie)", 9)

    assert (cv["id"], cv["nom"], cv["ordre"]) == ("web-2", "Web (copie)", 9)
    assert {**cv, "id": "web", "nom": source["nom"], "ordre": source["ordre"]} == model.normalise_cv(source)
    cv["experiences"][0]["missions"].append("x")
    assert source == before


def test_inserting_places_the_cv_after_another_or_at_the_end_and_numbers_the_list(cvs):
    cv = cv_manager.blank_cv(
        {"experiences": [], "competences": {}, "projets": {}, "formations": [], "langues": []}, "z", "Z"
    )

    after = cv_manager.inserted(cvs, cv, "generaliste")
    last = cv_manager.inserted(cvs, cv)

    assert list(after) == ["generaliste", "z", "backend", "logiciel", "web"]
    assert list(last) == ["generaliste", "backend", "logiciel", "web", "z"]
    assert [item["ordre"] for item in after.values()] == [1, 2, 3, 4, 5]
    assert "z" not in cvs and [item["ordre"] for item in cvs.values()] != [1, 2, 3, 4, 5, 6]


def test_moving_stops_at_both_ends_and_renumbers(cvs):
    assert list(cv_manager.moved(cvs, "web", -1)) == ["generaliste", "backend", "web", "logiciel"]
    assert list(cv_manager.moved(cvs, "web", -10)) == ["web", "generaliste", "backend", "logiciel"]
    assert list(cv_manager.moved(cvs, "generaliste", 10)) == ["backend", "logiciel", "web", "generaliste"]
    assert list(cv_manager.moved(cvs, "generaliste", -1)) == list(cvs)
    assert [cv["ordre"] for cv in cv_manager.moved(cvs, "web", -1).values()] == [1, 2, 3, 4]


def test_removing_never_leaves_the_list_empty_and_does_not_touch_its_input(cvs):
    before = copy.deepcopy(cvs)

    assert list(cv_manager.removed(cvs, "backend")) == ["generaliste", "logiciel", "web"]
    assert cvs == before
    with pytest.raises(ValueError, match="au moins un CV"):
        cv_manager.removed({"web": cvs["web"]}, "web")


def test_the_rows_of_a_list_have_readable_texts_and_never_show_an_id(profile):
    shown = cv_manager.choices(profile)

    own_rows = {"pastilles", "liens", *model.SUBLIST_SELECTIONS.values()}  # chips, links, sub-items: their own rows
    assert set(shown) == set(model.FORMAT_SELECTIONS) - own_rows
    links = cv_manager.link_choices(profile)
    assert [identifier for identifier, _ in links] == [link["id"] for link in profile["liens"]]
    for key, rows in {**shown, "liens": links}.items():
        for identifier, text in rows:
            assert text and text != identifier, (key, identifier)
    assert [identifier for identifier, _ in shown["experiences"]] == [item["id"] for item in profile["experiences"]]
    assert cv_manager.mission_choices(profile, "exp-1")[0][0] == next(iter(profile["experiences"][0]["missions"]))
    assert cv_manager.mission_choices(profile, "inconnu") == []
    group = next(iter(profile["competences"]))
    assert [identifier for identifier, _ in cv_manager.chip_choices(profile, group)] == [
        chip["id"] for chip in profile["competences"][group]["elements"]
    ]
    assert cv_manager.chip_choices(profile, "inconnu") == []
    assert cv_manager.experience_title({"poste": "", "entreprise": ""}, 3) == "Expérience 3"
    assert cv_manager.experience_title({"poste": "Dev", "entreprise": "Acme"}, 1) == "Dev · Acme"
    assert cv_manager.experience_title({"poste": "x" * 200, "entreprise": ""}, 1).endswith("…")


def test_rows_show_the_shown_ids_first_then_the_hidden_ones_and_ignore_what_is_unknown():
    choices = [("a", "A"), ("b", "B"), ("c", "C"), ("d", "D")]

    assert cv_manager.ordered(choices, ["c", "a"]) == [
        ("c", "C", True),
        ("a", "A", True),
        ("b", "B", False),
        ("d", "D", False),
    ]
    assert cv_manager.ordered(choices, ["b", "b", "gone"]) == [
        ("b", "B", True),
        ("a", "A", False),
        ("c", "C", False),
        ("d", "D", False),
    ]
    assert cv_manager.ordered(choices, []) == [(i, t, False) for i, t in choices]
    assert cv_manager.ordered([], ["a"]) == []


def test_what_is_new_in_the_profile_is_found_by_comparing_with_the_baseline(profile):
    baseline = cv_manager.item_ids(profile)
    assert cv_manager.new_items(profile, baseline) == {}
    assert "missions:exp-1" in baseline and any(key.startswith("chips:") for key in baseline)

    changed = copy.deepcopy(profile)
    changed["formations"].append(model.blank_item("formations", "for-9"))
    changed["experiences"][0]["missions"]["neuve"] = "Une mission."
    group = next(iter(changed["competences"]))
    changed["competences"][group]["elements"].append({"id": "ele-nouveau0", "texte": "Rust"})
    changed["projets"]["beta"] = model.PROJECT_SPEC | {"nom": "Beta"}

    assert cv_manager.new_items(changed, baseline) == {
        "formations": {"for-9"},
        "missions:exp-1": {"neuve"},
        f"chips:{group}": {"ele-nouveau0"},
        "projets": {"beta"},
    }


def test_removing_renumbers_the_order_of_the_others(cvs):
    assert [cv["ordre"] for cv in cv_manager.removed(cvs, "backend").values()] == [1, 2, 3]  # no gap after the hole
    assert [cv["ordre"] for cv in cv_manager.removed(cvs, "generaliste").values()] == [1, 2, 3]


def test_a_name_may_hold_an_emoji_sequence_but_still_no_invisible_control_character():
    assert cv_manager.name_problem("👨\u200d👩\u200d👧 Famille", []) is None  # zero-width joiners glue the emoji
    assert "caractère" in cv_manager.name_problem("a\u200bb", [])  # a zero-width space is invisible: refused
    assert "caractère" in cv_manager.name_problem("a\u202eb", [])  # right-to-left override


# ------------------------------------------------------------------------------------- the library: kinds, groups


def test_a_cv_is_a_reference_unless_it_says_unique_and_is_an_assistants_only_when_it_says_so(cvs):
    web = cvs["web"]
    assert cv_manager.cv_type(web) == "reference" and not cv_manager.is_unique(web) and not cv_manager.is_assistant(web)
    assert cv_manager.cv_type({"type": "n'importe quoi"}) == "reference"
    unique = cv_manager.with_type(web, "unique")
    assert cv_manager.is_unique(unique) and "type" not in cv_manager.with_type(unique, "reference")
    assert cv_manager.is_unique(cv_manager.with_type(web, "unique")) and not cv_manager.is_unique(web)  # a copy
    with pytest.raises(ValueError, match="inconnu"):
        cv_manager.with_type(web, "brouillon")


def test_a_started_cv_gets_its_kind_its_date_and_the_assistant_mark_only_when_asked(cvs):
    plain = cv_manager.started(cvs["web"], now="2026-12-28T10:00:00")
    assert plain["cree"] == "2026-12-28T10:00:00" and "provenance" not in plain and "type" not in plain
    made = cv_manager.started(cvs["web"], kind="unique", assistant=True, now="2026-12-28T10:00:00")
    assert (made["type"], made["provenance"]) == ("unique", "assistant")
    assert (
        cv_manager.TYPE_NAMES["unique"] and cv_manager.BADGE_UNIQUE == "Unique" and cv_manager.BADGE_ASSISTANT == "IA"
    )


def test_a_duplicate_keeps_the_kind_but_is_neither_an_assistants_nor_dated(cvs):
    original = cv_manager.started(cvs["web"], kind="unique", assistant=True, now="2026-12-28T10:00:00")
    copy_of = cv_manager.duplicate_cv(original, "web-2", "Web 2")
    assert cv_manager.is_unique(copy_of) and "provenance" not in copy_of and "cree" not in copy_of
    assert original["provenance"] == "assistant"  # the original is untouched


def _order(cvs):
    return list(cvs)


def test_a_group_moves_together_and_stops_at_the_ends(cvs):
    ids = _order(cvs)
    assert _order(cv_manager.moved_group(cvs, [ids[1], ids[2]], -1)) == [ids[1], ids[2], ids[0], ids[3]]
    assert _order(cv_manager.moved_group(cvs, [ids[0], ids[1]], -1)) == ids  # already at the top
    assert _order(cv_manager.moved_group(cvs, [ids[0], ids[2]], 1)) == [ids[1], ids[0], ids[3], ids[2]]
    assert _order(cv_manager.moved_group(cvs, [ids[2], ids[3]], 5)) == ids  # already at the bottom
    assert [cv["ordre"] for cv in cv_manager.moved_group(cvs, [ids[3]], -2).values()] == [1, 2, 3, 4]


def test_a_group_dropped_before_a_cv_keeps_its_inner_order(cvs):
    a, b, c, d = _order(cvs)
    assert _order(cv_manager.moved_before(cvs, [d, b], a)) == [b, d, a, c]
    assert _order(cv_manager.moved_before(cvs, [a, b], None)) == [c, d, a, b]
    assert _order(cv_manager.moved_before(cvs, [a, b], b)) == [a, b, c, d]  # dropped on one of its own: no change
    assert [cv["ordre"] for cv in cv_manager.moved_before(cvs, [d], a).values()] == [1, 2, 3, 4]


def test_several_cvs_are_removed_at_once_and_the_others_are_renumbered(cvs):
    a, b, c, d = _order(cvs)
    rest = cv_manager.without(cvs, [b, d, "inconnu"])
    assert _order(rest) == [a, c] and [cv["ordre"] for cv in rest.values()] == [1, 2]
    assert _order(cvs) == [a, b, c, d]  # the argument is untouched


def _cv_with_chips(mapping, separate=None):
    cv = {"formats": {"graphique": {}, "ats": {}}, "pastilles": mapping}
    if separate is not None:
        cv["formats"]["ats"]["pastilles"] = separate
    return cv


def test_a_moved_chip_stays_where_it_was_shown_and_stays_out_where_it_was_hidden():
    shown = _cv_with_chips({"#1": ["c1", "c2"], "#2": ["d1"]})
    hidden = _cv_with_chips({"#1": ["c1"]})  # c2 hidden here; the target has no choice: "every chip"
    follows = {"formats": {"graphique": {}, "ats": {}}}  # chooses no chips at all: follows the profile
    own_ats = _cv_with_chips({"#1": ["c1", "c2"]}, separate={"#1": ["c2"], "#2": ["d1"]})
    cvs = {"shown": shown, "hidden": hidden, "follows": follows, "own_ats": own_ats}

    cv_manager.chip_moved(cvs, "c2", "#1", "#2", target_before=["d1", "d2"])

    assert shown["pastilles"] == {"#1": ["c1"], "#2": ["d1", "c2"]}
    assert hidden["pastilles"] == {"#1": ["c1"], "#2": ["d1", "d2"]}  # "every chip of #2" is frozen without c2
    assert "pastilles" not in follows
    assert own_ats["pastilles"] == {"#1": ["c1"]}  # (the graphic list: c2 shown, so "every chip" of #2 includes it)
    assert own_ats["formats"]["ats"]["pastilles"] == {"#1": [], "#2": ["d1", "c2"]}
