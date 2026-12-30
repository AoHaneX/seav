"""The diagnosis of a CV (ADR 0025): what is wrong or could be better, found by rules, the same for the window, the API
and the connector (pure, no Qt, no network, no model of any kind).

An issue has a stable id (`layout.underfilled`), a severity (`error`: certain; `recommendation`: editorial advice;
`suggestion`: an option), a title and a short message, the items it concerns, the actions that would solve it (`ACTIONS`)
and whether `document.improve` can do them alone (`auto`). The layout rules read what a real print measured
(`fill.Fill`), the content rules read the selection (`coverage`) and the library (`suivi`, `search`), and the findings of
`checks` (overflow, cut text, contrast, empty sections…) come through in the same shape: nothing is checked twice.
What cannot be told without a print is not guessed: the caller says which formats were measured.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from . import appearance_model, checks, coverage, density, fill, model, search, suivi

ERROR, RECOMMENDATION, SUGGESTION = "error", "recommendation", "suggestion"
SEVERITIES = (ERROR, RECOMMENDATION, SUGGESTION)
FROM_CHECKS = {checks.BLOQUANT: ERROR, checks.A_VERIFIER: RECOMMENDATION, checks.CONSEIL: SUGGESTION}
ACTIONS = {  # what an issue proposes (the `improve` ones are done by SeaV alone, the others need a choice)
    "increase_font_size": "Agrandir le texte",
    "reduce_font_size": "Réduire le texte",
    "reduce_spacing": "Resserrer les espacements",
    "rebalance_columns": "Rééquilibrer les colonnes",
    "add_page": "Autoriser une page de plus",
    "tighten_layout": "Resserrer la mise en page",
    "suggest_content": "Compléter avec des éléments de la bibliothèque",
    "suggest_removal": "Retirer des éléments moins utiles",
    "select_missions": "Choisir des missions",
    "confirm_items": "Confirmer les éléments",
    "translate_items": "Traduire les éléments",
    "merge_duplicates": "Fusionner les doublons",
    "fix_selection": "Corriger la sélection",
}
AUTO = ("increase_font_size", "reduce_font_size", "reduce_spacing", "rebalance_columns", "add_page", "tighten_layout")
UNDER_TARGET = 0.08  # the last page is this far under the fill aimed at before it is told (a share of the page)
VERY_LOW = 0.60  # under this the page is told as a recommendation, not a suggestion
UNBALANCED_FROM, UNBALANCED_STRONG = 0.18, 0.30  # the columns' gap (share of the page)
COMFORT_PT = (9.5, 11.0)  # the running text the optimiser aims at when the content allows it
SMALL_PT, LARGE_PT = 8.0, 11.5
GAP_RATIO = 2.2  # the widest gap, in lines of text (1.4 to 1.7 for the page as drawn)
GENEROUS_MARGIN_MM = 6.0
LIST_LIMIT = 6  # ids named in an issue


@dataclass(frozen=True)
class Issue:
    id: str
    severity: str
    title: str
    message: str
    format: str = ""  # "graphique" | "ats" | "" (the CV, or both)
    items: tuple[str, ...] = ()
    actions: tuple[str, ...] = ()
    data: Mapping[str, Any] | None = None  # the figures behind it (current_fill, target_fill…)

    @property
    def auto(self) -> bool:
        """SeaV can do every action alone (the others take a choice of content)."""
        return bool(self.actions) and all(action in AUTO for action in self.actions)

    def as_dict(self, detail: str = "summary") -> dict[str, Any]:
        """`detail`: "ids" (the id alone), "summary" (id, severity, title), "full" (everything)."""
        if detail == "ids":
            return {"id": self.id}
        out: dict[str, Any] = {"id": self.id, "severity": self.severity, "title": self.title}
        if self.format:
            out["format"] = self.format
        if detail == "summary":
            return out
        out["message"] = self.message
        if self.items:
            out["items"] = list(self.items)
        if self.actions:
            out["actions"] = list(self.actions)
        out["auto"] = self.auto
        if self.data:
            out.update(self.data)
        return out


def _pt(value: float) -> str:
    return f"{value:.1f}".replace(".", ",") + " pt"


def _percent(share: float) -> int:
    return round(share * 100)


def _below_comfort(name: str, text_pt: float, room: bool | None) -> str:
    said = f"{name} : le texte courant fait {_pt(text_pt)}"
    if room is None:
        return f"{said} ; la place disponible n’a pas été mesurée (aucune impression), on ne peut pas dire si l’agrandir tient."
    if room:
        return f"{said} ; l’agrandir tient dans la place disponible."
    return f"{said} ; la page est pleine, l’agrandir coûte une page ou du contenu."


def _settings(
    fmt: str,
    name: str,
    text_pt: float,
    values: Mapping[str, float],
    room: bool | None,
    figures: dict[str, Any],
    gap_ratio: float,
) -> list[Issue]:
    """What the settings alone say (text size, spaces, margins); `room`: the page has space to grow into (None: not
    measured, so nothing is said about it: an absent measure is neither "full" nor "empty")."""
    found: list[Issue] = []
    if text_pt < SMALL_PT:
        found.append(
            Issue(
                "layout.small_font",
                RECOMMENDATION,
                "Texte trop petit",
                f"{name} : le texte courant fait {_pt(text_pt)} (confort : {_pt(COMFORT_PT[0])} à {_pt(COMFORT_PT[1])}).",
                fmt,
                (),
                ("add_page", "suggest_removal") if room is False else ("increase_font_size",),
                {**figures, "font_pt": round(text_pt, 1)},
            )
        )
    elif text_pt < COMFORT_PT[0]:
        found.append(
            Issue(
                "layout.text_below_comfort",
                SUGGESTION,
                "Texte sous la plage de confort",
                _below_comfort(name, text_pt, room),
                fmt,
                (),
                ("add_page", "suggest_removal") if room is False else ("increase_font_size",),
                {**figures, "font_pt": round(text_pt, 1)},
            )
        )
    elif text_pt > LARGE_PT:
        found.append(
            Issue(
                "layout.large_font",
                SUGGESTION,
                "Texte très grand",
                f"{name} : le texte courant fait {_pt(text_pt)}, au-delà de {_pt(COMFORT_PT[1])}.",
                fmt,
                (),
                ("reduce_font_size",),
                {**figures, "font_pt": round(text_pt, 1)},
            )
        )
    airy = max(values.get(key, 100) for key in ("rubriques", "experiences", "missions"))
    if gap_ratio >= GAP_RATIO or airy >= 200:
        found.append(
            Issue(
                "layout.spacing_excess",
                RECOMMENDATION,
                "Espacements excessifs",
                f"{name} : de grands espaces séparent les éléments (jusqu’à {gap_ratio:g} lignes de texte).",
                fmt,
                (),
                ("reduce_spacing", "increase_font_size"),
                {**figures, "gap_ratio": gap_ratio},
            )
        )
    if max(abs(values.get("marge_h", 0)), abs(values.get("marge_v", 0))) >= GENEROUS_MARGIN_MM:
        found.append(
            Issue(
                "layout.margins",
                SUGGESTION,
                "Marges très larges",
                f"{name} : les marges sont élargies de plus de {GENEROUS_MARGIN_MM:g} mm.",
                fmt,
                (),
                ("tighten_layout",),
                figures,
            )
        )
    return found


def layout(
    fmt: str, read: fill.Fill | None, *, target: int, text_pt: float, values: Mapping[str, float]
) -> list[Issue]:
    """The layout issues of one format: `target` is the fill aimed at (%), `text_pt` the running text size, `values` the
    density's settings (`density.effective`). `read` is what a print measured; None (not measured): the settings only."""
    found: list[Issue] = []
    name = "CV ATS" if fmt == checks.ATS else "CV graphique"
    if read is None:
        return _settings(fmt, name, text_pt, values, None, {"target_fill": target}, 0.0)
    wanted = target / 100
    room = read.ratio < wanted - UNDER_TARGET and read.level != fill.OVER
    figures = {"current_fill": read.percent, "target_fill": target, "pages": read.pages}
    if read.over_pages:
        found.append(
            Issue(
                "layout.over_pages",
                ERROR,
                "Le CV dépasse le nombre de pages",
                f"{name} : {read.pages} pages pour {read.max_pages} permise{'s' if read.max_pages > 1 else ''}.",
                fmt,
                (),
                ("tighten_layout", "add_page", "suggest_removal"),
                figures,
            )
        )
    elif read.ratio >= fill.TIGHT_FROM:
        found.append(
            Issue(
                "layout.tight",
                RECOMMENDATION,
                "Page presque pleine",
                f"{name} : la dernière page est remplie à {read.percent} % ; un ajout ouvrirait une page de plus.",
                fmt,
                (),
                ("tighten_layout",),
                figures,
            )
        )
    elif room:
        very_low = read.ratio < VERY_LOW
        found.append(
            Issue(
                "layout.underfilled",
                RECOMMENDATION if very_low else SUGGESTION,
                "CV insuffisamment rempli",
                f"{name} : la page est remplie à {read.percent} % (visé : {target} %). Une partie importante reste disponible.",
                fmt,
                (),
                ("increase_font_size", "rebalance_columns", "suggest_content"),
                figures,
            )
        )
    if read.pages > 1 and read.ratio < fill.EMPTY_LAST_PAGE:
        found.append(
            Issue(
                "layout.last_page_empty",
                RECOMMENDATION,
                "Dernière page presque vide",
                f"{name} : la page {read.pages} ne contient que {read.percent} % de texte.",
                fmt,
                (),
                ("tighten_layout", "suggest_content"),
                figures,
            )
        )
    gap = read.column_gap
    if gap >= UNBALANCED_FROM:
        shares = {column: _percent(share) for column, share in read.columns}
        found.append(
            Issue(
                "layout.unbalanced_columns",
                RECOMMENDATION if gap >= UNBALANCED_STRONG else SUGGESTION,
                "Colonnes déséquilibrées",
                f"{name} : la colonne principale est remplie à {shares.get('main', '?')} %, la latérale à {shares.get('aside', '?')} %.",
                fmt,
                (),
                ("rebalance_columns", "suggest_content"),
                {**figures, "columns": [shares.get("main"), shares.get("aside")]},
            )
        )
    found += _settings(fmt, name, text_pt, values, room, figures, read.gap_ratio)
    return found


def of_format(
    cv: Mapping[str, Any], fmt: str, read: fill.Fill | None, theme: str = "", target: int | None = None
) -> list[Issue]:
    """`layout` for a CV: reads the target, the text size and the density settings from the CV itself (`target`: the
    fill to aim at instead of the CV's own)."""
    block = cv.get("apparence") or {}
    values = appearance_model.effective(block, fmt)["densite"]
    return layout(
        fmt,
        read,
        target=target or density.target_of(block.get("densite")),
        text_pt=checks.effective_text_size(cv, fmt, theme),
        values=values,
    )


def _names(nodes: Iterable[coverage.Node]) -> tuple[str, ...]:
    return tuple(n.id for n in nodes)


def content(
    profile: Mapping[str, Any], cv: Mapping[str, Any], fmt: str = "graphique", *, room: bool | None
) -> list[Issue]:
    """The content issues of a CV in one format. `room`: the page has space left (what the library could add is only
    reported then: adding to a full page would overflow it); None: not measured, said without claiming any room."""
    found: list[Issue] = []
    listed = coverage.nodes(profile, cv, fmt)
    bare, thin = [], []
    for item in (n for n in listed if n.rubric == "experiences" and n.part == "item" and n.selected):
        missions = [n for n in listed if n.parent == item.id and n.part == "missions"]
        chosen = [m for m in missions if m.selected]
        if missions and not chosen:
            bare.append(item)
        elif len(chosen) == 1 and len(missions) >= 3:
            thin.append(item)
    if bare:
        found.append(
            Issue(
                "content.experience_without_missions",
                RECOMMENDATION,
                "Expérience sans mission",
                f"{len(bare)} expérience{'s' if len(bare) > 1 else ''} sans aucune mission choisie : {', '.join(n.short for n in bare[:3])}.",
                fmt,
                _names(bare[:LIST_LIMIT]),
                ("select_missions",),
            )
        )
    if thin:
        found.append(
            Issue(
                "content.experience_thin",
                SUGGESTION,
                "Expérience très peu détaillée",
                f"{len(thin)} expérience{'s' if len(thin) > 1 else ''} n’affiche qu’une mission alors que la bibliothèque en a d’autres.",
                fmt,
                _names(thin[:LIST_LIMIT]),
                ("select_missions",),
            )
        )
    if room is not False:
        for rubric, key, label in (
            ("competences", "skills", "compétences"),
            ("projets", "projects", "projets"),
            ("certifications", "certifications", "certifications"),
        ):
            left = [n for n in listed if n.rubric == rubric and n.part == "item" and not n.selected]
            if left:
                found.append(
                    Issue(
                        f"content.unused_{key}",
                        SUGGESTION,
                        f"{label.capitalize()} disponibles mais inutilisées",
                        f"{len(left)} {label} de la bibliothèque ne figurent pas dans ce CV"
                        + (", qui a encore de la place." if room else " (place disponible non mesurée)."),
                        fmt,
                        _names(left[:LIST_LIMIT]),
                        ("suggest_content",),
                        {"count": len(left)},
                    )
                )
    waiting = suivi.pending_for_cv(profile, cv)
    if waiting:
        found.append(
            Issue(
                "content.to_confirm",
                RECOMMENDATION,
                "Éléments à confirmer",
                f"{len(waiting)} élément{'s' if len(waiting) > 1 else ''} affiché{'s' if len(waiting) > 1 else ''} attend{'ent' if len(waiting) > 1 else ''} votre confirmation (l’export final est bloqué).",
                "",
                tuple(row["id"] for row in waiting[:LIST_LIMIT]),
                ("confirm_items",),
                {"count": len(waiting)},
            )
        )
    shown = suivi.visible_ids(profile, cv)
    untranslated = [row for row in suivi.pending(profile, (suivi.TO_TRANSLATE,)) if row["id"] in shown]
    if untranslated:
        found.append(
            Issue(
                "content.to_translate",
                RECOMMENDATION,
                "Éléments à traduire",
                f"{len(untranslated)} élément{'s' if len(untranslated) > 1 else ''} de ce CV n’{'ont' if len(untranslated) > 1 else 'a'} pas encore été traduit{'s' if len(untranslated) > 1 else ''}.",
                "",
                tuple(row["id"] for row in untranslated[:LIST_LIMIT]),
                ("translate_items",),
                {"count": len(untranslated)},
            )
        )
    twins = [g for g in search.duplicates(profile) if sum(1 for m in g["items"] if m["id"] in shown) > 1]
    if twins:
        found.append(
            Issue(
                "content.duplicates",
                SUGGESTION,
                "Doublons affichés",
                f"{len(twins)} groupe{'s' if len(twins) > 1 else ''} d’éléments très proches sont affichés ensemble.",
                "",
                tuple(m["id"] for g in twins[:3] for m in g["items"] if m["id"] in shown)[:LIST_LIMIT],
                ("merge_duplicates", "suggest_removal"),
            )
        )
    return found


SUBSTANTIAL = ("experiences", "competences", "projets", "formations", "certifications")  # what makes a CV a CV
EMPTY_MESSAGE = (
    "Votre CV ne contient pas encore suffisamment d’informations pour être optimisé. "
    "Ajoutez des expériences, des compétences ou des projets."
)


def is_empty(profile: Mapping[str, Any], cv: Mapping[str, Any], fmt: str = "graphique") -> bool:
    """The CV prints no experience, skill, project, training or certification: there is nothing to lay out yet."""
    return not any(n.part == "item" and n.selected for n in coverage.nodes(profile, cv, fmt) if n.rubric in SUBSTANTIAL)


def empty() -> Issue:
    return Issue("content.empty", RECOMMENDATION, "CV encore vide", EMPTY_MESSAGE, "", (), ("suggest_content",))


def unmeasured(fmt: str, status: str, reason: str, message: str) -> Issue:
    """A print that could not be made: not a verdict about the CV (an option, never an error), with why and whether
    trying again can help. The layout is simply unknown."""
    name = "CV ATS" if fmt == checks.ATS else "CV graphique"
    return Issue(
        "measure.unavailable",
        SUGGESTION,
        "Mise en page non mesurée",
        f"{name} : {message}",
        fmt,
        (),
        (),
        {"measurement_status": status, "reason": reason, "retryable": True},
    )


def missing(labels: Sequence[str]) -> list[Issue]:
    """The selected texts a print did not contain (`fidelity`): certain, and never the layout's fault."""
    if not labels:
        return []
    return [
        Issue(
            "content.selected_missing",
            ERROR,
            "Des éléments choisis manquent à l’impression",
            f"{len(labels)} élément{'s' if len(labels) > 1 else ''} choisi{'s' if len(labels) > 1 else ''} ne se retrouve{'nt' if len(labels) > 1 else ''} pas dans le PDF : {'; '.join(labels[:3])}.",
            "",
            (),
            ("fix_selection",),
            {"count": len(labels)},
        )
    ]


def from_findings(found: Iterable[checks.Finding]) -> list[Issue]:
    """The findings of `checks` in the same shape (overflow, cut text, contrast, empty sections, identity…)."""
    return [
        Issue(f"check.{f.id}", FROM_CHECKS.get(f.severity, SUGGESTION), f.title, f.explanation, f.format, (), ())
        for f in found
    ]


def ordered(issues: Iterable[Issue]) -> list[Issue]:
    """Errors first, then recommendations, then suggestions; each in the order it was found."""
    rank = {severity: number for number, severity in enumerate(SEVERITIES)}
    return sorted(issues, key=lambda issue: rank[issue.severity])


def needs_work(issues: Iterable[Issue]) -> bool:
    """A CV needs a person (or `improve`) when an error or a recommendation stands; suggestions are options."""
    return any(issue.severity != SUGGESTION for issue in issues)


# ------------------------------------------------------------------------------------- the checklist of a print

PASSED, FAILED, NOT_APPLICABLE, NOT_PERFORMED, UNAVAILABLE = (
    "passed",
    "failed",
    "not_applicable",
    "not_performed",
    "unavailable",
)
OVERLAP_MM = 0.8  # two entries of a column that share more height than this overlap
OVERSIZED_HEADER_MM = 80.0  # a graphic header taller than this leaves too little room to the columns
NEAR_EMPTY = 0.10  # a last page holding less than this share of its height is "almost empty"
NOT_MEASURED = {
    "orphan_titles": "Un titre de rubrique seul en bas de page n’est pas détecté : le moteur ne donne pas les coupures de page.",
    "lone_lines": "Une ligne isolée en haut ou en bas de page n’est pas détectée.",
    "footer_position": "La position du pied de page n’est pas mesurée.",
    "preview_matches_pdf": "L’aperçu et le PDF viennent du même moteur : ils ne sont pas comparés entre eux, le PDF est lu directement.",
}


def layout_checks(
    fmt: str, measure: checks.Measurement | None, printed_with_content: Iterable[str] | None = None
) -> dict[str, dict[str, Any]]:
    """What the measure of a print says, check by check: {"status": passed | failed | not_applicable | not_performed |
    unavailable, "detail", "blocking"}. A check the print cannot answer is never "passed": `unavailable` when nothing was
    measured, `not_performed` when no measure exists for it. `printed_with_content` is the ids of the sections that hold
    something to print (None: not known)."""
    rows: dict[str, dict[str, Any]] = {}

    def put(name: str, status: str, detail: str = "", blocking: bool = False) -> None:
        rows[name] = {"status": status, "blocking": blocking, **({"detail": detail} if detail else {})}

    if measure is None:
        for name in (
            "overlap",
            "column_overflow",
            "header_cut",
            "oversized_header",
            "near_empty_page",
            "empty_sections",
        ):
            put(name, UNAVAILABLE, "Aucune mesure de ce format : le PDF a été lu sans être mesuré.")
    else:
        entries = [box for box in measure.boxes if box.kind == "entry"]
        crossed = sorted(
            {
                box.title or box.section
                for index, box in enumerate(entries)
                for other in entries[index + 1 :]
                if box.column == other.column
                and min(box.bottom, other.bottom) - max(box.top, other.top) > OVERLAP_MM
                and min(box.right, other.right) - max(box.left, other.left) > OVERLAP_MM
            }
        )
        put(
            "overlap",
            FAILED if crossed else PASSED,
            ("Se recouvrent : " + ", ".join(crossed[:LIST_LIMIT])) if crossed else "",
            True,
        )
        wide = [box.name for box in measure.boxes if box.wide][:LIST_LIMIT]
        broken = measure.verdict in ("overflow", "clipped")
        put("column_overflow", FAILED if wide or broken else PASSED, ", ".join(wide), broken)
        cut = [part.part for part in measure.header if part.cut or part.wide]
        put(
            "header_cut",
            FAILED if cut or measure.verdict == "header" else PASSED,
            ", ".join(cut),
            measure.verdict == "header",
        )
        if fmt == checks.GRAPHIQUE:
            tall = measure.column_top > OVERSIZED_HEADER_MM
            put("oversized_header", FAILED if tall else PASSED, f"{measure.column_top:.0f} mm de haut" if tall else "")
        else:
            put("oversized_header", NOT_APPLICABLE, "Le CV ATS n’a pas d’en-tête à part.")
        read = measure.fill
        if read is None:
            put("near_empty_page", UNAVAILABLE, "Le remplissage des pages n’a pas été lu.")
        elif read.pages < 2:
            put("near_empty_page", NOT_APPLICABLE, "Une seule page.")
        else:
            last = read.page_ratios[-1] if read.page_ratios else read.ratio
            put(
                "near_empty_page",
                FAILED if last < NEAR_EMPTY else PASSED,
                f"{round(last * 100)} % de la dernière page" if last < NEAR_EMPTY else "",
            )
        if printed_with_content is None:
            put("empty_sections", NOT_PERFORMED, "Le contenu des rubriques n’est pas connu.")
        else:
            held = set(printed_with_content)
            empty = sorted(
                {box.section for box in measure.boxes if box.kind == "section" and box.section in model.SECTION_IDS}
                - held
            )
            put("empty_sections", FAILED if empty else PASSED, ", ".join(empty))
    for name, why in NOT_MEASURED.items():
        put(name, NOT_PERFORMED, why)
    return rows
