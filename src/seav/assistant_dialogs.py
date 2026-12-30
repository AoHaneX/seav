"""The two screens for what an assistant (or an import) brings: items to confirm, and texts reworded for one CV.

They only collect the user's choices: `ConfirmDialog.confirmed` is the list of ids to mark as checked, and
`RewordDialog.apply` writes the rewordings into the CV (the library is never touched, see `overrides`).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import itemkinds, overrides, suivi
from .widgets import muted


def _buttons(*buttons: QPushButton) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addStretch(1)
    for button in buttons:
        row.addWidget(button)
    return row


class ConfirmDialog(QDialog):
    """« Éléments à confirmer » : what was added without the user's check (assistant, import) or still waits for a translation."""

    def __init__(self, profile: Mapping[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.confirmed: list[str] = []
        self._rows = suivi.pending(profile)
        self.setWindowTitle("Éléments à confirmer")
        self.setModal(True)
        self.setMinimumSize(560, 420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        heading = QLabel("Éléments à confirmer")
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        layout.addWidget(
            muted(
                "Ces éléments ont été ajoutés par un assistant ou un import, ou copiés d’une autre langue. Relisez-les : "
                "un CV qui en imprime un ne peut pas être exporté en version finale tant qu’il n’est pas confirmé."
            )
        )
        self.list = QListWidget()
        self.list.setAccessibleName("Éléments à confirmer")
        self.list.currentRowChanged.connect(self._show)
        layout.addWidget(self.list, 1)
        self.details = muted("")
        self.details.setAccessibleName("Origine de l’élément choisi")
        layout.addWidget(self.details)
        for row in self._rows:
            label = suivi.STATUS_LABELS.get(row["statut"], row["statut"])
            item = QListWidgetItem(f"{label} · {row['label'] or row['id']}")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.list.addItem(item)
        if not self._rows:
            layout.insertWidget(2, muted("Rien à confirmer : tout a été relu."))
        self.confirm_checked = QPushButton("Confirmer les éléments cochés")
        self.confirm_checked.setObjectName("primary")
        self.confirm_checked.clicked.connect(lambda _=False: self._finish(self._checked()))
        self.confirm_all = QPushButton("Tout confirmer")
        self.confirm_all.clicked.connect(lambda _=False: self._finish([row["id"] for row in self._rows]))
        close = QPushButton("Fermer")
        close.clicked.connect(self.reject)
        for button in (self.confirm_checked, self.confirm_all):
            button.setEnabled(bool(self._rows))
        layout.addLayout(_buttons(close, self.confirm_all, self.confirm_checked))
        if self._rows:
            self.list.setCurrentRow(0)

    def _checked(self) -> list[str]:
        return [
            self._rows[index]["id"]
            for index in range(self.list.count())
            if self.list.item(index).checkState() == Qt.CheckState.Checked
        ]

    def _show(self, index: int) -> None:
        if not 0 <= index < len(self._rows):
            self.details.setText("")
            return
        row = self._rows[index]
        bits = [
            f"Source : {row['source']}" if row.get("source") else "",
            f"Date : {row['date']}" if row.get("date") else "",
        ]
        bits += [f"Note : {row['note']}" if row.get("note") else ""]
        self.details.setText(" · ".join(bit for bit in bits if bit) or "Aucune précision.")

    def _finish(self, identifiers: list[str]) -> None:
        if identifiers:
            self.confirmed = identifiers
            self.accept()


class RewordDialog(QDialog):
    """« Reformuler pour ce CV » : the texts this CV prints, each editable for this CV only."""

    def __init__(
        self, cv: dict[str, Any], profile: Mapping[str, Any], name: str, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.cv = cv
        self._boxes: list[tuple[str, str, str, QPlainTextEdit]] = []  # id, field, library text, editor
        self.setWindowTitle(f"Reformuler pour le CV « {name} »")
        self.setModal(True)
        self.setMinimumSize(640, 480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        heading = QLabel("Reformuler pour ce CV")
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        layout.addWidget(
            muted(
                "Écrivez un texte autrement pour ce CV seulement : votre bibliothèque et les autres CV ne changent pas. "
                "Effacez la reformulation (ou remettez le texte de la bibliothèque) pour y revenir."
            )
        )
        body, column = QWidget(), QVBoxLayout()
        body.setLayout(column)
        column.setSpacing(10)
        shown = suivi.visible_ids(profile, cv)
        mine = overrides.table(cv)
        for found in itemkinds.iter_items(profile):
            if found.id not in shown:
                continue
            for field in overrides.OVERRIDABLE.get(found.kind.name, ()):
                library = found.texts().get(field, "")
                if not library.strip():
                    continue
                current = str(mine.get(found.id, {}).get(field, {}).get("texte", library))
                column.addWidget(muted(f"{found.kind.name} · {found.label()} · {field}", "field"))
                box = QPlainTextEdit(current)
                box.setAccessibleName(f"Texte pour ce CV : {found.label()} ({field})")
                box.setFixedHeight(64 if len(current) < 160 else 110)
                column.addWidget(box)
                self._boxes.append((found.id, field, library, box))
        if not self._boxes:
            column.addWidget(muted("Ce CV n’affiche encore aucun texte reformulable : choisissez d’abord son contenu."))
        column.addStretch(1)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(body)
        layout.addWidget(area, 1)
        save = QPushButton("Enregistrer")
        save.setObjectName("primary")
        save.clicked.connect(lambda _=False: self.accept())
        cancel = QPushButton("Annuler")
        cancel.clicked.connect(self.reject)
        layout.addLayout(_buttons(cancel, save))

    def apply(self, profile: Mapping[str, Any]) -> int:
        """Write the rewordings into the CV; returns how many texts changed (a text back to the library's is cleared)."""
        changed = 0
        for identifier, field, library, box in self._boxes:
            text = " ".join(box.toPlainText().split())
            had = bool(overrides.table(self.cv).get(identifier, {}).get(field))
            if not text or text == " ".join(library.split()):
                if had:
                    overrides.clear(self.cv, identifier, field)
                    changed += 1
            else:
                before = overrides.table(self.cv).get(identifier, {}).get(field, {}).get("texte")
                if before != text:
                    overrides.put(self.cv, profile, identifier, field, text)
                    changed += 1
        return changed
