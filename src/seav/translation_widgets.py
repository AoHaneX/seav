"""The languages an element exists in: a strip on its card and the side-by-side reading of two versions (ADR 0018).

Nothing here changes data: the strip only asks (`requested`) and the window decides, with `translation_controller`.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import translations
from .widgets import FlowLayout, muted, repolish

OPEN, COMPARE, CREATE, LINK, UNLINK = "open", "compare", "create", "link", "unlink"
STATE_TEXT = {
    translations.OK: "présente",
    translations.TO_TRANSLATE: "à traduire",
    translations.TO_CONFIRM: "à confirmer",
    translations.MISSING: "manquante",
}
STRIP_QSS = """
QToolButton#langChip { background: rgba(8, 45, 77, 235); border: 1px solid #2f7396; border-radius: 13px; min-height: 26px;
    padding: 0 22px 0 10px; font-size: 13px; font-weight: 600; color: #e8f6ff; }
QToolButton#langChip:hover { background: #0e3a5c; border-color: #13caed; }
QToolButton#langChip:focus { border: 2px solid #13caed; }
QToolButton#langChip::menu-indicator { subcontrol-origin: padding; subcontrol-position: center right; right: 6px; }
QToolButton#langChip[state="missing"] { border-style: dashed; color: #9fb7cc; }
QToolButton#langChip[state="a_traduire"], QToolButton#langChip[state="a_confirmer"] { border-color: #f0b84a; }
"""


class TranslationStrip(QWidget):
    """« Autres langues : English présente · Deutsch manquante » : one menu button per other language."""

    requested = Signal(str, str)  # action, library code

    def __init__(self, info: translations.Info, kind: str, ref: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setStyleSheet(STRIP_QSS)
        self.buttons: dict[str, QToolButton] = {}
        layout = FlowLayout(self, 8)
        caption = QLabel("Autres langues :")
        caption.setObjectName("muted")
        layout.addWidget(caption)
        versions = info.versions(kind, ref)
        for code, label in info.labels.items():
            version = versions.get(code)
            layout.addWidget(self._chip(code, label, version))

    def _chip(self, code: str, label: str, version: translations.Version | None) -> QToolButton:
        state = version.state if version else translations.MISSING
        button = QToolButton()
        button.setObjectName("langChip")
        button.setText(f"{label} · {STATE_TEXT[state]}")
        button.setProperty("state", state)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAccessibleName(f"Version {label} : {STATE_TEXT[state]}")
        menu = QMenu(button)
        actions: tuple[tuple[str, str], ...]
        if version:
            button.setToolTip(f"« {version.label} » dans la bibliothèque {label}.")
            actions = (
                (OPEN, f"Ouvrir la version {label}"),
                (COMPARE, "Comparer côte à côte"),
                (UNLINK, "Détacher cette version"),
            )
        else:
            button.setToolTip(
                f"Pas encore de version dans la bibliothèque {label}. Rien n’est traduit automatiquement."
            )
            actions = (
                (CREATE, f"Créer la version {label} à partir de celle-ci (à traduire)"),
                (LINK, "Lier à un élément existant…"),
            )
        for action, text in actions:
            menu.addAction(text).triggered.connect(lambda _checked=False, a=action: self.requested.emit(a, code))
        button.setMenu(menu)
        repolish(button)
        self.buttons[code] = button
        return button

    def actions_of(self, code: str) -> list[str]:
        return [action.text() for action in self.buttons[code].menu().actions()]


class ComparisonDialog(QDialog):
    """Two versions of an element side by side, one line per field. Read-only: nothing is changed from here."""

    def __init__(
        self,
        title: str,
        left: str,
        right: str,
        rows: list[tuple[str, str, str]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Comparer les versions")
        self.setModal(True)
        self.resize(860, 560)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 16)
        outer.setSpacing(12)
        heading = QLabel(title)
        heading.setObjectName("cardTitle")
        outer.addWidget(heading)
        outer.addWidget(muted("Lecture seule : rien n’est modifié ni traduit depuis cette fenêtre."))
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 0, 8, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        for column, text in ((1, left), (2, right)):
            head = QLabel(text)
            head.setObjectName("subTitle")
            grid.addWidget(head, 0, column)
        self.cells: list[tuple[QLabel, QLabel]] = []
        for number, (field, one, other) in enumerate(rows, start=1):
            name = QLabel(field)
            name.setObjectName("muted")
            name.setAlignment(Qt.AlignmentFlag.AlignTop)
            grid.addWidget(name, number, 0)
            pair = []
            for column, text in ((1, one), (2, other)):
                cell = QLabel(text or "—")
                cell.setWordWrap(True)
                cell.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                cell.setAlignment(Qt.AlignmentFlag.AlignTop)
                cell.setAccessibleName(f"{field} ({left if column == 1 else right})")
                grid.addWidget(cell, number, column)
                pair.append(cell)
            self.cells.append((pair[0], pair[1]))
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        grid.setRowStretch(len(rows) + 1, 1)
        area.setWidget(page)
        outer.addWidget(area, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton("Fermer")
        close.setObjectName("primary")
        close.setDefault(True)
        close.clicked.connect(self.accept)
        row.addWidget(close)
        outer.addLayout(row)
