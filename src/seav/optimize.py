"""« Optimiser la mise en page » (ADR 0021): find the airiest density at which a CV holds the pages it is meant to hold.

Only the layout moves (the `densite` of the CV's appearance, see `density.py`); no selection, no text. The search works
on real prints: each step renders the CV to PDF on a `PdfRenderer`, reads how many pages it takes (`fill.of_pdf`) and
bisects the ladder of rungs (-6 tight … +6 airy). It is deterministic (same CV, same answer), asynchronous (the window
stays alive: `progress` and `done` signals) and needs about fifteen prints. Asked for both formats, it searches
the graphic one first, then the ATS one on its own rung (`densite.niveau_ats`, ADR 0023): the ATS text is bigger, and one
shared rung would stop the graphic format where the ATS page is full.
"""

from __future__ import annotations

import copy
import tempfile
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from . import appearance_model, checks, density, engine, fill, model, typography
from .pdf_engine import MESSAGE_CLIPPED, MESSAGE_HEADER, MESSAGE_OVERFLOW, PdfRenderer

REFUSALS = (MESSAGE_OVERFLOW, MESSAGE_CLIPPED, MESSAGE_HEADER)
LAYOUT_OF = {checks.GRAPHIQUE: "visuel", checks.ATS: "ats"}
UNREAD = 99  # the pages of a print that could not be read
FLOW_PAGES = 4  # printed with this page limit: a graphic CV that overflows runs on instead of being refused
EXPAND_ONLY = ("lisibilite", "espace")  # never tighten what the CV has
BALANCE_FROM, BALANCE_GAIN = 0.06, 0.02  # columns this much apart are balanced; it is kept when the fuller one drops
CURRENT_PAGES = ("libre", "lisibilite", "espace")  # the goal is the page count the CV has now


@dataclass
class Reading:
    rung: float | None  # None: the CV as it is
    rows: dict[str, dict[str, Any]] = field(default_factory=dict)  # format -> {ok, message, fill, measure}

    @property
    def ok(self) -> bool:
        return bool(self.rows) and all(row["ok"] and row["fill"] is not None for row in self.rows.values())

    @property
    def pages(self) -> int:
        return max((row["fill"].pages for row in self.rows.values() if row["fill"] is not None), default=UNREAD)


def theme_text() -> str:
    """The workspace's theme (the base text size of each format lives there), or nothing when it cannot be read."""
    try:
        return (engine.ROOT / "styles/theme.css").read_text(encoding="utf-8")
    except OSError:
        return ""


def readable_ceiling(
    cv: Mapping[str, Any],
    formats: Sequence[str],
    ladder: str | None = None,
    theme: str = "",
    max_pt: float | None = None,
) -> float:
    """The highest rung (by eighths) at which the running text is still no bigger than `max_pt` (default
    `density.IDEAL_TEXT_PT`) in every format: the optimiser never enlarges the text beyond it (a CV that stays emptier is
    told what the library could add)."""
    limit = max_pt or density.IDEAL_TEXT_PT
    scale = {fmt: checks.text_scale(cv, fmt, theme, with_density=False) for fmt in formats}
    top = 0.0
    for step in range(1, density.RUNG_MAX * density.FINE + 1):
        values = density.at_rung(step / density.FINE, ladder)
        if any(density.text_pt(typography.base_pt(fmt), scale[fmt], values) > limit for fmt in formats):
            break
        top = step / density.FINE
    return top


def text_hold_floor(ladder: str | None = None) -> int:
    """The tightest rung at which the text keeps the size the CV has: `auto` tightens the spaces before it gives a page
    more, but never the characters (a CV is not squeezed onto fewer pages with smaller text)."""
    return next((rung for rung in range(density.RUNG_MIN, 1) if density.at_rung(rung, ladder)["texte"] >= 100), 0)


def readable_floor(
    cv: Mapping[str, Any],
    formats: Sequence[str],
    theme: str = "",
    ladder: str | None = None,
    min_pt: float | None = None,
) -> int:
    """The tightest rung that keeps the running text at a readable size in every format (the text moves last): the
    size the CV has without density, or `checks.SMALL_PT`'s first limit when that is lower (`min_pt`: the size asked
    for instead). `ladder`: the steps the search goes by (« lisibilite » shrinks the text sooner than the others)."""
    scale = {fmt: checks.text_scale(cv, fmt, theme, with_density=False) for fmt in formats}
    for rung in range(density.RUNG_MIN, 1):
        values = density.at_rung(rung, ladder)
        if all(
            density.text_pt(typography.base_pt(fmt), scale[fmt], values)
            >= (min_pt or min(checks.SMALL_PT[fmt][0], typography.base_pt(fmt) * scale[fmt]))
            for fmt in formats
        ):
            return rung
    return 0


class LayoutSearch(QObject):
    """Searches the density of one CV; `done` carries a `density.Outcome`. Call `start()` once."""

    progress = Signal(str)
    baseline = Signal(
        object
    )  # {format: fill.Fill} of the CV as it is, as soon as it is measured (before the search ends)
    done = Signal(object)

    def __init__(
        self,
        cv_id: str,
        profile: Mapping[str, Any],
        cv: Mapping[str, Any],
        goal: str,
        formats: Sequence[str],
        parent: QObject | None = None,
        target: float | None = None,
        classic: bool = False,
        min_pt: float | None = None,
        max_pt: float | None = None,
    ) -> None:
        super().__init__(parent)
        if min_pt and max_pt and min_pt >= max_pt:
            raise ValueError("La taille minimale du texte doit être inférieure à la taille maximale.")
        self._min_pt, self._max_pt = min_pt, max_pt  # the text size the search may go down to / up to (None: automatic)
        if goal not in density.GOALS:
            raise ValueError(f"Objectif inconnu : {goal}.")
        self.cv_id, self.goal = cv_id, goal
        # the typographic ladder (the text grows first, the gaps stop at 150 %); `classic`: the spaces first, as before
        self.ladder = goal if classic else density.TYPO
        self.profile = model.normalise_profile(profile)
        self.cv = model.normalise_cv(dict(cv))
        asked = [fmt for fmt in formats if fmt in LAYOUT_OF]
        # both formats: one search each (the graphic one first), the ATS format with a rung of its own
        self._stages = [[checks.GRAPHIQUE], [checks.ATS]] if {checks.GRAPHIQUE, checks.ATS} <= set(asked) else [asked]
        self._graphic: density.Outcome | None = None  # the graphic format's result while the ATS one is searched
        self.formats: list[str] = []
        stored = (self.cv.get("apparence") or {}).get("densite")
        wanted = density.target_of(stored) if target is None else round(target)
        self.cible = max(density.TARGET_MIN, min(density.TARGET_MAX, wanted))  # the fill aimed at, % of the last page
        self.max_ratio = min(fill.TIGHT_FROM, (self.cible + density.TARGET_BAND) / 100)  # over it a page is « full »
        self._column: float | None = None  # the main column (mm) when balancing the two columns paid off
        self.renders = 0
        self.renderer = PdfRenderer(self)
        self.renderer.finished.connect(self._on_printed)
        self.renderer.measured.connect(lambda html, measure: self._measures.__setitem__(Path(str(html)).stem, measure))
        self._folder = tempfile.TemporaryDirectory(prefix="seav-optimise-")
        self._measures: dict[str, Any] = {}
        self._jobs: deque[tuple[str, Path]] = deque()
        self._reading: Reading | None = None
        self._after: Any = None  # what to do with the reading when the prints are done
        self.cache: dict[float | None, Reading] = {}
        self.target = 1  # the page limit asked for
        self._own_limit = max(1, int(self.cv.get("max_pages") or 1))  # what the CV as it is is judged against
        self.limit = (
            1  # the pages the search keeps the CV within (fewer than `target` when the CV is shorter than that)
        )
        self._finished = False
        self._low: float = density.RUNG_MIN
        self._theme = theme_text()  # what the text size of a CV that has none of its own is read from
        self._top: float = 0
        self._high: float = 0  # the lowest rung known not to fit (above the ceiling: unknown)
        self._best: float | None = None
        self._tolerated = False  # the CV as it is stays on its sheet even above the fill aimed at
        self._pages_max = max(self._own_limit, 2) if goal == "auto" else 0  # `auto` may add a page, up to this many
        self._begin()

    def _begin(self) -> None:
        """Start the search of the next group of formats (everything that depends on them is set again)."""
        self.formats = self._stages.pop(0)
        self.cache = {}
        self._low, self._best, self._tolerated = density.RUNG_MIN, None, False
        self._top = readable_ceiling(self.cv, self.formats, self.ladder, self._theme, self._max_pt)
        self._high = self._top + 1 / density.FINE

    # -- the prints
    def _evaluate(self, rung: float | None, then: Any) -> None:
        if rung in self.cache:
            then(self.cache[rung])
            return
        cv = copy.deepcopy(self.cv)
        block = copy.deepcopy(cv.get("apparence") or {})
        if rung is not None:
            block["densite"] = self._density(rung)
        cv["apparence"] = block
        cv["max_pages"] = max(int(cv.get("max_pages") or 1), FLOW_PAGES)
        self.progress.emit(
            f"Mesure {self.renders + 1} : {'mise en page actuelle' if rung is None else f'densité {rung:+g}'}…"
        )
        self._reading, self._after = Reading(rung), then
        self._measures.clear()
        documents = {"profil": self.profile, "cv": model.normalise_cv(cv)}
        base = Path(self._folder.name)
        try:
            for fmt in self.formats:
                html = base / f"r{'x' if rung is None else round(rung * density.FINE)}-{fmt}.html"
                html.write_text(engine.render_html(self.cv_id, documents, layout=LAYOUT_OF[fmt]), encoding="utf-8")
                self._jobs.append((fmt, html))
        except (ValueError, model.ModelError, OSError) as error:
            self._finish(density.Outcome(self.goal, False, None, self.target, {}, {}, str(error)))
            return
        self.renders += 1
        for _fmt, html in list(self._jobs):
            self.renderer.render(html, html.with_suffix(".pdf"))

    def _density(self, rung: float) -> dict[str, Any]:
        """The density block of a print at `rung`: the ATS search moves only the ATS rung (the graphic one is settled)."""
        if self._graphic is not None:
            return density.automatic(self.ladder, self._graphic.rung or 0, self._graphic.column, ats_rung=rung)
        return density.automatic(self.ladder, rung, self._column)

    def _on_printed(self, success: bool, payload: Any) -> None:
        if self._finished or not self._jobs or self._reading is None:  # a job exists only while a reading is under way
            return
        fmt, html = self._jobs.popleft()
        measure = self._measures.get(html.stem)
        limit = self._own_limit if self._reading.rung is None else self.target  # « avant » is the CV's own page limit
        read = (
            fill.of_pdf(payload, checks.GRAPHIQUE if fmt == checks.GRAPHIQUE else checks.ATS, limit, measure)
            if success
            else None
        )
        self._reading.rows[fmt] = {
            "ok": success,
            "refused": not success and str(payload).startswith(REFUSALS),  # the sheet refuses it: it does not fit
            "message": "" if success else str(payload),
            "fill": read,
            "measure": measure,
        }
        html.with_suffix(".pdf").unlink(missing_ok=True)
        if self._jobs:
            return
        reading, then = self._reading, self._after
        self.cache[reading.rung] = reading
        hard = [r for r in reading.rows.values() if not r["ok"] and not r["refused"]]
        if hard or (not reading.ok and reading.rung is None):  # the engine failed, or the CV as it is cannot be printed
            row = next((r for r in reading.rows.values() if not r["ok"]), None)
            self._finish(
                density.Outcome(
                    self.goal,
                    False,
                    None,
                    self.target,
                    self._summary(self.cache.get(None)),
                    {},
                    row["message"] if row else "Le moteur PDF n’a pas répondu.",
                    renders=self.renders,
                )
            )
            return
        then(reading)

    @staticmethod
    def _summary(reading: Reading | None) -> dict[str, dict[str, Any]]:
        return (
            {fmt: row["fill"].as_dict() for fmt, row in reading.rows.items() if row["fill"] is not None}
            if reading
            else {}
        )

    # -- the search
    def start(self) -> None:
        self._evaluate(None, self._baseline)

    def _baseline(self, reading: Reading) -> None:
        self.baseline.emit({fmt: row["fill"] for fmt, row in reading.rows.items() if row["fill"] is not None})
        wanted = density.GOAL_PAGES.get(self.goal) or (1 if self.goal == "auto" else None)
        self.target = self.limit = wanted or min(
            max(1, reading.pages), self._own_limit
        )  # never more than the CV allows
        self._low = (
            0
            if self.goal in EXPAND_ONLY
            else readable_floor(self.cv, self.formats, self._theme, self.ladder, self._min_pt)
        )
        if self.goal == "auto":
            self._low = max(self._low, text_hold_floor(self.ladder))
        if all(row["fill"] is not None and row["fill"].words == 0 for row in reading.rows.values()):
            self._finish(
                density.Outcome(
                    self.goal,
                    False,
                    None,
                    self.target,
                    self._summary(reading),
                    {},
                    "Le CV est vide : il n’y a rien à mettre en page. Ajoutez des éléments dans Mes CV.",
                    ("Choisir ce que ce CV affiche (seav_document select), puis optimiser.",),
                    self.renders,
                    ladder=self.ladder,
                    cible=self.cible,
                )
            )
            return
        width = self._balanced_width(reading)
        if width is None:
            # first the rung 0 (the page as drawn): it tells on which side of the answer the search starts
            self._evaluate(0, self._first)
        else:
            self._column = width
            self._evaluate(0, lambda probe: self._balanced(probe, reading))

    # -- the two columns
    def _balanced_width(self, reading: Reading) -> float | None:
        """The main column (mm) that would give both columns the same height on a one-page graphic CV whose columns are
        unequal (their text is the same, so their heights follow 1 / width); None when there is nothing to balance."""
        row = reading.rows.get(checks.GRAPHIQUE)
        measured = row["fill"] if row else None
        stored = (self.cv.get("apparence") or {}).get("densite")
        if measured is None or measured.pages != 1 or len(measured.columns) < 2 or not density.is_default(stored):
            return None
        main, aside = dict(measured.columns)["main"], dict(measured.columns)["aside"]
        if abs(main - aside) < BALANCE_FROM or min(main, aside) < 0.05:
            return None
        look = appearance_model.effective(self.cv.get("apparence"))
        if look["colonnes"] == 1:
            return None
        width = look["densite"]["col_principale"] or appearance_model.GRID[look["disposition"]["largeur"]][0]
        wanted = 210 * main * width / (main * width + aside * (210 - width))
        wanted = float(round(max(density.COLUMN_MM[0], min(density.COLUMN_MM[1], wanted))))
        return None if abs(wanted - width) < 2 else wanted

    @staticmethod
    def _peak(reading: Reading) -> float:
        row = reading.rows.get(checks.GRAPHIQUE)
        return row["fill"].ratio if row and row["fill"] is not None else 1.0

    def _balanced(self, probe: Reading, before: Reading) -> None:
        """Keep the balanced columns when the fuller one really got shorter; else go on without touching them."""
        if probe.ok and self._peak(probe) <= self._peak(before) - BALANCE_GAIN:
            self._first(probe)
            return
        self._column = None
        self.cache.pop(0, None)
        self._evaluate(0, self._first)

    def _row_fits(self, row: Mapping[str, Any], ratio: float) -> bool:
        read = row["fill"]
        return bool(
            row["ok"]
            and read is not None
            and read.pages <= self.limit
            and (read.pages < self.limit or read.ratio <= ratio)
        )

    def _fits(self, reading: Reading, ratio: float | None = None) -> bool:
        """The CV holds the pages wanted, and its last allowed page keeps a margin (another computer's fonts can differ):
        at most the fill aimed at (+ its band), or `ratio`."""
        ratio = self.max_ratio if ratio is None else ratio
        return reading.ok and all(self._row_fits(row, ratio) for row in reading.rows.values())

    def _gap(self, reading: Reading) -> float:
        """How far the fullest last page is from the fill aimed at."""
        ratios = [row["fill"].ratio for row in reading.rows.values() if row["fill"].pages == self.limit]
        return abs(max(ratios) - self.cible / 100) if ratios else 1.0

    def _nearest(self, rung: float) -> float:
        """`rung`, the highest one under the ceiling of the fill aimed at, or the one above it when that still holds a few
        points over the aim (never past the sheet) and is nearer to it: a step of the ladder can be several points."""
        above = self.cache.get(rung + 1 / density.FINE)
        limit = min(fill.TIGHT_FROM, (self.cible + density.TARGET_OVER) / 100)
        if above is not None and self._fits(above, limit) and self._gap(above) < self._gap(self.cache[rung]):
            return rung + 1 / density.FINE
        return rung

    def _first(self, reading: Reading) -> None:
        if self.goal in density.GOAL_PAGES and reading.ok and reading.pages < self.target:
            # shorter than allowed: the page as drawn is accepted, and the search only airs it out without adding a page
            self.limit, self._best, self._low = reading.pages, 0, 0
            self._bisect()
        elif self._fits(reading):
            self._best = 0
            self._low = 0
            self._bisect()
        elif self._low < 0:
            self._tolerated = self.goal not in EXPAND_ONLY and self._fits(reading, fill.TIGHT_FROM)
            self._evaluate(self._low, self._floor)
        elif self.goal not in EXPAND_ONLY and self._fits(reading, fill.TIGHT_FROM):
            self._best = 0  # over the fill aimed at but on the sheet, and nothing tighter is allowed: as it is
            self._conclude()
        else:
            self._give_up()

    def _floor(self, reading: Reading) -> None:
        if self._fits(reading):
            self._best, self._high = self._low, 0
            self._bisect()
        elif self._tolerated:
            self._best = (
                0  # even the tightest layout that reads well stays over the fill aimed at: not worth it, as drawn
            )
            self._conclude()
        else:
            self._give_up()

    def _bisect(self) -> None:
        low = self._best if self._best is not None else self._low
        first, last = round(low * density.FINE), round(self._high * density.FINE)
        if last - first <= 1:
            self._conclude()
            return
        middle = (first + last) // 2 / density.FINE
        self._evaluate(middle, self._probed(middle))

    def _probed(self, rung: float) -> Any:
        def after(reading: Reading) -> None:
            if self._fits(reading):
                self._best = rung
            else:
                self._high = rung
            self._bisect()

        return after

    def _conclude(self) -> None:
        rung = self._best if self._best is None else self._nearest(self._best)
        reading = self.cache[rung]
        before = self._summary(self.cache.get(None))
        after = self._summary(reading)
        names = {1: "une page", 2: "deux pages"}
        what = names.get(self.target, f"{self.target} pages")
        how = "la mise en page d’origine" if rung == 0 else f"la densité {rung:+g}"
        if self.limit < self.target:
            what = f"{what} (il n’en utilise que {self.limit})"
        message = (
            f"{self._subject()} tient sur {what} avec {how}."
            + self._text_note(rung or 0)
            + self._fill_note(after, rung or 0)
        )
        self._finish(
            density.Outcome(
                self.goal,
                True,
                rung,
                self.target,
                before,
                after,
                message,
                renders=self.renders,
                ladder=self.ladder,
                column=self._column,
                cible=self.cible,
                formats=tuple(self.formats),
            )
        )

    @property
    def _staged(self) -> bool:
        return self._graphic is not None or bool(self._stages)

    def _subject(self) -> str:
        """« Le CV », or « Le CV ATS » when each format is searched on its own."""
        return f"Le {checks.FORMAT_NAMES[self.formats[0]]}" if self._staged else "Le CV"

    def _stopped_by(self, rung: float) -> str:
        """Why the search stopped at `rung` rather than one eighth higher: the text size ceiling, the header (the sheet
        refuses it), or a block that would move to the next page."""
        if rung >= self._top:
            return (
                f" Le texte ne grossit pas au-delà de {density.IDEAL_TEXT_PT:g} pt : pour remplir davantage, ajoutez des "
                "éléments de la bibliothèque (document.unused, ou les suggestions)."
            )
        above = self.cache.get(rung + 1 / density.FINE)
        if above is None:
            return ""
        refused = [row["message"] for row in above.rows.values() if row["refused"]]
        if any(message.startswith(MESSAGE_HEADER) for message in refused):
            return " L’en-tête ne supporte pas un texte plus grand sans être coupé : ajoutez des éléments de la bibliothèque pour remplir davantage."
        binding = [fmt for fmt, row in above.rows.items() if not self._row_fits(row, self.max_ratio)]
        if len(self.formats) > 1 and binding:
            names = " et ".join(checks.FORMAT_NAMES[fmt] for fmt in binding)
            return f" Au cran suivant {names} ne tient plus : le format le plus contraignant décide (les deux partagent la même densité)."
        return " Au cran suivant un bloc passerait à la page suivante : la mise en page s’arrête là. Ajouter des éléments de la bibliothèque remplirait davantage."

    def _fill_note(self, after: Mapping[str, Mapping[str, Any]], rung: float) -> str:
        """The fill reached against the one aimed at, and why it stayed under when it did."""
        got = {fmt: row["fill_pct"] for fmt, row in after.items()}
        if not got:
            return ""
        said = ", ".join(f"{checks.FORMAT_NAMES[fmt]} {pct} %" for fmt, pct in got.items())
        note = f" Remplissage : {said} (visé : {self.cible} %)."
        if max(got.values()) > self.cible + density.TARGET_BAND + 1:
            note += " Resserrer encore la mise en page n’y suffirait pas sans nuire à la lisibilité : seul un contenu plus court le ferait."
        elif min(got.values()) < self.cible - density.TARGET_BAND - 4:
            note += self._stopped_by(rung)
        return note

    def _text_note(self, rung: float) -> str:
        """The text size when it moved: said when it had to shrink to fit (the limit of readability), and when it grew."""
        values = density.at_rung(rung, self.ladder)
        moved = []
        for fmt in self.formats:
            scale = checks.text_scale(self.cv, fmt, self._theme, with_density=False)
            was = typography.base_pt(fmt) * scale
            now = density.text_pt(typography.base_pt(fmt), scale, values)
            if values["texte"] != 100:
                moved.append(f"{checks.FORMAT_NAMES[fmt]} : {now:.1f} pt au lieu de {was:.1f} pt".replace(".", ","))
        if not moved:
            return ""
        if values["texte"] < 100:
            return f" Le texte a dû être réduit ({' ; '.join(moved)}) : c’est la limite de lisibilité de SeaV."
        return f" Le texte grossit ({' ; '.join(moved)})."

    def _give_up(self) -> None:
        if self.goal == "auto" and self.target < self._pages_max:  # one page more, then the same search again
            self.target += 1
            self.limit, self._best = self.target, None
            self._high = self._top + 1 / density.FINE
            self._evaluate(0, self._first)
            return
        reading = self.cache.get(self._low if self._low in self.cache else 0) or self.cache[None]
        names = {1: "une page", 2: "deux pages"}
        what = names.get(self.target, f"{self.target} pages")
        suggestions = []
        if self.goal in EXPAND_ONLY:
            message = "Rien à améliorer sans resserrer la mise en page : le CV remplit déjà ses pages."
        else:
            seen = f" ({reading.pages} pages)" if reading.pages < UNREAD else ""
            subject = self._subject() if self._staged else "Le contenu"
            message = (
                f"{subject} ne tient pas sur {what}, même avec la mise en page la plus serrée qui reste lisible{seen}."
            )
            suggestions.append(f"Autoriser {self.target + 1} pages.")
            long = self._longest(reading)
            if long:
                suggestions.append(f"Raccourcir ou retirer des éléments longs : {long}.")
            if self.formats != [checks.ATS]:
                suggestions.append(
                    "Utiliser l’autre format (le CV ATS tient plus de texte par page) ou retirer une rubrique."
                )
            else:
                suggestions.append("Retirer une rubrique ou des éléments de ce CV.")
        self._finish(
            density.Outcome(
                self.goal,
                False,
                None,
                self.target,
                self._summary(self.cache.get(None)),
                self._summary(reading),
                message,
                tuple(suggestions),
                self.renders,
                ladder=self.ladder,
                cible=self.cible,
            )
        )

    @staticmethod
    def _longest(reading: Reading) -> str:
        boxes = []
        for row in reading.rows.values():
            measure = row.get("measure")
            if measure is not None:
                boxes += [b for b in measure.boxes if b.kind == "entry" and b.title]
        boxes.sort(key=lambda b: b.bottom - b.top, reverse=True)
        return ", ".join(f"« {' '.join(b.title.split())[:40]} » ({b.bottom - b.top:.0f} mm)" for b in boxes[:3])

    def _merged(self, first: density.Outcome, last: density.Outcome) -> density.Outcome:
        """The graphic format's result and the ATS one as one: each keeps its own rung."""
        found = last.ok
        return density.Outcome(
            self.goal,
            found,
            first.rung if found else None,
            max(first.pages_wanted, last.pages_wanted),
            {**first.before, **last.before},
            {**first.after, **last.after},
            f"{first.message} {last.message}" if found else last.message,
            last.suggestions,
            last.renders,
            ladder=first.ladder,
            column=first.column,
            cible=first.cible,
            rung_ats=last.rung if found else None,
            formats=first.formats + last.formats,
        )

    def _finish(self, outcome: density.Outcome) -> None:
        if self._finished:
            return
        if outcome.ok and self._stages:  # the graphic format is settled: the ATS one is searched next
            self._graphic = outcome
            self._begin()
            self.start()
            return
        if self._graphic is not None:
            outcome = self._merged(self._graphic, outcome)
        self._finished = True
        self.renderer.close()
        self._jobs.clear()
        try:
            self._folder.cleanup()
        except OSError:
            pass
        self.done.emit(outcome)

    def cancel(self) -> None:
        self._finish(
            density.Outcome(self.goal, False, None, self.target, {}, {}, "Optimisation annulée.", renders=self.renders)
        )
