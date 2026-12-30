"""Stage the choice of one rubrique of a CV, without changing the CV until « Appliquer au CV ».

Each element of the rubrique is a row with a box of three looks (off, on, partly on), a counter and arrows; the parts
inside it (missions, acquis, technologies...) fold under it, each list with its own counter and « Tout / Aucun ». The
order of the rows is the order the CV prints them in: the chosen ones first, then the others as in the library.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import partial

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .profile_widgets import tool_button
from .widgets import CheckBox, Combo, muted, repolish

Rows = Sequence[tuple[str, str, bool]]  # (id, text, chosen), already in display order


class TreeBox(CheckBox):
    """A click only switches between off and on; the partly-on look is set by the picker from the boxes inside."""

    def __init__(self) -> None:
        super().__init__()
        self.setTristate(True)

    def nextCheckState(self) -> None:
        off, on = Qt.CheckState.Unchecked, Qt.CheckState.Checked
        self.setCheckState(off if self.checkState() != off else on)


@dataclass
class _Part:
    """One list inside an element (its missions, its acquis...)."""

    key: str
    title: str
    column: QVBoxLayout
    header: QWidget
    counter: QLabel
    order: list[str] = field(default_factory=list)
    frames: dict[str, QWidget] = field(default_factory=dict)
    texts: dict[str, str] = field(default_factory=dict)
    boxes: dict[str, CheckBox] = field(default_factory=dict)


@dataclass
class _Group:
    identifier: str
    label: str
    frame: QFrame
    box: TreeBox
    counter: QLabel
    fold: QToolButton
    body: QWidget
    parts: dict[str, _Part] = field(default_factory=dict)


class SectionPicker(QDialog):
    def __init__(self, title: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(700, 600)
        layout = QVBoxLayout(self)
        heading = QLabel(title)
        heading.setObjectName("cardTitle")
        heading.setWordWrap(True)
        layout.addWidget(heading)
        self.formats = QHBoxLayout()
        layout.addLayout(self.formats)
        tools = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher dans cette rubrique…")
        self.search.setAccessibleName("Rechercher dans cette rubrique")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        tools.addWidget(self.search, 1)
        self.show_box = Combo()  # which rows are on show: all of them, the ticked ones, the others
        for text, value in (("Tous", ""), ("Sélectionnés", "on"), ("Non sélectionnés", "off")):
            self.show_box.addItem(text, value)
        self.show_box.setAccessibleName("Éléments à afficher")
        self.show_box.setToolTip("N’afficher que les éléments sélectionnés, ou ceux qui ne le sont pas")
        self.show_box.currentIndexChanged.connect(lambda _=0: self._filter())
        tools.addWidget(self.show_box)
        self.select_all = QPushButton("Tout sélectionner")
        self.select_none = QPushButton("Tout désélectionner")
        for button, on in ((self.select_all, True), (self.select_none, False)):
            button.setAutoDefault(False)
            button.setToolTip(
                "Tous les éléments affichés (ceux que la recherche et le filtre laissent voir), avec leurs sous-éléments"
                if on
                else "Les éléments affichés, sans rien supprimer de la bibliothèque"
            )
            button.clicked.connect(lambda _=False, on=on: self._everything(on))
            tools.addWidget(button)
        self.restore = QPushButton("Rétablir")
        self.restore.setAutoDefault(False)
        self.restore.setToolTip("Revenir à la sélection de l’ouverture de cette fenêtre")
        self.restore.clicked.connect(self._restore)
        tools.addWidget(self.restore)
        layout.addLayout(tools)
        self._opening: dict[str, tuple[bool, dict[str, dict[str, bool]]]] | None = None
        self.summary = muted("")
        layout.addWidget(self.summary)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body.setObjectName("pageBody")
        self.column = QVBoxLayout(body)
        self.column.addStretch()
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        self.groups: dict[str, tuple[CheckBox, dict[str, CheckBox]]] = {}  # id -> (its box, every box inside it)
        self.entries: dict[str, _Group] = {}
        self.order: list[str] = []
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Annuler")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        apply = QPushButton("Appliquer au CV")
        apply.setObjectName("primary")
        apply.setAutoDefault(False)
        apply.clicked.connect(self.accept)
        buttons.addWidget(apply)
        layout.addLayout(buttons)

    # -- building
    @staticmethod
    def _arrows(label: str, move: Callable[[int], None]) -> QWidget:
        holder = QWidget()
        line = QHBoxLayout(holder)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(4)
        for direction, word in ((-1, "Monter"), (1, "Descendre")):
            button = tool_button("move")
            button.setIcon(theme.arrow_icon("up" if direction < 0 else "down"))
            button.setIconSize(QSize(16, 16))
            button.setToolTip(f"{word} cet élément")
            button.setAccessibleName(f"{word} {label}")
            button.clicked.connect(lambda _=False, d=direction: move(d))
            line.addWidget(button)
        return holder

    def add_group(
        self, identifier: str, label: str, checked: bool, parts: Sequence[tuple[str, str, Rows]] = ()
    ) -> None:
        """One element of the rubrique; `parts` are (key, title, rows) of what it holds, each row (id, text, chosen)."""
        frame = QFrame()
        frame.setObjectName("visRow")
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(8, 4, 8, 4)
        head = QHBoxLayout()
        fold = QToolButton()
        fold.setObjectName("move")
        fold.setCheckable(True)
        fold.setFixedSize(28, 28)
        if not parts:  # (it keeps its room: the boxes of every row line up)
            policy = fold.sizePolicy()
            policy.setRetainSizeWhenHidden(True)
            fold.setSizePolicy(policy)
            fold.hide()
        fold.setAccessibleName(f"Déplier ou replier le contenu de {label}")
        box = TreeBox()
        box.setAccessibleName(label)
        box.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        counter = muted("", "rowNote")
        head.addWidget(fold)
        head.addWidget(box)
        head.addWidget(muted(label, "field"), 1)
        head.addWidget(counter)
        head.addWidget(self._arrows(label, partial(self._move_group, identifier)))
        outer.addLayout(head)
        body = QWidget()
        body_column = QVBoxLayout(body)
        body_column.setContentsMargins(36, 0, 0, 4)
        outer.addWidget(body)
        group = _Group(identifier, label, frame, box, counter, fold, body)
        self.entries[identifier] = group
        self.order.append(identifier)
        self.column.insertWidget(self.column.count() - 1, frame)
        children: dict[str, CheckBox] = {}
        for key, part_title, rows in parts:
            part = self._part(group, body_column, key, part_title, rows)
            group.parts[key] = part
            children.update(part.boxes)
        self.groups[identifier] = box, children
        box.checkStateChanged.connect(lambda _state, g=group: self._changed(g))
        fold.toggled.connect(lambda _on, g=group: self._fold(g))
        fold.setChecked(checked and bool(parts))
        self._fold(group)
        self._refresh(group)

    def _part(self, group: _Group, into: QVBoxLayout, key: str, title: str, rows: Rows) -> _Part:
        header = QWidget()
        line = QHBoxLayout(header)
        line.setContentsMargins(0, 6, 0, 0)
        counter = muted("", "subTitle")
        line.addWidget(counter, 1)
        column = QVBoxLayout()
        column.setSpacing(2)
        part = _Part(key, title, column, header, counter)
        for text, on in (("Tout", True), ("Aucun", False)):
            button = QPushButton(text)
            button.setObjectName("link")
            button.setAutoDefault(False)
            button.setAccessibleName(f"{text} : {title} de {group.label}")
            button.clicked.connect(lambda _=False, g=group, p=part, on=on: self._set_part(g, p, on))
            line.addWidget(button)
        into.addWidget(header)
        into.addLayout(column)
        for identifier, text, chosen in rows:
            frame = QWidget()
            row = QHBoxLayout(frame)
            row.setContentsMargins(0, 2, 0, 2)
            box = CheckBox()
            box.setAccessibleName(f"{title} : {text}")
            box.setChecked(chosen)
            box.toggled.connect(lambda _on, g=group: self._refresh(g))
            row.addWidget(box)
            row.addWidget(muted(text, "field"), 1)
            row.addWidget(self._arrows(text, partial(self._move_row, part, identifier)))
            column.addWidget(frame)
            part.order.append(identifier)
            part.frames[identifier], part.texts[identifier], part.boxes[identifier] = frame, text.casefold(), box
        return part

    # -- state
    def _changed(self, group: _Group) -> None:
        if group.box.isChecked() and group.parts:
            group.fold.setChecked(True)
        self._refresh(group)

    def _refresh(self, group: _Group) -> None:
        """Counters, the partly-on look of the box, and what the group lets you touch."""
        chosen = group.box.isChecked()
        done = total = 0
        for part in group.parts.values():
            count = sum(box.isChecked() for box in part.boxes.values())
            part.counter.setText(f"{part.title} · {count}/{len(part.boxes)}")
            done, total = done + count, total + len(part.boxes)
        state = (
            Qt.CheckState.Unchecked
            if not chosen
            else Qt.CheckState.PartiallyChecked
            if done < total
            else Qt.CheckState.Checked
        )
        if group.box.checkState() != state:
            group.box.setCheckState(state)
        group.counter.setText(f"{done}/{total}" if total else "")
        group.counter.setAccessibleName(f"{group.label} : {done} sur {total}" if total else "")
        group.body.setEnabled(chosen)
        if bool(group.frame.property("off")) == chosen:
            group.frame.setProperty("off", not chosen)
            repolish(group.frame)
        picked = sum(entry.box.isChecked() for entry in self.entries.values())
        self.summary.setText(f"{picked} sur {len(self.entries)} sélectionné{'s' if picked > 1 else ''}")

    def _fold(self, group: _Group) -> None:
        opened = group.fold.isChecked()
        group.fold.setIcon(theme.arrow_icon("down" if opened else "right", 16))
        group.body.setVisible(opened or bool(self.search.text().strip()))

    def _set_part(self, group: _Group, part: _Part, on: bool) -> None:
        for identifier, box in part.boxes.items():
            if self._shown(group, part, identifier):
                box.setChecked(on)

    def _everything(self, on: bool) -> None:
        narrowed = bool(self._query() or self.show_box.currentData())  # rows are hidden: only what is shown moves
        for group in self.entries.values():
            if not self._matches(group):
                continue
            if on or not narrowed:
                group.box.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            if on or narrowed:
                for part in group.parts.values():
                    self._set_part(group, part, on)
            if narrowed and not on and not any(b.isChecked() for p in group.parts.values() for b in p.boxes.values()):
                group.box.setCheckState(Qt.CheckState.Unchecked)  # nothing of it is left: the element goes
            self._refresh(group)

    # -- search
    def _query(self) -> str:
        return self.search.text().strip().casefold()

    def _state_ok(self, ticked: bool) -> bool:
        wanted = self.show_box.currentData()
        return not wanted or ticked == (wanted == "on")

    def _shown(self, group: _Group, part: _Part, identifier: str) -> bool:
        query = self._query()
        return (query in group.label.casefold() or query in part.texts[identifier]) and self._state_ok(
            part.boxes[identifier].isChecked() and group.box.isChecked()
        )

    def _matches(self, group: _Group) -> bool:
        query = self._query()
        if not (
            query in group.label.casefold() or any(query in t for p in group.parts.values() for t in p.texts.values())
        ):
            return False
        return self._state_ok(group.box.isChecked()) or any(  # a ticked element with rows to show still shows
            self._shown(group, part, identifier) for part in group.parts.values() for identifier in part.order
        )

    def showEvent(self, event) -> None:  # noqa: N802 - Qt name
        if self._opening is None:  # what « Rétablir » goes back to: the picker as it opens
            self._opening = {
                i: (g.box.isChecked(), {k: {r: b.isChecked() for r, b in p.boxes.items()} for k, p in g.parts.items()})
                for i, g in self.entries.items()
            }
        super().showEvent(event)

    def _restore(self) -> None:
        for identifier, (ticked, parts) in (self._opening or {}).items():
            group = self.entries[identifier]
            group.box.setCheckState(Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)
            for key, rows in parts.items():
                for row, on in rows.items():
                    group.parts[key].boxes[row].setChecked(on)
            self._refresh(group)

    def _filter(self, _text: str = "") -> None:
        for group in self.entries.values():
            group.frame.setVisible(self._matches(group))
            for part in group.parts.values():
                visible = [self._shown(group, part, identifier) for identifier in part.order]
                part.header.setVisible(any(visible))
                for identifier in part.order:
                    part.frames[identifier].setVisible(self._shown(group, part, identifier))
            self._fold(group)

    # -- order
    def _move_group(self, identifier: str, delta: int) -> None:
        self._swap(self.column, self.order, {i: g.frame for i, g in self.entries.items()}, identifier, delta)

    def _move_row(self, part: _Part, identifier: str, delta: int) -> None:
        self._swap(part.column, part.order, part.frames, identifier, delta)

    @staticmethod
    def _swap(column: QVBoxLayout, order: list[str], frames: dict[str, QWidget], identifier: str, delta: int) -> None:
        at = order.index(identifier)
        to = at + delta
        if 0 <= to < len(order):
            order.insert(to, order.pop(at))
            column.removeWidget(frames[identifier])
            column.insertWidget(to, frames[identifier])

    # -- the result
    def chosen(self) -> list[str]:
        """The ticked elements, in the order of the rows."""
        return [identifier for identifier in self.order if self.entries[identifier].box.isChecked()]

    def chosen_in(self, identifier: str, key: str) -> list[str]:
        """What is ticked in one list of one element, in the order of its rows."""
        part = self.entries[identifier].parts[key]
        return [i for i in part.order if part.boxes[i].isChecked()]
