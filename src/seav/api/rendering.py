"""Printing CVs to PDF without a window: the only part of the API that needs Qt (imported when a PDF is asked for).

The same steps as the window's export (`ExportController`: print, check the pages and the sections, read the PDF back
and refuse a hidden item), run on a headless application. A PDF never replaces an existing file: the name gets a number.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .. import checks, engine, fill, model
from .core import ApiError

PRINT_TIMEOUT_S = 240.0
LAYOUT_FORMAT = {"visuel": checks.GRAPHIQUE, "ats": checks.ATS}
FORMAT_NAMES = {"graphique": checks.GRAPHIQUE, "ats": checks.ATS}
FILE_SUFFIX = {"graphique": ("visuel", "_graphique"), "ats": ("ats", "_ATS")}


def _application() -> Any:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # no window, ever
    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtWidgets import QApplication

    existing = QApplication.instance()
    if existing is not None:
        return existing
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    if (
        "--disable-gpu" not in flags
    ):  # headless: software painting, or the PDF viewer grabs as a blank picture (sandbox untouched)
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{flags} --disable-gpu".strip()
    return QApplication(["seav", "--api"])


def _pump(finished: dict[str, Any], what: str) -> None:
    from PySide6.QtWidgets import QApplication

    end = time.monotonic() + PRINT_TIMEOUT_S
    while "ok" not in finished and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    if "ok" not in finished:
        raise ApiError("internal", f"Le moteur PDF n’a pas répondu ({what}).")


def page_count(pdf: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(pdf).pages)


def print_cv(
    root: Path, cv_id: str, formats: list[str], final: bool, profile: Mapping[str, Any], cv: Mapping[str, Any]
) -> dict[str, Any]:
    """Print one CV in the given formats into `output/`: {"files": [Path], "verified": [str], "measures": {format: m}}.

    Raises ApiError("invalid_input") with the French reason when the engine refuses the CV (overflow, too many pages,
    a hidden item in the PDF…); no PDF is left then (the HTML it was printed from stays in `output/`). When the engine
    itself fails (it cannot start, load the page, write the file, or it takes too long) the code is `internal`: the CV is
    not at fault and the same call can be repeated.
    """
    _application()
    from ..export import ExportController
    from ..pdf_engine import MESSAGE_ENGINE, MESSAGE_LOAD, MESSAGE_SANDBOX, MESSAGE_TIMEOUT, MESSAGE_WRITE, PdfRenderer

    engine.ROOT = Path(root)
    output = engine.ROOT / "output"
    output.mkdir(exist_ok=True)
    try:
        jobs: list[tuple[Path, str | None]] = [
            (
                engine.render_profile(cv_id, final, layout=FILE_SUFFIX[fmt][0], output_suffix=FILE_SUFFIX[fmt][1]),
                FILE_SUFFIX[fmt][0],
            )
            for fmt in formats
        ]
    except (ValueError, model.ModelError) as error:
        raise ApiError("invalid_input", str(error)) from None
    renderer = PdfRenderer()
    measures: dict[str, Any] = {}
    renderer.measured.connect(lambda html, measure: measures.__setitem__(Path(str(html)).stem, measure))
    controller = ExportController(jobs, dict(cv), renderer, profile=profile)
    finished: dict[str, Any] = {}
    controller.done.connect(lambda ok, payload: finished.update(ok=ok, payload=payload))
    try:
        controller.start()
        _pump(finished, cv_id)
    finally:
        renderer.close()
    if not finished["ok"]:
        reason = str(finished["payload"])
        raise ApiError(
            "internal"
            if reason in (MESSAGE_ENGINE, MESSAGE_LOAD, MESSAGE_SANDBOX, MESSAGE_TIMEOUT, MESSAGE_WRITE)
            else "invalid_input",
            reason,
            {"cv": cv_id, "formats": list(formats)},
        )
    return {
        "files": [Path(path) for path in finished["payload"]],
        "verified": list(dict.fromkeys(controller.summaries)),
        "measures": {
            LAYOUT_FORMAT[layout]: measures.get(html.stem)
            for html, layout in jobs
            if layout is not None and measures.get(html.stem) is not None
        },
    }


def optimize_cv(
    root: Path,
    cv_id: str,
    profile: Mapping[str, Any],
    cv: Mapping[str, Any],
    goal: str,
    formats: Sequence[str],
    target: float | None = None,
    classic: bool = False,
    min_pt: float | None = None,
    max_pt: float | None = None,
) -> Any:
    """Search the density at which the CV holds the pages of `goal` (`density.GOALS`) in each of `formats`, filled to
    `target` % of the last page (the CV's own `densite.cible` when None; `classic`: the spaces grow before the text): the
    `density.Outcome` (`min_pt`, `max_pt`: the running text may not go below / above this size). Nothing is written; a few
    seconds per format (see `optimize.LayoutSearch`)."""
    _application()
    from ..optimize import LayoutSearch

    engine.ROOT = Path(root)
    try:
        search = LayoutSearch(
            cv_id,
            profile,
            cv,
            goal,
            [FORMAT_NAMES[f] for f in formats],
            target=target,
            classic=classic,
            min_pt=min_pt,
            max_pt=max_pt,
        )
    except ValueError as error:
        raise ApiError("invalid_input", str(error)) from None
    finished: dict[str, Any] = {}
    search.done.connect(lambda outcome: finished.update(ok=True, outcome=outcome))
    search.start()
    _pump(finished, cv_id)
    return finished["outcome"]


def measure_cv(
    root: Path,
    cv_id: str,
    profile: Mapping[str, Any],
    cv: Mapping[str, Any],
    formats: Sequence[str] | None = None,
    text: bool = False,
    flow: bool = False,
    keep: Path | None = None,
) -> dict[str, Any]:
    """The layout of a CV in both formats (or the `formats` asked) as the print page sees it (nothing is kept):
    {format: {"measure": Measurement, "ok", "message"}}, the measure with its page count and its `fill` (read from the
    PDF; `text`: the printed text too, as row["text"]; `flow`: a graphic CV that overflows its page limit runs on to more
    pages instead of being refused, so that its real length is known; `keep`: a folder the printed PDFs are copied into,
    as row["pdf"]). A format the engine refuses is reported as such (`verdict`), not raised."""
    wanted = {fmt: spec for fmt, spec in FILE_SUFFIX.items() if formats is None or fmt in formats}
    from ..pdf_engine import PdfRenderer, environment_blocker, failure_reason

    if blocker := environment_blocker():  # known beforehand: no application, no print, no wait
        return {
            LAYOUT_FORMAT[layout]: {"measure": None, "ok": False, "message": blocker, "reason": failure_reason(blocker)}
            for layout, _ in wanted.values()
        }
    _application()

    engine.ROOT = Path(root)
    result: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="seav-measure-") as folder:
        base = Path(folder)
        renderer = PdfRenderer()
        answers: list[tuple[bool, Any]] = []
        measures: dict[str, Any] = {}
        renderer.finished.connect(lambda ok, payload: answers.append((ok, payload)))
        renderer.measured.connect(lambda html, measure: measures.__setitem__(Path(str(html)).stem, measure))
        try:
            for fmt, (layout, _) in wanted.items():
                printed = {**cv, "max_pages": max(int(cv.get("max_pages") or 1), 4)} if flow else cv
                documents = {"profil": model.normalise_profile(profile), "cv": model.normalise_cv(printed)}
                html = base / f"{fmt}.html"
                html.write_text(engine.render_html(cv_id, documents, layout=layout), encoding="utf-8")
                renderer.render(html, base / f"{fmt}.pdf")
            end = time.monotonic() + PRINT_TIMEOUT_S
            from PySide6.QtWidgets import QApplication

            while len(answers) < len(wanted) and time.monotonic() < end:
                QApplication.processEvents()
                time.sleep(0.005)
            if len(answers) < len(wanted):
                raise ApiError("internal", "Le moteur PDF n’a pas répondu (mesure).")
            for (fmt, (layout, _)), (ok, payload) in zip(wanted.items(), answers, strict=True):
                measure = measures.get(fmt)
                if ok and measure is not None:
                    pdf = base / f"{fmt}.pdf"
                    context = model.resolve_composed(model.normalise_profile(profile), model.normalise_cv(cv), layout)
                    read = fill.of_pdf(pdf, measure.layout, int(cv.get("max_pages") or 1), measure, context)
                    measure = dataclasses.replace(measure, pages=page_count(pdf), fill=read)
                result[LAYOUT_FORMAT[layout]] = {
                    "measure": measure,
                    "ok": ok,
                    "message": "" if ok else str(payload),
                    "reason": "" if ok else failure_reason(str(payload)),
                    **({"text": engine.pdf_text(base / f"{fmt}.pdf")} if text and ok else {}),
                }
                if keep is not None and ok:
                    keep.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(base / f"{fmt}.pdf", keep / f"{fmt}.pdf")
                    result[LAYOUT_FORMAT[layout]]["pdf"] = keep / f"{fmt}.pdf"
        finally:
            renderer.close()
    return result


SCROLLBAR_PX = 24


def unpainted(image: Any) -> bool:
    """The viewer's empty grey (or white) with its scrollbar: `looks_blank` alone sees the bar and calls it a page."""
    from ..thumbnails import looks_blank

    return bool(looks_blank(image.copy(0, 0, image.width() - SCROLLBAR_PX, image.height())))


def render_pages(pdf: Path, pages: Sequence[int], dest: Path, stem: str, width: int = 700) -> list[dict[str, Any]]:
    """Pictures (PNG, `width` px wide) of pages of a printed PDF, written to `dest` as `<stem>-p<n>.png`: the PDF is shown
    by the viewer of the engine itself (a page that reads this one file and nothing else, as the preview does), so the
    picture is what a reader sees. Returns [{"page", "file", "width", "height"}]; raises ApiError("internal") when the
    viewer cannot start or paint."""
    _application()
    from PySide6.QtCore import QObject, Qt, QUrl
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication

    from ..pdf_engine import EngineBlocked, local_path, make_local_page
    from ..preview import FIT_PAGE, VIEWER_SCHEMES, viewer_fragment

    owner = QObject()
    try:
        _profile, interceptor, page = make_local_page(owner, VIEWER_SCHEMES, viewer=True)
    except EngineBlocked as error:
        raise ApiError("internal", str(error)) from None
    interceptor.files = {local_path(pdf)}
    view = QWebEngineView()
    view.setPage(page)
    view.resize(900, 1060)
    view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    view.show()
    loaded: list[bool] = []
    view.loadFinished.connect(loaded.append)

    def wait(seconds: float, until: Any = None) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end and not (until and until()):
            QApplication.processEvents()
            time.sleep(0.01)

    dest.mkdir(parents=True, exist_ok=True)
    made: list[dict[str, Any]] = []
    shown = None  # the viewer keeps the page it painted last until the next one is drawn
    try:
        for number in pages:
            loaded.clear()
            url = QUrl.fromLocalFile(str(pdf))
            url.setQuery(f"n={number}")  # another address each time: the viewer ignores a load of the one it holds
            url.setFragment(f"page={number}&{viewer_fragment(FIT_PAGE)}")
            view.setUrl(url)
            wait(30, lambda: bool(loaded))
            picture = None
            for _try in range(10):  # the viewer paints a little after it says it has loaded (longer on a busy PC)
                wait(1.0)
                picture = view.grab().toImage()
                if not unpainted(picture) and picture != shown:
                    break
            if picture is None or unpainted(picture) or picture == shown:
                raise ApiError("internal", f"Le visionneur PDF n’a pas dessiné la page {number}.")
            shown = picture
            picture = picture.scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)
            target = dest / f"{stem}-p{number}.png"
            if not picture.save(str(target)):
                raise ApiError("io_error", f"L’image {target.name} n’a pas pu être écrite.")
            made.append({"page": number, "file": str(target), "width": picture.width(), "height": picture.height()})
    finally:
        view.close()
        view.deleteLater()
        owner.deleteLater()
    return made
