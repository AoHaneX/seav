"""The search for a density (ADR 0021, 0022) on prints that are made up: the state machine of `optimize.LayoutSearch`
(fill aimed at, eighth rungs, the ceiling of the text, the page count `auto` chooses) without printing anything."""

from __future__ import annotations

import math

import pytest

from seav import density, fill, model, optimize, typography
from seav.optimize import LayoutSearch, Reading


@pytest.fixture
def cv(workspace):
    _profile, cvs = model.load_model(workspace)
    return model.normalise_cv(cvs["web"]), model.load_model(workspace)[0]


def made_up_print(content, per_rung):
    """A print whose content takes `content` sheets at rung 0 and `per_rung` more sheets per rung."""

    def evaluate(self, rung, then):
        total = content + per_rung * (rung or 0)
        pages = max(1, math.ceil(total - 1e-9))
        ratio = max(0.0, total - (pages - 1))
        read = fill.Fill("graphique", pages, 4, 100, (ratio,), ratio, 250 * (1 - ratio), (), fill.BALANCED)
        row = {"ok": True, "refused": False, "message": "", "fill": read, "measure": None}
        reading = Reading(rung, {"graphique": row})
        self.cache[rung] = reading
        self.renders += 1
        then(reading)

    return evaluate


def search(monkeypatch, cv, goal, content, per_rung, **options):
    monkeypatch.setattr(LayoutSearch, "_evaluate", made_up_print(content, per_rung))
    one, profile = cv
    found = []
    engine = LayoutSearch("web", profile, one, goal, ["graphique"], **options)
    engine.done.connect(found.append)
    engine.start()
    return found[0]


def test_the_search_stops_at_the_fill_aimed_at_by_eighths(qt_app, monkeypatch, cv):
    for target in (80, 90, 95):
        outcome = search(monkeypatch, cv, "une_page", 0.55, 0.04, target=target)
        got = outcome.after["graphique"]["fill_pct"]
        assert outcome.ok and outcome.cible == target and target - 3 <= got <= target + 1, (target, got)
        assert outcome.rung is not None and outcome.rung * 8 == round(outcome.rung * 8)  # on the eighths grid
        assert f"visé : {target} %" in outcome.message


def test_a_steep_step_takes_the_rung_above_when_it_is_nearer_to_the_aim(qt_app, monkeypatch, cv):
    outcome = search(monkeypatch, cv, "une_page", 0.34, 0.4, target=92)  # 89 % at the last rung under 93, then 94 %
    assert outcome.ok and outcome.after["graphique"]["fill_pct"] == 94 and outcome.rung == 1.5
    flat = search(monkeypatch, cv, "une_page", 0.55, 0.04, target=90)  # fine steps: nothing above is nearer
    assert abs(flat.after["graphique"]["fill_pct"] - 90) <= 1


def test_a_full_page_that_cannot_reach_the_fill_aimed_at_is_left_as_drawn_and_said(qt_app, monkeypatch, cv):
    outcome = search(monkeypatch, cv, "une_page", 0.96, 0.002, target=80)
    assert outcome.ok and outcome.rung == 0  # it holds the sheet: nothing is degraded for a few points
    assert "Resserrer encore" in outcome.message
    too_much = search(monkeypatch, cv, "une_page", 1.4, 0.002, target=90)
    assert not too_much.ok and too_much.suggestions  # a content that does not fit is told, never cut


def test_a_page_that_stays_emptier_than_aimed_at_says_why_and_never_enlarges_past_the_ceiling(qt_app, monkeypatch, cv):
    one, _profile = cv
    outcome = search(monkeypatch, cv, "une_page", 0.1, 0.001, target=90)
    theme = optimize.theme_text()
    top = optimize.readable_ceiling(model.normalise_cv(one), ["graphique"], density.TYPO, theme)
    assert top < optimize.readable_ceiling(
        model.normalise_cv(one), ["graphique"], density.TYPO
    )  # the theme's 1.2 counts
    assert outcome.ok and outcome.rung == top  # as far as the text may grow
    assert outcome.after["graphique"]["fill_pct"] < 80 and "pt" in outcome.message and "bibliothèque" in outcome.message


def test_auto_takes_the_pages_the_content_needs_and_fills_the_last_one(qt_app, monkeypatch, cv):
    outcome = search(monkeypatch, cv, "auto", 1.3, 0.06, target=90)
    assert outcome.ok and outcome.pages_wanted == 2  # one page cannot hold it, even tightened
    assert 87 <= outcome.after["graphique"]["fill_pct"] <= 91
    short = search(monkeypatch, cv, "auto", 0.7, 0.04, target=90)
    assert short.ok and short.pages_wanted == 1
    squeezed = search(monkeypatch, cv, "auto", 1.15, 0.04, target=90)
    assert squeezed.pages_wanted == 2  # one page would take smaller characters: a second page is preferred
    forced = search(monkeypatch, cv, "une_page", 1.15, 0.04, target=90)
    assert forced.ok and forced.pages_wanted == 1  # asked for one page, it may (readably) tighten the text too


def test_an_empty_cv_is_not_laid_out(qt_app, monkeypatch, cv):
    def nothing(self, rung, then):
        read = fill.Fill("graphique", 1, 1, 0, (0.0,), 0.0, 250.0, (), fill.SPACIOUS)
        reading = Reading(
            rung, {"graphique": {"ok": True, "refused": False, "message": "", "fill": read, "measure": None}}
        )
        self.cache[rung] = reading
        then(reading)

    monkeypatch.setattr(LayoutSearch, "_evaluate", nothing)
    one, profile = cv
    found = []
    engine = LayoutSearch("web", profile, one, "auto", ["graphique"])
    engine.done.connect(found.append)
    engine.start()
    assert not found[0].ok and "vide" in found[0].message and found[0].rung is None


def test_the_fill_aimed_at_comes_from_the_cv_unless_it_is_given(qt_app, cv):
    one, profile = cv
    own = model.normalise_cv({**one, "apparence": {"densite": {"cible": 95}}})
    assert LayoutSearch("web", profile, own, "libre", ["graphique"]).cible == 95
    assert LayoutSearch("web", profile, own, "libre", ["graphique"], target=80).cible == 80
    assert LayoutSearch("web", profile, one, "libre", ["graphique"], target=500).cible == 98  # clamped
    assert LayoutSearch("web", profile, one, "libre", ["graphique"]).cible == 90


def made_up_formats(sizes):
    """Prints of `sizes` = {format: (content, per_rung)}: each format of the group being searched is read on its own."""

    def evaluate(self, rung, then):
        rows = {}
        for fmt in self.formats:
            content, per_rung = sizes[fmt]
            total = content + per_rung * (rung or 0)
            pages = max(1, math.ceil(total - 1e-9))
            ratio = max(0.0, total - (pages - 1))
            read = fill.Fill(fmt, pages, 4, 100, (ratio,), ratio, 250 * (1 - ratio), (), fill.BALANCED)
            rows[fmt] = {"ok": True, "refused": False, "message": "", "fill": read, "measure": None}
        reading = Reading(rung, rows)
        self.cache[rung] = reading
        self.renders += 1
        then(reading)

    return evaluate


def both(monkeypatch, cv, goal, sizes, **options):
    monkeypatch.setattr(LayoutSearch, "_evaluate", made_up_formats(sizes))
    one, profile = cv
    found = []
    engine = LayoutSearch("web", profile, one, goal, ["graphique", "ats"], **options)
    engine.done.connect(found.append)
    engine.start()
    return found[0]


def test_both_formats_are_searched_each_on_its_own_rung(qt_app, monkeypatch, cv):
    # the ATS text is bigger: its page is fuller at the same rung, and it used to hold the graphic format back
    outcome = both(monkeypatch, cv, "une_page", {"graphique": (0.55, 0.04), "ats": (0.75, 0.04)}, target=90)
    assert outcome.ok and outcome.rung_ats is not None and outcome.rung is not None
    assert outcome.rung > outcome.rung_ats  # the graphic format goes further than the ATS one
    assert {fmt: row["fill_pct"] for fmt, row in outcome.after.items()}.keys() == {"graphique", "ats"}
    assert all(87 <= row["fill_pct"] <= 91 for row in outcome.after.values())  # both reach the aim
    assert all(row["fill_pct"] < 80 for row in outcome.before.values())
    assert "Le CV graphique tient" in outcome.message and "Le CV ATS tient" in outcome.message
    cv_after: dict = {}
    density.apply(cv_after, outcome)
    block = cv_after["apparence"]["densite"]
    assert (block["niveau"], block["niveau_ats"]) == (outcome.rung, outcome.rung_ats)


def test_the_ats_search_goes_its_own_way_on_pages_and_a_format_that_does_not_fit_is_named(qt_app, monkeypatch, cv):
    outcome = both(monkeypatch, cv, "auto", {"graphique": (0.7, 0.04), "ats": (1.3, 0.04)}, target=90)
    assert outcome.ok and outcome.pages_wanted == 2  # the ATS format needs a second page, the graphic one does not
    assert outcome.after["graphique"]["pages"] == 1 and outcome.after["ats"]["pages"] == 2
    stuck = both(monkeypatch, cv, "une_page", {"graphique": (0.7, 0.04), "ats": (1.4, 0.002)}, target=90)
    assert not stuck.ok and stuck.rung is None and stuck.rung_ats is None
    assert "Le CV ATS ne tient pas" in stuck.message and "graphique" in stuck.after  # the first search is kept in view
    assert not any("l’autre format" in text for text in stuck.suggestions)  # the ATS format is the other one already


def test_the_floor_of_readability_follows_the_steps_the_search_goes_by():
    one = model.normalise_cv(
        {"id": "x", "nom": "x", "template": "visuel.html", "apparence": {"echelle": {"graphique": 0.9}}}
    )  # a lowered text: 6,6 pt before the density, against a limit of 6,5 pt
    base = typography.base_pt("graphique")
    default = optimize.readable_floor(one, ["graphique"], "")
    readable = optimize.readable_floor(one, ["graphique"], "", "lisibilite")
    values = density.at_rung(readable, "lisibilite")
    assert density.text_pt(base, 0.9, values) >= 6.5  # held at the floor of its own steps
    assert (
        density.text_pt(base, 0.9, density.at_rung(default, "lisibilite")) < 6.5
    )  # the default floor was too low for it
    assert readable > default
