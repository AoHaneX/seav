"""Real thumbnails of the CVs for the grid of Mes CV: the page of the CV, small, kept on disk.

One hidden web page lays a CV out at the width of an A4 sheet and a picture of it is taken, one CV at a time and only
when the event loop is idle, so that the window never waits for it. The picture is kept in a cache folder under a name
made of everything the CV depends on (its content, the profile, the theme, the format and this version of SeaV): the
same CV is never drawn twice, and a CV that changed gets a new thumbnail while the old one stays on screen until then.

The page is the one of `pdf_engine.make_local_page` (it reads this one file and nothing else) and the web view is never
shown: `WA_DontShowOnScreen` lets it paint into a picture without any window.
"""

from __future__ import annotations

import os
from collections import deque
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Any

from PySide6.QtCore import QDir, QObject, QSize, Qt, QTemporaryDir, QTimer, QUrl, Signal
from PySide6.QtGui import QImage, QPixmap

from . import pdf_engine

THUMB = QSize(320, 453)  # an A4 portrait sheet (210 × 297 mm), in pixels
SHEET_WIDTH = 794  # CSS pixels of an A4 sheet at 96 dpi: the CV is laid out this wide, then shown smaller
KEEP = 400  # thumbnails kept in the cache folder (the oldest go first)
SETTLE_MS = 120  # a last pause once the fonts report loaded, before the picture
GAP_MS = 40  # between two thumbnails: the window breathes
TIMEOUT_MS = 20_000
RETRIES = 1  # a picture that came out blank is taken once more


def with_print_margins(html: str) -> str:
    """The sheet's top and bottom margins (`@page`) are not there on a screen: give them to the page for the picture."""
    top, _right, bottom, _left = pdf_engine.page_margins(html)
    if not (top or bottom) or "</head>" not in html:
        return html
    return html.replace("</head>", f"<style>html{{padding:{top}mm 0 {bottom}mm}}</style></head>", 1)


def looks_blank(image: QImage) -> bool:
    """A picture of one single colour: the page was not painted yet (a CV always has text on it)."""
    if image.isNull() or image.width() < 8 or image.height() < 8:
        return True
    first = image.pixel(0, 0)
    step_x, step_y = max(1, image.width() // 16), max(1, image.height() // 16)
    return all(
        image.pixel(x, y) == first for y in range(0, image.height(), step_y) for x in range(0, image.width(), step_x)
    )


class Thumbnails(QObject):
    """Asks for thumbnails (`want`), says when one is new (`ready`), hands the newest one known (`pixmap`)."""

    ready = Signal(str)  # a CV id whose thumbnail is new: ask `pixmap`

    def __init__(
        self,
        folder: Path,
        stamp: Callable[[str], str | None],
        html: Callable[[str], str],
        parent: QObject | None = None,
    ) -> None:
        """`stamp(cv_id)` names what the CV depends on (None: no such CV, nothing to draw); it must be cheap.
        `html(cv_id)` renders the CV (it may raise: the CV then has no thumbnail until it changes)."""
        super().__init__(parent)
        self.folder = Path(folder)
        self._stamp = stamp
        self._html = html
        self._pixmaps: dict[str, tuple[str, QPixmap]] = {}
        self._failed: dict[str, str] = {}  # cv id -> the stamp that could not be drawn
        self._queue: deque[str] = deque()
        self._pauses: set[str] = set()
        self._current: tuple[str, str] | None = None  # (cv id, stamp) being drawn
        self._misses: dict[str, int] = {}  # cv id -> pictures that came out blank for its current stamp
        self._temp = QTemporaryDir(f"{QDir.tempPath()}/seav-miniatures-XXXXXX")
        self._counter = 0
        self._profile: Any = None
        self._page: Any = None
        self._view: Any = None
        self._interceptor: Any = None
        self._token = 0
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.setInterval(TIMEOUT_MS)
        self._timeout.timeout.connect(self._on_timeout)
        self.drawn = 0  # pictures taken (not found in the cache): lets the tests see that nothing is drawn twice

    # -- what the page asks
    def pixmap(self, cv_id: str) -> QPixmap | None:
        """The newest thumbnail known for this CV (it may be one of an earlier version of the CV), or None."""
        known = self._pixmaps.get(cv_id)
        return known[1] if known else None

    def is_current(self, cv_id: str) -> bool:
        known = self._pixmaps.get(cv_id)
        return known is not None and known[0] == self._stamp(cv_id)

    def want(self, ids: list[str]) -> None:
        """Make sure these CVs (in this order, the first ones first) get an up-to-date thumbnail: from the cache folder
        at once, otherwise drawn later. The ones asked before and not started yet are replaced by these."""
        self._queue.clear()
        for cv_id in ids:
            stamp = self._stamp(cv_id)
            if stamp is None:
                continue
            known = self._pixmaps.get(cv_id)
            if (known is not None and known[0] == stamp) or self._failed.get(cv_id) == stamp:
                continue
            if self._load(cv_id, stamp):
                continue
            if self._current is None or self._current[0] != cv_id or self._current[1] != stamp:
                self._queue.append(cv_id)
        self._schedule()

    def forget(self, keep: Collection[str]) -> None:
        """Drop what is held for the CVs that are not in `keep` any more (their files stay in the cache folder)."""
        for cv_id in [cv_id for cv_id in self._pixmaps if cv_id not in keep]:
            del self._pixmaps[cv_id]
        self._failed = {cv_id: stamp for cv_id, stamp in self._failed.items() if cv_id in keep}

    @property
    def paused(self) -> bool:
        return bool(self._pauses)

    def pause(self, reason: str, on: bool = True) -> None:
        """No picture is taken while there is a reason to wait (a PDF is printing, the library is not on screen)."""
        (self._pauses.add if on else self._pauses.discard)(reason)
        if not self._pauses:
            self._schedule()

    @property
    def busy(self) -> bool:
        return self._current is not None or bool(self._queue)

    def close(self) -> None:
        self._queue.clear()
        self._current = None
        self._token += 1
        self._timeout.stop()
        self._discard_page()

    # -- the cache folder
    def _file(self, stamp: str) -> Path:
        return self.folder / f"{stamp}.png"

    def _load(self, cv_id: str, stamp: str) -> bool:
        path = self._file(stamp)
        if not path.is_file():
            return False
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            path.unlink(missing_ok=True)  # damaged: drawn again
            return False
        try:
            os.utime(path)  # newest = kept the longest by `prune`
        except OSError:
            pass
        self._pixmaps[cv_id] = (stamp, pixmap)
        self.ready.emit(cv_id)
        return True

    def prune(self) -> None:
        """Keep the newest KEEP thumbnails of the cache folder."""
        try:
            files = sorted(self.folder.glob("*.png"), key=lambda path: path.stat().st_mtime, reverse=True)
        except OSError:
            return
        for old in files[KEEP:]:
            old.unlink(missing_ok=True)

    # -- one picture at a time
    def _schedule(self) -> None:
        if self._current is None and self._queue and not self._pauses:
            QTimer.singleShot(GAP_MS, self._next)

    def _ensure_page(self) -> bool:
        if self._page is not None:
            return True
        try:
            from PySide6.QtWebEngineCore import QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView

            self._profile, self._interceptor, page = pdf_engine.make_local_page(self)
        except ImportError:
            return False
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)
        page.setZoomFactor(THUMB.width() / SHEET_WIDTH)
        view = QWebEngineView()
        view.setPage(page)
        view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)  # painted into a picture, no window
        view.resize(THUMB)
        view.show()
        page.loadFinished.connect(self._on_loaded)
        self._page, self._view = page, view
        return True

    def _discard_page(self) -> None:
        if self._view is not None:
            self._view.deleteLater()
            self._view = None
        if self._page is not None:
            self._page.deleteLater()  # the view first, then the page, then the profile it uses
            self._page = None
        if self._profile is not None:
            self._profile.deleteLater()
            self._profile = None
        self._interceptor = None

    def _next(self) -> None:
        if self._current is not None or self._pauses:
            return
        while self._queue:
            cv_id = self._queue.popleft()
            stamp = self._stamp(cv_id)
            if stamp is None:
                continue
            self._start(cv_id, stamp)
            return

    def _start(self, cv_id: str, stamp: str) -> None:
        try:
            html = with_print_margins(self._html(cv_id))
            if not self._ensure_page():
                raise RuntimeError("no web engine")
            self._counter += 1
            path = Path(self._temp.path()) / f"{self._counter}.html"
            path.write_text(html, encoding="utf-8")
        except Exception:  # noqa: BLE001 - a half-typed value, a bad colour, no engine: no thumbnail for this version
            self._failed[cv_id] = stamp
            self._schedule()
            return
        self._current = (cv_id, stamp)
        self._token += 1
        self._timeout.start()
        if self._interceptor is None or self._page is None:  # (made just above: only a failed start leaves them empty)
            return
        self._interceptor.files = {pdf_engine.local_path(path)}
        self._page.load(QUrl.fromLocalFile(str(path)))

    def _finish(self, picture: QPixmap | None, *, reset_page: bool = False) -> None:
        current, self._current = self._current, None
        self._token += 1
        self._timeout.stop()
        if reset_page:
            self._discard_page()
        if current is not None:
            cv_id, stamp = current
            if picture is not None:
                self._misses.pop(cv_id, None)
                self._keep(cv_id, stamp, picture)
            elif self._misses.get(cv_id, 0) < RETRIES and self._stamp(cv_id) == stamp:
                self._misses[cv_id] = self._misses.get(cv_id, 0) + 1
                self._queue.append(cv_id)  # tried again after the others
            else:
                self._misses.pop(cv_id, None)
                self._failed[cv_id] = stamp
        self._schedule()

    def _keep(self, cv_id: str, stamp: str, picture: QPixmap) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            target = self._file(stamp)
            temporary = target.with_name(target.name + ".tmp")
            if picture.save(str(temporary), "PNG"):
                os.replace(temporary, target)
            else:
                temporary.unlink(missing_ok=True)
            if self.drawn % 50 == 0:
                self.prune()
        except OSError:
            pass  # no cache folder: the thumbnail is shown anyway, drawn again next time
        self.drawn += 1
        if self._stamp(cv_id) == stamp:
            self._pixmaps[cv_id] = (stamp, picture)
            self.ready.emit(cv_id)

    # -- the page
    def _on_timeout(self) -> None:
        self._finish(None, reset_page=True)

    def _on_loaded(self, ok: bool) -> None:
        if self._current is None:
            return
        if not ok:
            self._finish(None)
            return
        self._poll(self._token)

    def _poll(self, token: int) -> None:
        if token != self._token or self._page is None:
            return

        def answer(ready: object) -> None:
            if token != self._token:
                return
            if ready:
                QTimer.singleShot(SETTLE_MS, lambda: self._grab(token))
            else:
                QTimer.singleShot(pdf_engine.POLL_MS, lambda: self._poll(token))

        self._page.runJavaScript(pdf_engine.READY_SCRIPT, answer)

    def _grab(self, token: int) -> None:
        if token != self._token or self._view is None:
            return
        picture = self._view.grab()
        if picture.size() != THUMB:
            picture = picture.scaled(
                THUMB, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        picture.setDevicePixelRatio(1.0)
        self._finish(None if looks_blank(picture.toImage()) else picture)
