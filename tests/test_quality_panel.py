"""The "Contrôles" panel, the badges and their places in the window (offscreen, throw-away workspace)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

import pytest
from editor_helpers import edit
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel
from test_checks import clean

from seav import checks, cv_library, progress, quality_panel
from seav.quality_panel import PanelSection, QualityBadge, QualityPanel
from seav.window import APPEARANCE, CVS, EXPORTS, PREVIEW, PROFILE, MainWindow

TARGET = checks.Target(checks.SPACE_PROFILE, section="identite", field="email")


def finding(n=1, severity=checks.A_VERIFIER, fmt=checks.TOUS, target=TARGET) -> checks.Finding:
    return checks.Finding(
        f"id-{n}",
        severity,
        fmt,
        f"Titre numéro {n}",
        f"Explication numéro {n}.",
        f"Correction numéro {n}.",
        target,
    )


def texts(widget) -> list[str]:
    return [label.text() for label in widget.findChildren(QLabel)]


@pytest.fixture
def panel(qt_app):
    widget = QualityPanel()
    widget.resize(800, 600)
    widget.show()
    yield widget
    widget.close()


# ------------------------------------------------------------------------------------------------ the panel


def test_an_empty_panel_is_honest_and_says_what_was_checked(panel):
    panel.set_report([PanelSection("", [])], checks.checked_summary(), "")
    assert panel.rows == [] and panel.buttons == []
    shown = texts(panel)
    assert "Contrôles : aucun problème repéré" in shown
    assert quality_panel.EMPTY_TITLE in shown and quality_panel.CHECKED_TITLE in shown
    assert any("lien" in line and "réseau" in line for line in shown)
    assert quality_panel.HONEST_LIMIT in shown
    assert "ATS" not in quality_panel.HONEST_LIMIT.replace("de tri", "")  # no claim about any particular software


def test_rows_say_the_severity_in_words_with_names_and_no_raw_id(panel):
    found = [
        finding(1, checks.BLOQUANT, checks.ATS),
        finding(2, checks.A_VERIFIER, checks.GRAPHIQUE),
        finding(3, checks.CONSEIL),
    ]
    panel.set_report([PanelSection("", found)], names={})
    assert panel.summary.text() == "Contrôles : 1 bloquant · 1 à vérifier · 1 conseil"
    assert [row.accessibleName() for row in panel.rows] == [
        "Bloquant : Titre numéro 1",
        "À vérifier : Titre numéro 2",
        "Conseil : Titre numéro 3",
    ]
    shown = texts(panel)
    assert (
        "Bloquant · CV ATS" in shown and "À vérifier · CV graphique" in shown and "Conseil · Les deux formats" in shown
    )
    assert "Comment corriger : Correction numéro 1." in shown
    assert not any("id-1" in text for text in shown)
    assert [row.property("severity") for row in panel.rows] == ["bloquant", "a_verifier", "conseil"]


def test_every_aller_a_button_is_reachable_by_keyboard_and_named(panel):
    panel.set_report([PanelSection("", [finding(n) for n in range(1, 4)])])
    assert len(panel.buttons) == 3
    for number, button in enumerate(panel.buttons, 1):
        assert button.focusPolicy() != Qt.FocusPolicy.NoFocus
        assert button.accessibleName() == f"Aller à : Titre numéro {number}"
        assert button.accessibleDescription() == "Mon profil, Identité et contacts"
    got = []
    panel.jump_requested.connect(got.append)
    panel.buttons[1].setFocus()
    QTest.keyClick(panel.buttons[1], Qt.Key.Key_Space)
    panel.buttons[2].click()
    assert got == [TARGET, TARGET]


def test_a_finding_without_target_has_no_button(panel):
    panel.set_report([PanelSection("", [finding(target=None)])])
    assert panel.buttons == [] and not panel.rows[0].button.isVisibleTo(panel.rows[0])


def test_fifteen_findings_are_all_drawn_and_a_huge_list_is_cut_with_a_count(panel):
    panel.set_report([PanelSection("", [finding(n) for n in range(15)])])
    assert len(panel.rows) == 15
    panel.set_report([PanelSection("", [finding(n) for n in range(quality_panel.MAX_ROWS + 7)])])
    assert len(panel.rows) == quality_panel.MAX_ROWS
    assert "… et 7 autres points moins importants." in texts(panel)


def test_sections_group_findings_by_cv_and_say_when_a_cv_is_clean(panel):
    panel.set_report(
        [PanelSection("Web", [finding(1)], "web"), PanelSection("Backend", [], "backend")],
        names={"web": "Web", "backend": "Backend"},
    )
    shown = texts(panel)
    assert "Web" in shown and "Backend" in shown
    assert "Aucun problème repéré dans ce CV." in shown and len(panel.rows) == 1


def test_describe_target_gives_words_not_ids():
    names = {"web": "Web"}
    assert quality_panel.describe_target(None) == ""
    assert quality_panel.describe_target(TARGET) == "Mon profil, Identité et contacts"
    assert quality_panel.describe_target(checks.Target(checks.SPACE_CVS, cv="web", section="accroche"), names) == (
        "Mes CV, Web, Accroche"
    )
    assert quality_panel.describe_target(checks.Target(checks.SPACE_CVS, cv="web", section="projets"), names) == (
        "Mes CV, Web, Projets"
    )
    assert quality_panel.describe_target(checks.Target(checks.SPACE_LOOK, cv="web", field="texte"), names) == (
        "Apparence, Web, Texte"
    )


def test_collapsible_panel_starts_closed_and_toggles_with_the_keyboard(qt_app):
    widget = QualityPanel(collapsible=True)
    widget.resize(700, 500)
    widget.show()
    widget.set_report([PanelSection("", [finding(1)])])
    assert not widget.area.isVisibleTo(widget) and widget.toggle.text() == "Afficher"
    widget.toggle.setFocus()
    QTest.keyClick(widget.toggle, Qt.Key.Key_Space)
    assert widget.area.isVisibleTo(widget) and widget.toggle.text() == "Masquer"
    widget.expand(False)
    assert not widget.area.isVisibleTo(widget)
    widget.close()


def test_badge_says_the_worst_severity_in_words(qt_app):
    badge = QualityBadge()
    assert badge.text.text() == "Aucun problème repéré" and badge.property("level") == "ok"
    badge.set_counts({"bloquant": 2, "a_verifier": 1, "conseil": 0})
    assert badge.text.text() == "2 bloquants · 1 à vérifier" and badge.property("level") == "bloquant"
    assert badge.accessibleName() == "Contrôles : 2 bloquants · 1 à vérifier"
    badge.set_counts({"conseil": 3})
    assert badge.property("level") == "conseil" and badge.text.text() == "3 conseils"


def test_severity_icons_differ_by_shape_not_only_by_colour(qt_app):
    from seav import theme

    images = {
        severity: theme.severity_icon(severity, 24).pixmap(24, 24).toImage()
        for severity in (checks.BLOQUANT, checks.A_VERIFIER, checks.CONSEIL, "ok")
    }
    lit = {  # where the icon is opaque and light: the dark glyph (cross, "!", tick) is a hole in it
        severity: tuple(
            image.pixelColor(x, y).alpha() > 0 and image.pixelColor(x, y).lightness() > 120
            for x in range(24)
            for y in range(24)
        )
        for severity, image in images.items()
    }
    assert len(set(lit.values())) == 4  # four distinct shapes, whatever the colours


# ------------------------------------------------------------------------------------------------ in the window


@pytest.fixture
def win(qt_app, workspace):
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    window.open_path = lambda path: None
    window.resize(1240, 860)
    window.show()
    window.show_page(CVS)
    QApplication.processEvents()
    yield window
    window.dirty = False
    window.close()


def refreshed(win):
    win._refresh_quality()
    QApplication.processEvents()


def test_every_cv_of_the_list_shows_a_quality_mark_and_the_editor_header_a_badge(win):
    refreshed(win)
    assert set(win.cv_list.tiles) == {"generaliste", "backend", "logiciel", "web"}
    for tile in win.cv_list.tiles.values():
        assert tile.mark.state in ("ok", "a_verifier", "bloquant")
        assert tile.mark.accessibleName().startswith("Qualité : ")
        assert tile.mark.toolTip()  # « Aucun problème détecté. » or the problems found
    profile, cvs = win._current_model()
    counts = checks.counts(win._cv_findings(profile, cvs["generaliste"]))
    assert win.cv_list.tiles["generaliste"].mark.state == cv_library.quality_state(counts)
    win.show_cv("web")
    refreshed(win)
    assert win.cv_quality.accessibleName().startswith("Contrôles : ")


def test_an_edit_updates_the_quality_mark_after_the_debounce_delay_only(win):
    refreshed(win)
    mark = win.cv_list.tiles["web"].mark
    before = mark.toolTip()
    edit(win, lambda profile: profile.update({"email": ""}))
    assert win._quality_timer.isActive() and win._quality_timer.interval() == 400
    assert mark.toolTip() == before  # nothing computed on each keystroke
    win._refresh_quality()
    assert mark.toolTip() != before and "e-mail" in mark.toolTip().lower()
    assert not win._quality_timer.isActive()


def test_the_exports_panel_lists_findings_per_selected_cv_and_format(win):
    edit(win, lambda profile: profile.update({"telephone": ""}))
    win.show_page(EXPORTS)
    page = win.exports_page
    page.set_formats(["graphique", "ats"])
    refreshed(win)
    panel = page.quality
    assert any("téléphone" in row.finding.title for row in panel.rows)
    assert "Généraliste" in texts(panel)  # one heading per selected CV
    both = len(panel.rows)
    page.set_formats(["ats"])
    refreshed(win)
    assert all(row.finding.format in (checks.TOUS, checks.ATS) for row in panel.rows)
    page.set_formats(["graphique"])
    refreshed(win)
    assert all(row.finding.format in (checks.TOUS, checks.GRAPHIQUE) for row in panel.rows)
    assert both >= len(panel.rows)


def test_the_exports_panel_follows_the_chosen_cvs_and_the_final_render(win):
    edit(win, lambda profile: profile.update({"email": ""}))
    win.show_page(EXPORTS)
    page = win.exports_page
    page.draft.set_value("brouillon")
    refreshed(win)
    draft = [row.finding for row in page.quality.rows if row.finding.id == "email-vide"]
    assert draft and all(f.severity == checks.A_VERIFIER for f in draft)
    page.draft.set_value("final")
    refreshed(win)
    final = [row.finding for row in page.quality.rows if row.finding.id == "email-vide"]
    assert final and all(f.severity == checks.BLOQUANT for f in final)
    for cv_id, box in page.cv_rows.items():
        box.setChecked(cv_id == "web")
    refreshed(win)
    assert [text for text in texts(page.quality) if text in win.cv_names.values()] == [win.cv_names["web"]]


def test_every_cv_of_the_exports_list_shows_its_quality_mark_from_the_real_checks(win):
    edit(win, lambda profile: profile.update({"email": ""}))
    win.show_page(EXPORTS)
    refreshed(win)
    rows = win.exports_page.cv_rows
    assert set(rows) == set(win.cv_ids) and all(row.mark.state for row in rows.values())  # ticked or not
    assert "e-mail" in rows[win.cv_ids[-1]].mark.toolTip().lower()


def test_the_exports_panel_says_when_a_cv_was_not_measured(win):
    win.show_page(EXPORTS)
    refreshed(win)
    assert any("aperçu" in text for text in texts(win.exports_page.quality))


def test_the_preview_panel_shows_a_measured_overflow_with_its_culprit(win):
    win.show_page(PREVIEW)
    win.preview_page.set_mode("ats")
    box = checks.Box("projets", "section", "Projets", "", 150, 330, 0, 100, False)
    measure = checks.Measurement(checks.ATS, pages=2, page_height=283.0, boxes=(box,))
    win._measures[("generaliste", "ats")] = (measure, win._edit_stamp)
    win.version_combo.setCurrentIndex(win.version_combo.findData("generaliste"))
    refreshed(win)
    panel = win.preview_panel
    blockers = [row for row in panel.rows if row.finding.severity == checks.BLOQUANT]
    assert blockers and "continue sur la page 2" in blockers[0].finding.explanation
    assert panel.summary.text().startswith("Contrôles : 1 bloquant")


def test_a_measure_of_an_older_edit_is_dropped(win):
    box = checks.Box("projets", "section", "Projets", "", 150, 330, 0, 100, False)
    measure = checks.Measurement(checks.ATS, pages=2, page_height=283.0, boxes=(box,))
    win._measures[("generaliste", "ats")] = (measure, win._edit_stamp)
    assert "ats" in win._fresh_measures("generaliste")
    edit(win, lambda profile: profile.update({"localisation": "Lyon"}))
    assert win._fresh_measures("generaliste") == {}


def test_jump_to_a_profile_field_opens_the_page_and_focuses_the_field(win):
    win.jump_to(TARGET)
    QApplication.processEvents()
    assert win.stack.currentWidget() is win.spaces[PROFILE]
    focus = win.focusWidget()
    assert focus is not None and focus.accessibleName() == "Adresse e-mail"


def test_jump_to_a_cv_hook_and_to_a_profile_item(win):
    win.jump_to(checks.Target(checks.SPACE_CVS, cv="web", section="accroche"))
    QApplication.processEvents()
    assert win.stack.currentWidget() is win.spaces[CVS]
    assert win.focusWidget() is win.cv_editor.hook_edit and win.cv_editor.cv_id == "web"
    win.jump_to(checks.Target(checks.SPACE_PROFILE, section="experiences", element="exp-1"))
    QApplication.processEvents()
    assert win.stack.currentWidget() is win.spaces[PROFILE]
    assert win.focusWidget() is not None and win.focusWidget() is not win.cv_editor.hook_edit


def test_jump_to_an_appearance_setting(win):
    win.jump_to(checks.Target(checks.SPACE_LOOK, cv="web", field="texte"))
    QApplication.processEvents()
    assert win.stack.currentWidget() is win.spaces[APPEARANCE]
    assert win.look_space.current() == "web" if hasattr(win.look_space, "current") else True
    assert win.focusWidget() is not None


def test_a_row_button_jumps_through_the_window(win):
    edit(win, lambda profile: profile.update({"email": ""}))
    win.show_page(EXPORTS)
    refreshed(win)
    button = next(b for row in win.exports_page.quality.rows if "e-mail" in row.finding.title for b in [row.button])
    button.click()
    QApplication.processEvents()
    assert win.stack.currentWidget() is win.spaces[PROFILE]


def test_the_accueil_export_step_is_fed_by_the_blockers_of_the_checks():
    profile, cv = clean()
    cvs = {"dev": cv}
    assert progress.steps(profile, cvs, progress.starter_example())[-1].done
    blocker = ("Développeuse : Une colonne est coupée", checks.SPACE_CVS, "dev")
    export = progress.steps(profile, cvs, progress.starter_example(), [blocker])[-1]
    assert export.key == "export" and not export.done
    assert "Une colonne est coupée" in export.hint
    assert (export.space, export.section) == (checks.SPACE_CVS, "dev")


def test_the_window_turns_blocking_findings_into_accueil_blockers(win, monkeypatch):
    profile, cvs = win._current_model()
    blocker = checks.Finding(
        "x",
        checks.BLOQUANT,
        checks.TOUS,
        "Un blocage",
        "Pourquoi.",
        "Comment.",
        checks.Target(checks.SPACE_CVS, cv="web"),
    )
    advice = checks.Finding("y", checks.CONSEIL, checks.TOUS, "Un avis", "Pourquoi.", "Comment.", TARGET)
    monkeypatch.setattr(win, "_cv_findings", lambda *a, **k: [blocker, advice])
    found = win._quality_blockers(profile, cvs)
    assert len(found) == len(cvs) and all(text.endswith("Un blocage") for text, _, _ in found)
    assert found[0][1] == CVS


def test_checks_do_not_change_the_text_size_of_a_cv(win):
    profile, cvs = win._current_model()
    before = {cv_id: checks.effective_text_size(cv, "graphique", win._theme_text()) for cv_id, cv in cvs.items()}
    refreshed(win)
    win.show_page(EXPORTS)
    refreshed(win)
    win.show_page(PREVIEW)
    refreshed(win)
    _, after_cvs = win._current_model()
    assert before == {
        cv_id: checks.effective_text_size(cv, "graphique", win._theme_text()) for cv_id, cv in after_cvs.items()
    }
    assert all("apparence" not in cv or "echelle" not in cv.get("apparence", {}) for cv in after_cvs.values())


def test_a_refilled_scrolling_panel_keeps_every_row_readable(qt_app):
    """Refilling a shown scroll area in place used to squash the rows to a few pixels."""
    widget = QualityPanel(collapsible=True, body_height=100)
    widget.resize(640, 400)
    widget.show()
    found = [finding(n) for n in range(15)]
    widget.set_report([PanelSection("", found)])
    widget.expand(True)
    widget.set_report([PanelSection("", found)])
    QApplication.processEvents()
    assert all(row.height() >= row.minimumSizeHint().height() for row in widget.rows)
    assert widget.area.widget().height() > 15 * 80  # taller than the window on show: it scrolls
    widget.close()


def test_building_rows_never_opens_a_stray_window(panel):
    """A button shown before it had a parent flashed up as a window: the real window lost the keyboard."""
    panel.activateWindow()
    QApplication.processEvents()
    assert panel.isActiveWindow()
    panel.set_report([PanelSection("", [finding(1), finding(2, target=None)])])
    QApplication.processEvents()
    assert panel.isActiveWindow()


@pytest.mark.slow
def test_the_real_preview_feeds_the_panel_and_the_culprit_is_named(win, pump):
    """The preview's own print is measured (no second job): a CV that overflows its pages is named in the panel."""
    win.show_page(PREVIEW)
    win.preview_page.set_mode("ats")

    def extra(profile):
        for number in range(14):
            profile["experiences"].append(
                {
                    "id": f"exp-extra-{number}",
                    "poste": f"Poste numéro {number}",
                    "entreprise": "Atelier",
                    "periode": "2020",
                    "affichage": "description",
                    "description": "Une description assez longue pour prendre de la place sur la page. " * 3,
                    "missions": {},
                }
            )

    edit(win, extra)
    cv = win.cvs["generaliste"]
    cv["experiences"] = [*cv["experiences"], *({"id": f"exp-extra-{n}", "missions": []} for n in range(14))]
    win.version_combo.setCurrentIndex(win.version_combo.findData("generaliste"))
    win.preview()
    assert pump(lambda: not win.preview_page.rendering, 90)
    assert pump(lambda: ("generaliste", "ats") in win.preview_page.measures, 10)
    jobs_before = win.preview_page.render_count
    win._preview_settled()
    win._refresh_quality()
    QApplication.processEvents()
    assert win.preview_page.render_count == jobs_before  # reading the measure printed nothing more
    blockers = [row.finding for row in win.preview_panel.rows if row.finding.severity == checks.BLOQUANT]
    assert blockers and blockers[0].id.startswith("depasse-pages")
    assert "page 2" in blockers[0].explanation or "page 3" in blockers[0].explanation


# ------------------------------------------------------------------------------------------------ reliable states


def test_without_a_ticked_cv_the_exports_panel_asks_for_one_and_certifies_nothing(win):
    win.show_page(EXPORTS)
    for box in win.exports_page.cv_rows.values():
        box.setChecked(False)
    refreshed(win)
    summary = win.exports_page.quality.summary.text()
    assert "Choisissez un CV pour lancer les contrôles" in summary and "Aucun problème" not in summary
    assert win.exports_page.quality.found == {severity: 0 for severity in checks.SEVERITIES}


def test_while_the_checks_wait_the_panel_says_they_are_running(win):
    win.show_page(EXPORTS)
    win._quality_soon()
    assert "vérification en cours" in win.exports_page.quality.summary.text() and win._quality_timer.isActive()
    refreshed(win)
    assert "en cours" not in win.exports_page.quality.summary.text()
    win.show_page(PREVIEW)
    win._quality_soon()
    assert "vérification en cours" in win.preview_panel.summary.text()


def test_a_clean_content_is_not_certified_while_the_layout_is_not_measured(panel):
    panel.set_report([PanelSection("", [], "x")], partial=True)
    assert "mise en page : pas encore mesurée" in panel.summary.text()
    assert panel.summary.text() != "Contrôles : aucun problème repéré"  # the positive state needs every check to run
    panel.set_report([PanelSection("", [], "x")])
    assert panel.summary.text() == "Contrôles : aucun problème repéré"


def test_final_mode_says_before_the_click_what_the_export_would_refuse(win):
    edit(win, lambda profile: profile.update(a_confirmer=["Vérifier le numéro"]))
    errors = []
    win.show_error = lambda title, text, status=None: errors.append(text)
    win.show_page(EXPORTS)
    page = win.exports_page
    page.draft.set_value("brouillon")
    refreshed(win)
    assert page.blockers.isHidden()
    page.draft.set_value("final")
    refreshed(win)
    assert not page.blockers.isHidden() and "Vérifier le numéro" in page.blockers.text()
    assert "Généraliste" in page.blockers.text()  # the CV it is about
    assert not page.export_button.isEnabled() and "contrôle bloque" in page.reason.text()
    win.export()  # the engine gives the same answer as the panel
    assert errors and "Vérifier le numéro" in errors[-1] and "Export final bloqué" in errors[-1]
    page.draft.set_value("brouillon")
    refreshed(win)
    assert page.blockers.isHidden()
