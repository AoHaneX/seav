"""What the buttons of the library of themes do to the window's CVs (ADR 0024).

The window owns the CVs, the image store and the undo history; this class reads and writes the library of themes
(`themes.py`, in the workspace folder) and puts a theme on a CV through ``appearance`` blocks, so that every change is
one step of the window's history (Ctrl+Z). The questions to the user are small methods (`_ask_text`, `_confirm`…) that
the tests replace.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QLineEdit, QMessageBox

from . import appearance_model, engine, theme_media, theme_package, themes
from .look_panel import BASE
from .theme_gallery import (
    STATE_CUSTOM,
    STATE_LOST,
    STATE_NONE,
    STATE_THEME,
    ThemeApplyDialog,
    ThemePreviewDialog,
    part_names,
)

if TYPE_CHECKING:
    from .window import MainWindow

THEME_FILTER = "Thème SeaV (*.seavtheme)"
IMPORT_FILTER = f"{THEME_FILTER};;Tous les fichiers (*)"
FAILURES = (themes.ThemeError, theme_package.PackageError, OSError)


class ThemeController:
    def __init__(self, window: MainWindow) -> None:
        self.w = window

    # ------------------------------------------------------------------------------------------ reading
    @property
    def gallery(self) -> Any:
        return self.w.look_space.gallery

    def _cv(self) -> tuple[str, dict[str, Any]] | None:
        """The CV on show in the Apparence page (None for the base style)."""
        cv_id = self.w.look_space.current()
        return (cv_id, self.w.cvs[cv_id]) if cv_id and cv_id != BASE and cv_id in self.w.cvs else None

    def reload(self) -> None:
        """Draw the library again (after a theme was made, changed, favourite…), then the state of the CV."""
        try:
            found = themes.all_themes(engine.ROOT)
            self.gallery.set_themes(found, themes.favourites(engine.ROOT), themes.default_id(engine.ROOT))
        except FAILURES as error:
            self.w.set_status(str(error), "error")
        self.refresh_state()

    def state(self, block: dict[str, Any] | None) -> tuple[str, str, bool]:
        """(kind, sentence, a theme of the user the CV could save its changes into) for a CV's appearance block."""
        block = block or {}
        key = themes.origin(block)
        if not key:
            count = sum(len(part) if isinstance(part, dict) else 1 for part in block.values())
            if not count:
                return STATE_NONE, "Ce CV suit le style de base : il n’a pas de thème.", False
            return STATE_NONE, "Ce CV a ses propres réglages, sans thème. Vous pouvez les garder comme thème.", False
        try:
            item = themes.find(engine.ROOT, key)
        except themes.ThemeError:
            return STATE_LOST, f"Le thème d’origine de ce CV (« {key} ») n’existe plus ; ses réglages restent.", False
        different = themes.differences(block, item)
        if not different:
            return STATE_THEME, f"Thème : {item.name}.", False
        return (
            STATE_CUSTOM,
            f"Thème : {item.name} — Personnalisé ({part_names(different)} modifié{'s' if len(different) > 1 else ''}).",
            not item.builtin,
        )

    def refresh_state(self) -> None:
        shown = self._cv()
        self.gallery.setVisible(shown is not None)
        if shown is None:
            return
        block = shown[1].get("apparence")
        kind, text, can_update = self.state(block)
        self.gallery.set_state(kind, text, can_update=can_update, has_content=bool(themes.style_of(block)))

    # ------------------------------------------------------------------------------------------ the questions
    def _ask_text(self, title: str, label: str, text: str = "") -> str | None:
        answer, accepted = QInputDialog.getText(self.w, title, label, QLineEdit.EchoMode.Normal, text)
        return answer.strip() if accepted and answer.strip() else None

    def _confirm(self, title: str, text: str, yes: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, title, text, parent=self.w)
        box.setTextFormat(Qt.TextFormat.PlainText)
        accept = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        keep = box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(keep)
        box.exec()
        return box.clickedButton() is accept

    def _ask_save_path(self, suggestion: str) -> str | None:
        path, _ = QFileDialog.getSaveFileName(self.w, "Exporter le thème", suggestion, THEME_FILTER)
        return path or None

    def _ask_open_path(self) -> str | None:
        path, _ = QFileDialog.getOpenFileName(self.w, "Importer un thème", "", IMPORT_FILTER)
        return path or None

    def _ask_preview(self, item: themes.Theme) -> bool:
        return ThemePreviewDialog(item, self.w).exec() == QDialog.DialogCode.Accepted

    def _ask_many(self, preselect: str, rows: list[tuple[str, str, bool]]) -> tuple[str, list[str]] | None:
        dialog = ThemeApplyDialog(themes.all_themes(engine.ROOT), preselect, rows, self.w)
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.chosen():
            return None
        return dialog.theme_id(), dialog.chosen()

    # ------------------------------------------------------------------------------------------ actions
    def action(self, name: str, theme_id: str) -> None:
        """A theme's action from the gallery (apply, preview, edit, duplicate, rename, favorite, default, export, delete)."""
        try:
            getattr(self, f"_{name}")(themes.find(engine.ROOT, theme_id))
        except FAILURES as error:
            self.w.set_status(str(error), "error")

    def command(self, name: str) -> None:
        try:
            getattr(self, f"_{name}")()
        except FAILURES as error:
            self.w.set_status(str(error), "error")

    def _put(self, cv: dict[str, Any], item: themes.Theme) -> None:
        """Give `item` to `cv` (in place): the pictures it brings go into the image store."""
        block, pictures = themes.apply_to_block(cv.get("apparence"), item, picture=self.w.images.get)
        for identifier, data in pictures.items():
            self.w.images.put(identifier, data)
        if block:
            cv["apparence"] = block
        else:
            cv.pop("apparence", None)

    def apply(self, cv_id: str, item: themes.Theme) -> None:
        self._put(self.w.cvs[cv_id], item)
        self.w.mark_dirty()
        self.w.look_space.refresh()
        self.w.set_status(
            f"Thème « {item.name} » appliqué à « {self.w.cv_names[cv_id]} ». Enregistrez pour le garder ; Ctrl+Z annule.",
            "success",
        )

    def _apply(self, item: themes.Theme) -> None:
        if (shown := self._cv()) is not None:
            self.apply(shown[0], item)

    def _preview(self, item: themes.Theme) -> None:
        if self._ask_preview(item):
            self._apply(item)

    def _edit(self, item: themes.Theme) -> None:
        """Load a theme into the CV on show to change it; a built-in theme is copied first."""
        shown = self._cv()
        if shown is None:
            return
        mine = item if not item.builtin else themes.duplicate(engine.ROOT, item.id, self._free_name(item.name))
        if themes.origin(shown[1].get("apparence")) != mine.id or themes.differences(shown[1].get("apparence"), mine):
            self.apply(shown[0], mine)
        self.reload()
        self.w.set_status(
            f"Réglez le CV ci-dessous, puis « Enregistrer les modifications du thème » (thème « {mine.name} »).", "info"
        )

    def _free_name(self, base: str) -> str:
        taken = {item.name.casefold() for item in themes.all_themes(engine.ROOT)}
        name = f"{base[: themes.NAME_MAX - 9]} (copie)" if len(base) > themes.NAME_MAX - 9 else f"{base} (copie)"
        number = 2
        while name.casefold() in taken:
            name = f"{base[: themes.NAME_MAX - 12]} (copie {number})"
            number += 1
        return name

    def _duplicate(self, item: themes.Theme) -> None:
        made = themes.duplicate(engine.ROOT, item.id, self._free_name(item.name))
        self.reload()
        self.w.set_status(f"Thème « {made.name} » créé : il est dans « Mes thèmes ».", "success")

    def _rename(self, item: themes.Theme) -> None:
        name = self._ask_text("Renommer le thème", f"Nouveau nom du thème « {item.name} » :", item.name)
        if name and name != item.name:
            themes.rename(engine.ROOT, item.id, name)
            self.reload()
            self.w.set_status(f"Thème renommé : « {name} ».", "success")

    def _delete(self, item: themes.Theme) -> None:
        if not self._confirm(
            "Supprimer ce thème ?",
            f"Le thème « {item.name} » sera supprimé. Les CV qui l’ont déjà gardent leur apparence.",
            "Supprimer",
        ):
            return
        themes.delete(engine.ROOT, item.id)
        self.reload()
        self.w.set_status(f"Thème « {item.name} » supprimé.", "success")

    def _favorite(self, item: themes.Theme) -> None:
        on = item.id not in themes.favourites(engine.ROOT)
        themes.set_favourite(engine.ROOT, item.id, on)
        self.reload()
        self.w.set_status(
            f"« {item.name} » {'est dans vos favoris' if on else 'n’est plus dans vos favoris'}.", "success"
        )

    def _default(self, item: themes.Theme) -> None:
        on = themes.default_id(engine.ROOT) != item.id
        themes.set_default(engine.ROOT, item.id if on else None)
        self.reload()
        self.w.set_status(
            f"« {item.name} » sera le thème des nouveaux CV (quand vous ne choisissez pas d’apparence)."
            if on
            else "Plus de thème par défaut : un nouveau CV suit le style de base.",
            "success",
        )

    def _export(self, item: themes.Theme) -> None:
        path = self._ask_save_path(f"{item.id}{theme_package.EXTENSION}")
        if path:
            written = theme_package.write(item, Path(path), theme_media.png(item.block))
            self.w.set_status(f"Thème « {item.name} » exporté : {written}", "success")

    # ------------------------------------------------------------------------------------------ commands
    def _save_as(self) -> None:
        shown = self._cv()
        if shown is None:
            return
        cv_id, cv = shown
        name = self._ask_text(
            "Enregistrer comme thème", "Nom du thème (40 caractères au plus) :", self._free_name(self.w.cv_names[cv_id])
        )
        if name is None:
            return
        made = themes.create(engine.ROOT, name, cv.get("apparence"), pictures=self.w.images.get)
        block = copy.deepcopy(cv.get("apparence") or {})
        block[themes.MARK] = {"id": made.id}
        cv["apparence"] = appearance_model.normalise(block)
        self.w.mark_dirty()
        self.reload()
        self.w.look_space.refresh()
        self.w.set_status(
            f"Thème « {made.name} » enregistré : il est dans « Mes thèmes » et peut servir à d’autres CV. "
            "Aucune donnée personnelle n’y est gardée.",
            "success",
        )

    def _update(self) -> None:
        shown = self._cv()
        if shown is None:
            return
        _, cv = shown
        item = themes.find(engine.ROOT, themes.origin(cv.get("apparence")))
        if item.builtin or not self._confirm(
            "Enregistrer les modifications du thème ?",
            f"Le thème « {item.name} » prendra les réglages de ce CV. Les autres CV qui ont déjà ce thème gardent "
            "les leurs.",
            "Enregistrer",
        ):
            return
        themes.update(engine.ROOT, item.id, block=cv.get("apparence"), pictures=self.w.images.get)
        self.reload()
        self.w.set_status(f"Thème « {item.name} » mis à jour.", "success")

    def _restore(self) -> None:
        shown = self._cv()
        if shown is not None:
            self.apply(shown[0], themes.find(engine.ROOT, themes.origin(shown[1].get("apparence"))))

    def _undo(self) -> None:
        self.w.undo()

    def _import(self) -> None:
        path = self._ask_open_path()
        if not path:
            return
        found = theme_package.read(path)
        name = found.name
        if name.casefold() in {item.name.casefold() for item in themes.all_themes(engine.ROOT)}:
            asked = self._ask_text(
                "Importer un thème",
                f"Un thème s’appelle déjà « {name} ». Nom du thème importé :",
                self._free_name(name),
            )
            if asked is None:
                return
            name = asked
        made = theme_package.import_theme(engine.ROOT, path, name)
        self.reload()
        self.w.set_status(f"Thème « {made.name} » importé : il est dans « Mes thèmes ».", "success")

    def _apply_many(self) -> None:
        shown = self._cv()
        current = themes.origin(shown[1].get("apparence")) if shown else ""
        rows = [
            (cv_id, self.w.cv_names[cv_id], bool(themes.style_of(self.w.cvs[cv_id].get("apparence"))))
            for cv_id in self.w.cvs
        ]
        answer = self._ask_many(current or themes.default_id(engine.ROOT), rows)
        if answer is None:
            return
        item = themes.find(engine.ROOT, answer[0])
        for cv_id in answer[1]:
            self._put(self.w.cvs[cv_id], item)
        self.w.mark_dirty()
        self.w.look_space.refresh()
        self.w.set_status(
            f"Thème « {item.name} » appliqué à {len(answer[1])} CV. Enregistrez pour le garder ; Ctrl+Z annule.",
            "success",
        )

    # ------------------------------------------------------------------------------------------ a new CV
    def give_default(self, cv: dict[str, Any]) -> str:
        """Give a CV that was just made the user's preferred theme, if there is one: its name ("" when none)."""
        try:
            item = themes.default_theme(engine.ROOT)
            if item is None:
                return ""
            self._put(cv, item)
        except FAILURES:
            return ""
        return item.name
