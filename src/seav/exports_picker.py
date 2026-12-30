"""The CVs to export, as a compact list: one line per CV (box, document, full name, language, quality) that is ticked by
a click anywhere on it, with a search, a language filter, « Tout sélectionner » and a count.

It only gathers the choice (`selected`); the page asks for the checks and the window runs the export.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .cv_library import plain
from .cv_tiles import tag
from .widgets import CheckBox, Combo, ElidedLabel, muted, repolish

ALL_LANGUAGES = "Toutes les langues"
NO_CV = "Aucun CV pour l’instant : créez-en un dans Mes CV."
NO_MATCH = "Aucun CV ne correspond à cette recherche."
PILL_TEXT = {"bloquant": "Bloquant", "a_verifier": "À vérifier", "ok": "Sans problème"}  # the states of cv_library
NAME_LINES = 3  # a long name goes over this many lines before it is shortened (the tooltip holds it whole)


class ToggleFrame(QFrame):
    """A line or a card that is the button of its check box: a click anywhere ticks it, and it turns blue."""

    toggled = Signal(bool)

    def __init__(self, name: str, text: str = "") -> None:
        super().__init__()
        self.setObjectName(name)
        self.setProperty("selected", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.box = CheckBox(text)
        self.box.toggled.connect(self._toggled)

    def isChecked(self) -> bool:  # noqa: N802 - Qt-like name, the page treats it as a check box
        return self.box.isChecked()

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        self.box.setChecked(checked)

    def _toggled(self, checked: bool) -> None:
        self.setProperty("selected", checked)
        repolish(self)
        self.toggled.emit(checked)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt name
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.box.toggle()
            self.box.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mouseReleaseEvent(event)


class QualityPill(QFrame):
    """The quality of a CV (the real checks, `cv_library.quality_state`) as a pill: its icon and its state in words;
    over it, the tooltip lists the problems."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("qualityPill")
        self.setMinimumWidth(122)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 2, 10, 2)
        row.setSpacing(6)
        self.icon = QLabel()
        self.icon.setFixedSize(16, 16)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.icon)
        row.addWidget(self.text, 1)
        self.state = ""
        self.set_state("", "")

    def set_state(self, state: str, problems: str) -> None:
        self.state = state
        self.icon.setPixmap(theme.severity_icon(state, 16).pixmap(QSize(16, 16)) if state else QPixmap())
        self.text.setText(PILL_TEXT.get(state, "Contrôle…"))
        self.setProperty("level", state)
        repolish(self)
        self.setToolTip(problems if state else "Contrôles en cours…")
        self.setAccessibleName(f"Qualité : {PILL_TEXT[state]}" if state else "Qualité : contrôles en cours")


class CvRow(ToggleFrame):
    """One CV of the list."""

    def __init__(self, cv_id: str, name: str, language: str) -> None:
        super().__init__("cvRow")
        self.cv_id, self.cv_name, self.language = cv_id, name, language
        self.setMinimumHeight(54)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 6, 12, 6)
        row.setSpacing(10)
        self.box.setAccessibleName(f"Exporter le CV {name}" + (f" ({language})" if language else ""))
        self.box.setFixedWidth(26)  # the box alone (no text beside it)
        icon = QLabel()
        icon.setPixmap(theme.line_icon("document", theme.CYAN, 22).pixmap(QSize(22, 22)))
        icon.setFixedSize(24, 24)
        self.label = ElidedLabel(name, NAME_LINES)
        self.label.setObjectName("exportName")
        row.addWidget(self.box)
        row.addWidget(icon)
        row.addWidget(self.label, 1)
        if language:
            badge = tag(language, "language", f"Langue : {language}")
            badge.setMinimumWidth(78)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            row.addWidget(badge)
        self.mark = QualityPill()
        row.addWidget(self.mark)
        for label in (icon, self.label):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def text(self) -> str:
        return self.cv_name


class SelectAllBox(CheckBox):
    """« Tout sélectionner »: ticked when every CV shown is, partly ticked when some are; a click ticks all or none."""

    def __init__(self) -> None:
        super().__init__("Tout sélectionner")
        self.setTristate(True)

    def nextCheckState(self) -> None:  # noqa: N802 - Qt name
        everything = self.checkState() == Qt.CheckState.Checked
        self.setCheckState(Qt.CheckState.Unchecked if everything else Qt.CheckState.Checked)


class CvPicker(QWidget):
    changed = Signal()  # the ticks changed

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self.rows: dict[str, CvRow] = {}
        self._syncing = False
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher un CV…")
        self.search.addAction(theme.line_icon("search", theme.MUTED, 18), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Rechercher un CV à exporter")
        self.search.setMinimumWidth(110)
        self.language_filter = Combo()
        self.language_filter.setIconSize(QSize(18, 18))
        self._globe = theme.line_icon("globe", theme.TEXT, 18)
        self.language_filter.addItem(self._globe, ALL_LANGUAGES, "")
        self.language_filter.setAccessibleName("Filtrer par langue")
        self.language_filter.setToolTip("Filtrer par langue")
        self.language_filter.setMinimumContentsLength(14)
        self.language_filter.setSizeAdjustPolicy(Combo.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.language_filter)
        column.addLayout(bar)
        frame = QFrame()  # the list: « Tout sélectionner » on top, then one line per CV
        frame.setObjectName("exportList")
        inside = QVBoxLayout(frame)
        inside.setContentsMargins(1, 1, 1, 8)
        inside.setSpacing(0)
        head = QFrame()
        head.setObjectName("listHead")
        head_row = QHBoxLayout(head)
        head_row.setContentsMargins(14, 10, 12, 10)
        self.select_all = SelectAllBox()
        self.select_all.setToolTip(
            "Coche ou décoche tous les CV de la liste (ceux que la recherche cache ne changent pas)"
        )
        self.select_all.clicked.connect(self._select_all_clicked)
        head_row.addWidget(self.select_all)
        head_row.addStretch(1)
        inside.addWidget(head)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.area.viewport().setAutoFillBackground(False)
        self.area.setMinimumHeight(220)
        self.area.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        holder = QWidget()
        holder.setObjectName("pageBody")
        self._list = QVBoxLayout(holder)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(0)
        self._list.addStretch(1)
        self.empty = muted(NO_CV)
        self.empty.setContentsMargins(14, 12, 14, 0)
        self._list.insertWidget(0, self.empty)
        self.area.setWidget(holder)
        inside.addWidget(self.area, 1)
        column.addWidget(frame, 1)
        # « 2 sélectionnés »: not in this layout, the page puts it beside its title
        self.count = QLabel()
        self.count.setObjectName("selectionCount")
        self.count.setAccessibleName("CV sélectionnés")
        self.note = muted("")  # the language on screen and the CVs of the others
        column.addWidget(self.note)
        self.search.textChanged.connect(lambda _text: self._apply_filters())
        self.language_filter.currentIndexChanged.connect(lambda _index: self._apply_filters())
        self._refresh()

    # -- the list
    def set_cvs(self, names: Mapping[str, str], languages: Mapping[str, str] | None = None, note: str = "") -> None:
        """List these CVs (a CV was added, renamed, moved or removed); the ticks of the CVs that remain are kept."""
        ticked = {cv_id for cv_id, row in self.rows.items() if row.isChecked()}
        for row in self.rows.values():
            row.hide()
            row.setParent(None)
            row.deleteLater()
        self.rows = {}
        languages = languages or {}
        for cv_id, name in names.items():
            row = CvRow(cv_id, name, languages.get(cv_id, ""))
            row.setChecked(cv_id in ticked)
            row.toggled.connect(lambda _checked: self._refresh(emit=True))
            self.rows[cv_id] = row
            self._list.insertWidget(self._list.count() - 1, row)
        chosen = self.language_filter.currentData() or ""
        self._syncing = True
        self.language_filter.clear()
        self.language_filter.addItem(self._globe, ALL_LANGUAGES, "")
        for language in dict.fromkeys(row.language for row in self.rows.values() if row.language):
            self.language_filter.addItem(self._globe, language, language)
        self.language_filter.setCurrentIndex(max(0, self.language_filter.findData(chosen)))
        self._syncing = False
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self._apply_filters(emit=False)
        if ticked and self.rows and not self.selected():
            next(iter(self.rows.values())).setChecked(True)  # the ticked CVs are gone: the first one instead
        self.changed.emit()

    def selected(self) -> list[str]:
        """The ticked CVs, in the order of the list (those a filter hides too)."""
        return [cv_id for cv_id, row in self.rows.items() if row.isChecked()]

    def select(self, cv_ids: Sequence[str]) -> None:
        """Tick exactly these CVs (from the library: « Exporter » on a selection), and show them all."""
        self.search.clear()
        self.language_filter.setCurrentIndex(0)
        for cv_id, row in self.rows.items():
            row.box.blockSignals(True)
            row.setChecked(cv_id in cv_ids)
            row.setProperty("selected", cv_id in cv_ids)
            row.box.blockSignals(False)
            repolish(row)
        self._refresh(emit=True)

    def set_quality(self, states: Mapping[str, str], problems: Mapping[str, str]) -> None:
        for cv_id, row in self.rows.items():
            row.mark.set_state(states.get(cv_id, ""), problems.get(cv_id, ""))

    # -- filters, « Tout sélectionner », count
    def visible_ids(self) -> list[str]:
        return [cv_id for cv_id, row in self.rows.items() if not row.isHidden()]

    def _apply_filters(self, emit: bool = True) -> None:
        if self._syncing:
            return
        words = plain(self.search.text()).split()
        language = self.language_filter.currentData() or ""
        for row in self.rows.values():
            row.setVisible(
                all(word in plain(row.cv_name) for word in words) and (not language or row.language == language)
            )
        self._refresh(emit=emit)

    def _select_all_clicked(self) -> None:
        wanted = self.select_all.checkState() == Qt.CheckState.Checked
        for cv_id in self.visible_ids():
            self.rows[cv_id].box.blockSignals(True)
            self.rows[cv_id].setChecked(wanted)
            self.rows[cv_id].setProperty("selected", wanted)
            self.rows[cv_id].box.blockSignals(False)
            repolish(self.rows[cv_id])
        self._refresh(emit=True)

    def _refresh(self, emit: bool = False) -> None:
        shown = self.visible_ids()
        ticked = [cv_id for cv_id in shown if self.rows[cv_id].isChecked()]
        state = (
            Qt.CheckState.Unchecked
            if not ticked
            else Qt.CheckState.Checked
            if len(ticked) == len(shown)
            else Qt.CheckState.PartiallyChecked
        )
        self.select_all.blockSignals(True)
        self.select_all.setCheckState(state)
        self.select_all.blockSignals(False)
        self.select_all.setEnabled(bool(shown))
        total, chosen = len(self.rows), len(self.selected())
        hidden = chosen - len(ticked)
        text = f"{chosen} sélectionné{'s' if chosen > 1 else ''}"
        if hidden:
            text += f" (dont {hidden} hors de la liste affichée)"
        self.count.setText(text)
        self.count.setToolTip(f"{chosen} CV sélectionné{'s' if chosen > 1 else ''} sur {total}")
        self.empty.setText(NO_CV if not self.rows else NO_MATCH)
        self.empty.setVisible(not shown)
        if emit:
            self.changed.emit()
