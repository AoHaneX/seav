"""The export controller: all PDFs appear together, or none replaces anything; an existing PDF is never overwritten."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QTimer, Signal

from seav import engine, model
from seav.export import ExportController
from seav.pdf_engine import MESSAGE_WRITE

pytestmark = pytest.mark.slow


class ScriptedRenderer(QObject):
    """Answers each job as the test decides: a PDF copied from a real one, or an error text."""

    finished = Signal(bool, object)

    def __init__(self, answers):
        super().__init__()
        self.answers = list(answers)
        self.jobs: list[tuple[Path, Path]] = []

    def render(self, html, pdf):
        self.jobs.append((Path(html), Path(pdf)))
        answer = self.answers.pop(0)
        if isinstance(answer, bytes):
            Path(pdf).write_bytes(answer)
        reply = (True, Path(pdf)) if isinstance(answer, bytes) else (False, answer)
        QTimer.singleShot(0, lambda: self.finished.emit(*reply))


@pytest.fixture
def jobs_and_version(workspace):
    version = model.load_cv(workspace, "generaliste")
    jobs = [
        (engine.render_profile("generaliste", layout="visuel", output_suffix="_graphique"), "visuel"),
        (engine.render_profile("generaliste", layout="ats", output_suffix="_ATS"), "ats"),
    ]
    return jobs, version


def run(controller, pump):
    results = []
    controller.done.connect(lambda success, result: results.append((success, result)))
    controller.start()
    assert pump(lambda: bool(results), 60)
    return results


def test_success_renames_every_pdf_and_never_overwrites(renderer, workspace, jobs_and_version, pump):
    jobs, version = jobs_and_version
    output = workspace / "output"
    (output / "CV_Prenom_generaliste_graphique.pdf").write_bytes(b"old")

    [(success, result)] = run(ExportController(jobs, version, renderer), pump)

    assert success, result
    assert [path.name for path in result] == ["CV_Prenom_generaliste_graphique_1.pdf", "CV_Prenom_generaliste_ATS.pdf"]
    assert all(path.stat().st_size > 1000 for path in result)
    assert (output / "CV_Prenom_generaliste_graphique.pdf").read_bytes() == b"old"
    assert not list(output.glob("*.pending*"))


def test_second_export_gets_new_names_again(renderer, workspace, jobs_and_version, pump):
    jobs, version = jobs_and_version
    first = run(ExportController(jobs, version, renderer), pump)[0][1]
    second = run(ExportController(jobs, version, renderer), pump)[0][1]
    assert not set(first) & set(second) and all(path.exists() for path in (*first, *second))


def test_a_check_failure_keeps_the_old_pdfs_and_leaves_no_pending_file(renderer, workspace, jobs_and_version, pump):
    jobs, version = jobs_and_version
    output = workspace / "output"
    (output / "CV_Prenom_generaliste_ATS.pdf").write_bytes(b"old ats")
    # The ATS job is checked against a section its HTML does not contain: forced failure after the first PDF is made.
    html_ats = jobs[1][0]
    html_ats.write_text(html_ats.read_text(encoding="utf-8").replace("Compétences", "Savoir-faire"), encoding="utf-8")

    [(success, message)] = run(ExportController(jobs, version, renderer), pump)

    assert not success and "Rubriques absentes : Compétences" in message
    assert (output / "CV_Prenom_generaliste_ATS.pdf").read_bytes() == b"old ats"
    assert not (output / "CV_Prenom_generaliste_graphique.pdf").exists()
    assert not list(output.glob("*.pending*"))


def test_a_renderer_failure_stops_the_export_at_once(workspace, jobs_and_version, pump, monkeypatch):
    monkeypatch.setattr(engine, "check_pdf", lambda *args, **kwargs: 1)  # the stand-in PDF is not a real one
    jobs, version = jobs_and_version
    output = workspace / "output"
    (output / "CV_Prenom_generaliste_graphique.pdf").write_bytes(b"old")
    renderer = ScriptedRenderer([b"%PDF-partial", "Débordement horizontal détecté dans le CV."])

    [(success, message)] = run(ExportController(jobs, version, renderer), pump)

    assert not success and message == "Débordement horizontal détecté dans le CV."
    assert len(renderer.jobs) == 2
    assert (output / "CV_Prenom_generaliste_graphique.pdf").read_bytes() == b"old"
    assert not list(output.glob("*.pending*"))
    assert sorted(path.name for path in output.glob("*.pdf")) == ["CV_Prenom_generaliste_graphique.pdf"]


def test_an_unreadable_pdf_is_refused_in_plain_french(workspace, jobs_and_version, pump):
    jobs, version = jobs_and_version
    renderer = ScriptedRenderer([b"not a pdf at all"])

    [(success, message)] = run(ExportController(jobs, version, renderer), pump)

    assert not success and "illisible" in message
    assert len(renderer.jobs) == 1 and not list((workspace / "output").glob("*.pending*"))


def test_the_exported_pdfs_carry_the_title_of_the_cv_and_keep_their_links(renderer, workspace, jobs_and_version, pump):
    from pypdf import PdfReader

    jobs, version = jobs_and_version
    [(success, result)] = run(ExportController(jobs, version, renderer), pump)
    assert success, result
    for path in result:
        reader = PdfReader(path)
        assert "Prénom NOM" in str(reader.metadata.title)
        assert "Prénom NOM" in reader.pages[0].extract_text()
        assert reader.pages[0].get("/Annots")
    assert not list((workspace / "output").glob("*.title"))


def test_a_pending_file_that_cannot_be_deleted_does_not_freeze_the_export(
    workspace, jobs_and_version, pump, monkeypatch
):
    """A locked leftover (antivirus, indexer) used to raise inside the slot: `done` never came and the window stayed busy."""
    monkeypatch.setattr(engine, "check_pdf", lambda *args, **kwargs: 1)
    real_unlink = Path.unlink

    def locked(self, missing_ok=False):
        if ".pending" in self.name:
            raise PermissionError(5, "Accès refusé")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", locked)
    jobs, version = jobs_and_version
    renderer = ScriptedRenderer([b"%PDF-partial", "Débordement horizontal détecté dans le CV."])

    [(success, message)] = run(ExportController(jobs, version, renderer), pump)

    assert not success and message == "Débordement horizontal détecté dans le CV."


def test_a_failed_rename_takes_back_the_pdfs_already_in_place(renderer, workspace, jobs_and_version, pump, monkeypatch):
    import os

    jobs, version = jobs_and_version
    real_replace = os.replace
    renames = []

    def second_rename_fails(source, destination):
        if str(source).endswith(".pending.pdf"):
            renames.append(destination)
            if len(renames) == 2:
                raise PermissionError(32, "Fichier utilisé par un autre processus")
        real_replace(source, destination)

    monkeypatch.setattr(os, "replace", second_rename_fails)

    [(success, message)] = run(ExportController(jobs, version, renderer), pump)

    assert not success and message == MESSAGE_WRITE  # French, not the raw system text
    assert len(renames) == 2
    output = workspace / "output"
    assert not list(output.glob("*.pdf")) and not list(output.glob("*.pending*"))
