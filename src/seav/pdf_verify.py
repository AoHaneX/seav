"""Reads a freshly written PDF back and checks what it promises (no Qt): text, hidden items, headings, no image.

The export prints a PDF, then asks `verify_pdf` to read it again with pypdf, as a recruiting tool would: is the text
extractable, are the headings of the chosen sections there, is anything the user hid still in the text or in a link
address, and, for the ATS format, is the file free of pictures. The result says what was verified; it claims nothing
about any particular software. A failed check makes the export refuse (and delete) the PDF.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import checks, engine, model

MIN_TEXT = 40  # characters: fewer means the PDF is a picture of text, or empty
MAX_DEPTH = 6  # nested form XObjects followed when looking for pictures


@dataclass(frozen=True)
class Verification:
    passed: tuple[str, ...]  # what was verified, in French
    problems: tuple[str, ...]  # what is wrong, in French

    @property
    def ok(self) -> bool:
        return not self.problems

    @property
    def summary(self) -> str:
        return "Vérifié : " + ", ".join(self.passed) + "." if self.passed else ""


def link_addresses(reader: Any) -> list[str]:
    """The addresses of the clickable links (URI annotations) of every page."""
    found: list[str] = []
    for page in reader.pages:
        for annotation in page.get("/Annots", []) or []:
            action = annotation.get_object().get("/A")
            if action is not None and "/URI" in action:
                found.append(str(action["/URI"]))
    return found


def _has_image(resources: Any, depth: int = 0) -> bool:
    """True when the resources hold a picture, in the page or in a nested form (a drawing made of pictures)."""
    if resources is None or depth > MAX_DEPTH:
        return False
    resources = resources.get_object()
    xobjects = resources.get("/XObject")
    if xobjects is None:
        return False
    for reference in xobjects.get_object().values():
        item = reference.get_object()
        kind = item.get("/Subtype")
        if kind == "/Image":
            return True
        if kind == "/Form" and _has_image(item.get("/Resources"), depth + 1):
            return True
    return False


def has_image(reader: Any) -> bool:
    return any(_has_image(page.get("/Resources")) for page in reader.pages)


def verify_pdf(
    pdf_path: Path | str,
    *,
    layout: str,
    required_sections: Iterable[str] = (),
    hidden: checks.HiddenItems | None = None,
    expected_text: Iterable[str] = (),
    titles: Mapping[str, str] | None = None,
) -> Verification:
    """Verify the PDF at `pdf_path` printed in `layout` ("visuel", "graphique" or "ats").

    Checks: the text can be extracted (and holds each of `expected_text`, such as the person's name); the heading of
    every section of `required_sections` (section ids such as "experiences") is there under its EFFECTIVE title (`titles`
    are the custom ones of the CV, `model.custom_titles`); none of the `hidden` items (see `checks.hidden_items`) appears in
    the text or in a link address; the ATS format holds no picture. A damaged file raises, like `engine.check_pdf`.
    """
    from pypdf import PdfReader

    fmt = model.LAYOUT_ALIASES[layout]
    reader = PdfReader(Path(pdf_path))
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    passed: list[str] = []
    problems: list[str] = []
    wanted = [item for item in (str(e).strip() for e in expected_text) if item]
    absent = [item for item in wanted if checks.flatten(item) not in checks.flatten(text)]
    if len(text.strip()) < MIN_TEXT or absent:
        problems.append(
            "Le texte du PDF ne peut pas être extrait correctement"
            + (f" (il manque : {', '.join(absent)})." if absent else ".")
        )
    else:
        passed.append("texte extractible")
    required = list(required_sections)
    missing = engine.missing_sections(text, required, titles)
    if missing:
        problems.append("Titres de rubriques absents du PDF : " + ", ".join(missing) + ".")
    elif required:
        passed.append(
            f"{len(required)} titre{'s' if len(required) > 1 else ''} de rubrique présent{'s' if len(required) > 1 else ''}"
        )
    if hidden is not None:
        leaks = checks.find_leaks(hidden, text, link_addresses(reader))
        if leaks:
            problems.append(
                "Un élément masqué se retrouve dans le PDF : " + ", ".join(leaks[:3]) + ". Le PDF n’a pas été gardé."
            )
        else:
            passed.append("aucun élément masqué dans le texte ni dans les liens")
    if fmt == checks.ATS:
        if has_image(reader):
            problems.append("Le PDF ATS contient une image, ce qu’un CV ATS ne doit pas faire.")
        else:
            passed.append("aucune image")
    return Verification(tuple(passed), tuple(problems))


def refusal(fmt_label: str, verification: Verification) -> str:
    """The French error of an export whose PDF failed the read-back."""
    return f"Le PDF créé ({fmt_label}) n’a pas passé la vérification : " + " ".join(verification.problems)
