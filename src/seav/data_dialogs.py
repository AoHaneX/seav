"""The "Restaurer une sauvegarde" dialog: the backups of `backups/`, what each holds, restore, open the folder.

It only chooses: the window does the restore (after one more confirmation) with `backups.restore`.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import backups
from .widgets import muted

PURGE_DAYS = 90


class RestoreDialog(QDialog):
    folder_requested = Signal()

    def __init__(self, root: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.root = Path(root)
        self.chosen: backups.Backup | None = None
        self._entries: list[backups.Backup] = []
        self.setWindowTitle("Restaurer une sauvegarde")
        self.setModal(True)
        self.setMinimumSize(560, 380)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        heading = QLabel("Restaurer une sauvegarde")
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        layout.addWidget(
            muted(
                "Chaque enregistrement, import ou restauration garde l’état précédent ici. Restaurer ne supprime "
                "aucune sauvegarde : l’état actuel est d’abord copié dans une nouvelle."
            )
        )
        self.usage = muted("")
        self.usage.setAccessibleName("Espace utilisé par les sauvegardes")
        layout.addWidget(self.usage)
        self.list = QListWidget()
        self.list.setAccessibleName("Sauvegardes disponibles")
        self.list.currentRowChanged.connect(self._show)
        layout.addWidget(self.list, 1)
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.preview.setAccessibleName("Contenu de la sauvegarde choisie")
        self.preview.setMinimumHeight(74)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.preview)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.folder_button = QPushButton("Ouvrir le dossier")
        self.folder_button.clicked.connect(self.folder_requested)
        self.purge_button = QPushButton("Supprimer les anciennes…")
        self.purge_button.setToolTip("Supprimer à la main les sauvegardes de plus de N jours (vous les voyez avant).")
        self.purge_button.clicked.connect(self.purge_old)
        self.cancel_button = QPushButton("Fermer")
        self.cancel_button.clicked.connect(self.reject)
        self.restore_button = QPushButton("Restaurer")
        self.restore_button.setObjectName("primary")
        self.restore_button.setDefault(True)
        self.restore_button.clicked.connect(self._accept)
        row.addWidget(self.folder_button)
        row.addWidget(self.purge_button)
        row.addStretch(1)
        row.addWidget(self.cancel_button)
        row.addWidget(self.restore_button)
        layout.addLayout(row)
        self.refresh()

    def refresh(self) -> None:
        self._entries = backups.list_backups(self.root)
        self.list.clear()
        for entry in self._entries:
            self.list.addItem(QListWidgetItem(entry.label()))
        self.usage.setText(
            f"{len(self._entries)} sauvegarde(s), {backups.format_size(backups.usage(self.root))} sur le disque. "
            "Rien n’est supprimé tout seul."
        )
        if self._entries:  # the newest one that can be restored (an odd folder is listed, but never the first choice)
            self.list.setCurrentRow(next((i for i, e in enumerate(self._entries) if e.restorable), 0))
        else:
            self.preview.setText(
                "Aucune sauvegarde pour l’instant : la première apparaîtra à votre prochain enregistrement."
            )
            self.restore_button.setEnabled(False)

    def _current(self) -> backups.Backup | None:
        row = self.list.currentRow()
        return self._entries[row] if 0 <= row < len(self._entries) else None

    def _show(self, _row: int) -> None:
        entry = self._current()
        self.restore_button.setEnabled(bool(entry and entry.restorable))
        if entry is None:
            return
        lines = [f"Dossier : backups/{entry.name} ({backups.format_size(entry.size)})"]
        lines.append(
            "CV : " + (", ".join(entry.cv_names) if entry.cv_names else "aucun") + f" — images : {entry.image_count}"
        )
        lines.append(entry.note or "Restaurer remet ce profil, ces CV et ce style ; vos images actuelles sont gardées.")
        self.preview.setText("\n".join(lines))

    def _accept(self) -> None:
        entry = self._current()
        if entry is not None and entry.restorable:
            self.chosen = entry
            self.accept()

    # -- manual clean-up (methods, so that tests can answer them)
    def _ask_days(self) -> int | None:
        days, ok = QInputDialog.getInt(
            self,
            "Supprimer les anciennes sauvegardes",
            "Supprimer les sauvegardes de plus de (jours) :",
            PURGE_DAYS,
            1,
            3650,
        )
        return days if ok else None

    def _confirm_purge(self, entries: list[backups.Backup], days: int) -> bool:
        shown = "\n".join(f"- {entry.label()}" for entry in entries[:15])
        more = f"\n… et {len(entries) - 15} autre(s)." if len(entries) > 15 else ""
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            "Supprimer les anciennes sauvegardes",
            f"Ces {len(entries)} sauvegardes de plus de {days} jours seront supprimées définitivement :\n\n{shown}{more}\n\n"
            "Les sauvegardes de migration ne sont jamais supprimées ici.",
            parent=self,
        )
        delete = box.addButton("Supprimer", QMessageBox.ButtonRole.DestructiveRole)
        keep = box.addButton("Garder", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(keep)
        box.exec()
        return box.clickedButton() is delete

    def purge_old(self) -> int:
        days = self._ask_days()
        if days is None:
            return 0
        entries = backups.purge_candidates(self.root, days)
        if not entries:
            QMessageBox.information(self, "Sauvegardes", f"Aucune sauvegarde de plus de {days} jours.")
            return 0
        if not self._confirm_purge(entries, days):
            return 0
        removed = backups.purge(entries)
        self.refresh()
        return removed
