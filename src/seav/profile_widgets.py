"""Small widgets of the profile editors: skill chips, row buttons, item cards and light input hints.

Nothing here reads or writes a profile except `ChipField`, which edits the list of chips it is given in place.
`PROFILE_QSS` holds the few styles that the application stylesheet (theme.py) does not have: `ProfileEditor` applies it
to itself, so nothing has to be registered.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial
from typing import Any

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QContextMenuEvent, QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import model, theme
from .widgets import Card, ElidedLabel, FlowLayout, muted, repolish

PROFILE_QSS = f"""
QPushButton#profileTab {{ background: rgba(8, 45, 77, 235); border: 1px solid {theme.LINE}; border-radius: 15px;
    min-height: 30px; padding: 0 10px; font-size: 13px; font-weight: 600; color: #cfe4f3; }}
QPushButton#profileTab:hover {{ background: #0e3a5c; border-color: #2f7396; }}
QPushButton#profileTab:checked {{ background: rgba(6, 63, 102, 235); border: 1px solid #13caed; color: #27dcff; }}
QPushButton#profileTab:focus {{ border: 2px solid {theme.CYAN}; }}
QFrame#profileNav {{ background: rgba(2, 20, 38, 218); border: 2px solid #1f6a8f; border-radius: 15px; }}
QPushButton#catNav {{ background: transparent; border: 1px solid transparent; border-left: 4px solid transparent;
    border-radius: 9px; min-height: 38px; padding: 0; text-align: left; }}
QPushButton#catNav:hover {{ background: rgba(12, 54, 85, 210); }}
QPushButton#catNav:checked {{ background: rgba(6, 63, 102, 220); border-left: 4px solid {theme.ACCENT_INFO}; }}
QPushButton#catNav:focus {{ border: 2px solid {theme.CYAN}; }}
QLabel#catTitle {{ font-size: 13px; font-weight: 600; color: #cfe4f3; background: transparent; }}
QLabel#catTitle[current="true"] {{ color: #27dcff; }}
QLabel#catCount {{ font-size: 12px; font-weight: 700; color: #bfeeff; background: transparent; }}
QToolButton#fold {{ border: 1px solid transparent; border-radius: 7px; padding: 2px; }}
QToolButton#fold:hover {{ background: rgba(18, 58, 80, 210); border-color: {theme.LINE}; }}
QPushButton#skillChip {{ background: rgba(8, 45, 77, 235); border: 1px solid #2f7396; border-radius: 14px;
    min-height: 30px; padding: 0 12px; font-size: 14px; font-weight: 600; color: {theme.TEXT}; }}
QPushButton#skillChip:hover {{ background: #0e3a5c; border-color: {theme.CYAN}; }}
QPushButton#skillChip:focus {{ border: 2px solid {theme.CYAN}; background: #0e3a5c; }}
QPushButton#skillChip[match="true"] {{ border: 2px solid {theme.ACCENT_CV}; }}
QLabel#warn {{ color: {theme.WARNING}; font-size: 13px; font-weight: 600; }}
QComboBox[editable="true"] {{ padding: 0; }}
QComboBox[editable="true"] QLineEdit {{ background: transparent; border: none; padding: 0 9px; min-height: 30px; }}
QComboBox[editable="true"]::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 30px;
    border: none; }}
QComboBox[editable="true"][focus="true"] {{ border: 1px solid {theme.CYAN}; }}
"""

CHIP_TEXT_WIDTH = 300  # px: before a field knows its width, a longer chip text is cut with "…"
CHIP_PADDING = 56  # px of a chip around its text: both paddings, the border and the "  ×"
# A chip is then cut only when it would not fit its field (the tooltip and the accessible name keep it whole).
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s.]+")
_PHONE = re.compile(r"\+?[\d\s().-]+")
_SEPARATORS = re.compile(r"[,;\n]")


def email_hint(text: str) -> str:
    """A friendly doubt about an e-mail address (empty text = no doubt); it never blocks anything."""
    value = text.strip()
    if not value or _EMAIL.fullmatch(value):
        return ""
    return "Cette adresse ne ressemble pas à une adresse e-mail (exemple : prenom.nom@exemple.fr)."


def phone_hint(text: str) -> str:
    value = text.strip()
    digits = sum(character.isdigit() for character in value)
    if not value or (_PHONE.fullmatch(value) and 6 <= digits <= 15):
        return ""
    return "Ce numéro semble incomplet ou contient des caractères inhabituels (exemple : +33 6 12 34 56 78)."


def url_hint(text: str) -> str:
    if model.address_problem(text):
        return "Seules les adresses web (https://…) sont acceptées : celle-ci sera refusée à l’enregistrement."
    if model.url_problem(text) is None:
        return ""
    return "L’adresse devrait commencer par https:// pour être cliquable dans le CV."


def split_chips(text: str) -> list[str]:
    """The texts typed or pasted into a chip input: separated by commas, semicolons or line breaks."""
    return [part.strip() for part in _SEPARATORS.split(text) if part.strip()]


def set_invalid(widget: QWidget, invalid: bool) -> None:
    if bool(widget.property("invalid")) != invalid:
        widget.setProperty("invalid", invalid)
        repolish(widget)


TOOL_SIZE = 28  # px: the square buttons of a row (move, remove), small enough to leave the title its room


def tool_button(name: str, width: int = TOOL_SIZE) -> QToolButton:
    button = QToolButton()
    button.setObjectName(name)
    button.setFixedSize(width, TOOL_SIZE)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


class RowTools(QWidget):
    """Arrows (up, down) and a cross to remove a row; every button names the row it acts on."""

    def __init__(
        self, on_move: Callable[[int], None], on_remove: Callable[[], None], *, vertical: bool = False
    ) -> None:
        super().__init__()
        layout = QVBoxLayout(self) if vertical else QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.up, self.down, self.remove = tool_button("move"), tool_button("move"), tool_button("remove")
        for button, icon, size in (
            (self.up, theme.arrow_icon("up"), 16),
            (self.down, theme.arrow_icon("down"), 16),
            (self.remove, theme.glyph("remove"), 12),
        ):
            button.setIcon(icon)
            button.setIconSize(QSize(size, size))
            layout.addWidget(button)
        self.up.clicked.connect(lambda _=False: on_move(-1))
        self.down.clicked.connect(lambda _=False: on_move(1))
        self.remove.clicked.connect(lambda _=False: on_remove())

    def describe(self, label: str, position: int, count: int) -> None:
        for button, text in ((self.up, "Monter"), (self.down, "Descendre")):
            button.setToolTip(f"{text} cet élément")
            button.setAccessibleName(f"{text} {label}")
        self.remove.setToolTip("Supprimer cet élément (Ctrl+Z pour annuler)")
        self.remove.setAccessibleName(f"Supprimer {label}")
        self.up.setEnabled(position > 0)
        self.down.setEnabled(position < count - 1)


class ItemCard(Card):
    """A nested card for one item of a list: a fold button and its title on the left, `RowTools` on the right.

    The title is the item's own name (the position and the kind, "Formation 2", only stand in when it has none); the
    buttons are named with both ("Monter Formation 2 : BTS"), so that two items with the same name stay told apart.

    The fields go into `body` and fold away with it (`set_folded`); `set_strip` puts a small widget (the languages an
    item exists in) under the title, where it stays visible when the card is folded."""

    def __init__(
        self,
        label: str,
        noun: str,
        position: int,
        count: int,
        on_move: Callable[[int], None],
        on_remove: Callable[[], None],
    ) -> None:
        super().__init__(label or noun, nested=True)  # (a card without a title text has no title label to replace)
        self.noun, self.position, self.count = noun, position, count
        self.tools = RowTools(on_move, on_remove)
        shell = self.body
        header = QHBoxLayout()
        header.setSpacing(8)
        shell.removeWidget(self.title)
        self.title.deleteLater()
        self.title = ElidedLabel(label, lines=2)  # what the user typed in the title must not push the buttons off
        self.title.setObjectName("subTitle")
        self.title.setMinimumHeight(TOOL_SIZE)  # one line is as tall as the buttons: the header never jumps
        self.fold = QToolButton()
        self.fold.setObjectName("fold")
        self.fold.setCheckable(True)
        self.fold.setChecked(True)
        self.fold.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fold.setIconSize(QSize(16, 16))
        self.fold.toggled.connect(self._fold)
        header.addWidget(self.fold, 0, Qt.AlignmentFlag.AlignTop)
        header.addWidget(self.title, 1)
        header.addWidget(self.tools, 0, Qt.AlignmentFlag.AlignTop)
        shell.insertLayout(0, header)
        self._shell = shell
        inner = QWidget()  # everything the caller adds goes here, so that it can fold
        inner.setObjectName("pageBody")
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(12)
        shell.addWidget(inner)
        shell.addStretch(1)  # the spare height of a taller neighbour goes under the fields, which stay where they are
        self._inner = inner
        self._fold(True)
        self.set_label(label)

    def fill(self) -> None:
        """Let the body take the spare height of a taller neighbour (a field that grows can then sit at the bottom)."""
        self._shell.setStretch(self._shell.count() - 1, 0)
        self._shell.setStretch(self._shell.indexOf(self._inner), 1)

    def _fold(self, opened: bool) -> None:
        self._inner.setVisible(opened)
        self.fold.setIcon(theme.arrow_icon("down" if opened else "right", 16))
        self.fold.setToolTip("Replier cet élément" if opened else "Déplier cet élément")

    def set_folded(self, folded: bool) -> None:
        self.fold.setChecked(not folded)

    def set_strip(self, widget: QWidget) -> None:
        self._shell.insertWidget(1, widget)

    def set_label(self, label: str) -> None:
        """`label` is the name the user gave (empty: the card says its kind and place)."""
        place = f"{self.noun} {self.position + 1}"
        name = f"{place} : {label}" if label else place
        self.title.setText(label or place)
        self.fold.setAccessibleName(f"Replier ou déplier {name}")
        self.tools.describe(name, self.position, self.count)


class _Chip(QPushButton):
    """A skill chip: a click, Delete, Backspace, Space or Enter removes it; the arrow keys walk along the chips; F2 asks
    to rename it and the context menu (right click, Menu key) to rename, move or remove it."""

    navigate = Signal(int)  # -1 previous, +1 next, -2 first, +2 last
    rename_requested = Signal()
    menu_requested = Signal(QPoint)  # where the menu goes (global)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.menu_requested.emit(event.globalPos())
        event.accept()

    def __init__(self, text: str) -> None:
        super().__init__()
        self.setObjectName("skillChip")
        self.ensurePolished()  # the styled font decides how much of a long text fits
        self._full = text
        self.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )  # (Minimum would make the hint its minimum)
        self.fit(CHIP_TEXT_WIDTH + CHIP_PADDING)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.item_index = 0  # position of the chip in the list it edits

    def fit(self, room: int) -> None:
        """Show as much of the text as `room` px (the whole chip) allow, then "…": a chip never outgrows its field."""
        metrics = self.fontMetrics()
        allowed = max(40, room - CHIP_PADDING)
        for _ in range(3):  # the padding of the style is measured, not guessed: cut again by what is still too wide
            shown = metrics.elidedText(self._full, Qt.TextElideMode.ElideRight, allowed)
            # "&" would otherwise make a keyboard mnemonic (R&D -> Alt+D)
            self.setText(f"{shown.replace('&', '&&')}  ×")
            over = self.sizeHint().width() - room
            if over <= 0 or allowed <= 40:
                return
            allowed = max(40, allowed - over)

    def minimumSizeHint(self) -> QSize:
        """A chip can always be cut shorter (`fit`): it must not hold the whole page wide, only its field can."""
        hint = super().minimumSizeHint()
        return QSize(min(hint.width(), 90), hint.height())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        moves = {
            Qt.Key.Key_Left: -1,
            Qt.Key.Key_Up: -1,
            Qt.Key.Key_Right: 1,
            Qt.Key.Key_Down: 1,
            Qt.Key.Key_Home: -2,
            Qt.Key.Key_End: 2,
        }
        key = Qt.Key(event.key())
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        elif key == Qt.Key.Key_F2:
            self.rename_requested.emit()
        elif key in moves:
            self.navigate.emit(moves[key])
        else:
            super().keyPressEvent(event)


class _ChipInput(QLineEdit):
    """The input of a chip field; Left on an empty input goes back to the last chip."""

    previous_requested = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Left and not self.text():
            self.previous_requested.emit()
        else:
            super().keyPressEvent(event)


class ChipField(QWidget):
    """Removable chips plus an input ("type, Enter"): edits `items` (a list of ``{id, texte}``) in place.

    `new_id()` gives a fresh id for a new chip and `remember()` is called before a chip is deleted (the editor keeps
    the ids it has removed so that they are never given again). `changed` fires after every addition, renaming or
    removal. A renamed chip keeps its id (the CVs that show it still do). `moves()` lists the other categories a chip
    can go to, [(key, title)]: the move itself is the owner's (`move_requested`, it also has to tell the CVs).
    `elsewhere()` maps the texts (casefolded) that other categories hold to their names: a twin is told, not refused.
    """

    changed = Signal()
    removed = Signal(str)  # the text of the chip that was just removed (to say so in the status line)
    renamed = Signal(str, str)  # (old text, new text)
    move_requested = Signal(int, str)  # (position in `items`, key of the category to go to)

    def __init__(
        self,
        items: list[dict[str, Any]],
        *,
        noun: str,
        add_label: str,
        empty_text: str,
        new_id: Callable[[], str],
        remember: Callable[[], None],
        owner: str = "",
        placeholder: str = "",
        moves: Callable[[], list[tuple[str, str]]] | None = None,
        elsewhere: Callable[[], dict[str, str]] | None = None,
    ) -> None:
        super().__init__()
        self._items, self._noun, self._add_label, self._owner = items, noun, add_label, owner
        self._moves, self._elsewhere = moves, elsewhere
        self._new_id, self._remember = new_id, remember
        self._filter = ""
        self._room = 0  # px of the field, once it is laid out: the widest a chip may be
        self.chips: list[_Chip] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self._empty = muted(empty_text)
        layout.addWidget(self._empty)
        self._host = QWidget()
        self._flow = FlowLayout(self._host, 12)
        layout.addWidget(self._host)
        self._relayout = QTimer(self)
        self._relayout.setSingleShot(True)
        self._relayout.timeout.connect(lambda: self._host.updateGeometry())
        self._message = QLabel()
        self._message.setObjectName("warn")
        self._message.setWordWrap(True)
        self._message.hide()
        self.input = _ChipInput()
        self.input.setPlaceholderText(placeholder)
        self.input.returnPressed.connect(self.add_typed)
        self.input.textEdited.connect(lambda _text: self._message.hide())
        self.input.previous_requested.connect(lambda: self._walk(len(self.chips), -1))
        self.add_button = QPushButton("Ajouter")
        self.add_button.clicked.connect(lambda _=False: self.add_typed())
        entry = QHBoxLayout()
        entry.setSpacing(8)
        entry.addWidget(self.input, 1)
        entry.addWidget(self.add_button)
        layout.addStretch(1)  # in a card that a taller neighbour stretched, the input stays at the bottom
        layout.addLayout(entry)
        layout.addWidget(self._message)
        self._describe_input()
        self._rebuild()

    # -- names
    def _suffix(self) -> str:
        return f", {self._owner}" if self._owner else ""

    def _describe_input(self) -> None:
        self.input.setAccessibleName(f"{self._add_label}{self._suffix()}")
        self.add_button.setAccessibleName(f"{self._add_label}{self._suffix()} : valider")
        self.add_button.setToolTip("Ou appuyez sur Entrée dans le champ")

    def set_owner(self, owner: str) -> None:
        """Rename what the chips belong to (a category was renamed): accessible names follow."""
        self._owner = owner
        self._describe_input()
        self._rebuild()

    # -- content
    def texts(self) -> list[str]:
        return [str(item.get("texte", "")) for item in self._items]

    def _rebuild(self) -> None:
        while (taken := self._flow.takeAt(0)) is not None:
            if widget := taken.widget():
                widget.setParent(None)
                widget.deleteLater()
        self.chips = []
        query = self._filter.casefold()
        for index, item in enumerate(self._items):
            text = str(item.get("texte", ""))
            if query and query not in text.casefold():
                continue
            chip = _Chip(text)
            if self._room:
                chip.fit(self._room)
            chip.item_index = index
            chip.setAccessibleName(f"{self._noun} {text}{self._suffix()} : supprimer")
            chip.setToolTip(f"Supprimer « {text} » (Ctrl+Z pour annuler). Clic droit ou F2 : renommer ou déplacer.")
            if query:
                chip.setProperty("match", True)
            chip.clicked.connect(lambda _=False, position=index: self.remove_at(position))
            chip.navigate.connect(lambda step, current=chip: self._navigate(current, step))
            chip.rename_requested.connect(lambda position=index: self._ask_rename(position))
            chip.menu_requested.connect(lambda point, position=index: self._menu(position, point))
            self._flow.addWidget(chip)
            chip.ensurePolished()  # its size must be the styled one when the flow measures it
            self.chips.append(chip)
        self._empty.setVisible(not self._items)
        self._host.setVisible(bool(self.chips))
        self._flow.invalidate()
        # A wrapping layout changes its height without changing its size hint: tell the parents again once the new
        # chips are shown (the first call is too early for them).
        self._host.updateGeometry()
        self._relayout.start(0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if (
            event.size().width() != self._room
        ):  # a chip is never wider than the field: a long text wraps to its own line
            self._room = event.size().width()
            for chip in self.chips:
                chip.fit(self._room)
            self._flow.invalidate()
            self._host.updateGeometry()

    def set_filter(self, query: str) -> int:
        """Show (and highlight) only the chips that contain `query`; returns how many are shown."""
        self._filter = query.strip()
        self._rebuild()
        return len(self.chips)

    # -- adding
    def add_typed(self) -> None:
        """Add what is typed: one chip per comma-separated text; a text already there is refused politely."""
        typed = split_chips(self.input.text())
        if not typed:
            return
        known = {text.casefold() for text in self.texts()}
        added, refused = [], []
        for text in typed:
            if text.casefold() in known:
                refused.append(text)
            else:
                known.add(text.casefold())
                added.append(text)
        for text in added:
            self._items.append({"id": self._new_id(), "texte": text})
        if added:
            self.input.clear()
            self._rebuild()
            self.changed.emit()
        if refused:
            where = f"dans {self._owner}" if self._owner else "dans cette liste"
            names = ", ".join(f"« {text} »" for text in refused)
            verb = "est déjà" if len(refused) == 1 else "sont déjà"
            self._say(f"{names} {verb} {where} : rien n’a été ajouté en double.")
        elif not self._tell_twins(added):
            self._message.hide()
        self.input.setFocus()

    def _say(self, text: str) -> None:
        self._message.setText(text)
        self._message.show()

    def _tell_twins(self, texts: list[str]) -> bool:
        """Say that a text also exists in another category (it stays: two categories may both want it)."""
        elsewhere = self._elsewhere() if self._elsewhere else {}
        twins = [(text, elsewhere[text.casefold()]) for text in texts if text.casefold() in elsewhere]
        if not twins:
            return False
        self._say(" ".join(f"« {text} » existe aussi dans {where}." for text, where in twins))
        return True

    # -- renaming and moving
    def rename_at(self, position: int, text: str) -> bool:
        """Give the chip at `position` of the list another text, keeping its id; False (and a message) if refused."""
        text = " ".join(text.split())
        old = str(self._items[position].get("texte", ""))
        if not text:
            self._say("Le nom d’une compétence ne peut pas être vide.")
            return False
        if any(
            text.casefold() == str(item.get("texte", "")).casefold()
            for i, item in enumerate(self._items)
            if i != position
        ):
            where = f"dans {self._owner}" if self._owner else "dans cette liste"
            self._say(f"« {text} » est déjà {where} : rien n’a été renommé.")
            return False
        if text == old:
            return True
        self._items[position]["texte"] = text
        self._rebuild()
        if not self._tell_twins([text]):
            self._message.hide()
        self.changed.emit()
        self.renamed.emit(old, text)
        return True

    def _ask_rename(self, position: int) -> None:
        old = str(self._items[position].get("texte", ""))
        text, accepted = QInputDialog.getText(
            self, "Renommer la compétence", "Nouveau nom (les CV qui la montrent la gardent) :", text=old
        )
        if accepted:
            self.rename_at(position, text)

    def _menu(self, position: int, point: QPoint) -> None:
        menu = QMenu(self)
        menu.addAction("Renommer…\tF2", lambda: self._ask_rename(position))
        moving = menu.addMenu("Déplacer vers")
        targets = self._moves() if self._moves else []
        moving.setEnabled(bool(targets))
        for key, title in targets:
            moving.addAction(title, partial(self.move_requested.emit, position, key))
        menu.addAction("Supprimer", lambda: self.remove_at(position))
        menu.exec(point)

    # -- removing and walking
    def remove_at(self, position: int) -> None:
        """Delete the chip at `position` of the list (the focus moves to the next chip, or to the input)."""
        self._remember()
        shown = sum(1 for chip in self.chips if chip.item_index < position)  # chips filtered out do not count
        text = str(self._items[position].get("texte", ""))
        del self._items[position]
        self._rebuild()
        target = min(shown, len(self.chips) - 1)
        (self.chips[target] if target >= 0 else self.input).setFocus()
        self.changed.emit()
        self.removed.emit(text)

    def _navigate(self, chip: _Chip, step: int) -> None:
        if step in (-2, 2):
            self._walk(-1 if step < 0 else len(self.chips), 1 if step < 0 else -1)
        else:
            self._walk(self.chips.index(chip), step)

    def _walk(self, start: int, step: int) -> None:
        position = start + step
        if position >= len(self.chips):
            self.input.setFocus()
        elif 0 <= position:
            self.chips[position].setFocus()
