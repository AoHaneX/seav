"""PDF export: prints each HTML job, checks it, then renames all the PDFs at once (a failure keeps the old ones).

Everything runs in the GUI thread: Qt WebEngine prints asynchronously, so the window stays usable and only reads the
result through the ``done`` signal.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from . import checks, engine, model, pdf_verify
from .pdf_engine import MESSAGE_WRITE, PdfRenderer


class ExportController(QObject):
    """Runs the jobs one after the other on a `PdfRenderer`; `done(success, result)` is emitted exactly once."""

    done = Signal(bool, object)  # (success, list of Path | error text)

    def __init__(
        self,
        jobs: list[tuple[Path, str | None]],
        cv: dict[str, Any],
        renderer: PdfRenderer,
        parent: QObject | None = None,
        profile: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(parent)
        self.jobs = jobs
        self.cv = cv  # the v2 CV document: template, max_pages and the sections of each format
        self.profile = (
            profile  # with it, every PDF is read back and checked (see `pdf_verify`); without, only `check_pdf`
        )
        self.summaries: list[str] = []  # "Vérifié : …" of each PDF that passed the read-back
        self.renderer = renderer
        self._pending: list[tuple[Path, Path]] = []  # (temporary file, final PDF) of the jobs started so far
        self._finished = False

    def start(self) -> None:
        self.renderer.finished.connect(self._on_printed)
        self._print_next()

    def _print_next(self) -> None:
        html, _ = self.jobs[len(self._pending)]
        pdf = engine.next_available_path(html.with_suffix(".pdf"))
        temporary = pdf.with_name(f"{pdf.stem}.pending{pdf.suffix}")
        self._pending.append((temporary, pdf))
        self.renderer.render(html, temporary)

    def _on_printed(self, success: bool, payload: Any) -> None:
        if self._finished:
            return
        if not success:
            self._fail(str(payload))
            return
        html, forced_layout = self.jobs[len(self._pending) - 1]
        layout = forced_layout or model.default_layout(self.cv)
        try:
            engine.check_pdf(
                self._pending[-1][0],
                html.stem,
                max_pages=int(self.cv.get("max_pages", 1)),
                required_sections=self._required(layout),
                titles=model.heading_titles(self.cv),
            )
            self._verify(self._pending[-1][0], html, layout)
            engine.set_pdf_title(self._pending[-1][0], html)
            if len(self._pending) < len(self.jobs):
                self._print_next()
                return
        except Exception as error:  # noqa: BLE001 - whatever fails, the window shows it and keeps the old PDFs
            self._fail(str(error))
            return
        self._commit()

    def _required(self, layout: str) -> list[str]:
        """The sections whose title the PDF must carry: those of the format that print something (an empty one has no
        title); without the profile, all of them."""
        if self.profile is None:
            return list(self.cv["formats"][model.LAYOUT_ALIASES[layout]]["rubriques"])
        return model.printed_sections(self.profile, self.cv, layout)

    def _verify(self, pdf: Path, html: Path, layout: str) -> None:
        """Read the PDF back: a hidden item in it, a missing heading or (ATS) a picture refuses the whole export."""
        if self.profile is None:
            return
        fmt = model.LAYOUT_ALIASES[layout]
        verification = pdf_verify.verify_pdf(
            pdf,
            layout=layout,
            required_sections=self._required(layout),
            titles=model.heading_titles(self.cv),
            hidden=checks.hidden_items(self.profile, self.cv, layout),
            expected_text=[self.profile.get("nom", "")],
        )
        if not verification.ok:
            engine.discard(pdf)
            raise ValueError(pdf_verify.refusal(f"{checks.FORMAT_NAMES[fmt]} {html.stem}", verification))
        self.summaries.append(verification.summary)

    def _commit(self) -> None:
        """Rename every PDF into place; if one rename fails, take back those already done (all or nothing)."""
        done: list[Path] = []
        try:
            for temporary, pdf in self._pending:
                os.replace(temporary, pdf)
                done.append(pdf)
        except OSError:
            for pdf in done:  # created by this export: next_available_path never chose an existing name
                engine.discard(pdf)
            self._fail(MESSAGE_WRITE)
        else:
            self._finish(True, [pdf for _, pdf in self._pending])

    def _fail(self, text: str) -> None:
        for temporary, _ in self._pending:
            engine.discard(temporary)
        self._finish(False, text)

    def _finish(self, success: bool, result: Any) -> None:
        self._finished = True
        self.renderer.finished.disconnect(self._on_printed)
        self.done.emit(success, result)
