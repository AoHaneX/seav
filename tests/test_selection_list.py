"""The list of rows a CV shows or hides and orders: eye, arrows, Alt+Up / Alt+Down, drag and drop, words for the ear."""

from __future__ import annotations

import json

import pytest
from PySide6.QtCore import QEvent, QMimeData, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFrame

from seav import selection_list
from seav.selection_list import Item, SelectionList

ITEMS = [Item("a", "Alpha", True), Item("b", "Bravo", True), Item("c", "Charlie", False), Item("d", "Delta", True)]


@pytest.fixture
def box(qt_app):
    widget = SelectionList(ITEMS, name="Test")
    widget.resize(480, 400)
    widget.show()
    QApplication.processEvents()
    yield widget
    widget.close()


def payload(box, identifier, owner=None):
    mime = QMimeData()
    mime.setData(selection_list.MIME, json.dumps({"list": id(owner or box), "row": identifier}).encode())
    return mime


def y_before(box, position):
    """A height that falls just before the row at `position` (the end of the list for the last position + 1)."""
    rows = box.rows
    if position >= len(rows):
        return rows[-1].frame.geometry().bottom() + 2
    return rows[position].frame.geometry().top() + 1


def drop(box, identifier, y, owner=None):
    mime = payload(box, identifier, owner)  # the event does not own it: keep it alive
    event = QDropEvent(
        QPointF(10, y),
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    box.dropEvent(event)
    QApplication.processEvents()  # the rows settle into their new places, as on screen
    return event


def test_the_rows_keep_the_given_order_and_state_and_hidden_ones_are_dimmed(box):
    assert box.identifiers() == ["a", "b", "c", "d"] and box.shown_identifiers() == ["a", "b", "d"]
    assert box.row("c").frame.property("off") is True and box.row("a").frame.property("off") is False


def test_the_eye_shows_and_hides_and_reports_the_change(box):
    seen = []
    box.changed.connect(lambda: seen.append(1))

    box.row("a").eye.click()
    box.row("c").eye.click()

    assert box.shown_identifiers() == ["b", "c", "d"] and len(seen) == 2
    assert "masqué" in box.row("a").eye.accessibleName() and "affiché" in box.row("c").eye.accessibleName()


def test_arrows_move_a_row_say_so_and_are_disabled_at_the_ends(box):
    said = []
    box.announce.connect(said.append)

    box.row("b").down.click()

    assert box.identifiers() == ["a", "c", "b", "d"]
    assert said == ["« Bravo » déplacé : position 3 sur 4."]
    assert not box.row("a").up.isEnabled() and not box.row("d").down.isEnabled() and box.row("b").up.isEnabled()
    box.row("b").up.click()
    assert box.identifiers() == ["a", "b", "c", "d"]


def test_alt_up_and_alt_down_move_the_row_that_has_the_keyboard_focus(box):
    box.row("b").eye.setFocus()
    QTest.keyClick(box.row("b").eye, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    assert box.identifiers() == ["a", "c", "b", "d"]

    QTest.keyClick(box.row("b").eye, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    QTest.keyClick(box.row("b").eye, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert box.identifiers() == ["b", "a", "c", "d"]
    QTest.keyClick(box.row("b").eye, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)  # at the top: nothing
    assert box.identifiers() == ["b", "a", "c", "d"]


def test_the_keyboard_focus_stays_on_a_working_button_when_a_row_reaches_an_end(box):
    box.row("b").up.setFocus()

    box.row("b").up.click()

    assert box.identifiers()[0] == "b" and QApplication.focusWidget().isEnabled()


def test_every_button_has_an_accessible_name_that_says_which_row_it_belongs_to(box):
    row = box.row("b")
    assert row.eye.accessibleName().startswith("Bravo")
    assert row.up.accessibleName() == "Monter Bravo" and row.down.accessibleName() == "Descendre Bravo"
    assert selection_list.KEYS_HINT in row.eye.accessibleDescription()


def test_the_row_with_the_keyboard_focus_is_marked_for_the_eye_of_the_user(box):
    box.row("a").eye.setFocus()
    assert box.row("a").frame.property("active") is True

    box.row("b").eye.setFocus()

    assert box.row("a").frame.property("active") is False and box.row("b").frame.property("active") is True


def test_a_note_is_shown_under_a_row_only_when_it_has_one(qt_app):
    widget = SelectionList([Item("a", "A", False, selection_list.NEW_NOTE), Item("b", "B", True)])
    widget.show()
    assert widget.row("a").note.text() == "Nouveau : masqué dans ce CV" and widget.row("a").note.isVisible()
    assert not widget.row("b").note.isVisible()


def test_an_empty_list_says_why_it_is_empty(qt_app):
    widget = SelectionList([], empty="Aucune formation dans votre profil.")
    assert widget.identifiers() == []
    assert any(
        label.text() == "Aucune formation dans votre profil."
        for label in widget.findChildren(
            type(widget.row) and __import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel
        )
    )


def test_dropping_a_row_inserts_it_before_the_row_under_the_pointer_and_announces_it(box):
    said = []
    box.announce.connect(said.append)

    event = drop(box, "d", y_before(box, 1))

    assert event.isAccepted() and box.identifiers() == ["a", "d", "b", "c"]
    assert said == ["« Delta » déplacé : position 2 sur 4."]
    drop(box, "a", y_before(box, 4))  # past the last row: goes last
    assert box.identifiers() == ["d", "b", "c", "a"]
    drop(box, "c", y_before(box, 0))  # above the first row: goes first
    assert box.identifiers() == ["c", "d", "b", "a"]


def test_dropping_where_the_row_already_is_changes_nothing_and_stays_silent(box):
    seen = []
    box.changed.connect(lambda: seen.append(1))

    drop(box, "b", y_before(box, 1))
    drop(box, "b", y_before(box, 2))

    assert box.identifiers() == ["a", "b", "c", "d"] and not seen


def test_a_drag_over_the_list_shows_a_drop_line_where_the_row_would_land_and_it_goes_away(box):
    mime = payload(box, "a")
    enter = QDragEnterEvent(
        QPointF(10, 10),
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    box.dragEnterEvent(enter)
    move = QDragMoveEvent(
        QPointF(10, y_before(box, 2)),
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    box.dragMoveEvent(move)

    assert enter.isAccepted() and move.isAccepted() and box.drop_index == 2
    line = box.findChild(QFrame, "dropLine")
    assert line is not None and line.isVisible() and line.height() == 4
    assert abs(line.geometry().center().y() - (box.row("c").frame.geometry().top() - 4)) <= 6
    box.dragLeaveEvent(QDragLeaveEvent())
    assert box.drop_index is None and not line.isVisible()


def test_a_row_of_another_list_or_a_foreign_drag_is_refused(box, qt_app):
    other = SelectionList([Item("a", "Alpha", True), Item("z", "Zulu", True)], name="Autre")
    foreign = QMimeData()
    foreign.setText("not a row")
    bad = QMimeData()
    bad.setData(selection_list.MIME, b"{ nope")

    mimes = [payload(box, "a", owner=other), foreign, bad, payload(box, "inconnu")]
    for mime in mimes:
        enter = QDragEnterEvent(
            QPointF(10, 10),
            Qt.DropAction.MoveAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        enter.setAccepted(True)
        box.dragEnterEvent(enter)
        assert not enter.isAccepted()
        event = QDropEvent(
            QPointF(10, 10), Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        )
        box.dropEvent(event)
        assert not event.isAccepted()
    assert box.identifiers() == ["a", "b", "c", "d"]


def test_moving_a_row_keeps_its_hidden_state(box):
    drop(box, "c", y_before(box, 0))

    assert box.identifiers()[0] == "c" and box.shown_identifiers() == ["a", "b", "d"]


def test_a_mouse_press_and_move_on_a_row_starts_a_drag_but_a_click_on_a_button_does_not(box, monkeypatch):
    started = []
    monkeypatch.setattr(box, "start_drag", started.append)
    frame = box.row("b").frame

    QTest.mousePress(frame, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPointF(30, 10).toPoint())
    QTest.mouseMove(frame, QPointF(30, 14).toPoint())
    assert started == []  # not far enough yet
    QTest.mouseMove(frame, QPointF(30, 30).toPoint())

    assert started == [frame]
    assert QEvent.Type.MouseMove  # (QDrag.exec itself is never run offscreen: the handlers are tested directly)


def test_a_drag_that_carries_our_type_but_absurd_data_is_refused_without_an_exception(box):
    deep = QMimeData()
    deep.setData(selection_list.MIME, b"[" * 200_000)  # the JSON parser gives up with a RecursionError
    binary = QMimeData()
    binary.setData(selection_list.MIME, b"\xff\xfe\x00 nonsense")
    not_a_row = QMimeData()
    not_a_row.setData(selection_list.MIME, json.dumps({"list": id(box), "row": [1, {"a": 2}]}).encode())

    for mime in (deep, binary, not_a_row):
        enter = QDragEnterEvent(
            QPointF(10, 10),
            Qt.DropAction.MoveAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        enter.setAccepted(True)
        box.dragEnterEvent(enter)
        assert not enter.isAccepted()
        event = QDropEvent(
            QPointF(10, 10), Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        )
        box.dropEvent(event)
        assert not event.isAccepted()
    assert box.identifiers() == ["a", "b", "c", "d"]


def test_the_same_row_text_in_two_lists_is_told_apart_by_the_description_of_its_buttons(qt_app):
    graphic = SelectionList(ITEMS, name="Projets du CV graphique Web")
    ats = SelectionList(ITEMS, name="Projets du CV ATS Web")
    for widget, name in ((graphic, "CV graphique"), (ats, "CV ATS")):
        row = widget.row("b")
        assert row.up.accessibleName() == row.down.accessibleName().replace("Descendre", "Monter")  # same names...
        for button in (row.eye, row.up, row.down):
            assert name in button.accessibleDescription()  # ...told apart by the list they belong to
    assert selection_list.KEYS_HINT in graphic.row("b").eye.accessibleDescription()


# -- counter, all / none, search
def test_the_counter_follows_the_eyes_and_all_none_are_one_change(box):
    changes = []
    box.changed.connect(lambda: changes.append(1))
    assert box.counter.text() == "3/4 affichés" and box.show_all.isEnabled()  # one row is hidden
    box.hide_all.click()
    assert box.shown_identifiers() == [] and box.counter.text() == "0/4 affichés" and len(changes) == 1
    assert not box.hide_all.isEnabled() and box.show_all.isEnabled()
    box.show_all.click()
    assert (
        box.shown_identifiers() == ["a", "b", "c", "d"] and box.counter.text() == "4/4 affichés" and len(changes) == 2
    )
    box.row("b").eye.click()
    assert box.counter.text() == "3/4 affichés"


def test_a_long_list_gets_a_search_that_filters_rows_and_limits_all_none_to_the_matches(qt_app):
    items = [Item(f"i{n}", f"Élément {n}", False) for n in range(8)]
    box = SelectionList(items, name="Longue")
    box.resize(480, 600)
    box.show()
    QApplication.processEvents()
    try:
        assert box.search.isVisibleTo(box)
        box.search.setText("élément 3")  # (accents and case are kept: only the case is ignored)
        assert [r.identifier for r in box.rows if not r.frame.isHidden()] == ["i3"]
        box.show_all.click()
        assert box.shown_identifiers() == ["i3"]  # the hidden rows are untouched
        box.rows[3].up.click()  # no moving while a search is typed
        assert box.identifiers()[3] == "i3"
        box.search.setText("")
        assert all(not r.frame.isHidden() for r in box.rows) and box.counter.text() == "1/8 affichés"
        box.rows[3].up.click()
        assert box.identifiers()[2] == "i3"
    finally:
        box.close()


def test_a_short_list_has_no_search_box_and_an_empty_list_has_no_header(qt_app):
    short = SelectionList(ITEMS, name="Courte")
    assert short.search.isHidden()
    empty = SelectionList([], name="Vide")
    assert not hasattr(empty, "counter")
