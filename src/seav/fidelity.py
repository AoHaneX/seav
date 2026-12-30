"""What a CV selected against what its documents show: the check behind « no selected information may vanish silently ».

Qt-free. `expected` lists every text the selection asks for (from `model.resolve_composed`, the one filter every
document goes through); `missing` says which of them a generated text (HTML, PDF or Word, as plain text) does not hold.

Two things are never expected, because the layout itself does not print them: the free `description` of an experience
shown as missions (and the missions of one shown as a description), see `base.html`. They are reported apart, as
`unprinted`, so that nobody believes they are in the document. A text found in a PDF is not proof that it is visible
(Chromium keeps clipped text in the file): the geometry check (`pdf_engine`, « colonne coupée ») covers that.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any

from . import model

SECTION_KEYS = {
    "experiences": "experiences",
    "projets": "projets",
    "formation": "formations",
    "competences": "competences",
    "langues": "langues",
    "certifications": "certifications",
    "centres_interet": "centres_interet",
    "competences_transversales": "competences_transversales",
    "complements": "complements",
}
SUB_NAMES = ("realisations", "responsabilites", "resultats", "acquis", "competences", "travaux", "technologies")
MAX_REPORTED = 12


@dataclass(frozen=True)
class Expected:
    section: str  # the id of the section (« experiences »)
    where: str  # « Atelier Océan · mission », for a message
    text: str


@dataclass(frozen=True)
class Check:
    expected: int  # texts the selection asks for
    missing: tuple[Expected, ...]  # those the document does not hold
    unprinted: tuple[Expected, ...]  # selected but never printed by the layout (see the module doc)

    @property
    def found(self) -> int:
        return self.expected - len(self.missing)

    @property
    def ok(self) -> bool:
        return not self.missing

    def summary(self, limit: int = MAX_REPORTED) -> dict[str, Any]:
        out: dict[str, Any] = {"expected": self.expected, "found": self.found}
        if self.missing:
            out["missing"] = [f"{item.where} : {item.text[:70]}" for item in self.missing[:limit]]
            if len(self.missing) > limit:
                out["missing_more"] = len(self.missing) - limit
        if self.unprinted:
            out["unprinted"] = [f"{item.where} : {item.text[:70]}" for item in self.unprinted[:limit]]
        return out


def normalise(text: str) -> str:
    """The text as a comparison key: no case, no space, one kind of quote and dash (a PDF re-flows lines and spaces)."""
    text = unicodedata.normalize("NFKC", str(text)).casefold()
    text = text.translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "\u00ad": ""}))
    return re.sub(r"\s+", "", text)


def _texts(values: Iterable[Any]) -> list[str]:
    return [str(value) for value in values if value is not None and str(value).strip()]


def expected(context: Mapping[str, Any]) -> tuple[list[Expected], list[Expected]]:
    """(the texts the selection asks the documents to show, the selected texts the layout leaves out)."""
    want: list[Expected] = []
    unprinted: list[Expected] = []
    sections = [section for section in context.get("sections", ()) if section not in context.get("vides", ())]

    def add(section: str, where: str, *texts: Any) -> None:
        want.extend(Expected(section, where, text) for text in _texts(texts))

    if "profil" in sections:
        add("profil", "Profil", context.get("accroche", ""))
    for section in sections:
        key = SECTION_KEYS.get(section)
        for item in context.get(key, ()) if key else ():
            if isinstance(item, str):  # interests and transversal skills are plain texts
                add(section, f"{model.SECTION_LABELS.get(section, section)} › {item[:40]}", item)
                continue
            if item.get("visible") is False:
                continue
            label = str(item.get("poste") or item.get("nom") or item.get("titre") or item.get("texte") or "")[:40]
            where = f"{model.SECTION_LABELS.get(section, section)} › {label}"
            if section == "experiences":
                add(section, where, item.get("poste"), item.get("entreprise"), item.get("periode"))
                if item.get("affichage") == "missions":
                    add(section, f"{where} › mission", *item.get("missions", ()))
                    unprinted.extend(
                        Expected(section, f"{where} › description", text) for text in _texts([item.get("description")])
                    )
                else:
                    add(section, f"{where} › description", item.get("description"))
                    unprinted.extend(
                        Expected(section, f"{where} › mission", text) for text in _texts(item.get("missions", ()))
                    )
            elif section == "projets":
                add(section, where, item.get("nom"), item.get("type"), item.get("description"), item.get("stack"))
            elif section == "formation":
                add(section, where, item.get("titre"), item.get("organisme"), item.get("periode"), item.get("detail"))
            elif section == "competences":
                add(section, where, item.get("titre"), *item.get("elements", ()))
            elif section == "langues":
                add(section, where, item.get("nom"), item.get("niveau"))
            elif section == "certifications":
                add(section, where, item.get("titre"), item.get("organisme"), item.get("date"))
            elif section == "complements":
                add(section, where, item.get("titre"), item.get("texte"))
            for name in SUB_NAMES:
                if name in item and isinstance(item[name], Sequence) and not isinstance(item[name], str):
                    add(section, f"{where} › {name}", *item[name])
            for link in item.get("liens", ()) if isinstance(item.get("liens"), Sequence) else ():
                add(section, f"{where} › lien", link.get("label") or link.get("url", ""))
    return want, unprinted


class _Visible(HTMLParser):
    """The text a reader sees: no style, script or title."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("style", "script", "title"):
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("style", "script", "title") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_text(html: str) -> str:
    reader = _Visible()
    reader.feed(html)
    return " ".join(reader.parts)


def check(context: Mapping[str, Any], rendered_text: str) -> Check:
    """Which of the selected texts `rendered_text` (HTML visible text, PDF text or Word text) does not contain."""
    want, unprinted = expected(context)
    haystack = normalise(rendered_text)
    missing = tuple(item for item in want if normalise(item.text) not in haystack)
    return Check(len(want), missing, tuple(unprinted))


def word_count(text: str) -> int:
    """Words of a document text (a bullet or a separator alone does not count)."""
    return sum(1 for word in text.split() if re.search(r"\w", word))
