"""The question asked once, before the window opens, when an older workspace is converted: which language are the
existing texts written in? (E2 of the V3 evolution, ADR 0013.)

The answer is never guessed. The dialog only chooses; `__main__` runs the migration with the code it returns, and
cancelling leaves every file as it is.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from . import content_languages
from .widgets import muted

QUESTION = "Dans quelle langue est rédigé votre profil ?"
EXPLANATION = (
    "Tous vos textes actuels (expériences, formations, compétences, projets…) seront rangés dans la bibliothèque de "
    "cette langue. Vous pourrez ajouter d’autres langues plus tard, sans toucher à celle-ci. "
    "Une copie complète de vos fichiers est faite avant tout changement ; « Annuler » ne modifie rien."
)


class LanguageDialog(QDialog):
    """A list of the supported languages (French preselected), OK and Annuler. `code` is the choice after `accept`."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Langue de votre profil")
        self.setModal(True)
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        heading = QLabel(QUESTION)
        heading.setObjectName("cardTitle")
        heading.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(muted(EXPLANATION))
        self.list = QListWidget()
        self.list.setAccessibleName("Langue de votre profil")
        for code, name in content_languages.choices():
            item = QListWidgetItem(f"{name} ({code})")
            item.setData(Qt.ItemDataRole.UserRole, code)
            self.list.addItem(item)
        self.list.setCurrentRow(
            next(
                (
                    row
                    for row, (code, _) in enumerate(content_languages.choices())
                    if code == content_languages.DEFAULT_CODE
                ),
                0,
            )
        )
        self.list.setFixedHeight(self.list.sizeHintForRow(0) * self.list.count() + 2 * self.list.frameWidth() + 6)
        self.list.itemDoubleClicked.connect(lambda _item: self.accept())
        layout.addWidget(self.list)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("OK")
        buttons.button(QDialogButtonBox.StandardButton.Ok).setObjectName("primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @property
    def code(self) -> str:
        item = self.list.currentItem()
        return str(item.data(Qt.ItemDataRole.UserRole)) if item is not None else content_languages.DEFAULT_CODE


def ask_library_language(parent: QWidget | None = None) -> str | None:
    """Show the question; the chosen language code, or None when the user cancelled."""
    dialog = LanguageDialog(parent)
    return dialog.code if dialog.exec() == QDialog.DialogCode.Accepted else None
