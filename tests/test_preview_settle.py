"""The preview pane keeps what is on screen readable and in place (offscreen, no web view: plain widgets stand in for
the viewers). A viewer that has just been resized paints late, and a new PDF opens at the top: neither is shown."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from seav import engine
from seav.preview import FIT_PAGE, FIT_WIDTH, SETTLE_MS, Pane, Slot, Veil, viewer_fragment


def pdf_bytes(date: str) -> bytes:
    return (
        b"%PDF-1.4\n1 0 obj << /Type /Catalog /CreationDate (D:" + date.encode() + b") >> endobj\n"
        b"trailer << /ID [<aa><bb>] >>\n%%EOF\n" + b"/ModDate (D:" + date.encode() + b")"
    )


@pytest.fixture
def pane(qt_app):
    widget = Pane("graphique", "visuel", "CV graphique", "Graphique")
    widget.resize(500, 400)
    widget.show()
    widget.stack.setCurrentWidget(widget.viewers)
    yield widget
    widget.close()


def on_screen(pane: Pane, tmp_path: Path, cv: str = "a", zoom: int = FIT_WIDTH) -> Slot:
    """A viewer showing the PDF of `cv` (a plain widget stands in for the web view)."""
    pdf = tmp_path / "shown.pdf"
    pdf.write_bytes(pdf_bytes("20261229010101"))
    view = QWidget()
    pane.layers.addWidget(view)
    slot = Slot(view, [], None, pdf, cv, engine.pdf_signature(pdf), zoom)
    pane._slots.append(slot)
    pane._front = pane._target = slot
    pane.pdf, pane.cv, pane.signature, pane.zoom = pdf, cv, slot.signature, zoom
    return slot


def test_two_prints_of_the_same_cv_have_the_same_signature_and_an_edit_does_not(tmp_path):
    first, second, edited = (tmp_path / name for name in ("1.pdf", "2.pdf", "3.pdf"))
    first.write_bytes(pdf_bytes("20261229010101"))
    second.write_bytes(pdf_bytes("20261229235959"))  # printed later: other dates and file id, same drawing
    edited.write_bytes(pdf_bytes("20261229010101") + b"/Contents (une autre ligne)")
    assert engine.pdf_signature(first) == engine.pdf_signature(second) != engine.pdf_signature(edited)


def test_a_print_that_draws_what_is_on_screen_is_dropped_and_the_viewer_stays(pane, tmp_path):
    front = on_screen(pane, tmp_path)
    again = tmp_path / "again.pdf"
    again.write_bytes(pdf_bytes("20261229235959"))
    pane.show_pdf(again, 1, "a")
    assert pane._front is front and pane._target is front and pane.pdf == front.pdf
    assert not again.exists() and front.pdf.exists()  # nothing left behind, the shown file is untouched


def test_the_zoom_pages_and_the_whole_sheet_have_their_own_open_parameters():
    assert "view=FitH" in viewer_fragment(FIT_WIDTH)
    assert viewer_fragment(FIT_PAGE).endswith("view=Fit")  # « Page entière »
    assert viewer_fragment(125).endswith("zoom=125")


def test_an_old_render_never_replaces_the_newest(pane, tmp_path):
    old = on_screen(pane, tmp_path)
    pane._front = None
    pane._target = old
    token = pane._token
    pane._token += 1  # a newer PDF was asked for after this one
    pane._reveal(old, token)
    assert pane._front is None  # the late answer is ignored


def test_a_new_viewer_waits_until_the_pane_has_stopped_changing_size(pane, pump, tmp_path):
    new = on_screen(pane, tmp_path)
    pane._front = None
    pane._moved = time.monotonic()  # the pane has just been resized
    pane._reveal(new, pane._token)
    assert pane._front is None
    assert pump(lambda: pane._front is new, SETTLE_MS / 1000 + 3)


def test_a_resize_hides_the_viewer_behind_the_last_picture_until_it_has_settled(pane, pump, tmp_path):
    on_screen(pane, tmp_path)
    shot = QPixmap(80, 60)
    shot.fill(QColor("white"))
    pane._shot, pane._shot_backdrop = shot, QColor("white")
    pane.resize(300, 380)
    QTest.qWait(30)
    assert pane._veil.isVisible() and pane._veil.geometry() == pane.viewers.rect()
    assert pump(lambda: not pane._veil.isVisible(), SETTLE_MS / 1000 + 3)


def test_the_veil_scales_the_picture_the_way_the_viewer_will(qt_app):
    holder = QWidget()
    veil = Veil(holder)
    veil.resize(200, 200)
    red, blue = QColor("red"), QColor("blue")
    picture = QPixmap(100, 50)
    picture.fill(red)

    def painted(zoom: int):
        veil.cover(picture, zoom, blue)
        return veil.grab().toImage()

    width = painted(FIT_WIDTH)  # follows the new width, from the top: 200 x 100
    assert width.pixelColor(100, 50) == red and width.pixelColor(100, 150) == blue
    page = painted(FIT_PAGE)  # the whole sheet, centred: 200 x 100 from y = 50
    assert page.pixelColor(100, 10) == blue and page.pixelColor(100, 100) == red
    fixed = painted(100)  # a fixed zoom keeps its scale: 100 x 50, centred on the width
    assert fixed.pixelColor(100, 25) == red and fixed.pixelColor(10, 25) == blue
    holder.deleteLater()


class LatePaint(QWidget):
    """Stands in for a PDF viewer: one flat dark area until `painted`, then a page."""

    painted = False

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#222"))
        if self.painted:
            painter.fillRect(self.rect().adjusted(10, 10, -10, -10), QColor("white"))


def test_a_viewer_that_has_just_been_shown_stays_behind_the_veil_until_it_has_painted(pane, pump, tmp_path):
    new = on_screen(pane, tmp_path, "b")
    new.view = LatePaint()
    pane.layers.addWidget(new.view)
    pane._front = None
    pane._veil.cover(None, FIT_WIDTH, QColor("black"), "Je prépare…")  # what `show_pdf` puts there for a first PDF
    pane._reveal(new, pane._token, force=True)
    assert pane._front is new and pane._veil.isVisible()
    QTest.qWait(3 * 60)
    assert pane._veil.isVisible()  # still the dark area underneath: not shown
    new.view.painted = True
    new.view.update()
    assert pump(lambda: not pane._veil.isVisible(), 3)


def test_the_veil_stays_above_the_viewer_that_replaces_the_one_on_screen(pane, pump, tmp_path):
    """Showing a viewer raises it: without care it would hide the veil, and the unpainted viewer would be seen."""
    on_screen(pane, tmp_path)
    shot = QPixmap(80, 60)
    shot.fill(QColor("white"))
    pane._shot, pane._shot_backdrop = shot, QColor("white")
    new = on_screen(pane, tmp_path)
    new.view = LatePaint()
    pane.layers.addWidget(new.view)
    pane._front = pane._slots[0]
    pane._reveal(new, pane._token, force=True)
    assert pane._front is new and pane._veil.isVisible()
    assert pane.viewers.children()[-1] is pane._veil  # last child = on top
    new.view.painted = True
    new.view.update()
    assert pump(lambda: not pane._veil.isVisible(), 3)
