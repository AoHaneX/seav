"""A list of elements that a CV shows or hides (eye) and orders (drag and drop, Alt+Up / Alt+Down, arrow buttons).

Nothing is ever deleted here: a hidden element keeps its data, it only is not printed. The list reports every change
by `changed`, and says in words what a move did (`announce`) for people who do not see the rows.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QMimeData, QObject, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QDrag,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QKeySequence,
    QMouseEvent,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .widgets import muted, repolish

MIME = "application/x-seav-row"
KEYS_HINT = "Alt+Haut ou Alt+Bas pour déplacer"
EDGE = 36  # px from the edge of the scrolled page where a drag starts to scroll it
NEW_NOTE = "Nouveau : masqué dans ce CV"
SEARCH_FROM = 7  # a list with at least this many rows gets a search box
FILTERED = "Effacez la recherche pour déplacer un élément."


@dataclass(frozen=True)
class Item:
    """One element of a list: its id, the text of its row, whether it is shown and an optional note under the text."""

    identifier: str
    text: str
    shown: bool
    note: str = ""


@dataclass
class _Row:
    identifier: str
    frame: _RowFrame
    eye: QToolButton
    label: QLabel
    note: QLabel
    up: QToolButton
    down: QToolButton
    shown: bool


def _tool_button(name: str, size: int) -> QToolButton:
    button = QToolButton()
    button.setObjectName(name)
    button.setFixedSize(size, 34)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class _RowFrame(QFrame):
    """The frame of a row: pressing and moving the mouse on it (not on a button) starts a drag."""

    def __init__(self, owner: SelectionList) -> None:
        super().__init__()
        self._owner = owner
        self._press: QPoint | None = None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._press is not None and (event.position().toPoint() - self._press).manhattanLength() >= 8:
            self._press = None
            self._owner.start_drag(self)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._press = None
        super().mouseReleaseEvent(event)


class _Detail(QWidget):
    """What a row carries under its text (the disclosure of its own sub-list): its mouse never drags the row."""

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()


class SelectionList(QWidget):
    """One row per element: grip (drag), eye (shown or hidden), its text, and two arrows to move it.

    `name` says what the list is ("Formations du CV Web") and makes the accessible names of the rows unique. Above the
    rows: how many are shown ("4/7 affichés"), "Tout afficher" / "Tout masquer" (only the rows that match the search
    when there is one), and a search box for a long list. While a search is typed the rows cannot be moved (their order
    among the hidden ones would be a guess).
    """

    changed = Signal()
    announce = Signal(str)

    def __init__(self, items: Sequence[Item], name: str = "", empty: str = "") -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self.setAccessibleName(name)
        self.setAcceptDrops(True)
        self._name = name
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self._rows: list[_Row] = []
        self._by_widget: dict[QObject, _Row] = {}
        self.drop_index: int | None = None  # where a drop would insert (before this position), while a drag is over
        self._indicator = QFrame(self)
        self._indicator.setObjectName("dropLine")
        self._indicator.setFixedHeight(4)
        self._indicator.hide()
        self._scroll_step = 0
        self._scroller = QTimer(self)
        self._scroller.setInterval(40)
        self._scroller.timeout.connect(self._scroll)
        self._offset = 0  # the rows start after the header (when there is one)
        self._needle = ""
        if not items:
            self._layout.addWidget(muted(empty or "Rien à afficher pour l’instant."))
        else:
            self._offset = 1
            self._layout.addWidget(self._make_header(len(items)))
        self._rows = [self._make_row(item) for item in items]
        self._arrange()
        self._count()

    # -- the header: counter, all / none, search
    def _make_header(self, total: int) -> QWidget:
        header = QWidget()
        header.setObjectName("pageBody")
        column = QVBoxLayout(header)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        line = QHBoxLayout()
        line.setSpacing(8)
        self.counter = QLabel()
        self.counter.setObjectName("hint")
        self.counter.setAccessibleName(f"Éléments affichés : {self._name}" if self._name else "Éléments affichés")
        self.show_all = QPushButton("Tout afficher")
        self.hide_all = QPushButton("Tout masquer")
        for button, shown in ((self.show_all, True), (self.hide_all, False)):
            button.setAccessibleName(f"{button.text()} : {self._name}" if self._name else button.text())
            button.setToolTip(f"{button.text()} dans ce CV (les données du profil ne sont jamais supprimées)")
            button.clicked.connect(lambda _=False, wanted=shown: self.set_all(wanted))
        line.addWidget(self.counter, 1)
        line.addWidget(self.show_all)
        line.addWidget(self.hide_all)
        column.addLayout(line)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher dans cette liste")
        self.search.setAccessibleName(f"Rechercher dans la liste : {self._name}" if self._name else "Rechercher")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_rows)
        column.addWidget(self.search)
        self.search.setVisible(total >= SEARCH_FROM)  # (once it has a parent: a parentless widget shown is a window)
        return header

    def _count(self) -> None:
        if not self._offset:
            return
        shown = sum(1 for row in self._rows if row.shown)
        self.counter.setText(f"{shown}/{len(self._rows)} affichés")
        targets = self._targets()
        self.show_all.setEnabled(any(not row.shown for row in targets))
        self.hide_all.setEnabled(any(row.shown for row in targets))

    def _targets(self) -> list[_Row]:
        """The rows that « Tout afficher » and « Tout masquer » concern: those that match the search."""
        return [row for row in self._rows if self._matches(row)]

    def _matches(self, row: _Row) -> bool:
        return not self._needle or self._needle in row.label.text().casefold()

    def _filter_rows(self, text: str) -> None:
        self._needle = text.strip().casefold()
        for row in self._rows:
            row.frame.setVisible(self._matches(row))
        self._arrange()
        self._count()

    def set_all(self, shown: bool) -> None:
        """Show (or hide) every row that matches the search, as one change; nothing is deleted."""
        changed = [row for row in self._targets() if row.shown != shown]
        if not changed:
            return
        for row in changed:
            row.shown = shown
            row.eye.blockSignals(True)
            row.eye.setChecked(shown)
            row.eye.blockSignals(False)
            self._describe(row)
        self._count()
        self.changed.emit()
        self.announce.emit(
            f"{len(changed)} élément(s) {'affiché(s)' if shown else 'masqué(s)'} : {self.counter.text()}."
        )

    # -- rows
    def _make_row(self, item: Item) -> _Row:
        frame = _RowFrame(self)
        frame.setObjectName("visRow")
        outer = QVBoxLayout(frame)  # the line of the row, then what `attach` puts under it
        outer.setContentsMargins(8, 5, 8, 5)
        outer.setSpacing(4)
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        outer.addLayout(layout)
        grip = QLabel()
        grip.setPixmap(theme.grip_icon().pixmap(QSize(18, 18)))
        grip.setFixedWidth(20)
        grip.setCursor(Qt.CursorShape.OpenHandCursor)
        grip.setToolTip("Glisser pour déplacer cet élément")
        eye = _tool_button("eye", 40)
        eye.setCheckable(True)
        eye.setIconSize(QSize(22, 22))
        texts = QVBoxLayout()
        texts.setSpacing(0)
        label = QLabel(item.text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        note = QLabel(item.note)
        note.setObjectName("rowNote")
        note.setTextFormat(Qt.TextFormat.PlainText)
        note.setWordWrap(True)
        note.setVisible(bool(item.note))
        texts.addWidget(label)
        texts.addWidget(note)
        up, down = _tool_button("move", 34), _tool_button("move", 34)
        up.setIcon(theme.arrow_icon("up"))
        down.setIcon(theme.arrow_icon("down"))
        for button in (up, down):
            button.setIconSize(QSize(20, 20))
        layout.addWidget(grip)
        layout.addWidget(eye)
        layout.addLayout(texts, 1)
        layout.addWidget(up)
        layout.addWidget(down)
        row = _Row(item.identifier, frame, eye, label, note, up, down, item.shown)
        eye.setChecked(item.shown)
        eye.toggled.connect(lambda checked, current=row: self._set_shown(current, checked))
        up.clicked.connect(lambda _=False, current=row: self._move(current, -1))
        down.clicked.connect(lambda _=False, current=row: self._move(current, 1))
        for key, step in (("Alt+Up", -1), ("Alt+Down", 1)):  # on any widget of the row: eye, arrows
            shortcut = QShortcut(QKeySequence(key), frame)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda current=row, direction=step: self._move(current, direction))
        for button in (eye, up, down):  # the row shows which of its buttons has the keyboard focus
            button.installEventFilter(self)
            self._by_widget[button] = row
        self._describe(row)
        return row

    def _describe(self, row: _Row) -> None:
        """Everything that depends on the text or on the state of the row (icons, tips, names, dimming)."""
        text = row.label.text()
        row.eye.setIcon(theme.eye_icon(row.shown))
        row.eye.setToolTip(
            ("Masquer dans ce CV (ses données sont conservées)" if row.shown else "Afficher dans ce CV")
            + f". {KEYS_HINT}."
        )
        row.eye.setAccessibleName(f"{text} : {'affiché' if row.shown else 'masqué'}, cliquer pour changer")
        where = f"{self._name}. " if self._name else ""  # the same row text can be in two lists (graphic and ATS)
        row.eye.setAccessibleDescription(where + KEYS_HINT)
        row.up.setToolTip("Monter")
        row.up.setAccessibleName(f"Monter {text}")
        row.up.setAccessibleDescription(where.rstrip(". "))
        row.down.setToolTip("Descendre")
        row.down.setAccessibleName(f"Descendre {text}")
        row.down.setAccessibleDescription(where.rstrip(". "))
        row.frame.setAccessibleName(text)
        row.frame.setProperty("off", not row.shown)
        repolish(row.frame)

    def _arrange(self) -> None:
        for position, row in enumerate(self._rows):
            self._layout.insertWidget(position + self._offset, row.frame)  # inserting a widget already there moves it
            row.up.setEnabled(position > 0 and not self._needle)
            row.down.setEnabled(position < len(self._rows) - 1 and not self._needle)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        row = self._by_widget.get(watched)
        if row is not None and event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            row.frame.setProperty("active", event.type() == QEvent.Type.FocusIn)
            repolish(row.frame)
        return super().eventFilter(watched, event)

    # -- reading
    @property
    def rows(self) -> list[_Row]:
        return self._rows

    def identifiers(self) -> list[str]:
        """Every element, in the order of the rows."""
        return [row.identifier for row in self._rows]

    def shown_identifiers(self) -> list[str]:
        return [row.identifier for row in self._rows if row.shown]

    def row(self, identifier: str) -> _Row:
        return next(row for row in self._rows if row.identifier == identifier)

    def attach(self, identifier: str, widget: QWidget) -> None:
        """Carry `widget` inside the row of an element, under its text (its own sub-list, for instance)."""
        holder = _Detail()
        line = QHBoxLayout(holder)
        line.setContentsMargins(28, 0, 0, 0)  # under the text, past the grip
        line.addWidget(widget)
        self.row(identifier).frame.layout().addWidget(holder)  # type: ignore[union-attr]  # built in _make_row

    # -- changing
    def _set_shown(self, row: _Row, shown: bool) -> None:
        row.shown = shown
        self._describe(row)
        self._count()
        self.changed.emit()

    def move_to(self, identifier: str, position: int) -> bool:
        """Put an element at `position` (0 = first) and say so; False when it is already there."""
        row = self.row(identifier)
        current = self._rows.index(row)
        position = max(0, min(len(self._rows) - 1, position))
        if position == current:
            return False
        focused = row.frame.isAncestorOf(self.focusWidget()) if self.focusWidget() else False
        self._rows.insert(position, self._rows.pop(current))
        self._arrange()
        self.changed.emit()
        self.announce.emit(f"« {row.label.text()} » déplacé : position {position + 1} sur {len(self._rows)}.")
        if focused:  # an arrow that has just been disabled would drop the keyboard focus: use one that still works
            focus = self.focusWidget()
            if focus is None or not focus.isEnabled():
                for button in (row.eye, row.down if position < current else row.up, row.up, row.down):
                    if button.isEnabled():
                        button.setFocus()
                        break
        return True

    def _move(self, row: _Row, step: int) -> None:
        if self._needle:
            self.announce.emit(FILTERED)
            return
        self.move_to(row.identifier, self._rows.index(row) + step)

    # -- drag and drop
    def start_drag(self, frame: QFrame) -> None:
        """Begin dragging the row of `frame` (the mouse moved far enough with the button down)."""
        row = next(row for row in self._rows if row.frame is frame)
        if self._needle:
            self.announce.emit(FILTERED)
            return
        mime = QMimeData()
        mime.setData(MIME, json.dumps({"list": id(self), "row": row.identifier}).encode())
        drag = QDrag(frame)
        drag.setMimeData(mime)
        drag.setPixmap(frame.grab())
        drag.setHotSpot(QPoint(20, frame.height() // 2))
        row.frame.setProperty("dragging", True)
        repolish(row.frame)
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            row.frame.setProperty("dragging", False)
            repolish(row.frame)
            self._end_drag()

    def _dragged(self, mime: QMimeData) -> str | None:
        """The id of the row that `mime` carries when it comes from this very list, else None."""
        if not mime.hasFormat(MIME):
            return None
        try:
            payload = json.loads(str(mime.data(MIME).data(), "utf-8"))
        except (ValueError, RecursionError):  # not JSON, not UTF-8, or nested so deeply that the parser gives up
            return None
        known = payload.get("row") if isinstance(payload, dict) and payload.get("list") == id(self) else None
        return known if known in self.identifiers() else None

    def _insertion(self, y: int) -> int:
        """Where a drop at height `y` inserts: before this position (0 to the number of rows)."""
        return sum(1 for row in self._rows if row.frame.geometry().center().y() < y)

    def _show_indicator(self, index: int) -> None:
        self.drop_index = index
        spacing = self._layout.spacing()
        if index < len(self._rows):
            y = self._rows[index].frame.geometry().top() - spacing // 2
        else:
            y = self._rows[-1].frame.geometry().bottom() + spacing // 2
        self._indicator.setGeometry(0, max(0, y - 2), self.width(), 4)
        self._indicator.show()
        self._indicator.raise_()

    def _end_drag(self) -> None:
        self.drop_index = None
        self._indicator.hide()
        self._scroller.stop()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._dragged(event.mimeData()) is None:
            event.ignore()
            return
        self._scroller.start()
        event.acceptProposedAction()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if self._dragged(event.mimeData()) is None:
            event.ignore()
            return
        point = event.position().toPoint()
        self._show_indicator(self._insertion(point.y()))
        self._scroll_step = self._edge_step(point)
        event.acceptProposedAction()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._end_drag()
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        identifier = self._dragged(event.mimeData())
        index = self._insertion(event.position().toPoint().y())
        self._end_drag()
        if identifier is None:
            event.ignore()
            return
        current = self.identifiers().index(identifier)
        self.move_to(identifier, index if index <= current else index - 1)  # (the row itself leaves its old place)
        event.acceptProposedAction()

    def _scroll_area(self) -> QAbstractScrollArea | None:
        widget = self.parentWidget()
        while widget is not None and not isinstance(widget, QAbstractScrollArea):
            widget = widget.parentWidget()
        return widget if isinstance(widget, QAbstractScrollArea) else None

    def _edge_step(self, point: QPoint) -> int:
        """-1, 0 or 1 line of scrolling for a drag at `point` (list coordinates): near the top or bottom of the page."""
        area = self._scroll_area()
        if area is None:
            return 0
        viewport = area.viewport()
        y = viewport.mapFromGlobal(self.mapToGlobal(point)).y()
        return -1 if y < EDGE else 1 if y > viewport.height() - EDGE else 0

    def _scroll(self) -> None:
        area = self._scroll_area()
        if area is not None and self._scroll_step:
            bar = area.verticalScrollBar()
            bar.setValue(bar.value() + 24 * self._scroll_step)
