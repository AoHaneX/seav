"""« Remplir avec une IA » : choose the filled template (a file, or the answer pasted), read it, show what it holds and
what would happen, then let the user confirm. Nothing is changed here: the window applies `outcome` (ADR 0011).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import profile_import, profile_markdown
from .exports_page import Choice
from .widgets import CheckBox, muted

HELP = (
    "1. Obtenez le modèle.   2. Donnez-le à votre IA avec vos informations (CV, notes).   "
    "3. Importez ici sa réponse, en fichier ou en texte collé."
)
PRIVACY = "SeaV n’envoie rien sur Internet : c’est vous qui donnez le fichier à votre IA."
EXAMPLES_WARNING = (
    "Votre profil contient encore des exemples de démonstration. Un import « Ajouter » les garderait à côté de vos "
    "données. Vous pouvez les retirer avant d’importer (sans rien perdre : une copie est faite), ou continuer."
)
SAFETY = "Rien n’est enregistré tant que vous n’enregistrez pas ; Ctrl+Z annule l’import."
SOURCES = (("file", "Un fichier"), ("paste", "Texte collé"))
MODES = ((profile_import.ADD, "Ajouter à mon profil"), (profile_import.REPLACE, "Remplacer mon profil"))
FILE_FILTER = "Modèle rempli (*.md *.markdown *.txt);;Tous les fichiers (*)"


class ImportDialog(QDialog):
    template_requested = Signal()
    cleanup_requested = Signal()

    def __init__(
        self,
        profile: Callable[[], dict[str, Any]],
        reserved: Callable[[], Mapping[str, Any]],
        start_dir: Path | None = None,
        parent: QWidget | None = None,
        examples: Callable[[], int] | None = None,
        target: tuple[str, str] = ("", ""),
    ) -> None:
        super().__init__(parent)
        self._profile, self._reserved, self._start, self._examples = profile, reserved, start_dir, examples
        self.target_code, self.target_name = target  # the library the import goes into: chosen, never inferred
        self.parsed: profile_markdown.ParseResult | None = None
        self.outcome: profile_import.Outcome | None = None
        self.setWindowTitle("Remplir mon profil avec une IA")
        self.setModal(True)
        self.setMinimumSize(700, 480)
        self.resize(940, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(9)

        top = QHBoxLayout()
        top.setSpacing(14)
        heading = QLabel("Remplir mon profil avec une IA")
        heading.setObjectName("cardTitle")
        self.template_button = QPushButton("Obtenir le modèle…")
        self.template_button.setToolTip("Étape 1 : enregistrer le fichier modèle à donner à votre IA")
        self.template_button.clicked.connect(self.template_requested)
        top.addWidget(heading, 1)
        top.addWidget(self.template_button)
        layout.addLayout(top)
        self.target_label = QLabel(
            f"Bibliothèque cible : {self.target_name} ({self.target_code})"
            if self.target_code
            else "Bibliothèque cible : ?"
        )
        self.target_label.setObjectName("cardTitle")
        self.target_label.setTextFormat(Qt.TextFormat.PlainText)
        self.target_label.setAccessibleName(self.target_label.text())
        self.target_label.setToolTip("Le contenu importé va dans cette bibliothèque, et nulle part ailleurs.")
        layout.addWidget(self.target_label)
        layout.addWidget(muted(f"{HELP}\n{PRIVACY}"))
        self.examples_box = self._build_examples_warning()
        layout.addWidget(self.examples_box)

        self.source = Choice(SOURCES, "Source")
        self.source.changed.connect(self._source_changed)
        layout.addWidget(self.source)
        self.inputs = QStackedWidget()
        file_page, paste_page = QWidget(), QWidget()
        row = QHBoxLayout(file_page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        row.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.file_button = QPushButton("Choisir un fichier…")
        self.file_button.setToolTip("Le fichier .md rempli par votre IA (il est lu et analysé tout de suite)")
        self.file_button.clicked.connect(self.choose_file)
        self.file_label = muted("Aucun fichier choisi.")
        self.file_label.setAccessibleName("Fichier choisi")
        row.addWidget(self.file_button)
        row.addWidget(self.file_label, 1)
        column = QHBoxLayout(paste_page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        self.paste = QPlainTextEdit()
        self.paste.setAccessibleName("Réponse de l’IA à coller")
        self.paste.setPlaceholderText("Collez ici la réponse de votre IA (Ctrl+V), puis « Analyser » (Ctrl+Entrée).")
        self.paste.setTabChangesFocus(True)
        self.paste.setFixedHeight(84)
        self.analyse_button = QPushButton("Analyser")
        self.analyse_button.setToolTip("Lire le texte collé (Ctrl+Entrée)")
        self.analyse_button.clicked.connect(self.analyse_pasted)
        column.addWidget(self.paste, 1)
        column.addWidget(self.analyse_button, 0, Qt.AlignmentFlag.AlignTop)
        self.inputs.addWidget(file_page)
        self.inputs.addWidget(paste_page)
        self.inputs.setFixedHeight(86)
        layout.addWidget(self.inputs)
        for keys in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(keys), self.paste).activated.connect(self.analyse_pasted)

        results = QHBoxLayout()
        results.setSpacing(12)
        self.report_box = self._result_box("Ce qui a été lu", "Rapport de lecture")
        self.preview_box = self._result_box("Ce qui sera fait", "Aperçu de l’import")
        for label, box in (self.report_box, self.preview_box):
            side = QVBoxLayout()
            side.setSpacing(4)
            side.addWidget(label)
            side.addWidget(box, 1)
            results.addLayout(side, 1)
        layout.addLayout(results, 1)

        options = QHBoxLayout()
        options.setSpacing(16)
        self.mode = Choice(MODES, "Mode d’import")
        self.mode.changed.connect(self.refresh_preview)
        self.skip_box = CheckBox("Ne pas importer les éléments à confirmer")
        self.skip_box.setToolTip("Laisse de côté tout bloc où l’IA a écrit « à confirmer »")
        self.skip_box.toggled.connect(self.refresh_preview)
        options.addWidget(self.mode)
        options.addWidget(self.skip_box)
        options.addStretch(1)
        layout.addLayout(options)

        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        self.safety = muted(SAFETY)
        self.close_button = QPushButton("Fermer")
        self.close_button.clicked.connect(self.reject)
        self.import_button = QPushButton("Importer")
        self.import_button.setObjectName("primary")
        self.import_button.setDefault(True)
        self.import_button.clicked.connect(self.accept_import)
        bottom.addWidget(self.safety, 1)
        bottom.addWidget(self.close_button)
        bottom.addWidget(self.import_button)
        layout.addLayout(bottom)
        self._set_empty()
        self.refresh_examples()
        self.setTabOrder(self.template_button, self.source.buttons["file"])

    def _build_examples_warning(self) -> QFrame:
        """A calm warning, never blocking: the profile still holds examples that the import would sit beside."""
        box = QFrame()
        box.setObjectName("demoBanner")
        row = QHBoxLayout(box)
        row.setContentsMargins(12, 6, 10, 6)
        self.examples_text = QLabel(EXAMPLES_WARNING)
        self.examples_text.setObjectName("demoText")
        self.examples_text.setWordWrap(True)
        self.examples_text.setAccessibleName("Exemples dans votre profil")
        self.cleanup_button = QPushButton("Nettoyer les exemples…")
        self.cleanup_button.setToolTip("Ouvrir le nettoyage : vous choisissez ce qui est retiré, avant d’importer")
        self.cleanup_button.clicked.connect(self.cleanup_requested)
        row.addWidget(self.examples_text, 1)
        row.addWidget(self.cleanup_button)
        box.setVisible(False)
        return box

    def refresh_examples(self) -> None:
        """Show the warning while the profile holds things that look like the shipped examples."""
        count = self._examples() if self._examples is not None else 0
        self.examples_box.setVisible(count > 0)
        self.refresh_preview()

    def _result_box(self, title: str, name: str) -> tuple[QLabel, QPlainTextEdit]:
        label = QLabel(title)
        label.setObjectName("field")
        box = QPlainTextEdit()
        box.setReadOnly(True)
        box.setAccessibleName(name)
        box.setMinimumHeight(110)
        label.setBuddy(box)
        return label, box

    # -- choosing
    def _source_changed(self) -> None:
        self.inputs.setCurrentIndex(0 if self.source.value() == "file" else 1)

    def _ask_file(self) -> str:
        start = str(self._start) if self._start else ""
        path, _ = QFileDialog.getOpenFileName(self, "Choisir le fichier rempli", start, FILE_FILTER)
        return path

    def choose_file(self) -> bool:
        path = self._ask_file()
        if not path:
            return False
        return self.load_file(Path(path))

    def load_file(self, path: Path) -> bool:
        self.file_label.setText(path.name)
        try:
            with open(path, "rb") as handle:
                data = handle.read(profile_markdown.MAX_BYTES + 1)
        except OSError as error:
            self.file_label.setText(f"{path.name} : illisible")
            self._show(None, f"Impossible de lire le fichier : {error.strerror or error}.")
            return False
        self._show(profile_markdown.parse_bytes(data))
        return True

    def analyse_pasted(self) -> None:
        self._show(profile_markdown.parse(self.paste.toPlainText()))

    # -- showing
    def _set_empty(self) -> None:
        self.report_box[1].setPlainText("Choisissez le fichier rempli par votre IA, ou collez sa réponse.")
        self.preview_box[1].setPlainText("")
        self.import_button.setEnabled(False)

    def _show(self, result: profile_markdown.ParseResult | None, problem: str = "") -> None:
        self.parsed, self.outcome = result, None
        if result is None:
            self.report_box[1].setPlainText(problem)
            self.preview_box[1].setPlainText("")
            self.import_button.setEnabled(False)
            return
        lines = result.report.lines()
        if self.language_mismatch():
            lines.insert(0, self.mismatch_text())
        self.report_box[1].setPlainText("\n".join(lines))
        self.refresh_preview()

    def language_mismatch(self) -> bool:
        """True when a translation template says it is for another language than the library chosen."""
        declared = self.parsed.declared_target if self.parsed else ""
        return bool(declared and self.target_code and declared != self.target_code)

    def mismatch_text(self) -> str:
        declared = self.parsed.declared_target if self.parsed else ""
        return (
            f"ATTENTION : ce fichier est un modèle de traduction pour la langue « {declared} », mais la bibliothèque "
            f"cible est {self.target_name} ({self.target_code})."
        )

    def confirm_mismatch(self) -> bool:
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            "Langue différente ?",
            f"{self.mismatch_text()}\n\nImporter ce texte dans {self.target_name} ({self.target_code}) risque d’y "
            "mélanger deux langues. Voulez-vous continuer ?",
            parent=self,
        )
        accept = box.addButton("Importer quand même", QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is accept

    def refresh_preview(self) -> None:
        self.outcome = None
        self.import_button.setEnabled(False)
        if self.parsed is None:
            return
        if not self.parsed.importable:
            self.preview_box[1].setPlainText("Rien d’exploitable dans ce texte : voir le rapport à gauche.")
            return
        try:
            outcome = profile_import.build(
                self._profile(),
                self.parsed.draft,
                self.parsed.flags,
                self.mode.value(),
                self.skip_box.isChecked(),
                self._reserved(),
            )
        except profile_import.ImportRefused as error:
            self.preview_box[1].setPlainText(f"{error}\nRien n’a été modifié.")
            return
        lines = outcome.lines()
        if self.mode.value() == profile_import.REPLACE and outcome.changed:
            lines = ["Mode « Remplacer » : les parties du fichier remplacent les vôtres.", *lines]
        self.preview_box[1].setPlainText("\n".join(lines))
        self.outcome = outcome
        self.import_button.setEnabled(outcome.changed)

    # -- confirming
    def confirm_replace(self, outcome: profile_import.Outcome) -> bool:
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            "Remplacer mon profil ?",
            "Ces parties de votre profil vont être remplacées par celles du fichier :\n\n"
            f"{outcome.replace_warning() or '- (rien)'}\n\n"
            "Les éléments déjà présents gardent leurs réglages ; vos photos, recommandations, CV et apparence ne "
            "changent pas. Rien n’est enregistré : Ctrl+Z annule l’import.",
            parent=self,
        )
        accept = box.addButton("Remplacer", QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is accept

    def accept_import(self) -> None:
        outcome = self.outcome
        if outcome is None or not outcome.changed:
            return
        if self.language_mismatch() and not self.confirm_mismatch():
            return
        if outcome.mode == profile_import.REPLACE and not self.confirm_replace(outcome):
            return
        self.accept()
