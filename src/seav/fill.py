"""How much of its sheets a printed CV takes (ADR 0021): pages, words, occupancy of each page and column, room left.

Qt-free. It reads the geometry of the text of the printed PDF (the real layout, after the page breaks), not an estimate
from characters: `pypdf` gives the position of every piece of text, and `checks.Measurement` (what the print page
reported before printing) tells where the side column starts. The figures are informative only: nothing here blocks an
export, a deliberate several-page CV is never refused because it is « full ».
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import checks

SHEET_MM, SHEET_WIDTH_MM = 297.0, 210.0
FOOT_MM = 9.0  # the foot of the graphic sheet (`footer` of visuel.css): not room for content
DESCENT_MM = 1.0  # the text sits on its baseline: this much below it still belongs to the line
PT_MM = 25.4 / 72
SPACIOUS, BALANCED, TIGHT, OVER = "spacieux", "equilibre", "juste", "depasse"  # blue, green, orange, red
LEVEL_NAMES = {
    SPACIOUS: "beaucoup de place",
    BALANCED: "bien rempli",
    TIGHT: "presque plein",
    OVER: "dépasse le nombre de pages",
}
LEVEL_COLOURS = {SPACIOUS: "bleu", BALANCED: "vert", TIGHT: "orange", OVER: "rouge"}
SPACIOUS_BELOW, TIGHT_FROM = 0.70, 0.97  # of the last page; `checks.DENSE` is the same 0.97
EMPTY_LAST_PAGE = 0.12  # a last page that holds less than this is « almost empty »
UNBALANCED = 0.35  # the side column is this much emptier than the main one (share of the page)


@dataclass(frozen=True)
class Fill:
    layout: str  # checks.GRAPHIQUE | checks.ATS
    pages: int
    max_pages: int
    words: int
    page_ratios: tuple[float, ...]  # for each page, the share of its usable height that holds text (0 to 1)
    ratio: float  # the last page's share: the figure the CV is told by
    remaining_mm: float  # free height under the last page's text
    columns: tuple[tuple[str, float], ...]  # graphic, last page: (column, share) for the main and the side column
    level: str  # SPACIOUS | BALANCED | TIGHT | OVER
    notes: tuple[str, ...] = ()
    sections: int = 0
    items: int = 0
    page_columns: tuple[tuple[tuple[str, float], ...], ...] = ()  # graphic: the shares of each page's two columns
    weighted: float | None = None  # the area taken, columns weighted by their width (all pages; None: one column)
    max_gap_mm: float = 0.0  # the widest empty band between two lines of text of a column
    line_pitch_mm: float = 0.0  # the usual distance between two lines (the median): what a gap is told against

    @property
    def over_pages(self) -> int:
        return max(0, self.pages - self.max_pages)

    @property
    def percent(self) -> int:
        return round(self.ratio * 100)

    @property
    def column_gap(self) -> float:
        """How far apart the two columns of the fullest page are, as a share of the page (0 for one column)."""
        return max(
            (abs(dict(page)["main"] - dict(page)["aside"]) for page in self.page_columns if len(page) > 1), default=0.0
        )

    @property
    def gap_ratio(self) -> float:
        """The widest gap in lines of text (about 1.6 for the page as drawn, over 2.2 the spaces are excessive)."""
        return round(self.max_gap_mm / self.line_pitch_mm, 2) if self.line_pitch_mm else 0.0

    def headline(self) -> str:
        """« 1 page · 684 mots · 87 % occupés » (several pages: the share is the last page's)."""
        page = f"{self.pages} page{'s' if self.pages > 1 else ''}"
        share = f"{self.percent} % occupés" if self.pages == 1 else f"dernière page {self.percent} % occupée"
        return f"{page} · {self.words} mots · {share}"

    def detail(self) -> str:
        lines = [
            self.headline(),
            f"Espace restant estimé : {self.remaining_mm:.0f} mm",
            LEVEL_NAMES[self.level].capitalize(),
        ]
        if len(self.page_ratios) > 1:
            lines.append("Pages : " + " · ".join(f"{round(r * 100)} %" for r in self.page_ratios))
        names = {"main": "colonne principale", "aside": "colonne latérale"}
        if len(self.columns) > 1:
            lines.append(" · ".join(f"{names[c]} {round(r * 100)} %" for c, r in self.columns))
        if self.sections:
            lines.append(f"{self.sections} rubriques, {self.items} éléments sélectionnés")
        lines.extend(self.notes)
        return "\n".join(lines)

    def as_dict(self) -> dict[str, Any]:
        """The compact form the API answers with."""
        out: dict[str, Any] = {
            "pages": self.pages,
            "max_pages": self.max_pages,
            "words": self.words,
            "fill_pct": self.percent,
            "remaining_mm": round(self.remaining_mm),
            "level": self.level,
        }
        if len(self.page_ratios) > 1:
            out["page_pct"] = [round(r * 100) for r in self.page_ratios]
        if len(self.columns) > 1:
            out["columns_pct"] = {c: round(r * 100) for c, r in self.columns}
            out["columns_gap_pct"] = round(self.column_gap * 100)
        if self.weighted is not None:
            out["weighted_pct"] = round(self.weighted * 100)
        if self.line_pitch_mm:
            out["gap_ratio"] = self.gap_ratio
        if self.over_pages:
            out["over_pages"] = self.over_pages
        if self.notes:
            out["notes"] = list(self.notes)
        if self.sections:
            out["sections"], out["items"] = self.sections, self.items
        return out


def pieces(pdf: Path | str) -> list[list[tuple[float, float, str]]]:
    """For each page of the PDF, its pieces of text as (x, y, text) in mm, y counted down from the top of the sheet
    (the baseline of the text)."""
    from pypdf import PdfReader

    pages = []
    for page in PdfReader(Path(pdf)).pages:
        height = float(page.mediabox.height)
        found: list[tuple[float, float, str]] = []

        def visit(text: str, cm: Any, tm: Any, _font: Any, _size: Any, found=found, height=height) -> None:
            if text.strip():
                x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
                y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
                found.append((x * PT_MM, (height - y) * PT_MM, text))

        page.extract_text(visitor_text=visit)
        pages.append(found)
    return pages


def _split(measure: checks.Measurement | None) -> tuple[float, bool] | None:
    """(x in mm where the side column starts, side column on the right) for a two-column graphic page."""
    if measure is None or measure.layout != checks.GRAPHIQUE:
        return None
    main = [b for b in measure.boxes if b.kind == "section" and b.column == "main"]
    side = [b for b in measure.boxes if b.kind == "section" and b.column == "aside"]
    if not main or not side:
        return None
    left_main, left_side = min(b.left for b in main), min(b.left for b in side)
    return (left_side - 0.5, True) if left_side > left_main else (left_main - 0.5, False)


def _widths(measure: checks.Measurement | None) -> dict[str, float]:
    """The width (mm) of the main and the side column of a two-column graphic page, from the printed sections."""
    found: dict[str, float] = {}
    if measure is None or measure.layout != checks.GRAPHIQUE:
        return found
    for column in ("main", "aside"):
        boxes = [b for b in measure.boxes if b.kind == "section" and b.column == column]
        if boxes:
            found[column] = max(b.right for b in boxes) - min(b.left for b in boxes)
    return found if len(found) == 2 else {}


def _gaps(lines: Mapping[tuple[int, str], list[float]]) -> tuple[float, float]:
    """(widest gap, usual distance) between the lines of each column of each page, in mm."""
    steps = []
    for ys in lines.values():
        rows = sorted({round(y, 1) for y in ys})
        steps += [b - a for a, b in zip(rows, rows[1:], strict=False) if b - a >= 1.0]  # under 1 mm: the same line
    if not steps:
        return 0.0, 0.0
    ordered = sorted(steps)
    return max(steps), ordered[len(ordered) // 2]


def _ratio(bottom: float | None, top: float, limit: float) -> float:
    if bottom is None or limit <= top:
        return 0.0
    return max(0.0, min(1.5, (bottom - top) / (limit - top)))


def of_pdf(
    pdf: Path | str,
    layout: str,
    max_pages: int = 1,
    measure: checks.Measurement | None = None,
    context: Mapping[str, Any] | None = None,
) -> Fill | None:
    """The fill of a printed CV (None when the PDF cannot be read or holds no text). `measure` is what the print page
    reported (side column, header, margins); `context` (`model.resolve_composed`) only gives the counts."""
    try:
        pages = pieces(pdf)
    except Exception:  # noqa: BLE001 - a damaged PDF: the caller reports it, the meter just stays blank
        return None
    if not any(pages):  # no page, or pages with no text
        return None
    graphic = layout == checks.GRAPHIQUE
    margin_top, _r, margin_bottom, _l = measure.margins if measure is not None else (0.0, 0.0, 0.0, 0.0)
    limit = SHEET_MM - (FOOT_MM if graphic else margin_bottom)
    split = _split(measure)
    header = measure.column_top if graphic and measure is not None and measure.column_top else 0.0
    ratios, words = [], 0
    page_columns: list[tuple[tuple[str, float], ...]] = []
    lines: dict[tuple[int, str], list[float]] = {}
    last_columns: dict[str, float | None] = {"main": None, "aside": None}
    last_bottom: float | None = None
    for number, found in enumerate(pages):
        body = [(x, y, t) for x, y, t in found if y < limit + 1 and (number > 0 or y > header or not graphic)]
        words += sum(len(t.split()) for _x, _y, t in body)
        top = (header if number == 0 else 0.0) if graphic else margin_top
        bottoms: dict[str, float | None] = {"main": None, "aside": None}
        for x, y, _t in body:
            column = "aside" if split and ((x >= split[0]) == split[1]) else "main"
            bottoms[column] = max(bottoms[column] or 0.0, y + DESCENT_MM)
            lines.setdefault((number, column), []).append(y)
        deepest = max((b for b in bottoms.values() if b is not None), default=None)
        ratios.append(_ratio(deepest, top, limit))
        if split:
            page_columns.append(tuple((c, _ratio(b, top, limit)) for c, b in bottoms.items()))
        last_columns, last_bottom = bottoms, deepest
    last_top = (header if len(pages) == 1 else 0.0) if graphic else margin_top
    ratio = ratios[-1]
    remaining = max(0.0, limit - (last_bottom if last_bottom is not None else last_top))
    columns = tuple((c, _ratio(b, last_top, limit)) for c, b in last_columns.items()) if split else ()
    notes: list[str] = []
    if len(pages) > max_pages:
        level = OVER
        notes.append(
            f"{len(pages)} pages alors que {max_pages} {'est demandée' if max_pages == 1 else 'sont permises'}."
        )
    elif ratio >= TIGHT_FROM:
        level = TIGHT
        notes.append("La dernière page est presque pleine : un ajout peut ouvrir une page de plus.")
    elif ratio < SPACIOUS_BELOW:
        level = SPACIOUS
    else:
        level = BALANCED
    if len(pages) > 1 and ratio < EMPTY_LAST_PAGE:
        notes.append(
            f"La page {len(pages)} est presque vide ({round(ratio * 100)} %) : resserrez la mise en page ou ajoutez du contenu."
        )
    if len(columns) > 1:
        main, side = dict(columns)["main"], dict(columns)["aside"]
        low, high = sorted((main, side))
        if high >= 0.6 and high - low > UNBALANCED:
            emptier = "latérale" if side < main else "principale"
            notes.append(
                f"Colonnes déséquilibrées : la colonne {emptier} est remplie à {round(low * 100)} % "
                f"contre {round(high * 100)} % pour l’autre."
            )
    sections = items = 0
    if context is not None:
        sections = len(context.get("sections", ()))
        items = sum(
            len(context.get(key) or ())
            for key in (
                "experiences",
                "projets",
                "formations",
                "competences",
                "langues",
                "certifications",
                "centres_interet",
                "competences_transversales",
                "complements",
            )
        )
    widths = _widths(measure) if split else {}
    weighted = None
    if widths and len(page_columns) == len(pages):  # the area taken: each column counts for its width
        taken = sum(dict(page)[c] * widths[c] for page in page_columns for c in widths)
        weighted = taken / (len(pages) * sum(widths.values()))
    widest, pitch = _gaps(lines)
    return Fill(
        layout=layout,
        pages=len(pages),
        max_pages=max_pages,
        words=words,
        page_ratios=tuple(round(r, 3) for r in ratios),
        ratio=round(ratio, 3),
        remaining_mm=round(remaining, 1),
        columns=tuple((c, round(r, 3)) for c, r in columns),
        level=level,
        notes=tuple(notes),
        sections=sections,
        items=items,
        page_columns=tuple(tuple((c, round(r, 3)) for c, r in page) for page in page_columns),
        weighted=None if weighted is None else round(weighted, 3),
        max_gap_mm=round(widest, 1),
        line_pitch_mm=round(pitch, 2),
    )
