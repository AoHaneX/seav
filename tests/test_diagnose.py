"""The diagnosis of a CV (ADR 0025): the rules that say what is wrong with a layout from what a print measured, and the
widest gap that a PDF shows. Pure: no print, no window."""

from __future__ import annotations

from types import SimpleNamespace

from seav import checks, density, diagnose, fill


def measured(percent, *, pages=1, limit=1, columns=(0.8, 0.8), gap_mm=5.0, pitch_mm=4.0):
    """What a print of a graphic CV would have measured."""
    shares = (("main", columns[0]), ("aside", columns[1]))
    return fill.Fill(
        layout=checks.GRAPHIQUE,
        pages=pages,
        max_pages=limit,
        words=300,
        page_ratios=(percent / 100,),
        ratio=percent / 100,
        remaining_mm=(1 - percent / 100) * 240,
        columns=shares,
        level=fill.OVER if pages > limit else fill.SPACIOUS if percent < 70 else fill.BALANCED,
        page_columns=(shares,),
        max_gap_mm=gap_mm,
        line_pitch_mm=pitch_mm,
    )


def ids(read, *, target=90, text_pt=9.0, values=None):
    issues = diagnose.layout(checks.GRAPHIQUE, read, target=target, text_pt=text_pt, values=values or density.BASE)
    return {issue.id: issue for issue in issues}


def test_a_page_under_the_target_is_underfilled_and_only_the_layout_part_of_the_cure_is_automatic():
    issue = ids(measured(50))["layout.underfilled"]
    assert (
        issue.severity == diagnose.RECOMMENDATION
        and issue.data["current_fill"] == 50
        and issue.data["target_fill"] == 90
    )
    assert "increase_font_size" in issue.actions and not issue.auto  # suggest_content needs a choice of content
    assert ids(measured(70))["layout.underfilled"].severity == diagnose.SUGGESTION  # a little short: an option
    assert "layout.underfilled" not in ids(measured(88))  # within the tolerance of the target: nothing to say


def test_columns_filled_to_95_and_45_percent_are_an_imbalance_not_a_fill_problem():
    found = ids(measured(95, columns=(0.95, 0.45)))
    assert found["layout.unbalanced_columns"].data["columns"] == [95, 45]
    assert found["layout.unbalanced_columns"].severity == diagnose.RECOMMENDATION
    assert "layout.unbalanced_columns" not in ids(measured(90, columns=(0.9, 0.82)))


def test_an_overflow_is_an_error_and_a_nearly_empty_last_page_is_told_too():
    over = ids(measured(40, pages=2, limit=1))
    assert over["layout.over_pages"].severity == diagnose.ERROR and "layout.underfilled" not in over
    assert "layout.last_page_empty" in ids(measured(8, pages=2, limit=2))


def test_gaps_that_dwarf_the_lines_or_a_doubled_spacing_are_excessive_spacing():
    wide = ids(measured(80, gap_mm=14.0, pitch_mm=4.0))  # 3.5 lines of text between two blocks
    assert wide["layout.spacing_excess"].data["gap_ratio"] == 3.5
    assert "layout.spacing_excess" in ids(measured(80), values={**density.BASE, "experiences": 230})
    assert "layout.spacing_excess" not in ids(measured(80))


def test_the_text_size_is_judged_against_the_comfort_range_and_a_full_page_cannot_grow_it():
    small = ids(measured(95), text_pt=7.5)["layout.small_font"]
    assert small.actions == ("add_page", "suggest_removal")  # no room: growing the text costs a page or content
    assert ids(measured(60), text_pt=7.5)["layout.small_font"].actions == ("increase_font_size",)
    assert "layout.text_below_comfort" in ids(measured(60), text_pt=9.0)
    assert not {"layout.small_font", "layout.text_below_comfort", "layout.large_font"} & set(
        ids(measured(60), text_pt=10.0)
    )
    assert "layout.large_font" in ids(measured(60), text_pt=12.5)


def test_an_unmeasured_cv_is_judged_on_its_settings_only_and_never_on_a_guessed_fill():
    found = ids(None, text_pt=7.5)
    assert "layout.small_font" in found and not {"layout.underfilled", "layout.over_pages"} & set(found)


def test_an_issue_is_told_in_three_sizes_and_only_the_certain_ones_are_errors():
    issue = ids(measured(40, pages=2, limit=1))["layout.over_pages"]
    assert issue.as_dict("ids") == {"id": "layout.over_pages"}
    assert set(issue.as_dict("summary")) == {"id", "severity", "title", "format"}
    assert {"message", "actions", "auto", "current_fill"} <= set(issue.as_dict("full"))
    assert diagnose.needs_work([issue])
    assert not diagnose.needs_work([ids(measured(70))["layout.underfilled"]])  # a suggestion is an option


def test_the_widest_gap_is_read_from_the_lines_of_each_column_not_from_the_page():
    lines = {(1, "main"): [10.0, 14.0, 18.0, 22.0, 40.0], (1, "aside"): [10.0, 14.1, 18.0]}
    widest, usual = fill._gaps(lines)
    assert widest == 18.0 and usual == 4.0  # the jump from 22 to 40 mm, against the usual 4 mm step
    assert fill._gaps({(1, "main"): [10.0]}) == (0.0, 0.0)  # one line has no gap


def test_without_a_print_the_room_is_unknown_and_nothing_says_the_page_is_full():
    issues = diagnose.layout(checks.GRAPHIQUE, None, target=90, text_pt=8.4, values=density.BASE)
    comfort = next(issue for issue in issues if issue.id == "layout.text_below_comfort")
    assert "pleine" not in comfort.message and "n’a pas été mesurée" in comfort.message
    assert "add_page" not in comfort.actions and "suggest_removal" not in comfort.actions  # no "give up a page"
    assert not any(issue.id.startswith(("layout.underfilled", "layout.tight", "layout.over_pages")) for issue in issues)
    measured_full = ids(measured(97), text_pt=8.4)["layout.text_below_comfort"]
    assert "pleine" in measured_full.message and "add_page" in measured_full.actions  # a real full page still says so


def _box(kind, section, title, column, top, bottom, left=10.0, right=100.0, wide=False):
    return checks.Box(section, kind, title, column, top, bottom, left, right, wide)


def _measured(boxes, *, fill=None, header=(), verdict="ok", column_top=45.0):
    return checks.Measurement(
        checks.GRAPHIQUE, verdict=verdict, boxes=tuple(boxes), header=tuple(header), column_top=column_top, fill=fill
    )


def test_the_layout_checks_name_what_the_measure_proves_and_never_pass_what_was_not_measured():
    clean = _measured(
        [
            _box("section", "experiences", "Expériences", "main", 50, 120),
            _box("entry", "experiences", "A", "main", 52, 80),
        ]
    )
    rows = diagnose.layout_checks(checks.GRAPHIQUE, clean, {"experiences"})
    assert [rows[name]["status"] for name in ("overlap", "column_overflow", "header_cut", "empty_sections")] == [
        "passed"
    ] * 4
    assert rows["near_empty_page"]["status"] == "unavailable"  # the fill of the pages was not read: not "passed"
    assert rows["orphan_titles"]["status"] == "not_performed" and rows["oversized_header"]["status"] == "passed"
    assert {
        row["status"] for name, row in diagnose.layout_checks(checks.ATS, None).items() if name != "orphan_titles"
    } <= {
        "unavailable",
        "not_performed",
    }  # nothing measured: nothing passes


def test_the_layout_checks_catch_overlaps_overflow_an_oversized_header_an_empty_page_and_empty_sections():
    two_pages = SimpleNamespace(pages=2, page_ratios=(0.95, 0.04), ratio=0.04)
    bad = _measured(
        [
            _box("section", "experiences", "Expériences", "main", 50, 150),
            _box("entry", "experiences", "Premier", "main", 52, 100),
            _box("entry", "experiences", "Second", "main", 95, 140, wide=True),  # shares 5 mm with the first
            _box("entry", "projets", "Autre colonne", "aside", 95, 140),  # another column: no overlap
            _box("section", "projets", "Projets", "aside", 50, 60),  # a title, nothing under it
        ],
        fill=two_pages,
        column_top=95.0,
        header=[checks.HeaderPart("liens", cut=True, wide=False)],
    )
    rows = diagnose.layout_checks(checks.GRAPHIQUE, bad, {"experiences"})
    assert rows["overlap"]["status"] == "failed" and rows["overlap"]["blocking"]
    assert rows["column_overflow"]["status"] == "failed" and "Second" in rows["column_overflow"]["detail"]
    assert rows["header_cut"]["status"] == "failed" and rows["oversized_header"]["status"] == "failed"
    assert rows["near_empty_page"]["status"] == "failed" and rows["empty_sections"]["detail"] == "projets"
    touching = _measured([_box("entry", "a", "X", "main", 10, 20), _box("entry", "a", "Y", "main", 20.3, 30)])
    assert diagnose.layout_checks(checks.GRAPHIQUE, touching, None)["overlap"]["status"] == "passed"  # side by side
