"""``seav --self-test [REPORT]``: checks that an installation (or the frozen Windows build) really works.

It never touches the user's workspace: everything happens in a throw-away folder. It verifies the packaged resources,
that Qt and Qt WebEngine start, then prints the starter CV in both formats to real PDFs and reads them back (one A4
page, extractable text, no picture in the ATS one). The summary is written in French, with the English meaning of
each failure, to REPORT when given (a windowed executable has no console) and to the standard output.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any

CV_ID = "generaliste"
LAYOUTS = (("visuel", "graphique"), ("ats", "ATS"))
PRINT_TIMEOUT_S = 90.0


def _check(condition: bool, failure: str) -> None:
    if not condition:
        raise RuntimeError(failure)


def check_resources(lines: list[str]) -> None:
    from . import workspace

    needed = {
        "modèles (templates)": sorted(workspace.TEMPLATES.glob("*.html")),
        "feuilles d'impression (styles)": sorted(workspace.STYLES.glob("*.css")),
        "profil vierge (blank)": sorted(workspace.BLANK.rglob("*.yaml")),
        "données de démonstration (demo)": sorted(workspace.DEMO.rglob("*.yaml")),
        "police Chakra Petch": [workspace.FONT] if workspace.FONT.is_file() else [],
        "icônes": sorted((workspace.PACKAGE / "assets" / "branding").glob("icon-*.png")),
        "fond marin": sorted((workspace.PACKAGE / "assets" / "backgrounds").glob("*.webp")),
    }
    for label, files in needed.items():
        _check(bool(files), f"ressource introuvable / resource missing: {label}")
        lines.append(f"Ressource : {label} ({len(files)})")


def check_assistant_interface(lines: list[str]) -> None:
    """The marker ReefKit Tools reads without starting the application must match this build."""
    from . import theme
    from .api.agent import version_info

    marker = json.loads((theme.ASSETS / "agent.json").read_text(encoding="utf-8"))
    _check(marker == version_info(), "interface assistant incohérente / assistant interface marker out of date")
    lines.append(f"Interface assistant : API {marker['api']}")


def check_api(lines: list[str], home: Path) -> None:
    """One real read through the same entry point as `--api`, on the throw-away workspace."""
    from .api.agent import handle

    answer = handle({"api": 1, "op": "status.get", "args": {}}, home)
    _check(answer.get("ok") is True, f"API locale : {answer}")
    lines.append(f"API locale : lecture du dossier de travail réussie ({len(answer['result']['cvs'])} CV)")


def _print(renderer, jobs: list[tuple[Path, Path]]) -> list[tuple[bool, object]]:
    from PySide6.QtWidgets import QApplication

    answers: list[tuple[bool, object]] = []
    renderer.finished.connect(lambda ok, payload: answers.append((ok, payload)))
    for html, pdf in jobs:
        renderer.render(html, pdf)
    end = time.monotonic() + PRINT_TIMEOUT_S
    while len(answers) < len(jobs) and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    _check(len(answers) == len(jobs), "le moteur PDF n'a pas répondu / the PDF engine did not answer")
    return answers


def check_pdfs(lines: list[str], home: Path) -> None:
    from PySide6.QtWebEngineCore import qWebEngineChromiumVersion

    from . import engine, model, pdf_verify
    from .pdf_engine import PdfRenderer

    engine.set_root(home)
    profile = model.load_profile(home)
    cv = model.load_cv(home, CV_ID)
    lines.append(f"Qt WebEngine : Chromium {qWebEngineChromiumVersion()!s}")
    jobs = []
    for layout, name in LAYOUTS:
        html = engine.render_profile(CV_ID, layout=layout, output_suffix=f"_{name}")
        jobs.append((html, html.with_suffix(".pdf")))
    renderer = PdfRenderer()
    try:
        answers = _print(renderer, jobs)
    finally:
        renderer.close()
    for (layout, name), (ok, payload) in zip(LAYOUTS, answers, strict=True):
        _check(ok, f"impression du CV {name} impossible / printing failed: {payload}")
        pdf = Path(str(payload))
        fmt = model.LAYOUT_ALIASES[layout]
        pages = engine.check_pdf(pdf, name, max_pages=1, required_sections=cv["formats"][fmt]["rubriques"])
        _check(pages == 1, f"CV {name} : {pages} pages au lieu d'une / pages instead of one")
        verification = pdf_verify.verify_pdf(
            pdf,
            layout=layout,
            required_sections=cv["formats"][fmt]["rubriques"],
            expected_text=[profile.get("nom", "")],
        )
        _check(verification.ok, f"CV {name} : {' '.join(verification.problems)}")
        lines.append(f"PDF {name} : 1 page, {pdf.stat().st_size // 1024} Ko. {verification.summary}")


def _inked(icon: Any) -> bool:
    """True when the icon paints at least one visible pixel."""
    image = icon.pixmap(24, 24).toImage()
    return any(image.pixelColor(x, y).alpha() for x in range(image.width()) for y in range(image.height()))


def check_window(lines: list[str]) -> None:
    """Build the main window (never shown): every widget module, icon and image format it needs must load."""
    from .window import MainWindow

    window = MainWindow()
    lines.append(f"Fenêtre principale : construite ({window.sizeHint().width()} x {window.sizeHint().height()})")
    blank = [key for key, button in window.nav_buttons.items() if not _inked(button.icon())]
    _check(
        not blank, f"Icônes de navigation vides : {', '.join(blank)} (illustrations PNG ou icônes SVG, Qt SVG compris)."
    )
    lines.append(f"Icônes de navigation : {len(window.nav_buttons)} chargées (illustrations ReefKit et SVG)")
    window.close()
    window.deleteLater()


def _narrow(stream: object) -> bool:
    """True when the console code page cannot show French accents (printing them would raise)."""
    try:
        "éèàç".encode(getattr(stream, "encoding", None) or "ascii")
    except UnicodeEncodeError:
        return True
    return False


def self_test(report: Path | None = None) -> int:
    """Run every check; returns 0 when all pass, 1 otherwise. The summary goes to `report` and to stdout."""
    lines: list[str] = []
    try:
        from PySide6.QtCore import QCoreApplication, Qt
        from PySide6.QtWidgets import QApplication

        from . import __version__, theme, workspace

        lines.append(f"{theme.APP_NAME} {__version__}")
        check_resources(lines)
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
        _app = QApplication.instance() or QApplication(["seav"])
        _check(not theme.app_icon().isNull(), "icône introuvable / icon not found")
        _check(not theme.background().isNull(), "fond introuvable (module WebP de Qt ?) / background not found")
        font = theme.title_font()
        _check(font != "Consolas", "police Chakra Petch introuvable / Chakra Petch font not found")
        lines.append(f"Police du titre : {font}")
        check_assistant_interface(lines)
        with tempfile.TemporaryDirectory(prefix="seav-selftest-") as folder:
            home = Path(folder) / "SeaV"
            workspace.ensure_workspace(home, workspace.DEMO)  # the PDF checks need example content
            _check((home / "profil.yaml").is_file(), "dossier de travail non préparé / workspace not prepared")
            lines.append("Dossier de travail temporaire : prêt")
            check_api(lines, home)
            check_pdfs(lines, home)
            check_window(lines)
        lines.append("OK : tout fonctionne. / All checks passed.")
        code = 0
    except Exception:  # noqa: BLE001 - the report must say what failed
        lines.append(traceback.format_exc())
        lines.append("ÉCHEC / FAILED")
        code = 1
    text = "\n".join(lines) + "\n"
    if report is not None:
        report.write_text(text, encoding="utf-8")
    if sys.stdout is not None:  # a windowed executable has no console
        sys.stdout.write(text.encode("ascii", "backslashreplace").decode("ascii") if _narrow(sys.stdout) else text)
    return code
