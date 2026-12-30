"""Prints the CV HTML files to A4 PDFs with Qt WebEngine (Chromium), the engine that will also draw the preview.

Qt only runs in the GUI thread, so everything here is asynchronous: ``PdfRenderer.render`` queues a job and the result
comes back through the ``finished`` signal, one job after the other. Qt WebEngine is imported on the first job, not
when the application starts.

A CV is a local, self-contained file. The page therefore lives in an off-the-record profile (no cache, no cookie, no
file kept on disk) and a request interceptor rejects everything that is not ``file:``, ``data:``, ``blob:`` or
``about:``, and any ``file:`` other than the very file being printed (or shown): a CV can neither fetch anything online
nor read another file of the computer. The engine never writes the HTML (the theme is checked in `engine.render_html`).
"""

from __future__ import annotations

import functools
import json
import os
import re
import sys
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QMarginsF, QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QPageLayout, QPageSize

from . import checks, typography
from .engine import discard

if TYPE_CHECKING:
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile

TIMEOUT_MS = 30_000  # one job (load, checks and print) must end within this time
POLL_MS = 50  # how often the page is asked whether its fonts and layout are ready
SETTLE_MS = 300  # last pause before printing, once the fonts report loaded (value checked on the real CVs)
ALLOWED_SCHEMES = ("file", "data", "blob", "about")

GENERIC_ALL, ERROR_ACCESS_DENIED = 0x10000000, 5
READY_SCRIPT = "document.readyState === 'complete' && document.fonts.status === 'loaded'"
# Same test as the former Chromium script. A page without a window has no width, so the sheet is given the width of an
# A4 page while it is measured (its width in the printout), then released.
NOT_A_CV = "missing"  # answers of OVERFLOW_SCRIPT: no CV in the page, ...
CLIPPED = "clipped"  # ... a column cut off at the bottom, ...
HEADER_CUT = "header"  # ... the header band cut off at the bottom, or true for a sideways overflow (else false)
OVERFLOW_SCRIPT = """(() => {
    const article = document.querySelector('.page');
    if (!article) { return 'missing'; }  // not the CV (a path too long for Chromium makes it show the HTML as text)
    const root = document.documentElement;
    const before = root.style.width;
    root.style.width = '210mm';
    let overflow = article.scrollWidth > article.clientWidth + 1;
    // The graphic layout has a fixed height: what does not fit in its columns is cut off by the sheet, not moved on.
    const columns = article.querySelector('.columns');
    const clipped = columns !== null && columns.scrollHeight > columns.clientHeight + 1;
    // The header band has a fixed height too: its text (name, contacts, links) is cut off, not moved on, when it is too long.
    const header = article.querySelector('header');
    const limit = header ? header.getBoundingClientRect().bottom + 1 : 0;
    const cut = header !== null && Array.from(header.children).some(
        (child) => !child.matches('.bubble, .photo') && child.getBoundingClientRect().bottom > limit);
    root.style.width = before;
    return overflow ? true : (clipped ? 'clipped' : (cut ? 'header' : false));
})()"""

# The geometry of the printed page, read in the same temporary A4-wide state as OVERFLOW_SCRIPT: where each section and
# entry is (px from the top left of the sheet), which column holds it, whether its own text sticks out of the column,
# and what the header band and the two columns measure. `checks.parse_measurement` turns it into millimetres. It only
# reads: the page that is printed is the page that was loaded.
MEASURE_SCRIPT = """(() => {
    const article = document.querySelector('.page');
    if (!article) { return null; }
    const root = document.documentElement;
    const before = root.style.width;
    root.style.width = '210mm';
    try {
        const sheet = article.getBoundingClientRect();
        const round = (value) => Math.round(value * 10) / 10;
        const box = (element) => {
            const r = element.getBoundingClientRect();
            return {top: round(r.top - sheet.top), bottom: round(r.bottom - sheet.top),
                    left: round(r.left - sheet.left), right: round(r.right - sheet.left)};
        };
        const text = (element) => (element ? element.textContent.replace(/\\s+/g, ' ').trim().slice(0, 80) : '');
        const sticksOut = (element) => {
            const cell = element.closest('main, aside, header') || article;
            const limit = cell.getBoundingClientRect().right + 1;
            if (element.clientWidth > 0 && element.scrollWidth > element.clientWidth + 1) { return true; }
            return element.getBoundingClientRect().right > limit
                || Array.from(element.querySelectorAll('*')).some((child) => child.getBoundingClientRect().right > limit);
        };
        const items = [];
        article.querySelectorAll('[data-section]').forEach((section) => {
            const id = section.getAttribute('data-section');
            const column = section.closest('aside') ? 'aside' : (section.closest('main') ? 'main' : '');
            items.push({section: id, kind: 'section', title: text(section.querySelector('h2')), column,
                        wide: sticksOut(section), ...box(section)});
            section.querySelectorAll('.entry, .skill').forEach((entry) => {
                items.push({section: id, kind: 'entry', title: text(entry.querySelector('h3')) || text(entry.querySelector('p')),
                            column, wide: sticksOut(entry), ...box(entry)});
            });
        });
        const header = article.querySelector('header');
        const parts = [];
        if (header) {
            const limit = header.getBoundingClientRect().bottom + 1;
            Array.from(header.children).filter((child) => !child.matches('.bubble, .photo')).forEach((child) => {
                const part = child.matches('h1') ? 'nom' : child.matches('.job') ? 'titre'
                    : child.matches('.contacts') ? 'contacts' : child.matches('nav') ? 'liens' : 'autre';
                parts.push({part, cut: child.getBoundingClientRect().bottom > limit, wide: sticksOut(child)});
            });
        }
        const columns = article.querySelector('.columns');
        let columnsBox = null;
        if (columns) {
            const frame = box(columns);
            let content = frame.top;
            columns.querySelectorAll(':scope > main > *, :scope > aside > *').forEach((child) => {
                content = Math.max(content, box(child).bottom);
            });
            columnsBox = {top: frame.top, bottom: frame.bottom, content};
        }
        const fonts = {};
        Object.entries(__SELECTORS__).forEach(([name, selector]) => {
            const element = selector === 'body' ? document.body : article.querySelector(selector);
            if (element) { fonts[name] = Math.round(parseFloat(getComputedStyle(element).fontSize) * 75) / 100; }
        });
        return JSON.stringify({layout: document.body.classList.contains('ats') ? 'ats' : 'graphique', items,
            header: parts, columns: columnsBox, contentBottom: box(article).bottom, fonts});
    } finally {
        root.style.width = before;
    }
})()""".replace("__SELECTORS__", json.dumps({name: selector for name, (selector, _) in typography.ELEMENTS.items()}))

# A graphic page that may run over several pages (`body.flux`) is made as tall as a whole number of sheets just before it
# is printed, so that the side column and the foot of the last page reach the bottom of the sheet. Nothing else changes.
FLOW_SCRIPT = """(() => {
    const article = document.querySelector('.page');
    if (!article || !document.body.classList.contains('flux')) { return 0; }
    const root = document.documentElement;
    const before = root.style.width;
    root.style.width = '210mm';
    try {
        article.style.minHeight = '0';
        const pages = Math.max(1, Math.ceil((article.scrollHeight - 2) / (297 * 96 / 25.4)));
        article.style.minHeight = (pages * 297) + 'mm';
        return pages;
    } finally {
        root.style.width = before;
    }
})()"""

MESSAGE_ENGINE = (
    "Le moteur qui crée les PDF n’a pas pu démarrer sur cet ordinateur. Votre CV est enregistré : vous pouvez "
    "l’ouvrir avec Aperçu et l’imprimer en PDF depuis le navigateur."
)
MESSAGE_SANDBOX = (
    "Cet environnement d’exécution interdit de créer le bureau dont le moteur qui crée les PDF a besoin (en général un "
    "objet Job aux restrictions d’interface, fréquent dans les bacs à sable d’automatisation) : Qt WebEngine s’y arrête "
    "brutalement (code 0x80000003). SeaV ne désactive jamais ses protections : lancez la commande hors du bac à sable "
    "ou donnez-lui l’accès au bureau."
)
MESSAGE_LOAD = (
    "Le CV n’a pas pu être ouvert pour l’impression. Réessayez ; si cela continue, fermez puis rouvrez l’application."
)
MESSAGE_TIMEOUT = (
    f"La création du PDF a pris trop de temps (plus de {TIMEOUT_MS // 1000} secondes) et a été arrêtée. "
    "Réessayez ; si cela continue, fermez puis rouvrez l’application."
)
MESSAGE_WRITE = (
    "Le PDF n’a pas pu être écrit. Vérifiez que le dossier output est accessible en écriture et que le PDF "
    "n’est pas ouvert dans un autre programme."
)
MESSAGE_OVERFLOW = "Débordement horizontal détecté dans le CV."
MESSAGE_CLIPPED = (
    "Le CV graphique contient trop de choses : une colonne est coupée en bas de la page. Réduisez la taille du texte "
    "(Apparence), masquez des éléments dans Mes CV, ou utilisez le CV ATS qui passe sur une deuxième page."
)
MESSAGE_HEADER = (
    "L’en-tête du CV graphique contient trop de texte : une partie est coupée. Raccourcissez le titre ou les liens "
    "(Mon profil), retirez la photo ou réduisez la taille du texte (Apparence), ou utilisez le CV ATS."
)

PAGE_MARGIN = re.compile(r"@page\s*\{[^}]*?margin\s*:\s*([^;}]+)")
MILLIMETRES = re.compile(r"^(0|[0-9]*\.?[0-9]+mm)$")


UNAVAILABLE, TIMED_OUT, FAILED = "render_engine_unavailable", "timeout", "render_failed"
REASONS = {
    MESSAGE_SANDBOX: UNAVAILABLE,
    MESSAGE_ENGINE: UNAVAILABLE,
    MESSAGE_TIMEOUT: TIMED_OUT,
    MESSAGE_LOAD: FAILED,
    MESSAGE_WRITE: FAILED,
}


def failure_reason(message: str) -> str:
    """Why a print failed for technical reasons (a code of `REASONS`); "" when the engine refused the CV itself (an
    overflow, a cut column, a cut header: a verdict about the content, not a failure of the engine)."""
    return REASONS.get(message, "")


class EngineBlocked(RuntimeError):
    """The environment forbids Qt WebEngine to start (see `environment_blocker`)."""


@functools.cache
def environment_blocker() -> str | None:
    """A French sentence when this Windows process may not create a desktop (a Job with the `UILIMIT_DESKTOP` limit, as
    in the sandboxes of automation tools): Chromium's sandbox cannot make its own desktops then, and Qt WebEngine aborts
    the whole process (exit code 0x80000003, reproduced with such a Job). None everywhere else, and when unsure."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    user = ctypes.WinDLL("user32", use_last_error=True)
    user.CreateDesktopW.restype = wintypes.HANDLE
    user.CreateDesktopW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
    ]
    user.CloseDesktop.argtypes = [wintypes.HANDLE]
    desktop = user.CreateDesktopW(f"seav-probe-{os.getpid()}", None, None, 0, GENERIC_ALL, None)
    if desktop:
        user.CloseDesktop(desktop)
        return None
    return MESSAGE_SANDBOX if ctypes.get_last_error() == ERROR_ACCESS_DENIED else None


def page_margins(html: str) -> tuple[float, float, float, float]:
    """The (top, right, bottom, left) margins in mm of the last ``@page { margin: … }`` rule, 0 when there is none.

    Qt prints with the margins of the layout it is given and ignores the CSS ones, so the sheet's own are read here
    (1 to 4 values in mm, in CSS order; anything else, such as ``auto``, counts as no margin).
    """
    style = re.search(r"<style>(.*?)</style>", html, re.DOTALL)  # the sheet's rules, not a CV text that says "@page"
    matches = list(PAGE_MARGIN.finditer(style.group(1)) if style else PAGE_MARGIN.finditer(html))
    match = (
        matches[-1] if matches else None
    )  # the last rule wins, as in CSS: an appearance setting comes after the sheet
    values = match.group(1).split() if match else []
    if not 1 <= len(values) <= 4 or not all(MILLIMETRES.match(value) for value in values):
        return (0.0, 0.0, 0.0, 0.0)
    numbers = [float(value.removesuffix("mm")) for value in values]
    top = numbers[0]
    right = numbers[1] if len(numbers) > 1 else top
    bottom = numbers[2] if len(numbers) > 2 else top
    left = numbers[3] if len(numbers) > 3 else right
    return (top, right, bottom, left)


def a4_layout(html: str = "") -> QPageLayout:
    """A4 portrait with the margins that the HTML asks for in its CSS ``@page`` rule (none by default)."""
    top, right, bottom, left = page_margins(html)
    return QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4),
        QPageLayout.Orientation.Portrait,
        QMarginsF(left, top, right, bottom),
        QPageLayout.Unit.Millimeter,
    )


def local_path(path: Path | str) -> str:
    """A file path in the form used to compare the files a page may read."""
    return os.path.normcase(os.path.normpath(str(path)))


def _make_interceptor(parent: QObject, allowed: tuple[str, ...] = ALLOWED_SCHEMES) -> Any:
    from PySide6.QtWebEngineCore import QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor

    class LocalOnlyInterceptor(QWebEngineUrlRequestInterceptor):
        blocked: list[str]
        files: set[str] | None  # the only files the page may open (`local_path` form); None: any file

        def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:  # noqa: N802 - Qt name
            url = info.requestUrl()
            scheme = url.scheme()
            if scheme not in allowed or (
                scheme == "file" and self.files is not None and local_path(url.toLocalFile()) not in self.files
            ):
                self.blocked.append(url.toString())
                info.block(True)

    interceptor = LocalOnlyInterceptor(parent)
    interceptor.blocked = []
    interceptor.files = None
    return interceptor


def make_local_page(
    parent: QObject, allowed: tuple[str, ...] = ALLOWED_SCHEMES, viewer: bool = False
) -> tuple[Any, Any, Any]:
    """A web page that can only read local content: returns (profile, interceptor, page), all owned by `parent`.

    The profile has no storage name (off the record) and the page has no plugin, window, clipboard, icon, capture or
    remote-content right; the caller sets `interceptor.files` to the files it may open. `viewer=True` gives back the
    built-in PDF viewer (the preview shows a PDF with it); the print page also loses the right to read other files.
    """
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings

    if blocker := environment_blocker():
        raise EngineBlocked(blocker)
    profile = QWebEngineProfile(parent)  # no storage name: off the record
    interceptor = _make_interceptor(parent, allowed)
    profile.setUrlRequestInterceptor(interceptor)
    page = QWebEnginePage(profile, parent)
    settings = page.settings()
    for attribute in (  # JavaScript stays on: the overflow check and the PDF viewer need it
        QWebEngineSettings.WebAttribute.PluginsEnabled,
        QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows,
        QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard,
        QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls,
        QWebEngineSettings.WebAttribute.ErrorPageEnabled,
        QWebEngineSettings.WebAttribute.AutoLoadIconsForPage,
        QWebEngineSettings.WebAttribute.ScreenCaptureEnabled,
        QWebEngineSettings.WebAttribute.AllowRunningInsecureContent,
    ):
        settings.setAttribute(attribute, False)
    if viewer:
        settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.PdfViewerEnabled, True)
    else:
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
    return profile, interceptor, page


class PdfRenderer(QObject):
    """One web page that prints the queued HTML files to PDF, one at a time, in the order they were queued."""

    finished = Signal(bool, object)  # (success, the PDF path on success, a French error text otherwise)
    measured = Signal(object, object)  # (HTML path, `checks.Measurement` of the page), before the verdict is acted on

    def __init__(self, parent: QObject | None = None, timeout_ms: int = TIMEOUT_MS) -> None:
        super().__init__(parent)
        self._queue: deque[tuple[Path, Path]] = deque()
        self._job: tuple[Path, Path] | None = None
        self._token = 0  # changes with each job: a late answer of an abandoned job is ignored
        self._profile: QWebEngineProfile | None = None
        self._page: QWebEnginePage | None = None
        self._interceptor: Any = None
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.setInterval(timeout_ms)
        self._timeout.timeout.connect(self._on_timeout)

    @property
    def busy(self) -> bool:
        return self._job is not None or bool(self._queue)

    @property
    def blocked_requests(self) -> list[str]:
        """The addresses the CV tried to reach and that were refused (empty for a normal CV)."""
        return list(self._interceptor.blocked) if self._interceptor is not None else []

    def render(self, html_path: Path | str, pdf_path: Path | str) -> None:
        """Queue one print job; safe to call again before the previous one has finished."""
        self._queue.append((Path(html_path), Path(pdf_path)))
        if self._job is None:
            self._next()

    def close(self) -> None:
        """Drop the queue and free the page, the CV it shows and its profile (a later ``render`` starts a new page)."""
        self._queue.clear()
        self._job = None
        self._token += 1
        self._timeout.stop()
        self._discard_page()

    # -- page life
    def _ensure_page(self) -> QWebEnginePage | None:
        if self._page is not None:
            return self._page
        try:
            self._profile, self._interceptor, page = make_local_page(self)
        except ImportError:
            return None
        page.loadFinished.connect(self._on_loaded)
        page.pdfPrintingFinished.connect(self._on_printed)
        self._page = page
        return page

    def _discard_page(self) -> None:
        if self._page is not None:
            self._page.loadFinished.disconnect(self._on_loaded)
            self._page.pdfPrintingFinished.disconnect(self._on_printed)
            self._page.deleteLater()  # the page first, then the profile it uses
            self._page = None
        if self._profile is not None:
            self._profile.deleteLater()
            self._profile = None
        self._interceptor = None

    # -- one job
    def _next(self) -> None:
        if not self._queue:
            return
        self._token += 1
        self._job = self._queue.popleft()
        blocker = environment_blocker()
        page = None if blocker else self._ensure_page()
        if page is None:
            self._finish(False, blocker or MESSAGE_ENGINE)
            return
        self._timeout.start()
        self._interceptor.files = {local_path(self._job[0])}  # this CV and nothing else on the disk
        page.load(QUrl.fromLocalFile(str(self._job[0])))

    def _finish(self, success: bool, payload: Any, reset_page: bool = False) -> None:
        job = self._job
        self._job = None
        self._token += 1
        self._timeout.stop()
        if not success and job is not None:
            discard(job[1])  # never leave a half-written PDF behind (a locked one is only a leftover: no exception)
        if reset_page:  # an abandoned page may still send answers: start again on a clean one
            self._discard_page()
        self.finished.emit(success, payload)
        if self._job is None:  # a slot may already have queued and started the next job
            self._next()

    def _on_timeout(self) -> None:
        self._finish(False, MESSAGE_TIMEOUT, reset_page=True)

    def _on_loaded(self, ok: bool) -> None:
        if self._job is None:
            return
        if not ok:
            self._finish(False, MESSAGE_LOAD)
            return
        self._poll_ready(self._token)

    def _poll_ready(self, token: int) -> None:
        if token != self._token or self._page is None:
            return

        def answer(ready: Any) -> None:
            if token != self._token:
                return
            if ready:
                QTimer.singleShot(SETTLE_MS, lambda: self._check_overflow(token))
            else:
                QTimer.singleShot(POLL_MS, lambda: self._poll_ready(token))

        self._page.runJavaScript(READY_SCRIPT, answer)

    def _check_overflow(self, token: int) -> None:
        if token != self._token or self._page is None or self._job is None:
            return

        def answer(overflow: Any) -> None:
            if token != self._token or self._page is None or self._job is None:
                return
            if overflow == NOT_A_CV:  # no CV in the page: it did not load as a web page
                self._finish(False, MESSAGE_LOAD)
                return
            self._page.runJavaScript(MEASURE_SCRIPT, lambda raw: self._verdict(token, overflow, raw))

        self._page.runJavaScript(OVERFLOW_SCRIPT, answer)

    def _verdict(self, token: int, overflow: Any, raw: Any) -> None:
        """The geometry came back: report it, then refuse the CV (naming what is at fault) or print it."""
        if token != self._token or self._page is None or self._job is None:
            return
        try:
            html = self._job[0].read_text(encoding="utf-8")
        except OSError:
            html = ""
        word = {True: "overflow", CLIPPED: CLIPPED, HEADER_CUT: HEADER_CUT}.get(overflow, "ok")
        measure = checks.parse_measurement(raw, verdict=word, margins=page_margins(html))
        if measure is not None:
            self.measured.emit(self._job[0], measure)
        if overflow in (CLIPPED, HEADER_CUT, True):
            message = {CLIPPED: MESSAGE_CLIPPED, HEADER_CUT: MESSAGE_HEADER}.get(overflow, MESSAGE_OVERFLOW)
            detail = checks.refusal_detail(measure, word)
            self._finish(False, f"{message}\n\nÀ l’origine : {detail}" if detail else message)
        else:
            self._page.runJavaScript(FLOW_SCRIPT, lambda _pages: self._print(token, html))

    def _print(self, token: int, html: str) -> None:
        if token == self._token and self._page is not None and self._job is not None:
            self._page.printToPdf(str(self._job[1]), a4_layout(html))

    def _on_printed(self, file_path: str, success: bool) -> None:
        if self._job is None or Path(file_path) != self._job[1]:
            return
        if success and self._job[1].is_file():
            self._finish(True, self._job[1])
        else:
            self._finish(False, MESSAGE_WRITE, reset_page=True)
