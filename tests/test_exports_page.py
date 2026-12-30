"""The Exports page: the CV list (search, language, tri-state « Tout sélectionner »), the formats and the number of files,
the one export button, the save state, the history (offscreen, no window needed)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from seav.exports_history import HistoryRow, filtered, list_exports
from seav.exports_page import ExportRequest, ExportsPage

NAMES = {"web": "Développeur web", "data": "Data engineer", "lead": "Tech lead", "api": "Architecte API"}
LANGUAGES = {"web": "Français", "data": "Français", "lead": "English", "api": "English"}


@pytest.fixture
def page(qt_app):
    widget = ExportsPage(NAMES, languages=LANGUAGES)
    widget.resize(1300, 800)
    widget.show()
    QTest.qWait(30)
    yield widget
    widget.close()


def ticked(page: ExportsPage) -> list[str]:
    return page.selection().cv_ids


def test_the_request_counts_one_file_per_cv_and_per_format():
    request = ExportRequest(["a", "b", "c"], ("graphique", "ats", "word"), False)
    assert request.count == 9 and request.word and request.pdf_jobs == (("visuel", "_graphique"), ("ats", "_ATS"))
    assert ExportRequest(["a"], ("word",), True).pdf_jobs == () and ExportRequest([], ("ats",), False).count == 0


def test_the_button_says_how_many_files_will_be_made(page):
    assert ticked(page) == ["web"] and page.selection().formats == ("graphique",)
    assert page.export_button.text() == "Exporter 1 fichier" and page.export_button.isEnabled()
    page.set_formats(["graphique", "ats", "word"])
    assert (
        page.export_button.text() == "Exporter 3 fichiers"
        and page.summary.text() == "3 fichiers PDF et Word • 1 CV"
        and "1 CV × 3 formats" in page.summary.toolTip()
    )
    page.cv_rows["data"].setChecked(True)
    page.cv_rows["lead"].setChecked(True)
    assert page.export_button.text() == "Exporter 9 fichiers" and "3 CV × 3 formats" in page.summary.toolTip()
    page.set_formats(["word"])
    assert page.selection().count == 3 and page.export_button.text() == "Exporter 3 fichiers"


def test_the_button_is_off_without_a_cv_or_a_format_and_says_why(page):
    page.set_formats([])
    assert not page.export_button.isEnabled() and "au moins un format" in page.reason.text()
    assert page.export_button.text() == "Exporter" and "Rien à créer" in page.summary.text()
    page.set_formats(["ats"])
    assert page.export_button.isEnabled() and page.reason.isHidden()
    page.cv_rows["web"].setChecked(False)
    assert not page.export_button.isEnabled() and "au moins un CV" in page.reason.text()


def test_a_click_anywhere_on_a_row_ticks_it_and_turns_it_blue(page):
    row = page.cv_rows["data"]
    assert not row.isChecked() and row.property("selected") is False
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=QPoint(row.width() // 2, row.height() // 2))
    assert row.isChecked() and row.property("selected") is True and row.box.isChecked()
    assert ticked(page) == ["web", "data"]
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=QPoint(row.width() // 2, row.height() // 2))
    assert not row.isChecked() and row.property("selected") is False


def test_select_all_is_partly_ticked_for_a_partial_selection_and_ticks_or_clears_everything(page):
    picker = page.picker
    assert picker.select_all.checkState() == Qt.CheckState.PartiallyChecked
    assert picker.count.text() == "1 sélectionné"
    picker.select_all.click()  # partly ticked -> everything
    assert ticked(page) == list(NAMES) and picker.select_all.checkState() == Qt.CheckState.Checked
    assert picker.count.text() == "4 sélectionnés"
    picker.select_all.click()  # everything -> nothing
    assert ticked(page) == [] and picker.select_all.checkState() == Qt.CheckState.Unchecked
    assert picker.count.text() == "0 sélectionné"


def test_the_search_and_the_language_filter_narrow_the_list_and_select_all_follows_them(page):
    picker = page.picker
    picker.search.setText("TECH")  # accents and case do not matter
    assert picker.visible_ids() == ["lead"]
    picker.search.setText("")
    picker.language_filter.setCurrentIndex(picker.language_filter.findData("English"))
    assert picker.visible_ids() == ["lead", "api"]
    picker.select_all.click()  # only the CVs shown
    assert ticked(page) == ["web", "lead", "api"]
    assert picker.select_all.checkState() == Qt.CheckState.Checked
    picker.language_filter.setCurrentIndex(0)  # « Toutes les langues »
    assert picker.visible_ids() == list(NAMES) and picker.select_all.checkState() == Qt.CheckState.PartiallyChecked
    picker.search.setText("zzz")
    assert picker.visible_ids() == [] and not picker.empty.isHidden() and not picker.select_all.isEnabled()
    assert ticked(page) == ["web", "lead", "api"]  # a filter never unticks what it hides
    assert "dont 3 hors de la liste affichée" in picker.count.text()


def test_each_row_has_the_language_as_a_badge_and_the_quality_mark_of_the_real_checks(page):
    assert [row.language for row in page.cv_rows.values()] == ["Français", "Français", "English", "English"]
    assert all("English" not in row.text() for row in page.cv_rows.values())  # the name is never doubled with the badge
    page.set_quality(
        {"web": "bloquant", "data": "ok"}, {"web": "• Le CV dépasse une page", "data": "Aucun problème détecté."}
    )
    assert page.cv_rows["web"].mark.state == "bloquant" and "dépasse" in page.cv_rows["web"].mark.toolTip()
    assert page.cv_rows["data"].mark.state == "ok" and page.cv_rows["lead"].mark.state == ""  # not checked yet


def test_the_list_keeps_the_ticks_when_the_cvs_change_and_select_cvs_shows_them_all(page):
    page.cv_rows["api"].setChecked(True)
    page.set_cvs({"api": "Architecte API", "new": "Nouveau"}, languages={"api": "English", "new": "Français"})
    assert ticked(page) == ["api"]  # the CV that was ticked is still there
    page.picker.search.setText("zzz")
    page.select_cvs(["new"])
    assert ticked(page) == ["new"] and page.picker.search.text() == "" and page.picker.visible_ids() == ["api", "new"]
    page.show_tab("history")
    page.select_cvs(["api"])
    assert page.tabs.value() == "new"  # « Exporter » from the library leads to the configuration


def test_the_two_tabs_switch_between_the_export_and_the_history(page):
    assert page.tabs.value() == "new" and page.stack.currentIndex() == 0
    page.tabs.buttons["history"].click()
    assert page.stack.currentIndex() == 1 and page.tabs.value() == "history"


def test_the_save_state_is_shown_and_the_save_is_offered_where_the_export_depends_on_it(page):
    asked = []
    page.save_requested.connect(lambda: asked.append(1))
    assert (
        page.save_state.text() == "Toutes les modifications sont enregistrées"
        and page.save_button.isHidden()
        and page.unsaved.isHidden()
    )
    page.set_saved(False)
    assert page.save_state.text() == "Modifications non enregistrées" and not page.save_button.isHidden()
    assert not page.unsaved.isHidden() and "ne sont pas enregistrées" in page.unsaved_text.text()
    page.unsaved_button.click()
    page.save_button.click()
    assert asked == [1, 1]
    assert page.export_button.isEnabled()  # the export holds what is typed: the save is a choice, not a condition
    page.set_saved(True)
    assert page.unsaved.isHidden() and page.save_button.isHidden()


def test_a_running_export_blocks_the_button_and_shows_the_progress(page):
    page.set_busy(True)
    assert not page.export_button.isEnabled() and page.export_button.text() == "Export en cours…"
    assert not page.progress.isHidden() and not page.save_button.isEnabled()
    page.set_busy(False)
    assert (
        page.export_button.isEnabled()
        and page.progress.isHidden()
        and page.export_button.text() == "Exporter 1 fichier"
    )
    page.set_status("C’est prêt !", "success")
    assert not page.status.isHidden() and page.status.text() == "C’est prêt !"
    page.set_status(" ")
    assert page.status.isHidden()


def test_the_final_blockers_turn_the_button_off_only_for_a_final_render(page):
    page.set_blockers([("Développeur web", ["il reste un point à confirmer"])])
    assert page.export_button.isEnabled()  # a draft is not refused
    page.set_final(True)
    assert not page.export_button.isEnabled() and "contrôle bloque" in page.reason.text()
    page.set_blockers([])
    assert page.export_button.isEnabled()


# ------------------------------------------------------------------------------------------------ history


@pytest.fixture
def files(tmp_path):
    for index, name in enumerate(
        ("CV_Ada_web_graphique.pdf", "CV_Ada_web_ATS.pdf", "CV_Ada_web_Word.docx", "CV_Éloïse_data_graphique.pdf")
    ):
        path = tmp_path / name
        path.write_bytes(b"x" * 2048)
        os.utime(path, (1_700_000_000 + index * 60, 1_700_000_000 + index * 60))
    return list_exports(tmp_path)


def test_the_history_lists_name_format_date_and_size_newest_first(page, files):
    page.set_files(files)
    rows = page.history.rows
    assert [row.file.path.name for row in rows][0] == "CV_Éloïse_data_graphique.pdf"
    assert page.history.count.text() == "4 fichiers"
    first = rows[0]
    assert first.file.format == "PDF graphique" and "2 Ko" in first.file.weight and "novembre 2023" in first.file.when
    assert [button.accessibleName() for button in page.open_buttons][0] == "Ouvrir CV_Éloïse_data_graphique.pdf"


def test_the_history_search_and_format_filter_combine(page, files):
    page.set_files(files)
    history = page.history
    history.search.setText("eloise")  # accents ignored
    history.redraw()
    assert [row.file.path.name for row in history.rows] == ["CV_Éloïse_data_graphique.pdf"]
    assert history.count.text() == "1 sur 4 fichiers"
    history.search.setText("")
    history.format_filter.setCurrentIndex(history.format_filter.findData("Word"))
    history.redraw()
    assert [row.file.path.name for row in history.rows] == ["CV_Ada_web_Word.docx"]
    history.search.setText("zzz")
    history.redraw()
    assert history.rows == [] and not history.empty.isHidden()
    history.clear_filters()
    assert len(history.rows) == 4


def test_a_history_file_opens_and_its_location_can_be_asked(page, files):
    page.set_files(files)
    opened, revealed = [], []
    page.open_requested.connect(opened.append)
    page.reveal_requested.connect(revealed.append)
    row = next(row for row in page.history.rows if row.file.path.suffix == ".docx")
    row.open_button.click()
    assert opened == [row.file.path]
    menu = row.more.menu()
    assert [action.text() for action in menu.actions() if action.text()] == [
        "Ouvrir",
        "Ouvrir l’emplacement",
        "Copier le chemin",
    ]
    next(action for action in menu.actions() if action.text() == "Ouvrir l’emplacement").trigger()
    assert revealed == [row.file.path]
    next(action for action in menu.actions() if action.text() == "Copier le chemin").trigger()
    from PySide6.QtGui import QGuiApplication

    assert QGuiApplication.clipboard().text() == str(row.file.path)


def test_the_filter_function_ignores_case_and_accents_and_the_empty_history_says_what_to_do(page, files):
    assert [f.path.name for f in filtered(files, "ÉLOÏSE")] == ["CV_Éloïse_data_graphique.pdf"]
    assert [f.path.name for f in filtered(files, "", "PDF ATS")] == ["CV_Ada_web_ATS.pdf"]
    page.set_files([])
    assert not page.history.empty.isHidden() and "Nouvel export" in page.history.empty.text()
    assert isinstance(HistoryRow, type)
