"""The actions of the user on the versions of an element in other languages, for the window (ADR 0018).

Like `LibraryController`, every action is an edit IN MEMORY of the whole workspace (`translations.py` computes it on a
copy, the window puts it on screen): one undoable step each, nothing on disk until « Enregistrer ». Nothing is ever
translated by the program: a new version is a copy marked « à traduire », and no action touches the text of another
version. `_ask_*` and `_confirm` are the only places that open a dialog (the tests replace them).
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QInputDialog

from . import itemkinds, libraries, model, translations
from .translation_widgets import COMPARE, CREATE, LINK, OPEN, UNLINK, ComparisonDialog

if TYPE_CHECKING:
    from .window import MainWindow

CREATE_MISSING, OPEN_LIBRARY = "create_missing", "open_library"
SECTION_OF_KIND = {  # kind of element -> page of Mon profil that lists it
    "experience": "experiences",
    "formation": "formations",
    "competence": "competences",
    "projet": "projets",
    "certification": "certifications",
    "complement": "complements",
    "recommandation": "recommandations",
}


class TranslationController:
    def __init__(self, window: MainWindow) -> None:
        self.w = window
        self._last: translations.Info | None = None

    def info(self) -> translations.Info | None:
        """What the profile editor shows about the other languages (None with one language: nothing to link)."""
        w = self.w
        try:
            ws = w.library_ctl.workspace()
        except ValueError:
            return self._last  # half typed: the last good picture
        labels = {item.code: item.label for item in libraries.active(ws) if item.code != w.library_code}
        self._last = translations.Info(w.library_code, labels, ws.libraries) if labels else None
        return self._last

    # ------------------------------------------------------------------------------------------ the requests
    def request(self, action: str, kind: str, identifier: str, code: str) -> None:
        """A choice of a language menu on a card (`kind`, `identifier`: the element) or of the summary card."""
        if action == OPEN_LIBRARY:
            self.w._language_chosen(code)
            return
        ws = self.w.library_ctl._ready()
        if ws is None:
            return
        here = self.w.library_code
        try:
            if action == CREATE_MISSING:
                self._create_missing(ws, here, code)
                return
            version = translations.versions_of(ws.libraries, here, identifier).get(code)
            if action == OPEN and version:
                self._open(kind, version.id, code)
            elif action == COMPARE and version:
                self._compare(ws, here, identifier, code, version)
            elif action == CREATE:
                self._create(ws, here, kind, identifier, code)
            elif action == LINK:
                self._link(ws, here, kind, identifier, code)
            elif action == UNLINK and version:
                self._unlink(ws, here, code, version)
        except translations.TranslationError as error:
            self.w.show_error("Action impossible", str(error))

    def _label(self, ws: model.Workspace, code: str) -> str:
        return libraries.entry(ws, code).label

    def _apply(self, ws: model.Workspace, libs: dict[str, dict], message: str, show: str) -> None:
        self.w.library_ctl._apply(model.Workspace(ws.common, libs, ws.cvs), message, show=show)

    def _open(self, kind: str, version_id: str, code: str) -> None:
        self.w._language_chosen(code)
        self.w.profile_editor.focus_item(SECTION_OF_KIND[kind], version_id)

    def _compare(
        self, ws: model.Workspace, here: str, identifier: str, code: str, version: translations.Version
    ) -> None:
        rows = translations.comparison(ws.libraries, (here, identifier), (code, version.id))
        found = itemkinds.get(ws.libraries[here], identifier)
        self._show_comparison(
            ComparisonDialog(found.label(), self._label(ws, here), self._label(ws, code), rows, self.w)
        )

    def _show_comparison(self, dialog: ComparisonDialog) -> None:
        dialog.exec()

    def _create(self, ws: model.Workspace, here: str, kind: str, identifier: str, code: str) -> None:
        libs = copy.deepcopy(ws.libraries)
        created = translations.create_version(libs, (here, identifier), code)
        label = self._label(ws, code)
        self._apply(
            ws,
            libs,
            f"Version {label} créée : c’est une copie à traduire. "
            "Rien n’est enregistré avant « Enregistrer » ; Ctrl+Z annule.",
            show=code,
        )
        self.w.selector.set_space(code)
        self.w.profile_editor.set_space("bibliotheque")
        self.w.profile_editor.focus_item(SECTION_OF_KIND[kind], created.id)

    def _link(self, ws: model.Workspace, here: str, kind: str, identifier: str, code: str) -> None:
        free = [
            found
            for found in itemkinds.iter_items(ws.libraries[code])
            if found.kind.name == kind and not translations.ref_of(found)
        ]
        label = self._label(ws, code)
        if not free:
            self.w.show_error(
                "Rien à lier",
                f"La bibliothèque {label} n’a aucun élément de ce genre qui ne soit pas déjà lié à une autre version.",
            )
            return
        chosen = self._ask_element(label, free)
        if chosen is None:
            return
        libs = copy.deepcopy(ws.libraries)
        translations.link(libs, (here, identifier), (code, chosen))
        self._apply(
            ws,
            libs,
            "Versions liées. Aucun texte n’a changé. Ctrl+Z annule ; rien n’est enregistré avant « Enregistrer ».",
            show=here,
        )

    def _ask_element(self, label: str, items: list[itemkinds.Located]) -> str | None:
        names = [f"{found.label() or found.id}  ({found.id})" for found in items]
        text, accepted = QInputDialog.getItem(
            self.w,
            "Lier à un élément existant",
            f"Quel élément de la bibliothèque {label} est la version de celui-ci ?",
            names,
            0,
            False,
        )
        return items[names.index(text)].id if accepted and text in names else None

    def _unlink(self, ws: model.Workspace, here: str, code: str, version: translations.Version) -> None:
        libs = copy.deepcopy(ws.libraries)
        translations.unlink(libs, code, version.id)
        self._apply(
            ws,
            libs,
            f"Version {self._label(ws, code)} détachée : elle reste dans sa bibliothèque, intacte. Ctrl+Z annule.",
            show=here,
        )

    def _create_missing(self, ws: model.Workspace, here: str, code: str) -> None:
        missing = [row for row in translations.overview(ws.libraries, here, [code]) if row.versions[code] is None]
        label = self._label(ws, code)
        if not missing:
            self.w.set_status(f"Tout a déjà une version en {label}.")
            return
        if not self._confirm(
            f"Créer les versions manquantes en {label} ?",
            f"{len(missing)} élément{'s' if len(missing) > 1 else ''} seront copiés dans la bibliothèque {label} "
            "et marqués « à traduire » : les textes restent dans la langue d’origine jusqu’à ce que vous les traduisiez.",
            "Créer les copies",
        ):
            return
        libs = copy.deepcopy(ws.libraries)
        for row in missing:
            translations.create_version(libs, (here, row.id), code)
        self._apply(
            ws,
            libs,
            f"{len(missing)} copie(s) à traduire créée(s) en {label}. "
            "Rien n’est enregistré avant « Enregistrer » ; Ctrl+Z annule.",
            show=here,
        )

    def _confirm(self, title: str, text: str, yes: str) -> bool:
        return self.w._confirm(title, text, yes)
