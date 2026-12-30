"""The integrated preview (offscreen, real Qt WebEngine): it shows the unsaved CV and never touches the workspace."""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from editor_helpers import name_box
from pypdf import PdfReader
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QBoxLayout, QLineEdit, QMessageBox

from seav import engine
from seav.preview import page_summary
from seav.window import PREVIEW, MainWindow


class FakeRenderer(QObject):
    """Records the jobs and answers only when the test says so (never inside `render`, like the real one)."""

    finished = Signal(bool, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.jobs: list[tuple[Path, Path]] = []
        self.closed = 0

    def render(self, html, pdf):
        self.jobs.append((Path(html), Path(pdf)))

    def close(self):
        self.closed += 1

    def answer(self, success=True, payload=None, pdf_bytes=None):
        _html, pdf = self.jobs[self._answered]
        self._answered += 1
        if success:
            pdf.write_bytes(pdf_bytes or BLANK_PDF)
        self.finished.emit(success, pdf if success else payload)

    _answered = 0


def _sheet_pdf(text: str = " ".join(engine.SECTION_LABELS.values())) -> bytes:
    """A one-page PDF whose text holds every section name: what the content check looks for in a real CV."""
    import io

    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(595, 842)
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            }
        )
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    content = DecodedStreamObject()
    content.set_data(f"BT /F1 12 Tf 40 780 Td ({text}) Tj ET".encode("cp1252", "replace"))
    page[NameObject("/Contents")] = writer._add_object(content)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


BLANK_PDF = _sheet_pdf()


@pytest.fixture
def win(qt_app, workspace):
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    window.opened, window.browsed = [], []
    window.open_path = lambda path: window.opened.append(path)
    window.open_in_browser = lambda html: window.browsed.append(html)
    yield window
    window.dirty = False
    window.close()


def snapshot(root: Path) -> dict[str, str]:
    """Every file of the workspace with its hash: a preview must leave this untouched."""
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def settled(win, pump):
    assert pump(lambda: not win.preview_page.rendering), "l’aperçu n’a pas fini"


def pdf_text(path: Path) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(path).pages)


# -- building and wording
def test_page_summary_wording():
    assert page_summary(1, 1) == ("1 page A4", "ok")
    assert page_summary(2, 3) == ("2 pages A4", "ok")
    text, level = page_summary(2, 1)
    assert level == "warn" and text.startswith("Dépasse : 2 pages — raccourcissez")
    assert "(maximum 2)" in page_summary(3, 2)[0]


def test_the_page_is_in_the_sidebar_and_builds_without_a_web_view(win):
    page = win.preview_page
    assert win.spaces[PREVIEW].isAncestorOf(page) and PREVIEW in win.nav_buttons
    assert win.nav_buttons[PREVIEW].accessibleName() == "Voir mon CV : Aperçu"
    assert [button.text() for button in page.segments.values()] == ["CV graphique", "CV ATS", "Comparer"]
    assert all(button.isCheckable() and button.accessibleName() for button in page.segments.values())
    assert page.group.exclusive() and page.segments["graphique"].isChecked()
    assert all(pane.view is None for pane in page.panes)  # Chromium starts at the first preview, not with the app
    assert page.refresh_button.text() == "Actualiser" and page.refresh_button.accessibleName()
    assert page.folder.is_dir() and not (engine.ROOT / "output").samefile(page.folder.parent)


def test_arrow_keys_switch_the_segments(win):
    win.show()
    page = win.preview_page
    page.renderer = FakeRenderer(page)  # no print needed here
    win.show_page(PREVIEW)
    page.segments["graphique"].setFocus()
    QTest.keyClick(page.segments["graphique"], Qt.Key.Key_Right)
    assert page.mode == "ats" and page.segments["ats"].isChecked()
    QTest.keyClick(page.segments["ats"], Qt.Key.Key_Right)
    assert page.mode == "compare"
    QTest.keyClick(page.segments["compare"], Qt.Key.Key_Left)
    assert page.mode == "ats"


def test_compare_stacks_the_two_cvs_on_a_narrow_page(win):
    from seav import preview

    page = win.preview_page
    page.renderer = FakeRenderer(page)
    page.set_mode("compare")
    win.resize(1240, 860)  # the usual size; the offscreen screen is smaller, which would shrink the window
    win.show()
    win.show_page(PREVIEW)
    QTest.qWait(50)
    assert page.width() > preview.STACK_BELOW and page._boxes.direction() == QBoxLayout.Direction.LeftToRight
    win.resize(900, 600)  # the smallest window: two CVs side by side would be about 290 px wide each
    QTest.qWait(50)
    assert page.width() < preview.STACK_BELOW and page._boxes.direction() == QBoxLayout.Direction.TopToBottom
    assert all(pane.minimumHeight() > 0 for pane in page.panes)  # the page scrolls instead of squashing them
    page.set_mode("ats")
    assert [pane.key for pane in page.panes if not pane.isHidden()] == ["ats"]
    assert page._boxes.direction() == QBoxLayout.Direction.LeftToRight  # one CV: always full width


# -- the real print and viewer
@pytest.mark.slow
def test_both_layouts_are_printed_in_the_temporary_folder(win, workspace, pump):
    page = win.preview_page
    page.set_mode("compare")
    win.preview()
    settled(win, pump)
    graphic, ats = page.panes
    assert graphic.pages == ats.pages == 1 and not graphic.error and not ats.error
    for pane in page.panes:
        assert pane.pdf is not None and pane.pdf.parent == page.folder and pane.pdf.is_file()
        assert not pane.pdf.is_relative_to(workspace)  # never in output/ or anywhere in the workspace
    assert "Graphique : 1 page A4" in page.status.text() and "ATS : 1 page A4" in page.status.text()
    assert page.status.property("level") == "ok"
    assert "Compétences" in pdf_text(ats.pdf)  # the ATS sheet, whatever the template of the version
    assert not list(workspace.glob("output/*.pdf")) and not list(workspace.glob("output/*.html"))


@pytest.mark.slow
def test_an_unsaved_edit_is_in_the_preview_and_nothing_is_written(win, workspace, pump):
    before = snapshot(workspace)
    name = name_box(win)
    assert isinstance(name, QLineEdit)
    name.setText("Zorglub Plume")
    assert win.dirty
    win.preview()
    settled(win, pump)
    pane = win.preview_page.panes[0]
    assert pane.pdf is not None and "zorglub" in pdf_text(pane.pdf).casefold()
    assert snapshot(workspace) == before  # no file written, none changed, no backup folder
    assert not any((workspace / "backups").iterdir())
    assert win.dirty and not win.opened and not win.browsed  # still unsaved, nothing opened outside


@pytest.mark.slow
def test_the_viewer_really_paints_the_pdf(win, pump):
    win.resize(1000, 700)
    win.show()
    win.preview()
    settled(win, pump)
    view = win.preview_page.panes[0].view
    assert view is not None and view.accessibleName().startswith("Aperçu")
    assert pump(lambda: view.page().url().fragment() != "" and not view.page().isLoading(), 30)

    def painted() -> bool:
        image = view.grab().toImage()
        light = sum(
            1
            for x in range(0, image.width(), 6)
            for y in range(0, image.height(), 6)
            if image.pixelColor(x, y).lightness() > 200
        )
        return light > 40  # the white sheet is on screen, not the empty grey of the viewer

    assert pump(painted, 30)
    assert view.url().fragment() == "toolbar=0&navpanes=0&view=FitH"


@pytest.mark.slow
def test_tab_leaves_the_viewers(win, qt_app, pump):
    win.resize(1240, 860)
    win.show()
    win.activateWindow()
    win.preview_page.set_mode("compare")
    win.preview()
    settled(win, pump)
    pump(lambda: False, 2.0)  # let the viewers load and swap (the two viewers of a pane take turns on screen)
    first, second = (pane.view for pane in win.preview_page.panes)

    def focus_in(view):
        view.setFocus()
        assert pump(lambda: view.isAncestorOf(qt_app.focusWidget()) or qt_app.focusWidget() is view, 5)

    def press(key):
        QTest.keyClick(qt_app.focusWidget(), key)

    focus_in(first)
    press(Qt.Key.Key_Tab)  # the next stop is the second CV...
    assert pump(lambda: second.isAncestorOf(qt_app.focusWidget()) or qt_app.focusWidget() is second, 5)
    press(
        Qt.Key.Key_Tab
    )  # ...then the actions (in the order they sit on screen): the keyboard is never kept inside the web view
    assert pump(lambda: qt_app.focusWidget() is win.preview_button, 5)
    focus_in(second)
    press(Qt.Key.Key_Backtab)
    assert pump(lambda: first.isAncestorOf(qt_app.focusWidget()) or qt_app.focusWidget() is first, 5)
    press(Qt.Key.Key_Backtab)
    assert pump(lambda: qt_app.focusWidget() is win.preview_page.refresh_button, 5)


@pytest.mark.slow
def test_closing_the_window_removes_the_temporary_folder(win, pump):
    page = win.preview_page
    folder = page.folder
    win.preview()
    settled(win, pump)
    assert folder.is_dir() and list(folder.glob("*.pdf"))
    win.dirty = False
    win.close()
    assert not folder.exists()


# -- failures
def test_a_render_error_is_written_in_the_page(win, monkeypatch):
    page = win.preview_page
    monkeypatch.setattr(
        engine, "render_html", lambda *a, **k: (_ for _ in ()).throw(ValueError("Une rubrique manque."))
    )
    win.preview()
    pane = page.panes[0]
    assert pane.error == "Une rubrique manque." and not page.rendering
    assert "Une rubrique manque." in pane.message.text() and "n’a pas pu être créé" in pane.message.text()
    assert pane.stack.currentWidget() is pane.message and pane.message.property("level") == "error"
    assert page.status.property("level") == "error" and "impossible" in page.status.text().lower()
    assert page.renderer.busy is False  # nothing was sent to the printer


def test_the_final_gate_applies_to_the_preview_like_to_the_export(win):
    win.final_box.setChecked(True)  # the starter still holds example data to replace
    win.preview()
    assert "Export final bloqué" in win.preview_page.panes[0].error


def test_a_print_failure_is_written_in_the_page(win):
    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    win.preview()
    fake.answer(False, "Débordement horizontal détecté dans le CV.")
    pane = page.panes[0]
    assert "Débordement horizontal" in pane.message.text() and pane.stack.currentWidget() is pane.message
    assert not page.rendering and page.status.property("level") == "error"
    assert not win.dirty


def test_the_preview_shows_what_the_cv_editor_holds_before_any_save(win):
    win.show_cv("generaliste")
    win.cv_editor.title_edit.setText("Titre pas encore enregistré")
    win.cv_editor.pages_combo.setCurrentIndex(2)
    request = win._preview_input()
    assert request.documents["cv"]["titre"] == "Titre pas encore enregistré"
    assert request.documents["cv"]["max_pages"] == 3


# -- never twice at once, never for nothing
@pytest.mark.slow
def test_requests_during_a_render_wait_and_only_the_latest_runs(win):
    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    page.refresh(force=True)
    page.refresh(force=True)
    page.refresh()
    assert len(fake.jobs) == 1 and page.render_count == 1 and page.rendering  # one print at a time
    fake.answer()
    assert len(fake.jobs) == 2 and page.render_count == 2  # the three requests became one more print
    fake.answer()
    assert not page.rendering and page.panes[0].pages == 1 and page.status.text() == "1 page A4"
    assert page.status.property("level") == "ok"


@pytest.mark.slow
def test_an_unchanged_cv_is_not_printed_again(win):
    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    page.refresh()
    fake.answer()
    page.refresh()
    page.refresh()
    assert len(fake.jobs) == 1
    page.refresh(force=True)  # the Actualiser button and F5
    assert len(fake.jobs) == 2
    fake.answer()
    name = name_box(win)
    name.setText("Autre Nom")
    page.refresh()
    assert len(fake.jobs) == 3  # an edit changes the HTML: printed
    fake.answer()
    page.set_mode("ats")  # the other format has never been printed
    assert len(fake.jobs) == 4 and fake.jobs[-1][0].name.startswith("ats-")
    fake.answer()
    page.set_mode("graphique")  # back to a format that is already up to date
    assert len(fake.jobs) == 4


@pytest.mark.slow
def test_too_many_pages_is_a_warning_not_an_error(win):
    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    page.refresh()
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(2):
        writer.add_blank_page(595, 842)
    with fake.jobs[0][1].open("wb") as stream:
        writer.write(stream)
    fake.finished.emit(True, fake.jobs[0][1])
    assert page.panes[0].pages == 2 and page.status.property("level") == "warn"
    assert page.status.text().startswith("Dépasse : 2 pages — raccourcissez")


def test_edits_redraw_after_a_quiet_second_and_only_while_visible(win):
    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    page._delay.setInterval(30)
    name = name_box(win)
    win.show()
    name.setText("Pendant que je suis ailleurs")  # the page is not on screen: nothing is drawn
    QTest.qWait(150)
    assert fake.jobs == []
    win.show_page(PREVIEW)
    QTest.qWait(100)  # shown: drawn once
    assert len(fake.jobs) == 1
    fake.answer()
    name.setText("Pendant que je regarde")
    name.setText("Pendant que je regarde encore")  # one quiet period for the two keystrokes
    QTest.qWait(200)
    assert len(fake.jobs) == 2
    fake.answer()
    win.version_combo.setCurrentIndex(win.version_combo.findData("web"))  # another version: redrawn too
    QTest.qWait(200)
    assert len(fake.jobs) == 3
    assert page._delay.interval() == 30 and page.mode == "graphique"


def test_undo_redraws_too(win):
    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    page._delay.setInterval(30)
    win.show()
    win.show_page(PREVIEW)
    QTest.qWait(100)
    fake.answer()
    name = name_box(win)
    name.setText("Un essai")
    win._commit_history()
    QTest.qWait(150)
    fake.answer()
    win.undo()
    QTest.qWait(150)
    assert len(fake.jobs) == 3


# -- the window around it
def test_the_preview_action_opens_the_page_without_saving_or_browsing(win):
    page = win.preview_page
    page.renderer = FakeRenderer(page)
    before = snapshot(engine.ROOT)
    win.preview()
    assert win.stack.currentWidget() is win.spaces[PREVIEW] and win.nav_buttons[PREVIEW].isChecked()
    assert "tel qu’il sera exporté" in win.status.text() and win.status.property("level") == "success"
    assert snapshot(engine.ROOT) == before and not win.dirty and not win.browsed


def test_f5_and_the_button_force_a_refresh(win):
    from PySide6.QtGui import QShortcut

    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    win.show()
    win.show_page(PREVIEW)
    QTest.qWait(50)
    fake.answer()
    page.refresh_button.click()
    assert len(fake.jobs) == 2
    fake.answer()
    f5 = next(s for s in page.findChildren(QShortcut) if s.key().toString() == "F5")
    f5.activated.emit()
    assert len(fake.jobs) == 3


@pytest.mark.slow
def test_the_zoom_opens_the_pdf_again_at_that_size_and_prints_nothing(win, pump):
    from seav.preview import FIT_PAGE, FIT_WIDTH, viewer_fragment

    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    win.resize(1100, 700)
    win.show()
    win.show_page(PREVIEW)
    QTest.qWait(50)
    fake.answer()
    pane = page.panes[0]
    assert pump(lambda: pane._front is not None, 30)
    assert page.zoom_box.currentData() == FIT_WIDTH and "view=FitH" in viewer_fragment(FIT_WIDTH)
    page.zoom_box.setCurrentIndex(page.zoom_box.findData(150))
    assert len(fake.jobs) == 1 and all(p.zoom == 150 for p in page.panes)  # same PDF, no new print
    assert pump(lambda: pane._front.zoom == 150, 30)
    assert pane._front.view.url().fragment().endswith("zoom=150") and viewer_fragment(150).endswith("zoom=150")
    page.zoom_box.setCurrentIndex(page.zoom_box.findData(FIT_PAGE))  # « Page entière »
    assert pump(lambda: pane._front.zoom == FIT_PAGE, 30)
    assert pane._front.view.url().fragment().endswith("view=Fit") and "Page entière" in page.zoom_box.itemText(1)
    page.zoom_box.setCurrentIndex(page.zoom_box.findData(FIT_WIDTH))  # back to a zoom this viewer pair has had before
    assert pump(lambda: pane._front.zoom == FIT_WIDTH, 5)  # not after the 8 s of the watchdog: a new address each time
    assert pane._front.view.url().fragment().endswith("view=FitH")
    assert len(fake.jobs) == 1


def test_ctrl_wheel_and_the_keys_zoom_the_preview_to_any_percent(win):
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent

    from seav.preview import FIT_WIDTH, ZOOM_MAX

    page, pane = win.preview_page, win.preview_page.panes[0]
    steps = []
    pane.wheel_zoom.connect(steps.append)

    def wheel(modifier, delta):
        point = QPointF(5, 5)
        return QWheelEvent(
            point,
            point,
            QPoint(),
            QPoint(0, delta),
            Qt.MouseButton.NoButton,
            modifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )

    assert pane.eventFilter(pane, wheel(Qt.KeyboardModifier.ControlModifier, 120)) is True  # swallowed: the page zooms
    assert pane.eventFilter(pane, wheel(Qt.KeyboardModifier.ControlModifier, -120)) is True
    assert pane.eventFilter(pane, wheel(Qt.KeyboardModifier.NoModifier, 120)) is False  # a plain wheel scrolls
    assert steps == [1, -1]
    page.zoom_by(1)  # from a fitted zoom: from 100 %
    assert page.zoom_box.currentData() == 110 and page.zoom_box.currentText() == "110 %"
    page.zoom_by(1)
    assert page.zoom_box.currentData() == 120 and page.zoom_box.findData(110) < 0  # one custom entry, not a pile
    page.zoom_box.setCurrentIndex(page.zoom_box.findData(100))
    page.zoom_by(-1)
    assert all(p.zoom == 90 for p in page.panes)
    page.set_zoom(ZOOM_MAX)
    page.zoom_by(1)
    assert page.zoom_box.currentData() == ZOOM_MAX  # the ceiling holds
    page.set_zoom(FIT_WIDTH)
    assert page.zoom_box.currentData() == FIT_WIDTH


def test_the_guides_are_for_the_preview_only(win):

    cv = "web"
    plain = engine.render_html(cv, final=False)
    drawn = engine.render_html(cv, final=False, guides=True)
    assert engine.GUIDES_CSS not in plain and engine.GUIDES_CSS in drawn
    page = win.preview_page
    assert page.guides is False
    page.guides_box.setChecked(True)
    assert page.guides is True


def test_the_browser_action_lives_in_the_file_menu(win):
    names = [action.text() for action in win.menu_actions]
    assert "Ouvrir dans le navigateur" in names and any(name.startswith("Aperçu") for name in names)
    next(a for a in win.menu_actions if a.text() == "Ouvrir dans le navigateur").trigger()
    assert win.browsed and win.browsed[0].suffix == ".html" and "navigateur" in win.status.text()


def test_the_tab_order_reaches_the_preview_controls(win):
    chain = win.preview_page.focus_widgets()
    assert chain[0] is win.preview_page.segments["graphique"] and chain[1] is win.preview_page.refresh_button
    assert isinstance(win._box(QMessageBox.Icon.Information, "", ""), SimpleNamespace)


# -- what the review of the preview found
@pytest.mark.slow
def test_a_section_cut_off_by_the_sheet_is_told_in_the_preview(win):
    """The export refuses a CV whose section is missing from the PDF: the preview must not say all is well."""
    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    page.refresh()
    labels = [label for label in engine.SECTION_LABELS.values() if label != "Projets"]
    fake.answer(pdf_bytes=_sheet_pdf(" ".join(labels)))
    assert page.panes[0].missing == ["Projets"]
    assert page.status.property("level") == "warn"
    assert "Projets n’apparaît pas dans le PDF" in page.status.text()


def test_an_engine_failure_is_told_as_such_and_tried_again_at_the_next_refresh(win):
    from seav import pdf_engine

    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    page.refresh()
    fake.answer(False, pdf_engine.MESSAGE_ENGINE)
    text = page.panes[0].message.text()
    assert "Actualiser" in text and "Corrigez ce point" not in text  # nothing the person can correct
    assert "Aperçu" not in text and "enregistré" not in text  # the export's advice does not fit the preview
    page.refresh()  # not forced: a failed print is not remembered as done
    assert len(fake.jobs) == 2


def test_a_content_failure_names_the_format_and_is_not_printed_again(win):
    from seav import pdf_engine

    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    page.set_mode("ats")
    fake.answer(False, pdf_engine.MESSAGE_OVERFLOW)
    text = page.panes[1].message.text()
    assert "CV ATS" in text and "Corrigez ce point" in text
    page.refresh()
    assert len(fake.jobs) == 1  # same HTML, same overflow


def test_changing_the_version_redraws_at_once(win):
    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    win.show()
    win.show_page(PREVIEW)
    QTest.qWait(50)
    fake.answer()
    win.version_combo.setCurrentIndex(win.version_combo.findData("web"))
    assert len(fake.jobs) == 2 and page.rendering  # no second of waiting: a choice is not typing
    fake.answer()
    win.final_box.setChecked(True)  # the starter holds example data: the final gate answers at once, in the page
    assert "Export final bloqué" in page.panes[0].error


def test_a_render_asked_for_another_cv_is_dropped_and_the_newest_wins(win):
    """The CV is changed while the previous one is still being printed: the late print is never put on screen."""
    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    win.show()
    win.show_page(PREVIEW)
    QTest.qWait(50)
    first = win.version_combo.currentData()
    other = next(i for i in range(win.version_combo.count()) if win.version_combo.itemData(i) != first)
    win.version_combo.setCurrentIndex(other)  # asked while the first one is printing
    pane = page.panes[0]
    fake.answer()  # the answer for the first CV arrives late
    assert pane.pdf is None and pane.view is None  # nothing shown
    assert page.rendering and len(fake.jobs) == 2  # the newest CV is now being printed
    assert not fake.jobs[0][1].exists()


def test_another_cv_replaces_the_previous_one_with_a_message_not_the_old_page(win):
    """Under the name of the new CV the old one is never left on screen: the pane says it is being prepared."""
    from PySide6.QtWidgets import QWidget

    from seav.preview import WAITING, Slot

    page = win.preview_page
    page.renderer = fake = FakeRenderer(page)
    page.renderer.finished.connect(page._on_printed)
    win.show()
    win.show_page(PREVIEW)
    QTest.qWait(50)
    fake.answer(success=False, payload="x")  # settle the first request without opening a viewer
    pane = page.panes[0]
    view = QWidget()
    pane.layers.addWidget(view)
    pane._front = pane._target = Slot(view, [], None, None, "an-other-cv", "sig")
    pane.cv, pane.pdf = "an-other-cv", fake.jobs[0][1]
    pane.stack.setCurrentWidget(pane.viewers)
    page.refresh(force=True)
    assert pane.stack.currentWidget() is pane.message and pane.message.text() == WAITING
    assert pane._front is None and pane.cv == ""


@pytest.mark.slow
def test_a_resize_covers_the_real_viewer_with_the_last_picture_and_uncovers_it(win, pump):
    from seav.preview import SETTLE_MS

    pane = open_preview(win, pump)
    assert pump(lambda: pane._shot is not None, 40)  # the viewer has painted: a picture of it was taken
    assert pane._shot_backdrop.isValid()
    win.resize(1000, 640)
    QTest.qWait(50)
    assert pane._veil.isVisible() and pane._veil.picture is pane._shot
    assert pump(lambda: not pane._veil.isVisible(), SETTLE_MS / 1000 + 5)


@pytest.mark.slow
def test_each_mode_shows_its_own_cv_and_a_fast_succession_ends_on_the_last_one(win, pump):
    """Graphique, ATS, Comparer in a row: the last choice is what is shown, every pane with a document of its own."""
    page = win.preview_page
    open_preview(win, pump)
    for mode in ("ats", "compare", "graphique", "compare"):
        page.set_mode(mode)
    settled(win, pump)
    assert pump(
        lambda: all(pane.view is not None and pane.stack.currentWidget() is pane.viewers for pane in page.panes), 40
    )
    assert page.mode == "compare" and all(pane.isVisibleTo(page) for pane in page.panes)
    assert {pane.key: pane.cv for pane in page.panes} == {
        "graphique": win.version_combo.currentData(),
        "ats": win.version_combo.currentData(),
    }


def test_old_session_folders_are_removed_and_recent_ones_kept(tmp_path):
    import os
    import time

    from seav.preview import remove_stale_folders

    old, recent, other = (tmp_path / name for name in ("seav-apercu-OLD", "seav-apercu-NEW", "autre"))
    for folder in (old, recent, other):
        folder.mkdir()
        (folder / "cv.pdf").write_bytes(b"x")
    long_ago = time.time() - 3 * 86400
    os.utime(old, (long_ago, long_ago))
    os.utime(other, (long_ago, long_ago))
    remove_stale_folders(tmp_path)
    assert not old.exists() and recent.exists() and other.exists()  # only our folders, only the old ones


def open_preview(win, pump):
    win.resize(1100, 700)
    win.show()
    win.preview()
    settled(win, pump)
    pane = win.preview_page.panes[0]
    assert pump(lambda: pane._front is not None, 30)
    return pane


@pytest.mark.slow
def test_the_screen_keeps_the_old_cv_while_a_changed_one_loads(win, pump):
    """A refresh of an edited CV loads the new PDF in the other viewer: the pane never goes back to its message."""
    pane = open_preview(win, pump)
    first = pane._front
    next(iter(win.cvs.values()))["titre"] = "Un autre titre, pour que le PDF change"
    win.preview_page.refresh(force=True)
    seen_message = []
    assert pump(lambda: seen_message.append(pane.stack.currentWidget() is pane.message) or pane._front is not first, 30)
    assert not any(seen_message)  # swapped once the new one had loaded, never blank in between
    assert pane.stack.currentWidget() is pane.viewers and len(pane._slots) == 2
    assert pane.layers.currentWidget() is pane._front.view


@pytest.mark.slow
def test_an_identical_cv_is_not_loaded_again_so_the_reader_keeps_place_and_zoom(win, pump):
    """« Actualiser » on a CV that draws the same thing: the viewer is left alone (a new document would open at the top)."""
    pane = open_preview(win, pump)
    first, shown = pane._front, pane.pdf
    win.preview_page.refresh(force=True)
    settled(win, pump)
    QTest.qWait(600)  # the time a swap would have taken
    assert pane._front is first and pane.pdf == shown and pane.layers.currentWidget() is first.view
    assert [path.name for path in win.preview_page.folder.glob("graphique-*.pdf")] == [shown.name]  # no leftover print
    assert win.preview_page.status.text().endswith("1 page A4") or "page" in win.preview_page.status.text()


@pytest.mark.slow
def test_a_viewer_cannot_be_sent_to_another_file(win, pump):
    """A link in a CV pointing at file:///… would otherwise take the viewer to any file of the computer."""
    from PySide6.QtCore import QUrl

    win.resize(1100, 700)
    win.show()
    win.preview()
    settled(win, pump)
    pane = win.preview_page.panes[0]
    assert pump(lambda: pane._front is not None, 30)
    other = win.preview_page.folder / "autre.txt"
    other.write_text("secret", encoding="utf-8")
    pane._front.view.page().load(QUrl.fromLocalFile(str(other)))
    assert pump(lambda: any("autre.txt" in url for url in pane._front.interceptor.blocked), 15)
