"""The library of themes on the Apparence page: thumbnails by section, the actions of each theme, and the state of the CV
on show (its theme, or « Personnalisé » once it was changed). Only widgets: every action is announced by a signal and
done by `ThemeController` (the window's data is not touched here).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme, theme_media, themes
from .widgets import Card, Combo, FlowLayout, muted

TILE_WIDTH, THUMB_WIDTH = 168, 120
THUMB_HEIGHT = round(THUMB_WIDTH * 297 / 210)
PART_NAMES = {
    "modele": "modèle",
    "banniere": "bannière",
    "photo": "photo",
    "couleurs": "couleurs",
    "police": "polices",
    "echelle": "taille du texte",
    "marges": "marges",
    "espacement": "espacement",
    "tailles": "tailles des titres",
    "decor": "décor",
    "disposition": "colonnes",
    "entete": "en-tête",
    "densite": "densité de la page",
    "pagination": "sauts de page",
}
STATE_NONE, STATE_THEME, STATE_CUSTOM, STATE_LOST = "none", "theme", "custom", "lost"


def part_names(parts: Iterable[str]) -> str:
    return ", ".join(PART_NAMES.get(part, part) for part in parts)


def thumbnail(block: dict) -> QPixmap:
    """The schematic picture of a theme (what it paints, drawn small; not a capture of a CV)."""
    return QPixmap.fromImage(theme_media.render(block)).scaled(
        THUMB_WIDTH, THUMB_HEIGHT, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
    )


class ThemeTile(QFrame):
    """One theme: its picture, name, short description, the button that gives it to the CV and a menu of the rest."""

    requested = Signal(str, str)  # action, theme id

    def __init__(self, item: themes.Theme, *, favourite: bool, default: bool) -> None:
        super().__init__()
        self.theme_id = item.id
        self.setObjectName("subcard")
        self.setFixedWidth(TILE_WIDTH)
        column = QVBoxLayout(self)
        column.setContentsMargins(10, 10, 10, 10)
        column.setSpacing(6)
        self.picture = QLabel()
        self.picture.setPixmap(thumbnail(item.block))
        self.picture.setFixedSize(THUMB_WIDTH + 2, THUMB_HEIGHT + 2)
        self.picture.setStyleSheet(f"border: 1px solid {theme.LINE};")  # a white page must not melt into the card
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.picture.setAccessibleName(f"Aperçu du thème {item.name}")
        column.addWidget(self.picture, 0, Qt.AlignmentFlag.AlignHCenter)
        tags = [
            text
            for text, shown in (
                ("★ Favori", favourite),
                ("Par défaut", default),
                ("Retouche", item.scope == themes.RETOUCH),
            )
            if shown
        ]
        title = QLabel(item.name)
        title.setObjectName("subTitle")
        title.setWordWrap(True)
        column.addWidget(title)
        if tags:
            column.addWidget(muted(" · ".join(tags), "muted"))
        note = muted(item.description)
        note.setWordWrap(True)
        note.setFixedHeight(76)  # the tiles of a row have the same height
        column.addWidget(note)
        column.addStretch(1)
        line = QHBoxLayout()
        line.setSpacing(6)
        self.apply_button = QPushButton("Appliquer")
        self.apply_button.setObjectName("primary")
        self.apply_button.setAccessibleName(f"Appliquer le thème {item.name} à ce CV")
        self.apply_button.clicked.connect(lambda _=False: self.requested.emit("apply", self.theme_id))
        self.more = QToolButton()
        self.more.setText("⋯")
        self.more.setToolTip("Autres actions")
        self.more.setAccessibleName(f"Autres actions du thème {item.name}")
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = QMenu(self.more)
        self.actions_by_name: dict[str, QAction] = {}
        for name, text, allowed in (
            ("preview", "Prévisualiser", True),
            ("edit", "Modifier" if not item.builtin else "Modifier une copie", True),
            ("duplicate", "Dupliquer", True),
            ("rename", "Renommer…", not item.builtin),
            ("favorite", "Retirer des favoris" if favourite else "Ajouter aux favoris", True),
            ("default", "Ne plus utiliser par défaut" if default else "Utiliser par défaut", True),
            ("export", "Exporter…", True),
            ("delete", "Supprimer…", not item.builtin),
        ):
            if not allowed:
                continue
            action = self.menu.addAction(text)
            action.triggered.connect(lambda _=False, key=name: self.requested.emit(key, self.theme_id))
            self.actions_by_name[name] = action
        self.more.setMenu(self.menu)
        line.addWidget(self.apply_button, 1)
        line.addWidget(self.more)
        column.addLayout(line)


class ThemePreviewDialog(QDialog):
    """A theme at a larger size, with its colours: « Appliquer à ce CV » or close (nothing changes until then)."""

    def __init__(self, item: themes.Theme, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Thème « {item.name} »")
        column = QVBoxLayout(self)
        column.setSpacing(10)
        picture = QLabel()
        picture.setPixmap(
            QPixmap.fromImage(theme_media.render(item.block)).scaledToWidth(
                340, Qt.TransformationMode.SmoothTransformation
            )
        )
        picture.setAccessibleName(f"Aperçu agrandi du thème {item.name}")
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(picture)
        if item.description:
            note = muted(item.description)
            note.setWordWrap(True)
            column.addWidget(note)
        column.addWidget(
            muted(
                "Dessin schématique : l’en-tête, les colonnes et les titres du thème, pas votre contenu. "
                "« Appliquer » est annulable avec Ctrl+Z."
            )
        )
        buttons = QDialogButtonBox()
        self.apply_button = buttons.addButton("Appliquer à ce CV", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_button.setObjectName("primary")
        buttons.addButton("Fermer", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        column.addWidget(buttons)


class ThemeApplyDialog(QDialog):
    """A theme and the CVs to give it to: a ticked list, with a note on those that already have a style of their own."""

    def __init__(
        self,
        found: Sequence[themes.Theme],
        preselect: str,
        rows: Sequence[tuple[str, str, bool]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Appliquer un thème à plusieurs CV")
        column = QVBoxLayout(self)
        column.addWidget(
            muted(
                "Choisissez le thème, puis cochez les CV de la bibliothèque affichée qui le prendront. Leur contenu ne "
                "change pas ; un CV qui a déjà un style propre le perd (Ctrl+Z annule)."
            )
        )
        self.combo = Combo()
        self.combo.setAccessibleName("Thème à appliquer")
        for item in found:
            self.combo.addItem(item.name, item.id)
        self.combo.setCurrentIndex(max(0, self.combo.findData(preselect)))
        column.addWidget(self.combo)
        self.list = QListWidget()
        self.list.setAccessibleName("CV à mettre dans ce thème")
        for cv_id, name, styled in rows:
            row = QListWidgetItem(f"{name} — a déjà un style propre" if styled else name)
            row.setData(Qt.ItemDataRole.UserRole, cv_id)
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            row.setCheckState(Qt.CheckState.Unchecked)
            self.list.addItem(row)
        column.addWidget(self.list)
        buttons = QDialogButtonBox()
        self.apply_button = buttons.addButton("Appliquer", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_button.setObjectName("primary")
        buttons.addButton("Annuler", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        column.addWidget(buttons)

    def theme_id(self) -> str:
        return str(self.combo.currentData() or "")

    def chosen(self) -> list[str]:
        items = (self.list.item(index) for index in range(self.list.count()))
        return [str(row.data(Qt.ItemDataRole.UserRole)) for row in items if row.checkState() == Qt.CheckState.Checked]


class ThemeGallery(Card):
    """The card « Thèmes d’apparence »: the state of the CV, the commands, then the themes by section."""

    action_requested = Signal(str, str)  # a theme's action (apply, preview, edit, duplicate…), its id
    command_requested = Signal(str)  # save_as, import, apply_many, update, restore, undo

    def __init__(self) -> None:
        super().__init__(
            "Thèmes d’apparence",
            accent=theme.ACCENT_LOOK,
            fold=True,
            hint="Un thème, c’est toute l’apparence d’un CV (couleurs, polices, bannière, colonnes, marges…) sans son "
            "contenu. Appliquer un thème remplace l’apparence du CV ; Ctrl+Z annule.",
        )
        self.tiles: dict[str, ThemeTile] = {}
        self.sections: dict[str, QWidget] = {}
        self.state = QLabel()
        self.state.setObjectName("subTitle")
        self.state.setWordWrap(True)
        self.state.setAccessibleName("Thème du CV")
        self.body.addWidget(self.state)
        self.state_buttons: dict[str, QPushButton] = {}
        line = QHBoxLayout()
        line.setSpacing(8)
        for key, text, tip in (
            (
                "update",
                "Enregistrer les modifications du thème",
                "Le thème prend les réglages de ce CV (les autres CV gardent les leurs)",
            ),
            ("save_as", "Enregistrer comme thème…", "Garde l’apparence de ce CV sous un nom, pour d’autres CV"),
            ("restore", "Restaurer le thème initial", "Remet les réglages du thème sur ce CV"),
            ("undo", "Annuler les derniers changements", "Comme Ctrl+Z"),
        ):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.setAccessibleName(text)
            button.clicked.connect(lambda _=False, name=key: self.command_requested.emit(name))
            self.state_buttons[key] = button
            line.addWidget(button)
        self.state_buttons["save_as"].setObjectName("primary")
        line.addStretch(1)
        self.body.addLayout(line)
        more = QHBoxLayout()
        more.setSpacing(8)
        for key, text in (("apply_many", "Appliquer un thème à plusieurs CV…"), ("import", "Importer un thème…")):
            button = QPushButton(text)
            button.clicked.connect(lambda _=False, name=key: self.command_requested.emit(name))
            self.state_buttons[key] = button
            more.addWidget(button)
        more.addStretch(1)
        self.body.addLayout(more)
        self.holder = QVBoxLayout()
        self.holder.setSpacing(10)
        self.body.addLayout(self.holder)
        self.empty_note = muted("")

    # -- the themes
    def set_themes(self, found: Sequence[themes.Theme], favourites: Sequence[str], default: str) -> None:
        """Draw the sections: the default theme, the favourites, the built-in themes, the user's own."""
        while self.holder.count():
            entry = self.holder.takeAt(0)
            if entry is not None and (widget := entry.widget()):
                widget.hide()  # gone at once; deleted when the event loop runs
                widget.deleteLater()
        self.tiles, self.sections = {}, {}
        by_id = {item.id: item for item in found}
        groups = (
            ("defaut", "Thème par défaut", [by_id[default]] if default in by_id else []),
            ("favoris", "Favoris", [by_id[key] for key in favourites if key in by_id]),
            ("integres", "Thèmes intégrés", [item for item in found if item.builtin]),
            ("miens", "Mes thèmes", [item for item in found if not item.builtin]),
        )
        for key, title, items in groups:
            section = QWidget()
            column = QVBoxLayout(section)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(6)
            heading = QLabel(title)
            heading.setObjectName("subTitle")
            column.addWidget(heading)
            if key == "miens" and not items:
                column.addWidget(
                    muted("Aucun thème à vous pour l’instant : « Enregistrer comme thème… » garde l’apparence du CV.")
                )
            elif not items:
                section.hide()
            flow_holder = QWidget()
            flow = FlowLayout(flow_holder, 10)
            for item in items:
                tile = ThemeTile(item, favourite=item.id in favourites, default=item.id == default)
                tile.requested.connect(self.action_requested.emit)
                flow.addWidget(tile)
                self.tiles.setdefault(f"{key}:{item.id}", tile)
                self.tiles.setdefault(item.id, tile)
            column.addWidget(flow_holder)
            self.sections[key] = section
            self.holder.addWidget(section)

    # -- the state of the CV on show
    def set_state(self, kind: str, text: str, *, can_update: bool = False, has_content: bool = False) -> None:
        """`kind`: none (no theme), theme (exactly one), custom (changed since), lost (its theme is gone)."""
        self.state.setText(text)
        custom, theme_known = kind == STATE_CUSTOM, kind in (STATE_THEME, STATE_CUSTOM)
        self.state_buttons["update"].setVisible(custom and can_update)
        self.state_buttons["restore"].setVisible(custom and theme_known)
        self.state_buttons["undo"].setVisible(custom)
        self.state_buttons["save_as"].setEnabled(has_content)
        self.state_buttons["save_as"].setText(
            "Enregistrer comme nouveau thème…" if custom else "Enregistrer comme thème…"
        )
