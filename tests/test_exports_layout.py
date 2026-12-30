"""The Exports page adapts to the width of the window and folds its long parts (offscreen, no window needed)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from seav import checks
from seav.exports_history import list_exports, list_pdfs
from seav.exports_page import ExportsPage
from seav.quality_panel import PanelSection

NAMES = {"alpha": "Alpha", "beta": "Beta"}


@pytest.fixture
def page(qt_app):
    widget = ExportsPage(NAMES)
    widget.show()
    yield widget
    widget.close()


def resized(page: ExportsPage, width: int) -> None:
    page.resize(width, 700)
    QTest.qWait(30)  # (the layout settles in a few rounds of events)


def left_of(page: ExportsPage, card) -> int:
    return card.mapTo(page, QPoint(0, 0)).x()


def report(severity: str) -> list[PanelSection]:
    finding = checks.Finding("id", severity, checks.TOUS, "Un point", "Pourquoi.", "Comment.", None)
    return [PanelSection("", [finding])]


def test_the_two_panels_sit_side_by_side_at_sixty_forty_when_wide_and_one_over_the_other_when_narrow(page):
    resized(page, 1400)
    assert page.panels.wide
    assert left_of(page, page.cvs_card) < left_of(page, page.config_card)
    share = page.cvs_card.width() / (page.cvs_card.width() + page.config_card.width())
    assert 0.55 <= share <= 0.65
    assert page.cvs_card.height() == page.config_card.height()  # panels of the same height
    resized(page, 600)
    assert not page.panels.wide
    assert left_of(page, page.cvs_card) == left_of(page, page.config_card) == 0
    assert page.config_card.width() == page.cvs_card.width()  # nothing wider than the page, nothing cut


def test_the_checks_card_is_folded_until_something_blocks_the_export(page):
    card = page.controls_card
    assert card.toggle is not None and not card.toggle.isChecked()
    page.quality.set_report(report(checks.A_VERIFIER))
    assert not card.toggle.isChecked() and "1 à vérifier" in page.banner.text() and page.banner.level == "a_verifier"
    # folded, the banner still says how the checks went
    assert page.export_button.isEnabled()  # a piece of advice never stops an export
    page.quality.set_report(report(checks.BLOQUANT))
    assert card.toggle.isChecked() and page.banner.level == "bloquant"
    assert not page.export_button.isEnabled() and "contrôle bloque" in page.reason.text()
    card.toggle.setChecked(False)  # the user folds it again: the same blocker does not reopen it
    page.quality.set_report(report(checks.BLOQUANT))
    assert not card.toggle.isChecked()
    page.quality.set_report(report(checks.A_VERIFIER))
    assert page.export_button.isEnabled() and page.reason.isHidden()


def test_the_banner_says_the_cvs_are_ready_when_the_checks_found_nothing(page):
    page.quality.set_report([PanelSection("Alpha", [])])
    assert page.banner.level == "ok" and page.banner.text() == "1 CV prêt à être exporté"
    page.quality.set_report([PanelSection("Alpha", []), PanelSection("Beta", [])])
    assert page.banner.text() == "2 CV prêts à être exportés"


def test_the_cv_rows_are_reachable_with_the_keyboard_after_the_list_changed(page):
    page.set_cvs({"alpha": "Alpha", "gamma": "Gamma"})
    box = page.cv_rows["gamma"].box
    assert box.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert not box.isChecked()
    QTest.keyClick(box, Qt.Key.Key_Space)
    assert page.selection().cv_ids == ["alpha", "gamma"]


def test_the_buttons_stay_inside_the_page_at_every_width(page):
    for width in (1240, 700, 480):
        resized(page, width)
        button = page.export_button
        assert button.mapTo(page, QPoint(0, 0)).x() + button.width() <= page.width(), width


def test_a_long_cv_name_is_shortened_in_its_row_and_kept_whole_in_the_tooltip(qt_app):
    # long enough to overflow the three lines of a row whatever the font (the style sheet of earlier tests changes it)
    name = "CV très spécifique pour une candidature à un poste de direction technique et stratégique du numérique " * 3
    widget = ExportsPage({"long": name}, languages={"long": "Français"})
    widget.resize(700, 700)
    widget.show()
    row = widget.cv_rows["long"]
    for _ in range(40):  # the layout settles in a few rounds of events (more when the machine is busy)
        QTest.qWait(30)
        if row.label.toolTip():
            break
    assert row.text() == name and name in row.label.toolTip()
    assert QLabel.text(row.label).endswith("…")  # what is drawn is shortened, never wider than the row
    assert row.label.width() <= row.width()
    assert name in row.box.accessibleName()
    widget.close()


def test_the_exported_files_are_the_pdf_and_the_word_files_with_their_format(page, tmp_path):
    for name in (
        "CV_Ada_web_graphique.pdf",
        "CV_Ada_web_ATS_1.pdf",
        "CV_Ada_web_Word.docx",
        "CV_Ada_old.pdf",
        "CV_Ada_web_graphique.pending.pdf",  # half written: not a file of the user
        "notes.txt",
    ):
        (tmp_path / name).write_bytes(b"x" * 2048)
    files = list_exports(tmp_path)
    assert sorted(file.path.name for file in files) == [
        "CV_Ada_old.pdf",
        "CV_Ada_web_ATS_1.pdf",
        "CV_Ada_web_Word.docx",
        "CV_Ada_web_graphique.pdf",
    ]
    formats = {file.path.name: file.format for file in files}
    assert formats["CV_Ada_web_ATS_1.pdf"] == "PDF ATS" and formats["CV_Ada_web_graphique.pdf"] == "PDF graphique"
    assert formats["CV_Ada_web_Word.docx"] == "Word" and formats["CV_Ada_old.pdf"] == "PDF"
    assert all(file.detail.startswith(file.format) and "2 Ko" in file.detail for file in files)
    assert all(file.path.suffix == ".pdf" for file in list_pdfs(tmp_path))  # the Accueil button counts PDFs only
    page.set_files(files)
    assert "Ouvrir CV_Ada_web_Word.docx" in [button.accessibleName() for button in page.open_buttons]
