"""What the library of CVs shows and in which order (pure): search, filters, sorts, ranges, the tooltip of a mark."""

from __future__ import annotations

import pytest

from seav import checks, cv_library, cv_manager, model
from seav.cv_library import Filters

NOW = "2026-12-28T10:00:00"


def make(cv_id, name, title="", *, kind="reference", assistant=False, template="visuel.html", language="fr"):
    cv = model.normalise_cv({"id": cv_id, "nom": name, "titre": title, "template": template, "langue": language})
    return cv_manager.started(cv, kind=kind, assistant=assistant, now=NOW)


@pytest.fixture
def cvs():
    return {
        "a": make("a", "Généraliste", "Développeur Python"),
        "b": make("b", "Offre Acme", "Ingénieur logiciel", kind="unique", assistant=True),
        "c": make("c", "Backend", "Développeur Backend", template="ats.html"),
        "d": make("d", "Offre Beta", "Data engineer", kind="unique", language="en"),
    }


def shown(cvs, filters=Filters(), sort=cv_library.SORT_MANUAL, **maps):  # noqa: B008
    return cv_library.visible_ids(cvs, filters, sort, **maps)


def test_without_filters_the_library_is_the_manual_order(cvs):
    assert shown(cvs) == ["a", "b", "c", "d"] and not Filters().active


def test_the_search_ignores_case_accents_and_word_order_and_looks_at_name_and_title(cvs):
    assert shown(cvs, Filters(text="INGENIEUR")) == ["b"]
    assert shown(cvs, Filters(text="python developpeur")) == ["a"]
    assert shown(cvs, Filters(text="offre")) == ["b", "d"]
    assert shown(cvs, Filters(text="  ")) == ["a", "b", "c", "d"] and not Filters(text="  ").active
    assert shown(cvs, Filters(text="zzz")) == []


def test_each_filter_keeps_what_matches_and_the_filters_add_up(cvs):
    assert shown(cvs, Filters(kind="unique")) == ["b", "d"]
    assert shown(cvs, Filters(kind="reference")) == ["a", "c"]
    assert shown(cvs, Filters(origin=cv_library.ORIGIN_ASSISTANT)) == ["b"]
    assert shown(cvs, Filters(origin=cv_library.ORIGIN_MANUAL)) == ["a", "c", "d"]
    assert shown(cvs, Filters(language="en")) == ["d"]
    assert shown(cvs, Filters(layout="ats")) == ["c"]
    assert shown(cvs, Filters(kind="unique", language="fr")) == ["b"]
    quality = {"a": "ok", "b": "bloquant", "c": "a_verifier", "d": ""}
    assert shown(cvs, Filters(quality="bloquant"), quality=quality) == ["b"]
    assert shown(cvs, Filters(quality="ok"), quality=quality) == ["a"]  # not checked yet: matches no state
    assert shown(cvs, Filters(kind="unique").but(kind="")) == ["a", "b", "c", "d"]


def test_the_sorts_are_stable_and_the_manual_order_breaks_the_ties(cvs):
    assert shown(cvs, sort=cv_library.SORT_NAME) == ["c", "a", "b", "d"]
    created = {"a": 100.0, "b": 300.0, "c": 300.0, "d": 200.0}
    assert shown(cvs, sort=cv_library.SORT_CREATED, created=created) == ["b", "c", "d", "a"]
    modified = {"a": 5.0, "d": 9.0}
    assert shown(cvs, sort=cv_library.SORT_MODIFIED, modified=modified) == ["d", "a", "b", "c"]
    quality = {"a": "ok", "b": "a_verifier", "c": "bloquant", "d": "ok"}
    assert shown(cvs, sort=cv_library.SORT_QUALITY, quality=quality) == ["c", "b", "a", "d"]
    assert shown(cvs, Filters(kind="unique"), cv_library.SORT_NAME) == ["b", "d"]
    assert list(cvs) == ["a", "b", "c", "d"]  # a sort never touches the manual order


def test_the_manual_order_can_only_be_changed_when_what_is_shown_is_the_manual_order():
    assert cv_library.can_reorder(Filters(), cv_library.SORT_MANUAL)
    assert not cv_library.can_reorder(Filters(kind="unique"), cv_library.SORT_MANUAL)
    assert not cv_library.can_reorder(Filters(text="x"), cv_library.SORT_MANUAL)
    assert not cv_library.can_reorder(Filters(), cv_library.SORT_NAME)


def test_a_shift_click_selects_the_range_in_the_order_shown_whichever_way_it_goes():
    order = ["a", "b", "c", "d", "e"]
    assert cv_library.span(order, "b", "d") == ["b", "c", "d"]
    assert cv_library.span(order, "d", "b") == ["b", "c", "d"]
    assert cv_library.span(order, "c", "c") == ["c"]
    assert cv_library.span(order, "zzz", "c") == ["c"] and cv_library.span(order, "a", "zzz") == []


def test_a_cv_says_its_worst_problem_and_the_tooltip_lists_them():
    assert cv_library.quality_state(None) == ""
    assert cv_library.quality_state({}) == "ok"
    assert cv_library.quality_state({checks.A_VERIFIER: 2}) == "a_verifier"
    assert cv_library.quality_state({checks.A_VERIFIER: 2, checks.BLOQUANT: 1}) == "bloquant"
    assert cv_library.problems_text([]) == "Aucun problème détecté."
    assert cv_library.problems_text(["Un", "Deux"]) == "• Un\n• Deux"
    text = cv_library.problems_text([f"P{i}" for i in range(9)], limit=6)
    assert text.splitlines()[-1] == "… et 3 autres" and len(text.splitlines()) == 7
    assert cv_library.problems_text(["a", "b"], limit=1).endswith("… et 1 autre")


def test_the_creation_date_is_the_cvs_own_or_unknown():
    assert cv_library.created_time({"cree": NOW}) == pytest.approx(
        pytest.importorskip("datetime").datetime.fromisoformat(NOW).timestamp()
    )
    assert cv_library.created_time({}) is None and cv_library.created_time({"cree": "hier"}) is None


def test_a_modification_is_told_in_french_from_now_to_the_date():
    now = 1_800_000_000.0
    told = [cv_library.ago(now - seconds, now) for seconds in (5, 300, 7200, 90_000, 4 * 86_400)]
    assert told == ["à l’instant", "il y a 5 min", "il y a 2 h", "hier", "il y a 4 jours"]
    assert cv_library.ago(now - 90 * 86_400, now).startswith("le ")
