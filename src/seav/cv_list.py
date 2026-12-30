"""The library of CVs of "Mes CV" (list or grid, search, filters, sorts, selection) and the dialogs that name a CV."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QMimeData, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QDrag,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QHideEvent,
    QKeyEvent,
    QPainter,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import appearance_model, cv_library, cv_manager, theme
from .cv_library import Filters
from .cv_tiles import MIME, CardTile, CvTile, RowTile, TileInfo
from .exports_page import Choice
from .thumbnails import Thumbnails
from .widgets import Card, Combo, ElidedLabel, FlowLayout, labeled, muted, repolish

EMPTY_LIST = "Aucun CV pour l’instant : créez-en un avec « Nouveau CV »."
EMPTY_HERE = "Aucun CV dans cette langue pour l’instant : créez-en un avec « Nouveau CV ». Vos CV des autres langues sont listés plus bas."
NO_MATCH = "Aucun CV ne correspond à cette recherche ou à ces filtres."
HELP = (
    "Un CV choisit, parmi tout ce que contient une bibliothèque (une langue), ce qu’il affiche et dans quel ordre. "
    "Vous pouvez en avoir autant que vous voulez : un par poste visé, par exemple."
)
START_COPY, START_BLANK = "copy", "blank"
STARTS = ((START_BLANK, "Vide"), (START_COPY, "Dupliquer un CV existant"))
START_TIPS = {
    START_BLANK: "Le nouveau CV ne montre encore rien : vous choisissez ce qu’il affiche, élément par élément.",
    START_COPY: "Le nouveau CV commence comme celui que vous choisissez : mêmes éléments, même ordre, même "
    "apparence, mêmes réglages. L’original n’est jamais modifié.",
}
COPY_LIMIT = (
    "Seuls les CV de la même langue sont proposés : dupliquer un CV vers une autre langue demande d’en traduire "
    "les textes, ce qui viendra plus tard."
)
NO_COPY = "Aucun CV n’existe encore dans cette langue : le nouveau CV commence vide."
LANGUAGE_HINT = "Les textes viennent de la bibliothèque de cette langue. Ce choix est définitif."
WIDTH = 500  # the width of the name and new-CV dialogs, px
COLUMN_TEXTS = {1: "1 colonne", 2: "2 colonnes"}
LOOK_HINT = "Pour le CV graphique (le CV ATS reste sobre). Moderne, 2 colonnes : l’aspect actuel."
REORDER_ON = "Glissez-déposez les CV pour les réorganiser (Alt+Haut / Alt+Bas au clavier)."
NO_SELECTION = "Cliquez sur un CV pour le choisir"
REORDER_OFF = "Pour réorganiser : choisissez « Ordre manuel » et effacez les filtres."
GRID_GAP = 12
EDGE = 36  # px from the top or the bottom of the page where a drag scrolls it


@dataclass(frozen=True)
class OtherCv:
    """A CV written in a library that is not the one being edited (listed apart, in the Mes CV page)."""

    cv_id: str
    name: str
    code: str
    label: str
    archived: bool


def language_tag(text: str, scope: str = "common") -> QLabel:
    """The small tag that names a library: « Langue : Français »."""
    tag = QLabel(text)
    tag.setObjectName("scopeTag")
    tag.setProperty("scope", scope)
    tag.setAccessibleName(text)
    repolish(tag)
    return tag


class DropHost(QWidget):
    """The area that holds the tiles: it takes the drop of CVs dragged inside the library and scrolls the page while a
    drag is near its top or bottom edge. It only reports; the page knows what a drop means."""

    over = Signal(QPoint)  # where a drag of ours is
    dropped = Signal(QPoint, list)  # where, and the ids that came
    left = Signal()

    def __init__(self, page: CVListPage) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self._page = page
        self.setAcceptDrops(True)
        self._step = 0
        self._scroller = QTimer(self)
        self._scroller.setInterval(40)
        self._scroller.timeout.connect(self._scroll)

    def _scroll_area(self) -> QAbstractScrollArea | None:
        widget = self.parentWidget()
        while widget is not None and not isinstance(widget, QAbstractScrollArea):
            widget = widget.parentWidget()
        return widget if isinstance(widget, QAbstractScrollArea) else None

    def _scroll(self) -> None:
        area = self._scroll_area()
        if area is not None and self._step:
            bar = area.verticalScrollBar()
            bar.setValue(bar.value() + 24 * self._step)

    def _edge_step(self, point: QPoint) -> int:
        area = self._scroll_area()
        if area is None:
            return 0
        viewport = area.viewport()
        y = viewport.mapFromGlobal(self.mapToGlobal(point)).y()
        return -1 if y < EDGE else 1 if y > viewport.height() - EDGE else 0

    def end(self) -> None:
        self._scroller.stop()
        self._step = 0

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._page.dragged(event.mimeData()) is None:
            event.ignore()
            return
        self._scroller.start()
        event.acceptProposedAction()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if self._page.dragged(event.mimeData()) is None:
            event.ignore()
            return
        point = event.position().toPoint()
        self._step = self._edge_step(point)
        self.over.emit(point)
        event.acceptProposedAction()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self.end()
        self.left.emit()
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        self.end()
        ids = self._page.dragged(event.mimeData())
        if ids is None:
            event.ignore()
            return
        self.dropped.emit(event.position().toPoint(), ids)
        event.acceptProposedAction()


class CVListPage(QWidget):
    """The library of CVs: a toolbar (new CV, search, sort, list or grid, filters), the actions of the selection, and
    the CVs as compact rows or as sheets with their thumbnail.

    One click selects, Ctrl+click adds or removes, Shift+click takes a range, a double click opens, a right click opens
    the menu of actions, dragging reorders (in « Ordre manuel » with no filter). The page only asks (signals): the
    window changes the CVs, then calls `set_cvs` again; the view, the sort and the filters are the page's own.
    """

    new_requested = Signal()
    open_requested = Signal(str)
    rename_requested = Signal(str)
    duplicate_requested = Signal(list)  # the ids, in the order of the list
    delete_requested = Signal(list)
    move_requested = Signal(list, str)  # (ids, the CV they go before, "" = at the end)
    shift_requested = Signal(list, int)  # (ids, steps up (<0) or down)
    preview_requested = Signal(str)
    export_requested = Signal(list)
    type_requested = Signal(list, str)  # (ids, cv_manager.TYPE_REFERENCE | TYPE_UNIQUE)
    library_requested = Signal(str)  # edit the library of a CV written in another language (its code)
    restore_requested = Signal(str)  # restore an archived library (its code)
    view_changed = Signal()  # the view or the sort changed: the window keeps them for the next session

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self.view = cv_library.VIEW_LIST
        self.sort = cv_library.SORT_MANUAL
        self.filters = Filters()
        self.labels: dict[str, str] = {}
        self.active = ""  # the library being edited: what the count and the empty message say they are about
        self.others_count: dict[str, int] = {}  # CVs of the other libraries, by library label
        self.total = 0
        self.tiles: dict[str, CvTile] = {}
        self.shown: list[str] = []
        self.dates: Callable[[], tuple[dict[str, float], dict[str, float]]] | None = None  # (created, modified)
        self.thumbs: Thumbnails | None = None
        self.other_rows: list[QFrame] = []
        self._cvs: dict[str, Mapping[str, Any]] = {}
        self._selected: list[str] = []
        self._anchor = ""
        self._current = ""
        self._states: dict[str, str] = {}
        self._problems: dict[str, str] = {}
        self._dragging: list[str] = []
        self._drop_before: str | None = None

        # The toolbar and the bar of the selection stay in place; only the CVs scroll under them.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)
        self.toolbar = self._build_toolbar()
        outer.addWidget(self.toolbar)
        outer.addWidget(self._build_selection_bar())
        self.reorder_hint = muted("")
        self.reorder_hint.setObjectName("reorderHint")
        outer.addWidget(self.reorder_hint)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll_area.viewport().setAutoFillBackground(False)
        body = QWidget()
        body.setObjectName("pageBody")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 4)
        layout.setSpacing(10)
        self.scroll_area.setMinimumHeight(160)  # below that the whole page scrolls instead
        self.scroll_area.setWidget(body)
        outer.addWidget(self.scroll_area, 1)
        self.holder = QVBoxLayout()
        self.holder.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self.holder)
        self.host: DropHost | None = None
        self.others_card = Card(
            "CV rédigés dans d’autres langues",
            hint="Ces CV utilisent une autre bibliothèque que celle que vous modifiez. « Ouvrir ce CV » affiche leur "
            "bibliothèque pour le modifier ; « Aperçu » et « Exporter » fonctionnent sans changer de bibliothèque.",
        )
        self.others_host = QVBoxLayout()
        self.others_host.setSpacing(8)
        self.others_card.body.addLayout(self.others_host)
        self.others_card.hide()
        layout.addWidget(self.others_card)
        layout.addStretch(1)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(160)
        self._search_timer.timeout.connect(self._filters_changed)
        self._rebuild()

    # -- construction
    def _build_toolbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("libraryBar")
        column = QVBoxLayout(bar)
        column.setContentsMargins(12, 10, 12, 10)
        column.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.new_button = QPushButton("Nouveau CV")
        self.new_button.setObjectName("primary")
        self.new_button.setIcon(theme.line_icon("plus"))
        self.new_button.setToolTip("Créer un CV : son nom, sa langue, son modèle, vide ou copié d’un CV existant")
        self.new_button.clicked.connect(self.new_requested)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher par nom ou par intitulé")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Rechercher un CV par nom ou par intitulé")
        self.search.setMinimumWidth(110)
        self.search.textChanged.connect(lambda _text: self._search_timer.start())
        self.sort_box = Combo()
        for key, text in cv_library.SORTS:
            self.sort_box.addItem(text, key)
        self.sort_box.setAccessibleName("Trier les CV")
        self.sort_box.setMinimumWidth(170)  # narrower than its longest choice: a small window does not scroll sideways
        self.sort_box.setToolTip("Trier les CV (l’ordre manuel est celui que vous avez choisi en les déplaçant)")
        self.sort_box.currentIndexChanged.connect(self._sort_changed)
        self.view_buttons: dict[str, QToolButton] = {}
        switch = QFrame()
        switch.setObjectName("viewSwitch")
        switch_row = QHBoxLayout(switch)
        switch_row.setContentsMargins(2, 2, 2, 2)
        switch_row.setSpacing(2)
        group = QButtonGroup(self)
        group.setExclusive(True)
        for key, icon, text in (
            (cv_library.VIEW_LIST, "list", "Vue liste"),
            (cv_library.VIEW_GRID, "grid", "Vue grille"),
        ):
            button = QToolButton()
            button.setObjectName("viewToggle")
            button.setIcon(theme.line_icon(icon, theme.TEXT, 20))
            button.setIconSize(QSize(20, 20))
            button.setCheckable(True)
            button.setChecked(key == self.view)
            button.setToolTip(
                f"{text} : {'une ligne par CV' if key == cv_library.VIEW_LIST else 'les CV comme des feuilles'}"
            )
            button.setAccessibleName(text)
            button.setFixedSize(34, 30)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, view=key: self.set_view(view))
            group.addButton(button)
            switch_row.addWidget(button)
            self.view_buttons[key] = button
        top.addWidget(self.new_button)
        top.addWidget(self.search, 1)
        top.addWidget(self.sort_box)
        top.addWidget(switch)
        column.addLayout(top)
        filters = QWidget()
        flow = FlowLayout(filters, spacing=8)
        self.type_filter = self._filter_box(
            "Type de CV",
            [("", "Tous les types")]
            + [(kind, cv_manager.TYPE_NAMES[kind]) for kind in (cv_manager.TYPE_REFERENCE, cv_manager.TYPE_UNIQUE)],
        )
        self.origin_filter = self._filter_box(
            "Provenance",
            [
                ("", "Toutes les provenances"),
                (cv_library.ORIGIN_ASSISTANT, "Créés par une IA"),
                (cv_library.ORIGIN_MANUAL, "Créés à la main"),
            ],
        )
        self.language_filter = self._filter_box("Langue", [("", "Toutes les langues")])
        self.layout_filter = self._filter_box("Format", [("", "Tous les formats"), *cv_library.LAYOUTS])
        self.quality_filter = self._filter_box(
            "État de qualité", [("", "Toutes les qualités"), *cv_library.QUALITY_STATES]
        )
        for box in (
            self.type_filter,
            self.origin_filter,
            self.language_filter,
            self.layout_filter,
            self.quality_filter,
        ):
            flow.addWidget(box)
        self.reset_button = QPushButton("Effacer les filtres")
        self.reset_button.setObjectName("quiet")
        self.reset_button.clicked.connect(self.clear_filters)
        flow.addWidget(self.reset_button)
        self.count = QLabel()
        self.count.setObjectName("libraryCount")
        flow.addWidget(self.count)
        column.addWidget(filters)
        return bar

    def _filter_box(self, name: str, items: Sequence[tuple[str, str]]) -> Combo:
        box = Combo()
        for key, text in items:
            box.addItem(text, key)
        box.setAccessibleName(f"Filtrer par {name.lower()}")
        box.setToolTip(f"Filtrer par {name.lower()}")
        box.currentIndexChanged.connect(self._filters_changed)
        return box

    def _build_selection_bar(self) -> QFrame:
        self.bar = QFrame()
        self.bar.setObjectName("selectionBar")
        outer = QHBoxLayout(self.bar)
        outer.setContentsMargins(12, 6, 12, 6)
        outer.setSpacing(12)
        self.selection_label = QLabel()
        self.selection_label.setObjectName("selectionCount")
        self.selection_label.setMinimumHeight(30)
        outer.addWidget(self.selection_label, 0, Qt.AlignmentFlag.AlignTop)
        actions = QWidget()  # wraps onto a second line in a narrow window instead of widening the page
        row = FlowLayout(actions, spacing=8)
        outer.addWidget(actions, 1)
        self.act_open = self._action("Modifier", "pencil", "Entrée", "Choisir ce que ce CV affiche, et dans quel ordre")
        self.act_rename = self._action(
            "Renommer", "tag", "F2", "Changer le nom affiché (les fichiers PDF gardent leur nom)"
        )
        self.act_duplicate = self._action("Dupliquer", "copy", "", "Créer une copie du CV pour en faire une variante")
        self.act_preview = self._action("Prévisualiser", "eye", "", "Voir ce CV tel qu’il sera imprimé")
        self.act_export = self._action("Exporter", "download", "", "Aller à Exports avec ce CV coché")
        self.act_delete = self._action(
            "Supprimer", "trash", "Suppr", "Supprimer (une confirmation est demandée)", danger=True
        )
        self.act_open.triggered.connect(lambda: self._single(self.open_requested))
        self.act_rename.triggered.connect(lambda: self._single(self.rename_requested))
        self.act_duplicate.triggered.connect(lambda: self.duplicate_requested.emit(self.selection()))
        self.act_preview.triggered.connect(lambda: self._single(self.preview_requested))
        self.act_export.triggered.connect(lambda: self.export_requested.emit(self.selection()))
        self.act_delete.triggered.connect(lambda: self.delete_requested.emit(self.selection()))
        self.type_menu = QMenu(self)
        self.type_menu.setTitle("Changer le type de CV")
        self.act_reference = QAction(cv_manager.TYPE_NAMES[cv_manager.TYPE_REFERENCE], self)
        self.act_unique = QAction(cv_manager.TYPE_NAMES[cv_manager.TYPE_UNIQUE], self)
        for action, kind in (
            (self.act_reference, cv_manager.TYPE_REFERENCE),
            (self.act_unique, cv_manager.TYPE_UNIQUE),
        ):
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, kind=kind: self.type_requested.emit(self.selection(), kind))
            self.type_menu.addAction(action)
        self.bar_buttons: list[QToolButton] = []
        for action in (self.act_open, self.act_rename, self.act_duplicate, self.act_preview, self.act_export):
            row.addWidget(self._bar_button(action))
        self.type_button = QToolButton()
        self.type_button.setObjectName("barButton")
        self.type_button.setText("Type")
        self.type_button.setIcon(theme.line_icon("tag"))
        self.type_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.type_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.type_button.setMenu(self.type_menu)
        self.type_button.setToolTip("Changer le type de CV : référence ou candidature unique")
        self.type_button.setAccessibleName("Changer le type de CV")
        self.type_button.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(self.type_button)
        self.bar_buttons.append(self.type_button)
        row.addWidget(self._bar_button(self.act_delete))
        self.clear_button = QToolButton()
        self.clear_button.setObjectName("barButton")
        self.clear_button.setText("Désélectionner")
        self.clear_button.setToolTip("Ne plus rien sélectionner (Échap)")
        self.clear_button.setAccessibleName("Désélectionner tout")
        self.clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_button.clicked.connect(lambda: self._select([]))
        row.addWidget(self.clear_button)
        self.bar_buttons.append(self.clear_button)
        return self.bar

    def _action(self, text: str, icon: str, keys: str, tip: str, *, danger: bool = False) -> QAction:
        action = QAction(theme.line_icon(icon, theme.ERROR if danger else theme.TEXT, 18), text, self)
        action.setToolTip(tip + (f" ({keys})" if keys else ""))
        action.setStatusTip(tip)
        action.setData(keys)
        return action

    def _bar_button(self, action: QAction) -> QToolButton:
        button = QToolButton()
        button.setObjectName("barDanger" if action is self.act_delete else "barButton")
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setAccessibleName(action.text())
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bar_buttons.append(button)
        return button

    def _single(self, signal: Any) -> None:
        selection = self.selection()
        if len(selection) == 1:
            signal.emit(selection[0])

    # -- what the window tells
    def attach_thumbnails(self, thumbs: Thumbnails) -> None:
        self.thumbs = thumbs
        thumbs.ready.connect(self._thumbnail_ready)
        thumbs.pause("hidden", not self.isVisible())

    def restore_view(self, view: str, sort: str) -> None:
        """Take the view and the sort of the last session (no signal: nothing changed for the user)."""
        self.view, self.sort = view, sort
        self.view_buttons[view].setChecked(True)
        self.sort_box.blockSignals(True)
        self.sort_box.setCurrentIndex(max(0, self.sort_box.findData(sort)))
        self.sort_box.blockSignals(False)
        self._rebuild()

    def set_cvs(
        self,
        cvs: Mapping[str, Mapping[str, Any]],
        focus: tuple[str, str] | None = None,
        labels: Mapping[str, str] | None = None,
        total: int | None = None,
        active: str = "",
    ) -> None:
        """Show these CVs (the manual order is the order given); `focus` = (cv id, anything) puts the keyboard on that
        CV. `labels` ({library code: name}) puts the language of each CV on its tile; `total` is the number of CVs of
        the whole workspace (the last one cannot be deleted); `active` is the code of the library that they belong to."""
        if labels is not None:
            self.labels = dict(labels)
        self.active = active or self.active
        self.total = len(cvs) if total is None else total
        self._cvs = dict(cvs)
        self._states = {cv_id: state for cv_id, state in self._states.items() if cv_id in self._cvs}
        self._selected = [cv_id for cv_id in self._selected if cv_id in self._cvs]
        self._sync_language_filter()
        self._rebuild(focus[0] if focus else "")

    def set_quality(
        self, counts: Mapping[str, Mapping[str, int]], details: Mapping[str, Sequence[str]] | None = None
    ) -> None:
        """The severity counts of each CV (by id) and, for the tooltips, the titles of its problems."""
        states = {cv_id: cv_library.quality_state(counts.get(cv_id)) for cv_id in self._cvs}
        self._problems = {cv_id: cv_library.problems_text((details or {}).get(cv_id, [])) for cv_id in self._cvs}
        changed = states != self._states
        self._states = states
        if changed and (self.sort == cv_library.SORT_QUALITY or self.filters.quality):
            self._rebuild()
            return
        for cv_id, tile in self.tiles.items():
            tile.set_quality(states.get(cv_id, ""), self._problems.get(cv_id, ""))

    def set_others(self, others: Sequence[OtherCv]) -> None:
        """List the CVs of the other languages (an archived library is said, its CVs stay intact)."""
        while (item := self.others_host.takeAt(0)) is not None:
            if widget := item.widget():
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self.other_rows = []
        self.others_card.setVisible(bool(others))
        self.others_count = {}
        for other in others:
            self.others_count[other.label] = self.others_count.get(other.label, 0) + 1
        self._update_count()
        for other in others:
            frame = QFrame()
            frame.setObjectName("cvRow")
            frame.setAccessibleName(f"CV {other.name}, langue {other.label}")
            column = QVBoxLayout(frame)
            column.setContentsMargins(14, 8, 14, 8)
            column.setSpacing(6)
            head = QHBoxLayout()
            head.setSpacing(8)
            title = ElidedLabel(other.name)
            title.setObjectName("cardTitle")
            head.addWidget(title, 1)
            head.addWidget(language_tag(f"Langue : {other.label}"))
            if other.archived:
                head.addWidget(language_tag("Bibliothèque archivée", "archived"))
            column.addLayout(head)
            holder = QWidget()
            holder.setObjectName("pageBody")
            actions = FlowLayout(holder, spacing=8)
            if other.archived:
                column.addWidget(
                    muted(
                        f"La bibliothèque {other.label} est archivée : ce CV reste intact et s’exporte comme avant. "
                        "Restaurez-la pour le modifier."
                    )
                )
                button = QPushButton(f"Restaurer la bibliothèque {other.label}")
                button.clicked.connect(lambda _=False, code=other.code: self.restore_requested.emit(code))
            else:
                opening = QPushButton("Ouvrir ce CV")
                opening.clicked.connect(lambda _=False, cv_id=other.cv_id: self.open_requested.emit(cv_id))
                opening.setAccessibleName(f"Ouvrir le CV {other.name} ({other.label})")
                actions.addWidget(opening)
                button = QPushButton(f"Modifier la bibliothèque {other.label}")
                button.clicked.connect(lambda _=False, code=other.code: self.library_requested.emit(code))
            button.setAccessibleName(f"{button.text()} (pour le CV {other.name})")
            for text, signal, argument in (
                ("Aperçu", self.preview_requested, other.cv_id),
                ("Exporter", self.export_requested, [other.cv_id]),
            ):
                shortcut = QPushButton(text)
                shortcut.clicked.connect(lambda _=False, signal=signal, argument=argument: signal.emit(argument))
                shortcut.setAccessibleName(f"{text} : le CV {other.name} ({other.label})")
                actions.addWidget(shortcut)
            actions.addWidget(button)
            column.addWidget(holder)
            self.others_host.addWidget(frame)
            self.other_rows.append(frame)

    # -- the toolbar
    def set_view(self, view: str) -> None:
        if view == self.view:
            self.view_buttons[view].setChecked(True)
            return
        self.view = view
        self._rebuild()
        self.view_changed.emit()

    def _sort_changed(self) -> None:
        self.sort = str(self.sort_box.currentData())
        self._rebuild()
        self.view_changed.emit()

    def _filters_changed(self) -> None:
        self.filters = Filters(
            self.search.text(),
            str(self.type_filter.currentData() or ""),
            str(self.origin_filter.currentData() or ""),
            str(self.language_filter.currentData() or ""),
            str(self.layout_filter.currentData() or ""),
            str(self.quality_filter.currentData() or ""),
        )
        self._rebuild()

    def clear_filters(self) -> None:
        self.search.clear()
        for box in (
            self.type_filter,
            self.origin_filter,
            self.language_filter,
            self.layout_filter,
            self.quality_filter,
        ):
            box.blockSignals(True)
            box.setCurrentIndex(0)
            box.blockSignals(False)
        self._search_timer.stop()
        self._filters_changed()

    def _sync_language_filter(self) -> None:
        """The languages that exist among the CVs (the filter is useless with a single one, so it is hidden)."""
        codes = list(dict.fromkeys(str(cv.get("langue") or "") for cv in self._cvs.values()))
        codes = [code for code in codes if code]
        chosen = str(self.language_filter.currentData() or "")
        self.language_filter.blockSignals(True)
        self.language_filter.clear()
        self.language_filter.addItem("Toutes les langues", "")
        for code in codes:
            self.language_filter.addItem(self.labels.get(code, code), code)
        self.language_filter.setCurrentIndex(max(0, self.language_filter.findData(chosen)))
        self.language_filter.blockSignals(False)
        self.language_filter.setVisible(len(codes) > 1)
        if chosen and self.language_filter.currentData() != chosen:
            self.filters = self.filters.but(language="")

    # -- selection
    def selection(self) -> list[str]:
        """The selected CVs, in the order of the list (their manual order)."""
        chosen = set(self._selected)
        return [cv_id for cv_id in self._cvs if cv_id in chosen]

    def select(self, ids: Sequence[str]) -> None:
        """Select these CVs (the copies a duplication has just made)."""
        self._select(ids)
        if ids:
            self._anchor = ids[-1]

    def _select(self, ids: Sequence[str]) -> None:
        wanted = set(ids)
        self._selected = [cv_id for cv_id in self.shown if cv_id in wanted]
        for cv_id, tile in self.tiles.items():
            tile.set_selected(cv_id in wanted)
        self._update_chrome()

    def _on_pressed(self, cv_id: str, mods: Any) -> None:
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        if shift and self._anchor in self.shown:
            span = cv_library.span(self.shown, self._anchor, cv_id)
            self._select([*self._selected, *span] if ctrl else span)
        elif ctrl:
            self._select(
                [i for i in self._selected if i != cv_id] if cv_id in self._selected else [*self._selected, cv_id]
            )
            self._anchor = cv_id
        else:
            self._select([cv_id])
            self._anchor = cv_id
        self._set_current(cv_id)

    def _set_current(self, cv_id: str) -> None:
        """Only one tile takes the Tab key (the arrow keys move between tiles)."""
        self._current = cv_id
        for key, tile in self.tiles.items():
            tile.setFocusPolicy(Qt.FocusPolicy.StrongFocus if key == cv_id else Qt.FocusPolicy.ClickFocus)

    def _update_count(self) -> None:
        """« 3 CV en Français · 5 en English »: the count says which library it is about as soon as there are others."""
        total, shown = len(self._cvs), len(self.shown)
        if not total:
            text = "Aucun CV"
        elif shown != total:
            text = f"{shown} sur {total} CV"
        else:
            text = f"{total} CV" if total > 1 else "1 CV"
        if self.others_count:
            text += f" en {self.labels.get(self.active, self.active)}"
            text += "".join(f" · {count} en {label}" for label, count in self.others_count.items())
        self.count.setText(text)

    def _update_chrome(self) -> None:
        """Everything that depends on what is selected, shown or filtered: counts, hints, the actions of the bar."""
        total = len(self._cvs)
        self._update_count()
        self.reset_button.setVisible(self.filters.active)
        reorder = cv_library.can_reorder(self.filters, self.sort)
        self.reorder_hint.setText(REORDER_ON if reorder else REORDER_OFF)
        self.reorder_hint.setVisible(total > 1)
        chosen = self.selection()
        self.bar.setVisible(
            bool(total)
        )  # always there while there are CVs: a bar that appears at the first click pushes
        self._fit_bars()  # the row under the cursor down, and a double-click then lands on the wrong CV
        count = len(chosen)
        self.selection_label.setText(f"{count} CV sélectionné{'s' if count > 1 else ''}" if count else NO_SELECTION)
        self.clear_button.setEnabled(bool(count))
        one = count == 1
        for action in (self.act_open, self.act_rename, self.act_preview):
            action.setEnabled(one)
        self.act_duplicate.setEnabled(bool(count))
        self.act_export.setEnabled(bool(count))
        last = bool(count) and count >= self.total
        self.act_delete.setEnabled(bool(count) and not last)
        self.act_delete.setToolTip(cv_manager.LAST_CV if last else "Supprimer (une confirmation est demandée) (Suppr)")
        kinds = {cv_manager.cv_type(self._cvs[cv_id]) for cv_id in chosen}
        self.type_button.setEnabled(bool(count))
        self.act_reference.setChecked(kinds == {cv_manager.TYPE_REFERENCE})
        self.act_unique.setChecked(kinds == {cv_manager.TYPE_UNIQUE})

    # -- building the tiles
    def _clear_content(self) -> None:
        if self.host is not None:
            self.host.hide()
            self.host.setParent(None)
            self.host.deleteLater()
        self.host = None
        self.tiles = {}

    def _rebuild(self, focus_id: str = "") -> None:
        self._clear_content()
        created, modified = (
            ({}, {})
            if self.dates is None
            else (self.dates() if self.sort in (cv_library.SORT_CREATED, cv_library.SORT_MODIFIED) else ({}, {}))
        )
        self.shown = cv_library.visible_ids(
            self._cvs, self.filters, self.sort, quality=self._states, created=created, modified=modified
        )
        self.host = DropHost(self)
        self.host.over.connect(self._drag_over)
        self.host.dropped.connect(self._dropped)
        self.host.left.connect(self._hide_drop_line)
        grid = self.view == cv_library.VIEW_GRID
        layout: Any
        if grid:
            layout = FlowLayout(self.host, spacing=GRID_GAP)
        else:
            layout = QVBoxLayout(self.host)
            layout.setSpacing(6)
        layout.setContentsMargins(0, 0, 0, 0)
        self.drop_line = QFrame(self.host)
        self.drop_line.setObjectName("dropLine")
        self.drop_line.hide()
        if not self._cvs or not self.shown:
            layout.addWidget(muted((EMPTY_HERE if self.others_count else EMPTY_LIST) if not self._cvs else NO_MATCH))
        for cv_id in self.shown:
            tile = (CardTile if grid else RowTile)(TileInfo.of(cv_id, self._cvs[cv_id], self.labels))
            tile.pressed.connect(self._on_pressed)
            tile.activated.connect(self.open_requested)
            tile.menu_requested.connect(self._menu)
            tile.drag_requested.connect(self._start_drag)
            tile.key_requested.connect(self._on_key)
            tile.set_selected(cv_id in self._selected)
            tile.set_quality(self._states.get(cv_id, ""), self._problems.get(cv_id, ""))
            if self.thumbs is not None:
                tile.set_thumbnail(self.thumbs.pixmap(cv_id))
            layout.addWidget(tile)
            self.tiles[cv_id] = tile
        self.holder.addWidget(self.host)
        self._selected = [cv_id for cv_id in self._selected if cv_id in self.tiles]
        if self._current not in self.tiles:
            self._current = self._selected[0] if self._selected else (self.shown[0] if self.shown else "")
        self._set_current(self._current)
        self._update_chrome()
        self._want_thumbnails()
        if focus_id in self.tiles:
            self.tiles[focus_id].setFocus()
            self._set_current(focus_id)

    # -- thumbnails
    def _want_thumbnails(self) -> None:
        if self.thumbs is not None and self.view == cv_library.VIEW_GRID and self.isVisible():
            self.thumbs.want(self.shown)

    def _thumbnail_ready(self, cv_id: str) -> None:
        tile = self.tiles.get(cv_id)
        if tile is not None and self.thumbs is not None:
            tile.set_thumbnail(self.thumbs.pixmap(cv_id))

    def _fit_bars(self) -> None:
        """The toolbar and the bar of the selection wrap onto several lines in a narrow window: a box layout does not
        ask a wrapping layout how tall it needs to be for its width, so it is told."""
        width = self.width()
        for frame in (self.toolbar, self.bar):
            layout = frame.layout()
            if layout is not None and width > 0 and not frame.isHidden():
                frame.setFixedHeight(layout.totalHeightForWidth(width))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_bars()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._fit_bars()
        if self.thumbs is not None:
            self.thumbs.pause("hidden", False)
        self._want_thumbnails()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        if self.thumbs is not None:
            self.thumbs.pause("hidden", True)

    # -- keyboard
    def focus_widgets(self) -> list[QWidget]:
        """What the Tab key goes through, in reading order: the toolbar, the tile that has the Tab key, the actions of
        the selection, the CVs of other languages."""
        widgets: list[QWidget] = [self.new_button, self.search, self.sort_box, *self.view_buttons.values()]
        widgets += [
            box
            for box in (
                self.type_filter,
                self.origin_filter,
                self.language_filter,
                self.layout_filter,
                self.quality_filter,
            )
            if not box.isHidden()
        ]
        if not self.reset_button.isHidden():
            widgets.append(self.reset_button)
        if self._current in self.tiles:
            widgets.append(self.tiles[self._current])
        if not self.bar.isHidden():
            widgets += [button for button in self.bar_buttons if button.isEnabled()]
        for frame in self.other_rows:
            widgets += frame.findChildren(QPushButton)
        return widgets

    def _neighbour(self, cv_id: str, key: int) -> str:
        order = self.shown
        index = order.index(cv_id)
        if key == Qt.Key.Key_Home:
            return order[0]
        if key == Qt.Key.Key_End:
            return order[-1]
        horizontal = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}
        vertical = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}
        if self.view == cv_library.VIEW_LIST:
            step = horizontal.get(Qt.Key(key)) or vertical.get(Qt.Key(key), 0)
            return order[max(0, min(len(order) - 1, index + step))]
        if key in horizontal:
            return order[max(0, min(len(order) - 1, index + horizontal[Qt.Key(key)]))]
        here = self.tiles[cv_id].geometry()
        tops = sorted({tile.geometry().top() for tile in self.tiles.values()})
        row = tops.index(here.top()) + vertical.get(Qt.Key(key), 0)
        if not 0 <= row < len(tops):
            return cv_id
        same_row = [other for other in order if self.tiles[other].geometry().top() == tops[row]]
        return min(same_row, key=lambda other: abs(self.tiles[other].geometry().center().x() - here.center().x()))

    def _on_key(self, cv_id: str, event: QKeyEvent) -> None:
        key, mods = event.key(), event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)
        moves = (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Home, Qt.Key.Key_End)
        if alt and key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            if cv_library.can_reorder(self.filters, self.sort):
                chosen = self.selection() if cv_id in self._selected else [cv_id]
                self.shift_requested.emit(chosen, -1 if key == Qt.Key.Key_Up else 1)
        elif key in moves:
            target = self._neighbour(cv_id, key)
            if shift:
                self._select(cv_library.span(self.shown, self._anchor or cv_id, target))
            elif not ctrl:
                self._select([target])
                self._anchor = target
            self._focus_tile(target)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.open_requested.emit(cv_id)
        elif key == Qt.Key.Key_F2:
            self.rename_requested.emit(cv_id)
        elif key == Qt.Key.Key_Delete:
            chosen = self.selection() if cv_id in self._selected else [cv_id]
            if len(chosen) < self.total:
                self.delete_requested.emit(chosen)
        elif key == Qt.Key.Key_A and ctrl:
            self._select(self.shown)
        elif key == Qt.Key.Key_Escape:
            self._select([])
        elif key == Qt.Key.Key_Space:
            self._on_pressed(
                cv_id, Qt.KeyboardModifier.ControlModifier if self._selected else Qt.KeyboardModifier.NoModifier
            )
        else:
            event.ignore()
            return
        event.accept()

    def _focus_tile(self, cv_id: str) -> None:
        self._set_current(cv_id)
        tile = self.tiles[cv_id]
        tile.setFocus(Qt.FocusReason.ShortcutFocusReason)
        widget = tile.parentWidget()
        while widget is not None and not isinstance(widget, QScrollArea):
            widget = widget.parentWidget()
        if isinstance(widget, QScrollArea):
            widget.ensureWidgetVisible(tile, 0, 24)

    # -- the menu of a CV
    def _menu(self, cv_id: str, where: QPoint) -> None:
        self._build_menu(cv_id).exec(where)

    def _build_menu(self, cv_id: str) -> QMenu:
        if cv_id not in self._selected:
            self._select([cv_id])
            self._anchor = cv_id
        self._set_current(cv_id)
        menu = QMenu(self)
        for action in (self.act_open, self.act_rename, self.act_duplicate, self.act_preview, self.act_export):
            menu.addAction(self._with_keys(action))
        menu.addMenu(self.type_menu)
        menu.addSeparator()
        menu.addAction(self._with_keys(self.act_delete))
        return menu

    def _with_keys(self, action: QAction) -> QAction:
        """The same action, its keys written next to its name (the keys themselves belong to the tiles)."""
        keys = str(action.data() or "")
        shown = QAction(action.icon(), f"{action.text()}\t{keys}" if keys else action.text(), self)
        shown.setEnabled(action.isEnabled())
        shown.setToolTip(action.toolTip())
        shown.triggered.connect(action.trigger)
        return shown

    # -- drag and drop
    def dragged(self, mime: QMimeData) -> list[str] | None:
        """The ids that `mime` carries when it is a drag of this very library and reordering is on, else None."""
        if not mime.hasFormat(MIME) or not cv_library.can_reorder(self.filters, self.sort):
            return None
        try:
            payload = json.loads(str(mime.data(MIME).data(), "utf-8"))
        except (ValueError, RecursionError):
            return None
        ids = payload.get("ids") if isinstance(payload, dict) and payload.get("page") == id(self) else None
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i in self._cvs for i in ids):
            return None
        return list(ids)

    def _start_drag(self, cv_id: str) -> None:
        if not cv_library.can_reorder(self.filters, self.sort) or cv_id not in self.tiles:
            return
        if cv_id not in self._selected:
            self._select([cv_id])
        ids = self.selection()
        mime = QMimeData()
        mime.setData(MIME, json.dumps({"page": id(self), "ids": ids}).encode())
        drag = QDrag(self.tiles[cv_id])
        drag.setMimeData(mime)
        picture = self.tiles[cv_id].grab()
        if len(ids) > 1:
            painter = QPainter(picture)
            painter.setBrush(Qt.GlobalColor.black)
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(QRect(8, 8, 60, 22), Qt.AlignmentFlag.AlignCenter, f"{len(ids)} CV")
            painter.end()
        drag.setPixmap(picture.scaledToWidth(min(picture.width(), 220), Qt.TransformationMode.SmoothTransformation))
        drag.setHotSpot(QPoint(20, 20))
        self._dragging = ids
        for key in ids:
            if key in self.tiles:
                self.tiles[key].set_dragging(True)
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            for key in self._dragging:
                if key in self.tiles:
                    self.tiles[key].set_dragging(False)
            self._dragging = []
            self._hide_drop_line()
            if self.host is not None:
                self.host.end()

    def _target(self, point: QPoint) -> str | None:
        """The CV a drop at `point` (host coordinates) goes before: None means at the end of the list."""
        for cv_id in self.shown:
            area = self.tiles[cv_id].geometry()
            if self.view == cv_library.VIEW_LIST:
                if point.y() < area.center().y():
                    return cv_id
            elif point.y() < area.top() or (point.y() <= area.bottom() and point.x() < area.center().x()):
                return cv_id
        return None

    def _drag_over(self, point: QPoint) -> None:
        before = self._target(point)
        self._drop_before = before
        if not self.shown:
            return
        if self.view == cv_library.VIEW_LIST:
            area = self.tiles[before or self.shown[-1]].geometry()
            y = area.top() - 3 if before else area.bottom() + 3
            self.drop_line.setGeometry(0, max(0, y - 2), self.host.width() if self.host else 0, 4)
        else:
            area = self.tiles[before or self.shown[-1]].geometry()
            x = area.left() - GRID_GAP // 2 if before else area.right() + GRID_GAP // 2
            self.drop_line.setGeometry(max(0, x - 2), area.top(), 4, area.height())
        self.drop_line.show()
        self.drop_line.raise_()

    def _hide_drop_line(self) -> None:
        self._drop_before = None
        if self.host is not None:
            self.drop_line.hide()

    def _dropped(self, point: QPoint, ids: list[str]) -> None:
        before = self._target(point)
        self._hide_drop_line()
        self.move_requested.emit(ids, before or "")


@dataclass(frozen=True)
class NewCv:
    """What the new-CV dialog asked for."""

    name: str
    language: str  # code of the library the CV is written in (fixed once created)
    mode: str  # START_BLANK or START_COPY
    source: str  # id of the CV to copy (START_COPY only, a CV of the same language)
    style: str
    columns: int


class CvNameDialog(QDialog):
    """Asks for the name of a CV (renaming). The accept button stays disabled while the name is not valid, and the
    reason is written under the field. `others` are the names of the other CVs (a name must be new)."""

    def __init__(
        self,
        parent: QWidget | None,
        *,
        title: str,
        others: Sequence[str],
        name: str = "",
        accept_text: str = "Renommer",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(WIDTH)
        self._others = list(others)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        heading = QLabel(title)
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText("Par exemple : Développeur web")
        self.name_edit.setMaxLength(cv_manager.NAME_MAX_LENGTH + 20)  # a longer name is refused with a reason
        self.name_edit.setAccessibleName("Nom du CV")
        layout.addWidget(labeled("Nom du CV", self.name_edit, "Ce nom ne sert qu’à vous y retrouver."))
        self.problem = QLabel()
        self.problem.setObjectName("error")
        self.problem.setWordWrap(True)
        self.problem.setAccessibleName("Problème avec ce nom")
        self.problem.hide()
        layout.addWidget(self.problem)
        self._build_options(layout)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        self.cancel_button = QPushButton("Annuler")
        self.cancel_button.clicked.connect(self.reject)
        self.accept_button = QPushButton(accept_text)
        self.accept_button.setObjectName("primary")
        self.accept_button.setDefault(True)
        self.accept_button.clicked.connect(self.accept)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.accept_button)
        layout.addLayout(buttons)
        self.name_edit.textChanged.connect(lambda _text: self._check(show=True))
        self.name_edit.returnPressed.connect(self._enter)
        self._check(show=False)
        # Hints that wrap are squeezed by a dialog sized from the unwrapped hint: take the height they need at this width.
        self.setMinimumHeight(max(layout.totalHeightForWidth(WIDTH), self.sizeHint().height()))
        self.resize(WIDTH, self.minimumHeight())
        self.name_edit.selectAll()
        self.name_edit.setFocus()

    def _build_options(self, layout: QVBoxLayout) -> None:
        """What a subclass adds between the name and the buttons."""

    def _check(self, show: bool) -> bool:
        reason = cv_manager.name_problem(self.name_edit.text(), self._others)
        self.problem.setText(reason if reason and show else "")
        self.problem.setVisible(bool(reason and show))
        self.name_edit.setProperty("invalid", bool(reason and show))
        repolish(self.name_edit)
        self.accept_button.setEnabled(reason is None)
        return reason is None

    def _enter(self) -> None:
        if self._check(show=True):
            self.accept()

    def name(self) -> str:
        return cv_manager.clean_name(self.name_edit.text())


class NewCvDialog(CvNameDialog):
    """The new CV: its name, its language (fixed afterwards), its visual model, and how it starts (empty, or a copy of
    a CV of the same language).

    `languages` are the libraries a CV can be written in, [(code, name)] (archived ones are not offered); `sources`
    is {language code: {CV id: name}}, the CVs that can be copied.
    """

    def __init__(
        self,
        parent: QWidget | None,
        *,
        others: Sequence[str],
        languages: Sequence[tuple[str, str]],
        language: str = "",
        sources: Mapping[str, Mapping[str, str]] | None = None,
        source: str = "",
    ) -> None:
        self._languages = list(languages)
        self._language = language
        self._sources = {code: dict(found) for code, found in (sources or {}).items()}
        self._source = source
        super().__init__(parent, title="Nouveau CV", others=others, accept_text="Créer le CV")

    def _build_options(self, layout: QVBoxLayout) -> None:
        self.language_combo = Combo()
        for code, label in self._languages:
            self.language_combo.addItem(label, code)
        self.language_combo.setCurrentIndex(max(0, self.language_combo.findData(self._language)))
        self.language_combo.setAccessibleName("Langue du CV (définitive)")
        layout.addWidget(labeled("Langue du CV", self.language_combo, LANGUAGE_HINT))
        self.style_choice = Choice(tuple(appearance_model.STYLES.items()), "Modèle du CV", appearance_model.STYLE_NOTES)
        self.style_choice.set_value(appearance_model.DEFAULT_STYLE)
        self.columns_choice = Choice(
            tuple((str(count), text) for count, text in COLUMN_TEXTS.items()), "Colonnes du CV"
        )
        self.columns_choice.set_value(str(appearance_model.DEFAULT_COLUMNS))
        look = QWidget()
        column = QVBoxLayout(look)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        column.addWidget(self.style_choice)
        column.addWidget(self.columns_choice)
        layout.addWidget(labeled("Modèle visuel", look, LOOK_HINT))
        self.start = Choice(STARTS, "Départ du nouveau CV", START_TIPS)
        self.source_combo = Combo()
        self.source_combo.setAccessibleName("CV à dupliquer")
        self.start_hint = muted("")
        layout.addWidget(labeled("Comment commence-t-il ?", self.start))
        layout.addWidget(self.source_combo)
        layout.addWidget(self.start_hint)
        self.start.changed.connect(self._start_changed)
        self.language_combo.currentIndexChanged.connect(lambda _=0: self._language_changed())
        self._language_changed()

    def _language_changed(self) -> None:
        """Only the CVs of the chosen language can be copied: the list follows the language."""
        found = self._sources.get(self.language(), {})
        self.source_combo.clear()
        for cv_id, label in found.items():
            self.source_combo.addItem(label, cv_id)
        index = self.source_combo.findData(self._source)
        self.source_combo.setCurrentIndex(max(0, index))
        self.start.buttons[START_COPY].setEnabled(bool(found))
        if not found:
            self.start.set_value(START_BLANK)
        self._start_changed()

    def _start_changed(self) -> None:
        copying = self.mode() == START_COPY
        self.source_combo.setVisible(copying)
        has_copies = self.start.buttons[START_COPY].isEnabled()
        self.start_hint.setText(START_TIPS[self.mode()] + " " + (COPY_LIMIT if has_copies else NO_COPY))

    def language(self) -> str:
        return str(self.language_combo.currentData() or "")

    def mode(self) -> str:
        return self.start.value()

    def source(self) -> str:
        return str(self.source_combo.currentData() or "") if self.mode() == START_COPY else ""

    def result_choice(self) -> NewCv:
        return NewCv(
            self.name(),
            self.language(),
            self.mode(),
            self.source(),
            self.style_choice.value(),
            int(self.columns_choice.value()),
        )
