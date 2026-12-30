"""The actions of the user on the libraries, for the window (ADR 0014).

Every action is an edit IN MEMORY of the whole workspace (`libraries.py` computes the new one, the window puts it on
screen): one undoable step each, nothing on disk until « Enregistrer » (created libraries are written then, a deleted
library's file is copied into `backups/` and removed, all in the one all-or-nothing write of the model). The `_ask_*`
and `_confirm*` methods are the only places that open a dialog (the tests replace them).
"""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFileDialog, QMessageBox

from . import __version__, data_package, engine, libraries, model, profile_markdown, translations
from .library_dialogs import (
    IMPORT_REPLACE,
    START_COPY,
    START_IMPORT,
    START_TEMPLATE,
    DuplicateDialog,
    LabelDialog,
    LibrariesDialog,
    LibraryImport,
    LibraryImportDialog,
    NewLibrary,
    NewLibraryDialog,
)

if TYPE_CHECKING:
    from .window import MainWindow

EXPORT_FOLDER = "exports-donnees"  # next to the data packages
BACKUP_PREFIX = "avant-import-de-bibliotheque"
LIBRARY_FILTER = "Bibliothèque SeaV (*.yaml *.yml);;Tous les fichiers (*)"


class LibraryController:
    def __init__(self, window: MainWindow) -> None:
        self.w = window
        self._last: model.Workspace | None = None
        self.dialog: LibrariesDialog | None = None

    # ------------------------------------------------------------------------------------------ reading
    def workspace(self) -> model.Workspace:
        """The whole workspace as edited. Raises ValueError when the profile is half typed."""
        self._last = self.w._workspace_now()
        return self._last

    def entries(self) -> list[libraries.Entry]:
        try:
            return libraries.entries(self.workspace())
        except ValueError:
            return libraries.entries(self._last) if self._last else []

    def refresh_views(self) -> None:
        """The selector and the open management dialog show the libraries as they are now."""
        items = self.entries()
        self.w.selector.set_entries(items, self.w.library_code)
        self.w.profile_editor.set_libraries(
            [(item.code, item.label, item.default) for item in items if not item.archived]
        )
        if self.dialog is not None:
            self.dialog.refresh()

    # ----------------------------------------------------------------------------------------- applying
    def _ready(self) -> model.Workspace | None:
        try:
            return self.workspace()
        except ValueError as error:
            self.w.show_error("Action impossible", f"Corrigez d’abord votre profil : {error}")
            return None

    def _apply(self, ws: model.Workspace, message: str, show: str = "") -> None:
        """Make `ws` the edited workspace, as one undo step. `show` is the library to show afterwards (else the one on
        screen, or the default one when that one is gone or archived)."""
        w = self.w
        w._commit_history()  # what was typed before is its own step
        target = show or w.library_code
        item = next((entry for entry in libraries.entries(ws) if entry.code == target), None)
        code = target if item and (show or not item.archived) else model.default_library(ws.common) or ""
        w._load_workspace(ws, code, fresh=code != w.library_code)
        w.mark_dirty()
        w._commit_history()
        w.set_status(message, "success")

    # ----------------------------------------------------------------------------------------- the menu
    def open_manage(self) -> None:
        """Fichier > Bibliothèques… and « Gérer les langues » : the dialog of the libraries."""
        if self._ready() is None:
            return
        dialog = LibrariesDialog(self.entries, lambda: self.w.library_code, self.w)
        dialog.action_requested.connect(partial(self._dispatch, dialog))
        dialog.create_requested.connect(lambda: self._navigate(dialog, self.create()))
        dialog.import_requested.connect(lambda: self._navigate(dialog, self.import_file()))
        self.dialog = dialog
        try:
            dialog.exec()
        finally:
            self.dialog = None

    @staticmethod
    def _navigate(dialog: LibrariesDialog, done: bool) -> None:
        if done:
            dialog.accept()  # the action put the user on a library: back to the profile
        else:
            dialog.refresh()

    def _dispatch(self, dialog: LibrariesDialog, action: str, code: str) -> None:
        actions = {
            "edit": self.edit,
            "default": self.set_default,
            "rename": self.rename,
            "duplicate": self.duplicate,
            "archive": self.archive,
            "restore": self.restore,
            "export": self.export,
            "delete": self.delete,
        }
        done = actions[action](code)
        self._navigate(dialog, done and action in ("edit", "duplicate"))

    # ---------------------------------------------------------------------------------------- switching
    def switch(self, code: str) -> bool:
        """Show another library in the profile editor. Not an edit: nothing is lost, nothing becomes dirty."""
        w = self.w
        if not code or code == w.library_code:
            return False
        ws = self._ready()
        if ws is None or code not in ws.libraries:
            return False
        w._follow_profile()
        w._commit_history()  # an edit typed just before is recorded under the library it was made in
        w._load_workspace(self.workspace(), code, fresh=True)
        w.set_status(f"Vous modifiez maintenant la bibliothèque {libraries.entry(ws, code).title}.")
        return True

    def edit(self, code: str) -> bool:
        """« Modifier » of the management dialog: show that library in Mon profil."""
        done = self.switch(code) or code == self.w.library_code
        if done:
            from .profile_editors import SPACE_LIBRARY
            from .window import PROFILE

            self.w.show_page(PROFILE)
            self.w.profile_editor.set_space(SPACE_LIBRARY)
        return done

    # ------------------------------------------------------------------------------------------ actions
    def _ask_create(self, ws: model.Workspace) -> NewLibrary | None:
        dialog = NewLibraryDialog(libraries.entries(ws), self.w)
        return dialog.request() if dialog.exec() else None

    def _ask_template_path(self, code: str) -> str:
        start = engine.ROOT.parent / f"Modele-traduction-{code}.md"
        path, _ = QFileDialog.getSaveFileName(
            self.w,
            "Enregistrer le modèle de traduction",
            str(profile_markdown.free_path(start)),
            "Modèle Markdown (*.md)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        return path

    def create(self) -> bool:
        """Créer une langue: empty, copy of a library, import of a Markdown text, or a translation template."""
        ws = self._ready()
        if ws is None:
            return False
        request = self._ask_create(ws)
        if request is None:
            return False
        path = ""
        if request.start == START_TEMPLATE:
            path = self._ask_template_path(request.code)  # asked first: cancelling creates nothing
            if not path:
                return False
        try:
            if request.start == START_COPY:
                new = libraries.duplicate(ws, request.source, request.code, request.label)
                translations.after_copy(new.libraries, request.source, request.code)  # linked, and « à traduire »
            else:
                new = libraries.create_empty(ws, request.code, request.label)
        except libraries.LibraryError as error:
            self.w.show_error("Création impossible", str(error))
            return False
        title = f"{request.label} ({request.code})"
        if request.start == START_COPY:
            source = libraries.entry(ws, request.source).label
            message = (
                f"Bibliothèque {title} créée comme copie de {source} : traduisez les textes un à un. "
                "Rien n’est enregistré avant « Enregistrer » ; Ctrl+Z annule."
            )
        else:
            message = f"Bibliothèque {title} créée, vide. Rien n’est enregistré avant « Enregistrer » ; Ctrl+Z annule."
        self._apply(new, message, show=request.code)
        if request.start == START_IMPORT:
            self._import_markdown(request.code)
        elif request.start == START_TEMPLATE:
            self._write_translation_template(new, request, path)
        return True

    def _import_markdown(self, code: str) -> None:
        """The import dialog on the NEW library (shown as the target); cancelling takes the empty library back."""
        w = self.w
        if not w.import_profile():
            w.undo()
            w.set_status("Import annulé : la bibliothèque créée a été retirée (Ctrl+Y la rétablit).")

    def _write_translation_template(self, ws: model.Workspace, request: NewLibrary, path: str) -> None:
        w = self.w
        source = libraries.entry(ws, request.source)
        text = profile_markdown.translation_template(
            model.compose(ws.common, ws.libraries[request.source]),
            (request.code, request.label),
            (source.code, source.label),
        )
        try:
            target = profile_markdown.write_template(Path(path), text)
        except OSError as error:
            w.show_error("Modèle impossible", f"{error.strerror or error}\nLa bibliothèque est créée, sans le modèle.")
            return
        w.set_status(f"Modèle de traduction enregistré : {target.name}", "success")
        box = w._box(
            QMessageBox.Icon.Information,
            "Modèle de traduction enregistré",
            f"Le modèle est prêt :\n{target}\n\nDonnez-le à votre IA ; il contient votre profil en {source.label} et "
            f"les consignes pour le traduire en {request.label}. Puis importez sa réponse : la bibliothèque "
            f"{request.label} est déjà celle que vous modifiez, utilisez « Remplir avec une IA ».\n"
            "SeaV n’envoie rien sur Internet : c’est vous qui donnez le fichier à votre IA.",
        )
        folder = box.addButton("Ouvrir le dossier", QMessageBox.ButtonRole.ActionRole)
        box.exec()
        if box.clickedButton() is folder:
            w.open_path(target.parent)

    def set_default(self, code: str) -> bool:
        ws = self._ready()
        if ws is None:
            return False
        try:
            new = libraries.set_default(ws, code)
        except libraries.LibraryError as error:
            self.w.show_error("Action impossible", str(error))
            return False
        self._apply(new, f"« {libraries.entry(ws, code).label} » est maintenant la bibliothèque par défaut.")
        return True

    def _ask_label(self, ws: model.Workspace, code: str) -> str | None:
        item = libraries.entry(ws, code)
        dialog = LabelDialog(item, [other.label for other in libraries.entries(ws) if other.code != code], self.w)
        return dialog.label() if dialog.exec() else None

    def rename(self, code: str) -> bool:
        ws = self._ready()
        if ws is None:
            return False
        label = self._ask_label(ws, code)
        if label is None or label == libraries.entry(ws, code).label:
            return False
        try:
            new = libraries.rename(ws, code, label)
        except libraries.LibraryError as error:
            self.w.show_error("Action impossible", str(error))
            return False
        self._apply(new, f"Bibliothèque renommée : « {label} ». Son code et son fichier gardent leur nom.")
        return True

    def _ask_duplicate(self, ws: model.Workspace, code: str) -> tuple[str, str] | None:
        item = libraries.entry(ws, code)
        dialog = DuplicateDialog(
            item, libraries.entries(ws), libraries.free_code(ws, "en" if code != "en" else "de"), self.w
        )
        return (dialog.code(), dialog.label()) if dialog.exec() else None

    def duplicate(self, code: str) -> bool:
        ws = self._ready()
        if ws is None:
            return False
        answer = self._ask_duplicate(ws, code)
        if answer is None:
            return False
        try:
            new = libraries.duplicate(ws, code, answer[0], answer[1])
        except libraries.LibraryError as error:
            self.w.show_error("Action impossible", str(error))
            return False
        self._apply(
            new,
            f"« {answer[1]} » ({answer[0]}) est une copie de « {libraries.entry(ws, code).label} » : traduisez-la. "
            "Rien n’est enregistré avant « Enregistrer » ; Ctrl+Z annule.",
            show=answer[0],
        )
        return True

    def _confirm(self, title: str, text: str, yes: str) -> bool:
        return self.w._confirm(title, text, yes)

    def archive(self, code: str) -> bool:
        ws = self._ready()
        if ws is None:
            return False
        item = libraries.entry(ws, code)
        try:
            new = libraries.archive(ws, code)
        except libraries.LibraryError as error:
            self.w.show_error("Action impossible", str(error))
            return False
        cvs = f" Ses {len(item.cv_ids)} CV restent intacts et continuent de fonctionner." if item.cv_ids else ""
        if not self._confirm(
            "Archiver cette bibliothèque ?",
            f"« {item.label} » disparaîtra des listes de choix (sélecteur, nouveau CV) mais son fichier est gardé.{cvs} "
            "Vous pourrez la restaurer à tout moment.",
            "Archiver",
        ):
            return False
        self._apply(new, f"« {item.label} » est archivée : elle reste dans « Archivées » de Fichier > Bibliothèques.")
        return True

    def restore(self, code: str) -> bool:
        ws = self._ready()
        if ws is None:
            return False
        item = libraries.entry(ws, code)
        self._apply(libraries.restore(ws, code), f"« {item.label} » est restaurée : elle est de nouveau proposée.")
        return True

    def _refuse(self, problem: str, item: libraries.Entry) -> bool:
        """Say why a deletion is refused, and offer the archive instead when that makes sense."""
        box = self.w._box(QMessageBox.Icon.Warning, "Suppression impossible", problem)
        archive = None
        if not item.default and not item.archived:
            archive = box.addButton("Archiver à la place", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Fermer", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return archive is not None and box.clickedButton() is archive

    def delete(self, code: str) -> bool:
        ws = self._ready()
        if ws is None:
            return False
        item = libraries.entry(ws, code)
        problem = libraries.delete_problem(ws, code)
        if problem:
            self.w.set_status(problem, "error")
            if self._refuse(problem, item):
                return self.archive(code)
            return False
        text = (
            f"Voulez-vous supprimer la bibliothèque « {item.label} » ({item.code}) ? Aucun CV ne l’utilise.\n\n"
            "Ses textes disparaissent de la fenêtre maintenant, mais son fichier n’est retiré qu’à l’enregistrement, "
            "après en avoir gardé une copie dans le dossier backups. Tant que vous n’avez pas enregistré, Ctrl+Z la "
            "ramène. Vos autres bibliothèques ne sont pas touchées."
        )
        if not self._confirm("Supprimer cette bibliothèque ?", text, "Supprimer la bibliothèque"):
            return False
        self._apply(
            libraries.delete(ws, code),
            f"Bibliothèque « {item.label} » supprimée de la liste. Son fichier n’est retiré qu’à l’enregistrement ; "
            "Ctrl+Z pour la ramener.",
        )
        return True

    # ------------------------------------------------------------------------------------ export, import
    def _ask_export_path(self, code: str) -> str:
        start = engine.ROOT / EXPORT_FOLDER / libraries.file_name(code)
        path, _ = QFileDialog.getSaveFileName(
            self.w,
            "Exporter la bibliothèque",
            str(start),
            "Bibliothèque SeaV (*.yaml)",
            options=QFileDialog.Option.DontConfirmOverwrite,  # an existing file is never replaced: the next name is taken
        )
        return path

    def export(self, code: str) -> bool:
        """Write `bibliotheque-<code>.yaml` (what is on screen, saved or not) in a NEW file."""
        ws = self._ready()
        if ws is None:
            return False
        path = self._ask_export_path(code)
        if not path:
            return False
        try:
            target = libraries.write_new(Path(path), libraries.file_text(ws, code, __version__))
        except OSError as error:
            self.w.show_error("Export impossible", f"{error.strerror or error}")
            return False
        self.w.set_status(f"Bibliothèque exportée : {target.name}", "success")
        box = self.w._box(
            QMessageBox.Icon.Information,
            "Bibliothèque exportée",
            f"Le fichier est prêt :\n{target}\n\nIl contient la bibliothèque « {libraries.entry(ws, code).label} » telle "
            "que vous la voyez, enregistrée ou non. Aucun CV n’y est.",
        )
        folder = box.addButton("Ouvrir le dossier", QMessageBox.ButtonRole.ActionRole)
        box.exec()
        if box.clickedButton() is folder:
            self.w.open_path(target.parent)
        return True

    def _ask_library_path(self) -> str:
        folder = engine.ROOT / EXPORT_FOLDER
        path, _ = QFileDialog.getOpenFileName(
            self.w, "Importer une bibliothèque", str(folder if folder.is_dir() else engine.ROOT), LIBRARY_FILTER
        )
        return path

    def _ask_library_import(self, loaded: libraries.LibraryFile, ws: model.Workspace) -> LibraryImport | None:
        dialog = LibraryImportDialog(loaded, ws, self.w)
        return dialog.choice() if dialog.exec() else None

    def import_file(self) -> bool:
        """Import a library file: a new library, or the replacement of an existing one (after a copy of the saved files)."""
        ws = self._ready()
        if ws is None:
            return False
        path = self._ask_library_path()
        if not path:
            return False
        try:
            loaded = libraries.read_file(Path(path))
        except libraries.LibraryError as error:
            self.w.show_error("Import impossible", f"{error}\n\nRien n’a été modifié.")
            return False
        choice = self._ask_library_import(loaded, ws)
        if choice is None:
            return False
        try:
            if choice.mode == IMPORT_REPLACE:
                return self._replace(ws, loaded, choice.code)
            new = libraries.import_as_new(ws, loaded, choice.code, choice.label)
        except libraries.LibraryError as error:
            self.w.show_error("Import impossible", f"{error}\n\nRien n’a été modifié.")
            return False
        self._apply(
            new,
            f"Bibliothèque « {choice.label} » ({choice.code}) importée. Rien n’est enregistré avant « Enregistrer » ; "
            "Ctrl+Z annule l’import.",
            show=choice.code,
        )
        return True

    def _replace(self, ws: model.Workspace, loaded: libraries.LibraryFile, code: str) -> bool:
        item = libraries.entry(ws, code)
        lines = libraries.replacement_lines(ws.libraries[code], loaded.library)
        unsaved = (
            " Vos modifications non enregistrées de cette bibliothèque sont aussi remplacées." if self.w.dirty else ""
        )
        text = (
            f"La bibliothèque « {item.label} » ({code}) va être REMPLACÉE par le contenu du fichier :\n\n"
            + "\n".join(f"- {line}" for line in lines)
            + (
                f"\n\n{len(item.cv_ids)} CV rédigé(s) dans cette langue suivent le nouveau contenu."
                if item.cv_ids
                else ""
            )
            + f"\n\nUne copie de vos fichiers enregistrés est faite avant dans backups/ ; Ctrl+Z annule l’import tant "
            f"que vous n’avez pas enregistré.{unsaved}"
        )
        new = libraries.import_replace(ws, loaded, code)
        if not self._confirm("Remplacer cette bibliothèque ?", text, "Remplacer la bibliothèque"):
            return False
        try:
            backup = data_package.backup_current(engine.ROOT, BACKUP_PREFIX)
        except (OSError, data_package.PackageError) as error:
            self.w.show_error("Import impossible", f"{error}\nRien n’a été modifié.")
            return False
        self._apply(
            new,
            f"Bibliothèque « {item.label} » remplacée. Vos fichiers d’avant sont gardés dans backups/{backup.name}. "
            "Rien n’est enregistré avant « Enregistrer » ; Ctrl+Z annule.",
        )
        return True
