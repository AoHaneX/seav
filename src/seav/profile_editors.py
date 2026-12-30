"""Editors of the V2 profile (`profil.yaml`): one page per kind of information, bound directly to the profile dict.

`ProfileEditor` owns a working copy of the profile. Every widget writes into that copy as the user types; adding,
removing or moving an item changes the copy and rebuilds the page (so the page is always the image of the data).
`profile()` hands back a deep copy, cleaned (texts trimmed, empty rows dropped, ids ensured) and checked, or raises
`ProfileError` (a `ValueError`) with a French sentence that names the field.

Choices worth knowing:

* ids are never shown or typed. New ones come from `model.new_id` with a reserved set that includes every id
  seen since the editor was built, so an id removed during the session is never given again;
* ``github`` stays a field of its own (see docs/decisions/0005-profil-e3.md), edited at the top of the links page;
* ``accroche`` (the hook sentence) belongs to each CV, not to the profile: it is not edited here;
* unknown keys of the profile and of its items travel untouched.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import itemkinds, model, suivi, theme, translations
from .languages import canonical_name
from .profile_widgets import (
    PROFILE_QSS,
    ChipField,
    ItemCard,
    RowTools,
    email_hint,
    phone_hint,
    set_invalid,
    url_hint,
)
from .translation_widgets import TranslationStrip
from .widgets import (
    Card,
    CheckBox,
    Combo,
    ElidedLabel,
    FlowLayout,
    GrowingText,
    ResponsiveGrid,
    labeled,
    muted,
    repolish,
)

SECTIONS = (
    ("identite", "Identité et contacts"),
    ("liens", "Liens"),
    ("experiences", "Expériences"),
    ("formations", "Formations"),
    ("competences", "Compétences"),
    ("langues", "Langues"),
    ("projets", "Projets"),
    ("certifications", "Certifications"),
    ("interets", "Centres d’intérêt"),
    ("transversales", "Compétences transversales"),
    ("complements", "Informations complémentaires"),
    ("autres", "À confirmer et recommandations"),
)
LIST_OF_SECTION = {  # page of the editor -> the profile list or dict it edits (the pages that list items)
    "liens": "liens",
    "experiences": "experiences",
    "formations": "formations",
    "competences": "competences",
    "langues": "langues",
    "projets": "projets",
    "certifications": "certifications",
    "interets": "centres_interet",
    "transversales": "competences_transversales",
    "complements": "complements",
}
KINDS = {**model.LIST_KINDS, "projets": "projet", "competences": "competence"}  # profile key -> kind of id
KIND_OF_KEY = {kind.key: kind.name for kind in itemkinds.KINDS.values() if kind.parent is None}  # profile key -> kind
CATEGORIES = (  # what the side navigation lists: one page each (several sections can share a page)
    ("identite", "Informations personnelles"),
    ("liens", "Liens et contacts"),
    ("experiences", "Expériences"),
    ("formations", "Formations"),
    ("competences", "Compétences"),
    ("langues", "Langues parlées"),
    ("projets", "Projets"),
    ("certifications", "Certifications"),
    ("complements", "Informations complémentaires"),
    ("autres", "Éléments à confirmer"),
)
CATEGORY_OF = {
    "interets": "complements",
    "transversales": "complements",
    "recommandations": "complements",
}  # a section that lives on another page
SECTIONS_OF = {
    "complements": ("interets", "transversales", "complements", "recommandations")
}  # the sections a page builds, in order
SPACE_COMMON, SPACE_LIBRARY = "commun", "bibliotheque"  # what Mon profil edits: the shared data, or one language
SPACE_CATEGORIES = {
    SPACE_COMMON: ("identite", "liens"),
    SPACE_LIBRARY: (
        "identite",
        "experiences",
        "formations",
        "competences",
        "langues",
        "projets",
        "certifications",
        "complements",
        "autres",
    ),
}
CONTACT_FIELDS = (
    "email",
    "telephone",
    "github",
)  # asked for on the page of the links, whatever the check says ("identite")
NAV_WIDTH = 262
COMPACT_BELOW = 860  # px: narrower, the side navigation gives way to a list above the page
ITEM_COLUMN = 520  # the cards of the items of a list: two comfortable columns rather than three narrow ones
PAGE_COLUMN, PAGE_COLUMNS = 430, 3  # a column of cards is at least this wide; at most this many columns
LEVEL_WIDTH = 190  # the field of a language level: wide enough for « langue maternelle »
DISPLAY_CHOICES = (("Liste de missions", "missions"), ("Description libre", "description"))


class ProfileError(ValueError):
    """The profile cannot be collected yet; `section` is the page that holds the problem."""

    def __init__(self, message: str, section: str = "identite") -> None:
        super().__init__(message)
        self.section = section


@dataclass(frozen=True)
class Field:
    """One field of a generic card: where it lives in the item, its French label and how it is edited."""

    key: str
    label: str
    kind: str = "line"  # line | text | url | shown (a check box that is the opposite of a `masquer_*` flag)
    placeholder: str = ""


@dataclass(frozen=True)
class ListPage:
    key: str  # the list (or dict) of the profile
    singular: str  # "Formation"
    add: str  # "Ajouter une formation"
    intro: str
    empty: str
    title_keys: tuple[str, ...]
    rows: tuple[tuple[Field, ...], ...]


LIST_PAGES = {
    "liens": ListPage(
        "liens",
        "Lien",
        "Ajouter un lien",
        "Portfolio, LinkedIn, site personnel… Chaque lien peut être masqué dans un type de CV sans être effacé.",
        "Aucun lien pour l’instant : le bouton ci-dessous en ajoute un.",
        ("label",),
        (
            (Field("label", "Nom affiché", placeholder="Portfolio"), Field("url", "Adresse", "url", "https://…")),
            (
                Field("masquer_graphique", "Afficher dans le CV graphique", "shown"),
                Field("masquer_ats", "Afficher dans les CV ATS", "shown"),
            ),
        ),
    ),
    "experiences": ListPage(
        "experiences",
        "Expérience",
        "Ajouter une expérience",
        "Stages, emplois, jobs d’été… Chaque CV reprend vos expériences ; il choisit lui-même les missions qu’il montre.",
        "Aucune expérience pour l’instant : le bouton ci-dessous en ajoute une.",
        ("poste",),
        (),
    ),
    "formations": ListPage(
        "formations",
        "Formation",
        "Ajouter une formation",
        "Diplômes, cursus et formations suivies. Chaque CV les reprend toutes, dans cet ordre.",
        "Aucune formation pour l’instant : le bouton ci-dessous en ajoute une.",
        ("titre",),
        (
            (Field("titre", "Intitulé", placeholder="BUT Informatique"), Field("organisme", "Établissement")),
            (Field("periode", "Période", placeholder="2025 – 2028"),),
            (Field("detail", "Détail", "text"),),
        ),
    ),
    "projets": ListPage(
        "projets",
        "Projet",
        "Ajouter un projet",
        "Réalisations personnelles ou de formation. Un nouveau projet reste masqué tant qu’un CV ne le montre pas.",
        "Aucun projet pour l’instant : le bouton ci-dessous en ajoute un.",
        ("nom",),
        (
            (Field("nom", "Nom du projet"), Field("type", "Type", placeholder="Projet personnel")),
            (Field("description", "Description", "text"),),
            (
                Field("stack", "Technologies (texte libre)", placeholder="Python, SQL…"),
                Field("url", "Adresse", "url", "https://…"),
            ),
            (
                Field("masquer_graphique", "Afficher dans le CV graphique", "shown"),
                Field("masquer_ats", "Afficher dans les CV ATS", "shown"),
            ),
        ),
    ),
    "certifications": ListPage(
        "certifications",
        "Certification",
        "Ajouter une certification",
        "Certifications et attestations. Pour les montrer, ajoutez la rubrique « Certifications » à un CV.",
        "Aucune certification pour l’instant : le bouton ci-dessous en ajoute une.",
        ("titre",),
        (
            (Field("titre", "Intitulé"), Field("organisme", "Organisme")),
            (
                Field("date", "Date", placeholder="Mai 2026"),
                Field("url", "Adresse de vérification", "url", "https://…"),
            ),
        ),
    ),
    "complements": ListPage(
        "complements",
        "Information",
        "Ajouter une information",
        "Tout ce qui n’a pas sa place ailleurs : permis, mobilité, engagements… "
        "Pour les montrer, ajoutez la rubrique « Informations complémentaires » à un CV.",
        "Aucune information complémentaire pour l’instant : le bouton ci-dessous en ajoute une.",
        ("titre",),
        ((Field("titre", "Titre", placeholder="Permis B"),), (Field("texte", "Texte", "text"),)),
    ),
    "recommandations": ListPage(
        "recommandations",
        "Recommandation",
        "Ajouter une recommandation",
        "Mots de tuteurs, de collègues ou de clients. Ils sont conservés ici, mais aucun CV ne les imprime pour l’instant.",
        "Aucune recommandation pour l’instant : le bouton ci-dessous en ajoute une.",
        ("auteur",),
        ((Field("citation", "Citation", "text"),), (Field("auteur", "Auteur", placeholder="Prénom NOM · Entreprise"),)),
    ),
}
CHIP_PAGES = {
    "centres_interet": (
        "Centres d’intérêt",
        "Centre d’intérêt",
        "Ajouter un centre d’intérêt",
        "Ce qui vous passionne en dehors du travail. Un centre d’intérêt par pastille : tapez-le puis Entrée. "
        "Pour les montrer, ajoutez la rubrique « Centres d’intérêt » à un CV.",
        "Aucun centre d’intérêt pour l’instant : tapez-en un ci-dessous puis Entrée.",
        "Ex. : photographie",
        "interet",
    ),
    "competences_transversales": (
        "Compétences transversales",
        "Compétence transversale",
        "Ajouter une compétence transversale",
        "Vos qualités utiles partout : travail en équipe, rigueur, autonomie… Une pastille par compétence. "
        "Pour les montrer, ajoutez la rubrique « Compétences transversales » à un CV.",
        "Aucune compétence transversale pour l’instant : tapez-en une ci-dessous puis Entrée.",
        "Ex. : travail en équipe",
        "transversale",
    ),
}


def _blank(text: Any) -> bool:
    return not (str(text).strip() if text is not None else "")


class ProfileEditor(QWidget):
    """All the editors of the profile, behind a small navigation (a wrapping row of section buttons)."""

    changed = Signal()  # any edit of the profile (text typed, row added, moved or removed)
    section_changed = Signal(str)
    show_in_cvs = Signal(str)  # the rubrique (a key of `model.EXTRA_SECTION_IDS`) the user wants to turn on in the CVs
    notice = Signal(str)  # something the window should say in its status line (a chip was removed...)
    photo_requested = Signal()  # "Choisir une photo…": the window picks the file and crops it, then calls `set_photo`
    space_changed = Signal(str)  # SPACE_COMMON or SPACE_LIBRARY: the editor moved to the other one (a link, an error)
    space_requested = Signal(str)  # a button of a card asks the window to show that space
    default_library_requested = Signal(str)  # the user picked another main language (a library code)
    translation_requested = Signal(str, str, str, str)  # action, kind, element id, library code (ADR 0018)
    confirmations_requested = Signal()  # « Examiner… » of the card of the items waiting for the user
    chip_moved = Signal(str, str, str, object)  # chip id, category it left, category it joined, ids it already held

    def __init__(self, profile: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pageBody")
        self.setStyleSheet(PROFILE_QSS)
        self._seen: dict[str, set[str]] = {kind: set() for kind in model.ID_PREFIXES}
        self._data = self._prepare(profile)
        self._remember()
        self._targets: dict[tuple, QWidget] = {}  # (section, ...) -> widget that can take the focus
        self._filter = ""
        self._error: ProfileError | None = None
        self._pending: tuple[str, int, tuple | None] | None = None
        self._finish_timer = QTimer(self)
        self._finish_timer.setSingleShot(True)
        self._finish_timer.timeout.connect(self._finish)
        self._skill_fields: list[tuple[ItemCard, ChipField, dict]] = []
        self._groups_grid: ResponsiveGrid | None = None  # the grid of the skill categories, once their page is built
        self._language_rows: list[tuple[dict, QLineEdit]] = []
        self._language_message = QLabel()
        self._no_match = QLabel()
        self.picture_source: Callable[[str], bytes | None] = lambda identifier: None  # the window's image store

        self.translation_info: Callable[[], translations.Info | None] = lambda: None  # the window's other languages
        self._tr: translations.Info | None = None  # taken once per page built
        self._space = SPACE_LIBRARY
        self._libraries: list[tuple[str, str, bool]] = []  # (code, label, is the main one), the ones in use
        self._compact: bool | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        self._nav = QFrame()
        self._nav.setObjectName("profileNav")
        self._nav.setFixedWidth(NAV_WIDTH)
        frame_layout = QVBoxLayout(self._nav)
        frame_layout.setContentsMargins(4, 6, 4, 6)
        nav_area = QScrollArea()  # a short window scrolls the list instead of growing taller
        nav_area.setWidgetResizable(True)
        nav_area.setFrameShape(QFrame.Shape.NoFrame)
        nav_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        nav_area.viewport().setAutoFillBackground(False)
        nav_body = QWidget()
        nav_body.setObjectName("pageBody")
        nav_area.setWidget(nav_body)
        frame_layout.addWidget(nav_area)
        nav_layout = QVBoxLayout(nav_body)
        nav_layout.setContentsMargins(4, 2, 4, 2)
        nav_layout.setSpacing(3)
        self._tabs = QButtonGroup(self)
        self._tabs.setExclusive(True)
        self._buttons: dict[str, QPushButton] = {}
        self._count_labels: dict[str, QLabel] = {}
        self._pages: dict[str, QScrollArea] = {}
        self._stack = QStackedWidget()
        self._category_box = Combo()  # the compact navigation: the same choice, as a list above the page
        self._category_box.setAccessibleName("Catégorie du profil")
        self._category_bar = QFrame()
        self._category_bar.setObjectName("topbar")
        bar = QHBoxLayout(self._category_bar)
        bar.setContentsMargins(10, 6, 10, 6)
        bar.addWidget(self._category_box, 1)
        for key, title in CATEGORIES:
            button, count = self._category_button(key, title)
            self._tabs.addButton(button)
            nav_layout.addWidget(button)
            self._buttons[key] = button
            self._count_labels[key] = count
            page = QScrollArea()
            page.setWidgetResizable(True)
            page.setFrameShape(QFrame.Shape.NoFrame)
            page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            page.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            page.viewport().setAutoFillBackground(False)
            self._pages[key] = page
            self._stack.addWidget(page)
        nav_layout.addStretch(1)
        self._category_box.activated.connect(lambda _=0: self.show_section(str(self._category_box.currentData())))
        content = QVBoxLayout()
        content.setSpacing(10)
        content.addWidget(self._category_bar)
        content.addWidget(self._stack, 1)
        layout.addWidget(self._nav)
        layout.addLayout(content, 1)
        self._current = CATEGORIES[0][0]
        self._stale = set(self._pages)
        self._fill_category_box()
        self._set_compact(False)
        self.show_section(self._current)

    def _category_button(self, key: str, title: str) -> tuple[QPushButton, QLabel]:
        """A line of the side navigation: the title and, when there is something in it, how many."""
        button = QPushButton()
        button.setObjectName("catNav")
        button.setCheckable(True)
        button.setAccessibleName(f"Section {title}")
        line = QHBoxLayout(button)
        line.setContentsMargins(12, 0, 10, 0)
        line.setSpacing(6)
        label = ElidedLabel(title)
        label.setObjectName("catTitle")
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        count = QLabel()
        count.setObjectName("catCount")
        count.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        line.addWidget(label, 1)
        line.addWidget(count)
        button.clicked.connect(lambda _=False, section=key: self.show_section(section))

        def mark(checked: bool) -> None:  # (a style rule on the state of the button would not reach its label)
            label.setProperty("current", checked)
            repolish(label)

        button.toggled.connect(mark)
        return button, count

    # ------------------------------------------------------------------------------ public interface
    def section_titles(self) -> list[tuple[str, str]]:
        return list(CATEGORIES)

    def current_section(self) -> str:
        return self._current

    def space(self) -> str:
        return self._space

    def available_sections(self) -> list[str]:
        """The pages of the navigation in the space shown now."""
        return [key for key, _ in CATEGORIES if key in SPACE_CATEGORIES[self._space]]

    def set_space(self, space: str) -> None:
        """Show the shared data (name, photo, contacts, links) or the texts of the library being edited."""
        if space not in SPACE_CATEGORIES:
            raise ValueError(f"Espace inconnu : {space}")
        if space == self._space:
            return
        self._space = space
        self._stale = set(self._pages)
        if self._current not in SPACE_CATEGORIES[space]:
            self._current = CATEGORIES[0][0]
        self._apply_space()
        self._build(self._current)
        self._select(self._current)
        self.space_changed.emit(space)

    def set_libraries(self, libraries: list[tuple[str, str, bool]]) -> None:
        """The languages that can be written (code, label, main one?): the card of the languages offers them."""
        if libraries != self._libraries:
            self._libraries = list(libraries)
            if self._space == SPACE_COMMON and "identite" in self._pages:
                self._stale.add("identite")
                if self._current == "identite":
                    self._build("identite")

    def show_section(self, key: str) -> None:
        category = CATEGORY_OF.get(key, key)
        if category not in self._pages:
            raise ValueError(f"Section inconnue : {key}")
        if category not in SPACE_CATEGORIES[self._space]:
            self.set_space(SPACE_COMMON if category in SPACE_CATEGORIES[SPACE_COMMON] else SPACE_LIBRARY)
        self._current = category
        self._select(category)
        if category in self._stale:
            self._build(category)
        self._stack.setCurrentWidget(self._pages[category])
        self.section_changed.emit(key)

    def _select(self, category: str) -> None:
        self._buttons[category].setChecked(True)
        for name, button in self._buttons.items():  # one stop for Tab, on the page that is shown
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus if name == category else Qt.FocusPolicy.ClickFocus)
        self._category_box.setCurrentIndex(max(0, self._category_box.findData(category)))
        self._stack.setCurrentWidget(self._pages[category])

    def _apply_space(self) -> None:
        for key, button in self._buttons.items():
            button.setVisible(key in SPACE_CATEGORIES[self._space])
        self._fill_category_box()
        self._update_counts()

    def _fill_category_box(self) -> None:
        self._category_box.blockSignals(True)
        self._category_box.clear()
        for key, title in CATEGORIES:
            if key in SPACE_CATEGORIES[self._space]:
                self._category_box.addItem(title, key)
        self._category_box.setCurrentIndex(max(0, self._category_box.findData(self._current)))
        self._category_box.blockSignals(False)

    def _set_compact(self, compact: bool) -> None:
        if compact == self._compact:
            return
        self._compact = compact
        self._nav.setVisible(not compact)
        self._category_bar.setVisible(compact)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._set_compact(event.size().width() < COMPACT_BELOW)

    def _counts(self) -> dict[str, int]:
        data = self._data
        lists = lambda *names: sum(len(data[name]) for name in names)  # noqa: E731
        return {
            "liens": lists("liens"),
            "experiences": lists("experiences"),
            "formations": lists("formations"),
            "competences": lists("competences"),
            "langues": lists("langues"),
            "projets": lists("projets"),
            "certifications": lists("certifications"),
            "complements": lists("centres_interet", "competences_transversales", "complements", "recommandations"),
            "autres": len(data["a_confirmer"]) + len(suivi.pending(data)),
        }

    def _update_counts(self) -> None:
        counts = self._counts()
        for key, label in self._count_labels.items():
            number = counts.get(key, 0)
            label.setText(str(number) if number else "")
            self._buttons[key].setAccessibleName(
                f"Section {dict(CATEGORIES)[key]}"
                + (f", {number} élément{'s' if number > 1 else ''}" if number else "")
            )

    def show_field(self, field: str) -> None:
        """Open the page, and the space, where a field of the identity is edited."""
        if field in CONTACT_FIELDS:
            self.show_section("liens")
        elif field in ("localisation", "disponibilite"):
            self.set_space(SPACE_LIBRARY)
            self.show_section("identite")
        elif field in ("nom", "photo"):
            self.set_space(SPACE_COMMON)
            self.show_section("identite")

    def focus_item(self, section: str, element: str = "", field: str = "") -> QWidget | None:
        """Open a page and give the keyboard to a field (`field`) or to the item with this id (`element`), if any."""
        self.show_field(field)
        if field in CONTACT_FIELDS:
            section = "liens"
        self.show_section(section)
        self.settle()
        wanted: list[tuple] = [(section, field)] if field else []
        key = LIST_OF_SECTION.get(section)
        if element and key:
            position = next((i for i, (identifier, _) in enumerate(self._entries(key)) if identifier == element), None)
            if position is not None:
                wanted += [(section, position, name) for name in ("first", "up", "down", "remove")]
        wanted += [(section, "first"), (section, "add")]
        for name in wanted:
            widget = self._targets.get(name)
            if widget is not None and widget.isEnabled():
                widget.setFocus()
                self._pages[CATEGORY_OF.get(section, section)].ensureWidgetVisible(widget, 0, 60)
                return widget
        return None

    def load(self, profile: dict) -> None:
        """Rebuild every page from `profile` (undo, redo, reload); the section and the search stay."""
        self._remember()
        self._data = self._prepare(profile)
        self._remember()
        self._error = None
        self._stale = set(self._pages)
        self._update_counts()
        self._build(self._current)

    def profile(self, strict: bool = True) -> dict:
        """The profile as edited: a clean copy, ids ensured. `strict=False` skips the checks (preview of a draft)."""
        data = copy.deepcopy(self._data)
        if strict:
            self._error = None
            try:
                self._check(data)
            except ProfileError as error:
                self._error = error
                raise
        self._clean(data)
        model.ensure_ids(data)
        if strict:
            try:
                model.validate(data, {})
            except model.ModelError as error:
                self._error = ProfileError(f"Le profil n’est pas valide : {error}", self._current)
                raise self._error from error
        return data

    def confirm_tracking(self, identifiers: list[str]) -> None:
        """The user checked these items (added by an assistant or an import): they stop waiting for a confirmation."""
        if suivi.confirm(self._data, identifiers):
            self.changed.emit()

    def photo_id(self) -> str:
        """The id of the picture of the profile ("" when there is none)."""
        return str(self._data.get("photo", ""))

    def set_photo(self, identifier: str) -> None:
        """Use the picture `identifier` as the photo of the profile ("" removes it); the page shows it at once."""
        if identifier:
            self._data["photo"] = identifier
        else:
            self._data.pop("photo", None)
        self._refresh("identite", ("photo",))

    def focus_first_problem(self) -> None:
        """Go to the page of the last error of `profile()` and focus the first field marked as wrong (if any)."""
        if self._error is None:
            return
        self.show_section(self._error.section)
        if self._error.section == "langues":
            self._check_languages(final=True)
        area = self._pages[CATEGORY_OF.get(self._error.section, self._error.section)]
        page = area.widget()
        if page is None:
            return
        for widget in page.findChildren(QWidget):
            if widget.property("invalid") and widget.isEnabled():
                widget.setFocus()
                area.ensureWidgetVisible(widget)
                return

    # ------------------------------------------------------------------------------------ data helpers
    @staticmethod
    def _prepare(profile: dict) -> dict:
        data = model.normalise_profile(copy.deepcopy(profile))
        return model.ensure_ids(data)

    def reserved_ids(self) -> dict[str, set[str]]:
        """Every id in use or deleted since the editor was built, by kind: a new id (an import) must avoid them all."""
        self._remember()
        return {kind: set(identifiers) for kind, identifiers in self._seen.items()}

    def _remember(self) -> None:
        """Keep every id in use right now: once deleted, an id must not come back during the session."""
        for kind, identifiers in model.used_ids(self._data).items():
            self._seen[kind] |= identifiers

    def _new_id(self, kind: str) -> str:
        self._remember()
        identifier = model.new_id(kind, model.used_ids(self._data)[kind] | self._seen[kind])
        self._seen[kind].add(identifier)
        return identifier

    def _entries(self, key: str) -> list[tuple[str, dict]]:
        value = self._data[key]
        return list(value.items()) if isinstance(value, dict) else [(item["id"], item) for item in value]

    def _set_entries(self, key: str, entries: list[tuple[str, dict]]) -> None:
        if isinstance(self._data[key], dict):
            self._data[key] = dict(entries)
        else:
            self._data[key][:] = [item for _, item in entries]

    def _add_entry(self, key: str) -> int:
        identifier = self._new_id(KINDS[key])
        if key == "projets":
            self._data[key][identifier] = copy.deepcopy(model.PROJECT_SPEC)
        elif key == "competences":
            self._data[key][identifier] = copy.deepcopy(model.SKILL_GROUP_SPEC)
        else:
            self._data[key].append(model.blank_item(key, identifier))
        return len(self._data[key]) - 1

    def _clean(self, data: dict) -> None:
        """Trim the texts and drop the rows left empty (a new row nobody filled in is not part of the profile)."""

        def trim(item: dict, spec: dict) -> None:
            for key in spec:
                if isinstance(item.get(key), str):
                    item[key] = item[key].strip()

        for key in ("nom", "localisation", "email", "telephone", "disponibilite", "github", "methode"):
            data[key] = data[key].strip()
        for key, spec in model.ITEM_SPECS.items():
            kept = []
            for item in data[key]:
                trim(item, spec)
                if key == "experiences":
                    item["missions"] = {m: text.strip() for m, text in item["missions"].items() if text.strip()}
                    empty = all(_blank(item[name]) for name in ("poste", "entreprise", "contrat", "periode")) and (
                        _blank(item["description"]) and not item["missions"]
                    )
                else:
                    empty = all(
                        _blank(value)
                        for name, value in item.items()
                        if name in spec and isinstance(value, str) and name != "id"
                    )
                if not empty:
                    kept.append(item)
            data[key] = kept
        for group in data["competences"].values():
            group["titre"] = group["titre"].strip()
            for chip in group["elements"]:
                chip["texte"] = str(chip["texte"]).strip()
        data["competences"] = {
            key: group for key, group in data["competences"].items() if group["titre"] or group["elements"]
        }
        for project in data["projets"].values():
            trim(project, model.PROJECT_SPEC)
        data["projets"] = {
            key: project
            for key, project in data["projets"].items()
            if not all(_blank(project[name]) for name in ("nom", "type", "description", "stack", "url"))
        }
        for key in model.SUBLISTS:  # the sub-lists: trimmed texts, no empty row, no empty list
            for _, holder in model.parent_items(data, key):
                for field in model.SUBLISTS[key]:
                    kept = []
                    for row in holder.get(field) or ():
                        row.update({name: str(row.get(name, "")).strip() for name in ("texte", "url")})
                        if row["texte"] or row.get("url"):
                            kept.append(row)
                    if kept:
                        holder[field] = kept
                    else:
                        holder.pop(field, None)
        data["a_confirmer"] = [str(line).strip() for line in data["a_confirmer"] if str(line).strip()]

    def _check(self, data: dict) -> None:
        """The problems the user can cause here, in the words of the page (the numbers are the ones on screen)."""
        seen: dict[str, int] = {}
        for number, language in enumerate(data["langues"], start=1):
            name, level = language["nom"].strip(), language["niveau"].strip()
            if not name and level:
                raise ProfileError(f"Langues : la ligne n°{number} a un niveau mais pas de langue.", "langues")
            if name and canonical_name(name) in seen:
                raise ProfileError(
                    f"Langues : « {name} » apparaît deux fois (lignes {seen[canonical_name(name)]} et {number}).",
                    "langues",
                )
            if name and not level:
                raise ProfileError(f"Langues : « {name} » (ligne {number}) n’a pas de niveau.", "langues")
            if name:
                seen[canonical_name(name)] = number
        self._check_addresses(data)  # no language at all is allowed: a blank profile must be saveable (ADR 0012)

    @staticmethod
    def _check_addresses(data: dict) -> None:
        """Only web addresses (https://…) are kept in links, projects and certifications: anything else is refused."""
        if reason := model.address_problem(data["github"]):
            raise ProfileError(f"Profil GitHub : {reason}", "liens")
        for number, link in enumerate(data["liens"], start=1):
            if reason := model.address_problem(link["url"]):
                title = link["label"].strip()
                raise ProfileError(f"Lien {number}" + (f" ({title})" if title else "") + f" : {reason}", "liens")
        for number, project in enumerate(data["projets"].values(), start=1):
            if reason := model.address_problem(project["url"]):
                title = project["nom"].strip()
                raise ProfileError(f"Projet {number}" + (f" ({title})" if title else "") + f" : {reason}", "projets")
        for number, project in enumerate(data["projets"].values(), start=1):
            for link in project.get("liens", ()):
                if reason := model.address_problem(link.get("url", "")):
                    raise ProfileError(f"Projet {number} : lien « {link.get('texte', '')} » : {reason}", "projets")
        for number, certification in enumerate(data["certifications"], start=1):
            if reason := model.url_problem(certification["url"]):
                title = certification["titre"].strip()
                label = f"Certification {number}" + (f" ({title})" if title else "")
                raise ProfileError(f"{label} : {reason}", "certifications")

    def check_addresses(self) -> None:
        """Raise `ProfileError` (French, names the page) when an address typed so far cannot be printed."""
        self._check_addresses(self.profile(strict=False))

    # --------------------------------------------------------------------------------- page machinery
    def _build(self, key: str, scroll: int | None = None, focus: tuple | None = None) -> None:
        """(Re)build the page of a section from the data; the old page is dropped without touching its widgets."""
        category = CATEGORY_OF.get(key, key)
        sections = SECTIONS_OF.get(category, (category,))
        area = self._pages[category]
        value = area.verticalScrollBar().value() if scroll is None else scroll
        self._targets = {name: widget for name, widget in self._targets.items() if name[0] not in sections}
        body = QWidget()
        body.setObjectName("pageBody")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(2, 2, 10, 14)
        layout.setSpacing(16)
        # columns when the window is wide, one when it is narrow; the cards of a row are as tall as the tallest
        grid = ResponsiveGrid(PAGE_COLUMN, PAGE_COLUMNS, aligned=True)
        layout.addWidget(grid)
        self._tr = self.translation_info() if self._space == SPACE_LIBRARY else None
        for section in sections:
            getattr(self, f"_page_{section}")(grid)
        layout.addStretch(1)
        old = area.takeWidget()
        area.setWidget(body)
        if old is not None:
            old.hide()
            old.deleteLater()
        self._stale.discard(category)
        self._update_counts()
        self._pending = (key, value, focus)
        self._finish_timer.start(0)

    def _finish(self) -> None:
        """Once the new page is laid out: restore the scroll position and put the focus where the action happened."""
        if self._pending is None:
            return
        key, value, focus = self._pending
        self._pending = None
        area = self._pages[CATEGORY_OF.get(key, key)]
        area.verticalScrollBar().setValue(value)
        if focus is None:
            return
        for name in focus:
            widget = self._targets.get((key, *name))
            if widget is not None and widget.isEnabled():
                widget.setFocus()
                area.ensureWidgetVisible(widget, 0, 60)
                return

    def _refresh(self, key: str, *focus: tuple) -> None:
        """A structural change: rebuild the page (keeping the scroll), focus the first usable target, tell the host."""
        self._build(key, focus=focus)
        self.changed.emit()

    def settle(self) -> None:
        """Run the pending layout work now (the focus and scroll that follow a rebuild); used by tests."""
        self._finish_timer.stop()
        self._finish()

    def _edited(self) -> None:
        self._update_counts()
        self.changed.emit()

    def _chip_removed(self, text: str) -> None:
        self.notice.emit(f"« {text} » supprimé. Ctrl+Z pour annuler.")

    def _move(self, key: str, position: int, step: int) -> None:
        entries = self._entries(key)
        target = position + step
        if 0 <= target < len(entries):
            entries[position], entries[target] = entries[target], entries[position]
            self._set_entries(key, entries)
            direction = "up" if step < 0 else "down"
            other = "down" if step < 0 else "up"
            self._refresh(self._section_of(key), (target, direction), (target, other), (target, "first"))

    def _remove(self, key: str, position: int) -> None:
        self._remember()
        entries = self._entries(key)
        del entries[position]
        self._set_entries(key, entries)
        count = len(entries)
        self._refresh(self._section_of(key), (min(position, count - 1), "remove"), ("add",))

    def _add(self, key: str) -> None:
        position = self._add_entry(key)
        self._refresh(self._section_of(key), (position, "first"), ("add",))

    # ---------------------------------------------------------------------------------- field builders
    def _line(
        self,
        item: dict,
        field: Field,
        context: str,
        on_change: Callable[[], None] | None = None,
    ) -> tuple[QWidget, QLineEdit]:
        edit = QLineEdit(str(item.get(field.key, "")))
        edit.setCursorPosition(0)  # a long text shows its beginning, not its end
        edit.setPlaceholderText(field.placeholder)
        edit.setAccessibleName(f"{context} : {field.label}" if context else field.label)
        hint = {"email": email_hint, "tel": phone_hint, "url": url_hint}.get(field.kind)
        warn = QLabel()
        warn.setObjectName("warn")
        warn.setWordWrap(True)
        warn.hide()

        def check(text: str) -> None:
            message = hint(text) if hint else ""
            warn.setText(message)
            warn.setVisible(bool(message))

        def write(text: str) -> None:
            item[field.key] = text
            check(text)
            if on_change:
                on_change()
            self._edited()

        check(edit.text())
        edit.textChanged.connect(write)
        holder = labeled(field.label, edit)
        holder.layout().addWidget(warn)  # type: ignore[union-attr]
        return holder, edit

    def _text(self, item: dict, field: Field, context: str) -> tuple[QWidget, GrowingText]:
        edit = GrowingText(str(item.get(field.key, "")), min_lines=2)
        edit.setAccessibleName(f"{context} : {field.label}" if context else field.label)

        def write() -> None:
            item[field.key] = edit.toPlainText()
            self._edited()

        edit.textChanged.connect(write)
        return labeled(field.label, edit), edit

    def _shown(self, item: dict, field: Field, context: str) -> CheckBox:
        box = CheckBox(field.label)
        box.setChecked(not item.get(field.key, False))  # the profile stores "masquer_…"
        box.setAccessibleName(f"{context} : {field.label}" if context else field.label)

        def write(checked: bool) -> None:
            item[field.key] = not checked
            self._edited()

        box.toggled.connect(write)
        return box

    @staticmethod
    def _flow(*widgets: QWidget) -> QWidget:
        holder = QWidget()
        flow = FlowLayout(holder, 24)
        for widget in widgets:
            flow.addWidget(widget)
        return holder

    def _fields_into(
        self,
        layout: QVBoxLayout,
        item: dict,
        rows: tuple[tuple[Field, ...], ...],
        context: str,
        key: tuple,
        on_change: Callable[[], None] | None = None,
    ) -> None:
        """Lay out the fields of `rows` (several on one row sit side by side); the first line is a focus target."""
        first = True
        for fields in rows:
            if fields[0].kind == "shown":
                layout.addWidget(self._flow(*(self._shown(item, field, context) for field in fields)))
                continue
            line = QHBoxLayout()
            line.setSpacing(12)
            for field in fields:
                widget: QWidget
                if field.kind == "text":
                    holder, widget = self._text(item, field, context)
                else:
                    holder, edit = self._line(item, field, context, on_change)
                    widget = edit
                    if field.key == "url":
                        problem = model.url_problem if "certifications" in key else model.address_problem
                        edit.textChanged.connect(
                            lambda text, line=edit, problem=problem: set_invalid(line, bool(problem(text)))
                        )
                        set_invalid(edit, bool(problem(edit.text())))
                line.addWidget(holder, 1, Qt.AlignmentFlag.AlignTop)
                if first:
                    self._targets[(*key, "first")] = widget
                    first = False
            layout.addLayout(line)

    def _empty_state(self, card: Card, key: str, page: ListPage) -> None:
        if not self._data[key]:
            card.body.addWidget(muted(page.empty))

    def _add_button(self, card: Card, key: str, text: str, on_click: Callable[[], None]) -> None:
        button = QPushButton(f"+  {text}")
        button.setObjectName("add")
        button.clicked.connect(lambda _=False: on_click())
        card.body.addWidget(button)
        self._targets[(self._section_of(key), "add")] = button

    def _section_of(self, key: str) -> str:
        return {
            "centres_interet": "interets",
            "competences_transversales": "transversales",
        }.get(key, key)

    def _page_card(self, title: str, intro: str, help: str = "") -> Card:
        """A card of a page. Whether its data is shared by every language or belongs to one is said once, by the tabs
        above the pages (no tag on each card); `help` holds the secondary instructions, behind the « ? »."""
        return Card(title, hint=intro, accent=theme.ACCENT_INFO, help=help)

    def _cv_button(self, card: Card, rubrique: str) -> None:
        """For the kinds that no CV shows by default: a way to the place where a CV is told to show them."""
        label = model.SECTION_LABELS[rubrique]
        button = QPushButton("Afficher dans mes CV…")
        button.setToolTip(f"Ouvre Mes CV, à la liste des rubriques, pour y afficher « {label} ».")
        button.setAccessibleName(f"Afficher la rubrique {label} dans mes CV")
        button.clicked.connect(lambda _=False: self.show_in_cvs.emit(rubrique))
        card.body.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)

    # ------------------------------------------------------------------------------------------ pages
    def _page_identite(self, layout: ResponsiveGrid) -> None:
        if self._space == SPACE_COMMON:
            identity = self._page_card(
                "Identité", "Votre nom apparaît en tête de chaque CV, quelle que soit sa langue."
            )
            holder, widget = self._line(self._data, Field("nom", "Nom et prénom", placeholder="Prénom NOM"), "")
            identity.body.addWidget(holder)
            self._targets.setdefault(("identite", "first"), widget)
            self._targets[("identite", "nom")] = widget
            layout.addWidget(identity)
            layout.addWidget(self._languages_card())
            layout.addWidget(self._photo_card())
            return
        place = self._page_card(
            "Ville et disponibilité", "Écrites dans la langue de cette bibliothèque (« Paris », « Available from… »)."
        )
        pair = QHBoxLayout()
        pair.setSpacing(12)
        for field in (
            Field("localisation", "Ville"),
            Field("disponibilite", "Disponibilité", placeholder="Disponible à partir de septembre"),
        ):
            holder, widget = self._line(self._data, field, "")
            pair.addWidget(holder, 1)
            self._targets[("identite", field.key)] = widget
            self._targets.setdefault(("identite", "first"), widget)
        place.body.addLayout(pair)
        layout.addWidget(place)
        layout.addWidget(self._common_pointer())

    def _common_pointer(self) -> Card:
        """In a language: where the data that every language shares are edited."""
        card = Card("Commun à toutes les langues", nested=True)
        card.body.addWidget(
            muted("Nom, photo, coordonnées et liens se modifient une seule fois, dans l’espace commun.")
        )
        button = QPushButton("Ouvrir « Informations communes »")
        button.setAccessibleName("Ouvrir les informations communes")
        button.clicked.connect(lambda _=False: self.space_requested.emit(SPACE_COMMON))
        card.body.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        self._targets[("identite", "common")] = button
        return card

    def _languages_card(self) -> Card:
        """The main language to write in (it can be changed), and where the two other notions of language live."""
        card = self._page_card("Langues", "")
        main = Combo()
        for code, label, _ in self._libraries:
            main.addItem(f"{label} ({code})", code)
        current = next((code for code, _, default in self._libraries if default), "")
        main.setCurrentIndex(max(0, main.findData(current)))
        main.setAccessibleName("Langue principale du profil")
        main.setEnabled(len(self._libraries) > 1)
        main.activated.connect(
            lambda _=0: (
                self.default_library_requested.emit(str(main.currentData())) if main.currentData() != current else None
            )
        )
        card.body.addWidget(
            labeled("Langue principale du profil", main, "Celle que choisit un nouveau CV. Vous pouvez la changer.")
        )
        card.body.addWidget(muted("Langue de l’interface : français (la seule disponible pour l’instant)."))
        card.body.addWidget(
            muted("Les langues que vous parlez se notent dans « Langues parlées », pour chaque langue d’écriture.")
        )
        self._targets[("identite", "langue")] = main
        return card

    def _photo_card(self) -> Card:
        card = self._page_card(
            "Photo (facultative)",
            "Une photo peut s’afficher en haut du CV graphique : activez-la, CV par CV, dans Apparence. Elle n’apparaît "
            "jamais dans le CV ATS, qui ne contient aucune image.",
        )
        identifier = self.photo_id()
        data = self.picture_source(identifier) if identifier else None
        line = QHBoxLayout()
        line.setSpacing(14)
        thumb = QLabel()
        thumb.setFixedSize(84, 84)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        thumb.setObjectName("muted")
        thumb.setStyleSheet(f"border: 1px solid {theme.LINE}; border-radius: 10px;")
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            thumb.setPixmap(
                pixmap.scaled(80, 80, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
            thumb.setAccessibleName("Votre photo")
        else:
            thumb.setText("Aucune\nphoto" if not identifier else "Photo\nintrouvable")
            thumb.setAccessibleName("Aucune photo" if not identifier else "Photo introuvable")
        line.addWidget(thumb)
        buttons = QVBoxLayout()
        choose = QPushButton("Changer la photo…" if identifier else "Choisir une photo…")
        choose.setAccessibleName("Choisir la photo du profil")
        choose.clicked.connect(lambda _=False: self.photo_requested.emit())
        buttons.addWidget(choose)
        self._targets[("identite", "photo")] = choose
        remove = QPushButton("Retirer la photo")
        remove.setObjectName("danger")
        remove.setEnabled(bool(identifier))
        remove.setAccessibleName("Retirer la photo du profil")
        remove.clicked.connect(lambda _=False: self.set_photo(""))
        buttons.addWidget(remove)
        line.addLayout(buttons)
        line.addStretch(1)
        card.body.addLayout(line)
        card.body.addWidget(
            muted(
                "Votre fichier n’est jamais modifié : l’application garde une copie recadrée et réduite dans votre "
                "dossier de travail. Une photo retirée n’est effacée qu’à l’enregistrement (après une copie dans "
                "backups) ; Ctrl+Z la ramène avant."
            )
        )
        return card

    def _list_cards(
        self, layout: ResponsiveGrid, key: str, build_body: Callable[..., None], title_of: Callable
    ) -> Card:
        """The card of a list page: intro, one `ItemCard` per item (`build_body(card, item, position)`), add button."""
        section = self._section_of(key)
        page = LIST_PAGES.get(key)
        singular = page.singular if page else key
        title = (
            "Recommandations"
            if key == "recommandations"
            else "Langues parlées"
            if section == "langues"
            else dict(SECTIONS)[section]
        )
        card = self._page_card(title, page.intro if page else "")
        layout.addWidget(card, full=True)
        if key in model.EXTRA_SECTION_IDS:
            self._cv_button(card, key)
        entries = self._entries(key)
        cards = ResponsiveGrid(ITEM_COLUMN, PAGE_COLUMNS, 12, aligned=True)  # side by side when the width allows it
        card.body.addWidget(cards)
        for position, (identifier, item) in enumerate(entries):
            item_card = ItemCard(
                title_of(position, item),
                page.singular if page else key,
                position,
                len(entries),
                partial(self._move, key, position),
                partial(self._remove, key, position),
            )
            self._add_strip(item_card, key, identifier, item)
            self._targets[(section, position, "up")] = item_card.tools.up
            self._targets[(section, position, "down")] = item_card.tools.down
            self._targets[(section, position, "remove")] = item_card.tools.remove
            cards.addWidget(item_card)
            build_body(item_card, item, position)
        if not entries and page:
            card.body.addWidget(muted(page.empty))
        self._add_button(card, key, page.add if page else f"Ajouter ({singular})", lambda: self._add(key))
        return card

    def _add_strip(self, card: ItemCard, key: str, identifier: str, item: dict) -> None:
        """Under the title of a card: the other languages this element exists in (nothing with a single language)."""
        kind = KIND_OF_KEY.get(key, "")
        if self._tr is None or kind not in translations.CARD_KINDS:
            return
        strip = TranslationStrip(self._tr, kind, str(item.get("ref", "")))
        strip.requested.connect(lambda action, code: self.translation_requested.emit(action, kind, identifier, code))
        card.set_strip(strip)

    def _generic_page(self, layout: ResponsiveGrid, key: str) -> None:
        page = LIST_PAGES[key]
        section = self._section_of(key)

        def title_of(position: int, item: dict) -> str:
            name = " · ".join(
                str(item.get(name, "")).strip() for name in page.title_keys if str(item.get(name, "")).strip()
            )
            return name

        def body(card: ItemCard, item: dict, position: int) -> None:
            def retitle() -> None:
                card.set_label(title_of(position, item))

            self._fields_into(
                card.body, item, page.rows, f"{page.singular} {position + 1}", (section, position), retitle
            )
            if key in model.SUBLISTS:
                self._sublist_blocks(card, key, position, f"{page.singular} {position + 1}")

        self._list_cards(layout, key, body, title_of)

    def _page_liens(self, layout: ResponsiveGrid) -> None:
        contacts = self._page_card("Contacts", "Pour que les recruteurs puissent vous répondre.")
        for field in (
            Field("email", "Adresse e-mail", "email", "prenom.nom@exemple.fr"),
            Field("telephone", "Téléphone", "tel", "+33 6 12 34 56 78"),
        ):
            holder, widget = self._line(self._data, field, "")
            contacts.body.addWidget(holder)
            self._targets[("liens", field.key)] = widget
        self._targets.setdefault(("liens", "first"), self._targets[("liens", "email")])
        layout.addWidget(contacts)
        github = self._page_card(
            "Profil GitHub",
            "Un champ à part : il s’imprime sous vos liens, sous la forme « github.com/… ».",
        )
        holder, widget = self._line(
            self._data, Field("github", "Adresse de votre profil", "url", "https://github.com/…"), ""
        )
        github.body.addWidget(holder)
        widget.textChanged.connect(lambda text: set_invalid(widget, bool(model.address_problem(text))))
        set_invalid(widget, bool(model.address_problem(widget.text())))
        self._targets[("liens", "github")] = widget
        layout.addWidget(github)
        self._generic_page(layout, "liens")

    def _page_formations(self, layout: ResponsiveGrid) -> None:
        self._generic_page(layout, "formations")

    def _page_projets(self, layout: ResponsiveGrid) -> None:
        self._generic_page(layout, "projets")

    def _page_certifications(self, layout: ResponsiveGrid) -> None:
        self._generic_page(layout, "certifications")

    def _page_complements(self, layout: ResponsiveGrid) -> None:
        self._generic_page(layout, "complements")

    def _page_recommandations(self, layout: ResponsiveGrid) -> None:
        self._generic_page(layout, "recommandations")
        method = self._page_card(
            "Méthode de travail", "Quelques phrases sur votre façon de travailler. Conservées ici pour vos futurs CV."
        )
        holder, _ = self._text(self._data, Field("methode", "Ma méthode"), "")
        method.body.addWidget(holder)
        layout.addWidget(method)

    # -- experiences
    def _page_experiences(self, layout: ResponsiveGrid) -> None:
        def title_of(position: int, item: dict) -> str:
            return str(item.get("poste", "")).strip()

        def body(card: ItemCard, item: dict, position: int) -> None:
            context = f"Expérience {position + 1}"

            def retitle() -> None:
                card.set_label(title_of(position, item))

            rows = (
                (Field("poste", "Poste", placeholder="Développeur"), Field("entreprise", "Entreprise")),
                (
                    Field("contrat", "Contrat", placeholder="Stage, CDI…"),
                    Field("periode", "Période", placeholder="2025"),
                ),
            )
            self._fields_into(card.body, item, rows, context, ("experiences", position), retitle)
            combo = Combo()
            for title, value in DISPLAY_CHOICES:
                combo.addItem(title, value)
            combo.setCurrentIndex(max(0, combo.findData(item.get("affichage"))))
            combo.setAccessibleName(f"{context} : Afficher comme")
            card.body.addWidget(
                labeled(
                    "Afficher comme",
                    combo,
                    "Le texte que vous n’utilisez pas est conservé : vous pouvez changer d’avis à tout moment.",
                )
            )
            description_holder, _ = self._text(item, Field("description", "Description"), context)
            missions = self._missions_block(item, position, context)
            card.body.addWidget(description_holder)
            card.body.addWidget(missions)
            self._sublist_blocks(card, "experiences", position, context)

            def switch() -> None:
                item["affichage"] = combo.currentData()
                description_holder.setVisible(item["affichage"] == "description")
                missions.setVisible(item["affichage"] == "missions")
                self._edited()

            description_holder.setVisible(item.get("affichage") == "description")
            missions.setVisible(item.get("affichage") == "missions")
            combo.currentIndexChanged.connect(lambda _=0: switch())

        self._list_cards(layout, "experiences", body, title_of)

    def _missions_block(self, experience: dict, position: int, context: str) -> QWidget:
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        title = QLabel("Missions")
        title.setObjectName("field")
        column.addWidget(title)
        missions: dict[str, str] = experience["missions"]
        if not missions:
            column.addWidget(muted("Aucune mission pour l’instant : le bouton ci-dessous en ajoute une."))
        count = len(missions)
        for index, identifier in enumerate(list(missions)):
            line = QHBoxLayout()
            line.setSpacing(8)
            label = f"mission {index + 1} de l’expérience {position + 1}"
            edit = GrowingText(missions[identifier], min_lines=2, max_lines=6)
            edit.setAccessibleName(f"{context} : {label[0].upper() + label[1:]}")

            def write(identifier: str = identifier, edit: GrowingText = edit) -> None:
                experience["missions"][identifier] = edit.toPlainText()
                self._edited()

            edit.textChanged.connect(write)
            tools = RowTools(
                partial(self._move_mission, position, index),
                partial(self._remove_mission, position, index),
            )
            tools.describe(label, index, count)
            line.addWidget(edit, 1)
            line.addWidget(tools, 0, Qt.AlignmentFlag.AlignTop)
            column.addLayout(line)
            self._targets[("experiences", position, "mission", index, "first")] = edit
            self._targets[("experiences", position, "mission", index, "up")] = tools.up
            self._targets[("experiences", position, "mission", index, "down")] = tools.down
            self._targets[("experiences", position, "mission", index, "remove")] = tools.remove
        button = QPushButton("+  Ajouter une mission")
        button.setObjectName("add")
        button.clicked.connect(lambda _=False: self._add_mission(position))
        column.addWidget(button)
        self._targets[("experiences", position, "mission", "add")] = button
        return holder

    def _experience(self, position: int) -> dict:
        return self._entries("experiences")[position][1]

    def _add_mission(self, position: int) -> None:
        experience = self._experience(position)
        experience["missions"][self._new_id("mission")] = ""
        index = len(experience["missions"]) - 1
        self._refresh("experiences", (position, "mission", index, "first"), (position, "mission", "add"))

    def _move_mission(self, position: int, index: int, step: int) -> None:
        missions = list(self._experience(position)["missions"].items())
        target = index + step
        if 0 <= target < len(missions):
            missions[index], missions[target] = missions[target], missions[index]
            self._experience(position)["missions"] = dict(missions)
            first, second = ("up", "down") if step < 0 else ("down", "up")
            self._refresh(
                "experiences",
                (position, "mission", target, first),
                (position, "mission", target, second),
                (position, "mission", target, "first"),
            )

    def _remove_mission(self, position: int, index: int) -> None:
        self._remember()
        missions = list(self._experience(position)["missions"].items())
        del missions[index]
        self._experience(position)["missions"] = dict(missions)
        self._refresh(
            "experiences",
            (position, "mission", min(index, len(missions) - 1), "remove"),
            (position, "mission", "add"),
        )

    # -- sub-lists: the items an item owns that a CV chooses one by one (acquis, réalisations, technologies, liens...)
    def _sublist_blocks(self, card: ItemCard, key: str, position: int, context: str) -> None:
        holder = self._entries(key)[position][1]
        for field, title in model.SUBLISTS[key].items():
            card.body.addWidget(self._sublist_block(key, field, title, holder, position, context))

    def _sublist_block(self, key: str, field: str, title: str, holder: dict, position: int, context: str) -> QWidget:
        section = self._section_of(key)
        is_link = (key, field) == ("projets", "liens")
        rows: list[dict] = holder.get(field) or []
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        head = QLabel(f"{title} · {len(rows)}" if rows else title)
        head.setObjectName("field")
        column.addWidget(head)
        for index, row in enumerate(rows):
            line = QHBoxLayout()
            line.setSpacing(8)
            label = f"{title} n°{index + 1}"
            if is_link:
                edits = QVBoxLayout()
                name_edit = QLineEdit(row.get("texte", ""))
                name_edit.setPlaceholderText("Nom affiché (GitHub, démonstration, site…)")
                name_edit.setAccessibleName(f"{context} : {label}, nom affiché")
                address = QLineEdit(row.get("url", ""))
                address.setPlaceholderText("https://…")
                address.setAccessibleName(f"{context} : {label}, adresse")
                set_invalid(address, bool(model.address_problem(address.text())))
                for edit, name in ((name_edit, "texte"), (address, "url")):
                    edit.textChanged.connect(partial(self._write_sub, row, name, edit))
                address.textChanged.connect(lambda text, w=address: set_invalid(w, bool(model.address_problem(text))))
                edits.addWidget(name_edit)
                edits.addWidget(address)
                line.addLayout(edits, 1)
                first: QWidget = name_edit
            else:
                text = GrowingText(row.get("texte", ""), min_lines=1, max_lines=6)
                text.setAccessibleName(f"{context} : {label}")
                text.textChanged.connect(lambda row=row, text=text: self._write_sub(row, "texte", text))
                line.addWidget(text, 1)
                first = text
            tools = RowTools(
                partial(self._move_sub, key, position, field, index),
                partial(self._remove_sub, key, position, field, index),
            )
            tools.describe(f"{label.lower()} ({context})", index, len(rows))
            line.addWidget(tools, 0, Qt.AlignmentFlag.AlignTop)
            column.addLayout(line)
            for name, widget in (("first", first), ("up", tools.up), ("down", tools.down), ("remove", tools.remove)):
                self._targets[(section, position, field, index, name)] = widget
        button = QPushButton(f"+  Ajouter : {title.lower()}")
        button.setObjectName("add")
        button.setAccessibleName(f"{context} : ajouter dans {title.lower()}")
        button.clicked.connect(lambda _=False: self._add_sub(key, position, field))
        column.addWidget(button)
        self._targets[(section, position, field, "add")] = button
        return box

    def _write_sub(self, row: dict, name: str, widget: Any, *_: Any) -> None:
        row[name] = widget.toPlainText() if hasattr(widget, "toPlainText") else widget.text()
        self._edited()

    def _add_sub(self, key: str, position: int, field: str) -> None:
        holder = self._entries(key)[position][1]
        rows = holder.setdefault(field, [])
        rows.append({**model.sublist_spec(key, field), "id": self._new_id("sous")})
        self._refresh(self._section_of(key), (position, field, len(rows) - 1, "first"), (position, field, "add"))

    def _move_sub(self, key: str, position: int, field: str, index: int, step: int) -> None:
        rows = self._entries(key)[position][1][field]
        target = index + step
        if 0 <= target < len(rows):
            rows[index], rows[target] = rows[target], rows[index]
            first, second = ("up", "down") if step < 0 else ("down", "up")
            self._refresh(
                self._section_of(key),
                (position, field, target, first),
                (position, field, target, second),
                (position, field, target, "first"),
            )

    def _remove_sub(self, key: str, position: int, field: str, index: int) -> None:
        self._remember()
        holder = self._entries(key)[position][1]
        del holder[field][index]
        if not holder[field]:
            del holder[field]
        self._refresh(
            self._section_of(key),
            (position, field, min(index, len(holder.get(field, ())) - 1), "remove"),
            (position, field, "add"),
        )

    # -- languages
    def _page_langues(self, layout: ResponsiveGrid) -> None:
        card = self._page_card(
            "Langues",
            "Les langues que vous parlez, avec votre niveau.",
            help="Ce n’est ni la langue d’écriture du CV, ni celle de l’interface. Choisissez un niveau dans la "
            "liste ou écrivez le vôtre (« courant, avec accent québécois »). Une ligne laissée vide est ignorée.",
        )
        layout.addWidget(
            card, full=True
        )  # a row holds a name, a level and three buttons: a narrow column would cut them
        self._language_rows = []
        entries = self._entries("langues")
        if not entries:
            card.body.addWidget(muted("Aucune langue pour l’instant : le bouton ci-dessous en ajoute une."))
        for position, (_, item) in enumerate(entries):
            line = QHBoxLayout()
            line.setSpacing(10)
            name = QLineEdit(item["nom"])
            name.setCursorPosition(0)
            name.setPlaceholderText("Langue")
            level = Combo()
            level.setEditable(True)
            level.setInsertPolicy(Combo.InsertPolicy.NoInsert)
            level.addItems(model.LANGUAGE_LEVELS)
            level.setMinimumWidth(LEVEL_WIDTH)  # « langue maternelle » is the longest level of the list
            level.setCurrentIndex(-1)
            level.setEditText(item["niveau"])
            if line_edit := level.lineEdit():
                line_edit.setPlaceholderText("Niveau")
            self._describe_language(position, item, name, level)

            def write_name(
                text: str, item: dict = item, name: QLineEdit = name, level: Combo = level, position: int = position
            ) -> None:
                item["nom"] = text
                self._describe_language(position, item, name, level)
                self._check_languages()
                self._edited()

            def write_level(text: str, item: dict = item) -> None:
                item["niveau"] = text
                self._check_languages()
                self._edited()

            name.textChanged.connect(write_name)
            level.editTextChanged.connect(write_level)
            tools = RowTools(
                partial(self._move, "langues", position),
                partial(self._remove, "langues", position),
            )
            tools.describe(f"Langue {position + 1}", position, len(entries))
            line.addWidget(name, 3)
            line.addWidget(level, 2)
            line.addWidget(tools)
            card.body.addLayout(line)
            self._language_rows.append((item, name))
            self._targets[("langues", position, "first")] = name
            self._targets[("langues", position, "up")] = tools.up
            self._targets[("langues", position, "down")] = tools.down
            self._targets[("langues", position, "remove")] = tools.remove
        self._language_message = QLabel()
        self._language_message.setObjectName("warn")
        self._language_message.setWordWrap(True)
        card.body.addWidget(self._language_message)
        self._check_languages()
        self._add_button(card, "langues", "Ajouter une langue", lambda: self._add("langues"))

    @staticmethod
    def _describe_language(position: int, item: dict, name: QLineEdit, level: Combo) -> None:
        label = str(item["nom"]).strip() or f"langue {position + 1}"
        name.setAccessibleName(f"Langue {position + 1} : nom")
        level.setAccessibleName(f"Niveau en {label}")
        if line_edit := level.lineEdit():
            line_edit.setAccessibleName(f"Niveau en {label}")

    def _check_languages(self, final: bool = False) -> None:
        """Mark and explain the rows that saving would refuse: a language written twice (the later row), a level with
        no language and, once saving failed (`final`), a language with no level. Nothing is blocked while typing."""
        seen: set[str] = set()
        repeated: list[str] = []
        nameless = levelless = False
        for item, edit in self._language_rows:
            name, level = str(item["nom"]).strip(), str(item["niveau"]).strip()
            duplicate = bool(name) and canonical_name(name) in seen
            missing_name = not name and bool(level)
            missing_level = final and bool(name) and not level
            seen.add(canonical_name(name))
            set_invalid(edit, duplicate or missing_name or missing_level)
            if duplicate:
                repeated.append(name)
            nameless |= missing_name
            levelless |= missing_level
        messages = []
        if repeated:
            names = ", ".join(f"« {name} »" for name in repeated)
            messages.append(
                f"{names} apparaît déjà plus haut : gardez une seule ligne par langue (supprimez ou renommez l’autre)."
            )
        if nameless:
            messages.append("Une ligne a un niveau mais pas de langue : écrivez la langue ou supprimez la ligne.")
        if levelless:
            messages.append("Une langue n’a pas de niveau : choisissez-en un dans la liste ou écrivez le vôtre.")
        self._language_message.setText(" ".join(messages))
        self._language_message.setVisible(bool(messages))

    # -- skills
    def _page_competences(self, layout: ResponsiveGrid) -> None:
        card = self._page_card(
            "Compétences",
            "Rangez vos compétences par catégorie. Chaque CV choisit ensuite celles qu’il montre.",
            help="Tapez une compétence puis Entrée (ou collez-en plusieurs séparées par des virgules). "
            "Cliquer sur une pastille, ou Suppr, la retire ; les flèches passent d’une pastille à l’autre. "
            "F2 ou clic droit : renommer une compétence ou la déplacer vers une autre catégorie.",
        )
        layout.addWidget(card, full=True)
        search = QLineEdit(self._filter)
        search.setPlaceholderText("Rechercher une compétence…")
        search.setClearButtonEnabled(True)
        for button in search.findChildren(QToolButton):  # Qt's own clear button
            button.setAccessibleName("Effacer la recherche")
        search.setAccessibleName("Rechercher une compétence dans toutes les catégories")
        card.body.addWidget(search)
        self._targets[("competences", "search")] = search
        self._skill_fields = []
        entries = self._entries("competences")
        twins = self._duplicates()
        if twins:
            note = muted("Doublons possibles : " + " ; ".join(twins) + ". Gardez-les si chaque catégorie en a besoin.")
            note.setObjectName("warn")
            card.body.addWidget(note)
        self._no_match = muted("")
        self._no_match.setObjectName("warn")
        groups = ResponsiveGrid(ITEM_COLUMN, PAGE_COLUMNS, 12, aligned=True)
        self._groups_grid = groups
        card.body.addWidget(groups)
        if not entries:
            card.body.addWidget(
                muted(
                    "Aucune catégorie pour l’instant. Une catégorie regroupe vos compétences par thème "
                    "(langages, outils, méthodes…) : le bouton ci-dessous crée la première."
                )
            )
        for position, (identifier, group) in enumerate(entries):
            item_card = ItemCard(
                self._group_label(position, group),
                "Catégorie",
                position,
                len(entries),
                partial(self._move, "competences", position),
                partial(self._remove, "competences", position),
            )
            self._add_strip(item_card, "competences", identifier, group)
            for name in ("up", "down", "remove"):
                self._targets[("competences", position, name)] = getattr(item_card.tools, name)
            title = QLineEdit(group["titre"])
            title.setCursorPosition(0)
            title.setPlaceholderText("Nom de la catégorie")
            title.setAccessibleName(f"Catégorie {position + 1} : nom")
            owner = self._owner(group)
            chips = ChipField(
                group["elements"],
                noun="Compétence",
                add_label="Ajouter une compétence",
                empty_text="Aucune compétence dans cette catégorie : tapez-en une ci-dessous puis Entrée.",
                new_id=lambda: self._new_id("element"),
                remember=self._remember,
                owner=owner,
                placeholder="Ex. : Python",
                moves=partial(self._other_groups, group),
                elsewhere=partial(self._twins_of, group),
            )
            chips.changed.connect(self._edited)
            chips.removed.connect(self._chip_removed)
            chips.move_requested.connect(partial(self._move_chip, group))

            def rename(
                text: str,
                group: dict = group,
                card: ItemCard = item_card,
                field: ChipField = chips,
                position: int = position,
            ) -> None:
                group["titre"] = text
                card.set_label(self._group_label(position, group))
                field.set_owner(self._owner(group))
                self._apply_filter()
                self._edited()

            title.textChanged.connect(rename)
            item_card.body.addWidget(labeled("Nom de la catégorie", title))
            item_card.body.addWidget(chips, 1)
            item_card.fill()  # the entry row sits at the bottom of every card of the row
            groups.addWidget(item_card)
            self._targets[("competences", position, "first")] = title
            self._targets[("competences", position, "chips")] = chips.input
            self._skill_fields.append((item_card, chips, group))
        card.body.addWidget(self._no_match)
        self._add_button(card, "competences", "Ajouter une catégorie", lambda: self._add("competences"))
        search.textChanged.connect(self._set_filter)
        self._apply_filter()

    def _other_groups(self, group: dict) -> list[tuple[str, str]]:
        """The categories a chip of `group` can go to: [(key, title)]."""
        return [
            (key, str(other["titre"]).strip() or "Catégorie sans nom")
            for key, other in self._entries("competences")
            if other is not group
        ]

    def _twins_of(self, group: dict) -> dict[str, str]:
        """The skills (casefolded) that the other categories hold, with the names of those categories."""
        found: dict[str, list[str]] = {}
        for _, other in self._entries("competences"):
            if other is group:
                continue
            for chip in other["elements"]:
                found.setdefault(str(chip["texte"]).casefold(), []).append(
                    str(other["titre"]).strip() or "une catégorie sans nom"
                )
        return {text: ", ".join(f"« {title} »" for title in titles) for text, titles in found.items()}

    def _duplicates(self) -> list[str]:
        """The skills written in more than one category, as "Python (Langages, Outils)" (compared without case)."""
        where: dict[str, tuple[str, list[str]]] = {}
        for _, group in self._entries("competences"):
            for chip in group["elements"]:
                text = str(chip["texte"])
                shown, titles = where.setdefault(text.casefold(), (text, []))
                titles.append(str(group["titre"]).strip() or "sans nom")
        return [f"{text} ({', '.join(titles)})" for text, titles in where.values() if len(titles) > 1]

    def _move_chip(self, group: dict, position: int, target_key: str) -> None:
        """Take a skill to another category, keeping its id: the CVs that showed it still show it, under its new category."""
        entries = self._entries("competences")
        source_key = next(key for key, entry in entries if entry is group)
        target_position = next((index for index, (key, _) in enumerate(entries) if key == target_key), None)
        if target_position is None or target_key == source_key:
            return
        target = entries[target_position][1]
        chip = group["elements"][position]
        if any(str(other["texte"]).casefold() == str(chip["texte"]).casefold() for other in target["elements"]):
            self.notice.emit(f"« {chip['texte']} » existe déjà dans cette catégorie : rien n’a été déplacé.")
            return
        before = [other["id"] for other in target["elements"]]
        del group["elements"][position]
        target["elements"].append(chip)
        self.chip_moved.emit(chip["id"], source_key, target_key, before)
        self.notice.emit(f"« {chip['texte']} » déplacée vers « {target['titre']} ». Ctrl+Z pour annuler.")
        self._refresh("competences", (target_position, "chips"))

    @staticmethod
    def _owner(group: dict) -> str:
        title = str(group["titre"]).strip()
        return f"catégorie {title}" if title else "catégorie sans nom"

    @staticmethod
    def _group_label(position: int, group: dict) -> str:
        return str(group["titre"]).strip()

    def _set_filter(self, text: str) -> None:
        self._filter = text.strip()
        self._apply_filter()

    def _apply_filter(self) -> None:
        """Search: only the matching chips stay (highlighted); a category whose name matches stays whole."""
        query = self._filter.casefold()
        total = 0
        for card, field, group in self._skill_fields:
            named = bool(query) and query in str(group["titre"]).casefold()
            count = field.set_filter("" if named else self._filter)
            total += len(field.texts()) if named else count
            card.setVisible(not query or named or count > 0)
        if self._groups_grid is not None:
            self._groups_grid.refresh()  # the cards that stay close up (no hole where a hidden one was)
        self._no_match.setText(f"Aucune compétence ne correspond à « {self._filter} ».")
        self._no_match.setVisible(bool(query) and total == 0 and bool(self._skill_fields))

    # -- flat chip lists
    def _chip_page(self, layout: ResponsiveGrid, key: str) -> None:
        title, noun, add_label, intro, empty, placeholder, kind = CHIP_PAGES[key]
        card = self._page_card(title, intro)
        layout.addWidget(card)
        self._cv_button(card, key)
        chips = ChipField(
            self._data[key],
            noun=noun,
            add_label=add_label,
            empty_text=empty,
            new_id=lambda: self._new_id(kind),
            remember=self._remember,
            placeholder=placeholder,
        )
        chips.changed.connect(self._edited)
        chips.removed.connect(self._chip_removed)
        card.body.addWidget(chips)
        self._targets[(self._section_of(key), "first")] = chips.input

    def _page_interets(self, layout: ResponsiveGrid) -> None:
        self._chip_page(layout, "centres_interet")

    def _page_transversales(self, layout: ResponsiveGrid) -> None:
        self._chip_page(layout, "competences_transversales")

    # -- notes
    def _page_autres(self, layout: ResponsiveGrid) -> None:
        todo = self._page_card(
            "À confirmer",
            "Notez ici ce qu’il reste à vérifier, une chose par ligne. "
            "L’export final reste bloqué tant que cette liste n’est pas vide.",
        )
        notes = GrowingText("\n".join(str(line) for line in self._data["a_confirmer"]), min_lines=3)
        notes.setAccessibleName("À confirmer : une chose par ligne")

        def write() -> None:
            self._data["a_confirmer"] = [line.strip() for line in notes.toPlainText().splitlines() if line.strip()]
            self._edited()

        notes.textChanged.connect(write)
        todo.body.addWidget(labeled("À vérifier avant l’export final", notes))
        layout.addWidget(todo)  # first: it is what the last step of Accueil is about
        self._targets[("autres", "first")] = notes
        layout.addWidget(self._waiting_card())
        if self._tr is not None:
            layout.addWidget(self._languages_summary(self._tr))

    def _languages_summary(self, info: translations.Info) -> Card:
        """For each other language: what has no version there yet, and what is still to translate or to confirm."""
        card = self._page_card(
            "Versions dans les autres langues",
            "Ce que vous avez écrit ici et qui n’existe pas encore ailleurs. SeaV ne traduit rien tout seul : "
            "une version créée est une copie « à traduire ».",
        )
        for code, counts in info.summary().items():
            label = info.labels[code]
            parts = [
                f"{counts['missing']} sans version",
                f"{counts['to_translate']} à traduire",
                f"{counts['to_confirm']} à confirmer",
            ]
            card.body.addWidget(muted(f"{label} : " + ", ".join(parts) + "."))
            row = QHBoxLayout()
            row.setSpacing(8)
            create = QPushButton(f"Créer les versions manquantes en {label}…")
            create.setEnabled(counts["missing"] > 0)
            create.setAccessibleName(f"Créer les versions manquantes en {label}")
            create.clicked.connect(lambda _=False, c=code: self.translation_requested.emit("create_missing", "", "", c))
            show = QPushButton(f"Ouvrir {label}")
            show.setAccessibleName(f"Ouvrir la bibliothèque {label}")
            show.clicked.connect(lambda _=False, c=code: self.translation_requested.emit("open_library", "", "", c))
            row.addWidget(create)
            row.addWidget(show)
            row.addStretch(1)
            card.body.addLayout(row)
            self._targets[("autres", "langue", code)] = create
        return card

    def _waiting_card(self) -> Card:
        """What an assistant or an import added and a copied language still to translate: counted, then reviewed."""
        waiting = suivi.pending(self._data)
        card = self._page_card(
            "Ajouts et traductions à examiner",
            "Ce qu’un assistant ou un import a ajouté, et les textes copiés d’une autre langue qu’il reste à traduire.",
        )
        card.body.addWidget(
            muted(
                f"{len(waiting)} élément{'s' if len(waiting) > 1 else ''} en attente."
                if waiting
                else "Rien n’attend votre accord."
            )
        )
        button = QPushButton("Examiner et confirmer…")
        button.setEnabled(bool(waiting))
        button.setAccessibleName("Examiner les éléments à confirmer")
        button.clicked.connect(lambda _=False: self.confirmations_requested.emit())
        card.body.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        self._targets[("autres", "examiner")] = button
        return card
