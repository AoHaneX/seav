"""The integrated preview: the CV as it will be exported, drawn by the built-in PDF viewer of Qt WebEngine.

The HTML is rendered in memory from the documents being edited (saved or not), printed to A4 by the same
`PdfRenderer` that makes the exported PDFs, and the resulting PDF is shown in a `QWebEngineView`. Nothing is written
to the workspace: the files live in a per-session temporary folder that is removed when the window closes.
"""

from __future__ import annotations

import shutil
import time
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import QDir, QEvent, QObject, QRectF, QSize, Qt, QTemporaryDir, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QKeyEvent, QKeySequence, QPainter, QPalette, QPixmap, QShortcut, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from . import checks, document, engine, fill, model
from .fill_meter import FillMeter
from .pdf_engine import (
    ALLOWED_SCHEMES,
    MESSAGE_CLIPPED,
    MESSAGE_ENGINE,
    MESSAGE_HEADER,
    MESSAGE_OVERFLOW,
    MESSAGE_WRITE,
    PdfRenderer,
    local_path,
    make_local_page,
)
from .widgets import CheckBox, Combo, FlowLayout, repolish

REFRESH_DELAY = 1000  # ms of quiet after an edit before the preview redraws itself
STACK_BELOW = 840  # px: a narrower page stacks the two CVs of "Comparer" (side by side each would be under 400 px wide)
SWAP_MS = 300  # pause between a new PDF finishing to load and its swap with the one on screen (the viewer paints late)
STALE_DAYS = 1  # session folders older than this are leftovers of a crashed session
STACKED_HEIGHT = 380  # px: minimum height of each CV when stacked (the page then scrolls)
SETTLE_MS = 350  # a viewer that has just changed size is given this long to fit the page again before it is shown
SHOT_MS = 450  # a picture of the CV on screen is taken this long after the reader's last move (it feeds the veil)
SHOT_TRIES = 12  # how many times a picture that came out unpainted is taken again
PAINT_MS = 60  # a viewer that has just been shown is looked at this often until it has painted the page
PAINT_TRIES = 40  # ... at most this many times (then it is shown as it is)
LOAD_TIMEOUT = 8000  # ms: a PDF that has not announced itself by then is shown as it is (the viewer says what is wrong)
FIT_WIDTH, FIT_PAGE = 0, -1  # the two zooms that follow the size of the pane (the others are percents)
ZOOM_MIN, ZOOM_MAX = 25, 400  # the limits of a zoom by Ctrl + wheel or by keys
VIEWER_FRAGMENT = "toolbar=0&navpanes=0&view=FitH"  # the viewer without its own toolbar, page fitted to the width
ZOOMS = (
    ("Largeur", FIT_WIDTH),
    ("Page entière", FIT_PAGE),
    ("50 %", 50),
    ("75 %", 75),
    ("100 %", 100),
    ("125 %", 125),
    ("150 %", 150),
    ("200 %", 200),
)


def viewer_fragment(zoom: int) -> str:
    """The open parameters of the PDF viewer: fitted to the width (`FIT_WIDTH`), the whole sheet in view (`FIT_PAGE`),
    or at `zoom` percent."""
    if zoom == FIT_PAGE:
        return "toolbar=0&navpanes=0&view=Fit"
    return VIEWER_FRAGMENT if not zoom else f"toolbar=0&navpanes=0&zoom={zoom}"


VIEWER_SCHEMES = (*ALLOWED_SCHEMES, "chrome-extension", "chrome")  # the viewer is an extension of Chromium

MODES = (("graphique", "CV graphique"), ("ats", "CV ATS"), ("compare", "Comparer"))
LAYOUTS = (("graphique", "visuel", "CV graphique", "Graphique"), ("ats", "ats", "CV ATS", "ATS"))
WAITING = "Je prépare l’aperçu de votre CV…"
UPDATING = "Mise à jour de l’aperçu…"
REPAIR = "Corrigez ce point : l’aperçu se met à jour tout seul ensuite."
RETRY = "Cliquez sur Actualiser pour réessayer."
EMPTY = (
    "Votre CV est encore vide : il n’y a rien à afficher.\n\nCommencez par vos coordonnées dans Mon profil ; "
    "l’aperçu apparaît dès qu’il y a quelque chose à montrer."
)
ENGINE_TEXT = (
    "Le moteur qui affiche l’aperçu n’a pas pu démarrer sur cet ordinateur. Vous pouvez tout de même exporter."
)
WRITE_TEXT = "L’aperçu n’a pas pu être écrit dans le dossier temporaire de l’ordinateur."
PREVIEW_TEXTS = {MESSAGE_ENGINE: ENGINE_TEXT, MESSAGE_WRITE: WRITE_TEXT}  # the export's wording does not fit here


@dataclass(frozen=True)
class PreviewInput:
    """What the preview draws: the unsaved documents (`{"profil", "cv"}` as `engine.load_documents` returns them), the theme and the options."""

    name: str
    documents: dict[str, Any]
    theme: str
    final: bool = False


def page_summary(pages: int, maximum: int) -> tuple[str, str]:
    """The page-count wording and its level (`ok` or `warn`)."""
    if pages <= maximum:
        return (f"{pages} page{'s' if pages > 1 else ''} A4", "ok")
    limit = "" if maximum == 1 else f" (maximum {maximum})"
    return (f"Dépasse : {pages} pages{limit} — raccourcissez un texte ou retirez un élément.", "warn")


def remove_stale_folders(root: Path | None = None) -> None:
    """Delete the session folders that a crashed or killed session left in the temporary folder.

    shortcut: judged by age, since a folder that another running session still uses cannot be told apart; a session
    left idle for more than a day loses its folder and the next refresh says so in the page.
    """
    limit = time.time() - STALE_DAYS * 86400
    for folder in (root or Path(QDir.tempPath())).glob("seav-apercu-*"):
        try:
            if folder.is_dir() and folder.stat().st_mtime < limit:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass


class TabEscape(QObject):
    """Tab and Shift+Tab inside a viewer leave it: Chromium would keep the focus in its own page (a keyboard trap)."""

    leave = Signal(bool)  # True: forward (Tab), False: backward (Shift+Tab)

    def __init__(self, view: QWidget) -> None:
        super().__init__(view)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt name
        if event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            blocked = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
            if event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab) and not event.modifiers() & blocked:
                shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                self.leave.emit(event.key() == Qt.Key.Key_Tab and not shift)
                return True
        return False


class Segment(QPushButton):
    """A button of the format toggle: the arrow keys check the neighbour (like radio buttons), Tab stops once."""

    stepped = Signal(object, int)  # (this button, -1 or +1)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt name
        steps = {Qt.Key.Key_Left: -1, Qt.Key.Key_Up: -1, Qt.Key.Key_Right: 1, Qt.Key.Key_Down: 1}
        step = steps.get(Qt.Key(event.key()))
        if step is None:
            super().keyPressEvent(event)
        else:
            self.stepped.emit(self, step)


@dataclass
class Slot:
    """One viewer of a pane with the objects that belong to it (page, interceptor, profile) and what it was given."""

    view: Any
    objects: list[Any]
    interceptor: Any
    pdf: Path | None = None  # the file it loads (or shows)
    cv: str = ""  # the CV that file draws
    signature: str = ""  # what that file draws (`engine.pdf_signature`)
    zoom: int = FIT_WIDTH  # the zoom it was opened at


def _once(parent: QObject, action: Callable[[], None]) -> QTimer:
    """A single-shot timer that runs `action` (started with `start(ms)`)."""
    timer = QTimer(parent)
    timer.setSingleShot(True)
    timer.timeout.connect(action)
    return timer


def _colours(picture: QPixmap) -> Counter[int]:
    """The colours found on a grid of points of a picture, with how often each one was met."""
    image = picture.toImage()
    step_x, step_y = max(1, image.width() // 12), max(1, image.height() // 8)
    return Counter(image.pixel(x, y) for x in range(0, image.width(), step_x) for y in range(0, image.height(), step_y))


class Veil(QWidget):
    """Hides a viewer while it settles: the last picture of the CV, scaled the way the viewer will scale it (or a
    message). A PDF viewer that has just been resized, shown again or opened paints late: a dark area, or the page at
    its old zoom, cut off. That is never put in front of the reader."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.picture: QPixmap | None = None
        self.zoom = FIT_WIDTH
        self.backdrop = QColor()
        self.text = ""
        self.hide()

    def cover(self, picture: QPixmap | None, zoom: int, backdrop: QColor, text: str = "") -> None:
        self.picture, self.zoom, self.backdrop, self.text = picture, zoom, backdrop, text
        self.raise_()
        self.show()
        self.update()

    def paintEvent(self, _event: Any) -> None:  # noqa: N802 - Qt name
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.backdrop if self.backdrop.isValid() else self.palette().window())
        if self.picture is None:
            if self.text:
                painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
                painter.drawText(
                    self.rect().adjusted(16, 16, -16, -16),
                    Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                    self.text,
                )
            return
        size = self.picture.deviceIndependentSize()
        width, height = float(self.width()), float(self.height())
        if self.zoom == FIT_WIDTH:  # the viewer fits the width: the picture follows the new width, from the top
            scale, left, top = width / size.width(), 0.0, 0.0
        elif self.zoom == FIT_PAGE:  # the whole sheet, centred
            scale = min(width / size.width(), height / size.height())
            left, top = (width - size.width() * scale) / 2, (height - size.height() * scale) / 2
        else:  # a fixed zoom: the viewer keeps its scale, only the visible part changes
            scale, left, top = 1.0, (width - size.width()) / 2, 0.0
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(
            QRectF(left, top, size.width() * scale, size.height() * scale), self.picture, QRectF(self.picture.rect())
        )


class Pane(QFrame):
    """One CV: its title, two PDF viewers taking turns (created on the first PDF) and, when there is no PDF, a message.

    A new PDF loads in the viewer that is not on screen; the two swap once it has painted, so the CV on screen never
    blinks out while the next one loads. A veil (the last picture of the CV) hides the viewer while it re-fits itself
    after a change of size, so that nothing half-drawn is ever shown. A PDF that draws exactly what is on screen is not
    loaded again: the reader keeps the zoom and the place in the document.
    """

    leave = Signal(object, bool)  # (this pane, forward): Tab or Shift+Tab pressed in its viewer
    wheel_zoom = Signal(int)  # Ctrl + wheel over the viewer: +1 (in) or -1 (out)

    def __init__(self, key: str, layout: str, title: str, short: str) -> None:
        super().__init__()
        self.key, self.layout_name, self.title_text, self.short = key, layout, title, short
        self.setObjectName("previewPane")
        self.html: str | None = None  # the HTML last printed (or refused) here: an identical one is not printed again
        self.settled = False  # false until the last request for this pane has been answered
        self.pdf: Path | None = None  # the PDF the pane is meant to show now
        self.cv = ""  # the CV that PDF draws: another CV's PDF is never kept on screen under a new name
        self.signature = ""
        self.zoom = (
            FIT_WIDTH  # percent; FIT_WIDTH: the page fitted to the width of the viewer, FIT_PAGE: the whole sheet
        )
        self.pages = 0
        self.maximum = 1
        self.titles: dict[str, str] = {}  # the custom section titles of the CV (they are what the PDF must show)
        self.required: tuple[str, ...] = ()  # the sections that the export would insist on finding in this CV
        self.missing: list[str] = []  # required sections that are not in the printed PDF (cut off by the sheet)
        self.fill: fill.Fill | None = None  # how much of its sheets the printed PDF takes (the meter shows it)
        self.error = ""
        self.empty = False  # nothing to show yet (a blank profile): a calm message, not an error
        self._files: list[Path] = []
        self._slots: list[Slot] = []
        self._front: Slot | None = None  # the viewer on screen
        self._target: Slot | None = None  # the viewer loading the newest PDF (the front one when nothing is loading)
        self._token = 0  # changes with each PDF: a late answer of an older one is ignored
        self._escape: TabEscape | None = None
        self._moved = 0.0  # when the viewer last changed size (monotonic seconds)
        self._shot: QPixmap | None = None  # the last picture of the CV on screen, for the veil
        self._shot_zoom = FIT_WIDTH
        self._shot_backdrop = QColor()  # the colour that dominates that picture: the paper, or the viewer's background
        self._shot_tries = 0  # pictures that came out unpainted since the last good one (the viewer paints late)
        self._paint_tries = 0  # looks at the viewer that has just been shown, since it was shown
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(6)
        self.title = QLabel(title)
        self.title.setObjectName("subTitle")
        outer.addWidget(self.title)
        holder = QWidget()
        self.stack = QStackedLayout(holder)
        self.message = QLabel(WAITING)
        self.message.setObjectName("previewMessage")
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.message.setAccessibleName(f"Message de l’aperçu : {title}")
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.stack.addWidget(self.message)
        self.viewers = QWidget()  # the two viewers, one over the other: the current one is raised
        self.layers = QStackedLayout(self.viewers)
        self.layers.setStackingMode(QStackedLayout.StackingMode.StackAll)
        self.stack.addWidget(self.viewers)
        self._veil = Veil(self.viewers)
        self.viewers.installEventFilter(self)
        self._settle = _once(self, self._settled)  # the viewer has had time to fit the page again
        self._shot_timer = _once(self, self._take_shot)  # the reader stopped moving: remember what is on screen
        self._paint = _once(self, self._uncover)  # is the viewer that was shown painted yet?
        self._watchdog = _once(self, self._gave_up)  # a PDF that never says it has loaded
        outer.addWidget(holder, 1)

    @property
    def view(self) -> Any:
        """The viewer on screen (the one loading the first PDF while nothing is shown yet)."""
        slot = self._front or self._target
        return slot.view if slot is not None else None

    def shows_a_cv(self) -> bool:
        return self._front is not None

    def show_message(self, text: str, failed: bool) -> None:
        self._token += 1  # a PDF still loading is no longer wanted on screen
        self._stop_waiting()
        self._shot = None  # that picture is of a CV that is no longer asked for
        self.message.setText(text)
        self.message.setProperty("level", "error" if failed else "info")
        repolish(self.message)
        self.stack.setCurrentWidget(self.message)
        self._front = self._target = None

    def reset_to(self, text: str) -> None:
        """Another CV is asked for: say that it is being prepared in place of the previous one (never the old CV under
        the new name)."""
        self.pdf, self.pages, self.cv, self.signature, self.missing = None, 0, "", "", []
        self.show_message(text, False)

    def show_empty(self) -> None:
        """Say that the CV has nothing to show yet, in place of the CV (nothing is printed)."""
        self.error, self.pdf, self.pages, self.missing, self.empty = "", None, 0, [], True
        self.show_message(EMPTY, False)

    def fail(self, text: str, repair: bool = True) -> None:
        """Write an error in place of the CV; `repair` for a content problem to fix, else a retry is suggested."""
        self.error, self.empty = text, False
        self.pdf, self.pages, self.missing = None, 0, []
        self.show_message(
            f"L’aperçu du {self.title_text} n’a pas pu être créé.\n\n{text}\n\n{REPAIR if repair else RETRY}", True
        )

    def show_pdf(self, pdf: Path, pages: int, cv: str = "", reload: bool = False) -> None:
        """Show a printed PDF of the CV `cv`; the viewers are created here, the first time, so that starting the app
        costs nothing. A PDF that draws what is on screen already is dropped: the reader keeps place and zoom.
        `reload` opens `pdf` again, at the zoom the pane has now."""
        signature = engine.pdf_signature(pdf)
        front = self._front
        if (
            not reload
            and front is not None
            and (front.cv, front.signature, front.zoom) == (cv, signature, self.zoom)
            and front.pdf is not None
        ):
            self._token += 1  # whatever was loading is no longer wanted
            self._target = front
            self._stop_waiting()
            self.error, self.empty, self.pages = "", False, pages
            self.pdf, self.cv, self.signature = front.pdf, cv, signature
            pdf.unlink(missing_ok=True)
            self.forget_old_files()
            return
        self.error, self.pdf, self.pages, self.empty = "", pdf, pages, False
        self.cv, self.signature = cv, signature
        if pdf not in self._files:
            self._files.append(pdf)
        try:
            if not self._slots or (len(self._slots) < 2 and self._front is not None):
                self._create_slot()
        except ImportError:
            self.fail("L’affichage du CV n’a pas pu démarrer sur cet ordinateur.", repair=False)
            return
        slot = self._target = next((s for s in self._slots if s is not self._front), self._slots[0])
        slot.pdf, slot.cv, slot.signature, slot.zoom = pdf, cv, signature, self.zoom
        files = {local_path(path) for path in self._files}
        for each in self._slots:
            each.interceptor.files = files  # a viewer opens the preview PDFs and nothing else on the disk
        self._token += 1
        if self._front is None:  # nothing on screen yet: the viewer must be shown to lay itself out, under a veil
            self.stack.setCurrentWidget(self.viewers)
            self._veil.setGeometry(self.viewers.rect())
            self._veil.cover(None, self.zoom, QColor(), WAITING)
        url = QUrl.fromLocalFile(str(pdf))
        url.setQuery(f"n={self._token}")  # another address each time: the viewer ignores a load of the one it holds
        url.setFragment(viewer_fragment(self.zoom))
        slot.view.setUrl(url)
        self._watchdog.start(LOAD_TIMEOUT)
        description = f"{self.title_text}, {page_summary(pages, self.maximum)[0]}"
        for each in self._slots:
            each.view.setAccessibleName(f"Aperçu : {self.title_text}")
            each.view.setAccessibleDescription(description)

    def apply_zoom(self) -> None:
        """The zoom changed: open the PDF on screen again at the new size (nothing is printed again)."""
        if self.pdf is not None and self._front is not None and self._front.zoom != self.zoom:
            self.show_pdf(self.pdf, self.pages, self.cv, reload=True)

    def _create_slot(self) -> None:
        from PySide6.QtWebEngineWidgets import QWebEngineView

        profile, interceptor, page = make_local_page(self, VIEWER_SCHEMES, viewer=True)
        view = QWebEngineView(self)
        view.setPage(page)
        view.setMinimumSize(QSize(200, 160))
        view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        slot = Slot(view, [page, interceptor, profile], interceptor)
        view.loadFinished.connect(lambda ok, slot=slot: self._loaded(slot, ok))
        if self._escape is None:
            self._escape = TabEscape(self)
            self._escape.leave.connect(lambda forward: self.leave.emit(self, forward))
            QApplication.instance().focusChanged.connect(self._focus_changed)  # type: ignore[union-attr]
        view.installEventFilter(self._escape)
        view.installEventFilter(self)
        self.layers.addWidget(view)
        self._veil.raise_()
        self._slots.append(slot)

    def _loaded(self, slot: Slot, ok: bool) -> None:
        """The newest PDF has loaded in its viewer: swap after a short pause (the PDF viewer paints a little later)."""
        if slot is not self._target or slot is self._front or slot.pdf is None:
            return
        if ok and local_path(slot.view.url().toLocalFile()) != local_path(slot.pdf):
            return  # the end of a load that a newer one replaced
        proxy = slot.view.focusProxy()
        if proxy is not None:
            proxy.installEventFilter(self)  # to know when the reader scrolls or types
        token = self._token
        QTimer.singleShot(SWAP_MS, lambda: self._reveal(slot, token))

    def _gave_up(self) -> None:
        """A PDF that has not announced itself loaded after a long wait is shown as it is (the viewer says why)."""
        if self._target is not None and self._target is not self._front:
            self._reveal(self._target, self._token, force=True)

    def _reveal(self, slot: Slot, token: int, force: bool = False) -> None:
        if token != self._token or slot is not self._target:
            return
        quiet = SETTLE_MS / 1000 - (time.monotonic() - self._moved)
        if quiet > 0 and not force:  # the pane is still changing size: the new viewer re-fits first
            QTimer.singleShot(int(quiet * 1000) + 10, lambda: self._reveal(slot, token))
            return
        if self._front is not None and self._front.cv != slot.cv:
            self._shot = None
        if (
            not self._veil.isVisible() and self._shot is not None
        ):  # the old picture holds the place until the new paints
            self._veil.setGeometry(self.viewers.rect())
            self._veil.cover(self._shot, self._shot_zoom, self._shot_backdrop)
        self._front = slot
        self.layers.setCurrentWidget(slot.view)  # raises that viewer: the veil goes back over it
        self._veil.raise_()
        self.stack.setCurrentWidget(self.viewers)
        self._watchdog.stop()
        self._settle.stop()
        self._paint_tries = 0
        self._uncover()
        self.forget_old_files()

    def _uncover(self) -> None:
        """Take the veil away once the viewer on screen has painted the page: a viewer that has just been shown is one
        flat dark area for a moment (up to a second on some computers), which the reader must not see."""
        slot = self._front
        if self._settle.isActive():  # the pane is still changing size: the veil stays until it is quiet
            self._paint.start(PAINT_MS)
            return
        if slot is not None and slot.view.isVisible() and self._paint_tries < PAINT_TRIES:
            picture = slot.view.grab()
            if picture.isNull() or len(_colours(picture)) <= 1:
                self._paint_tries += 1
                self._paint.start(PAINT_MS)
                return
        self._paint_tries = 0
        self._veil.hide()
        self._shot_timer.start(SHOT_MS // 2)

    def _stop_waiting(self) -> None:
        self._watchdog.stop()
        self._settle.stop()
        self._paint.stop()
        self._veil.hide()

    # -- the veil: what is shown while the viewer settles
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt name
        kind = event.type()
        if watched is self.viewers:
            if kind == QEvent.Type.Resize:
                self._veil.setGeometry(self.viewers.rect())
                self._moved = time.monotonic()
                self._cover()
        elif isinstance(event, QWheelEvent) and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if step := event.angleDelta().y():  # a sideways wheel is no zoom
                self.wheel_zoom.emit(1 if step > 0 else -1)  # the page zooms, and keeps that zoom
            return True
        elif kind in (QEvent.Type.Wheel, QEvent.Type.KeyRelease, QEvent.Type.MouseButtonRelease):
            self._shot_timer.start(SHOT_MS)  # the reader moved: remember where, once they stop
        return False

    def showEvent(self, event: Any) -> None:  # noqa: N802 - Qt name
        super().showEvent(event)
        self._moved = time.monotonic()
        if self._front is not None:  # a viewer that was hidden (or moved to another place) paints late
            self._cover()
            self.apply_zoom()

    def _cover(self) -> None:
        """Put the last picture of the CV in front of the viewer until it has had time to fit the page again."""
        if self._front is None or not self.isVisible():
            return
        if not self._veil.isVisible():
            self._veil.cover(self._shot, self._shot_zoom, self._shot_backdrop)
        self._veil.setGeometry(self.viewers.rect())
        self._settle.start(SETTLE_MS)

    def _settled(self) -> None:
        self._paint_tries = 0
        self._uncover()

    def remember(self) -> None:
        """Take a picture of the CV on screen now (before the pane is hidden or resized by the caller)."""
        self._take_shot()

    def _take_shot(self) -> None:
        slot = self._front
        if slot is None or self._veil.isVisible() or not slot.view.isVisible():
            return
        picture = slot.view.grab()
        colours = _colours(picture) if not picture.isNull() else Counter()
        if len(colours) > 1:  # an unpainted viewer is one flat colour
            self._shot, self._shot_zoom, self._shot_tries = picture, slot.zoom, 0
            self._shot_backdrop = QColor.fromRgba(colours.most_common(1)[0][0])
        elif self._shot_tries < SHOT_TRIES:  # the viewer has not painted yet: look again a little later
            self._shot_tries += 1
            self._shot_timer.start(SHOT_MS)

    def _focus_changed(self, _old: QWidget | None, new: QWidget | None) -> None:
        """The viewer swaps the widget that holds the focus when it changes page: watch the one that has it now."""
        if new is not None and self._escape is not None and any(slot.view.isAncestorOf(new) for slot in self._slots):
            new.installEventFilter(self._escape)

    def forget_old_files(self) -> None:
        """Delete the PDFs this pane no longer shows (a file a viewer still holds is retried later)."""
        keep = {self.pdf, *(slot.pdf for slot in (self._front, self._target) if slot is not None)}
        for old in [path for path in self._files if path not in keep]:
            try:
                old.unlink(missing_ok=True)
                self._files.remove(old)
            except OSError:
                pass

    def release(self) -> None:
        """Free the viewers and their pages, then the files (a viewer on a file keeps it open on Windows)."""
        self._token += 1
        self._stop_waiting()
        self._shot_timer.stop()
        if self._slots:
            QApplication.instance().focusChanged.disconnect(self._focus_changed)  # type: ignore[union-attr]
        for slot in self._slots:
            slot.view.setUrl(QUrl("about:blank"))
            self.layers.removeWidget(slot.view)
            slot.view.deleteLater()
            for item in slot.objects:
                item.deleteLater()
        self._slots, self._front, self._target, self._escape = [], None, None, None
        self.pdf = None


class PreviewPage(QWidget):
    """Toolbar (format, refresh, page count) over one or two PDF viewers, fed by `source()` (the unsaved documents)."""

    focus_changed = Signal()  # a viewer appeared or the format changed: the window refreshes its tab order
    layout_measured = Signal(str, str)  # (CV id, format): `measures` holds the geometry of that CV's newest page
    optimize_requested = Signal(str)  # the CV id: the user asked « Optimiser la mise en page » for the CV on show
    quality_changed = Signal()  # the preview settled (printed, refused or failed): what the checks know has changed

    def __init__(
        self, source: Callable[[], PreviewInput], renderer: PdfRenderer | None = None, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._source = source
        self.renderer = renderer or PdfRenderer(self)
        self.renderer.finished.connect(self._on_printed)
        if hasattr(self.renderer, "measured"):
            self.renderer.measured.connect(self._on_measured)
        self._folder = QTemporaryDir(f"{QDir.tempPath()}/seav-apercu-XXXXXX")
        self._counter = 0
        self._jobs: deque[tuple[Pane, Path, Path]] = deque()  # printing now or waiting, in the renderer's order
        self._queued = False  # an edit arrived during a render: draw once more when it ends
        self._queued_force = False
        self._stale = False  # the CV or the mode changed while a render was running: that render is never shown
        self._request_name = ""  # the CV of the request being drawn
        self._measure_now: checks.Measurement | None = None  # the geometry of the page being printed, until it ends
        self.measures: dict[tuple[str, str], checks.Measurement] = {}  # (CV id, format) -> newest geometry
        self.mode = "graphique"
        self.render_count = 0  # prints started: lets the tests see that nothing is drawn twice
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.setInterval(REFRESH_DELAY)
        self._delay.timeout.connect(self._auto_refresh)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(self._build_toolbar())
        self.after: QWidget | None = None  # where Tab goes from the last viewer: the window sets it (its next control)
        self.panes = [Pane(*spec) for spec in LAYOUTS]
        self.guides = False  # the sheet and column outlines (preview only)
        for pane in self.panes:
            pane.leave.connect(self._leave_viewer)
            pane.wheel_zoom.connect(self.zoom_by)
        self._inner = QWidget()
        self._inner.setObjectName("pageBody")
        self._boxes = QBoxLayout(QBoxLayout.Direction.LeftToRight, self._inner)
        self._boxes.setContentsMargins(0, 0, 0, 0)
        self._boxes.setSpacing(12)
        for pane in self.panes:
            self._boxes.addWidget(pane, 1)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.area.viewport().setAutoFillBackground(False)
        self.area.setWidget(self._inner)
        layout.addWidget(self.area, 1)
        QShortcut(QKeySequence("F5"), self).activated.connect(lambda: self.refresh(force=True))
        for keys, step in (("Ctrl++", 1), ("Ctrl+=", 1), ("Ctrl+-", -1)):
            QShortcut(QKeySequence(keys), self).activated.connect(lambda step=step: self.zoom_by(step))
        QShortcut(QKeySequence("Ctrl+0"), self).activated.connect(lambda: self.set_zoom(FIT_WIDTH))
        self._apply_mode()

    # -- construction
    def _build_toolbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("card")
        row = FlowLayout(bar, spacing=12)  # the controls wrap onto a second line in a narrow window
        row.setContentsMargins(12, 8, 12, 8)
        segments = QWidget()
        segments.setAccessibleName("Format du CV à afficher")
        inner = QHBoxLayout(segments)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.segments: dict[str, QPushButton] = {}
        for index, (mode, text) in enumerate(MODES):
            button = Segment(text)
            button.stepped.connect(self._step_segment)
            button.setObjectName("segment")
            button.setProperty("position", "first" if index == 0 else "last" if index == len(MODES) - 1 else "middle")
            button.setCheckable(True)
            button.setChecked(mode == self.mode)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus if mode == self.mode else Qt.FocusPolicy.ClickFocus)
            button.setAccessibleName(text)
            button.setToolTip(
                {
                    "graphique": "Le CV graphique, en couleurs, pour une personne qui le lit",
                    "ats": "Le CV ATS, sobre, pour les logiciels de tri",
                    "compare": "Les deux CV côte à côte",
                }[mode]
            )
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            self.group.addButton(button)
            self.segments[mode] = button
            inner.addWidget(button)
        self.group.buttonToggled.connect(self._segment_toggled)
        self.zoom_box = Combo()
        for text, percent in ZOOMS:
            self.zoom_box.addItem(text, percent)
        self.zoom_box.setAccessibleName("Zoom de l’aperçu")
        self.zoom_box.setToolTip("Taille du CV dans l’aperçu")
        self.zoom_box.setMinimumContentsLength(8)
        self.zoom_box.setSizeAdjustPolicy(Combo.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.zoom_box.currentIndexChanged.connect(lambda _=0: self.set_zoom(int(self.zoom_box.currentData())))
        self.guides_box = CheckBox("Repères")
        self.guides_box.setToolTip(
            "Montrer la feuille et les colonnes en pointillés (aperçu seulement, jamais dans les exports)"
        )
        self.guides_box.toggled.connect(self._guides_toggled)
        self.refresh_button = QPushButton("Actualiser")
        self.refresh_button.setToolTip("Redessiner l’aperçu avec ce qui est écrit maintenant (F5)")
        self.refresh_button.setAccessibleName("Actualiser l’aperçu")
        self.refresh_button.clicked.connect(lambda: self.refresh(force=True))
        self.meter = FillMeter()
        self.status = QLabel(WAITING)
        self.status.setObjectName("previewStatus")
        self.status.setWordWrap(True)
        self.status.setMinimumWidth(240)  # (a wrapped label asks for a narrow column: « Mise à jour… » broke in two)
        self.status.setAccessibleName("État de l’aperçu")
        row.addWidget(segments)
        row.addWidget(self.refresh_button)
        row.addWidget(self.zoom_box)
        row.addWidget(self.guides_box)
        row.addWidget(self.status)
        row.addWidget(self.meter)
        self.optimize_button = QPushButton("Optimiser…")
        self.optimize_button.setToolTip(
            "Chercher la mise en page (espaces, marges, interligne) qui remplit les pages voulues, sans rien retirer"
        )
        self.optimize_button.setAccessibleName("Optimiser la mise en page")
        self.optimize_button.clicked.connect(lambda: self.optimize_requested.emit(self._request_name))
        row.addWidget(self.optimize_button)
        return bar

    def _guides_toggled(self, on: bool) -> None:
        self.guides = on
        self.refresh(force=True)

    def zoom_by(self, step: int) -> None:
        """Zoom in (+1) or out (-1) by 10 points; from a fitted zoom, from 100 %."""
        now = int(self.zoom_box.currentData())
        self.set_zoom(min(ZOOM_MAX, max(ZOOM_MIN, (now if now > 0 else 100) + 10 * step)))

    def set_zoom(self, percent: int) -> None:
        """Every CV on show at `percent` (`FIT_WIDTH`: fitted to the width, `FIT_PAGE`: the whole sheet). A percent
        the list does not have is added to it (« 130 % »), once."""
        index = self.zoom_box.findData(percent)
        if index < 0:
            self.zoom_box.blockSignals(True)  # the list changes, the zoom does not (yet)
            for each in range(self.zoom_box.count() - 1, -1, -1):
                if self.zoom_box.itemData(each) not in dict(ZOOMS).values():
                    self.zoom_box.removeItem(each)  # the previous custom one
            self.zoom_box.addItem(f"{percent} %", percent)
            self.zoom_box.blockSignals(False)
            index = self.zoom_box.findData(percent)
        if index >= 0 and index != self.zoom_box.currentIndex():
            self.zoom_box.setCurrentIndex(index)
            return  # the box calls back
        for pane in self.panes:
            pane.zoom = percent
        for pane in self.wanted_panes():
            pane.apply_zoom()  # the PDF is opened again at the new size: nothing is printed again

    def focus_widgets(self) -> list[QWidget]:
        """The widgets of the page that take the keyboard, in reading order (the checked segment stands for its group)."""
        checked = self.segments[self.mode]
        views = [pane.view for pane in self.panes if pane.view is not None and pane.isVisibleTo(self)]
        return [checked, self.refresh_button, *views]

    def _leave_viewer(self, pane: Pane, forward: bool) -> None:
        """Tab or Shift+Tab pressed in a viewer: move on to the neighbour, as Chromium would keep the focus itself."""
        chain = self.focus_widgets()
        index = chain.index(pane.view)
        target = chain[index + 1] if forward and index + 1 < len(chain) else self.after if forward else chain[index - 1]
        if target is not None:
            target.setFocus(Qt.FocusReason.TabFocusReason if forward else Qt.FocusReason.BacktabFocusReason)

    # -- format
    def set_mode(self, mode: str) -> None:
        self.segments[mode].setChecked(True)

    def _step_segment(self, button: QPushButton, step: int) -> None:
        buttons = list(self.segments.values())
        target = buttons[buttons.index(button) + step] if 0 <= buttons.index(button) + step < len(buttons) else button
        target.setChecked(True)
        target.setFocus()

    def _segment_toggled(self, button: QPushButton, checked: bool) -> None:
        if not checked:
            return
        for segment in self.segments.values():  # one Tab stop for the whole toggle: the checked segment
            segment.setFocusPolicy(Qt.FocusPolicy.StrongFocus if segment is button else Qt.FocusPolicy.ClickFocus)
        self.mode = next(mode for mode, segment in self.segments.items() if segment is button)
        self._apply_mode()
        self.refresh()
        self.focus_changed.emit()

    def wanted_panes(self) -> list[Pane]:
        return self.panes if self.mode == "compare" else [pane for pane in self.panes if pane.key == self.mode]

    def _apply_mode(self) -> None:
        wanted = self.wanted_panes()
        for pane in self.panes:
            if pane.isVisible():
                pane.remember()  # the picture that will cover the viewer while it fits its new size
        for pane in self.panes:
            pane.setVisible(pane in wanted)
            pane.title.setVisible(self.mode == "compare")
        self._arrange()
        self._update_status()

    def _arrange(self) -> None:
        stacked = self.mode == "compare" and self.width() < STACK_BELOW
        self._boxes.setDirection(QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight)
        for pane in self.panes:
            pane.setMinimumHeight(STACKED_HEIGHT if stacked else 0)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self._arrange()

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self.refresh)  # whatever changed while the page was hidden is drawn now

    # -- refresh
    def changed(self) -> None:
        """A discrete choice (version, final mode) changed: redraw at once, but only while the page is on screen."""
        if self.isVisible():
            self._stale = self.rendering  # what is being drawn was asked for the previous choice
            self.refresh()

    def schedule(self) -> None:
        """An edit happened: redraw after a second of quiet, but only while the page is on screen."""
        if self.isVisible():
            self._delay.start()

    def _auto_refresh(self) -> None:
        if self.isVisible():
            self.refresh()

    @property
    def rendering(self) -> bool:
        return bool(self._jobs)

    def refresh(self, force: bool = False) -> None:
        """Draw what is on screen now. Without `force`, a CV whose HTML did not change is left as it is.

        Never two renders at once: a request made during one is remembered and runs, with the latest edits, after it.
        """
        self._delay.stop()
        if self.rendering:
            self._queued = True
            self._queued_force = self._queued_force or force
            return
        self._stale = False
        try:
            request = self._source()
        except Exception as error:  # noqa: BLE001 - a half-typed value or a bad colour: said in the page, in French
            self.measures.clear()  # nothing could be drawn: no geometry is known for what is being edited
            for pane in self.wanted_panes():
                pane.html = None
                pane.fail(str(error))
            self._update_status()
            return
        self._request_name = request.name
        cv = model.normalise_cv(request.documents["cv"])
        try:
            maximum = int(cv.get("max_pages", 1))
        except (TypeError, ValueError):
            maximum = 1
        if document.is_empty(request.documents["profil"], cv):
            self.measures.clear()
            for pane in self.wanted_panes():
                pane.html, pane.settled = None, True
                pane.show_empty()
            self._update_status()
            return
        for pane in self.wanted_panes():
            if pane.shows_a_cv() and pane.cv != request.name:
                pane.html = None
                pane.reset_to(WAITING)  # another CV: the previous one is not left on screen under the new name
            pane.maximum = maximum
            pane.required = tuple(model.printed_sections(request.documents["profil"], cv, pane.layout_name))
            pane.titles = model.heading_titles(cv)
            try:
                html = engine.render_html(
                    request.name,
                    request.documents,
                    request.theme,
                    request.final,
                    layout=pane.layout_name,
                    guides=self.guides,
                )
                if not force and pane.settled and html == pane.html:
                    continue
                self._counter += 1
                stem = Path(self._folder.path()) / f"{pane.key}-{self._counter}"
                html_path = stem.with_suffix(".html")
                html_path.write_text(html, encoding="utf-8")
            except Exception as error:  # noqa: BLE001
                self.measures.pop((request.name, pane.key), None)
                pane.html = None
                pane.settled = True
                pane.fail(str(error))
                continue
            pane.html, pane.settled = html, False
            self._jobs.append((pane, html_path, stem.with_suffix(".pdf")))
        for _pane, html_path, pdf_path in list(self._jobs):  # a copy: an answer may arrive inside `render`
            self.render_count += 1
            self.renderer.render(html_path, pdf_path)
        self._update_status()

    def measured_keys(self) -> list[tuple[str, str]]:
        """(CV id, format) of the panes on screen whose geometry is known."""
        keys = [(self._request_name, pane.key) for pane in self.wanted_panes()]
        return [key for key in keys if key in self.measures]

    def _on_measured(self, _html_path: Any, measure: Any) -> None:
        self._measure_now = measure

    def _keep_measure(self, pane: Pane, pages: int | None, pdf: Path | None = None) -> None:
        """File the geometry of the page that just ended under its CV and format (None: the engine itself failed);
        with the PDF that was printed, how much of its sheets it takes is read from it too."""
        measure, self._measure_now = self._measure_now, None
        key = (self._request_name, pane.key)
        pane.fill = None
        if measure is None:
            self.measures.pop(key, None)
            return
        if pdf is not None:
            pane.fill = fill.of_pdf(pdf, measure.layout, pane.maximum, measure)
        self.measures[key] = replace(measure, pages=pages, fill=pane.fill)
        self.layout_measured.emit(*key)

    def _on_printed(self, success: bool, payload: Any) -> None:
        if not self._jobs:
            return  # an answer that is not ours (the renderer is only used here, but be safe)
        pane, html_path, pdf_path = self._jobs.popleft()
        html_path.unlink(missing_ok=True)
        pane.settled = True
        if self._stale:  # the choice changed while this was printed: the newest request wins, this is not shown
            pdf_path.unlink(missing_ok=True)
            pane.html = None
            self._measure_now = None
        elif success:
            try:
                pages = engine.count_pdf_pages(pdf_path)
                self._keep_measure(pane, pages, pdf_path)
                # The same test as the export's, but harmless: a section cut off by the sheet is told now, not at export.
                pane.missing = (
                    engine.missing_sections(engine.pdf_text(pdf_path), pane.required, pane.titles)
                    if pages <= pane.maximum
                    else []
                )
                pane.show_pdf(pdf_path, pages, self._request_name)
            except Exception as error:  # noqa: BLE001 - a damaged PDF: said in the page
                pane.html = None
                pane.fail(f"Le PDF de l’aperçu est illisible : {error}", repair=False)
        else:
            content = str(payload).startswith(
                (MESSAGE_OVERFLOW, MESSAGE_CLIPPED, MESSAGE_HEADER)
            )  # the CV itself is at fault; the other errors are the engine's
            if content:
                self._keep_measure(pane, None)
            else:
                self._measure_now = None
                self.measures.pop((self._request_name, pane.key), None)
            pane.html = pane.html if content else None  # an engine failure is tried again at the next refresh
            pane.fail(PREVIEW_TEXTS.get(str(payload), str(payload)), repair=content)
        if not self._jobs:
            if self._queued:
                force, self._queued, self._queued_force = self._queued_force, False, False
                self.refresh(force)
                return
            self.focus_changed.emit()
        self._update_status()

    def _update_status(self) -> None:
        wanted = self.wanted_panes()
        if self.rendering:
            text, level = UPDATING, "info"
        else:
            parts, levels = [], []
            for pane in wanted:
                if pane.empty:
                    part, level = "rien à afficher pour l’instant", "info"
                elif pane.error:
                    part, level = "impossible à afficher", "error"
                elif pane.pdf is not None:
                    part, level = page_summary(pane.pages, pane.maximum)
                    if pane.missing:
                        names = ", ".join(pane.missing)
                        part, level = (
                            f"du contenu est coupé : {names} n’apparaît pas dans le PDF — raccourcissez un texte",
                            "warn",
                        )
                else:
                    part, level = WAITING, "info"
                parts.append(f"{pane.short} : {part}" if len(wanted) > 1 else part)
                levels.append(level)
            text = " · ".join(parts)
            text = text[:1].upper() + text[1:]
            level = next((x for x in ("error", "warn", "info") if x in levels), "ok")
        if not self.rendering:
            self.meter.show_fills(
                [(pane.short, pane.fill) for pane in wanted if pane.pdf is not None and not pane.error]
            )
        self.status.setText(text)
        self.status.setToolTip(text)
        self.status.setProperty("level", level)
        repolish(self.status)
        if not self.rendering:
            self.quality_changed.emit()

    # -- end
    def shutdown(self) -> None:
        """Stop drawing, free the viewers and remove the session folder (window closing)."""
        self._delay.stop()
        self._jobs.clear()
        self.renderer.close()
        for pane in self.panes:
            pane.release()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self._folder.remove()

    @property
    def folder(self) -> Path:
        return Path(self._folder.path())
