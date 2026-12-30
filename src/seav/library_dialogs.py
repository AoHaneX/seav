"""The screens of the libraries: the selector of Mon profil, the management dialog, the creation dialog and the import
dialog of a library file (ADR 0014).

Nothing here changes the data: the widgets show what they are given and ask (signals, or the values an accepted
dialog returns); `library_controller.LibraryController` does the work, as one undoable edit.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import content_languages, libraries, model, theme
from .widgets import Combo, ElidedLabel, FlowLayout, labeled, muted, repolish

START_EMPTY, START_COPY, START_IMPORT, START_TEMPLATE = "vide", "copie", "import", "modele"
STARTS = (
    (START_EMPTY, "Une bibliothèque vide", "Vous écrivez tous les textes vous-même."),
    (
        START_COPY,
        "Une copie d’une bibliothèque existante",
        "Point de départ pour traduire : vous gardez la structure et remplacez les textes un à un.",
    ),
    (
        START_IMPORT,
        "Importer un fichier Markdown ou un texte collé",
        "Le contenu va dans cette nouvelle bibliothèque, jamais dans une autre.",
    ),
    (
        START_TEMPLATE,
        "Générer un modèle de traduction à donner à une IA",
        "Le modèle Markdown, prérempli avec une bibliothèque source, avec les consignes de traduction.",
    ),
)
OTHER_CODE = ""  # the data of the « other language » entry of the language list
IMPORT_NEW, IMPORT_REPLACE = "nouvelle", "remplacer"


@dataclass(frozen=True)
class NewLibrary:
    """What the creation dialog asked for."""

    code: str
    label: str
    start: str
    source: str  # the library to copy or to translate from ("" for the other starts)


@dataclass(frozen=True)
class LibraryImport:
    """What the import dialog asked for: a new library (`code`, `label`) or the replacement of the library `code`."""

    mode: str
    code: str
    label: str


def _buttons(dialog: QDialog, accept_text: str) -> tuple[QPushButton, QPushButton, QHBoxLayout]:
    row = QHBoxLayout()
    row.setSpacing(10)
    row.addStretch(1)
    cancel = QPushButton("Annuler")
    cancel.clicked.connect(dialog.reject)
    accept = QPushButton(accept_text)
    accept.setObjectName("primary")
    accept.setDefault(True)
    accept.clicked.connect(dialog.accept)
    row.addWidget(cancel)
    row.addWidget(accept)
    return cancel, accept, row


def _problem_label() -> QLabel:
    label = QLabel()
    label.setObjectName("error")
    label.setWordWrap(True)
    label.hide()
    return label


def _show_problem(label: QLabel, text: str | None, *fields: QWidget) -> None:
    label.setText(text or "")
    label.setVisible(bool(text))
    for field in fields:
        field.setProperty("invalid", bool(text))
        repolish(field)


# --------------------------------------------------------------------------------------------- the selector


class LibrarySelector(QFrame):
    """The spaces of Mon profil: « Informations communes », then one button per language (« Français », « English »…)
    and « + Langues… » to create or manage the others. Changing space never loses what was typed (the window keeps
    every library)."""

    selected = Signal(str)  # a library code: the texts of that language
    common_selected = Signal()  # the data that every language shares
    manage_requested = Signal()

    COMMON = "commun"

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(4)
        holder = QWidget()
        self._row = FlowLayout(holder, spacing=8)  # wraps in a narrow window instead of widening it
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.common_button = self._space_button("Informations communes", "Informations communes")
        self.common_button.setToolTip("Nom, photo, coordonnées et liens : saisis une fois, pour toutes les langues")
        self.common_button.clicked.connect(lambda _=False: self.common_selected.emit())
        self._row.addWidget(self.common_button)
        self.languages: dict[str, QPushButton] = {}
        self.manage_button = QPushButton("+  Langues…")
        self.manage_button.setObjectName("spaceAdd")
        self.manage_button.setToolTip(
            "Ajouter une langue, ou dupliquer, renommer, archiver, supprimer, exporter ou importer une bibliothèque"
        )
        self.manage_button.setAccessibleName("Gérer les langues (bibliothèques)")
        self.manage_button.clicked.connect(self.manage_requested)
        self._row.addWidget(self.manage_button)
        outer.addWidget(holder)
        self._code = ""
        self._space = ""
        self._label = ""

    def _space_button(self, text: str, name: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("spaceTab")
        button.setCheckable(True)
        button.setAccessibleName(f"Espace : {name}")
        self.group.addButton(button)
        return button

    def set_entries(self, items: Sequence[libraries.Entry], current: str) -> None:
        """One button per library that is not archived (and the current one, whatever it is)."""
        for button in self.languages.values():
            self._row.removeWidget(button)
            self.group.removeButton(button)
            button.deleteLater()
        self.languages = {}
        self._row.takeAt(self._row.count() - 1)  # the « + Langues… » button goes last again
        for item in sorted(items, key=lambda item: not item.default):  # the main language first (a star marks it)
            if item.archived and item.code != current:
                continue
            # The star says "main language" (a lasting fact), the checked look says "shown now": two different things.
            button = self._space_button(item.label, item.title)
            if item.default:
                button.setIcon(theme.star_icon())
            button.setAccessibleName(f"Espace : {item.title}" + (", langue principale" if item.default else ""))
            button.setToolTip(
                f"Les textes écrits en {item.label}, propres à cette langue"
                + (" — langue principale : celle que choisit un nouveau CV" if item.default else "")
                + (" — archivée" if item.archived else "")
            )
            button.setProperty("code", item.code)
            button.clicked.connect(lambda _=False, code=item.code: self.selected.emit(code))
            self._row.addWidget(button)
            self.languages[item.code] = button
        self._row.addWidget(self.manage_button)
        shown = next((item for item in items if item.code == current), None)
        self._code, self._label = current, (shown.label if shown else current)
        # The checked language is always the library that is loaded; only the shared space is kept when it is shown.
        self.set_space(self.COMMON if self._space == self.COMMON else current)

    def set_space(self, space: str) -> None:
        """Check the button of the space shown: `COMMON` or a library code."""
        self._space = space
        button = self.common_button if space == self.COMMON else self.languages.get(space or self._code)
        if button is not None:
            button.setChecked(True)

    def space(self) -> str:
        return self._space

    def focus_order(self) -> list[QPushButton]:
        return [self.common_button, *self.languages.values(), self.manage_button]

    def current(self) -> str:
        """The library whose texts are edited (the one of the checked language, or the last one if the common space is shown)."""
        return self._code


# ----------------------------------------------------------------------------------------- the management


class LibrariesDialog(QDialog):
    """The libraries as a list (the active ones, then the archived ones) with the action of each. It only asks:
    `action_requested(action, code)` and the two creation buttons; the window acts, then calls `refresh`."""

    action_requested = Signal(
        str, str
    )  # "edit"|"default"|"rename"|"duplicate"|"archive"|"restore"|"export"|"delete", code
    create_requested = Signal()
    import_requested = Signal()

    def __init__(
        self, provider: Callable[[], list[libraries.Entry]], current: Callable[[], str], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._provider, self._current = provider, current
        self.setWindowTitle("Bibliothèques (langues)")
        self.setModal(True)
        self.setMinimumSize(660, 440)
        self.resize(780, 580)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(10)
        heading = QLabel("Mes bibliothèques")
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        layout.addWidget(
            muted(
                "Une bibliothèque rassemble tout ce que vous écrivez dans une langue (expériences, formations, "
                "compétences…). Chaque CV est rédigé dans une bibliothèque. Rien n’est enregistré avant « Enregistrer » ; "
                "Ctrl+Z annule chaque action."
            )
        )
        top = QHBoxLayout()
        top.setSpacing(10)
        self.create_button = QPushButton("Créer une langue…")
        self.create_button.setObjectName("primary")
        self.create_button.clicked.connect(self.create_requested)
        self.import_button = QPushButton("Importer une bibliothèque…")
        self.import_button.setToolTip("Lire un fichier bibliotheque-xx.yaml exporté depuis SeaV")
        self.import_button.clicked.connect(self.import_requested)
        top.addWidget(self.create_button)
        top.addWidget(self.import_button)
        top.addStretch(1)
        layout.addLayout(top)
        self.list_area = QScrollArea()
        self.list_area.setWidgetResizable(True)
        self.list_area.setFrameShape(QFrame.Shape.NoFrame)
        self.list_area.setAccessibleName("Liste des bibliothèques")
        self.host = QWidget()
        self.host.setObjectName("pageBody")
        self.rows = QVBoxLayout(self.host)
        self.rows.setContentsMargins(0, 0, 6, 0)
        self.rows.setSpacing(8)
        self.list_area.setWidget(self.host)
        layout.addWidget(self.list_area, 1)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.close_button = QPushButton("Fermer")
        self.close_button.clicked.connect(self.accept)
        bottom.addWidget(self.close_button)
        layout.addLayout(bottom)
        self.buttons: dict[tuple[str, str], QPushButton] = {}
        self.refresh()

    def refresh(self) -> None:
        """Rebuild the rows from the libraries as they are now."""
        while (item := self.rows.takeAt(0)) is not None:
            if widget := item.widget():
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self.buttons = {}
        items = self._provider()
        live = [found for found in items if not found.archived]
        archived = [found for found in items if found.archived]
        for found in live:
            self.rows.addWidget(self._row(found, len(items)))
        if archived:
            title = QLabel("Archivées")
            title.setObjectName("subTitle")
            self.rows.addWidget(title)
            self.rows.addWidget(
                muted(
                    "Elles n’apparaissent plus dans les choix (sélecteur, nouveau CV), mais leurs fichiers et leurs CV "
                    "restent intacts et continuent de fonctionner."
                )
            )
            for found in archived:
                self.rows.addWidget(self._row(found, len(items)))
        self.rows.addStretch(1)

    def _row(self, item: libraries.Entry, total: int) -> QFrame:
        frame = QFrame()
        frame.setObjectName("cvRow")
        frame.setAccessibleName(f"Bibliothèque {item.title}")
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(14, 10, 14, 10)
        outer.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        title = ElidedLabel(item.title)
        title.setObjectName("cardTitle")
        head.addWidget(title, 1)
        for tag in self._tags(item):
            head.addWidget(tag)
        outer.addLayout(head)
        actions = QWidget()
        flow = FlowLayout(actions, spacing=8)
        for action, text, tip in self._actions(item):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.setAccessibleName(f"{text} — {item.title}")
            button.clicked.connect(lambda _=False, a=action, c=item.code: self.action_requested.emit(a, c))
            if action == "delete":
                button.setObjectName("danger")
            flow.addWidget(button)
            self.buttons[(action, item.code)] = button
        outer.addWidget(actions)
        return frame

    def _tags(self, item: libraries.Entry) -> list[QLabel]:
        tags = []
        wanted = [
            ("Par défaut", "common") if item.default else None,
            ("Archivée", "archived") if item.archived else None,
            (f"{len(item.cv_ids)} CV" if item.cv_ids else "Aucun CV", "common"),
            ("Modifiée en ce moment", "library") if item.code == self._current() and not item.archived else None,
        ]
        for entry in wanted:
            if entry is None:
                continue
            tag = QLabel(entry[0])
            tag.setObjectName("scopeTag")
            tag.setProperty("scope", entry[1])
            repolish(tag)
            tags.append(tag)
        return tags

    @staticmethod
    def _actions(item: libraries.Entry) -> list[tuple[str, str, str]]:
        rows: list[tuple[str, str, str]] = []
        if not item.archived:
            rows.append(("edit", "Modifier", "Modifier les textes de cette bibliothèque dans Mon profil"))
            if not item.default:
                rows.append(("default", "Définir par défaut", "En faire la bibliothèque proposée au démarrage"))
        rows.append(("rename", "Renommer", "Changer le nom affiché (le code et le fichier ne changent pas)"))
        rows.append(("duplicate", "Dupliquer…", "Copier cette bibliothèque vers une nouvelle langue, pour la traduire"))
        if item.archived:
            rows.append(("restore", "Restaurer", "La remettre dans les choix"))
        else:
            tip = (
                "La bibliothèque par défaut ne peut pas être archivée"
                if item.default
                else "La retirer des choix sans rien supprimer"
            )
            rows.append(("archive", "Archiver", tip))
        rows.append(("export", "Exporter…", "Écrire un fichier bibliotheque-" + item.code + ".yaml"))
        rows.append(("delete", "Supprimer…", "Supprimer cette bibliothèque (refusé tant qu’un CV l’utilise)"))
        return rows


# ------------------------------------------------------------------------------------------- the creation


class NewLibraryDialog(QDialog):
    """Create a language: its code and name, and how it starts (empty, copy, import, translation template)."""

    def __init__(self, items: Sequence[libraries.Entry], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._existing = [item.code for item in items]
        self._labels = [item.label for item in items]
        self._sources = [item for item in items if not item.archived]
        self.setWindowTitle("Créer une langue")
        self.setModal(True)
        self.setMinimumSize(560, 420)
        self.resize(640, 640)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 14)
        outer.setSpacing(5)
        heading = QLabel("Créer une langue")
        heading.setObjectName("cardTitle")
        outer.addWidget(heading)
        self.language = Combo()
        self.language.setAccessibleName("Langue de la nouvelle bibliothèque")
        for code, name in content_languages.choices():
            if code not in self._existing:
                self.language.addItem(f"{name} ({code})", code)
        self.language.addItem("Une autre langue (je tape son code)…", OTHER_CODE)
        self.code_edit = QLineEdit()
        self.code_edit.setPlaceholderText("Par exemple : pt-br")
        self.code_edit.setAccessibleName("Code de la langue")
        self.code_edit.setMaxLength(24)
        self.label_edit = QLineEdit()
        self.label_edit.setAccessibleName("Nom de la bibliothèque")
        self.label_edit.setMaxLength(libraries.LABEL_MAX + 10)
        pair = QHBoxLayout()
        pair.setSpacing(12)
        pair.addWidget(labeled("Langue", self.language), 1)
        pair.addWidget(labeled("Code (si autre langue)", self.code_edit), 1)
        outer.addLayout(pair)
        outer.addWidget(
            labeled("Nom affiché", self.label_edit, "Ce nom apparaît dans les listes ; vous pourrez le changer.")
        )
        self.problem = _problem_label()
        self.problem.setAccessibleName("Problème avec cette langue")
        outer.addWidget(self.problem)
        outer.addWidget(QLabel("Comment commence-t-elle ?"))
        self.group = QButtonGroup(self)
        self.radios: dict[str, QRadioButton] = {}
        for key, text, hint in STARTS:
            radio = QRadioButton(text)
            radio.setAccessibleName(text)
            radio.setAccessibleDescription(hint)
            self.group.addButton(radio)
            self.radios[key] = radio
            outer.addWidget(radio)
            outer.addWidget(muted(hint))
        self.radios[START_EMPTY].setChecked(True)
        self.source = Combo()
        self.source.setAccessibleName("Bibliothèque source")
        for item in self._sources:
            self.source.addItem(item.title, item.code)
        outer.addWidget(labeled("Bibliothèque source (copie ou traduction)", self.source))
        outer.addStretch(1)
        self.cancel_button, self.accept_button, buttons = _buttons(self, "Créer la langue")
        outer.addLayout(buttons)
        self.language.currentIndexChanged.connect(self._language_changed)
        self.code_edit.textChanged.connect(lambda _t: self._check(show=True))
        self.label_edit.textChanged.connect(lambda _t: self._check(show=True))
        self.group.buttonToggled.connect(lambda *_a: self._start_changed())
        self._language_changed()
        self._start_changed()
        self.language.setFocus()

    def _language_changed(self) -> None:
        code = str(self.language.currentData() or "")
        self.code_edit.setEnabled(code == OTHER_CODE)
        if code:
            self.label_edit.setText(libraries.suggested_label(code))
        self._check(show=False)

    def _start_changed(self) -> None:
        self.source.setEnabled(self.start() in (START_COPY, START_TEMPLATE) and bool(self._sources))
        self._check(show=False)

    def code(self) -> str:
        chosen = str(self.language.currentData() or "")
        return chosen or self.code_edit.text().strip().lower()

    def start(self) -> str:
        return next(key for key, radio in self.radios.items() if radio.isChecked())

    def _problem(self) -> str | None:
        problem = libraries.code_problem(self.code(), self._existing) or libraries.label_problem(
            self.label_edit.text(), self._labels
        )
        if problem is None and self.start() in (START_COPY, START_TEMPLATE) and not self._sources:
            return "Il n’y a aucune bibliothèque à copier."
        return problem

    def _check(self, show: bool) -> bool:
        problem = self._problem()
        _show_problem(self.problem, problem if show else None, self.code_edit, self.label_edit)
        self.accept_button.setEnabled(problem is None)
        return problem is None

    def request(self) -> NewLibrary:
        start = self.start()
        source = str(self.source.currentData() or "") if start in (START_COPY, START_TEMPLATE) else ""
        return NewLibrary(self.code(), self.label_edit.text().strip(), start, source)


class DuplicateDialog(QDialog):
    """The code and name of a copy of a library."""

    def __init__(
        self, source: libraries.Entry, items: Sequence[libraries.Entry], code: str, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._existing = [item.code for item in items]
        self._labels = [item.label for item in items]
        self.setWindowTitle("Dupliquer une bibliothèque")
        self.setModal(True)
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(12)
        heading = QLabel(f"Dupliquer « {source.label} »")
        heading.setObjectName("cardTitle")
        heading.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(heading)
        layout.addWidget(
            muted(
                "La copie est une nouvelle bibliothèque indépendante, prête à être traduite : modifier l’une ne change "
                "jamais l’autre."
            )
        )
        self.code_edit = QLineEdit(code)
        self.code_edit.setAccessibleName("Code de la nouvelle langue")
        self.code_edit.setMaxLength(24)
        self.label_edit = QLineEdit(libraries.free_label_from(items, f"{source.label} (copie)"))
        self.label_edit.setAccessibleName("Nom de la copie")
        layout.addWidget(labeled("Code de la nouvelle langue", self.code_edit, "Par exemple : en, de, pt-br."))
        layout.addWidget(labeled("Nom affiché", self.label_edit))
        self.problem = _problem_label()
        layout.addWidget(self.problem)
        self.cancel_button, self.accept_button, buttons = _buttons(self, "Dupliquer")
        layout.addLayout(buttons)
        self.code_edit.textChanged.connect(lambda _t: self._check(True))
        self.label_edit.textChanged.connect(lambda _t: self._check(True))
        self._check(False)
        self.code_edit.selectAll()
        self.code_edit.setFocus()

    def code(self) -> str:
        return self.code_edit.text().strip().lower()

    def label(self) -> str:
        return self.label_edit.text().strip()

    def _check(self, show: bool) -> bool:
        problem = libraries.code_problem(self.code(), self._existing) or libraries.label_problem(
            self.label_edit.text(), self._labels
        )
        _show_problem(self.problem, problem if show else None, self.code_edit, self.label_edit)
        self.accept_button.setEnabled(problem is None)
        return problem is None


class LabelDialog(QDialog):
    """The new display name of a library."""

    def __init__(self, item: libraries.Entry, others: Sequence[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._others = list(others)
        self.setWindowTitle("Renommer la bibliothèque")
        self.setModal(True)
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(12)
        heading = QLabel("Renommer la bibliothèque")
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        self.label_edit = QLineEdit(item.label)
        self.label_edit.setAccessibleName("Nom de la bibliothèque")
        self.label_edit.setMaxLength(libraries.LABEL_MAX + 10)
        layout.addWidget(
            labeled("Nom affiché", self.label_edit, f"Le code « {item.code} » et le fichier gardent leur nom.")
        )
        self.problem = _problem_label()
        layout.addWidget(self.problem)
        self.cancel_button, self.accept_button, buttons = _buttons(self, "Renommer")
        layout.addLayout(buttons)
        self.label_edit.textChanged.connect(lambda _t: self._check(True))
        self._check(False)
        self.label_edit.selectAll()
        self.label_edit.setFocus()

    def label(self) -> str:
        return self.label_edit.text().strip()

    def _check(self, show: bool) -> bool:
        problem = libraries.label_problem(self.label_edit.text(), self._others)
        _show_problem(self.problem, problem if show else None, self.label_edit)
        self.accept_button.setEnabled(problem is None)
        return problem is None


# --------------------------------------------------------------------------------------------- the import


class LibraryImportDialog(QDialog):
    """A valid library file is found: create a NEW library from it, or replace an existing one (with the list of what
    is replaced shown before anything happens)."""

    def __init__(
        self,
        loaded: libraries.LibraryFile,
        ws: model.Workspace,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._loaded, self._ws = loaded, ws
        items = libraries.entries(ws)
        self._existing = [item.code for item in items]
        self._labels = [item.label for item in items]
        self.setWindowTitle("Importer une bibliothèque")
        self.setModal(True)
        self.setMinimumSize(580, 440)
        self.resize(680, 600)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(10)
        heading = QLabel("Importer une bibliothèque")
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        self.summary = muted(
            f"Fichier : « {loaded.label} » ({loaded.code}), exporté le {loaded.date.replace('T', ' à ')} par la "
            f"version {loaded.app_version}. Le fichier est valide ; rien n’est encore importé."
        )
        self.summary.setAccessibleName("Contenu du fichier")
        layout.addWidget(self.summary)
        self.group = QButtonGroup(self)
        self.new_radio = QRadioButton("Créer une nouvelle bibliothèque")
        self.replace_radio = QRadioButton("Remplacer une bibliothèque existante")
        for radio in (self.new_radio, self.replace_radio):
            self.group.addButton(radio)
        self.new_radio.setChecked(True)
        layout.addWidget(self.new_radio)
        self.code_edit = QLineEdit(libraries.free_code(ws, loaded.code))
        self.code_edit.setAccessibleName("Code de la nouvelle bibliothèque")
        self.code_edit.setMaxLength(24)
        self.label_edit = QLineEdit(libraries.free_label(ws, loaded.label))
        self.label_edit.setAccessibleName("Nom de la nouvelle bibliothèque")
        self.label_edit.setMaxLength(libraries.LABEL_MAX + 10)
        pair = QHBoxLayout()
        pair.setSpacing(12)
        pair.addWidget(labeled("Code", self.code_edit), 1)
        pair.addWidget(labeled("Nom affiché", self.label_edit), 2)
        layout.addLayout(pair)
        layout.addWidget(self.replace_radio)
        self.target = Combo()
        self.target.setAccessibleName("Bibliothèque à remplacer")
        for item in items:
            self.target.addItem(item.title + (" — archivée" if item.archived else ""), item.code)
        same = self.target.findData(loaded.code)
        self.target.setCurrentIndex(max(0, same))
        layout.addWidget(labeled("Bibliothèque à remplacer", self.target))
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setAccessibleName("Ce qui serait remplacé")
        self.details.setMinimumHeight(110)
        layout.addWidget(self.details, 1)
        self.problem = _problem_label()
        layout.addWidget(self.problem)
        self.cancel_button, self.accept_button, buttons = _buttons(self, "Importer")
        layout.addLayout(buttons)
        self.group.buttonToggled.connect(lambda *_a: self._refresh())
        self.target.currentIndexChanged.connect(lambda _i: self._refresh())
        self.code_edit.textChanged.connect(lambda _t: self._refresh(show=True))
        self.label_edit.textChanged.connect(lambda _t: self._refresh(show=True))
        self._refresh()
        self.new_radio.setFocus()

    def mode(self) -> str:
        return IMPORT_REPLACE if self.replace_radio.isChecked() else IMPORT_NEW

    def replacement(self) -> list[str]:
        code = str(self.target.currentData() or "")
        old = self._ws.libraries.get(code, {})
        lines = libraries.replacement_lines(old, self._loaded.library)
        users = libraries.users(self._ws, code) if code in self._existing else []
        if users:
            lines.append(
                f"{len(users)} CV de cette langue suivent le nouveau contenu : {libraries.cv_list(self._ws, code)}."
            )
        return lines

    def _refresh(self, show: bool = False) -> None:
        creating = self.mode() == IMPORT_NEW
        self.code_edit.setEnabled(creating)
        self.label_edit.setEnabled(creating)
        self.target.setEnabled(not creating)
        problem = None
        if creating:
            problem = libraries.code_problem(
                self.code_edit.text().strip().lower(), self._existing
            ) or libraries.label_problem(self.label_edit.text(), self._labels)
            self.details.setPlainText(
                f"Une nouvelle bibliothèque « {self.label_edit.text().strip()} » ({self.code_edit.text().strip().lower()}) "
                "est créée avec le contenu du fichier. Aucune bibliothèque existante n’est modifiée."
            )
        else:
            name = self.target.currentText()
            self.details.setPlainText(
                f"La bibliothèque {name} est REMPLACÉE par le contenu du fichier :\n\n"
                + "\n".join(f"- {line}" for line in self.replacement())
                + "\n\nSon nom et son rang dans la liste ne changent pas. Une copie de vos fichiers enregistrés est "
                "faite avant l’import, et Ctrl+Z l’annule tant que vous n’avez pas enregistré."
            )
        _show_problem(self.problem, problem if show else None, self.code_edit, self.label_edit)
        self.accept_button.setEnabled(problem is None)

    def choice(self) -> LibraryImport:
        if self.mode() == IMPORT_REPLACE:
            return LibraryImport(IMPORT_REPLACE, str(self.target.currentData()), "")
        return LibraryImport(IMPORT_NEW, self.code_edit.text().strip().lower(), self.label_edit.text().strip())
