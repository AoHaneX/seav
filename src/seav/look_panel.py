"""The Apparence space: which CV is being styled, and the settings of that CV (model, banner, photo, colours, text, margins).

`CVLookPanel` edits the ``apparence`` block of one CV *in place* (the window's ``cvs``), through `appearance_model`: a
setting equal to the base look is removed from the block, so a CV that nobody styled has no block and prints as before.
`AppearanceSpace` puts the choice of the CV, "Appliquer à tous les CV" and "Revenir au style par défaut" above it, and the
older page of the base style (the colours and sizes of `styles/theme.css`) behind the last entry of the choice.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from functools import partial
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QColorDialog,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import appearance_model as look
from . import density, theme
from .appearance import HEX_PATTERN
from .exports_page import Choice
from .theme_gallery import ThemeGallery
from .widgets import Card, CheckBox, Combo, FitStack, FlowLayout, ResponsiveGrid, Slider, muted, repolish

BASE = "__base__"  # the last entry of the choice: the style every CV starts from
BASE_ENTRY = "Style de base (le point de départ de tous les CV)"
NO_PHOTO = "Votre profil n’a pas encore de photo."
SCALE_MIN, SCALE_MAX = round(look.SCALE_MIN * 100), round(look.SCALE_MAX * 100)
COLUMN_TEXT = (("2", "Deux colonnes"), ("1", "Une colonne"))
TARGET_CUSTOM = "perso"  # the choice of « Remplissage visé » that opens the slider
SINGLE_NOTE = (
    "En une colonne, tout s’écrit les uns sous les autres : la page se remplit plus vite. Si le CV déborde, "
    "réduisez la taille du texte ou masquez des éléments dans Mes CV."
)
ATS_NOTE = "Le CV ATS reste sobre et en une colonne, sans image ni décor, quel que soit ce choix."


def _compact(combo: QComboBox) -> None:
    """A choice whose width does not follow its longest entry (the page must fit a 900 px window)."""
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(14)
    combo.view().setMinimumWidth(430)  # the list of choices shows the whole text


def count_settings(block: dict[str, Any] | None) -> int:
    """How many settings a block holds (the sub-keys of its sections)."""
    return sum(len(part) if isinstance(part, dict) else 1 for part in (block or {}).values())


BANNER_PAGES = tuple(
    look.BANNER_TYPES
)  # the order of the pages of the banner stack: modele, aucune, unie, degrade, image
BANNER_LABELS = {**look.BANNER_TYPES, "image": "Mon image"}
BANNER_TEXT_ROWS = (  # the colours the banner can give the header texts: key, name, what it paints, follows (text|accent)
    ("nom", "Nom", "le nom", "text"),
    ("poste", "Poste", "l’intitulé du poste", "accent"),
    ("contact", "Coordonnées", "les coordonnées", "text"),
    ("liens", "Liens", "les liens", "text"),
    ("soulignement", "Soulignement des liens", "le trait sous les liens", "accent"),
    ("surtitre", "Surtitre", "la ligne au-dessus du nom", "accent"),
)
PART_COLUMN, PART_COLUMNS = 560, 2  # px of the narrowest card, and how many side by side at most


class ColorRow(QWidget):
    """A colour: swatch, name and use, the code to type, a button for the colour picker."""

    edited = Signal(str)  # the colour text when it is valid

    def __init__(self, name: str, use: str, value: str) -> None:
        super().__init__()
        self.name = name
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(12)
        self.swatch = QFrame()
        self.swatch.setObjectName("swatch")
        self.swatch.setFixedSize(40, 30)
        names = QVBoxLayout()
        names.setSpacing(0)
        title = QLabel(name)
        title.setObjectName("subTitle")
        names.addWidget(title)
        names.addWidget(muted(f"Utilisée pour : {use}", "muted"))
        self.problem = QLabel("Code couleur attendu : #123ABC")  # text as well as a pink border
        self.problem.setObjectName("error")
        self.problem.hide()
        names.addWidget(self.problem)
        self.edit = QLineEdit(value)
        self.edit.setFixedWidth(120)
        self.edit.setAccessibleName(f"Couleur {name}, format #123ABC")
        title.setBuddy(self.edit)
        self.pick_button = QPushButton("Choisir…")
        self.pick_button.setAccessibleName(f"Choisir la couleur {name}")
        self.pick_button.clicked.connect(self.pick)
        self.edit.textChanged.connect(self._typed)
        line.addWidget(self.swatch)
        line.addLayout(names, 1)
        line.addWidget(self.edit)
        line.addWidget(self.pick_button)
        self._paint()

    def set_text(self, value: str) -> None:
        self.edit.blockSignals(True)
        self.edit.setText(value)
        self.edit.blockSignals(False)
        self._paint()

    def _valid(self) -> bool:
        return bool(HEX_PATTERN.fullmatch(self.edit.text().strip()))

    def _paint(self) -> None:
        valid = self._valid()
        text = self.edit.text().strip()
        self.swatch.setStyleSheet(
            f"QFrame#swatch {{ background: {text if valid else 'transparent'}; border: 1px solid {theme.LINE}; "
            "border-radius: 7px; }"
        )
        self.edit.setProperty("invalid", not valid)
        self.edit.setAccessibleDescription("" if valid else "Code couleur invalide, attendu : #123ABC")
        self.problem.setVisible(not valid)
        repolish(self.edit)

    def _typed(self, _text: str) -> None:
        self._paint()
        if self._valid():
            self.edited.emit(self.edit.text().strip())

    def pick(self) -> None:
        initial = self.edit.text().strip() if self._valid() else "#102e40"
        color = QColorDialog.getColor(QColor(initial), self, "Choisir une couleur")
        if color.isValid():
            self.edit.setText(color.name())


class OptionalColor(QWidget):
    """A colour that is only set when its box is ticked (else the setting is removed and the banner decides)."""

    changed = Signal(object)  # "#rrggbb", or None when the box is unticked

    def __init__(self, name: str, use: str) -> None:
        super().__init__()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        self.box = CheckBox(f"{name} : une couleur choisie")
        self.row = ColorRow(name, use, "#000000")
        column.addWidget(self.box)
        column.addWidget(self.row)
        self.box.toggled.connect(self._toggled)
        self.row.edited.connect(self.changed.emit)

    def show_value(self, value: str | None, fallback: str) -> None:
        """Show the colour set (or, unset, the one the banner gives) without announcing anything."""
        self.box.blockSignals(True)
        self.box.setChecked(value is not None)
        self.box.blockSignals(False)
        self.row.set_text(value or fallback)
        self.row.setEnabled(value is not None)

    def _toggled(self, checked: bool) -> None:
        self.row.setEnabled(checked)
        self.changed.emit(self.row.edit.text().strip() if checked and self.row._valid() else None)


def _replace(block: dict[str, Any], new: dict[str, Any]) -> None:
    block.clear()
    block.update(new)


class CVLookPanel(QWidget):
    """The settings of one CV; every change is written to its ``apparence`` block and announced by `changed`."""

    changed = Signal()
    banner_image_requested = Signal()
    photo_page_requested = Signal()
    optimize_requested = Signal(str)  # the CV id: « Optimiser automatiquement… »
    restore_requested = Signal(str)  # the CV id: « Revenir aux réglages précédents »

    def __init__(
        self,
        cvs: Callable[[], dict[str, dict[str, Any]]],
        base_colors: Callable[[], dict[str, str]],
        base_scales: Callable[[], dict[str, int]],
        has_photo: Callable[[], bool],
        picture: Callable[[str], bytes | None],
    ) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self._cvs, self._base_colors, self._base_scales = cvs, base_colors, base_scales
        self._has_photo, self._picture = has_photo, picture
        self.cv_id = ""
        self.restorable: set[str] = (
            set()
        )  # the CVs whose layout the optimiser changed (the window keeps what was before)
        self._loading = False
        self._before_fix: dict[str, Any] | None = None  # the look before « Corriger automatiquement le contraste »
        self.setting_choices: dict[tuple[str, str], Choice] = {}  # the settings of `look.CHOICES`, one choice each
        self.aside_boxes: dict[str, CheckBox] = {}
        self.break_boxes: dict[str, CheckBox] = {}
        self.density_sliders: dict[str, tuple[Slider, QLabel, QWidget]] = {}
        layout = ResponsiveGrid(PART_COLUMN, PART_COLUMNS, 16)  # two columns on a wide window, one on a narrow one
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(layout)
        self.parts: dict[str, Card] = {}  # card of each part of the page, by the key the quality checks use
        for key, card in (
            ("modele", self._model_card()),
            ("disposition", self._layout_card()),
            ("banniere", self._banner_card()),
            ("banniere_fine", self._banner_fine_card()),
            ("photo", self._photo_card()),
            ("couleurs", self._colors_card()),
            ("texte", self._text_card()),
            ("decor", self._decor_card()),
            ("espacement", self._spacing_card()),
            ("marges", self._margins_card()),
            ("densite", self._density_card()),
        ):
            self.parts[key] = card
            layout.addWidget(card)

    def focus_part(self, part: str) -> QWidget | None:
        """Give the keyboard to the first control of a card (`parts`) and return it, for the window to scroll to."""
        card = self.parts.get(part)
        if card is None:
            return None
        if card.toggle is not None and not card.toggle.isChecked():
            card.toggle.setChecked(True)  # a folded card hides what the caller is looking for
        target = next(
            (
                widget
                for widget in card.findChildren(QWidget)
                if widget.focusPolicy() != Qt.FocusPolicy.NoFocus and widget.isEnabled() and widget.isVisibleTo(card)
            ),
            card,
        )
        target.setFocus()
        return target

    # -- reading and writing the block
    def block(self) -> dict[str, Any]:
        cv = self._cvs().get(self.cv_id)
        return look.normalise(copy.deepcopy(cv.get("apparence", {}))) if cv else {}

    def _write(self, change: Callable[[dict[str, Any]], None]) -> None:
        if self._loading or self.cv_id not in self._cvs():
            return
        self._before_fix = None  # any other edit makes the undo of the contrast fix unsafe
        self.contrast_undo.setVisible(False)
        block = self.block()
        change(block)
        block = look.normalise(block)
        cv = self._cvs()[self.cv_id]
        if block:
            cv["apparence"] = block
        else:
            cv.pop("apparence", None)
        self._sync_view(block)
        self.changed.emit()

    def _set(self, section: str, key: str, value: Any, default: Any = None) -> None:
        """Set a setting, or remove it when it is the same as the base look (the CV then follows the base)."""

        def change(block: dict[str, Any]) -> None:
            part = block.setdefault(section, {})
            if value is None or value == default:
                part.pop(key, None)
            else:
                part[key] = value

        self._write(change)

    # -- the cards
    def _model_card(self) -> Card:
        card = Card(
            "Modèle",
            accent=theme.ACCENT_LOOK,
            fold=True,
            hint="Le style des titres et des colonnes du CV graphique. Le contenu ne change pas.",
        )
        self.style_choice = Choice(tuple(look.STYLES.items()), "Modèle du CV graphique", look.STYLE_NOTES)
        self.style_choice.changed.connect(self._style_changed)
        card.body.addWidget(self.style_choice)
        self.style_note = muted("")
        card.body.addWidget(self.style_note)
        self.columns_choice = Choice(COLUMN_TEXT, "Colonnes du CV graphique")
        self.columns_choice.changed.connect(self._columns_changed)
        card.body.addWidget(self.columns_choice)
        self.columns_note = muted("")
        card.body.addWidget(self.columns_note)
        card.body.addWidget(muted(ATS_NOTE))
        return card

    def _style_changed(self) -> None:
        style = self.style_choice.value()
        self._set("modele", "style", style, look.DEFAULT_STYLE)

    def _columns_changed(self) -> None:
        self._set("modele", "colonnes", int(self.columns_choice.value()), look.DEFAULT_COLUMNS)

    def _banner_card(self) -> Card:
        card = Card(
            "Bannière",
            accent=theme.ACCENT_LOOK,
            fold=True,
            hint="La bande en haut du CV graphique. Le texte de l’en-tête devient clair ou sombre tout seul, "
            "selon la couleur choisie.",
        )
        self.banner_choice = Choice(tuple(BANNER_LABELS.items()), "Type de bannière")
        self.banner_choice.changed.connect(self._banner_type_changed)
        card.body.addWidget(self.banner_choice)
        self.banner_stack = FitStack()
        # the pages follow BANNER_PAGES: model, none, solid, gradient, picture
        presets = QWidget()
        flow = FlowLayout(presets, 10)
        self.preset_group = QButtonGroup(self)
        self.preset_group.setExclusive(True)
        self.preset_buttons: dict[str, QPushButton] = {}
        for key, preset in look.PRESETS.items():
            button = QPushButton(preset["label"])
            button.setCheckable(True)
            button.setFixedSize(132, 62)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(preset["note"])
            button.setAccessibleName(f"Modèle de bannière {preset['label']}")
            first, last = preset["stops"][0], preset["stops"][-1]
            button.setStyleSheet(
                f"QPushButton {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {first}, stop:1 {last}); "
                f"color: {preset['text']}; border: 2px solid {theme.LINE}; border-radius: 12px; font-weight: 700; }}"
                f"QPushButton:checked {{ border: 3px solid {theme.CYAN}; }}"
                "QPushButton:focus { border: 3px solid #ffffff; }"
            )
            button.clicked.connect(lambda _=False, name=key: self._preset_chosen(name))
            self.preset_group.addButton(button)
            self.preset_buttons[key] = button
            flow.addWidget(button)
        self.banner_stack.addWidget(presets)
        self.banner_stack.addWidget(
            muted("Pas de bande colorée : l’en-tête est écrit sur le fond de la page, en couleur foncée.")
        )
        solid = QWidget()
        solid_layout = QVBoxLayout(solid)
        solid_layout.setContentsMargins(0, 0, 0, 0)
        self.solid_row = ColorRow("Couleur de la bannière", "la bande en haut du CV graphique", look.SOLID_DEFAULT)
        self.solid_row.edited.connect(
            lambda text: self._write(lambda b: self._banner(b, {"type": "unie", "couleur": text}))
        )
        solid_layout.addWidget(self.solid_row)
        self.banner_stack.addWidget(solid)
        self.banner_stack.addWidget(self._gradient_page())
        picture = QWidget()
        picture_layout = QVBoxLayout(picture)
        picture_layout.setContentsMargins(0, 0, 0, 0)
        picture_layout.setSpacing(8)
        self.banner_thumb = QLabel()
        self.banner_thumb.setFixedSize(420, 100)
        self.banner_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.banner_thumb.setStyleSheet(f"border: 1px solid {theme.LINE}; border-radius: 8px;")
        picture_layout.addWidget(self.banner_thumb)
        buttons = QHBoxLayout()
        self.banner_pick = QPushButton("Choisir une image…")
        self.banner_pick.setAccessibleName("Choisir l’image de la bannière")
        self.banner_pick.clicked.connect(lambda _=False: self.banner_image_requested.emit())
        self.banner_remove = QPushButton("Retirer l’image")
        self.banner_remove.setObjectName("danger")
        self.banner_remove.setAccessibleName("Retirer l’image de la bannière")
        self.banner_remove.clicked.connect(self._remove_banner_image)
        buttons.addWidget(self.banner_pick)
        buttons.addWidget(self.banner_remove)
        buttons.addStretch(1)
        picture_layout.addLayout(buttons)
        picture_layout.addWidget(
            muted(
                "PNG, JPEG ou WebP, 15 Mo et 8 000 pixels au plus. Vous recadrez l’image ensuite ; votre fichier "
                "n’est jamais modifié. Un voile assombrit ou éclaircit l’image pour que le texte reste lisible."
            )
        )
        self.banner_stack.addWidget(picture)
        self.banner_stack.currentChanged.connect(self._fit_banner_stack)
        self._fit_banner_stack(0)
        card.body.addWidget(self.banner_stack)
        self.banner_warning = QLabel()
        self.banner_warning.setObjectName("rowNote")
        self.banner_warning.setWordWrap(True)
        card.body.addWidget(self.banner_warning)
        return card

    def _gradient_page(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        first, last, _angle = look.GRADIENT_DEFAULT
        self.gradient_first = ColorRow("Première couleur", "le début du dégradé", first)
        self.gradient_last = ColorRow("Seconde couleur", "la fin du dégradé", last)
        for row in (self.gradient_first, self.gradient_last):
            row.edited.connect(lambda _text: self._gradient_changed())
            column.addWidget(row)
        self.gradient_angle, self.gradient_angle_label = self._slider_line(
            column, "Orientation", 0, 360, "Orientation du dégradé, en degrés"
        )
        self.gradient_angle.setSingleStep(5)
        self.gradient_angle.setPageStep(15)
        self.gradient_angle.valueChanged.connect(self._angle_slid)
        column.addWidget(muted("0° va vers le haut, 90° vers la droite, 180° vers le bas."))
        return page

    @staticmethod
    def _slider_line(column: QVBoxLayout, caption: str, low: int, high: int, name: str) -> tuple[Slider, QLabel]:
        """A captioned slider with the value on its right; returns (slider, value label)."""
        line = QHBoxLayout()
        line.setSpacing(12)
        text = QLabel(caption)
        text.setObjectName("subTitle")
        text.setMinimumWidth(170)
        slider = Slider()
        slider.setRange(low, high)
        slider.setAccessibleName(name)
        text.setBuddy(slider)
        value = QLabel()
        value.setMinimumWidth(60)
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        value.setObjectName("subTitle")
        for widget, stretch in ((text, 0), (slider, 1), (value, 0)):
            line.addWidget(widget, stretch)
        column.addLayout(line)
        return slider, value

    def _gradient_changed(self) -> None:
        if self._loading or not (self.gradient_first._valid() and self.gradient_last._valid()):
            return
        banner: dict[str, Any] = {
            "type": "degrade",
            "couleur": self.gradient_first.edit.text().strip(),
            "couleur2": self.gradient_last.edit.text().strip(),
        }
        if (angle := self.gradient_angle.value()) != look.GRADIENT_DEFAULT[2]:
            banner["angle"] = angle
        self._write(lambda b: self._banner(b, banner))

    def _angle_slid(self, number: int) -> None:
        self.gradient_angle_label.setText(f"{number}°")
        self._gradient_changed()

    def _banner_fine_card(self) -> Card:
        card = Card(
            "Bannière : réglages fins",
            accent=theme.ACCENT_LOOK,
            fold=False,  # folded: the banner above is enough for most CVs
            hint="Le liseré du haut, les bulles et les anneaux, la couleur de chaque texte de l’en-tête, le voile d’une "
            "image. Le CV ATS n’en tient pas compte.",
        )
        body = card.body
        self.veil_slider, self.veil_label = self._slider_line(
            body, "Voile sur l’image", 0, look.VEIL_MAX, "Opacité du voile sur l’image de la bannière, en pourcentage"
        )
        self.veil_slider.valueChanged.connect(self._veil_slid)
        self.rule_box = CheckBox("Liseré en haut de la bannière")
        self.rule_box.toggled.connect(self._rule_toggled)
        body.addWidget(self.rule_box)
        self.rule_slider, self.rule_label = self._slider_line(
            body,
            "Épaisseur du liseré",
            round(look.RULE_MIN * 2),
            round(look.RULE_MAX * 2),
            "Épaisseur du liseré, par demi-millimètre",
        )
        self.rule_slider.valueChanged.connect(self._rule_slid)
        self.rule_colour = OptionalColor("Couleur du liseré", "le trait en haut de la bannière")
        self.rule_colour.changed.connect(lambda text: self._banner_set("filet", "couleur", text))
        body.addWidget(self.rule_colour)
        self.deco_box = CheckBox("Bulles et anneaux décoratifs")
        self.deco_box.toggled.connect(self._deco_toggled)
        body.addWidget(self.deco_box)
        self.deco_colour = OptionalColor("Couleur des décorations", "les bulles et les anneaux")
        self.deco_colour.changed.connect(lambda text: self._banner_set("decorations", "couleur", text))
        body.addWidget(self.deco_colour)
        sizes = tuple((key, name) for key, (name, _scale) in look.ORNAMENT_SIZES.items())
        self.deco_size = Choice(sizes, "Taille des décorations")
        self.deco_size.changed.connect(lambda: self._deco_choice("taille", self.deco_size.value(), "normale"))
        self.deco_side = Choice(tuple(look.ORNAMENT_SIDES.items()), "Côté des décorations")
        self.deco_side.changed.connect(lambda: self._deco_choice("position", self.deco_side.value(), "droite"))
        for text, choice in (("Taille des décorations", self.deco_size), ("Côté des décorations", self.deco_side)):
            caption = QLabel(text)
            caption.setObjectName("subTitle")
            body.addWidget(caption)
            body.addWidget(choice)
        self.deco_opacity, self.deco_opacity_label = self._slider_line(
            body, "Opacité des décorations", 0, 100, "Opacité des décorations, en pourcentage"
        )
        self.deco_opacity.valueChanged.connect(self._deco_opacity_slid)
        caption = QLabel("Couleur des textes de l’en-tête")
        caption.setObjectName("subTitle")
        body.addWidget(caption)
        self.text_colours: dict[str, OptionalColor] = {}
        for key, name, use, _follows in BANNER_TEXT_ROWS:
            row = OptionalColor(name, f"{use} dans la bannière")
            row.changed.connect(lambda text, key=key: self._banner_set("textes", key, text))
            self.text_colours[key] = row
            body.addWidget(row)
        return card

    def _veil_slid(self, number: int) -> None:
        self.veil_label.setText(f"{number} %")
        self._banner_set(None, "voile", None if number == look.VEIL_DEFAULT else number)

    def _banner_defaults(self) -> tuple[bool, bool]:
        """What the banner on show has when nothing is set: (a top rule, ornaments)."""
        banner = look.effective(self.block())["banniere"]
        preset = banner["type"] == "modele"
        name = banner.get("modele", look.DEFAULT_PRESET)
        original = preset and name == look.DEFAULT_PRESET
        return original, original or (preset and bool(look.PRESETS[name]["deco"][0]))

    def _rule_toggled(self, checked: bool) -> None:
        self._banner_set("filet", "actif", None if checked == self._banner_defaults()[0] else checked)
        self.show_cv(self.cv_id)

    def _rule_slid(self, number: int) -> None:
        self.rule_label.setText(f"{number / 2:g} mm")
        self._banner_set("filet", "epaisseur", None if number / 2 == look.RULE_DEFAULT[0] else number / 2)

    def _deco_toggled(self, checked: bool) -> None:
        self._banner_set("decorations", "actif", None if checked == self._banner_defaults()[1] else checked)
        self.show_cv(self.cv_id)

    def _deco_choice(self, key: str, value: str, default: str) -> None:
        self._banner_set("decorations", key, None if value == default else value)

    def _deco_opacity_slid(self, number: int) -> None:
        self.deco_opacity_label.setText(f"{number} %")
        self._banner_set("decorations", "opacite", None if number == 100 else number)

    def _show_banner_fine(self, banner: dict[str, Any]) -> None:
        """Load the fine settings of the banner on show into their controls (without announcing anything)."""
        original, has_deco = self._banner_defaults()
        rule, deco, texts = banner.get("filet") or {}, banner.get("decorations") or {}, banner.get("textes") or {}
        self.veil_slider.setValue(banner.get("voile", look.VEIL_DEFAULT))
        self.veil_label.setText(f"{self.veil_slider.value()} %")
        self.veil_slider.setEnabled(banner["type"] == "image")
        on = rule.get("actif", bool(rule) or original)
        self.rule_box.setChecked(on)
        self.rule_slider.setValue(round(rule.get("epaisseur", look.RULE_DEFAULT[0]) * 2))
        self.rule_label.setText(f"{self.rule_slider.value() / 2:g} mm")
        self.rule_slider.setEnabled(on)
        self.rule_colour.show_value(rule.get("couleur"), look.RULE_DEFAULT[1])
        self.rule_colour.setEnabled(on)
        shown = deco.get("actif", bool(deco) or has_deco)
        self.deco_box.setChecked(shown)
        self.deco_colour.show_value(deco.get("couleur"), look.ORNAMENT_DEFAULT)
        self.deco_size.set_value(deco.get("taille", "normale"))
        self.deco_side.set_value(deco.get("position", "droite"))
        self.deco_opacity.setValue(deco.get("opacite", 100))
        self.deco_opacity_label.setText(f"{self.deco_opacity.value()} %")
        for widget in (self.deco_colour, self.deco_size, self.deco_side, self.deco_opacity):
            widget.setEnabled(shown)
        text, accent, _behind = look.banner_colours(banner)
        for key, _name, _use, follows in BANNER_TEXT_ROWS:
            self.text_colours[key].show_value(texts.get(key), text if follows == "text" else accent)

    def _fit_banner_stack(self, current: int) -> None:
        """Only the page on show gives the stack its height (else "Aucune" keeps the room of the picture page)."""
        self.banner_stack.updateGeometry()

    def _banner_type_changed(self) -> None:
        if self._loading:
            return
        kind = self.banner_choice.value()
        self.banner_stack.setCurrentIndex(BANNER_PAGES.index(kind))
        if kind == "image":
            self._sync_view(self.block())
            return  # the banner changes when a picture is chosen
        block = self.block().get("banniere", {})
        if kind == "modele":
            name = block.get("modele", look.DEFAULT_PRESET)
            self._write(lambda b: self._banner(b, {"type": "modele", "modele": name}))
        elif kind == "aucune":
            self._write(lambda b: self._banner(b, {"type": "aucune"}))
        elif kind == "degrade":
            first, last, angle = look.GRADIENT_DEFAULT
            gradient: dict[str, Any] = {
                "type": "degrade",
                "couleur": block.get("couleur", first),
                "couleur2": block.get("couleur2", last),
            }
            if block.get("angle", angle) != angle:
                gradient["angle"] = block["angle"]
            self._write(lambda b: self._banner(b, gradient))
        else:
            colour = block.get("couleur", look.SOLID_DEFAULT)
            self._write(lambda b: self._banner(b, {"type": "unie", "couleur": colour}))
        self.show_cv(self.cv_id)  # the fine settings have other defaults with another kind of banner

    @staticmethod
    def _banner(block: dict[str, Any], banner: dict[str, Any] | None) -> None:
        """Replace the kind of banner and what belongs to it; the top rule, ornaments and text colours stay."""
        old: dict[str, Any] = block.get("banniere") or {}
        new = {**(banner or {}), **{key: old[key] for key in look.BANNER_NESTED if key in old}}
        if new:
            block["banniere"] = new
        else:
            block.pop("banniere", None)

    def _banner_set(self, section: str | None, key: str, value: Any) -> None:
        """Set a setting of the banner, or remove it (None): `section` is filet, decorations or textes (None: itself)."""

        def change(block: dict[str, Any]) -> None:
            banner = dict(block.get("banniere") or {})
            target = dict(banner.get(section) or {}) if section else banner
            if value is None:
                target.pop(key, None)
            else:
                target[key] = value
            if section:
                if target:
                    banner[section] = target
                else:
                    banner.pop(section, None)
            if banner:
                block["banniere"] = banner
            else:
                block.pop("banniere", None)

        self._write(change)

    def _preset_chosen(self, name: str) -> None:
        self._write(lambda b: self._banner(b, {"type": "modele", "modele": name}))
        self.show_cv(self.cv_id)

    def _remove_banner_image(self) -> None:
        self._write(lambda b: self._banner(b, None))
        self.show_cv(self.cv_id)

    def _photo_card(self) -> Card:
        card = Card(
            "Photo",
            accent=theme.ACCENT_LOOK,
            fold=True,
            hint="Facultative, dans l’en-tête du CV graphique seulement. Le CV ATS ne contient jamais d’image.",
        )
        self.photo_box = CheckBox("Afficher ma photo dans le CV graphique")
        self.photo_box.toggled.connect(self._photo_toggled)
        card.body.addWidget(self.photo_box)
        self.shape_choice = Choice(tuple(look.SHAPES.items()), "Forme de la photo")
        self.shape_choice.changed.connect(
            lambda: self._set("photo", "forme", self.shape_choice.value(), look.DEFAULT_SHAPE)
        )
        card.body.addWidget(self.shape_choice)
        self._add_choices(card, "photo")
        self.photo_warning = QLabel()
        self.photo_warning.setObjectName("rowNote")
        self.photo_warning.setWordWrap(True)
        card.body.addWidget(self.photo_warning)
        self.photo_note = muted("")
        card.body.addWidget(self.photo_note)
        self.photo_button = QPushButton("Ajouter ma photo dans Mon profil…")
        self.photo_button.setAccessibleName("Aller à Mon profil pour ajouter la photo")
        self.photo_button.clicked.connect(lambda _=False: self.photo_page_requested.emit())
        card.body.addWidget(self.photo_button, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def _photo_toggled(self, checked: bool) -> None:
        self._set("photo", "afficher", True if checked else None)

    def _colors_card(self) -> Card:
        card = Card(
            "Couleurs",
            accent=theme.ACCENT_LOOK,
            fold=True,
            hint="Les couleurs de ce CV. Une couleur identique à celle du style de base suit le style de base. "
            "Un code couleur s’écrit #123ABC.",
        )
        self.color_rows: dict[str, ColorRow] = {}
        for key, (_variable, name, use) in look.COLORS.items():
            row = ColorRow(name, use, "#000000")
            row.edited.connect(lambda text, name=key: self._color_edited(name, text))
            self.color_rows[key] = row
            card.body.addWidget(row)
        self.colors_reset = QPushButton("Remettre les couleurs du style de base")
        self.colors_reset.clicked.connect(self._reset_colors)
        card.body.addWidget(self.colors_reset, 0, Qt.AlignmentFlag.AlignLeft)
        self.colors_warning = QLabel()
        self.colors_warning.setObjectName("rowNote")
        self.colors_warning.setWordWrap(True)
        card.body.addWidget(self.colors_warning)
        self.contrast_fix = QPushButton("Corriger automatiquement le contraste")
        self.contrast_fix.clicked.connect(self._fix_contrast)
        self.contrast_undo = QPushButton("Annuler la correction du contraste")
        self.contrast_undo.clicked.connect(self._undo_contrast)
        for button in (self.contrast_fix, self.contrast_undo):
            button.setVisible(False)
            card.body.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def _theme_colors(self) -> dict[str, str]:
        return {key[2:]: value for key, value in self._base_colors().items()}

    def _fix_contrast(self) -> None:
        """Nudge the colours that do not read (the button's tooltip lists them); one click on the undo button puts the
        look back as it was."""
        before = self.block()
        fixed, changes = look.contrast_fix(before, self._theme_colors())
        if not changes:
            return
        self._write(lambda b: _replace(b, fixed))
        self.show_cv(self.cv_id)
        self._before_fix = before
        self.contrast_undo.setVisible(True)

    def _undo_contrast(self) -> None:
        before = self._before_fix
        if before is not None:
            self._write(lambda b: _replace(b, before))
            self.show_cv(self.cv_id)

    def _color_edited(self, key: str, text: str) -> None:
        base = self._base_colors().get(look.COLORS[key][0], "")
        self._set("couleurs", key, None if text.lower() == base.lower() else text)

    def _reset_colors(self) -> None:
        self._write(lambda b: b.pop("couleurs", None))
        self.show_cv(self.cv_id)

    def _text_card(self) -> Card:
        card = Card(
            "Texte",
            accent=theme.ACCENT_LOOK,
            fold=True,
            hint="La police et la taille des caractères de ce CV. Les polices viennent de l’ordinateur qui fabrique le PDF.",
        )
        self.title_font = Combo()
        self.body_font = Combo()
        for combo, fonts, name, unset in (
            (self.title_font, look.TITLE_FONTS, "Police des titres", "Par défaut (Chakra Petch ; Arial en CV ATS)"),
            (self.body_font, look.BODY_FONTS, "Police du texte", "Par défaut (Segoe UI ; Arial en CV ATS)"),
        ):
            combo.addItem(unset, None)
            for font in fonts:
                combo.addItem(f"{look.FONTS[font][0]} — {look.FONTS[font][2]}", font)
            combo.setAccessibleName(name)
            _compact(combo)
        self.title_font.currentIndexChanged.connect(
            lambda _=0: self._set("police", "titres", self.title_font.currentData())
        )
        self.body_font.currentIndexChanged.connect(
            lambda _=0: self._set("police", "texte", self.body_font.currentData())
        )
        pair = QHBoxLayout()
        pair.setSpacing(12)
        for text, combo in (("Police des titres", self.title_font), ("Police du texte", self.body_font)):
            holder = QVBoxLayout()
            label = QLabel(text)
            label.setObjectName("field")
            label.setBuddy(combo)
            holder.addWidget(label)
            holder.addWidget(combo)
            pair.addLayout(holder, 1)
        card.body.addLayout(pair)
        card.body.addWidget(muted(look.FONT_NOTE))
        self.sliders: dict[str, Slider] = {}
        self.slider_labels: dict[str, QLabel] = {}
        for layout_name, title in (("graphique", "CV graphique"), ("ats", "CV ATS")):
            line = QHBoxLayout()
            line.setSpacing(12)
            caption = QLabel(f"Texte du {title}")
            caption.setObjectName("subTitle")
            caption.setMinimumWidth(170)
            slider = Slider()
            slider.setRange(SCALE_MIN, SCALE_MAX)
            slider.setTickInterval(5)
            slider.setPageStep(5)
            slider.setAccessibleName(f"Taille du texte du {title} pour ce CV, en pourcentage")
            caption.setBuddy(slider)
            value = QLabel()
            value.setMinimumWidth(52)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setObjectName("subTitle")
            slider.valueChanged.connect(
                lambda number, key=layout_name, label=value: self._scale_changed(key, label, number)
            )
            for widget, stretch in ((caption, 0), (slider, 1), (value, 0)):
                line.addWidget(widget, stretch)
            card.body.addLayout(line)
            self.sliders[layout_name], self.slider_labels[layout_name] = slider, value
        card.body.addWidget(muted("Le texte n’est jamais réduit tout seul : si le CV déborde, réduisez-le ici."))
        return card

    def _scale_changed(self, key: str, label: QLabel, number: int) -> None:
        label.setText(f"{number} %")
        base = self._base_scales().get(key, 100)
        self._set("echelle", key, None if number == base else round(number / 100, 2))

    # -- the settings that are a choice among a few words (`look.CHOICES`)
    def _add_choices(self, card: Card, part: str) -> None:
        for key, (label, options, _default, _graphic) in look.CHOICES[part].items():
            caption = QLabel(label)
            caption.setObjectName("subTitle")
            choice = Choice(tuple(options.items()), label)
            choice.changed.connect(partial(self._choice_changed, part, key))
            caption.setBuddy(choice.buttons[next(iter(options))])
            self.setting_choices[(part, key)] = choice
            card.body.addWidget(caption)
            card.body.addWidget(choice)

    def _choice_changed(self, part: str, key: str) -> None:
        self._set(part, key, self.setting_choices[(part, key)].value(), look.CHOICES[part][key][2])

    def _layout_card(self) -> Card:
        card = Card(
            "Mise en page",
            accent=theme.ACCENT_LOOK,
            fold=True,
            hint="Les colonnes et l’en-tête du CV graphique. Le CV ATS reste en une colonne.",
        )
        for part in ("disposition", "entete"):
            self._add_choices(card, part)
        title = QLabel("Rubriques de la colonne latérale")
        title.setObjectName("subTitle")
        card.body.addWidget(title)
        flow = QWidget()
        boxes = FlowLayout(flow, 14)
        for section, name in look.PLACEABLE.items():
            box = CheckBox(name)
            box.setAccessibleName(f"{name} dans la colonne latérale")
            box.toggled.connect(self._aside_changed)
            self.aside_boxes[section] = box
            boxes.addWidget(box)
        card.body.addWidget(flow)
        self.layout_note = muted("")
        card.body.addWidget(self.layout_note)
        cut = QLabel("Saut de page avant la rubrique")
        cut.setObjectName("subTitle")
        card.body.addWidget(cut)
        cuts = QWidget()
        cut_boxes = FlowLayout(cuts, 14)
        for section, name in look.PLACEABLE.items():
            box = CheckBox(name)
            box.setAccessibleName(f"Saut de page avant {name}")
            box.toggled.connect(self._breaks_changed)
            self.break_boxes[section] = box
            cut_boxes.addWidget(box)
        card.body.addWidget(cuts)
        card.body.addWidget(
            muted("Un saut de page ne compte que si le CV peut avoir plusieurs pages (nombre de pages du CV).")
        )
        return card

    def _breaks_changed(self) -> None:
        chosen = [section for section, box in self.break_boxes.items() if box.isChecked()]

        def change(block: dict[str, Any]) -> None:
            if chosen:
                block["pagination"] = {"sauts": chosen}
            else:
                block.pop("pagination", None)

        self._write(change)

    def _aside_changed(self) -> None:
        chosen = [section for section, box in self.aside_boxes.items() if box.isChecked()]
        self._set("disposition", "colonne_droite", chosen, list(look.ASIDE_DEFAULT))

    def _decor_card(self) -> Card:
        card = Card(
            "Titres et décor",
            accent=theme.ACCENT_LOOK,
            fold=True,
            hint="La taille des titres, les traits, les puces et la colonne latérale du CV graphique.",
        )
        for part in ("tailles", "decor"):
            self._add_choices(card, part)
        return card

    def _spacing_card(self) -> Card:
        card = Card(
            "Espacement",
            accent=theme.ACCENT_LOOK,
            fold=True,
            hint="L’air entre les lignes, les rubriques et les éléments. Vaut pour le CV graphique et pour le CV ATS.",
        )
        self._add_choices(card, "espacement")
        return card

    def _margins_card(self) -> Card:
        card = Card(
            "Marges",
            accent=theme.ACCENT_LOOK,
            fold=True,
            hint="Plus de marge laisse plus d’air ; moins de marge laisse plus de place au texte.",
        )
        self.margin_choices: dict[str, Choice] = {}
        for key, title in (("graphique", "CV graphique : marges intérieures"), ("ats", "CV ATS : marges de la page")):
            label = QLabel(title)
            label.setObjectName("subTitle")
            card.body.addWidget(label)
            choice = Choice(tuple(look.MARGINS.items()), title)
            choice.changed.connect(
                lambda name=key: self._set("marges", name, self.margin_choices[name].value(), look.DEFAULT_MARGIN)
            )
            self.margin_choices[key] = choice
            card.body.addWidget(choice)
        return card

    # -- the density of the page (`density.py`)
    def _density_card(self) -> Card:
        card = Card(
            "Densité de la page",
            accent=theme.ACCENT_LOOK,
            fold=True,
            hint="Resserrer ou aérer toute la page d’un coup, ou régler chaque espace à la main. "
            "S’ajoute à « Espacement » et « Marges ».",
        )
        self.density_choice = Choice(tuple(density.MODES.items()), "Densité de la page", density.MODE_NOTES)
        self.density_choice.changed.connect(self._density_mode_changed)
        card.body.addWidget(self.density_choice)
        self.density_note = muted("")
        card.body.addWidget(self.density_note)
        card.body.addWidget(self._target_part())
        self.density_custom = QWidget()
        rows = QVBoxLayout(self.density_custom)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(6)
        for key, param in density.PARAMS.items():
            holder = QWidget()
            line = QHBoxLayout(holder)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(12)
            caption = QLabel(param.label)
            caption.setMinimumWidth(230)
            slider = Slider()
            low, high = self._density_range(key)
            slider.setRange(low, high)
            slider.setSingleStep(1 if param.unit == "mm" else 5)
            slider.setPageStep(2 if param.unit == "mm" else 10)
            slider.setAccessibleName(f"{param.label}, en {'pourcentage' if param.unit == '%' else 'millimètres'}")
            caption.setBuddy(slider)
            value = QLabel()
            value.setMinimumWidth(110)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setObjectName("subTitle")
            slider.valueChanged.connect(lambda number, name=key, label=value: self._density_slid(name, label, number))
            for widget, stretch in ((caption, 0), (slider, 1), (value, 0)):
                line.addWidget(widget, stretch)
            rows.addWidget(holder)
            self.density_sliders[key] = (slider, value, holder)
        card.body.addWidget(self.density_custom)
        buttons = QHBoxLayout()
        self.optimize_button = QPushButton("Optimiser automatiquement…")
        self.optimize_button.setToolTip(
            "Chercher les pages, la taille du texte et les espaces qui remplissent la page au niveau visé, sans rien "
            "retirer ni modifier dans le CV"
        )
        self.optimize_button.clicked.connect(lambda: self.optimize_requested.emit(self.cv_id))
        self.restore_button = QPushButton("Revenir aux réglages précédents")
        self.restore_button.setToolTip("Remet la densité et la limite de pages d’avant la dernière optimisation")
        self.restore_button.setEnabled(False)
        self.restore_button.clicked.connect(lambda: self.restore_requested.emit(self.cv_id))
        self.density_reset = QPushButton("Revenir à la densité d’origine")
        self.density_reset.clicked.connect(self._density_reset)
        buttons.addWidget(self.optimize_button)
        buttons.addWidget(self.restore_button)
        buttons.addWidget(self.density_reset)
        buttons.addStretch(1)
        card.body.addLayout(buttons)
        return card

    def _target_part(self) -> QWidget:
        """« Remplissage visé »: how full the last page should be (`densite.cible`), used by the optimiser."""
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        title = QLabel("Remplissage visé")
        title.setObjectName("subTitle")
        column.addWidget(title)
        options = tuple((key, f"{name} · {value} %") for key, (name, value) in density.TARGETS.items())
        self.target_choice = Choice(
            (*options, (TARGET_CUSTOM, "Personnalisé")),
            "Remplissage visé de la page",
            {key: f"{name} : {value} % de la dernière page" for key, (name, value) in density.TARGETS.items()},
        )
        self.target_choice.changed.connect(self._target_mode_changed)
        column.addWidget(self.target_choice)
        self.target_custom = QWidget()
        line = QHBoxLayout(self.target_custom)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(12)
        self.target_slider = Slider()
        self.target_slider.setRange(density.TARGET_MIN, density.TARGET_MAX)
        self.target_slider.setSingleStep(1)
        self.target_slider.setPageStep(5)
        self.target_slider.setAccessibleName("Remplissage visé, en pourcentage de la dernière page")
        self.target_label = QLabel()
        self.target_label.setObjectName("subTitle")
        self.target_label.setMinimumWidth(60)
        self.target_slider.valueChanged.connect(self._target_slid)
        line.addWidget(self.target_slider, 1)
        line.addWidget(self.target_label)
        column.addWidget(self.target_custom)
        column.addWidget(
            muted(
                "Sert à « Optimiser automatiquement » : trop vide, le texte et les espaces grossissent ; trop plein, "
                "ils se resserrent. Rien n’est supprimé ni modifié dans le CV."
            )
        )
        return holder

    def _write_target(self, value: int) -> None:
        def change(block: dict[str, Any]) -> None:
            part = dict(block.get("densite", {}))
            part["cible"] = value  # the default (90 %) is dropped by the normalisation
            block["densite"] = part

        self._write(change)

    def _target_mode_changed(self) -> None:
        key = self.target_choice.value()
        self.target_custom.setVisible(key == TARGET_CUSTOM)
        if not self._loading and key != TARGET_CUSTOM:
            self._write_target(density.TARGETS[key][1])

    def _target_slid(self, number: int) -> None:
        self.target_label.setText(f"{number} %")
        if not self._loading:
            self._write_target(number)

    @staticmethod
    def _density_scale(key: str) -> int:
        """Slider stops per unit: half millimetres, except the main column (whole millimetres, 100 to 150)."""
        return 2 if density.PARAMS[key].unit == "mm" and key != "col_principale" else 1

    @classmethod
    def _density_range(cls, key: str) -> tuple[int, int]:
        param = density.PARAMS[key]
        if key == "col_principale":
            return density.COLUMN_MM[0] - 1, density.COLUMN_MM[1]  # the lowest stop means « follow the layout »
        scale = cls._density_scale(key)
        return round(param.low * scale), round(param.high * scale)

    @staticmethod
    def _density_text(key: str, value: float) -> str:
        param = density.PARAMS[key]
        if key == "col_principale" and not value:
            return "selon la disposition"
        return f"{value:g} {param.unit}" if param.unit == "mm" else f"{value:g} %"

    def _density_slid(self, key: str, label: QLabel, number: int) -> None:
        value: float = number / self._density_scale(key)
        if key == "col_principale" and number < density.COLUMN_MM[0]:
            value = 0
        label.setText(self._density_text(key, value))

        def change(block: dict[str, Any]) -> None:
            part = dict(block.get("densite", {}))
            part["mode"] = "personnalise"
            part["perso"] = {**part.get("perso", {}), key: value}
            block["densite"] = part

        self._write(change)

    def _density_mode_changed(self) -> None:
        mode = self.density_choice.value()

        def change(block: dict[str, Any]) -> None:
            shown = look.effective(block)["densite"]
            part = dict(block.get("densite", {}))
            if mode == density.DEFAULT_MODE:
                kept = {"cible": part["cible"]} if "cible" in part else {}  # the fill aimed at is not a density
                if kept:
                    block["densite"] = kept
                else:
                    block.pop("densite", None)
                return
            part["mode"] = mode
            if mode != "automatique":
                part.pop("niveau_ats", None)  # the rung of the ATS format only means something to the automatic mode
            if mode == "personnalise" and "perso" not in part:  # start from what the page shows now
                part["perso"] = {key: value for key, value in shown.items() if value != density.BASE[key]}
            block["densite"] = part

        self._write(change)

    def _density_reset(self) -> None:
        self._write(lambda block: block.pop("densite", None))
        self.refresh()

    # -- showing a CV
    def show_cv(self, cv_id: str) -> None:
        """Load the settings of `cv_id` into every control, without writing anything."""
        self.cv_id = cv_id
        self._before_fix = None
        self.restore_button.setEnabled(cv_id in self.restorable)
        self._loading = True
        try:
            effective = look.effective(self.block())
            self.style_choice.set_value(effective["style"])
            self.columns_choice.set_value(str(effective["colonnes"]))
            banner = effective["banniere"]
            self.banner_choice.set_value(banner["type"])
            self.banner_stack.setCurrentIndex(BANNER_PAGES.index(banner["type"]))
            chosen = banner.get("modele", look.DEFAULT_PRESET) if banner["type"] == "modele" else None
            self.preset_group.setExclusive(False)  # an exclusive group cannot uncheck its last button
            for key, button in self.preset_buttons.items():
                button.setChecked(key == chosen)
            self.preset_group.setExclusive(True)
            self.solid_row.set_text(banner["couleur"])
            first, last, angle = look.GRADIENT_DEFAULT
            self.gradient_first.set_text(banner["couleur"] if banner["type"] == "degrade" else first)
            self.gradient_last.set_text(banner.get("couleur2", last))
            self.gradient_angle.setValue(banner.get("angle", angle))
            self.gradient_angle_label.setText(f"{self.gradient_angle.value()}°")
            self._show_banner_fine(banner)
            self.photo_box.setChecked(effective["photo"]["afficher"])
            self.shape_choice.set_value(effective["photo"]["forme"])
            colours = self._base_colors()
            for key, row in self.color_rows.items():
                row.set_text(effective["couleurs"].get(key, colours.get(look.COLORS[key][0], "#000000")))
            for key, combo in (("titres", self.title_font), ("texte", self.body_font)):
                combo.setCurrentIndex(max(0, combo.findData(effective["police"].get(key))))
            scales = self._base_scales()
            for key, slider in self.sliders.items():
                value = round(effective["echelle"].get(key, scales.get(key, 100) / 100) * 100)
                slider.setValue(value)
                self.slider_labels[key].setText(f"{value} %")
            for key, choice in self.margin_choices.items():
                choice.set_value(effective["marges"][key])
            for (part, key), choice in self.setting_choices.items():
                choice.set_value(effective[part][key])
            for section, box in self.aside_boxes.items():
                box.setChecked(section in effective["disposition"]["colonne_droite"])
            for section, box in self.break_boxes.items():
                box.setChecked(section in effective["pagination"]["sauts"])
            self._show_density(self.block())
        finally:
            self._loading = False
        self._sync_view(self.block())

    def _show_density(self, block: dict[str, Any]) -> None:
        part = block.get("densite", {})
        mode = part.get("mode", density.DEFAULT_MODE)
        values = density.effective(part)
        before, self._loading = self._loading, True  # moving the controls is not an edit
        try:
            self.density_choice.set_value(mode if mode in density.MODES else density.DEFAULT_MODE)
            for key, (slider, label, _holder) in self.density_sliders.items():
                value = values[key]
                scaled = round(value * self._density_scale(key))
                slider.setValue(self._density_range(key)[0] if key == "col_principale" and not scaled else scaled)
                label.setText(self._density_text(key, value))
        finally:
            self._loading = before
        self.density_custom.setVisible(mode == "personnalise")
        self._show_target(density.target_of(part))
        note = density.MODE_NOTES.get(mode, "")
        if mode == "automatique":
            goal = density.goal_name(part.get("objectif", ""))
            note = f"{note} {goal + ' — ' if goal else ''}niveau {part.get('niveau', 0):+g}."
            if "niveau_ats" in part:
                note += f" Le CV ATS a son propre niveau ({part['niveau_ats']:+g}) : son texte est plus gros."
        self.density_note.setText(note)
        self.density_reset.setEnabled(bool(part))

    def _show_target(self, value: int) -> None:
        before, self._loading = self._loading, True  # moving the controls is not an edit
        try:
            preset = next((key for key, (_name, number) in density.TARGETS.items() if number == value), TARGET_CUSTOM)
            self.target_choice.set_value(preset)
            self.target_slider.setValue(value)
            self.target_label.setText(f"{value} %")
            self.target_custom.setVisible(preset == TARGET_CUSTOM)
        finally:
            self._loading = before

    def _sync_view(self, block: dict[str, Any]) -> None:
        """The parts of the view that depend on the block: notes, the picture, the warnings."""
        effective = look.effective(block)
        self._show_density(block)
        self.style_note.setText(look.STYLE_NOTES[effective["style"]])
        self.columns_note.setText(SINGLE_NOTE if effective["colonnes"] == 1 else "")
        self.columns_note.setVisible(effective["colonnes"] == 1)
        banner = effective["banniere"]
        shown = self.banner_choice.value()
        picture = self._picture(banner["image"]) if banner["type"] == "image" and "image" in banner else None
        pixmap = QPixmap()
        if picture and pixmap.loadFromData(picture):
            self.banner_thumb.setPixmap(
                pixmap.scaled(420, 100, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
            self.banner_thumb.setAccessibleName("Image de la bannière")
        else:
            self.banner_thumb.setPixmap(QPixmap())
            self.banner_thumb.setText("Aucune image choisie")
            self.banner_thumb.setAccessibleName("Aucune image de bannière choisie")
        has_picture = banner["type"] == "image" and "image" in banner
        self.banner_remove.setEnabled(has_picture)
        self.banner_pick.setText("Changer l’image…" if has_picture else "Choisir une image…")
        self.photo_box.setEnabled(True)
        self.shape_choice.setEnabled(effective["photo"]["afficher"])
        for (part, key), choice in self.setting_choices.items():
            if part == "photo":
                choice.setEnabled(effective["photo"]["afficher"])
            elif (part, key) == ("decor", "separateurs"):
                choice.setEnabled(effective["style"] != "professionnel")
            elif part == "disposition" or (part, key) in (("decor", "fond_colonne"), ("decor", "bordure_colonne")):
                choice.setEnabled(effective["colonnes"] != 1)
        for box in self.aside_boxes.values():
            box.setEnabled(effective["colonnes"] != 1)
        one = effective["colonnes"] == 1
        self.layout_note.setText("Une seule colonne : la colonne latérale n’existe pas." if one else "")
        self.layout_note.setVisible(one)
        has_photo = self._has_photo()
        self.photo_note.setText(
            "" if has_photo else f"{NO_PHOTO} Ajoutez-la dans Mon profil, page Identité : elle servira à tous vos CV."
        )
        self.photo_note.setVisible(not has_photo)
        self.photo_button.setVisible(not has_photo)
        base = self._theme_colors()
        found = look.warnings(block, base)
        mended = look.contrast_fix(block, base)[1]
        self.contrast_fix.setVisible(bool(mended))
        self.contrast_fix.setToolTip(
            "\n".join(
                f"{c['what']} : {c['before']} → {c['after']} (contraste {c['ratio_before']} → {c['ratio_after']})"
                for c in mended
            )
        )
        image_notes = [text for text in found if "l’image" in text or "cette image" in text]
        photo_notes = [text for text in found if text.startswith("La photo")]
        banner_notes = [
            text
            for text in found
            if text in image_notes
            or "bannière" in text
            or "l’en-tête sera" in text
            or text.startswith("Le texte aligné")
        ]
        other = [text for text in found if text not in banner_notes and text not in photo_notes]
        self.photo_warning.setText("\n".join(photo_notes))
        self.photo_warning.setVisible(bool(photo_notes))
        self.banner_warning.setText("\n".join(banner_notes))
        self.banner_warning.setVisible(bool(banner_notes) and (shown != "modele" or banner_notes != image_notes))
        self.colors_warning.setText("\n".join(other))
        self.colors_warning.setVisible(bool(other))

    def refresh(self) -> None:
        if self.cv_id:
            self.show_cv(self.cv_id)


class AppearanceSpace(QWidget):
    """The content of the Apparence space."""

    cv_chosen = Signal(str)  # a CV id, or `BASE`
    apply_all_requested = Signal(str)
    reset_requested = Signal(str)
    refreshed = Signal()  # the window changed a CV from outside the page: the theme's state may have changed

    def __init__(self, base_page: QWidget, panel: CVLookPanel) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self.base_page, self.panel = base_page, panel
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        card = Card(
            "Quel CV mettre en forme ?",
            accent=theme.ACCENT_LOOK,
            hint="Chaque CV a sa propre apparence. Ce qu’il ne règle pas suit le style de base.",
        )
        self.combo = Combo()
        self.combo.setAccessibleName("CV à mettre en forme")
        _compact(self.combo)
        self.combo.currentIndexChanged.connect(self._chosen)
        card.body.addWidget(self.combo)
        self.summary = muted("")
        card.body.addWidget(self.summary)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.apply_button = QPushButton("Appliquer à tous les CV…")
        self.apply_button.setAccessibleName("Appliquer l’apparence de ce CV à tous les autres CV")
        self.apply_button.clicked.connect(lambda _=False: self.apply_all_requested.emit(self.current()))
        self.reset_button = QPushButton("Revenir au style par défaut")
        self.reset_button.setAccessibleName("Revenir au style par défaut pour ce CV")
        self.reset_button.clicked.connect(lambda _=False: self.reset_requested.emit(self.current()))
        actions.addWidget(self.apply_button)
        actions.addWidget(self.reset_button)
        actions.addStretch(1)
        self.side_button = QPushButton("Aperçu à côté")  # the window docks the preview beside the settings
        self.side_button.setCheckable(True)
        self.side_button.setProperty("sidePreview", True)
        self.side_button.setToolTip("Montre l’aperçu du CV à droite des réglages, redimensionnable (Ctrl+Maj+P)")
        self.side_button.setAccessibleName("Aperçu à côté de la page")
        actions.addWidget(self.side_button)
        card.body.addLayout(actions)
        layout.addWidget(card)
        self.gallery = ThemeGallery()
        layout.addWidget(self.gallery)
        panel.changed.connect(self.update_summary)
        self.stack = FitStack()
        self.stack.addWidget(panel)
        base_holder = QWidget()
        base_layout = QVBoxLayout(base_holder)
        base_layout.setContentsMargins(0, 0, 0, 0)
        base_layout.setSpacing(16)
        base_layout.addWidget(
            muted(
                "Le style de base est le point de départ de tous les CV : un CV qui a ses propres réglages les garde. "
                "Ces couleurs et ces tailles de texte s’appliquent après l’enregistrement."
            )
        )
        base_layout.addWidget(base_page)
        self.stack.addWidget(base_holder)
        layout.addWidget(self.stack)

    def set_cvs(self, names: dict[str, str], keep: str | None = None) -> None:
        """Fill the choice with the CVs (in order) and the base style; keep `keep` (or the current one) if it exists."""
        wanted = keep or self.current()
        self.combo.blockSignals(True)
        self.combo.clear()
        for cv_id, name in names.items():
            self.combo.addItem(name, cv_id)
        self.combo.addItem(BASE_ENTRY, BASE)
        index = self.combo.findData(wanted)
        self.combo.setCurrentIndex(index if index >= 0 else 0)
        self.combo.blockSignals(False)
        self._chosen()

    def current(self) -> str:
        data = self.combo.currentData()
        return str(data) if data else ""

    def select(self, cv_id: str) -> None:
        index = self.combo.findData(cv_id)
        if index >= 0:
            self.combo.setCurrentIndex(index)

    def _chosen(self, _index: int = 0) -> None:
        current = self.current()
        is_cv = bool(current) and current != BASE
        self.stack.setCurrentIndex(0 if is_cv else 1)
        self.apply_button.setVisible(is_cv)
        self.reset_button.setVisible(is_cv)
        self.gallery.setVisible(is_cv)
        if is_cv:
            self.panel.show_cv(current)
        self.update_summary()
        self.cv_chosen.emit(current)

    def update_summary(self) -> None:
        current = self.current()
        if not current or current == BASE:
            self.summary.setText("Ces réglages sont ceux de départ de tous les CV.")
            return
        count = count_settings(self.panel.block())
        self.summary.setText(
            "Ce CV suit le style de base : il n’a aucun réglage propre."
            if not count
            else f"Ce CV a {count} réglage{'s' if count > 1 else ''} propre{'s' if count > 1 else ''}."
        )
        self.reset_button.setEnabled(bool(count))

    def refresh(self) -> None:
        self.panel.refresh()
        self.update_summary()
        self.refreshed.emit()
