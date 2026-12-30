"""The editor of one CV, directly on the V2 model: its fields, and what it shows and in which order.

The editor changes the CV dict it is given, in place, and says `changed`. Every list is a `SelectionList` (eye, drag and
drop, Alt+Up / Alt+Down, arrows). The graphic and the ATS formats share their selections until a section is told to
choose its own for the ATS format (`model.make_separate`): the ATS list then lives under `formats.ats.<kind>`.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import content_languages, coverage, cv_manager, model, overrides, theme
from .assistant_dialogs import RewordDialog
from .section_picker import SectionPicker
from .selection_list import NEW_NOTE, Item, SelectionList
from .widgets import Card, CheckBox, Combo, GrowingText, labeled, muted, wrapped_tip

FORMAT_TITLES = {"graphique": "CV graphique", "ats": "CV ATS"}
SHARED_TEXT = "Le CV graphique et le CV ATS affichent la même sélection, dans le même ordre."
SEPARATE_TEXT = "Le CV ATS a sa propre sélection : modifiez chacune des deux listes ci-dessous."
TO_SEPARATE = "Choisir autrement pour le CV ATS"
TO_SHARED = "Même sélection pour le CV ATS"
# (section of the CV, key of its main list, short intro); the order of the cards on the page
SECTIONS = (
    (
        "experiences",
        "experiences",
        "Œil ouvert : l’expérience figure dans ce CV. Dépliez « Missions » pour choisir celles qui s’affichent.",
    ),
    (
        "competences",
        "competences",
        "Les catégories de compétences à afficher. Dépliez « Pastilles » pour n’en garder que quelques-unes.",
    ),
    ("projets", "projets", "Les projets à afficher dans ce CV."),
    ("formation", "formations", "Les formations à afficher dans ce CV."),
    ("langues", "langues", "Les langues à afficher dans ce CV."),
    ("certifications", "certifications", "Les certifications à afficher dans ce CV."),
    ("centres_interet", "centres_interet", "Les centres d’intérêt à afficher dans ce CV."),
    ("competences_transversales", "competences_transversales", "Les compétences transversales à afficher dans ce CV."),
    ("complements", "complements", "Les informations complémentaires à afficher dans ce CV."),
)
LINKS = (  # the links of the header: a card like the sections, but in no list of the assistant of an empty CV
    "liens",
    "liens",
    "Les liens du haut du CV. Sans choix, tous s’affichent ; un lien masqué pour un format dans Mon profil le reste.",
)
LABELS = {**model.SECTION_LABELS, "liens": "Liens"}
EMPTY = {
    "experiences": "Aucune expérience dans votre profil pour l’instant.",
    "competences": "Aucune catégorie de compétences dans votre profil pour l’instant.",
    "projets": "Aucun projet dans votre profil pour l’instant.",
    "formations": "Aucune formation dans votre profil pour l’instant.",
    "langues": "Aucune langue dans votre profil pour l’instant.",
    "certifications": "Aucune certification dans votre profil pour l’instant.",
    "centres_interet": "Aucun centre d’intérêt dans votre profil pour l’instant.",
    "competences_transversales": "Aucune compétence transversale dans votre profil pour l’instant.",
    "complements": "Aucune information complémentaire dans votre profil pour l’instant.",
    "liens": "Aucun lien dans votre profil pour l’instant.",
}
PROFILE_PAGES = {  # selection key -> page of Mon profil that creates its items
    "experiences": "experiences",
    "competences": "competences",
    "projets": "projets",
    "formations": "formations",
    "langues": "langues",
    "certifications": "certifications",
    "centres_interet": "interets",
    "competences_transversales": "transversales",
    "complements": "complements",
    "liens": "liens",
}
FORMATS = (
    ("graphique", "CV graphique : couleurs, mise en page soignée, pour une personne qui le lit."),
    ("ats", "CV ATS : sobre, une colonne, pour les logiciels de recrutement."),
)


class Disclosure(QWidget):
    """A button that opens and closes a body ("Missions : 2 sur 3"); closed until asked."""

    toggled = Signal(bool)

    def __init__(self, body: QWidget, opened: bool = False) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.button = QPushButton()
        self.button.setObjectName("link")
        self.button.setCheckable(True)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.setIconSize(QSize(16, 16))
        self.button.setStyleSheet("text-align: left;")
        self.button.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )  # a long text never widens the page
        self._text = ""
        self.body = body
        layout.addWidget(self.button)
        layout.addWidget(body)
        self.button.toggled.connect(self._toggle)
        self.button.setChecked(opened)
        self._toggle(opened)

    def _toggle(self, opened: bool) -> None:
        self.body.setVisible(opened)
        self.button.setIcon(theme.arrow_icon("down" if opened else "right", 16))
        self.toggled.emit(opened)

    def set_text(self, text: str, name: str) -> None:
        self._text = text
        self._elide()
        self.button.setAccessibleName(name)
        self.button.setToolTip(f"{text}\nCliquer pour déplier ou replier")

    def _elide(self) -> None:
        """The text cut in the middle (the title and the counts both stay readable) when the page is narrow."""
        room = self.width() - 56  # icon and padding
        fits = room > 0 and self.button.fontMetrics().horizontalAdvance(self._text) > room
        self.button.setText(
            self.button.fontMetrics().elidedText(self._text, Qt.TextElideMode.ElideMiddle, room) if fits else self._text
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()


class ComposeButton(QPushButton):
    """The button of a rubrique, « Expériences — 2/5 »: the text is cut in the middle when the page is narrow."""

    def __init__(self) -> None:
        super().__init__()
        self._text = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)  # (a long text never widens the page)

    def set_full_text(self, text: str) -> None:
        self._text = text
        self._elide()

    def _elide(self) -> None:
        room = self.width() - 28  # padding
        fits = room > 0 and self.fontMetrics().horizontalAdvance(self._text) > room
        self.setText(
            self.fontMetrics().elidedText(self._text, Qt.TextElideMode.ElideMiddle, room) if fits else self._text
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()


SEARCH_FROM = 7  # a library list longer than this gets a search box


class LibraryPicker(QWidget):
    """« Ajouter depuis ma bibliothèque » : the elements of a list that the CV does not show, each with an Ajouter button
    (and a search box when there are many). Adding turns the eye of the element on in the list and moves it after the
    elements already shown; nothing else is changed."""

    def __init__(self, target: SelectionList, title: str, opened: bool = False) -> None:
        super().__init__()
        self.target, self._title = target, title
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        body = QWidget()
        body.setObjectName("pageBody")
        self._column = QVBoxLayout(body)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher dans ma bibliothèque")
        self.search.setAccessibleName(f"Rechercher dans ma bibliothèque : {title}")
        self.search.textChanged.connect(lambda _text: self._fill())
        self._column.addWidget(self.search)
        self._rows = QVBoxLayout()
        self._rows.setSpacing(6)
        self._column.addLayout(self._rows)
        self.disclosure = Disclosure(body, opened)
        layout.addWidget(self.disclosure)
        self.buttons: dict[str, QPushButton] = {}
        self._searchable = False
        target.changed.connect(self.refresh)
        self.refresh()

    def _missing(self) -> list[tuple[str, str]]:
        return [(row.identifier, row.label.text()) for row in self.target.rows if not row.shown]

    def refresh(self) -> None:
        missing = self._missing()
        if not missing:
            self.hide()
        elif self.parentWidget() is not None:  # (never shown before it has a parent: it would open as a window)
            self.show()
        self._searchable = len(missing) >= SEARCH_FROM
        self.search.setVisible(self._searchable)
        count = f"{len(missing)} non choisi{'s' if len(missing) > 1 else ''}"
        self.disclosure.set_text(
            f"Ajouter depuis ma bibliothèque · {count}", f"Ajouter depuis ma bibliothèque : {self._title}, {count}"
        )
        self._fill()

    def _fill(self) -> None:
        while (item := self._rows.takeAt(0)) is not None:
            if widget := item.widget():
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self.buttons = {}
        needle = self.search.text().strip().casefold() if self._searchable else ""
        found = [(i, text) for i, text in self._missing() if needle in text.casefold()]
        if not found:
            self._rows.addWidget(muted("Aucun élément ne correspond à cette recherche."))
        for identifier, text in found:
            frame = QFrame()
            frame.setObjectName("visRow")
            line = QHBoxLayout(frame)
            line.setContentsMargins(10, 5, 8, 5)
            line.setSpacing(8)
            label = QLabel(text)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            button = QPushButton("Ajouter")
            button.setAccessibleName(f"Ajouter à ce CV : {text}")
            button.clicked.connect(lambda _=False, key=identifier: self.add(key))
            line.addWidget(label, 1)
            line.addWidget(button)
            self._rows.addWidget(frame)
            self.buttons[identifier] = button

    def add(self, identifier: str) -> None:
        """Show an element of the library in the CV, right after the ones already shown."""
        rows = self.target.rows
        shown = [index for index, row in enumerate(rows) if row.shown]
        position = (shown[-1] + 1) if shown else 0
        self.target.row(identifier).eye.setChecked(True)  # (changes the list, which tells the editor and this picker)
        self.target.move_to(identifier, position)
        remaining = list(self.buttons.values())
        if remaining and not self.isHidden():
            remaining[0].setFocus()

    def open(self) -> QWidget:
        """Unfold the list and return what should take the keyboard (the search box or the first Ajouter)."""
        self.disclosure.button.setChecked(True)
        first = next(iter(self.buttons.values()), None)
        return self.search if self._searchable else first or self.disclosure.button


def _ordered(choices: list[tuple[str, str]], shown: list[str], fresh: set[str]) -> list[Item]:
    """The rows of a list (`cv_manager.ordered`); a new hidden one says so."""
    return [
        Item(identifier, text, visible, NEW_NOTE if identifier in fresh and not visible else "")
        for identifier, text, visible in cv_manager.ordered(choices, shown)
    ]


class CVEditor(QWidget):
    """The page of one CV. `open` builds it; the CV dict it was given is changed in place."""

    changed = Signal()
    announce = Signal(str)
    rebuilt = Signal()  # the widgets were made again (the window puts them back in its tab order)
    profile_requested = Signal(str)  # a section key of `ProfileEditor.show_section`

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(16)
        self.cv: dict[str, Any] = {}
        self.profile: dict[str, Any] = {}
        self.name = ""
        self.fresh: dict[str, set[str]] = {}
        self.lists: dict[str, SelectionList] = {}
        self.blocks: dict[str, QWidget] = {}
        self.switches: dict[str, QPushButton] = {}
        self.disclosures: dict[str, Disclosure] = {}
        self._opened: set[str] = set()  # the disclosures that are open, kept when the page is rebuilt
        self._missions: dict[str | None, dict[str, list[str]]] = {}  # per scope: what each experience shows
        self._summaries: dict[str, Any] = {}  # name of a disclosure -> function that rewrites its text
        self._owned: dict[str, list[tuple[dict, str]]] = {}  # section -> (registry, key) of what its card created
        self._choices: dict[str, list[tuple[str, str]]] = {}
        self.pickers: dict[
            str, list[LibraryPicker]
        ] = {}  # section -> its « Ajouter depuis ma bibliothèque » (per list)
        self.language_labels: dict[str, str] = {}  # {library code: name}, set by the window (else the standard names)
        self.assistant: QWidget | None = None  # the card of an empty CV, until the CV shows something
        self.title_edits: dict[str, QLineEdit] = {}
        self.title_resets: dict[str, QPushButton] = {}
        self.compose_buttons: dict[
            tuple[str, str | None], ComposeButton
        ] = {}  # (section, scope) -> « Expériences — 2/5 »
        self.library_summary: QLabel | None = None  # « Pas dans ce CV : … », under the buttons of the composer
        self.changed.connect(self._sync_assistant)
        self.changed.connect(self._sync_counters)

    @property
    def cv_id(self) -> str:
        return str(self.cv.get("id", ""))

    # -- building
    def open(
        self, cv: dict[str, Any], profile: dict[str, Any], name: str, fresh: dict[str, set[str]] | None = None
    ) -> None:
        """Show this CV (a dict that the editor will change in place); `fresh` are the items new in the profile."""
        if cv.get("id") != self.cv.get("id"):
            self._opened = set()
        self.cv, self.profile, self.name, self.fresh = cv, profile, name, fresh or {}
        self._build()

    def refresh(self, cv: dict[str, Any], profile: dict[str, Any], name: str, fresh: dict[str, set[str]]) -> None:
        """Rebuild after the profile changed, keeping the scroll position and the focused control."""
        area = self._scroll_area()
        scroll = area.verticalScrollBar().value() if area else 0
        focused = QApplication.focusWidget()
        wanted = (
            (type(focused), focused.accessibleName())
            if isinstance(focused, QWidget) and self.isAncestorOf(focused)
            else None
        )
        self.open(cv, profile, name, fresh)

        def restore() -> None:
            if wanted is not None:
                for widget in self.findChildren(wanted[0]):
                    if widget.accessibleName() == wanted[1] and widget.isVisibleTo(self):
                        widget.setFocus()
                        break
            if area is not None:
                area.verticalScrollBar().setValue(scroll)

        restore()
        QTimer.singleShot(0, restore)  # the new rows are only shown, and can take the focus, once the layout has run

    def focus_part(self, part: str) -> QWidget | None:
        """Give the keyboard to a part of the page: a field (`titre`, `accroche`, `pages`), `rubriques` or a rubrique."""
        fields = {"titre": "title_edit", "surtitre": "surtitre_edit", "accroche": "hook_edit", "pages": "pages_combo"}
        target: QWidget | None = getattr(self, fields[part], None) if part in fields else None
        if part == "titres" and (disclosure := self.disclosures.get("titres")) is not None:
            disclosure.button.setChecked(True)
            target = next(iter(self.title_edits.values()), disclosure.button)
        if target is None:
            block = self.lists.get("rubriques:graphique") if part == "rubriques" else self.blocks.get(part)
            if block is not None:
                target = next(
                    (
                        widget
                        for widget in block.findChildren(QAbstractButton)
                        if widget.focusPolicy() != Qt.FocusPolicy.NoFocus and widget.isEnabled()
                    ),
                    block,
                )
        if target is not None:
            target.setFocus()
            if area := self._scroll_area():
                area.ensureWidgetVisible(target, 0, 80)
        return target

    def _scroll_area(self) -> QScrollArea | None:
        widget = self.parentWidget()
        while widget is not None and not isinstance(widget, QScrollArea):
            widget = widget.parentWidget()
        return widget if isinstance(widget, QScrollArea) else None

    def _clear(self) -> None:
        while (item := self._layout.takeAt(0)) is not None:
            if widget := item.widget():
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self.lists, self.blocks, self.switches, self.disclosures = {}, {}, {}, {}
        self._summaries, self._owned = {}, {}
        self.pickers, self.assistant = {}, None
        self.title_edits, self.title_resets = {}, {}
        self.compose_buttons = {}
        self.library_summary = None

    def _build(self) -> None:
        self._clear()
        self._choices = {**cv_manager.choices(self.profile), "liens": cv_manager.link_choices(self.profile)}
        if cv_manager.is_empty(self.profile, self.cv):
            self.assistant = self._assistant_card()
            self._layout.addWidget(self.assistant)
        self._layout.addWidget(self._info_card())
        compose = Card(
            "Composer ce CV",
            hint="Choisissez les éléments à afficher. Vous pourrez ensuite les réordonner ou les reformuler pour ce CV.",
        )
        grid = QGridLayout()
        for section, key, _ in (LINKS, *SECTIONS):
            if not self._choices[key]:
                continue
            for scope, _title in self._scopes(section):
                button = ComposeButton()
                self.compose_buttons[section, scope] = button
                button.clicked.connect(lambda _=False, s=section, fmt=scope: self._choose_section(s, fmt))
                index = grid.count()
                grid.addWidget(button, index // 2, index % 2)
        if grid.count():
            self.library_summary = muted("")
            self._sync_counters()
            compose.body.addLayout(grid)
            compose.body.addWidget(self.library_summary)
            self._layout.addWidget(compose)
        else:
            compose.deleteLater()
        self._layout.addWidget(self._order_card())
        self._layout.addWidget(self._titles_card())
        for section, key, intro in (LINKS, *SECTIONS):
            self.blocks[section] = self._section_block(section, key, intro)
            self._layout.addWidget(self.blocks[section])
        self._layout.addStretch(1)

    # -- the assistant of an empty CV
    def _assistant_card(self) -> Card:
        """The card at the top of a CV that shows nothing yet: what the library holds, section by section. Nothing is
        ever chosen for the user: « Tout afficher » and « Choisir » are buttons."""
        library = self.language_labels.get(str(self.cv.get("langue") or ""), "")
        card = Card(
            "Par où commencer ?",
            accent=theme.ACCENT_CV,
            hint="Ce CV est vide : il n’affiche encore rien de votre bibliothèque"
            + (f" « {library} »" if library else "")
            + ". Choisissez ce qu’il montre, rubrique par rubrique, ou affichez tout et masquez ensuite ce qui ne sert pas.",
        )
        everything = QPushButton("Tout afficher")
        everything.setObjectName("primary")
        everything.setToolTip("Afficher tout le contenu de la bibliothèque dans ce CV (vous pourrez masquer ensuite)")
        everything.setAccessibleName(f"Tout afficher de la bibliothèque dans le CV {self.name}")
        everything.clicked.connect(lambda _=False: self._show_everything())
        card.body.addWidget(everything, 0, Qt.AlignmentFlag.AlignLeft)
        absent = []
        for section, key, _ in SECTIONS:
            total = len(self._choices[key])
            label = model.SECTION_LABELS[section]
            if not total:
                absent.append(label)
                continue
            line = QHBoxLayout()
            line.setSpacing(10)
            line.addWidget(muted(f"{label} · {total} dans la bibliothèque", "field"), 1)  # (wraps: a narrow window)
            button = QPushButton("Choisir")
            button.setToolTip(f"Choisir les éléments de « {label} » que ce CV affiche")
            button.setAccessibleName(f"Choisir dans la bibliothèque : {label}")
            button.clicked.connect(lambda _=False, name=section: self._choose_section(name))
            line.addWidget(button)
            card.body.addLayout(line)
        if absent:
            card.body.addWidget(muted("Rien dans la bibliothèque pour : " + ", ".join(absent) + "."))
        return card

    def _count(self, key: str, scope: str | None) -> tuple[int, int]:
        """(chosen, in the library) for one list of the CV in one format; a list with no choice shows everything."""
        total = len(self._choices[key])
        chosen = self._selected(scope, key)
        return (total if chosen is None else len(chosen), total)

    def _sync_counters(self) -> None:
        """« Expériences — 2/5 » on the buttons that open the choice of a rubrique."""
        keys = {section: key for section, key, _ in (LINKS, *SECTIONS)}
        for (section, scope), button in self.compose_buttons.items():
            chosen, total = self._count(keys[section], scope)
            title = FORMAT_TITLES[scope] if scope else ""
            label = LABELS[section] + (f" · {title}" if title else "")
            button.set_full_text(f"{label} — {chosen}/{total}")
            button.setAccessibleName(f"Composer : {label}, {chosen} sur {total}")
            button.setToolTip(f"Choisir les éléments de « {LABELS[section]} » et ce qu’ils affichent")
        self._sync_library_summary()

    def _sync_library_summary(self) -> None:
        """What the library holds that this CV does not print, in a line (the items are in its tooltip)."""
        if self.library_summary is None:
            return
        fmt = "ats" if self.cv.get("template") == "ats.html" else "graphique"  # the lists the CV is read in
        rows = coverage.counters(self.profile, self.cv, fmt)
        left = [f"{row['label']} {row['chosen']}/{row['total']}" for row in rows if row["chosen"] < row["total"]]
        left += [f"{p['item']} ({p['part']}) {p['chosen']}/{p['total']}" for row in rows for p in row["parts"]]
        self.library_summary.setText(
            "Pas dans ce CV : " + " · ".join(left) if left else "Tout ce que la bibliothèque contient est dans ce CV."
        )
        lines = []
        for entry in coverage.unused(self.profile, self.cv, fmt, limit=6).values():
            names = [i["label"] for i in entry.get("items", [])]
            names += [i["label"] for group in entry.get("inside", {}).values() for i in group]
            lines.append(f"{entry['label']} : " + " ; ".join(names))
        self.library_summary.setToolTip("\n".join(lines))

    def _sync_assistant(self) -> None:
        """The card leaves as soon as the CV shows something (a section chosen, or everything)."""
        if self.assistant is not None and not cv_manager.is_empty(self.profile, self.cv):
            self.assistant.hide()
            self.assistant = None

    def _show_everything(self) -> None:
        cv_manager.select_everything(self.profile, self.cv)
        self.changed.emit()
        self.announce.emit("Tout le contenu de la bibliothèque est maintenant affiché dans ce CV.")
        self.refresh(self.cv, self.profile, self.name, self.fresh)
        self.rebuilt.emit()
        self.focus_part("titre")

    def _choose_section(self, section: str, scope: str | None = None) -> None:
        key = next(k for s, k, _ in (LINKS, *SECTIONS) if s == section)
        scope = scope or self._scopes(section)[0][0]
        caption = FORMAT_TITLES[scope] if scope else "Graphique et ATS"
        dialog = SectionPicker(f"{LABELS[section]} — {self.name} · {caption}", self)
        visibility = {}
        if section in model.SECTION_IDS:
            for fmt, title in FORMAT_TITLES.items():
                if scope and scope != fmt:
                    continue
                visible = CheckBox(f"Afficher dans le {title}")
                visible.setChecked(section in self.cv["formats"][fmt]["rubriques"])
                dialog.formats.addWidget(visible)
                visibility[fmt] = visible
        shown = self.lists[self._key(key, scope)].shown_identifiers()
        chips = dict(self._selected(scope, "pastilles", {}))
        sub_key = model.SUBLIST_SELECTIONS.get(key, "")
        subs = dict(self._selected(scope, sub_key, {})) if sub_key else {}
        order: dict[str, list[str]] = {}  # what each element showed of its missions or chips
        for identifier, label, _ in cv_manager.ordered(self._choices[key], shown):
            parts: list[tuple[str, str, list[tuple[str, str, bool]]]] = []
            children: list[tuple[str, str]] = []
            if key == "experiences":
                children = cv_manager.mission_choices(self.profile, identifier)
            elif key == "competences":
                children = cv_manager.chip_choices(self.profile, identifier)
            if children:
                memory = self._missions[scope] if key == "experiences" else chips
                order[identifier] = memory.get(identifier, [i for i, _ in children])
                parts.append(
                    (
                        "missions" if key == "experiences" else "chips",
                        "Missions" if key == "experiences" else "Pastilles",
                        cv_manager.ordered(children, order[identifier]),
                    )
                )
            for field, title, rows in cv_manager.sub_choices(self.profile, key, identifier) if sub_key else ():
                parts.append(
                    (field, title, cv_manager.ordered(rows, [i for i in subs.get(identifier, ()) if i in dict(rows)]))
                )
            dialog.add_group(identifier, label, identifier in shown, parts)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        if not accepted:
            return

        ids = dialog.chosen()
        values: dict[str, Any] = {}
        if ids != shown:
            values[key] = ids
        part = "missions" if key == "experiences" else "chips"
        nested = {i: dialog.chosen_in(i, part) if part in dialog.entries[i].parts else order.get(i, []) for i in ids}
        if key == "experiences" and (values or any(nested[i] != order.get(i, []) for i in ids)):
            values[key] = [{"id": i, "missions": nested[i]} for i in ids]
        if key == "competences" and any(nested[i] != order.get(i, []) for i in ids):
            values["pastilles"] = {**chips, **nested}
        if sub_key:
            chosen = dict(subs)
            for i in ids:  # an element that is not chosen keeps what it had (it comes back as it was)
                picked = [
                    x
                    for field in model.SUBLISTS[key]
                    if field in dialog.entries[i].parts
                    for x in dialog.chosen_in(i, field)
                ]
                if picked:
                    chosen[i] = picked
                else:
                    chosen.pop(i, None)
            if chosen != subs:
                values[sub_key] = chosen
        visibility_changed = False
        for fmt, visible in visibility.items():
            sections = self.cv["formats"][fmt]["rubriques"]
            if visible.isChecked() != (section in sections):
                if visible.isChecked():
                    sections.append(section)
                else:
                    sections.remove(section)
                visibility_changed = True
        if values or visibility_changed:
            for field, value in values.items():
                own = self.cv["formats"][scope] if scope else {}
                target = own if field in own else self.cv
                target[field] = value
            self.changed.emit()
            self.refresh(self.cv, self.profile, self.name, self.fresh)
            self.rebuilt.emit()

    # -- titles of the sections
    def _titles_card(self) -> Card:
        card = Card(
            "Titres des rubriques",
            accent=theme.ACCENT_CV,
            hint="Chaque rubrique s’imprime sous son titre standard. Vous pouvez en choisir un autre pour ce CV, "
            "dans les deux formats. Un champ vide garde le titre standard.",
        )
        card.body.addWidget(
            muted(
                "Pour le CV ATS, gardez des titres courts et usuels (Expériences, Formation, Compétences) : "
                "les logiciels de tri les reconnaissent d’après leur titre."
            )
        )
        body = QWidget()
        body.setObjectName("pageBody")
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        for number, section in enumerate(model.SECTION_IDS):
            standard = model.SECTION_LABELS[section]
            label = QLabel(standard)
            label.setTextFormat(Qt.TextFormat.PlainText)
            edit = QLineEdit(model.custom_titles(self.cv).get(section, ""))
            printed = model.default_title(section, str(self.cv.get("langue") or "fr"))  # the CV's own language
            edit.setPlaceholderText(printed)
            edit.setMaxLength(model.TITLE_MAX_LENGTH)
            edit.setAccessibleName(f"Titre de la rubrique {standard} du CV {self.name}")
            edit.setToolTip(
                f"Titre standard : {printed}"
                + (
                    f" (« {model.default_title(section, str(self.cv.get('langue') or 'fr'), 'visuel')} » dans le CV "
                    "graphique)"
                    if section == "competences"
                    else ""
                )
            )
            label.setBuddy(edit)
            reset = QPushButton("Rétablir")
            reset.setAccessibleName(f"Rétablir le titre standard de la rubrique {standard}")
            reset.setEnabled(bool(edit.text()))
            edit.textChanged.connect(lambda text, key=section: self._title_edited(key, text))
            reset.clicked.connect(lambda _=False, field=edit: (field.clear(), field.setFocus()))
            self.title_edits[section], self.title_resets[section] = edit, reset
            grid.addWidget(label, number, 0)
            grid.addWidget(edit, number, 1)
            grid.addWidget(reset, number, 2)
        disclosure = Disclosure(body, "titres" in self._opened)
        disclosure.toggled.connect(
            lambda opened: self._opened.add("titres") if opened else self._opened.discard("titres")
        )
        self.disclosures["titres"] = disclosure
        self._title_summary()
        self.blocks["titres"] = card
        card.body.addWidget(disclosure)
        return card

    def _title_summary(self) -> None:
        count = len(model.custom_titles(self.cv))
        text = (
            f"{count} titre{'s' if count > 1 else ''} personnalisé{'s' if count > 1 else ''}"
            if count
            else "Titres standard"
        )
        self.disclosures["titres"].set_text(
            f"Titres des rubriques : {text}", f"Titres des rubriques : {text}, déplier ou replier"
        )

    def _title_edited(self, section: str, text: str) -> None:
        clean = " ".join(text.split())
        self.title_resets[section].setEnabled(bool(text))
        titles = {key: value for key, value in (self.cv.get("titres_rubriques") or {}).items() if key != section}
        if clean:
            titles[section] = clean
        ordered = {key: titles[key] for key in model.SECTION_IDS if key in titles}
        ordered.update({key: value for key, value in titles.items() if key not in ordered})
        if ordered != (self.cv.get("titres_rubriques") or {}):
            if ordered:
                self.cv["titres_rubriques"] = ordered
            else:
                self.cv.pop("titres_rubriques", None)
            self._title_summary()
            self.changed.emit()

    # -- plain fields
    def _field_name(self, label: str) -> str:
        return f"{label} du CV {self.name}"

    def _info_card(self) -> Card:
        cv = self.cv
        card = Card("Ce CV", accent=theme.ACCENT_CV)
        self.title_edit = QLineEdit(cv["titre"])
        self.title_edit.setPlaceholderText("Développeur web junior")
        self.title_edit.setAccessibleName(self._field_name("Titre"))
        self.title_edit.textChanged.connect(lambda text: self._set("titre", text.strip()))
        card.body.addWidget(labeled("Titre", self.title_edit, "La ligne sous votre nom : le poste que vous visez."))
        self.surtitre_edit = QLineEdit(str(cv.get("surtitre") or ""))
        self.surtitre_edit.setPlaceholderText("PYTHON · BACKEND · APPLICATIONS")
        self.surtitre_edit.setMaxLength(model.SURTITRE_MAX)
        self.surtitre_edit.setAccessibleName(self._field_name("Surtitre"))
        self.surtitre_edit.textChanged.connect(self._surtitre_changed)
        card.body.addWidget(
            labeled(
                "Surtitre",
                self.surtitre_edit,
                "Facultatif : une ligne en petites capitales au-dessus du nom, dans l’en-tête du CV graphique. "
                "Son apparence est réglée dans Apparence (le thème).",
            )
        )
        self.hook_edit = GrowingText(cv["accroche"])
        self.hook_edit.setAccessibleName(self._field_name("Accroche"))
        self.hook_edit.textChanged.connect(lambda: self._set("accroche", self.hook_edit.toPlainText().strip()))
        card.body.addWidget(
            labeled(
                "Accroche", self.hook_edit, "La phrase qui ouvre la rubrique Profil de ce CV : chaque CV a la sienne."
            )
        )
        self.pages_combo = Combo()
        for pages in range(1, model.MAX_PAGES_LIMIT + 1):
            self.pages_combo.addItem(f"{pages} page{'s' if pages > 1 else ''}", pages)
        self.pages_combo.setCurrentIndex(max(0, self.pages_combo.findData(cv["max_pages"])))
        self.pages_combo.setAccessibleName(self._field_name("Nombre de pages maximum"))
        self.pages_combo.currentIndexChanged.connect(lambda _=0: self._set("max_pages", self.pages_combo.currentData()))
        pages_field = labeled(
            "Nombre de pages maximum", self.pages_combo, "Au-delà, l’export est refusé."
        )  # the three short settings sit side by side: a combo box does not need the width of the card
        code = str(cv.get("langue") or "")
        name = self.language_labels.get(code) or content_languages.display_name(code) if code else "Non précisée"
        self.language_label = QLabel(name)
        self.language_label.setObjectName("cardTitle")
        self.language_label.setTextFormat(Qt.TextFormat.PlainText)
        self.language_label.setAccessibleName(f"Langue du CV {self.name} : {name}, non modifiable")
        language_help = (
            f"Fixée à la création : ce CV ne peut afficher que ce que contient la bibliothèque « {name} ». "
            "Pour une autre langue, créez un autre CV dans cette langue (dupliquer un CV d’une langue à l’autre "
            "viendra plus tard : il faudra en traduire les textes)."
        )
        self.language_label.setToolTip(wrapped_tip(language_help))
        language = labeled("Langue", self.language_label, "Fixée à la création.")
        self.format_combo = Combo()
        self.format_combo.addItem("CV graphique", "visuel.html")
        self.format_combo.addItem("CV ATS", "ats.html")
        self.format_combo.setCurrentIndex(max(0, self.format_combo.findData(cv["template"])))
        self.format_combo.setAccessibleName(self._field_name("Format par défaut"))
        self.format_combo.currentIndexChanged.connect(
            lambda _=0: self._set("template", self.format_combo.currentData())
        )
        settings = QHBoxLayout()
        settings.setSpacing(16)
        top = Qt.AlignmentFlag.AlignTop  # (columns of different heights start on the same line)
        settings.addWidget(pages_field, 1, top)
        settings.addWidget(language, 1, top)
        settings.addWidget(
            labeled(
                "Format par défaut",
                self.format_combo,
                "Montré quand on n’en choisit pas : les deux s’exportent toujours.",
            ),
            1,
            top,
        )
        card.body.addLayout(settings)
        self.reword_summary = muted("")
        self._sync_rewording()
        reword = QPushButton("Reformuler des textes pour ce CV…")
        reword.setToolTip(
            "Écrire une mission ou une description autrement, pour ce CV seulement (la bibliothèque ne change pas)"
        )
        reword.setAccessibleName(f"Reformuler des textes pour le CV {self.name}")
        reword.clicked.connect(lambda _=False: self._reword())
        card.body.addWidget(self.reword_summary)
        card.body.addWidget(reword, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def _sync_rewording(self) -> None:
        count = sum(len(fields) for fields in overrides.table(self.cv).values())
        self.reword_summary.setText(
            f"{count} texte(s) reformulé(s) pour ce CV."
            if count
            else "Aucun texte reformulé : ce CV reprend ceux de la bibliothèque."
        )

    def _reword(self) -> None:
        dialog = RewordDialog(self.cv, self.profile, self.name, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        changed = dialog.apply(self.profile)
        self._sync_rewording()
        if changed:
            self.changed.emit()
            self.announce.emit(f"{changed} texte(s) reformulé(s) pour ce CV ; la bibliothèque n’a pas changé.")

    def _set(self, key: str, value: Any) -> None:
        if self.cv.get(key) != value:
            self.cv[key] = value
            self.changed.emit()

    def _surtitre_changed(self, text: str) -> None:
        """The surtitre is written only when there is one (a CV without it keeps no key)."""
        line = " ".join(text.split())
        if line:
            self._set("surtitre", line)
        elif "surtitre" in self.cv:
            del self.cv["surtitre"]
            self.changed.emit()

    # -- the order of the sections of each format
    def _order_card(self) -> Card:
        card = Card(
            "Rubriques et leur ordre",
            accent=theme.ACCENT_CV,
            hint="Pour chaque format : les rubriques affichées (œil ouvert) et leur ordre. "
            "Glissez une ligne, ou Alt+Haut / Alt+Bas, ou les flèches.",
        )
        labels = [(section, model.SECTION_LABELS[section]) for section in model.SECTION_IDS]
        for layout_name, caption in FORMATS:
            card.body.addWidget(muted(caption, "subTitle"))
            shown = list(self.cv["formats"][layout_name]["rubriques"])
            widget = SelectionList(
                _ordered(labels, shown, set()), f"Rubriques du {FORMAT_TITLES[layout_name]} de {self.name}"
            )
            widget.changed.connect(lambda f=layout_name, w=widget: self._set_sections(f, w))
            widget.announce.connect(self.announce)
            self.lists[f"rubriques:{layout_name}"] = widget
            card.body.addWidget(widget)
        return card

    def _set_sections(self, layout_name: str, widget: SelectionList) -> None:
        self.cv["formats"][layout_name]["rubriques"] = widget.shown_identifiers()
        self.changed.emit()

    # -- reading and writing a selection of a scope (None = the shared list, else "graphique" or "ats")
    def _scopes(self, section: str) -> list[tuple[str | None, str]]:
        if model.is_separate(self.cv, section):
            return [(name, FORMAT_TITLES[name]) for name in model.FORMATS]
        return [(None, "")]

    def _selected(self, scope: str | None, key: str, default: Any = None) -> Any:
        value = self.cv.get(key) if scope is None else model.selection(self.cv, scope, key)
        return default if value is None else value

    def _store(self, scope: str | None, key: str, value: Any) -> None:
        own = self.cv["formats"][scope] if scope is not None else None
        holder = own if own is not None and key in own else self.cv
        holder[key] = value
        self.changed.emit()

    def _all_ids(self, key: str) -> list[str]:
        return [identifier for identifier, _ in self._choices[key]]

    # -- one card per section
    def _section_block(self, section: str, key: str, intro: str) -> QWidget:
        card = Card(LABELS[section], accent=theme.ACCENT_CV, hint=intro)
        if not self._choices[key]:
            card.body.addWidget(muted(EMPTY[key]))
            button = QPushButton("Ouvrir Mon profil")
            button.setAccessibleName(f"Ouvrir Mon profil pour ajouter : {LABELS[section]}")
            button.clicked.connect(lambda _=False: self.profile_requested.emit(PROFILE_PAGES[key]))
            card.body.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
            return card
        separate = model.is_separate(self.cv, section)
        switch = QPushButton(TO_SHARED if separate else TO_SEPARATE)
        switch.setToolTip(SEPARATE_TEXT if separate else SHARED_TEXT)
        switch.setAccessibleName(f"{LABELS[section]} : {TO_SHARED if separate else TO_SEPARATE}")
        switch.clicked.connect(lambda _=False: self._toggle_separate(section))
        self.switches[section] = switch
        if key == "experiences":  # what each experience shows, kept for the hidden ones too
            self._missions = {
                scope: {entry["id"]: list(entry["missions"]) for entry in self._selected(scope, "experiences")}
                for scope, _ in self._scopes(section)
            }
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(switch)
        row.addWidget(muted(SEPARATE_TEXT if separate else SHARED_TEXT), 1)
        card.body.addLayout(row)
        for scope, title in self._scopes(section):
            if title:
                card.body.addWidget(muted(title, "subTitle"))
            main = self._main_list(section, key, scope)
            name = f"picker:{section}:{scope}"
            picker = LibraryPicker(main, f"{LABELS[section]}{' du ' + title if title else ''}", name in self._opened)
            picker.disclosure.toggled.connect(
                lambda opened, name=name: self._opened.add(name) if opened else self._opened.discard(name)
            )
            self.pickers.setdefault(section, []).append(picker)
            card.body.addWidget(picker)
            card.body.addWidget(main)
            if key == "experiences":
                self._attach_missions(main, section, scope)
            elif key == "competences":
                self._attach_chips(main, section, scope)
        return card

    def _toggle_separate(self, section: str) -> None:
        label = LABELS[section]
        if model.is_separate(self.cv, section):
            model.make_shared(self.cv, section)
            self.announce.emit(f"{label} : le CV ATS reprend la sélection du CV graphique.")
        else:
            model.make_separate(self.profile, self.cv, section, "ats")
            self.announce.emit(f"{label} : le CV ATS a maintenant sa propre sélection, copiée du CV graphique.")
        self.changed.emit()
        # Rebuilt whole, not one card swapped: a swapped card's widgets would sit at the end of the tab order.
        self.refresh(self.cv, self.profile, self.name, self.fresh)
        self.switches[section].setFocus()
        self.rebuilt.emit()

    def _own(self, section: str, registry: dict, name: str, widget: Any) -> None:
        registry[name] = widget
        self._owned.setdefault(section, []).append((registry, name))

    def _main_list(self, section: str, key: str, scope: str | None) -> SelectionList:
        selected = self._selected(scope, key)
        if key == "experiences":
            shown = [entry["id"] for entry in selected]
        else:
            shown = self._all_ids(key) if selected is None else list(selected)
        widget = SelectionList(
            _ordered(self._choices[key], shown, self.fresh.get(key, set())),
            f"{LABELS[section]} du {FORMAT_TITLES[scope] if scope else 'CV'} {self.name}",
        )
        widget.changed.connect(lambda: self._main_changed(key, scope, widget))
        widget.announce.connect(self.announce)
        self._own(section, self.lists, f"{key}:{scope}" if scope else key, widget)
        return widget

    def _main_changed(self, key: str, scope: str | None, widget: SelectionList) -> None:
        shown = widget.shown_identifiers()
        if key == "experiences":
            memory = self._missions[scope]
            every = {identifier: list(self.profile_missions(identifier)) for identifier in shown}
            self._store(scope, key, [{"id": i, "missions": list(memory.get(i, every[i]))} for i in shown])
        else:
            self._store(scope, key, shown)

    def profile_missions(self, experience_id: str) -> list[str]:
        item = next(item for item in self.profile["experiences"] if item["id"] == experience_id)
        return list(item["missions"])

    # -- missions of each experience and chips of each skill category: a disclosure ON the row, in each format's list
    @staticmethod
    def _key(name: str, scope: str | None) -> str:
        return f"{name}:{scope}" if scope else name

    def _sub_list(
        self, section: str, name: str, scope: str | None, title: str, kind: str, shown, choices, fresh, on_change
    ) -> SelectionList:
        """The list of the missions of an experience (or the chips of a category) for one format of the CV."""
        widget = SelectionList(
            _ordered(choices, shown, fresh),
            f"{kind} de {title}, {FORMAT_TITLES[scope] if scope else 'CV'} {self.name}",
        )
        widget.changed.connect(lambda: on_change(scope, widget))
        widget.announce.connect(self.announce)
        self._own(section, self.lists, self._key(name, scope), widget)
        return widget

    def _disclose(self, section: str, name: str, body: QWidget, summarise) -> Disclosure:
        disclosure = Disclosure(body, name in self._opened)
        disclosure.toggled.connect(lambda opened: self._opened.add(name) if opened else self._opened.discard(name))
        self._own(section, self.disclosures, name, disclosure)
        self._summaries[name] = lambda: summarise(disclosure)
        self._summaries[name]()
        self._owned[section].append((self._summaries, name))
        return disclosure

    def _attach_missions(self, main: SelectionList, section: str, scope: str | None) -> None:
        for number, item in enumerate(self.profile["experiences"], 1):
            if item["affichage"] != "missions" or not item["missions"]:
                continue
            identifier = item["id"]
            name = f"missions:{identifier}"
            title = cv_manager.experience_title(item, number)
            choices = cv_manager.mission_choices(self.profile, identifier)
            every = [mission for mission, _ in choices]
            body = self._sub_list(
                section,
                name,
                scope,
                title,
                "Missions",
                self._missions[scope].get(identifier, every),
                choices,
                self.fresh.get(name, set()),
                lambda scope, widget, identifier=identifier: self._missions_changed(scope, identifier, widget),
            )

            def summarise(disclosure: Disclosure, s=scope, i=identifier, t=title, e=every) -> None:
                n = len(e)
                count = len(self._missions[s].get(i, e))
                disclosure.set_text(f"Missions · {count}/{n}", f"Missions de {t} : {count} sur {n}, déplier ou replier")

            main.attach(identifier, self._disclose(section, self._key(name, scope), body, summarise))

    def _missions_changed(self, scope: str | None, identifier: str, widget: SelectionList) -> None:
        self._missions[scope][identifier] = widget.shown_identifiers()
        self._summaries[self._key(f"missions:{identifier}", scope)]()
        main = self.lists.get(f"experiences:{scope}" if scope else "experiences")
        if main is not None:
            self._main_changed("experiences", scope, main)

    def _attach_chips(self, main: SelectionList, section: str, scope: str | None) -> None:
        for group, title in self._choices["competences"]:
            choices = cv_manager.chip_choices(self.profile, group)
            if not choices:
                continue
            name = f"chips:{group}"
            every = [chip for chip, _ in choices]
            total = len(every)
            body = self._sub_list(
                section,
                name,
                scope,
                title,
                "Pastilles",
                self._selected(scope, "pastilles", {}).get(group, every),
                choices,
                self.fresh.get(name, set()),
                lambda scope, widget, group=group: self._chips_changed(scope, group, widget),
            )

            def summarise(disclosure: Disclosure, s=scope, g=group, t=title, n=total) -> None:
                chosen = self._selected(s, "pastilles", {}).get(g)
                count = f"toutes ({n})" if chosen is None else f"{len(chosen)}/{n}"
                disclosure.set_text(f"Pastilles · {count}", f"Pastilles de {t} : {count}, déplier ou replier")

            main.attach(group, self._disclose(section, self._key(name, scope), body, summarise))

    def _chips_changed(self, scope: str | None, group: str, widget: SelectionList) -> None:
        shown = widget.shown_identifiers()
        mapping = dict(self._selected(scope, "pastilles", {}))
        mapping[group] = shown  # always written out: a chip added to the profile later must not show up by itself
        self._store(scope, "pastilles", mapping)
        self._summaries[self._key(f"chips:{group}", scope)]()


def info_card(title: str, lines: list[str]) -> Card:
    card = Card(title, nested=True)
    card.setObjectName("info")
    for line in lines:
        card.body.addWidget(muted("•  " + line, "muted"))
    return card
