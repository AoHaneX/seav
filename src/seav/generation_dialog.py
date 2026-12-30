"""« Génération avec une IA » : what an assistant does by default for this workspace (ADR 0027).

A single dialog, reached from the File menu, so that the main screens stay as they are. It only collects the values:
`GenerationDialog.patch()` is what `generation_prefs.update` takes. The assistant reads the same preferences through the
API (`prefs.get`); the free instruction can never override a permission or a security rule.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import generation_prefs as prefs_module
from .widgets import CheckBox, Combo, muted

CHOICES = {
    "strategy": (
        ("balanced", "Équilibrée (par défaut)"),
        ("targeted", "Très ciblée sur l’offre"),
        ("career", "Valorisation du parcours"),
        ("technical", "Technique"),
        ("generalist", "Généraliste"),
    ),
    "priority": (("relevance", "Pertinence"), ("readability", "Lisibilité"), ("completeness", "Complétude")),
    "detail": (("concise", "Concis"), ("standard", "Standard"), ("detailed", "Détaillé")),
    "tone": (("professional", "Professionnel"), ("natural", "Naturel"), ("technical", "Technique")),
    "hook": (("short", "Courte"), ("long", "Longue")),
    "validation": (
        ("automatic", "Automatique : ce que j’ai fourni est utilisable tout de suite"),
        ("assisted", "Assistée : seul l’évident est validé, le reste est à vérifier"),
        ("strict", "Stricte : tout attend ma confirmation"),
    ),
}
INCLUDE = (
    ("transferable_skills", "Compétences transférables"),
    ("important_experiences", "Expériences importantes"),
    ("projects", "Projets personnels"),
    ("certifications", "Certifications"),
    ("complements", "Informations complémentaires"),
)
EDITORIAL = (
    ("reword", "Reformulation autorisée"),
    ("preserve_text", "Conserver mes textes strictement"),
    ("highlight_achievements", "Mettre les réalisations en avant"),
    ("translate", "Traduction autorisée"),
)
AUTONOMY = (
    ("application_cvs", "Créer seul les CV de candidature"),
    ("enrich", "Enrichir le contenu si le CV est trop vide"),
    ("layout", "Optimiser la mise en page"),
    ("verify_before_export", "Vérifier avant d’exporter"),
    ("preferred_theme", "Utiliser mon thème préféré"),
    ("both_formats", "Générer les deux formats"),
)


def _section(title: str) -> QLabel:
    label = QLabel(title)
    label.setObjectName("cardTitle")
    return label


def _row(text: str, widget: QWidget) -> QWidget:
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    caption = QLabel(text)
    caption.setBuddy(widget)
    layout.addWidget(caption)
    layout.addWidget(widget)
    return holder


def _combo(name: str, current: str) -> Combo:
    combo = Combo()
    for value, label in CHOICES[name]:
        combo.addItem(label, value)
    combo.setCurrentIndex(max(0, combo.findData(current)))
    return combo


def _spin(low: int, high: int, value: int, suffix: str = "") -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(low, high)
    spin.setValue(value)
    spin.setSuffix(suffix)
    return spin


class GenerationDialog(QDialog):
    """The preferences as fields; `patch()` gives the whole current set (the engine keeps only what differs)."""

    def __init__(self, current: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Génération avec une IA")
        self.setModal(True)
        self.setMinimumSize(420, 320)  # the middle scrolls: the buttons stay in reach on a small screen
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 20, 22, 16)
        outer.setSpacing(10)
        heading = QLabel("Génération avec une IA")
        heading.setObjectName("cardTitle")
        outer.addWidget(heading)
        outer.addWidget(
            muted(
                "Ce que votre assistant fait par défaut quand vous lui donnez une offre. Il peut toujours en faire "
                "autrement si vous le lui demandez."
            )
        )
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        form = QVBoxLayout(body)
        form.setContentsMargins(0, 0, 8, 0)
        form.setSpacing(10)
        area.setWidget(body)
        outer.addWidget(area, 1)

        self.language = QLineEdit(current["language"])
        self.language.setMaxLength(2)
        self.theme = QLineEdit(current["theme"])
        self.theme.setPlaceholderText("vide : le thème par défaut")
        self.formats = {name: CheckBox(label) for name, label in (("graphique", "Graphique"), ("ats", "ATS"))}
        for name, box in self.formats.items():
            box.setChecked(name in current["formats"])
        self.preferred = _spin(1, 4, current["preferred_pages"])
        self.maximum = _spin(1, 4, current["max_pages"])
        self.fill = _spin(50, 100, current["target_fill"], " %")
        self.strategy = _combo("strategy", current["strategy"])
        self.priority = _combo("priority", current["priority"])
        self.detail = _combo("detail", current["detail"])
        form.addWidget(_section("Génération"))
        for text, widget in (
            ("Langue par défaut (code à 2 lettres)", self.language),
            ("Thème préféré", self.theme),
            ("Pages préférées", self.preferred),
            ("Pages maximum", self.maximum),
            ("Remplissage visé", self.fill),
            ("Stratégie", self.strategy),
            ("Priorité", self.priority),
            ("Niveau de détail", self.detail),
        ):
            form.addWidget(_row(text, widget))
        form.addWidget(QLabel("Formats"))
        for box in self.formats.values():
            form.addWidget(box)
        self.include = self._boxes(form, "Inclure", INCLUDE, current["include"])

        editorial = current["editorial"]
        self.tone = _combo("tone", editorial["tone"])
        self.hook = _combo("hook", editorial["hook"])
        form.addWidget(_section("Rédaction"))
        form.addWidget(_row("Ton", self.tone))
        form.addWidget(_row("Accroche", self.hook))
        self.editorial = self._boxes(form, "", EDITORIAL, editorial)

        autonomy = current["autonomy"]
        self.validation = _combo("validation", autonomy["validation"])
        form.addWidget(_section("Autonomie de l’assistant"))
        form.addWidget(_row("Validation de ce que j’importe", self.validation))
        self.autonomy = self._boxes(form, "", AUTONOMY, autonomy)

        self.instruction = QPlainTextEdit(current["instruction"])
        self.instruction.setPlaceholderText("Optionnel. Exemple : toujours une accroche en première personne.")
        self.instruction.setFixedHeight(72)
        form.addWidget(_section("Consigne personnelle"))
        form.addWidget(_row("Texte transmis à l’assistant", self.instruction))
        form.addWidget(
            muted(
                "Cette consigne ne peut pas contourner les autorisations, la sécurité ni les restrictions d’accès "
                "aux fichiers."
            )
        )
        form.addStretch(1)

        self.error = muted("", "error")
        self.error.hide()
        outer.addWidget(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Enregistrer")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        reset = buttons.addButton("Valeurs par défaut", QDialogButtonBox.ButtonRole.ResetRole)
        reset.clicked.connect(self._reset)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        self.resize(500, 640)

    def _boxes(
        self, form: QVBoxLayout, title: str, rows: tuple[tuple[str, str], ...], values: dict[str, Any]
    ) -> dict[str, CheckBox]:
        if title:
            form.addWidget(_section(title))
        boxes = {}
        for key, label in rows:
            box = CheckBox(label)
            box.setChecked(bool(values[key]))
            form.addWidget(box)
            boxes[key] = box
        return boxes

    def _reset(self) -> None:
        self.language.setText(prefs_module.DEFAULTS["language"])
        self.theme.clear()
        for name, box in self.formats.items():
            box.setChecked(name in prefs_module.DEFAULTS["formats"])
        defaults = prefs_module.DEFAULTS
        self.preferred.setValue(defaults["preferred_pages"])
        self.maximum.setValue(defaults["max_pages"])
        self.fill.setValue(defaults["target_fill"])
        for combo, group, key in (
            (self.strategy, defaults, "strategy"),
            (self.priority, defaults, "priority"),
            (self.detail, defaults, "detail"),
            (self.tone, defaults["editorial"], "tone"),
            (self.hook, defaults["editorial"], "hook"),
            (self.validation, defaults["autonomy"], "validation"),
        ):
            combo.setCurrentIndex(max(0, combo.findData(group[key])))
        for boxes, group in (
            (self.include, defaults["include"]),
            (self.editorial, defaults["editorial"]),
            (self.autonomy, defaults["autonomy"]),
        ):
            for key, box in boxes.items():
                box.setChecked(bool(group[key]))
        self.instruction.clear()

    def patch(self) -> dict[str, Any]:
        """The values as `generation_prefs.update` takes them."""
        return {
            "language": self.language.text().strip().lower(),
            "theme": self.theme.text().strip(),
            "formats": [name for name, box in self.formats.items() if box.isChecked()],
            "preferred_pages": self.preferred.value(),
            "max_pages": max(self.preferred.value(), self.maximum.value()),
            "target_fill": self.fill.value(),
            "strategy": self.strategy.currentData(),
            "priority": self.priority.currentData(),
            "detail": self.detail.currentData(),
            "include": {key: box.isChecked() for key, box in self.include.items()},
            "editorial": {
                "tone": self.tone.currentData(),
                "hook": self.hook.currentData(),
                **{key: box.isChecked() for key, box in self.editorial.items()},
            },
            "autonomy": {
                "validation": self.validation.currentData(),
                **{key: box.isChecked() for key, box in self.autonomy.items()},
            },
            "instruction": self.instruction.toPlainText().strip(),
        }

    def accept(self) -> None:
        """Keep the dialog open, with the reason, when a value cannot be kept."""
        try:
            prefs_module.preview_patch(self.patch())
        except prefs_module.PrefsError as error:
            self.error.setText(str(error))
            self.error.show()
            return
        super().accept()
