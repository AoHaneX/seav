"""Helpers of the window tests: reach the real profile editor the way a user (or the editor itself) would."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import QApplication, QLineEdit

IDENTITY = {
    "nom": "Nom et prénom",
    "localisation": "Ville",
    "email": "Adresse e-mail",
    "telephone": "Téléphone",
    "disponibilite": "Disponibilité",
}


def settle(window) -> None:
    """Run the editor's pending layout and focus steps (they use a 0 ms timer)."""
    for _ in range(3):
        window.profile_editor.settle()
        QApplication.processEvents()


def identity_field(window, key: str = "nom") -> QLineEdit:
    """The line edit of an identity field of the real profile editor, by profile key."""
    window.profile_editor.show_field(key)  # the page and the space (shared data or language) that hold it
    settle(window)
    found = [w for w in window.profile_editor.findChildren(QLineEdit) if w.accessibleName() == IDENTITY[key]]
    assert len(found) == 1, key
    return found[0]


def name_box(window) -> QLineEdit:
    return identity_field(window, "nom")


def edit(window, change: Callable[[dict[str, Any]], None]) -> None:
    """Change the profile through the real editor (`load`), then announce it as an edit made on screen."""
    editor = window.profile_editor
    profile = editor.profile(strict=False)
    change(profile)
    editor.load(profile)
    editor.changed.emit()
