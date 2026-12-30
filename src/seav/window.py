"""The editor window: a sidebar of five spaces (Accueil, Mon profil, Mes CV, Apparence, Exports), the preview, the status."""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import time
import webbrowser
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QDesktopServices,
    QKeyEvent,
    QKeySequence,
    QResizeEvent,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenuBar,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import (
    __version__,
    appearance_model,
    backups,
    checks,
    concurrency,
    coverage,
    crop_dialog,
    cv_library,
    cv_manager,
    data_package,
    density,
    document,
    docx_export,
    engine,
    example_cleanup,
    generation_prefs,
    image_tools,
    images,
    model,
    profile_import,
    profile_markdown,
    progress,
    recovery,
    suivi,
    theme,
    themes,
    workspace,
)
from .appearance import AppearancePage
from .assistant_dialogs import ConfirmDialog
from .cleanup_dialog import CleanupDialog
from .cv_editor import CVEditor, info_card
from .cv_list import START_COPY, CVListPage, CvNameDialog, NewCv, NewCvDialog, OtherCv
from .data_dialogs import RestoreDialog
from .export import ExportController
from .exports_history import list_exports, list_pdfs
from .exports_page import ExportRequest, ExportsPage
from .generation_dialog import GenerationDialog
from .history import History
from .home import Attention, HomePage, RecentCv
from .import_dialog import ImportDialog
from .library_controller import LibraryController
from .library_dialogs import LibrarySelector
from .look_panel import BASE, AppearanceSpace, CVLookPanel
from .optimize_dialog import OptimizeDialog
from .pdf_engine import PdfRenderer
from .preview import PreviewInput, PreviewPage, remove_stale_folders
from .profile_editors import SPACE_COMMON, SPACE_LIBRARY, ProfileEditor, ProfileError
from .quality_panel import PanelSection, QualityBadge, QualityPanel
from .side_preview import PreviewSplit
from .theme_controller import ThemeController
from .thumbnails import Thumbnails
from .translation_controller import TranslationController
from .widgets import CheckBox, Combo, ElidedLabel, OceanWindow, muted, repolish

HOME, PROFILE, CVS, APPEARANCE, EXPORTS, PREVIEW = "accueil", "profil", "cvs", "apparence", "exports", "apercu"
SIDEBAR_WIDTH = 224
SIDEBAR_COLLAPSED = 70  # icons only
NARROW_WIDTH = 960  # below this window width the status line has a row of its own; above it, it shares the buttons' row
HISTORY_DELAY = 600  # ms of quiet after an edit before it becomes one undo step
TAB_ORDER_DELAY = 250  # ms of quiet after an edit of the profile before the tab order is made again
FOLLOW_DELAY = 250  # ms of quiet after an edit of the profile before the CVs are made to agree with it
CV_HELP = [
    "Cliquez sur l’œil pour masquer un élément dans ce CV : il n’est pas effacé, rouvrez l’œil pour le remettre.",
    "Pour changer l’ordre : glissez une ligne par sa poignée, ou appuyez sur Alt+Haut / Alt+Bas, ou utilisez les flèches.",
    "Par défaut le CV graphique et le CV ATS affichent la même sélection ; « Choisir autrement pour le CV ATS » "
    "donne au CV ATS la sienne.",
    "Un nouveau projet, une nouvelle catégorie de compétences ou une nouvelle mission arrive ici masqué, "
    "jusqu’à ce que vous l’affichiez ; une nouvelle formation, langue ou expérience est affichée.",
]
CV_LIST_PAGE, CV_EDIT_PAGE = "cvs-liste", "cv-modifier"
WELCOME = "Bienvenue ! Commencez par votre profil."
PREVIEW_SHOWN = "Votre CV tel qu’il sera exporté, même non enregistré : il se met à jour tout seul."
DATA_EXPORTS = "exports-donnees"  # where « Exporter toutes mes données » writes its .zip (in the workspace)
DEMO_TEXT = "Mode démonstration : vos données ne sont pas touchées."
OPEN_FOLDER_FROM = 3  # more PDFs than this after an export: the folder opens instead of every file
QUALITY_DELAY = 400  # ms of quiet after an edit before the quality checks are redone
THUMBNAIL_REVISION = 1  # raise it when a thumbnail is drawn differently: the cached ones are then drawn again
EXTERNAL_CHECK_MS = 2000  # how often the window looks whether another program (an assistant) changed the files
EXTERNAL_WHILE_EDITING = (
    "Un assistant ou un autre programme a modifié vos fichiers : enregistrez pour choisir entre recharger et écraser."
)
EXPORT_FORMATS: dict[str, tuple[str, ...]] = {  # a format of the Exports page -> the formats of the findings it shows
    "graphique": (checks.TOUS, checks.GRAPHIQUE),
    "ats": (checks.TOUS, checks.ATS),
    "word": (checks.TOUS, checks.ATS),  # the Word file holds the ATS content: its findings are the ATS ones
}
NO_CV_HERE = "Aucun CV à utiliser : créez-en un dans Mes CV."
CHOOSE_CV = "Choisissez un CV pour lancer les contrôles."
CHOOSE_FORMAT = "Choisissez au moins un format pour lancer les contrôles."
CHECKING = "vérification en cours…"
HALF_TYPED = "terminez d’abord la saisie en cours (le profil est incomplet), puis les contrôles reprennent."
NOT_MEASURED = (
    "La mise en page (nombre de pages, débordements) de {names} n’a pas encore été mesurée : ouvrez son aperçu pour la "
    "vérifier. L’export la vérifie de toute façon et refuse un CV qui déborde."
)


def describe_any(error: Exception) -> str:
    return document.describe_write_error(error) if isinstance(error, OSError) else str(error)


@dataclass(frozen=True)
class Space:
    key: str
    nav: str
    title: str
    subtitle: str
    accent: str


SPACES = (
    Space(HOME, "Accueil", "Accueil", "Où j’en suis et ce qu’il me reste à faire.", theme.ACCENT_INFO),
    Space(
        PROFILE,
        "Mon profil",
        "Mon profil",
        "Mes informations communes, puis mes textes dans chaque langue.",
        theme.ACCENT_INFO,
    ),
    Space(
        CVS,
        "Mes CV",
        "Mes CV",
        "Pour chaque CV, je choisis ce qu’il affiche, dans quel ordre et avec quelle présentation.",
        theme.ACCENT_CV,
    ),
    Space(
        APPEARANCE,
        "Apparence",
        "Apparence",
        "Pour chaque CV : modèle, bannière, photo, couleurs, texte et marges.",
        theme.ACCENT_LOOK,
    ),
    Space(
        EXPORTS,
        "Exports",
        "Exports",
        "Je crée mes PDF et mes fichiers Word, et je retrouve ceux que j’ai déjà faits.",
        theme.ACCENT_OUT,
    ),
)
# the ReefKit illustration of each page (reef-design/assets/nav-icons) or, when the suite has none, a line icon
NAV_ICONS = {
    HOME: "home",
    PROFILE: "profiles",
    CVS: "document",
    APPEARANCE: "layers",
    EXPORTS: "download",
    PREVIEW: "eye",
}
PREVIEW_SPACE = Space(
    PREVIEW,
    "Aperçu",
    "Aperçu",
    "Mon CV tel qu’il sera exporté : graphique, ATS, ou les deux côte à côte.",
    theme.ACCENT_CV,
)


def page_header(spec: Space, compact: bool = True) -> QWidget:
    """The title of a space on a slim panel: the subtitle sits beside it (under it when `compact` is False)."""
    holder = QFrame()  # a panel: the title stays readable whatever the picture behind the window shows
    holder.setObjectName("pageHeader")
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(14, 6 if compact else 12, 14, 6 if compact else 12)
    layout.setSpacing(12)
    bar = QFrame()
    bar.setFixedWidth(5)
    bar.setStyleSheet(f"background: {spec.accent}; border-radius: 2px;")
    texts = QVBoxLayout()
    texts.setSpacing(2)
    title = QLabel(spec.title)
    title.setObjectName("pageTitle")
    title.setWordWrap(not compact)
    texts.addWidget(title)
    subtitle = muted(spec.subtitle, "subtitle")
    layout.addWidget(bar)
    if compact:
        layout.addLayout(texts)
        layout.addWidget(subtitle, 1, Qt.AlignmentFlag.AlignVCenter)
    else:
        texts.addWidget(subtitle)
        layout.addLayout(texts, 1)
    return holder


class MainWindow(OceanWindow):
    def __init__(self, notice: str = "") -> None:
        super().__init__()
        self.demo = workspace.is_demo(engine.ROOT)  # a throw-away workspace: bannered, never the real files
        self.switch_request: str | None = None  # "demo", "real" or "reload": __main__ opens the next window (see there)
        self.next_notice = ""  # said in the status line of that next window
        self._leaving = False  # the window closes to be replaced: no question about unsaved edits (already asked)
        self.setWindowTitle(theme.WINDOW_TITLE + (" — démonstration" if self.demo else ""))
        self.setWindowIcon(theme.app_icon())
        screen = QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else None
        width, height, minimum_height = 1240, 860, 600
        if available is not None:  # a small or zoomed screen must still show the whole window, buttons included
            width, height = min(width, available.width() - 40), min(height, available.height() - 60)
            minimum_height = max(420, min(minimum_height, available.height() - 40))
        self.setMinimumSize(900, minimum_height)
        self.resize(max(900, width), max(minimum_height, height))

        # `base` is the v2 model as loaded or last saved; the profile lives in the profile editor, the CVs (in the order
        # of the list) in `cvs`, which the CV editor changes in place. Raises ModelError / FormatVersionError (French
        # messages) before anything is shown.
        # `saved` is the whole workspace as on disk (every library, every CV); `base` its view of the library being
        # edited. The window keeps EVERY library in memory (ADR 0014): `common` (with the registry of libraries) and
        # `libs` ({code: document}, the entry of the library being edited is only as good as the last switch: the live
        # one is in the profile editor), `cvs` (the CVs of the edited library) and `other_cvs` (those of the others).
        self.saved: model.Workspace = document.load_all(engine.ROOT)
        self.library_code: str = model.default_library(self.saved.common) or next(iter(self.saved.libraries))
        self.base: dict[str, Any] = document.view(self.saved, self.library_code)
        self.common: dict[str, Any] = copy.deepcopy(self.saved.common)
        self.libs: dict[str, dict[str, Any]] = copy.deepcopy(self.saved.libraries)
        self.other_cvs: dict[str, dict[str, Any]] = copy.deepcopy(
            {cv_id: cv for cv_id, cv in self.saved.cvs.items() if cv["langue"] != self.library_code}
        )
        self.library_ctl = LibraryController(self)  # the actions on the libraries (menu, selector, dialogs)
        self.translation_ctl = TranslationController(self)  # the versions of an element in other languages
        self.images = images.ImageStore(engine.ROOT)  # the pictures of the session: written to images/ at the save
        profile = copy.deepcopy(self.base["profile"])
        self.cvs: dict[str, dict[str, Any]] = copy.deepcopy(self.base["cvs"])
        self._synced: dict[str, Any] = copy.deepcopy(profile)  # the profile the CVs were last made to agree with
        self._baseline = cv_manager.item_ids(profile)  # what the profile held when the window opened ("new" items)
        self._open_cv: str | None = None  # the CV the editor shows (None: the list)
        self._editor_stale = False  # the CVs followed the profile while the editor was out of sight
        migrated, workspace.last_migration = workspace.last_migration, None  # the notice is shown once
        theme_text = (engine.ROOT / "styles/theme.css").read_text(encoding="utf-8")
        self.dirty = False
        self._restoring = False  # true while undo or redo rebuilds the pages: those changes are not new edits
        self._history_timer = QTimer(self)
        self._history_timer.setSingleShot(True)
        self._history_timer.setInterval(HISTORY_DELAY)
        self._history_timer.timeout.connect(self._commit_history)
        self._tab_timer = QTimer(self)
        self._tab_timer.setSingleShot(True)
        self._tab_timer.setInterval(TAB_ORDER_DELAY)
        self._tab_timer.timeout.connect(self._fix_tab_order)
        self._follow_timer = QTimer(self)
        self._follow_timer.setSingleShot(True)
        self._follow_timer.setInterval(FOLLOW_DELAY)
        self._follow_timer.timeout.connect(self._follow_profile)
        self._quality_timer = QTimer(self)
        self._quality_timer.setSingleShot(True)
        self._quality_timer.setInterval(QUALITY_DELAY)
        self._quality_timer.timeout.connect(self._refresh_quality)
        self._edit_stamp = (
            0  # changes with every edit: a measure of the layout is only good for the stamp it was taken at
        )
        self._input_stamp = 0  # the stamp when the preview last read the documents
        self._thumbnail_theme: tuple[int, str] = (-1, "")  # (stamp, theme text) the thumbnails were last drawn with
        self._measures: dict[tuple[str, str], tuple[checks.Measurement, int]] = {}  # (CV id, format) -> (layout, stamp)
        self._verified: list[str] = []  # "Vérifié : …" of the PDFs of the running export
        self._notice_dismissed = False  # « Plus tard » on the Accueil notice about examples: until the next launch
        self.busy = False
        self.pdf_renderer = PdfRenderer(self)  # the web page is only created at the first PDF
        self._export: ExportController | None = None
        self._export_documents: dict[str, dict[str, Any]] = {}  # the CVs of the export under way, as typed
        self._request = ExportRequest([], (), False)  # what the export under way was asked
        self._queue: list[tuple[str, list[tuple[Path, str | None]]]] = []  # CVs still to print: (cv id, jobs)
        self._printed: list[Path] = []
        self._printing = 0  # CVs of the running export
        self._current_cv = ""  # the CV being printed
        self.pages: dict[
            str, QScrollArea
        ] = {}  # every page that scrolls: CV list and editor, Accueil, Apparence, Exports
        self.spaces: dict[str, QWidget] = {}
        self.nav_buttons: dict[str, QPushButton] = {}
        self._clean_interrupted_exports()
        remove_stale_folders()

        self._autosave_on = recovery.autosave_enabled(engine.ROOT)
        self._autosaved_stamp = -1  # the edit stamp of the last draft written
        self._autosave_timer = QTimer(self)  # while edits go on, a draft at least this often
        self._autosave_timer.setInterval(recovery.INTERVAL_MS)
        self._autosave_timer.timeout.connect(self.autosave_now)
        self._idle_timer = QTimer(self)  # ... and shortly after the last edit
        self._idle_timer.setSingleShot(True)
        self._idle_timer.setInterval(recovery.IDLE_MS)
        self._idle_timer.timeout.connect(self.autosave_now)
        self._autosave_timer.start()

        # The local API (assistants, through ReefKit Tools) may write the files while this window is open: the revision
        # of the files at load time tells whether somebody did (see `concurrency`).
        self._disk_revision = concurrency.revision(engine.ROOT)
        self._external_told = ""  # the revision the user was told about while editing (once per change)
        self._external_timer = QTimer(self)
        self._external_timer.setInterval(EXTERNAL_CHECK_MS)
        self._external_timer.timeout.connect(self._check_external)
        if not self.demo:
            self._external_timer.start()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.setMenuBar(self._build_menu_bar())
        body = QVBoxLayout()
        body.setContentsMargins(14, 12, 14, 14)
        body.setSpacing(12)
        root.addLayout(body, 1)
        if self.demo:
            body.addWidget(self._build_demo_banner())
        outer = QHBoxLayout()
        outer.setSpacing(14)
        body.addLayout(outer, 1)
        outer.addWidget(self._build_sidebar())
        right = QVBoxLayout()
        right.setSpacing(12)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        right.addWidget(self._build_dock())
        outer.addLayout(right, 1)

        self.profile_editor = ProfileEditor(copy.deepcopy(profile))
        self.selector = LibrarySelector()
        self.selector.selected.connect(self._language_chosen)
        self.selector.common_selected.connect(lambda: self.profile_editor.set_space(SPACE_COMMON))
        self.selector.manage_requested.connect(self.library_ctl.open_manage)
        self.profile_editor.space_changed.connect(self._space_changed)
        self.profile_editor.space_changed.connect(lambda _space: QTimer.singleShot(0, self._fix_tab_order))
        self.profile_editor.space_requested.connect(self.profile_editor.set_space)
        self.profile_editor.default_library_requested.connect(self.library_ctl.set_default)
        self.profile_editor.confirmations_requested.connect(self.open_confirmations)
        self.profile_editor.translation_info = self.translation_ctl.info
        self.profile_editor.chip_moved.connect(
            lambda chip, source, target, before: cv_manager.chip_moved(self.cvs, chip, source, target, before)
        )
        self.profile_editor.translation_requested.connect(self.translation_ctl.request)
        self.profile_editor.changed.connect(self._profile_changed)
        self.profile_editor.notice.connect(self.set_status)
        self.profile_editor.show_in_cvs.connect(self._show_rubrique_in_cvs)
        self.profile_editor.photo_requested.connect(self.choose_photo)
        self.profile_editor.picture_source = self.images.get
        self.preview_page = PreviewPage(self._preview_input, parent=self)
        self.preview_page.focus_changed.connect(self._fix_tab_order)
        self.preview_page.quality_changed.connect(self._preview_settled)
        self.preview_page.after = self.preview_button  # Tab leaves the preview for the actions
        self.appearance = AppearancePage(theme_text)
        self.appearance.changed.connect(self.mark_dirty)
        self.look_panel = CVLookPanel(
            lambda: self.cvs,
            self._base_colors,
            self._base_scales,
            lambda: bool(self.profile_editor.photo_id()),
            self.images.get,
        )
        self.look_panel.changed.connect(self.mark_dirty)
        self.look_panel.optimize_requested.connect(self.optimize_layout)
        self.look_panel.restore_requested.connect(self.restore_layout)
        self._layout_before: dict[str, dict[str, Any]] = {}  # per CV, the density and page limit before an optimisation
        self.preview_page.optimize_requested.connect(self.optimize_layout)
        self.look_panel.banner_image_requested.connect(self.choose_banner_image)
        self.look_panel.photo_page_requested.connect(lambda: self.goto(PROFILE, "identite"))
        self.look_space = AppearanceSpace(self.appearance, self.look_panel)
        self.look_space.apply_all_requested.connect(self.apply_look_to_all)
        self.look_space.reset_requested.connect(self.reset_look)
        self.themes_ctl = ThemeController(self)
        self.look_space.gallery.action_requested.connect(self.themes_ctl.action)
        self.look_space.gallery.command_requested.connect(self.themes_ctl.command)
        for signal in (self.look_space.cv_chosen, self.look_panel.changed, self.look_space.refreshed):
            signal.connect(lambda *_: self.themes_ctl.refresh_state())
        self.look_space.set_cvs(self.cv_names)
        self.themes_ctl.reload()
        self.home = HomePage()
        self.home.go.connect(self.goto)
        self.home.preview_requested.connect(self.preview)
        self.home.export_requested.connect(lambda: self.show_page(EXPORTS))
        self.home.ai_requested.connect(self.import_profile)
        self.home.cleanup_requested.connect(self.clean_examples)
        self.home.cleanup_dismissed.connect(self._dismiss_cleanup_notice)
        self.home.cv_open_requested.connect(self.show_cv)
        self.home.new_cv_requested.connect(self.new_cv)
        self.home.attention_requested.connect(self._attention_requested)
        self.exports_page = ExportsPage(cv_manager.names(self._all_cvs()), self._language_note(), self._cv_languages())
        self.exports_page.export_requested.connect(self.export)
        self.exports_page.save_requested.connect(self.save)
        self.exports_page.folder_requested.connect(lambda: self.open_path(engine.ROOT / "output"))
        self.exports_page.open_requested.connect(self.open_path)
        self.exports_page.reveal_requested.connect(lambda path: self.open_path(path.parent))
        self.exports_page.quality.jump_requested.connect(self.jump_to)
        self.exports_page.selection_changed.connect(self._quality_soon)
        self._add_space(HOME, self._scroll_page(HOME, self.home))
        self._add_space(PROFILE, self._build_profile_space())
        self._add_space(CVS, self._build_cv_space())
        self.look_split = PreviewSplit(self._scroll_page(APPEARANCE, self.look_space, SPACES[3]))
        self._add_space(APPEARANCE, self.look_split)
        self._add_space(EXPORTS, self._scroll_page(EXPORTS, self._build_exports_space()))
        right.addWidget(self.exports_page.footer, 0, Qt.AlignmentFlag.AlignLeft)  # in place of the dock, on that page
        self.exports_page.footer.hide()
        self._add_space(PREVIEW, self._build_preview_space())
        self.version_combo.currentIndexChanged.connect(lambda _=0: self.preview_page.changed())
        self.final_box.toggled.connect(lambda _=False: self.preview_page.changed())
        self._side_wanted = bool(recovery.ui_pref(engine.ROOT, "apercu_lateral", False))
        self._side_width = int(recovery.ui_pref(engine.ROOT, "apercu_lateral_largeur", 0) or 0)
        for split in (self.cv_split, self.look_split):
            split.hide_requested.connect(lambda: self.set_side_preview(False))
            split.width_changed.connect(self._remember_side_width)
        for button in (self.cv_side_button, self.look_space.side_button):
            button.toggled.connect(lambda checked: self.set_side_preview(checked))
        self.look_space.cv_chosen.connect(lambda _cv: self._place_preview())
        self.set_side_preview(self._side_wanted, remember=False)
        self.show_page(HOME)
        self.set_status(WELCOME)
        if notice:
            self.set_status(notice, "success")
        if migrated is not None:
            self.set_status(migrated.message, "success")
        adopted, workspace.last_adoption = workspace.last_adoption, None  # said once, like the migration
        if adopted is not None:
            self.set_status(adopted.message, "success")
        self.library_ctl.refresh_views()
        self._history = History(self._snapshot(), same=self._same_state)
        self._saved = self._history.current  # the state on disk, to tell whether an undo brings us back to it
        self._update_history_actions()

        if app := QApplication.instance():
            app.installEventFilter(self)  # Enter presses a focused button, as Space does
        QShortcut(QKeySequence.StandardKey.Save, self).activated.connect(self._shortcut_save)
        QShortcut(QKeySequence("Ctrl+P"), self).activated.connect(self._shortcut_preview)
        self._fix_tab_order()
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # the window starts focused: no ring on the first button
        self.setFocus()

    @property
    def cv_names(self) -> dict[str, str]:
        """{cv id: name shown}, in the order of the CV list."""
        return cv_manager.names(self.cvs)

    @property
    def cv_ids(self) -> list[str]:
        return list(self.cvs)

    @property
    def all_cv_names(self) -> dict[str, str]:
        """{cv id: name shown} of the CVs of EVERY language, in the order of the list; as soon as one is not written in
        the language on screen, the language is said after each name (Aperçu and Exports choose among all of them)."""
        everything = self._all_cvs()
        names = cv_manager.names(everything)
        if {cv["langue"] for cv in everything.values()} <= {self.library_code}:
            return names
        labels = self._library_labels()
        return {
            cv_id: f"{name} · {labels.get(everything[cv_id]['langue'], everything[cv_id]['langue'])}"
            for cv_id, name in names.items()
        }

    @property
    def profile(self) -> dict[str, Any]:
        """The profile (v2) as it is in the profile editor, saved or not."""
        return self.profile_editor.profile(strict=False)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Enter or Return on a focused button of this window presses it (Qt only does so for Space outside dialogs)."""
        if (
            isinstance(event, QKeyEvent)
            and event.type() == QEvent.Type.KeyPress
            and isinstance(watched, QAbstractButton)
            and watched.window() is self
            and watched.isEnabled()
            and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        ):
            watched.click()
            return True
        return super().eventFilter(watched, event)

    # -- construction
    def _action(self, text: str, slot: Callable[[], Any]) -> QAction:
        action = QAction(text, self)
        action.triggered.connect(slot)
        return action

    def _build_menu_bar(self) -> QMenuBar:
        """The usual menu bar under the system title bar: Fichier, Édition, Aller à."""
        bar = QMenuBar()
        bar.setAccessibleName("Menus")
        self.undo_action = QAction(theme.line_icon("undo", theme.TEXT, 18), "Annuler", self)
        self.undo_action.setShortcut(QKeySequence.StandardKey.Undo)
        self.undo_action.setToolTip("Annuler la dernière modification (Ctrl+Z)")
        self.undo_action.triggered.connect(self.undo)
        self.redo_action = QAction(theme.line_icon("redo", theme.TEXT, 18), "Rétablir", self)
        self.redo_action.setShortcuts(QKeySequence.keyBindings(QKeySequence.StandardKey.Redo))
        self.redo_action.setToolTip("Rétablir la modification annulée (Ctrl+Y)")
        self.redo_action.triggered.connect(self.redo)
        # The shortcuts of these three already exist (QShortcut below): the keys are only written in the text.
        self.menu_actions: list[QAction] = [
            self._action("Enregistrer\tCtrl+S", self.save),
            self._action("Aperçu\tCtrl+P", self.preview),
            self._action("Exporter les PDF…\tCtrl+5", lambda: self.show_page(EXPORTS)),
            self._action("Ouvrir dans le navigateur", self.preview_in_browser),
        ]
        file_menu = bar.addMenu("&Fichier")
        for action in self.menu_actions:
            file_menu.addAction(action)
        file_menu.addSeparator()
        file_menu.addAction(self._action("Ouvrir mes fichiers", lambda: self.open_path(engine.ROOT)))
        file_menu.addSeparator()
        library_action = self._action("Bibliothèques (langues)…", self.library_ctl.open_manage)
        self.menu_actions.append(library_action)
        file_menu.addAction(library_action)
        file_menu.addSeparator()
        ai_actions = [
            self._action("Éléments à confirmer…", self.open_confirmations),
            self._action("Génération avec une IA…", self.open_generation_prefs),
            self._action("Importer mon profil depuis un fichier…", self.import_profile),
            self._action("Obtenir le modèle à remplir avec une IA…", self.get_template),
            self._action("Nettoyer les exemples…", self.clean_examples),
        ]
        self.menu_actions.extend(ai_actions)
        for action in ai_actions:
            file_menu.addAction(action)
        file_menu.addSeparator()
        data_actions = [
            self._action("Exporter toutes mes données…", self.export_data),
            self._action("Importer des données…", self.import_data),
            self._action("Restaurer une sauvegarde…", self.restore_backup),
        ]
        self.menu_actions.extend(data_actions)  # not while a PDF is printing
        for action in data_actions:
            file_menu.addAction(action)
        self.autosave_action = QAction("Sauvegarde automatique", self)
        self.autosave_action.setCheckable(True)
        self.autosave_action.setChecked(self._autosave_on)
        self.autosave_action.setToolTip(
            "Garde un brouillon de secours toutes les 30 secondes ; vos fichiers ne changent qu’à l’enregistrement."
        )
        self.autosave_action.toggled.connect(self.set_autosave)
        file_menu.addAction(self.autosave_action)
        file_menu.addSeparator()
        self.demo_action = self._action(
            "Quitter la démonstration" if self.demo else "Mode démonstration",
            self.leave_demo if self.demo else self.start_demo,
        )
        file_menu.addAction(self.demo_action)
        self.menu_actions.append(self.demo_action)  # not while a PDF is printing (the window could not close)
        file_menu.addSeparator()
        quit_action = self._action("Quitter", self.close)
        quit_action.setShortcut(QKeySequence("Ctrl+Q"))
        file_menu.addAction(quit_action)
        edit_menu = bar.addMenu("&Édition")
        edit_menu.addAction(self.undo_action)
        edit_menu.addAction(self.redo_action)
        view_menu = bar.addMenu("&Affichage")
        self.sidebar_action = QAction("Barre latérale réduite", self)
        self.sidebar_action.setCheckable(True)
        self.sidebar_action.setShortcut(QKeySequence("Ctrl+B"))
        self.sidebar_action.setToolTip(
            "Ne montre que les icônes de la barre latérale (leurs noms restent en infobulle)."
        )
        self.sidebar_action.toggled.connect(lambda checked: self.set_sidebar_collapsed(checked))
        view_menu.addAction(self.sidebar_action)
        self.side_preview_action = QAction("Aperçu à côté de la page", self)
        self.side_preview_action.setCheckable(True)
        self.side_preview_action.setShortcut(QKeySequence("Ctrl+Shift+P"))
        self.side_preview_action.setToolTip(
            "Montre l’aperçu du CV à droite de l’édition d’un CV et de l’apparence (si la fenêtre est assez large)."
        )
        self.side_preview_action.toggled.connect(lambda checked: self.set_side_preview(checked))
        view_menu.addAction(self.side_preview_action)
        go_menu = bar.addMenu("&Aller à")
        self.space_actions: dict[str, QAction] = {}
        for number, spec in enumerate(SPACES, 1):
            action = self._action(spec.nav, partial(self.show_page, spec.key))
            action.setShortcut(QKeySequence(f"Ctrl+{number}"))
            go_menu.addAction(action)
            self.space_actions[spec.key] = action
        return bar

    def _build_demo_banner(self) -> QFrame:
        banner = QFrame()
        banner.setObjectName("demoBanner")
        layout = QHBoxLayout(banner)
        layout.setContentsMargins(14, 6, 10, 6)
        text = QLabel(DEMO_TEXT)
        text.setObjectName("demoText")
        text.setAccessibleName("Mode démonstration")
        text.setWordWrap(True)
        leave = QPushButton("Quitter la démonstration")
        leave.clicked.connect(self.leave_demo)
        layout.addWidget(text, 1)
        layout.addWidget(leave)
        self.demo_banner = banner
        return banner

    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(SIDEBAR_WIDTH)
        self.side = side
        layout = QVBoxLayout(side)
        layout.setContentsMargins(14, 10, 14, 14)
        layout.setSpacing(10)
        self._side_layout = layout
        self.side_toggle = QToolButton()
        self.side_toggle.setObjectName("sideToggle")
        self.side_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.side_toggle.clicked.connect(lambda: self.set_sidebar_collapsed(not self._side_collapsed))
        layout.addWidget(self.side_toggle, 0, Qt.AlignmentFlag.AlignRight)

        nav_area = QScrollArea()
        nav_area.setWidgetResizable(True)
        nav_area.setFrameShape(QFrame.Shape.NoFrame)
        nav_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the keyboard stops on its buttons, not on the frame
        nav_area.viewport().setAutoFillBackground(False)
        nav = QWidget()
        nav.setObjectName("pageBody")
        nav_layout = QVBoxLayout(nav)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(3)
        group = QButtonGroup(self)
        group.setExclusive(True)
        for number, spec in enumerate((*SPACES, PREVIEW_SPACE), 1):
            if spec.key == PREVIEW:
                self.nav_group = QLabel("VOIR MON CV")
                self.nav_group.setObjectName("navGroup")
                nav_layout.addWidget(self.nav_group)
            button = QPushButton(spec.nav)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.setIcon(theme.nav_icon(NAV_ICONS[spec.key]))
            button.setIconSize(QSize(28, 28))
            button.setAccessibleName("Voir mon CV : Aperçu" if spec.key == PREVIEW else spec.nav)
            button.setToolTip(f"{spec.nav} (Ctrl+{number})" if spec.key != PREVIEW else "Aperçu (Ctrl+P)")
            # the selected page takes the colour of its family, like its marker
            button.setStyleSheet(
                f"QPushButton#nav:checked {{ border-left-color: {spec.accent}; color: {spec.accent}; }}"
            )
            button.clicked.connect(lambda _=False, key=spec.key: self.show_page(key))
            group.addButton(button)
            nav_layout.addWidget(button)
            self.nav_buttons[spec.key] = button
        nav_layout.addStretch(1)
        nav_area.setWidget(nav)
        layout.addWidget(nav_area, 1)

        self.side_picture = QLabel()  # the logo sits at the foot of the sidebar; the title bar has the name and icon
        self.side_picture.setAccessibleName("Mascotte")
        self.side_picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.side_tagline = muted(theme.TAGLINE, "tagline")
        self.side_tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.side_tagline.setWordWrap(True)
        layout.addWidget(self.side_picture)
        layout.addWidget(self.side_tagline)
        self.open_button = QPushButton("Ouvrir mes fichiers")
        self.open_button.setIcon(theme.line_icon("folder"))
        self.open_button.setToolTip(f"Ouvre le dossier qui contient vos fichiers : {engine.ROOT}")
        self.open_button.clicked.connect(lambda: self.open_path(engine.ROOT))
        layout.addWidget(self.open_button)
        self._side_collapsed: bool | None = None
        self.set_sidebar_collapsed(bool(recovery.ui_pref(engine.ROOT, "barre_laterale_reduite", False)), remember=False)
        return side

    def set_sidebar_collapsed(self, collapsed: bool, remember: bool = True) -> None:
        """Fold the sidebar to its icons (every button keeps its tooltip) or open it again; the choice is remembered."""
        if collapsed == self._side_collapsed:
            return
        self._side_collapsed = collapsed
        self.side.setFixedWidth(SIDEBAR_COLLAPSED if collapsed else SIDEBAR_WIDTH)
        margin = 9 if collapsed else 14
        self._side_layout.setContentsMargins(margin, 10, margin, 14)
        for key, button in self.nav_buttons.items():
            spec = next(s for s in (*SPACES, PREVIEW_SPACE) if s.key == key)
            button.setText("" if collapsed else spec.nav)
            button.setProperty("collapsed", collapsed)
            repolish(button)
        self.nav_group.setVisible(not collapsed)
        self.side_tagline.setVisible(not collapsed)
        self.side_picture.setPixmap(theme.mascot(40 if collapsed else 72))
        self.open_button.setText("" if collapsed else "Ouvrir mes fichiers")
        self.open_button.setAccessibleName("Ouvrir mes fichiers")
        self.side_toggle.setIcon(theme.arrow_icon("right" if collapsed else "left", 18))
        label = "Agrandir la barre latérale" if collapsed else "Réduire la barre latérale"
        self.side_toggle.setToolTip(f"{label} (Ctrl+B)")
        self.side_toggle.setAccessibleName(label)
        if hasattr(self, "sidebar_action"):
            self.sidebar_action.setChecked(collapsed)
        if remember:
            recovery.set_ui_pref(engine.ROOT, "barre_laterale_reduite", collapsed)

    def _build_dock(self) -> QFrame:
        """The status line and the actions; in a narrow window the status takes a row of its own (`_place_dock`)."""
        dock = self.dock = QFrame()  # (the Exports page has its own status and save buttons: the dock is hidden there)
        dock.setObjectName("card")
        self._dock = QGridLayout(dock)
        self._dock.setContentsMargins(18, 10, 18, 10)
        self._dock.setHorizontalSpacing(12)
        self._dock.setVerticalSpacing(8)
        self.status = QLabel(" ")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)  # messages quote CV names and errors: show them as written
        self.status.setAccessibleName("État")
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.dirty_label = QLabel("● Non enregistré")
        self.dirty_label.setObjectName("dirty")
        self.dirty_label.setToolTip("Vous avez des modifications non enregistrées (Ctrl+S pour les enregistrer).")
        self.dirty_label.setAccessibleName("Modifications non enregistrées")
        self.dirty_label.hide()
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(110)
        self.progress.hide()
        self.save_button = QPushButton("Enregistrer")
        self.save_button.setObjectName("primary")
        self.save_button.setIcon(theme.line_icon("save"))
        self.save_button.setToolTip("Enregistrer toutes les modifications (Ctrl+S)")
        self.save_button.clicked.connect(self.save)
        self.preview_button = QPushButton("Aperçu")
        self.preview_button.setIcon(theme.line_icon("eye"))
        self.preview_button.setToolTip("Voir le CV tel qu’il sera exporté, sans rien enregistrer (Ctrl+P)")
        self.preview_button.clicked.connect(self.preview)
        self.action_buttons: list[QPushButton] = [self.preview_button, self.save_button]  # as they sit on screen
        self._narrow: bool | None = None
        self._place_dock(False)
        return dock

    def _place_dock(self, narrow: bool) -> None:
        """Wide: one row (status, bar, marker, buttons). Narrow: the status above, the rest below it."""
        if narrow == self._narrow:
            return
        self._narrow = narrow
        items = (self.status, self.progress, self.dirty_label, self.preview_button, self.save_button)
        for widget in items:
            self._dock.removeWidget(widget)
        centre = Qt.AlignmentFlag.AlignVCenter
        self._dock.addWidget(self.status, 0, 0, 1, 5 if narrow else 1)
        row = 1 if narrow else 0
        self._dock.setColumnStretch(0, 1)
        self._dock.addWidget(self.progress, row, 1, centre)
        self._dock.addWidget(self.dirty_label, row, 2, centre)
        self._dock.addWidget(self.preview_button, row, 3)
        self._dock.addWidget(self.save_button, row, 4)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place_dock(event.size().width() < NARROW_WIDTH)

    def _scroll_page(self, key: str, content: QWidget, spec: Space | None = None, *, fill: bool = False) -> QScrollArea:
        """A page that scrolls: its header (if any), then `content` (`fill`: that takes all the room there is)."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.viewport().setAutoFillBackground(False)
        body = QWidget()
        body.setObjectName("pageBody")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(2, 2, 10, 14)
        layout.setSpacing(16)
        if spec is not None:
            layout.addWidget(page_header(spec))
        layout.addWidget(content, 1 if fill else 0)
        if not fill:
            layout.addStretch(1)
        scroll.setWidget(body)
        self.pages[key] = scroll
        return scroll

    def _add_space(self, key: str, widget: QWidget) -> None:
        self.spaces[key] = widget
        self.stack.addWidget(widget)

    def _language_chosen(self, code: str) -> None:
        """A language button of Mon profil: show the texts of that library."""
        self.library_ctl.switch(code)
        self.profile_editor.set_space(SPACE_LIBRARY)
        self.selector.set_space(self.library_code)

    def _space_changed(self, space: str) -> None:
        self.selector.set_space(LibrarySelector.COMMON if space == SPACE_COMMON else self.library_code)

    def _build_profile_space(self) -> QWidget:
        """The header, then the profile editor: it has its own navigation between the parts of the profile."""
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(12)
        header = page_header(SPACES[1], compact=True)
        self.profile_ai_button = QPushButton("Remplir avec une IA")
        self.profile_ai_button.setToolTip("Remplir mon profil avec une IA : obtenir le modèle, importer sa réponse")
        self.profile_ai_button.clicked.connect(self.import_profile)
        header_layout = header.layout()
        if header_layout is not None:
            header_layout.addWidget(self.profile_ai_button)
        layout.addWidget(header)
        layout.addWidget(self.selector)
        layout.addWidget(self.profile_editor, 1)
        return holder

    def _build_exports_space(self) -> QWidget:
        """The header (title and « Ouvrir le dossier »), then the Exports page."""
        holder = QWidget()
        holder.setObjectName("pageBody")
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(16)
        header = page_header(dataclasses.replace(SPACES[4], subtitle=""))
        header_layout = header.layout()
        if header_layout is not None:
            header_layout.addWidget(self.exports_page.folder_button)
        column.addWidget(header)
        column.addWidget(self.exports_page)
        return holder

    def _build_cv_space(self) -> QWidget:
        """The header, then the list of the CVs or the editor of one of them."""
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(12)
        layout.addWidget(page_header(SPACES[2]))
        self.cv_stack = QStackedWidget()
        self.cv_list = CVListPage()
        self.cv_list.new_requested.connect(self.new_cv)
        self.cv_list.open_requested.connect(self.show_cv)
        self.cv_list.rename_requested.connect(self.rename_cv)
        self.cv_list.duplicate_requested.connect(self.duplicate_cvs)
        self.cv_list.delete_requested.connect(self.delete_cvs)
        self.cv_list.move_requested.connect(self.move_cvs)
        self.cv_list.shift_requested.connect(self.shift_cvs)
        self.cv_list.preview_requested.connect(self.preview_cv)
        self.cv_list.export_requested.connect(self.export_cvs)
        self.cv_list.type_requested.connect(self.set_cvs_type)
        self.cv_list.view_changed.connect(self._remember_library_view)
        self.cv_list.dates = self._cv_dates
        self.thumbnails = Thumbnails(
            workspace.thumbnails_folder(engine.ROOT), self._thumbnail_stamp, self._thumbnail_html, self
        )
        self.cv_list.attach_thumbnails(self.thumbnails)
        self.cv_list.restore_view(
            *recovery.library_view(engine.ROOT, cv_library.VIEWS, [key for key, _ in cv_library.SORTS])
        )
        # the page fills the window (its toolbar stays, its CVs scroll under it) and scrolls as a whole only when the
        # window is too small for both
        self.cv_stack.addWidget(self._scroll_page(CV_LIST_PAGE, self.cv_list, fill=True))

        self.cv_editor = CVEditor()
        self.cv_editor.changed.connect(self.mark_dirty)
        self.cv_editor.announce.connect(self.set_status)
        self.cv_editor.rebuilt.connect(self._fix_tab_order)
        self.cv_editor.profile_requested.connect(lambda section: self.goto(PROFILE, section))
        edit_page = QWidget()
        edit_layout = QVBoxLayout(edit_page)
        edit_layout.setContentsMargins(0, 0, 0, 0)
        edit_layout.setSpacing(12)
        bar = QFrame()
        bar.setObjectName("card")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(12, 8, 12, 8)
        bar_layout.setSpacing(12)
        self.cv_back = QPushButton("Mes CV")
        self.cv_back.setIcon(theme.arrow_icon("left"))
        self.cv_back.setToolTip("Revenir à la liste de mes CV")
        self.cv_back.setAccessibleName("Revenir à la liste de mes CV")
        self.cv_back.clicked.connect(self.close_cv)
        self.cv_heading = ElidedLabel()  # a long name must not widen the bar
        self.cv_heading.setObjectName("cardTitle")
        self.cv_quality = QualityBadge()
        self.cv_side_button = self._side_button()
        bar_layout.addWidget(self.cv_back)
        bar_layout.addWidget(self.cv_heading, 1)
        bar_layout.addWidget(self.cv_side_button)
        bar_layout.addWidget(self.cv_quality)
        edit_layout.addWidget(bar)
        content = QWidget()
        content.setObjectName("pageBody")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(16)
        content_layout.addWidget(self.cv_editor)
        content_layout.addWidget(info_card("Bon à savoir", CV_HELP))
        self.cv_split = PreviewSplit(self._scroll_page(CV_EDIT_PAGE, content))
        edit_layout.addWidget(self.cv_split, 1)
        self.cv_stack.addWidget(edit_page)
        self.cv_edit_page = edit_page
        layout.addWidget(self.cv_stack, 1)
        self.cv_list.set_others(self._other_cv_entries())
        self.cv_list.set_cvs(
            self.cvs, None, self._library_labels(), len(self.cvs) + len(self.other_cvs), self.library_code
        )
        self.cv_list.library_requested.connect(
            self.library_ctl.switch
        )  # stays on Mes CV: the CVs of that language show
        self.cv_list.restore_requested.connect(self.library_ctl.restore)
        return holder

    def _build_preview_space(self) -> QWidget:
        """The choice of the CV to show and of the final check, then the preview."""
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        bar = QFrame()
        bar.setObjectName("card")
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(12)
        caption = QLabel("CV affiché")
        caption.setObjectName("subTitle")
        self.version_combo = Combo()
        for cv_id, name in self.all_cv_names.items():
            self.version_combo.addItem(name, cv_id)
        self.version_combo.setMinimumWidth(160)
        self.version_combo.setAccessibleName("CV à afficher dans l’aperçu")
        caption.setBuddy(self.version_combo)
        self.final_box = CheckBox("Rendu final")
        self.final_box.setToolTip(
            "Vérifie que le CV est complet : l’aperçu signale ce qu’il reste à confirmer, comme le ferait l’export final."
        )
        row.addWidget(caption)
        row.addWidget(self.version_combo)
        row.addWidget(self.final_box)
        row.addStretch(1)
        layout.addWidget(bar)
        layout.addWidget(self.preview_page, 1)
        self._preview_home = layout  # where the preview lives, unless the user docks it beside another page
        self.preview_panel = QualityPanel(collapsible=True)
        self.preview_panel.jump_requested.connect(self.jump_to)
        layout.addWidget(self.preview_panel)
        return holder

    def _clean_interrupted_exports(self) -> None:
        """A killed export leaves a *.pending.pdf in output/: it would look like a CV."""
        for leftover in (engine.ROOT / "output").glob("*.pending.pdf"):
            try:
                leftover.unlink(missing_ok=True)
            except OSError:
                pass  # in use by something else: it is only clutter

    def _focusable(self, root: QWidget | None) -> list[QWidget]:
        kinds = (QAbstractButton, QLineEdit, QPlainTextEdit, QComboBox, QSlider)
        if root is None:
            return []
        return [
            w for w in root.findChildren(QWidget) if isinstance(w, kinds) and w.focusPolicy() != Qt.FocusPolicy.NoFocus
        ]

    def _fix_tab_order(self) -> None:
        """Sidebar, then the page that is shown in reading order, then the actions."""
        chain: list[QWidget] = [
            self.side_toggle,
            *self.nav_buttons.values(),
            self.open_button,
        ]
        chain += self._focusable(self.home)
        chain += [self.profile_ai_button, *self.selector.focus_order(), *self._focusable(self.profile_editor)]
        chain += [*self.cv_list.focus_widgets(), self.cv_back, *self._focusable(self.cv_editor)]
        chain += self._focusable(self.look_space)
        chain += [self.exports_page.folder_button, *self._focusable(self.exports_page), self.exports_page.save_button]
        chain += [self.version_combo, self.final_box, *self.preview_page.focus_widgets()]
        chain += [*self.action_buttons]
        chain = list(dict.fromkeys(chain))
        for first, second in zip(chain, chain[1:], strict=False):
            QWidget.setTabOrder(first, second)

    # -- the preview beside the page (ADR 0018)
    @staticmethod
    def _side_button() -> QPushButton:
        button = QPushButton("Aperçu")  # short: the bar of the CV is already full at 900 px
        button.setCheckable(True)
        button.setToolTip("Montre l’aperçu du CV à droite de la page, redimensionnable (Ctrl+Maj+P)")
        button.setAccessibleName("Aperçu à côté de la page")
        button.setProperty("sidePreview", True)
        return button

    def set_side_preview(self, wanted: bool, *, remember: bool = True) -> None:
        """Show or hide the preview beside the editor of a CV and the appearance settings (the choice is remembered)."""
        self._side_wanted = wanted
        for control in (self.cv_side_button, self.look_space.side_button, self.side_preview_action):
            control.blockSignals(True)
            control.setChecked(wanted)
            control.blockSignals(False)
        if remember:
            recovery.set_ui_pref(engine.ROOT, "apercu_lateral", wanted)
        self._place_preview()

    def _remember_side_width(self, width: int) -> None:
        self._side_width = width
        recovery.set_ui_pref(engine.ROOT, "apercu_lateral_largeur", width)

    def _place_preview(self) -> None:
        """Put the preview where it is wanted: beside the CV being edited or the appearance, else on its own page."""
        current = self.stack.currentWidget()
        split = None
        if current is self.spaces[APPEARANCE]:
            split = self.look_split
        elif current is self.spaces[CVS] and self._open_cv is not None:
            split = self.cv_split
        for other in (self.cv_split, self.look_split):
            other.set_wanted(self._side_wanted and other is split, self._side_width or None)
        if split is not None and self._side_wanted and split.room():
            host = split.host
            cv_id = self._open_cv if split is self.cv_split else self.look_space.current()
            if host.indexOf(self.preview_page) < 0:
                host.addWidget(self.preview_page, 1)
            if cv_id in self.cv_names:
                split.title.setText(f"Aperçu : {self.cv_names[cv_id]}")
                index = self.version_combo.findData(cv_id)
                if index >= 0 and index != self.version_combo.currentIndex():
                    self.version_combo.setCurrentIndex(index)
        elif self._preview_home.indexOf(self.preview_page) < 0:
            self._preview_home.insertWidget(1, self.preview_page, 1)

    # -- navigation and state
    def show_page(self, key: str) -> None:
        """Show a space (`HOME`, `PROFILE`, `CVS`, `APPEARANCE`, `EXPORTS`) or the preview."""
        self.stack.setCurrentWidget(self.spaces[key])
        self.nav_buttons[key].setChecked(True)
        self.dock.setVisible(key != EXPORTS)
        self.exports_page.footer.setVisible(key == EXPORTS)
        if key == CVS:
            self._follow_profile()  # the CVs agree with the profile as it is now, not as it was a moment ago
            if self._editor_stale:
                self._open_editor()
        elif key == HOME:
            self._refresh_home()
        elif key == EXPORTS:
            self._refresh_files()
        elif key == APPEARANCE:
            self.look_space.refresh()  # the base style and the profile photo may have changed since
            self._fix_tab_order()
        if key in (CVS, EXPORTS, PREVIEW):
            self._refresh_quality()
        self._place_preview()

    def show_cv(self, cv_id: str) -> None:
        """Open the editor of a CV; one written in another language brings its library on screen first."""
        other = self.other_cvs.get(cv_id)
        if other is not None:
            entry = next((e for e in model.registry(self.common) if e["code"] == other["langue"]), {})
            if entry.get("archivee") is True:
                self.set_status("Restaurez d’abord la bibliothèque de ce CV (Mes CV) pour le modifier.", "error")
                return
            if not self.library_ctl.switch(other["langue"]):
                return
        self.show_page(CVS)
        self._open_cv = cv_id
        # a CV opens at its top, not where the last one was left
        self.pages[CV_EDIT_PAGE].verticalScrollBar().setValue(0)
        self._open_editor()
        self.cv_stack.setCurrentWidget(self.cv_edit_page)
        self._place_preview()
        self._fix_tab_order()
        self.cv_back.setFocus()

    def close_cv(self) -> None:
        """Back to the list of the CVs, the keyboard on the CV that was open."""
        opened, self._open_cv = self._open_cv, None
        self.cv_stack.setCurrentWidget(self.pages[CV_LIST_PAGE])
        self._place_preview()
        self.cv_list.set_cvs(self.cvs, (opened, "open") if opened else None)
        self._fix_tab_order()

    def _open_editor(self) -> None:
        """(Re)build the editor of the open CV from the CVs and the profile as they are now."""
        self._follow_profile()
        self._editor_stale = False
        if self._open_cv not in self.cvs:
            return
        profile = self._synced
        self.cv_heading.setText(self.cv_names[self._open_cv])
        fresh = cv_manager.new_items(profile, self._baseline)
        self.cv_editor.language_labels = self._library_labels()
        self.cv_editor.refresh(self.cvs[self._open_cv], profile, self.cv_names[self._open_cv], fresh)

    def _show_rubrique_in_cvs(self, rubrique: str) -> None:
        """Open the first CV at its list of rubriques, where the eye turns a new rubrique on."""
        if not self.cvs:
            self.set_status(NO_CV_HERE, "error")
            return
        self.show_cv(self.cv_ids[0])
        widget = self.cv_editor.lists.get("rubriques:graphique")
        if widget is not None:
            self.pages[CV_EDIT_PAGE].ensureWidgetVisible(widget)
        self.set_status(
            f"Pour montrer « {model.SECTION_LABELS[rubrique]} », ouvrez son œil dans la liste des rubriques de chaque "
            "CV et de chaque format qui doit l’afficher."
        )

    def goto(self, space: str, section: str = "") -> None:
        """Where a step of the home page leads: a space, and a part of it (a profile section, or a CV)."""
        if space == CVS and section in self.all_cv_names:
            self.show_cv(section)
            return
        self.show_page(space)
        if space == PROFILE and section:
            try:
                if section == "identite":
                    self.profile_editor.show_field("nom")  # « Mes coordonnées » : the shared data, not a language
                self.profile_editor.show_section(section)
            except ValueError:
                pass  # a section the editor does not have: the profile is shown, that is enough

    def _refresh_home(self) -> None:
        try:
            profile, cvs = self._current_model()
        except ValueError:
            return  # something is half typed: the home page keeps what it showed
        example = progress.starter_example()
        items = progress.steps(profile, cvs, example, self._quality_blockers(profile, cvs), self._elsewhere())
        has_pdf = bool(list_pdfs(engine.ROOT / "output"))
        label = self._library_labels().get(self.library_code, self.library_code)
        scope = (
            f"Ces étapes concernent la bibliothèque {label} (langue active) ; les CV des autres langues ne sont pas comptés."
            if self._language_note()
            else ""
        )
        self.home.set_state(progress.real_name(profile, example), items, has_pdf, scope)
        self.home.show_cleanup_notice(not self._notice_dismissed and self.example_candidates(profile, cvs) > 0)
        self.home.set_recent(self._recent_cvs(), self._language_note())
        self.home.set_attention(self._attention(profile, cvs))
        self._fix_tab_order()  # the cards were rebuilt: they belong between the sidebar and the actions

    def _other_counts(self) -> str:
        """« English (5), Deutsch (1) »: the CVs of the languages that are not on screen ("" when there are none)."""
        labels = self._library_labels()
        counts: dict[str, int] = {}
        for cv in self.other_cvs.values():
            counts[cv["langue"]] = counts.get(cv["langue"], 0) + 1
        return ", ".join(f"{labels.get(code, code)} ({count})" for code, count in counts.items())

    def _elsewhere(self) -> tuple[str, str] | None:
        """(text, id of the latest CV) when this library has no CV but another language has some, else None."""
        if self.cvs or not self.other_cvs:
            return None
        label = self._library_labels().get(self.library_code, self.library_code)
        return (
            f"Aucun CV en {label}. Vos CV sont dans une autre langue ({self._other_counts()}) : cliquez pour ouvrir le plus récent.",
            self._recent_cvs()[0].cv_id,
        )

    def _language_note(self) -> str:
        """« Langue active : Français. CV dans les autres langues : English (5). » ("" when there is one language and nothing else)."""
        labels = self._library_labels()
        others = self._other_counts()
        if len(labels) < 2 and not others:
            return ""
        note = f"Langue active : {labels.get(self.library_code, self.library_code)}."
        return f"{note} CV dans les autres langues : {others}." if others else note

    def _recent_cvs(self) -> list[RecentCv]:
        """The CVs of every language, the last modified first, as the Accueil card lists them."""
        now = time.time()
        modified = self._cv_dates()[1]
        labels = self._library_labels()
        everything = self._all_cvs()
        found = []
        for cv_id in sorted(everything, key=lambda key: modified[key], reverse=True):
            cv = everything[cv_id]
            label = labels.get(cv["langue"], "")
            badge = "IA" if cv_library.origin_of(cv) == cv_library.ORIGIN_ASSISTANT else ""
            if cv_manager.is_unique(cv):
                badge = f"{badge} · Unique" if badge else "Unique"
            detail = " · ".join(part for part in (label, f"modifié {cv_library.ago(modified[cv_id], now)}") if part)
            found.append(RecentCv(cv_id, cv_manager.display_name(cv), detail, badge))
        return found

    def _attention(self, profile: dict[str, Any], cvs: dict[str, dict[str, Any]]) -> list[Attention]:
        """What waits for the person: items to confirm or to translate, versions missing in the other languages,
        blocking findings (the examples have their own notice)."""
        found = [Attention("élément(s) à confirmer ou à traduire", "confirmations", len(suivi.pending(profile)))]
        info = self.translation_ctl.info()
        if info is not None:
            counts = info.summary().values()
            total = sum(sum(count.values()) for count in counts)
            found.append(Attention("élément(s) à compléter dans les autres langues", "translations", total))
        found.append(
            Attention("contrôle(s) bloquant(s) avant l’export", "quality", len(self._quality_blockers(profile, cvs)))
        )
        return [Attention(f"{item.count} {item.text}", item.target, item.count) for item in found if item.count > 0]

    def _attention_requested(self, target: str) -> None:
        if target == "confirmations":
            self.open_confirmations()
        elif target == "translations":
            self.goto(PROFILE, "autres")
        elif target == "quality":
            self.show_page(PREVIEW)

    def example_candidates(self, profile: dict[str, Any] | None = None, cvs: dict[str, Any] | None = None) -> int:
        """How many things look exactly like the shipped examples and are worth a notice (0 in the demonstration, where
        everything is an example by design)."""
        if self.demo:
            return 0
        if profile is None or cvs is None:
            try:
                profile, cvs = self._current_model()
            except ValueError:
                return 0
        findings = example_cleanup.detect(profile, cvs, example_cleanup.load_dismissed(engine.ROOT))
        return findings.count() if findings.significant else 0

    def _dismiss_cleanup_notice(self) -> None:
        self._notice_dismissed = True
        self.home.show_cleanup_notice(False)

    def _refresh_files(self) -> None:
        self.exports_page.set_files(list_exports(engine.ROOT / "output"))
        self._fix_tab_order()

    def _set_dirty(self, dirty: bool) -> None:
        self.dirty = dirty
        self.setWindowModified(dirty)
        self.dirty_label.setVisible(dirty)
        if page := getattr(self, "exports_page", None):
            page.set_saved(not dirty)

    def mark_dirty(self) -> None:
        if self._restoring:
            return
        if self.status.text() == WELCOME:
            self.set_status(" ")  # the welcome sentence is for the very first moments, not for a profile at 100 %
        self._set_dirty(True)
        if self._autosave_on:
            self._idle_timer.start()
        self._history_timer.start()
        self._edit_stamp += 1
        self._quality_soon()
        self.preview_page.schedule()

    def _profile_changed(self) -> None:
        """An edit in the profile editor: the CVs follow it a moment later (and the editor, if it is on screen)."""
        if self._restoring:
            return
        self._tab_timer.start()
        self._follow_timer.start()
        self.mark_dirty()

    def _clear_dirty(self) -> None:
        self._set_dirty(False)

    # -- the CVs follow the profile, and the CV set changes
    def _normalised_profile(self) -> dict[str, Any]:
        return model.normalise_profile(self.profile_editor.profile(strict=False))

    def _follow_profile(self) -> None:
        """Make the CVs agree with the profile (`model.propagate`) and refresh the editor that shows one of them."""
        self._follow_timer.stop()
        profile = self._normalised_profile()
        if profile == self._synced:
            return
        self.cvs = model.propagate(profile, self.cvs, self._synced, self.library_code)
        self._synced = profile
        if self._open_cv is not None and self.stack.currentWidget() is self.spaces[CVS]:
            self._open_editor()
        else:
            self._editor_stale = self._open_cv is not None

    def _cvs_changed(self, focus: tuple[str, str] | None = None) -> None:
        """Every place that lists the CVs shows the CVs as they are now (a CV was added, renamed, moved, removed)."""
        names = self.cv_names
        self.thumbnails.forget(self.cvs)
        self.cv_list.set_others(self._other_cv_entries())  # first: the empty message and the count know them
        self.cv_list.set_cvs(
            self.cvs, focus, self._library_labels(), len(self.cvs) + len(self.other_cvs), self.library_code
        )
        everywhere = self.all_cv_names
        self.exports_page.set_cvs(cv_manager.names(self._all_cvs()), self._language_note(), self._cv_languages())
        self.look_space.set_cvs(names)
        chosen = self.version_combo.currentData()
        self.version_combo.blockSignals(True)
        self.version_combo.clear()
        for cv_id, name in everywhere.items():
            self.version_combo.addItem(name, cv_id)
        self.version_combo.setCurrentIndex(max(0, self.version_combo.findData(chosen)))
        self.version_combo.blockSignals(False)
        if self.version_combo.currentData() != chosen:
            self.preview_page.changed()
        if self._open_cv is not None and self._open_cv not in self.cvs:
            self._open_cv = None
            self.cv_stack.setCurrentWidget(self.pages[CV_LIST_PAGE])
        if self._open_cv is not None:
            self.cv_heading.setText(names[self._open_cv])
        if self.stack.currentWidget() is self.spaces[HOME]:
            self._refresh_home()
        self._fix_tab_order()

    def _library_labels(self) -> dict[str, str]:
        return {entry["code"]: entry["libelle"] for entry in model.registry(self.common)}

    def _cv_languages(self) -> dict[str, str]:
        """{cv id: name of its language} for every CV of the workspace (the badge of the Exports list)."""
        labels = self._library_labels()
        return {cv_id: labels.get(cv["langue"], cv["langue"]) for cv_id, cv in self._all_cvs().items()}

    def _other_cv_entries(self) -> list[OtherCv]:
        """The CVs of the libraries that are not on screen, for the second list of Mes CV."""
        registry = {entry["code"]: entry for entry in model.registry(self.common)}
        found = []
        for cv in self.other_cvs.values():
            entry = registry.get(cv["langue"], {})
            found.append(
                OtherCv(
                    cv["id"],
                    cv_manager.display_name(cv),
                    cv["langue"],
                    str(entry.get("libelle") or cv["langue"]),
                    entry.get("archivee") is True,
                )
            )
        return found

    def _new_cv_languages(self) -> list[tuple[str, str]]:
        """The libraries a new CV can be written in: [(code, name)], the archived ones left out."""
        return [(entry["code"], entry["libelle"]) for entry in model.registry(self.common) if not entry.get("archivee")]

    def _all_cvs(self) -> dict[str, dict[str, Any]]:
        """Every CV of the workspace (all languages) in the order of the list."""
        merged = {**self.cvs, **self.other_cvs}
        return dict(sorted(merged.items(), key=lambda item: (item[1]["ordre"], item[0])))

    def _ask_new_cv(self) -> NewCv | None:
        """The dialog of a new CV, or None when cancelled (replaced in tests)."""
        everything = self._all_cvs()
        languages = self._new_cv_languages()
        codes = [code for code, _ in languages]
        language = self.library_code if self.library_code in codes else (codes[0] if codes else "")
        sources: dict[str, dict[str, str]] = {code: {} for code in codes}
        for cv_id, cv in everything.items():
            if cv["langue"] in sources:
                sources[cv["langue"]][cv_id] = cv_manager.display_name(cv)
        dialog = NewCvDialog(
            self,
            others=[cv_manager.display_name(cv) for cv in everything.values()],
            languages=languages,
            language=language,
            sources=sources,
            source=self._open_cv or "",
        )
        return dialog.result_choice() if dialog.exec() else None

    def _ask_rename(self, cv_id: str) -> str | None:
        names = self.cv_names
        current = names[cv_id]
        dialog = CvNameDialog(
            self,
            title="Renommer le CV",
            others=[name for other, name in names.items() if other != cv_id],
            name=current,
            accept_text="Renommer",
        )
        return dialog.name() if dialog.exec() else None

    def _confirm_delete(self, name: str) -> bool:
        """The explicit confirmation of a deletion (replaced in tests)."""
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            "Supprimer ce CV ?",
            f"Voulez-vous supprimer le CV « {name} » ?",
            parent=self,
        )
        box.setTextFormat(Qt.TextFormat.PlainText)  # the name of the CV is typed text, not markup
        box.setInformativeText(
            "Il disparaît de la liste maintenant, mais son fichier n’est retiré qu’à l’enregistrement, après en avoir "
            "gardé une copie dans le dossier backups. Tant que vous n’avez pas enregistré, Ctrl+Z le ramène. "
            "Votre profil n’est pas touché."
        )
        delete = box.addButton("Supprimer ce CV", QMessageBox.ButtonRole.DestructiveRole)
        keep = box.addButton("Garder ce CV", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(keep)
        box.exec()
        return box.clickedButton() is delete

    def _confirm_delete_many(self, names: list[str], references: list[str]) -> bool:
        """The explicit confirmation of the deletion of several CVs: they are listed, the reference ones are warned
        about (replaced in tests)."""
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            "Supprimer ces CV ?",
            f"Voulez-vous supprimer ces {len(names)} CV ?",
            parent=self,
        )
        box.setTextFormat(Qt.TextFormat.PlainText)  # the names of the CVs are typed text, not markup
        shown = [f"• {name}" for name in names[:12]]
        if len(names) > 12:
            shown.append(f"… et {len(names) - 12} autre(s)")
        notes = [
            "Ils disparaissent de la liste maintenant, mais leurs fichiers ne sont retirés qu’à l’enregistrement, après "
            "en avoir gardé une copie dans le dossier backups. Tant que vous n’avez pas enregistré, Ctrl+Z les ramène. "
            "Votre profil n’est pas touché."
        ]
        if references:
            notes.insert(0, f"Attention : {len(references)} de ces CV sont des CV de référence, pas des CV uniques.")
        box.setInformativeText("\n".join(shown) + "\n\n" + "\n".join(notes))
        delete = box.addButton("Supprimer ces CV", QMessageBox.ButtonRole.DestructiveRole)
        keep = box.addButton("Garder ces CV", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(keep)
        box.exec()
        return box.clickedButton() is delete

    def _taken_ids(self) -> set[str]:
        """The ids a new CV must not take: the CVs of the list, those removed but not saved yet (their files are still
        there) and any other `cvs/*.yaml` that appeared on the disk since the window opened."""
        return {
            *self.cvs,
            *self.other_cvs,
            *self.saved.cvs,
            *(path.stem for path in (engine.ROOT / model.CVS_DIR).glob("*.yaml")),
        }

    def new_cv(self) -> None:
        """Nouveau CV: ask for a name, a language, a model and a start, then open the new CV (empty, or a copy of a CV
        of the same language). A CV in another language is made in that library, which then becomes the edited one."""
        self._follow_profile()
        answer = self._ask_new_cv()
        if answer is None:
            return
        everything = self._all_cvs()
        language = answer.language or self.library_code
        cv_id = cv_manager.new_id(answer.name, self._taken_ids())
        if answer.mode == START_COPY and everything.get(answer.source, {}).get("langue") == language:
            cv = cv_manager.duplicate_cv(everything[answer.source], cv_id, answer.name)
            cv = cv_manager.started(cv, kind=cv_manager.cv_type(everything[answer.source]))
            after, given = answer.source, ""
        else:
            look = cv_manager.look_block(answer.style, answer.columns)
            cv = cv_manager.started(cv_manager.blank_cv(self._synced, cv_id, answer.name, langue=language, look=look))
            given = (
                "" if look else self.themes_ctl.give_default(cv)
            )  # a model chosen in the dialog wins over the default
            after = None
        if language == self.library_code:
            self.cvs = cv_manager.inserted(self.cvs, cv, after if after in self.cvs else None)
        else:
            cv["ordre"] = len(everything) + 1
            self.other_cvs[cv_id] = cv
        self.mark_dirty()
        self._cvs_changed()
        if language != self.library_code and not self.library_ctl.switch(language):
            self.set_status(
                f"Le CV « {answer.name} » est créé dans une autre langue ; modifiez cette bibliothèque pour l’ouvrir."
            )
            return
        theme_note = f" avec le thème « {given} »" if given else ""
        self.set_status(
            f"Le CV « {answer.name} » est créé{theme_note}. Réglez-le ci-dessous, puis enregistrez.", "success"
        )
        self.show_cv(cv_id)

    def rename_cv(self, cv_id: str) -> None:
        """Renommer: the name shown only; the id and the file names stay."""
        name = self._ask_rename(cv_id)
        if name is None or name == self.cv_names[cv_id]:
            return
        self.cvs[cv_id]["nom"] = name
        self.mark_dirty()
        self._cvs_changed((cv_id, "rename"))
        self.set_status(f"CV renommé : « {name} ». Ses fichiers gardent le même nom.", "success")

    def duplicate_cv(self, cv_id: str) -> None:
        self.duplicate_cvs([cv_id])

    def duplicate_cvs(self, ids: list[str]) -> None:
        """Dupliquer: a copy named « … (copie) » right after each original; it keeps the kind, not the assistant mark."""
        made: list[str] = []
        for cv_id in ids:
            if cv_id not in self.cvs:
                continue
            name = cv_manager.copy_name(self.cv_names[cv_id], self.cv_names.values())
            copy_id = cv_manager.new_id(name, self._taken_ids())
            original = self.cvs[cv_id]
            fresh = cv_manager.started(
                cv_manager.duplicate_cv(original, copy_id, name), kind=cv_manager.cv_type(original)
            )
            self.cvs = cv_manager.inserted(self.cvs, fresh, cv_id)
            made.append(copy_id)
        if not made:
            return
        self.mark_dirty()
        self._cvs_changed((made[-1], "open"))
        self.cv_list.select(made)
        if len(made) == 1:
            self.set_status(
                f"Copie créée : « {self.cv_names[made[0]]} ». Vous pouvez la renommer ou la modifier.", "success"
            )
        else:
            self.set_status(f"{len(made)} copies créées. Vous pouvez les renommer ou les modifier.", "success")

    def delete_cv(self, cv_id: str) -> None:
        self.delete_cvs([cv_id])

    def delete_cvs(self, ids: list[str]) -> None:
        """Supprimer: after a confirmation; real at the next save (the file is then copied into backups first)."""
        ids = [cv_id for cv_id in self.cv_ids if cv_id in ids]
        if not ids:
            return
        if len(ids) >= len(self.cvs) + len(self.other_cvs):
            self.set_status(cv_manager.LAST_CV, "error")
            return
        names = [self.cv_names[cv_id] for cv_id in ids]
        self._commit_history()  # what was typed before is its own undo step: Ctrl+Z brings back only the CVs
        if len(ids) == 1:
            if not self._confirm_delete(names[0]):
                return
        else:
            references = [
                name for cv_id, name in zip(ids, names, strict=True) if not cv_manager.is_unique(self.cvs[cv_id])
            ]
            if not self._confirm_delete_many(names, references):
                return
        position = self.cv_ids.index(ids[0])
        self.cvs = cv_manager.without(self.cvs, ids)
        self.mark_dirty()
        remaining = self.cv_ids
        self._cvs_changed((remaining[min(position, len(remaining) - 1)], "open") if remaining else None)
        if len(ids) == 1:
            text = f"CV « {names[0]} » supprimé de la liste. Il n’est retiré de vos fichiers qu’à l’enregistrement ; Ctrl+Z pour le ramener."
        else:
            text = f"{len(ids)} CV supprimés de la liste. Ils ne sont retirés de vos fichiers qu’à l’enregistrement ; Ctrl+Z pour les ramener."
        self.set_status(text, "success")

    def move_cv(self, cv_id: str, step: int) -> None:
        self.shift_cvs([cv_id], step)

    def shift_cvs(self, ids: list[str], step: int) -> None:
        """Alt+Up / Alt+Down on a selection: the group moves by `step` places, in the manual order."""
        ids = [cv_id for cv_id in self.cv_ids if cv_id in ids]
        if not ids:
            return
        moved = cv_manager.moved_group(self.cvs, ids, step)
        if list(moved) == self.cv_ids:
            return
        self.cvs = moved
        self.mark_dirty()
        self._cvs_changed((ids[0] if step < 0 else ids[-1], "up" if step < 0 else "down"))
        self.cv_list.select(ids)
        first = self.cv_ids.index(ids[0]) + 1
        where = f"position {first} sur {len(self.cvs)}" if len(ids) == 1 else f"à partir de la position {first}"
        self.set_status(
            f"« {self.cv_names[ids[0]]} » : {where}." if len(ids) == 1 else f"{len(ids)} CV déplacés, {where}."
        )

    def move_cvs(self, ids: list[str], before: str) -> None:
        """Drag and drop: the group goes right before the CV `before` ("" = at the end)."""
        ids = [cv_id for cv_id in self.cv_ids if cv_id in ids]
        if not ids:
            return
        moved = cv_manager.moved_before(self.cvs, ids, before if before in self.cvs else None)
        if list(moved) == self.cv_ids:
            return
        self.cvs = moved
        self.mark_dirty()
        self._cvs_changed((ids[0], "up"))
        self.cv_list.select(ids)
        self.set_status(f"« {self.cv_names[ids[0]]} » déplacé." if len(ids) == 1 else f"{len(ids)} CV déplacés.")

    def set_cvs_type(self, ids: list[str], kind: str) -> None:
        """Changer le type de CV: reference or unique, by hand (the assistant mark is a separate fact and stays)."""
        changed = [cv_id for cv_id in ids if cv_id in self.cvs and cv_manager.cv_type(self.cvs[cv_id]) != kind]
        if not changed:
            return
        self._commit_history()
        for cv_id in changed:
            self.cvs[cv_id] = cv_manager.with_type(self.cvs[cv_id], kind)
        self.mark_dirty()
        self._cvs_changed((changed[0], "open"))
        self.cv_list.select(changed)
        label = cv_manager.TYPE_NAMES[kind].lower()
        self.set_status(
            f"« {self.cv_names[changed[0]]} » est maintenant un {label}."
            if len(changed) == 1
            else f"{len(changed)} CV sont maintenant des {label}s.",
            "success",
        )

    def preview_cv(self, cv_id: str) -> None:
        """Prévisualiser: the preview of this CV."""
        index = self.version_combo.findData(cv_id)
        if index < 0:
            return
        self.version_combo.setCurrentIndex(index)
        self.preview()

    def export_cvs(self, ids: list[str]) -> None:
        """Exporter: the Exports page, with these CVs ticked (nothing is exported until the button there)."""
        self.exports_page.select_cvs(ids)
        self.show_page(EXPORTS)

    # -- the library: kept view, dates, thumbnails
    def _remember_library_view(self) -> None:
        recovery.set_library_view(engine.ROOT, self.cv_list.view, self.cv_list.sort)

    def _cv_dates(self) -> tuple[dict[str, float], dict[str, float]]:
        """(created, modified) as times: the creation is the CV's own `cree` (else its file's), the modification is
        its file's, or now for a CV edited since the last save."""
        created: dict[str, float] = {}
        modified: dict[str, float] = {}
        now = time.time()
        for cv_id, cv in self._all_cvs().items():
            try:
                info = (engine.ROOT / model.CVS_DIR / f"{cv_id}.yaml").stat()
            except OSError:
                info = None
            saved = self.saved.cvs.get(cv_id)
            same = saved is not None and {**saved, "ordre": 0} == {**cv, "ordre": 0}
            modified[cv_id] = info.st_mtime if info is not None and same else now
            created[cv_id] = cv_library.created_time(cv) or (info.st_ctime if info is not None else now)
        return created, modified

    def _thumbnail_stamp(self, cv_id: str) -> str | None:
        """What the thumbnail of this CV depends on (cheap: the theme is read once per edit)."""
        cv = self.cvs.get(cv_id)
        if cv is None:
            return None
        if self._thumbnail_theme[0] != self._edit_stamp:
            self._thumbnail_theme = (self._edit_stamp, self._theme_text())
        pictures = sorted(images.references(self._synced, {cv_id: cv}))
        text = json.dumps(
            [__version__, THUMBNAIL_REVISION, self._synced, cv, pictures, self._thumbnail_theme[1]],
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]

    def _thumbnail_html(self, cv_id: str) -> str:
        profile, cvs = document.assemble(self._synced, {cv_id: self.cvs[cv_id]}, self._synced, self.library_code)
        documents = document.preview_documents(profile, cvs[cv_id])
        documents["images"] = self.images.payload(images.references(profile, cvs))
        return str(engine.render_html(cv_id, documents, self._theme_text(), layout=model.default_layout(cvs[cv_id])))

    # -- appearance: pictures, apply to all, reset
    def _base_colors(self) -> dict[str, str]:
        """The colours of the base style as typed on the page of the base style ({"--navy": "#00192d", ...})."""
        return {name: field.text().strip() for name, field in self.appearance.colors.items()}

    def _base_scales(self) -> dict[str, int]:
        """The text sizes (percent) of the base style, by format name of the CV file."""
        sliders = self.appearance.sliders
        return {"graphique": sliders["visuel"].value(), "ats": sliders["ats"].value()}

    def _ask_image_file(self, title: str) -> Path | None:
        """The picture file the user picks (replaced in tests)."""
        name, _ = QFileDialog.getOpenFileName(self, title, "", images.FILE_TYPES)
        return Path(name) if name else None

    def _crop(self, image: Any, kind: str, shape: str = "rond") -> tuple[bytes, str] | None:
        """The crop tool: (JPEG bytes, mean colour) of the part chosen, None when cancelled (replaced in tests)."""
        return crop_dialog.ask(image, kind, shape, self)

    def _pick_picture(self, kind: str) -> tuple[bytes, str] | None:
        """Choose a file, check it, crop it; a refused file is explained in French and nothing changes."""
        title = "Choisir l’image de la bannière" if kind == "banner" else "Choisir la photo"
        path = self._ask_image_file(title)
        if path is None:
            return None
        try:
            picture = image_tools.load_source(path)
        except images.ImageError as error:
            self.show_error("Image refusée", str(error))
            return None
        return self._crop(picture, kind)

    def choose_banner_image(self) -> None:
        """Pick, crop and use a picture as the banner of the CV being styled."""
        cv_id = self.look_space.current()
        if cv_id not in self.cvs:
            return
        picked = self._pick_picture("banner")
        if picked is None:
            return
        data, average = picked
        identifier = self.images.add(data)
        block = copy.deepcopy(self.cvs[cv_id].get("apparence", {}))
        block["banniere"] = {"type": "image", "image": identifier, "moyenne": average}
        self.cvs[cv_id]["apparence"] = appearance_model.normalise(block)
        self.mark_dirty()
        self.look_space.refresh()
        self.set_status(
            "Image de la bannière choisie, recadrée et réduite. Elle est copiée dans vos fichiers à l’enregistrement.",
            "success",
        )

    def choose_photo(self) -> None:
        """Pick, crop and use a picture as the photo of the profile."""
        picked = self._pick_picture("photo")
        if picked is None:
            return
        self.profile_editor.set_photo(self.images.add(picked[0]))
        self.look_space.refresh()
        self.set_status(
            "Photo choisie, recadrée et réduite. Activez-la dans Apparence, CV par CV ; elle n’apparaît jamais en ATS.",
            "success",
        )

    def _confirm_apply_all(self, source: str, others: dict[str, int]) -> bool:
        """The confirmation of "Appliquer à tous les CV": what will be overwritten (replaced in tests)."""
        lines = [
            f"{name} ({count} réglage{'s' if count > 1 else ''} propre{'s' if count > 1 else ''})"
            if count
            else f"{name} (aucun réglage propre)"
            for name, count in others.items()
        ]
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            "Appliquer à tous les CV ?",
            f"Appliquer l’apparence de « {source} » à tous les autres CV ?",
            parent=self,
        )
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setInformativeText(
            "Les réglages d’apparence (modèle, bannière, photo, couleurs, texte, marges) de ces CV seront remplacés par "
            "ceux de « "
            + source
            + " » ; s’il n’en a pas, ils seront effacés et ces CV suivront le style de base :\n"
            + "\n".join(f"• {line}" for line in lines)
            + "\n\nLe contenu des CV n’est pas touché. Rien n’est enregistré avant « Enregistrer » ; Ctrl+Z annule."
        )
        apply = box.addButton("Appliquer à tous", QMessageBox.ButtonRole.AcceptRole)
        keep = box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(keep)
        box.exec()
        return box.clickedButton() is apply

    def apply_look_to_all(self, source_id: str) -> None:
        """Copy the appearance of a CV to every other CV, after a confirmation (undoable, saved with the rest)."""
        if source_id not in self.cvs or source_id == BASE:
            return
        others = [cv_id for cv_id in self.cvs if cv_id != source_id]
        if not others:
            self.set_status("Il n’y a pas d’autre CV : rien à appliquer.", "error")
            return
        names = self.cv_names
        counts = {
            names[cv_id]: sum(
                len(part) if isinstance(part, dict) else 1 for part in self.cvs[cv_id].get("apparence", {}).values()
            )
            for cv_id in others
        }
        if not self._confirm_apply_all(names[source_id], counts):
            return
        block = self.cvs[source_id].get("apparence")
        for cv_id in others:
            if block:
                self.cvs[cv_id]["apparence"] = copy.deepcopy(block)
            else:
                self.cvs[cv_id].pop("apparence", None)
        self.mark_dirty()
        self.look_space.refresh()
        self.set_status(
            f"L’apparence de « {names[source_id]} » est appliquée aux {len(others)} autres CV. "
            "Enregistrez pour la garder ; Ctrl+Z pour annuler.",
            "success",
        )

    def optimize_layout(self, cv_id: str = "") -> None:
        """« Optimiser la mise en page » for a CV: only its density (and page limit) change, undoable with Ctrl+Z."""
        cv_id = cv_id or self.look_space.current() or self.version_combo.currentData() or ""
        if cv_id not in self.cvs:
            self.set_status("Choisissez d’abord un CV à optimiser.", "error")
            return
        try:
            documents = self._print_documents([cv_id])[cv_id]
        except ValueError as error:
            self.show_error("Optimisation impossible", str(error))
            return
        shown = ["graphique", "ats"]  # both formats are optimised, each on its own rung (ADR 0023)
        dialog = OptimizeDialog(
            cv_id,
            self.cv_names.get(cv_id, cv_id),
            documents["profil"],
            documents["cv"],
            shown,
            self,
            add=lambda picks: self._add_library_items(cv_id, picks),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.outcome is None:
            return
        self._layout_before[cv_id] = density.apply(self.cvs[cv_id], dialog.outcome)
        self.look_panel.restorable = set(self._layout_before)
        self.mark_dirty()
        self.look_space.refresh()
        self.preview_page.refresh(force=True)
        self.set_status(f"Mise en page optimisée : {dialog.outcome.message} Ctrl+Z pour annuler.", "success")

    def restore_layout(self, cv_id: str) -> None:
        """« Revenir aux réglages précédents »: the density and page limit a CV had before its last optimisation."""
        before = self._layout_before.pop(cv_id, None)
        self.look_panel.restorable = set(self._layout_before)
        if before is None or cv_id not in self.cvs:
            return
        density.restore(self.cvs[cv_id], before)
        self.mark_dirty()
        self.look_space.refresh()
        self.preview_page.refresh(force=True)
        self.set_status("Réglages de mise en page précédents rétablis. Ctrl+Z pour annuler.", "success")

    def _add_library_items(self, cv_id: str, picks: list[dict[str, Any]]) -> tuple[Any, Any]:
        """Add what a person ticked among the optimiser's suggestions to the CV (nothing else, never by itself) and give
        back the documents to measure again."""
        from .api.core import Args
        from .api.ops_document import _apply_select

        profile, _cv = self._models([cv_id])[cv_id]
        cv = self.cvs[cv_id]
        # one list for both formats, unless a format has lists of its own: then only the one measured changes
        layout = "graphique" if any(cv["formats"][fmt] for fmt in model.FORMATS) else "both"
        _apply_select(profile, cv, Args({**coverage.select_args(picks), "mode": "add", "layout": layout}))
        self.mark_dirty()
        self.look_space.refresh()
        self.preview_page.refresh(force=True)
        self.set_status(f"{len(picks)} élément(s) de la bibliothèque ajouté(s) au CV. Ctrl+Z pour annuler.", "success")
        documents = self._print_documents([cv_id])[cv_id]
        return documents["profil"], documents["cv"]

    def reset_look(self, cv_id: str) -> None:
        """Back to the default style for one CV: its own settings are removed (undoable, saved with the rest)."""
        if cv_id not in self.cvs or not self.cvs[cv_id].get("apparence"):
            return
        del self.cvs[cv_id]["apparence"]
        self.mark_dirty()
        self.look_space.refresh()
        self.set_status(f"« {self.cv_names[cv_id]} » suit de nouveau le style de base. Ctrl+Z pour annuler.", "success")

    # -- undo and redo
    def _workspace_now(self) -> model.Workspace:
        """EVERY library and EVERY CV as edited: the profile editor's library is parked into its document (and the
        common data into `profil.yaml`'s), the others are as they were put in memory. Raises ValueError (half typed)."""
        profile, cvs = self._current_model()
        common, library = model.decompose(
            profile, self.common, self.libs.get(self.library_code) or model.normalise_library({}, self.library_code)
        )
        documents = {
            entry["code"]: library if entry["code"] == self.library_code else self.libs[entry["code"]]
            for entry in model.registry(self.common)
        }
        merged = {**cvs, **self.other_cvs}
        ordered = dict(sorted(merged.items(), key=lambda item: (item[1]["ordre"], item[0])))
        return model.Workspace(common, documents, ordered)

    def _snapshot(self) -> dict[str, Any]:
        ws = self._workspace_now()
        return {
            "ws": {"common": ws.common, "libraries": ws.libraries, "cvs": ws.cvs},
            "code": self.library_code,  # which library was on screen: a view, not a part of what is compared
            "appearance": self.appearance.state(),
        }

    @staticmethod
    def _same_state(first: dict[str, Any], second: dict[str, Any]) -> bool:
        """Two snapshots hold the same work (the library on screen does not count: switching is not an edit)."""
        return bool(first["ws"] == second["ws"] and first["appearance"] == second["appearance"])

    def _load_workspace(self, ws: model.Workspace, code: str, *, fresh: bool = False) -> None:
        """Put a workspace in memory and on screen, `code` being the library of the profile editor. `fresh` marks what
        the library holds now as « already known » for the new-item notices of the CVs."""
        self._follow_timer.stop()
        self._restoring = True
        try:
            self.common = copy.deepcopy(ws.common)
            self.libs = copy.deepcopy(ws.libraries)
            self.library_code = code
            ordered = copy.deepcopy(ws.cvs)
            self.cvs = {cv_id: cv for cv_id, cv in ordered.items() if cv["langue"] == code}
            self.other_cvs = {cv_id: cv for cv_id, cv in ordered.items() if cv["langue"] != code}
            self.profile_editor.load(model.compose(ws.common, ws.libraries[code]))
            self._synced = self._normalised_profile()
            if fresh:
                self._baseline = cv_manager.item_ids(self._synced)
            self.library_ctl.refresh_views()
            self._cvs_changed()
            if self._open_cv is not None:
                self._open_editor()
        finally:
            self._restoring = False

    def _commit_history(self) -> None:
        """Make what was typed since the last step one undo step (nothing if it is not valid yet)."""
        self._history_timer.stop()
        try:
            self._history.record(self._snapshot())
        except ValueError:
            return
        self._update_history_actions()

    def _update_history_actions(self) -> None:
        self.undo_action.setEnabled(self._history.can_undo)
        self.redo_action.setEnabled(self._history.can_redo)

    def undo(self) -> None:
        self._step(self._history.undo, "Modification annulée.", undoing=True)

    def redo(self) -> None:
        self._step(self._history.redo, "Modification rétablie.")

    def _step(self, move: Any, message: str, undoing: bool = False) -> None:
        self._commit_history()
        left = self._history.current["code"]  # the library of the step being left: that is where the change was made
        state = move()
        if state is None:
            return
        if undoing and left in state["ws"]["libraries"]:
            state = {**state, "code": left}  # an undo shows the library whose edit is undone
        self._restore(state)
        self.set_status(message)

    def _restore(self, state: dict[str, Any]) -> None:
        scrolls = {key: page.verticalScrollBar().value() for key, page in self.pages.items()}
        self._restoring = True
        try:
            ws = model.Workspace(**copy.deepcopy(state["ws"]))
            code = state.get("code")
            self._load_workspace(ws, code if code in ws.libraries else model.default_library(ws.common) or "")
            self._restoring = True
            self.appearance.restore(state["appearance"])
            self.look_space.refresh()
        finally:
            self._restoring = False
        self._fix_tab_order()
        self._set_dirty(not self._same_state(state, self._saved))
        self._update_history_actions()
        self._edit_stamp += 1
        self._quality_soon()
        self.preview_page.schedule()
        if self.stack.currentWidget() is self.spaces[HOME]:
            self._refresh_home()
        QTimer.singleShot(0, lambda: self._scroll_back(scrolls))

    def _scroll_back(self, scrolls: dict[str, int]) -> None:
        for key, value in scrolls.items():
            self.pages[key].verticalScrollBar().setValue(value)

    def set_status(self, text: str, level: str = "info") -> None:
        self.status.setText(text)
        self.status.setToolTip(text)
        self.status.setProperty("level", level)
        repolish(self.status)
        if (page := getattr(self, "exports_page", None)) and text != WELCOME:
            page.set_status(text, level)

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        for button in self.action_buttons:
            button.setEnabled(not busy)
        for action in self.menu_actions:
            action.setEnabled(not busy)
        self.exports_page.set_busy(busy)
        self.thumbnails.pause("busy", busy)  # one web page at a time: the export has it
        self.progress.setVisible(busy)

    # -- dialogs (methods, so that they can be replaced in tests)
    def _box(self, icon: QMessageBox.Icon, title: str, text: str) -> QMessageBox:
        box = QMessageBox(icon, title, text, QMessageBox.StandardButton.Ok, self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return box

    def show_error(self, title: str, text: str, status: str | None = None) -> None:
        """Say it in the status line (`status`, else the title and the gist of `text`), then in a dialog."""
        if status is None:
            lines = [line.strip().lstrip("- ").strip() for line in text.splitlines() if line.strip()]
            gist = " ".join(lines[:2]) if lines and lines[0].endswith(":") else (lines[0] if lines else title)
            status = f"{title}. {gist}"
        self.set_status(status, "error")
        self._box(QMessageBox.Icon.Critical, title, text).exec()

    def show_info(self, title: str, text: str) -> None:
        self._box(QMessageBox.Icon.Information, title, text).exec()

    def ask_unsaved(self, text: str = "Voulez-vous enregistrer vos modifications avant de fermer ?") -> str:
        """ "save", "discard" or "cancel"."""
        box = QMessageBox(
            QMessageBox.Icon.Question,
            "Modifications non enregistrées",
            text,
            parent=self,
        )
        save = box.addButton("Enregistrer", QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton("Ignorer", QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        return "save" if clicked is save else ("discard" if clicked is discard else "cancel")

    def open_path(self, path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_in_browser(self, html: Path) -> None:
        webbrowser.open(html.as_uri())

    # -- the state of the editor
    def _current_model(self) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        """The v2 (profile, cvs) as edited: the profile is taken as a draft (saving checks it), the CVs follow it."""
        self._follow_profile()
        return document.assemble(self.profile_editor.profile(strict=False), self.cvs, self._synced, self.library_code)

    def open_confirmations(self) -> None:
        """« Éléments à confirmer » : what an assistant or an import added, or a copied language still to translate."""
        dialog = ConfirmDialog(self.profile_editor.profile(strict=False), self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.confirmed:
            self.profile_editor.confirm_tracking(dialog.confirmed)
            self.set_status(f"{len(dialog.confirmed)} élément(s) confirmé(s). Pensez à enregistrer.", "success")

    def open_generation_prefs(self) -> None:
        """« Génération avec une IA » : what an assistant does by default here (kept in the workspace settings)."""
        dialog = GenerationDialog(generation_prefs.get(engine.ROOT), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        patch = dialog.patch()
        try:
            if patch["theme"]:
                themes.find(engine.ROOT, patch["theme"])
            generation_prefs.update(engine.ROOT, patch)
        except (themes.ThemeError, generation_prefs.PrefsError) as error:
            self.set_status(str(error), "error")
            return
        self.set_status("Préférences de génération enregistrées.", "success")

    # -- files changed by another program (the local API of the assistants)
    def _check_external(self) -> None:
        """Every few seconds: did another program write the files? Nothing unsaved here: the window shows the new files
        (it is replaced by a fresh one, as after an import). Unsaved edits: say it once; the save then asks."""
        if self.busy or self._leaving or QApplication.activeModalWidget() is not None:
            return
        current = concurrency.revision(engine.ROOT)
        if current == self._disk_revision:
            return
        if self.dirty:
            if self._external_told != current:
                self._external_told = current
                self.set_status(EXTERNAL_WHILE_EDITING, "error")
            return
        last = (concurrency.journal_tail(engine.ROOT, 1) or [{}])[-1].get("resume", "")
        self.switch_request = "reload"
        self.next_notice = "Vos données ont été mises à jour par un assistant" + (f" : {last}" if last else ".")
        self._leaving = True
        self.close()

    def ask_external_change(self) -> str:
        """ "reload", "overwrite" or "cancel": the files changed since this window read them and there are unsaved edits."""
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            "Les fichiers ont changé",
            "Un assistant ou un autre programme a modifié vos données depuis que cette fenêtre les a lues.\n\n"
            "Recharger : vous retrouvez les données à jour, vos modifications non enregistrées sont perdues.\n"
            "Enregistrer quand même : vos modifications remplacent ce qui a changé (une copie des fichiers actuels est "
            "gardée dans backups/).",
            parent=self,
        )
        reload = box.addButton("Recharger", QMessageBox.ButtonRole.DestructiveRole)
        overwrite = box.addButton("Enregistrer quand même", QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        return "reload" if clicked is reload else ("overwrite" if clicked is overwrite else "cancel")

    def _drop_edits_and_reload(self) -> None:
        self.switch_request, self.next_notice = "reload", "Données rechargées : elles avaient été modifiées ailleurs."
        self._leaving = True
        QTimer.singleShot(0, self.close)  # after the save that asked returns

    def save(self) -> bool:
        try:
            self.profile_editor.profile()  # strict: a profile that cannot be saved is refused first
            self._follow_profile()
            ws = self._workspace_now()
            theme_text = (engine.ROOT / "styles/theme.css").read_text(encoding="utf-8")
            theme_text = self.appearance.apply_to(theme_text)
            with concurrency.WriteLock(engine.ROOT):
                if not self.demo and concurrency.revision(engine.ROOT) != self._disk_revision:
                    choice = self.ask_external_change()
                    if choice == "reload":
                        self._drop_edits_and_reload()
                        return False
                    if choice == "cancel":
                        return False
                backup, self.saved = document.save_all(engine.ROOT, ws, self.saved, theme_text, self.images)
                self._disk_revision = concurrency.revision(engine.ROOT)
            self.base = document.view(self.saved, self.library_code)
            self._clear_dirty()
            recovery.clear_draft(engine.ROOT)  # what the draft protected is now in the files
            self._commit_history()
            self._saved = self._history.current
            self.library_ctl.refresh_views()
            self.set_status(f"Enregistré ! Les fichiers précédents sont gardés dans backups/{backup.name}", "success")
            return True
        except Exception as error:  # noqa: BLE001 - every failure is shown to the user as in the original
            self.show_error(
                "Enregistrement impossible",
                document.describe_write_error(error)
                if isinstance(error, OSError) and not isinstance(error, concurrency.LockTimeout)
                else str(error),
            )
            if isinstance(error, ProfileError):  # the profile editor names the page that holds the problem
                self.show_page(PROFILE)
                self.profile_editor.focus_first_problem()
            return False

    def _shortcut_save(self) -> None:
        if not self.busy:
            self.save()

    def _shortcut_preview(self) -> None:
        if not self.busy:
            self.preview()

    def _models(self, cv_ids: Sequence[str]) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
        """{cv id: (profile of the CV's OWN language, CV)} as edited, saved or not, whatever library is on screen.
        Raises ValueError (in French) for a CV that does not exist or a profile that is half typed."""
        profile, cvs = self._current_model()
        found = {cv_id: (profile, cvs[cv_id]) for cv_id in cv_ids if cv_id in cvs}
        elsewhere = [cv_id for cv_id in cv_ids if cv_id not in found]
        if elsewhere:
            ws = self._workspace_now()  # the common data typed on screen reach the CVs of the other languages
            composed: dict[str, dict[str, Any]] = {}
            for cv_id in elsewhere:
                cv = self.other_cvs.get(cv_id)
                if cv is None:
                    raise ValueError(NO_CV_HERE)
                code = cv["langue"]
                if code not in composed:
                    composed[code] = model.compose(ws.common, ws.libraries[code])
                found[cv_id] = (composed[code], model.normalise_cv(cv))
        return found

    def _print_documents(self, cv_ids: Sequence[str]) -> dict[str, dict[str, Any]]:
        """{cv id: documents} as the preview prints them (saved or not), pictures included: what an export prints."""
        self.profile_editor.check_addresses()  # a link that cannot be printed is said in the editor's words
        found = {}
        for cv_id, (profile, cv) in self._models(cv_ids).items():
            documents = document.preview_documents(profile, cv)
            documents["images"] = self.images.payload(images.references(profile, {cv_id: cv}))
            found[cv_id] = documents
        return found

    def _preview_input(self) -> PreviewInput:
        """The documents as typed (saved or not), the theme with the colours and sizes on screen, the chosen CV."""
        name = self.version_combo.currentData()
        if name is None:
            raise ValueError(NO_CV_HERE)
        documents = self._print_documents([name])[name]
        theme_text = (engine.ROOT / "styles/theme.css").read_text(encoding="utf-8")
        self._input_stamp = self._edit_stamp
        return PreviewInput(name, documents, self.appearance.apply_to(theme_text), self.final_box.isChecked())

    def preview(self) -> None:
        """Show the integrated preview of the chosen CV: nothing is saved, written or marked as modified."""
        self.show_page(PREVIEW)
        self.preview_page.refresh(force=True)
        self.set_status(PREVIEW_SHOWN, "success")

    def _nothing_to_print(self, cv_ids: list[str]) -> bool:
        """True (and the user is told why) when a CV to print is completely empty: a blank profile prints nothing."""
        models = self._models(cv_ids)
        empty = [cv["nom"] for profile, cv in models.values() if document.is_empty(profile, cv)]
        if not empty:
            return False
        text = (
            f"« {empty[0]} » est encore vide : il n’y a rien à imprimer. Commencez par vos coordonnées dans Mon profil."
        )
        self.set_status(text, "error")
        self.show_info("Rien à exporter pour l’instant", text)
        return True

    def preview_in_browser(self) -> None:
        """The former preview: write the HTML of the CV as typed (nothing is saved) to output/ and open it."""
        cv_id = self.version_combo.currentData()
        if cv_id is None:
            self.set_status(NO_CV_HERE, "error")
            return
        if self.busy:
            return
        try:
            if self._nothing_to_print([cv_id]):
                return
            documents = self._print_documents([cv_id])[cv_id]
            html = engine.render_profile(cv_id, self.final_box.isChecked(), documents=documents)
            self.open_in_browser(html)
            self.set_status(
                "CV ouvert dans le navigateur. Après une modification, rouvrez-le ; le PDF vérifie la mise en page A4.",
                "success",
            )
        except Exception as error:  # noqa: BLE001
            self.show_error("Ouverture impossible", str(error))

    # -- export (the choices are on the Exports page: one button, whatever the formats)
    def export(self) -> None:
        """« Exporter N fichiers »: the PDF of every ticked CV (graphique, ATS), then the Word files, if asked."""
        if self.busy:
            return
        request = self.exports_page.selection()
        if not request.cv_ids:
            self.set_status("Cochez au moins un CV à exporter.", "error")
        elif not request.formats:
            self.set_status("Choisissez au moins un format à exporter.", "error")
        elif request.pdf_jobs:
            self.pdf(request)
        else:
            self.word(request)

    def pdf(self, request: ExportRequest) -> None:
        """The PDF of the request, one CV after the other; the Word files follow when they are asked too."""
        try:  # the CVs as typed, like the preview: nothing is saved, the "Non enregistré" state stays as it is
            if self._nothing_to_print(request.cv_ids):
                return
            self._export_documents = self._print_documents(request.cv_ids)
            queue: list[tuple[str, list[tuple[Path, str | None]]]] = []
            for cv_id in request.cv_ids:
                jobs: list[tuple[Path, str | None]] = [
                    (
                        engine.render_profile(
                            cv_id,
                            request.final,
                            layout=layout,
                            output_suffix=suffix,
                            documents=self._export_documents[cv_id],
                        ),
                        layout,
                    )
                    for layout, suffix in request.pdf_jobs
                ]
                queue.append((cv_id, jobs))
        except Exception as error:  # noqa: BLE001
            self.show_error("Export impossible", str(error))
            return
        self._request = request
        self._queue, self._printed, self._printing, self._verified = queue, [], len(queue), []
        self._set_busy(True)
        pdfs = len(request.cv_ids) * len(request.pdf_jobs)
        self.set_status(f"Création et vérification de {pdfs} PDF A4… un instant !")
        self._export_next()

    def word(self, request: ExportRequest) -> None:
        """One .docx per ticked CV in `output/` (the ATS content, to be edited in Word); Word alone, without a PDF."""
        try:  # as for the PDF: the CVs as typed, nothing is saved
            if self._nothing_to_print(request.cv_ids):
                return
            self._export_documents = self._print_documents(request.cv_ids)
            made = self._write_word(request)
        except Exception as error:  # noqa: BLE001 - whatever fails, say why and write nothing more
            self.show_error("Export impossible", str(error))
            return
        names = ", ".join(path.name for path in made)
        self.set_status(
            f"Fichier Word créé dans le dossier output : {names}. Une colonne, sans décor : à retoucher dans Word."
            + self._unsaved_note(),
            "success",
        )
        self._refresh_files()

    def _write_word(self, request: ExportRequest) -> list[Path]:
        return [
            docx_export.write_cv(documents["profil"], documents["cv"], engine.ROOT / "output", request.final)
            for documents in self._export_documents.values()
        ]

    def _export_next(self) -> None:
        self._current_cv, jobs = self._queue.pop(0)
        documents = self._export_documents[self._current_cv]
        self._export = ExportController(jobs, documents["cv"], self.pdf_renderer, self, profile=documents["profil"])
        self._export.done.connect(self._export_done)
        self._export.start()

    def _export_done(self, success: bool, result: Any) -> None:
        if self._export is not None:
            self._verified += self._export.summaries
            self._export.deleteLater()
        self._export = None
        if success:
            self._printed += result
            if self._queue:
                self._export_next()
                return
        self.pdf_renderer.close()  # frees the web page between two exports
        words: list[Path] = []
        failure = ""
        if success and self._request.word:  # the PDF are made and verified: the Word files come last
            try:
                words = self._write_word(self._request)
            except Exception as error:  # noqa: BLE001 - the PDF stay, say why the Word files do not
                failure = f"Les PDF sont créés, mais pas les fichiers Word : {error}"
        self._set_busy(False)
        self._refresh_files()
        if failure:
            self.show_error("Export incomplet", failure, "Export Word interrompu. Les PDF sont conservés.")
        elif success:
            made = f" Word créé : {', '.join(path.name for path in words)}." if words else ""
            if len(self._printed) > OPEN_FOLDER_FROM:
                self.open_path(engine.ROOT / "output")
                self.set_status(
                    f"C’est prêt ! {len(self._printed)} PDF vérifiés, dans le dossier output.{made} "
                    f"{self._verified_text()}{self._unsaved_note()}".strip(),
                    "success",
                )
            else:
                for path in self._printed:
                    self.open_path(path)
                names = ", ".join(path.name for path in self._printed)
                self.set_status(
                    f"C’est prêt ! PDF vérifiés et ouverts : {names}.{made} "
                    f"{self._verified_text()}{self._unsaved_note()}".strip(),
                    "success",
                )
        else:
            text = str(result) if self._printing == 1 else f"{self.all_cv_names[self._current_cv]} : {result}"
            self.show_error("Export impossible", text, "Export interrompu. Le PDF précédent est conservé.")

    def _verified_text(self) -> str:
        return " ".join(dict.fromkeys(self._verified))

    def _unsaved_note(self) -> str:
        """An export prints the CVs as typed and saves nothing: say it when there is something unsaved."""
        return (
            " Vos modifications ne sont pas enregistrées : l’export les contient, les fichiers du CV non."
            if self.dirty
            else ""
        )

    # -- quality checks
    def _theme_text(self) -> str:
        return str(self.appearance.apply_to((engine.ROOT / "styles/theme.css").read_text(encoding="utf-8")))

    def _fresh_measures(self, cv_id: str) -> dict[str, checks.Measurement]:
        """The layout measured on the preview of this CV for the documents as they are now (stale ones are dropped)."""
        return {
            fmt: measure
            for (name, fmt), (measure, stamp) in self._measures.items()
            if name == cv_id and stamp == self._edit_stamp
        }

    def _cv_findings(
        self, profile: dict[str, Any], cv: dict[str, Any], *, final: bool = False, html: dict[str, str] | None = None
    ) -> list[checks.Finding]:
        found = checks.check_cv(
            profile,
            cv,
            theme=self._theme_text(),
            measurements=self._fresh_measures(cv["id"]),
            html=html,
            final=final,
            example=progress.starter_example(),
        )
        if cv["id"] not in self.other_cvs:
            return found
        return [  # "Aller à" must know the library of a CV that is not on screen
            dataclasses.replace(f, target=dataclasses.replace(f.target, cv=cv["id"])) if f.target else f for f in found
        ]

    def _quality_blockers(
        self, profile: dict[str, Any], cvs: dict[str, dict[str, Any]]
    ) -> list[tuple[str, str, str | None]]:
        """The blocking findings of every CV as the Accueil steps want them: (text, space, section)."""
        blockers: list[tuple[str, str, str | None]] = []
        for cv_id, cv in cvs.items():
            for finding in self._cv_findings(profile, cv, final=True):
                target = finding.target
                if finding.severity != checks.BLOQUANT or target is None:
                    continue
                section = cv_id if target.space == CVS else target.section if target.space == PROFILE else None
                blockers.append((f"{self.cv_names.get(cv_id, cv_id)} : {finding.title}", target.space, section))
        return blockers

    def _quality_marks(
        self, models: Mapping[str, tuple[dict[str, Any], dict[str, Any]]]
    ) -> tuple[dict[str, dict[str, int]], dict[str, list[str]]]:
        """The severity counts of each CV and the titles of its problems (the tooltip of its quality mark)."""
        per_cv = {cv_id: self._cv_findings(profile, cv) for cv_id, (profile, cv) in models.items()}
        counts = {cv_id: checks.counts(findings) for cv_id, findings in per_cv.items()}
        details = {
            cv_id: [
                finding.title
                for severity in (checks.BLOQUANT, checks.A_VERIFIER)
                for finding in findings
                if finding.severity == severity
            ]
            for cv_id, findings in per_cv.items()
        }
        return counts, details

    def _preview_settled(self) -> None:
        """The preview ended a render: what it measured is good for the documents it read (`_input_stamp`)."""
        for key in self.preview_page.measured_keys():
            self._measures[key] = (self.preview_page.measures[key], self._input_stamp)
        self._quality_timer.start()

    def _final_blockers(self, profile: dict[str, Any], cv: dict[str, Any]) -> list[str]:
        """Why the final export of this CV is refused, from the documents the export prints (the engine's rules)."""
        documents = document.preview_documents(profile, cv)
        return engine.final_blockers(model.normalise_profile(documents["profil"]), model.normalise_cv(documents["cv"]))

    def _quality_soon(self) -> None:
        """The checks are redone in a moment: the panel on screen says so instead of keeping a result about older text."""
        current = self.stack.currentWidget()
        chosen = self.exports_page.selection()
        if current is self.spaces[EXPORTS] and chosen.cv_ids and chosen.formats:  # (nothing chosen: it says so itself)
            self.exports_page.quality.set_pending(CHECKING)
        elif current is self.spaces[PREVIEW]:
            self.preview_panel.set_pending(CHECKING)
        self._quality_timer.start()

    def _refresh_quality(self) -> None:
        """Redo the checks for what is on screen: the badges (Mes CV), the Exports panel or the preview panel."""
        self._quality_timer.stop()
        current = self.stack.currentWidget()
        if current is self.spaces[HOME]:
            self._refresh_home()
            return
        if current not in (self.spaces[CVS], self.spaces[EXPORTS], self.spaces[PREVIEW]):
            return
        try:
            profile, cvs = self._current_model()
        except ValueError:  # something is half typed: the badges keep what they showed, the panels say they wait
            if current is self.spaces[EXPORTS]:
                self.exports_page.quality.set_pending(HALF_TYPED)
            elif current is self.spaces[PREVIEW]:
                self.preview_panel.set_pending(HALF_TYPED)
            return
        names = self.all_cv_names
        if current is self.spaces[CVS]:
            counts, details = self._quality_marks({cv_id: (profile, cv) for cv_id, cv in cvs.items()})
            self.cv_list.set_quality(counts, details)
            if self._open_cv in counts:
                self.cv_quality.set_counts(counts[self._open_cv])
        elif current is self.spaces[EXPORTS]:
            request = self.exports_page.selection()
            try:
                models = self._models(list(names))  # every CV of the list shows its quality mark
            except ValueError:
                self.exports_page.quality.set_pending(HALF_TYPED)
                return
            counts, details = self._quality_marks(models)
            self.exports_page.set_quality(
                {cv_id: cv_library.quality_state(count) for cv_id, count in counts.items()},
                {cv_id: cv_library.problems_text(titles) for cv_id, titles in details.items()},
            )
            if not request.cv_ids or not request.formats:
                self.exports_page.quality.set_pending(CHOOSE_CV if not request.cv_ids else CHOOSE_FORMAT)
                self.exports_page.set_blockers([])
                return
            wanted = tuple(dict.fromkeys(kind for key in request.formats for kind in EXPORT_FORMATS[key]))
            pdf_formats = tuple(key for key in request.formats if key != "word")
            sections, unmeasured, blocked = [], [], []
            for cv_id in request.cv_ids:
                profile, cv = models[cv_id]
                if request.final:  # the engine's own answer, said before the click (never a rule of the panel's own)
                    reasons = self._final_blockers(profile, cv)
                    if reasons:
                        blocked.append((names[cv_id], reasons))
                theme_text = self._theme_text()
                html = (
                    {"ats": checks.ats_html(profile, cv, theme_text) or ""}
                    if {"ats", "word"} & set(request.formats)
                    else None
                )
                found = [
                    f for f in self._cv_findings(profile, cv, final=request.final, html=html) if f.format in wanted
                ]
                sections.append(PanelSection(names[cv_id], found, cv_id))
                if not set(pdf_formats) <= set(self._fresh_measures(cv_id)):
                    unmeasured.append(names[cv_id])
            measured = sorted({fmt for cv_id in request.cv_ids for fmt in self._fresh_measures(cv_id)})
            note = NOT_MEASURED.format(names=", ".join(f"« {n} »" for n in unmeasured)) if unmeasured else ""
            self.exports_page.quality.set_report(
                sections, checks.checked_summary(measured), note, names, partial=bool(unmeasured)
            )
            self.exports_page.set_blockers(blocked)
        else:
            name = self.version_combo.currentData()
            if name is None:
                self.preview_panel.set_pending(CHOOSE_CV)
                return
            try:
                profile, cv = self._models([name])[name]
            except ValueError:
                self.preview_panel.set_pending(HALF_TYPED)
                return
            panes = {pane.key: pane for pane in self.preview_page.wanted_panes()}
            html = {"ats": panes["ats"].html} if "ats" in panes and panes["ats"].html else None
            shown = (checks.TOUS, *panes)
            found = [
                f
                for f in self._cv_findings(profile, cv, final=self.final_box.isChecked(), html=html)
                if f.format in shown
            ]
            measured = sorted(set(self._fresh_measures(name)) & set(panes))
            note = "" if len(measured) == len(panes) else "La mise en page se mesure quand l’aperçu est dessiné."
            self.preview_panel.set_report(
                [PanelSection("", found, name)],
                checks.checked_summary(measured),
                note,
                names,
                partial=len(measured) != len(panes),
            )

    def jump_to(self, target: checks.Target) -> None:
        """ "Aller à" of a finding: open the space and put the keyboard on the field, the item or the setting at fault."""
        if target.space == PROFILE:
            if target.cv in self.other_cvs and not self.library_ctl.switch(self.other_cvs[target.cv]["langue"]):
                return
            self.goto(PROFILE, target.section)
            self.profile_editor.focus_item(target.section, target.element, target.field)
        elif target.space == CVS and (target.cv in self.cvs or target.cv in self.other_cvs):
            self.show_cv(target.cv)
            self.cv_editor.focus_part(target.section)
            QTimer.singleShot(0, lambda: self.cv_editor.focus_part(target.section))  # once the page is laid out
        elif target.space == APPEARANCE:
            self.show_page(APPEARANCE)
            if target.cv in self.cvs:
                self.look_space.select(target.cv)
            widget = self.look_panel.focus_part(target.field)
            if widget is not None:
                scroll = self.pages[APPEARANCE]
                scroll.ensureWidgetVisible(widget, 0, 80)
                QTimer.singleShot(0, lambda: scroll.ensureWidgetVisible(widget, 0, 80))

    # -- closing
    def closeEvent(self, event: QCloseEvent) -> None:
        if self.busy:
            self.show_info("Export en cours", "Attendez la fin de l’export avant de fermer.")
            event.ignore()
            return
        if self.dirty and not self._leaving:
            choice = self.ask_unsaved()
            if choice == "cancel" or (choice == "save" and not self.save()):
                event.ignore()
                return
        recovery.clear_draft(engine.ROOT)  # saved, or discarded on purpose: nothing to recover
        self._autosave_timer.stop()
        self._idle_timer.stop()
        if app := QApplication.instance():
            app.removeEventFilter(self)
        self.pdf_renderer.close()
        self.thumbnails.close()
        self.preview_page.shutdown()
        event.accept()

    # -- data safety (ADR 0009): draft, export, import, restore, demonstration
    def set_autosave(self, enabled: bool) -> None:
        self._autosave_on = enabled
        try:
            recovery.set_autosave(engine.ROOT, enabled)
        except OSError:
            pass  # the choice holds for this session
        if not enabled:
            self._idle_timer.stop()
            recovery.clear_draft(engine.ROOT)
        elif self.dirty:
            self._idle_timer.start()
        self.set_status("Sauvegarde automatique activée." if enabled else "Sauvegarde automatique désactivée.")

    def autosave_now(self) -> bool:
        """Write the draft (never the user's files) when something changed since the last one; True when written."""
        if not self._autosave_on or not self.dirty or self.busy or self._edit_stamp == self._autosaved_stamp:
            return False
        try:
            ws = self._workspace_now()
            theme_text = self.appearance.apply_to((engine.ROOT / "styles/theme.css").read_text(encoding="utf-8"))
            written = recovery.write_workspace_draft(
                engine.ROOT,
                ws,
                theme_text,
                self.images.payload(self.images.ids()),
                self.appearance.state(),
                self.library_code,
            )
        except (ValueError, OSError):
            return False  # half typed or a full disk: the next round tries again, the user is not interrupted
        if written:
            self._autosaved_stamp = self._edit_stamp
            if self.status.property("level") != "error":
                self.set_status(f"Brouillon enregistré à {datetime.now():%H:%M}")
        return written

    def _ask_recovery(self, draft: recovery.Draft) -> str:
        """ "restore" or "discard"."""
        box = QMessageBox(
            QMessageBox.Icon.Question,
            "Récupérer mon travail non enregistré",
            f"SeaV ne s’est pas fermé normalement. Un brouillon de votre travail a été gardé {draft.when()}.\n\n"
            "Vos fichiers n’ont pas été modifiés. Voulez-vous retrouver ce brouillon (vous pourrez le vérifier avant "
            "d’enregistrer) ou le supprimer ?",
            parent=self,
        )
        restore = box.addButton("Récupérer mon travail", QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton("Supprimer le brouillon", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(restore)
        box.setEscapeButton(restore)  # Escape never destroys anything
        box.exec()
        return "discard" if box.clickedButton() is discard else "restore"

    def offer_recovery(self) -> bool:
        """After a crash: offer the draft left by the last session. True when it was put back in the editor."""
        if not recovery.has_draft(engine.ROOT):
            return False
        try:
            draft = recovery.read_draft(engine.ROOT)
        except recovery.DraftError as error:
            kept = recovery.quarantine(engine.ROOT)
            title = "Ancien brouillon" if isinstance(error, recovery.OldDraftError) else "Brouillon abîmé"
            self.show_info(title, f"{error}\nIl est gardé dans {kept.relative_to(engine.ROOT)} pour vous.")
            return False
        if self._ask_recovery(draft) == "discard":
            recovery.clear_draft(engine.ROOT)
            return False
        for identifier, data in draft.pictures.items():
            if identifier not in self.images:
                self.images.put(identifier, data)
        ws = draft.workspace or self._draft_over_saved(draft)
        self._restore(
            {
                "ws": {"common": ws.common, "libraries": ws.libraries, "cvs": ws.cvs},
                "code": draft.code,
                "appearance": draft.appearance,
            }
        )
        self._set_dirty(True)  # it is unsaved work, whatever the files say
        self._edit_stamp += 1
        self._commit_history()
        self.set_status(f"Brouillon {draft.when()} récupéré : vérifiez-le, puis enregistrez.", "success")
        return True

    def _draft_over_saved(self, draft: recovery.Draft) -> model.Workspace:
        """A draft that holds only one library (an older one): the saved workspace with that library and its CVs put in."""
        ws = copy.deepcopy(self.saved)
        ws.common = copy.deepcopy(draft.common)
        ws.libraries[draft.code] = copy.deepcopy(draft.library)
        ws.cvs = {k: cv for k, cv in ws.cvs.items() if cv["langue"] != draft.code} | copy.deepcopy(draft.cvs)
        return ws

    def _ask_package(self) -> str:
        folder = engine.ROOT / DATA_EXPORTS
        path, _ = QFileDialog.getOpenFileName(
            self, "Importer des données", str(folder if folder.is_dir() else engine.ROOT), "Archives SeaV (*.zip)"
        )
        return path

    def _confirm(self, title: str, text: str, yes: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Warning, title, text, parent=self)
        accept = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is accept

    def _unsaved_ok(self, action: str) -> bool:
        """Before something that replaces the files: unsaved edits are saved, or knowingly left, or the action is off."""
        if not self.dirty:
            return True
        choice = self.ask_unsaved(f"Voulez-vous enregistrer vos modifications avant {action} ?")
        return not (choice == "cancel" or (choice == "save" and not self.save()))

    def _reload(self, message: str) -> None:
        """The files were replaced: close this window; __main__ opens a new one on them (nothing is patched in place)."""
        recovery.clear_draft(engine.ROOT)
        self.show_info("Terminé", message)
        self.switch_request, self.next_notice = "reload", message.splitlines()[0]
        self._leaving = True
        self.close()

    def export_data(self) -> Path | None:
        """One .zip of profile, CVs, pictures and style in `exports-donnees/` (never PDFs or backups, never over a file)."""
        if not self._unsaved_ok("d’exporter"):
            return None
        try:
            target = data_package.export_all(engine.ROOT, engine.ROOT / DATA_EXPORTS, __version__)
        except (OSError, data_package.PackageError) as error:
            self.show_error("Export impossible", describe_any(error))
            return None
        self.set_status(f"Données exportées : {DATA_EXPORTS}/{target.name}", "success")
        self._announce_export(target)
        return target

    def _announce_export(self, target: Path) -> None:
        box = self._box(QMessageBox.Icon.Information, "Données exportées", f"Votre archive est prête :\n{target}")
        folder = box.addButton("Ouvrir le dossier", QMessageBox.ButtonRole.ActionRole)
        box.exec()
        if box.clickedButton() is folder:
            self.open_path(target.parent)

    def import_data(self) -> bool:
        path = self._ask_package()
        if not path or not self._unsaved_ok("d’importer"):
            return False
        try:
            info = data_package.inspect_package(Path(path), engine.ROOT)
        except data_package.PackageError as error:
            self.show_error("Import impossible", f"{error}\n\nVos fichiers n’ont pas été modifiés.")
            return False
        if not self._confirm(
            "Importer ces données ?",
            f"{info.summary()}\n\nVotre profil, vos CV et vos images actuels seront remplacés par ceux de l’archive. "
            "Une copie complète de l’état actuel est faite avant dans backups/ ; l’import ne peut pas être annulé "
            "avec Annuler, la restauration de cette copie le peut.",
            "Importer",
        ):
            info.cleanup()
            return False
        try:
            with concurrency.WriteLock(engine.ROOT):
                backup = data_package.replace_workspace(engine.ROOT, info.staging, "import")
        except (OSError, data_package.PackageError) as error:
            info.cleanup()
            self.show_error("Import impossible", f"{describe_any(error)}\nVos fichiers sont restés comme avant.")
            return False
        self._reload(
            f"Données importées.\nVos anciennes données sont gardées dans backups/{backup.name} "
            "(Fichier > Restaurer une sauvegarde…)."
        )
        return True

    def _ask_backup(self) -> backups.Backup | None:
        dialog = RestoreDialog(engine.ROOT, self)
        dialog.folder_requested.connect(lambda: self.open_path(engine.ROOT / "backups"))
        return dialog.chosen if dialog.exec() else None

    def restore_backup(self) -> bool:
        entry = self._ask_backup()
        if entry is None or not self._unsaved_ok("de restaurer"):
            return False
        if not self._confirm(
            "Restaurer cette sauvegarde ?",
            f"Sauvegarde du {entry.when:%d/%m/%Y à %H:%M:%S} ({entry.kind}).\nCV : {', '.join(entry.cv_names) or 'aucun'}.\n\n"
            "L’état actuel de vos fichiers est d’abord copié dans une nouvelle sauvegarde ; aucune sauvegarde n’est supprimée.",
            "Restaurer",
        ):
            return False
        try:
            with concurrency.WriteLock(engine.ROOT):
                safety = backups.restore(engine.ROOT, entry)
        except (OSError, data_package.PackageError) as error:
            self.show_error("Restauration impossible", f"{describe_any(error)}\nVos fichiers sont restés comme avant.")
            return False
        self._reload(f"Sauvegarde restaurée.\nL’état d’avant est gardé dans backups/{safety.name}.")
        return True

    # -- fill the profile with an AI (ADR 0011): the template out, the answer back in
    def _ask_template_mode(self) -> str:
        """ "empty", "filled" or "" (cancelled); replaced in tests."""
        box = QMessageBox(
            QMessageBox.Icon.Question,
            "Obtenir le modèle",
            "Quel modèle voulez-vous ?\n\nLe modèle vide sert à partir de zéro. Le modèle prérempli contient votre "
            "profil actuel : votre IA peut le compléter ou le nettoyer.",
            parent=self,
        )
        empty = box.addButton("Modèle vide", QMessageBox.ButtonRole.AcceptRole)
        filled = box.addButton("Prérempli avec mon profil", QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(empty)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        return "empty" if clicked is empty else "filled" if clicked is filled else ""

    def _ask_template_path(self) -> str:
        start = engine.ROOT.parent / profile_markdown.DEFAULT_NAME  # Documents, next to the workspace folder
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Enregistrer le modèle",
            str(profile_markdown.free_path(start)),
            "Modèle Markdown (*.md)",
            options=QFileDialog.Option.DontConfirmOverwrite,  # an existing file is never reused: the next name is taken
        )
        return path

    def get_template(self) -> Path | None:
        """Write the template (empty, or filled with the current profile) in a new file chosen by the user."""
        mode = self._ask_template_mode()
        if not mode:
            return None
        path = self._ask_template_path()
        if not path:
            return None
        text = profile_markdown.template(self.profile if mode == "filled" else None)
        try:
            target = profile_markdown.write_template(Path(path), text)
        except OSError as error:
            self.show_error("Modèle impossible", describe_any(error))
            return None
        self.set_status(f"Modèle enregistré : {target.name}", "success")
        box = self._box(
            QMessageBox.Icon.Information,
            "Modèle enregistré",
            f"Le modèle est prêt :\n{target}\n\nDonnez ce fichier à votre IA avec vos informations, puis importez sa "
            "réponse (Fichier > Importer mon profil depuis un fichier…).\n"
            "SeaV n’envoie rien sur Internet : c’est vous qui donnez le fichier à votre IA.",
        )
        folder = box.addButton("Ouvrir le dossier", QMessageBox.ButtonRole.ActionRole)
        box.exec()
        if box.clickedButton() is folder:
            self.open_path(target.parent)
        return target

    def _ask_import(self) -> profile_import.Outcome | None:
        dialog = ImportDialog(
            lambda: self.profile_editor.profile(strict=False),
            self.profile_editor.reserved_ids,
            engine.ROOT.parent,
            self,
            self.example_candidates,
            target=(self.library_code, self._library_labels().get(self.library_code, self.library_code)),
        )
        dialog.template_requested.connect(self.get_template)
        dialog.cleanup_requested.connect(lambda: self._clean_from_import(dialog))
        return dialog.outcome if dialog.exec() else None

    def _clean_from_import(self, dialog: ImportDialog) -> None:
        """The cleaning opened from the import dialog (on top of it): the import then sees the cleaned profile."""
        self.clean_examples(dialog)
        dialog.refresh_examples()

    def import_profile(self) -> bool:
        """The import dialog; what the user confirms becomes one ordinary, undoable edit of the profile."""
        outcome = self._ask_import()
        return outcome is not None and self.apply_import(outcome)

    def apply_import(self, outcome: profile_import.Outcome) -> bool:
        try:
            model.validate(outcome.profile, {})  # nothing is touched before the result is known to be valid
        except model.ModelError as error:
            self.show_error(
                "Import impossible", f"Le profil obtenu ne serait pas valide : {error}\nRien n’a été modifié."
            )
            return False
        self._commit_history()  # what was typed before the import is its own undo step
        self.profile_editor.load(copy.deepcopy(outcome.profile))
        self.profile_editor.changed.emit()
        self._follow_profile()
        self._commit_history()
        self.show_page(PROFILE)
        self.set_status(
            f"Profil importé : {outcome.added} élément(s) ajouté(s). Rien n’est enregistré tant que vous n’enregistrez "
            "pas ; Ctrl+Z annule l’import.",
            "success",
        )
        return True

    # -- remove the shipped examples (ADR 0012): list, choose, back up, then one undoable edit
    def _ask_cleanup(self, profile: dict[str, Any], cvs: dict[str, Any], parent: QWidget | None) -> Any:
        """The `example_cleanup.Plan` the user confirmed, or None; replaced in tests."""
        dialog = CleanupDialog(profile, cvs, engine.ROOT, parent or self)
        return dialog.plan if dialog.exec() else None

    def clean_examples(self, parent: QWidget | None = None) -> bool:
        try:
            profile, cvs = self._current_model()
        except ValueError as error:
            self.show_error("Nettoyage impossible", f"Corrigez d’abord votre profil : {error}")
            return False
        plan = self._ask_cleanup(profile, cvs, parent)
        return plan is not None and self.apply_cleanup(plan)

    def apply_cleanup(self, plan: example_cleanup.Plan) -> bool:
        """Back up the saved files, then make the cleaning one edit that Ctrl+Z undoes; nothing is saved here."""
        try:
            model.validate(plan.profile, plan.cvs)  # nothing is touched before the result is known to be valid
            backup = data_package.backup_current(engine.ROOT, "avant-nettoyage")
        except (OSError, ValueError) as error:  # ModelError and PackageError are ValueErrors
            self.show_error("Nettoyage impossible", f"{describe_any(error)}\nRien n’a été modifié.")
            return False
        self._commit_history()  # what was typed before is its own undo step
        self.cvs = copy.deepcopy(plan.cvs)
        self.profile_editor.load(copy.deepcopy(plan.profile))
        self.profile_editor.changed.emit()
        self._follow_profile()
        self._cvs_changed()
        if self._open_cv is not None:
            self._open_editor()
        self._commit_history()
        self._fix_tab_order()
        message = (
            f"{plan.count} exemple(s) retiré(s). Vos fichiers d’avant sont gardés dans backups/{backup.name} "
            "(Fichier > Restaurer une sauvegarde…). Rien n’est enregistré tant que vous n’enregistrez pas ; "
            "Ctrl+Z annule le nettoyage."
        )
        self.set_status(message, "success")
        self.show_info("Nettoyage fait", message)
        return True

    def start_demo(self) -> None:
        if self._unsaved_ok("d’ouvrir la démonstration"):
            self.switch_request, self._leaving = "demo", True
            self.close()

    def leave_demo(self) -> None:
        if self._unsaved_ok("de quitter la démonstration"):
            self.switch_request, self._leaving = "real", True
            self.close()
