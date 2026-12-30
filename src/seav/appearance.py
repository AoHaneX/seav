"""The "Couleurs et texte" page: every colour of styles/theme.css and the two text-size sliders."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from . import engine, theme
from .widgets import Card, Slider, muted, repolish

COLOR_PATTERN = re.compile(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6})")
HEX_PATTERN = re.compile(r"#[0-9a-fA-F]{6}")
COLOR_NAMES = {
    "--navy": "Bleu nuit",
    "--navy-deep": "Bleu abysse",
    "--panel": "Panneaux",
    "--turquoise": "Turquoise",
    "--focus": "Surbrillance",
    "--copper": "Cuivre",
    "--copper-light": "Cuivre clair",
    "--brass": "Laiton",
    "--paper": "Papier",
    "--ice": "Fond glacé",
    "--ink": "Texte principal",
    "--muted": "Texte discret",
    "--border": "Traits et bordures",
}
COLOR_USES = {  # where a colour shows in the CV, for the line under its name
    "--navy": "début du dégradé de l’en-tête, titres des compétences",
    "--navy-deep": "fin du dégradé de l’en-tête",
    "--panel": "fonds des encadrés",
    "--turquoise": "poste, liens et soulignements",
    "--focus": "bulles décoratives de l’en-tête",
    "--copper": "traits sous les titres et puces",
    "--copper-light": "touches de cuivre clair",
    "--brass": "touches de laiton",
    "--paper": "fond de la page",
    "--ice": "fond de la colonne de droite",
    "--ink": "texte principal",
    "--muted": "dates et petits détails",
    "--border": "traits fins et séparations",
}
SCALE_MIN, SCALE_MAX = round(engine.TEXT_SCALE_MIN * 100), round(engine.TEXT_SCALE_MAX * 100)
COLOR_EXAMPLE = "#123ABC"
LAYOUTS = (("visuel", "CV graphique"), ("ats", "CV ATS"))


class AppearancePage(QWidget):
    changed = Signal()

    def __init__(self, theme_text: str) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self.colors: dict[str, QLineEdit] = {}
        self.swatches: dict[str, QFrame] = {}
        self.problems: dict[str, QLabel] = {}
        self.sliders: dict[str, Slider] = {}
        self.slider_labels: dict[str, QLabel] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        layout.addWidget(self._text_card(theme_text))
        layout.addWidget(self._colors_card(theme_text))
        layout.addStretch(1)

    # -- text size
    def _text_card(self, theme_text: str) -> Card:
        card = Card(
            "Taille du texte",
            accent=theme.ACCENT_LOOK,
            hint="Agrandissez ou réduisez les caractères du CV : 100 % correspond à la taille d’origine. "
            "Si le PDF dépasse une page, essayez de réduire un peu.",
        )
        for layout_name, title in LAYOUTS:
            line = QHBoxLayout()
            line.setSpacing(12)
            name = QLabel(f"Texte du {title}")
            name.setObjectName("subTitle")
            name.setMinimumWidth(170)
            slider = Slider()
            slider.setRange(SCALE_MIN, SCALE_MAX)
            slider.setTickInterval(5)
            slider.setPageStep(5)
            slider.setValue(round(engine.read_text_scale(theme_text, layout_name) * 100))
            slider.setAccessibleName(f"Taille du texte du {title}, en pourcentage")
            name.setBuddy(slider)
            value = QLabel()
            value.setMinimumWidth(52)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setObjectName("subTitle")
            slider.valueChanged.connect(lambda number, label=value: self._scale_changed(label, number))
            value.setText(f"{slider.value()} %")
            for widget, stretch in ((name, 0), (slider, 1), (value, 0)):
                line.addWidget(widget, stretch)
            card.body.addLayout(line)
            self.sliders[layout_name], self.slider_labels[layout_name] = slider, value
        reset = QPushButton("Remettre les deux à 100 %")
        reset.clicked.connect(self.reset_text_scales)
        reset.setToolTip("Réinitialiser la taille du texte du CV graphique et du CV ATS")
        card.body.addWidget(reset, 0, Qt.AlignmentFlag.AlignLeft)
        self.reset_button = reset
        return card

    def _scale_changed(self, label: QLabel, number: int) -> None:
        label.setText(f"{number} %")
        self.changed.emit()

    def reset_text_scales(self) -> None:
        for slider in self.sliders.values():
            slider.setValue(100)

    # -- colours
    def _colors_card(self, theme_text: str) -> Card:
        card = Card(
            "Couleurs du CV",
            accent=theme.ACCENT_CV,
            hint="Choisissez les couleurs de vos titres, fonds et traits. Elles s’appliquent au CV après "
            "l’enregistrement. Un code couleur s’écrit #123ABC.",
        )
        for name, value in COLOR_PATTERN.findall(theme_text):
            card.body.addLayout(self._color_row(name, value))
        return card

    def _color_row(self, name: str, value: str) -> QHBoxLayout:
        line = QHBoxLayout()
        line.setSpacing(12)
        friendly = COLOR_NAMES.get(name, name)
        swatch = QFrame()
        swatch.setObjectName("swatch")
        swatch.setFixedSize(40, 30)
        names = QVBoxLayout()
        names.setSpacing(0)
        title = QLabel(friendly)
        title.setObjectName("subTitle")
        names.addWidget(title)
        if name in COLOR_USES:
            names.addWidget(muted(f"Utilisée pour : {COLOR_USES[name]}", "muted"))
        problem = QLabel(f"Code couleur attendu : {COLOR_EXAMPLE}")  # text as well as a pink border (not colour alone)
        problem.setObjectName("error")
        problem.hide()
        names.addWidget(problem)
        edit = QLineEdit(value)
        edit.setFixedWidth(120)
        edit.setAccessibleName(f"Couleur {friendly}, format #123ABC")
        title.setBuddy(edit)
        button = QPushButton("Choisir…")
        button.setAccessibleName(f"Choisir la couleur {friendly}")
        button.clicked.connect(lambda _=False, field=edit: self.pick_color(field))
        edit.textChanged.connect(lambda _text, field=edit, key=name: self._color_edited(key, field))
        line.addWidget(swatch)
        line.addLayout(names, 1)
        line.addWidget(edit)
        line.addWidget(button)
        self.colors[name], self.swatches[name], self.problems[name] = edit, swatch, problem
        self._paint_swatch(name)
        return line

    def _paint_swatch(self, name: str) -> None:
        text = self.colors[name].text().strip()
        valid = bool(HEX_PATTERN.fullmatch(text))
        self.swatches[name].setStyleSheet(
            f"QFrame#swatch {{ background: {text if valid else 'transparent'}; border: 1px solid {theme.LINE}; "
            f"border-radius: 7px; }}"
        )
        field = self.colors[name]
        field.setProperty("invalid", not valid)
        field.setAccessibleDescription("" if valid else f"Code couleur invalide, attendu : {COLOR_EXAMPLE}")
        self.problems[name].setVisible(not valid)
        repolish(field)

    def _color_edited(self, name: str, field: QLineEdit) -> None:
        self._paint_swatch(name)
        self.changed.emit()

    def pick_color(self, field: QLineEdit) -> None:
        initial = field.text().strip()
        if not HEX_PATTERN.fullmatch(initial):
            initial = "#102e40"
        color = QColorDialog.getColor(QColor(initial), self, "Choisir une couleur")
        if color.isValid():
            field.setText(color.name())

    # -- undo and redo
    def state(self) -> dict[str, dict]:
        return {
            "colors": {name: field.text() for name, field in self.colors.items()},
            "scales": {name: slider.value() for name, slider in self.sliders.items()},
        }

    def restore(self, state: dict[str, dict]) -> None:
        for name, text in state["colors"].items():
            self.colors[name].setText(text)
        for name, value in state["scales"].items():
            self.sliders[name].setValue(value)

    # -- saving into theme.css (same substitutions as the original editor)
    def apply_to(self, theme_text: str) -> str:
        for name, field in self.colors.items():
            value = field.text().strip()
            if not HEX_PATTERN.fullmatch(value):
                raise ValueError(f"Couleur {name} : format attendu {COLOR_EXAMPLE}")
            theme_text = re.sub(rf"({re.escape(name)}:\s*)#[0-9a-fA-F]{{6}}", rf"\g<1>{value}", theme_text)
        for layout_name, _title in LAYOUTS:
            percent = round(self.sliders[layout_name].value())
            if not SCALE_MIN <= percent <= SCALE_MAX:
                raise ValueError(f"Taille du texte {layout_name} : choisir entre {SCALE_MIN} % et {SCALE_MAX} %.")
            theme_text = re.sub(
                rf"(--text-scale-{layout_name}:\s*)[0-9]+(?:\.[0-9]+)?", rf"\g<1>{percent / 100:.2f}", theme_text
            )
        return theme_text
