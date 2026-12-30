"""The Qt-free core of the layout work (ADR 0021): the density ladder, what an optimisation writes into a CV, the page
breaks, the figures a page is told by, and the check that every selected text is in what was printed."""

from __future__ import annotations

import pytest

from seav import appearance_model, density, engine, fidelity, fill, model


def test_the_ladder_tightens_the_spaces_first_and_the_text_last():
    assert density.at_rung(0) == density.BASE and density.effective({}) == density.BASE  # nothing set: nothing moves
    for key in ("missions", "experiences", "rubriques", "paragraphes"):
        values = [density.at_rung(rung)[key] for rung in range(density.RUNG_MIN, density.RUNG_MAX + 1)]
        assert values == sorted(values)  # monotone: more rungs, more room
    assert density.at_rung(-3)["texte"] == 100 and density.at_rung(3)["texte"] == 100  # the text size comes after
    assert density.at_rung(-6)["texte"] < 100 < density.at_rung(6)["texte"]
    assert density.at_rung(3, "lisibilite")["texte"] > density.at_rung(3)["texte"]  # readability enlarges it earlier
    assert density.effective({"mode": "compact"}) == density.at_rung(density.COMPACT_RUNG)


def test_the_typographic_ladder_grows_the_text_before_the_gaps_and_leaves_older_cvs_alone():
    typo, classic = density.TYPO, "auto"
    assert all(
        density.at_rung(r, typo) == density.at_rung(r, classic) for r in range(density.RUNG_MIN, 1)
    )  # tight side
    for key in density.TYPO_RAMPS:  # monotone on the airy side
        values = [density.at_rung(rung / density.FINE, typo)[key] for rung in range(0, 6 * density.FINE + 1)]
        assert values == sorted(values), key
    four = density.at_rung(4, typo)
    assert four["texte"] >= 115 and max(four[k] for k in ("missions", "experiences", "rubriques")) <= 140
    assert density.at_rung(4, classic)["experiences"] == 230 and density.at_rung(4, classic)["texte"] < 104  # as before
    top = density.at_rung(density.RAMP_END, typo)
    assert (
        top["texte"] == 128 and max(top[k] for k in density.TYPO_RAMPS if k.startswith(("miss", "exp", "rub"))) <= 160
    )
    stored = {"mode": "automatique", "objectif": typo, "niveau": 4}
    assert density.effective(stored) == four and not density.problems(stored, "CV")
    assert density.goal_name(typo) and density.goal_name("une_page") and density.goal_name("nope") == ""
    old = {
        "mode": "automatique",
        "objectif": "une_page",
        "niveau": 4,
    }  # a CV optimised before: its rung keeps its meaning
    assert density.effective(old) == density.at_rung(4, "une_page") != four


def test_a_density_block_is_checked_and_a_default_one_is_not_stored():
    assert density.normalise({"mode": "equilibre", "perso": {}}) == {}
    assert density.problems({"mode": "personnalise", "perso": {"interligne": 50}}, "CV")
    assert any("Interligne" in text for text in density.problems({"perso": {"interligne": 50}}, "CV"))
    assert density.problems({"mode": "automatique", "niveau": 99}, "CV")
    assert not density.problems({"mode": "personnalise", "perso": {"interligne": 110}}, "CV")


def test_rungs_go_by_eighths_and_the_text_can_grow_to_160_percent():
    low, high = density.at_rung(2), density.at_rung(3)
    between = density.at_rung(2.25)
    assert all(low[k] <= between[k] <= high[k] for k in density.PARAMS)  # an eighth of a rung lies between two rungs
    assert density.normalise({"mode": "automatique", "niveau": 2.3}) == {"mode": "automatique", "niveau": 2.25}
    assert density.normalise({"mode": "automatique", "niveau": 3.0})["niveau"] == 3  # whole stays whole
    assert not density.problems({"mode": "automatique", "niveau": 2.25}, "CV")
    assert density.problems({"mode": "automatique", "niveau": 25}, "CV")
    assert density.at_rung(density.RUNG_MAX)["texte"] == 160 == density.PARAMS["texte"].high
    assert density.effective({"mode": "automatique", "niveau": 2.25}) == between


def test_the_fill_aimed_at_is_stored_checked_and_written_with_the_optimisation():
    assert density.normalise({"cible": 90}) == {} and density.normalise({"cible": 95}) == {"cible": 95}
    assert density.target_of({}) == density.DEFAULT_TARGET and density.target_of({"cible": 80}) == 80
    assert density.target_of({"cible": 5}) == density.DEFAULT_TARGET  # out of range: the default, and reported
    for wrong in (40, 99, "beaucoup"):
        assert density.problems({"cible": wrong}, "CV")
    assert not density.problems({"cible": 92}, "CV")
    assert [value for _name, value in density.TARGETS.values()] == [80, 90, 95]  # Aéré, Équilibré, Dense
    cv: dict = {"max_pages": 1}
    density.apply(cv, density.Outcome("auto", True, 3.5, 2, {}, {}, "ok", ladder="lisibilite", cible=95))
    assert (
        cv["apparence"]["densite"]
        == {
            "mode": "automatique",
            "objectif": "lisibilite",
            "niveau": 3.5,
            "cible": 95,
        }
        and cv["max_pages"] == 2
    )  # « auto » may add a page, never takes one away


def test_a_malformed_density_or_page_break_is_reported_and_never_raised():
    for level in (float("nan"), float("inf")):
        assert density.problems({"mode": "automatique", "niveau": level}, "CV")
    assert density.effective({"mode": ["compact"]}) == density.BASE
    for breaks in ([["projets"]], [{"a": 1}]):
        block = appearance_model.normalise({"pagination": {"sauts": breaks}})
        assert appearance_model.problems(block, "CV")
    assert fidelity._texts([None, " ", "Python"]) == ["Python"]


def test_what_an_optimisation_would_replace_is_what_a_person_chose():
    assert density.replaced({}, "une_page") == [] and density.replaced({"max_pages": 1}, "une_page") == []
    assert (
        density.replaced({"apparence": {"densite": {"mode": "automatique"}}}, "libre") == []
    )  # its own earlier result
    assert density.replaced({"apparence": {"densite": {"mode": "aere"}}}, "libre")
    assert "ramenée à 2" in density.replaced({"max_pages": 3}, "deux_pages")[0]
    assert density.replaced({"max_pages": 3}, "libre") == []  # the other goals only raise the limit


def test_an_optimisation_writes_only_the_layout_and_can_be_undone():
    cv = {"max_pages": 1, "apparence": {"couleurs": {"principale": "#123456"}}}
    found = density.Outcome("deux_pages", True, 2, 2, {}, {}, "ok")
    before = density.apply(cv, found)
    assert cv["max_pages"] == 2 and cv["apparence"]["densite"]["niveau"] == 2
    assert cv["apparence"]["couleurs"] == {"principale": "#123456"}  # the rest of the look is not touched
    density.restore(cv, before)
    assert cv == {"max_pages": 1, "apparence": {"couleurs": {"principale": "#123456"}}}
    failed = density.Outcome("une_page", False, None, 1, {}, {}, "ne tient pas")
    density.apply(cv, failed)
    assert cv["max_pages"] == 1 and "densite" not in cv["apparence"]  # nothing fits: nothing is written
    kept = {"max_pages": 3}
    density.apply(kept, density.Outcome("libre", True, 1, 2, {}, {}, "ok"))
    assert kept["max_pages"] == 3  # « libre » never takes pages away


def test_a_page_break_is_asked_for_only_by_a_cv_that_may_have_several_pages():
    look = {"pagination": {"sauts": ["projets"]}}
    one = appearance_model.plan(look, "visuel", multipage=False)
    several = appearance_model.plan(look, "visuel", multipage=True)
    assert "break-before" not in one.css and 'data-section="projets"' in several.css and "break-before" in several.css
    assert appearance_model.problems({"pagination": {"sauts": ["gossip"]}}, "CV")  # only a rubrique that can be placed


def test_the_headline_tells_pages_words_and_the_share_used():
    page = fill.Fill("graphique", 1, 2, 684, (0.87,), 0.87, 32.0, (), fill.BALANCED)
    assert page.headline() == "1 page · 684 mots · 87 % occupés" and page.over_pages == 0
    over = fill.Fill("ats", 3, 2, 900, (1.0, 1.0, 0.2), 0.2, 200.0, (), fill.OVER)
    assert over.over_pages == 1 and over.headline().startswith("3 pages")


def test_every_selected_text_is_found_in_the_printed_page_and_a_missing_one_is_named(workspace):
    documents = engine.load_documents("web")
    context = model.resolve_composed(
        model.normalise_profile(documents["profil"]), model.normalise_cv(documents["cv"]), "ats"
    )
    text = fidelity.html_text(engine.render_html("web", documents, layout="ats"))
    assert fidelity.check(context, text).missing == ()
    mission = next(m for e in context["experiences"] for m in e["missions"] if len(str(m)) > 30)
    cut = text.replace(str(mission), "")
    missing = fidelity.check(context, cut).missing
    assert missing and str(mission)[:30] in missing[0].text
    spaced = text.replace(" ", "  ").replace("'", "’")  # a PDF re-flows spaces and quotes: still the same text
    assert fidelity.check(context, spaced).missing == ()


@pytest.mark.parametrize("html", ["<style>.x{}</style><script>var a=1</script><p>Bonjour</p>"])
def test_the_visible_text_leaves_out_styles_and_scripts(html):
    assert fidelity.html_text(html).strip() == "Bonjour"


def test_the_ats_format_can_have_a_rung_of_its_own_and_only_the_automatic_mode_reads_it():
    block = density.automatic("auto", 3.5, None, None, ats_rung=0)  # an explicit 0 is kept: absent means « shared »
    assert block["niveau"] == 3.5 and block["niveau_ats"] == 0
    assert density.effective(block)["texte"] == density.at_rung(3.5)["texte"]
    assert density.effective(block, "ats") == density.at_rung(0, "auto")
    assert density.effective(block, "ats") != density.effective(block)
    shared = density.automatic("auto", 3.5)
    assert "niveau_ats" not in shared and density.effective(shared, "ats") == density.effective(shared)
    assert density.effective({"mode": "compact", "niveau_ats": 4}, "ats") == density.at_rung(density.COMPACT_RUNG)
    assert density.problems({"mode": "automatique", "niveau_ats": 99}, "CV")
    assert not density.problems(block, "CV")
    assert density.normalise({"mode": "automatique", "niveau_ats": 2.06})["niveau_ats"] == 2  # on the eighths grid


def test_each_format_prints_with_its_own_rung_and_an_optimisation_writes_both():
    block = {"densite": density.automatic("auto", 6, None, None, ats_rung=-2)}
    visuel, ats = appearance_model.plan(block, "visuel"), appearance_model.plan(block, "ats")
    assert visuel.text_factor == density.at_rung(6, "auto")["texte"] / 100
    assert ats.text_factor == density.at_rung(-2, "auto")["texte"] / 100
    assert appearance_model.effective(block, "ats")["densite"] == density.effective(block["densite"], "ats")
    outcome = density.Outcome("auto", True, 3.5, 1, {}, {}, "", ladder="auto", rung_ats=1.25)
    cv: dict = {}
    before = density.apply(cv, outcome)
    assert cv["apparence"]["densite"]["niveau"] == 3.5 and cv["apparence"]["densite"]["niveau_ats"] == 1.25
    assert outcome.as_dict()["rung_ats"] == 1.25
    density.restore(cv, before)
    assert "apparence" not in cv


def _searched(formats, rung, ladder="une_page"):
    return density.Outcome("une_page", True, rung, 1, {}, {}, "", ladder=ladder, formats=formats)


def _printed(cv, fmt):
    return appearance_model.effective(cv.get("apparence"), fmt)["densite"]


def test_a_search_of_one_format_moves_only_its_rung_and_the_other_format_prints_as_before():
    plain: dict = {}
    density.apply(plain, _searched(("graphique",), 3.5))  # the default density: the ATS format stays at 0
    assert _printed(plain, "graphique") == density.at_rung(3.5, "une_page") and _printed(plain, "ats") == density.BASE
    shared: dict = {"apparence": {"densite": density.automatic("une_page", 2)}}
    before = _printed(shared, "ats")
    density.apply(shared, _searched(("graphique",), 5))  # ATS followed the shared rung 2: it is pinned there
    assert shared["apparence"]["densite"]["niveau_ats"] == 2 and _printed(shared, "ats") == before
    own: dict = {"apparence": {"densite": density.automatic("une_page", 2, None, None, ats_rung=1.25)}}
    density.apply(own, _searched(("graphique",), 5))
    assert own["apparence"]["densite"]["niveau"] == 5 and own["apparence"]["densite"]["niveau_ats"] == 1.25
    ats_only: dict = {"apparence": {"densite": density.automatic("une_page", 2, 120)}}
    graphic = _printed(ats_only, "graphique")
    density.apply(ats_only, _searched(("ats",), 4))  # only the ATS format was measured: the graphic one stays
    assert _printed(ats_only, "graphique") == graphic and ats_only["apparence"]["densite"]["colonne"] == 120
    assert _printed(ats_only, "ats") == {
        **density.at_rung(4, "une_page"),
        "col_principale": 120,
    }  # the column is not the ATS's
    both: dict = {}
    density.apply(both, density.Outcome("une_page", True, 6, 1, {}, {}, "", ladder="une_page", rung_ats=1))
    assert (both["apparence"]["densite"]["niveau"], both["apparence"]["densite"]["niveau_ats"]) == (6, 1)


def test_a_rung_that_cannot_be_kept_is_not_invented_for_the_format_that_was_not_measured():
    custom: dict = {"apparence": {"densite": {"mode": "personnalise", "perso": {"interligne": 110}}}}
    density.apply(custom, _searched(("graphique",), 3))  # no rung to keep: it follows (the optimisation asked first)
    assert "niveau_ats" not in custom["apparence"]["densite"]
    readable: dict = {"apparence": {"densite": density.automatic("lisibilite", 2)}}
    density.apply(readable, _searched(("graphique",), 3))  # other steps of the ladder: 2 would mean other settings
    assert "niveau_ats" not in readable["apparence"]["densite"]
    assert density.rung_of({"mode": "compact"}, "ats") == density.COMPACT_RUNG
    assert density.rung_of(None, "ats") == 0 and density.rung_of("n'importe quoi", "ats") is None
