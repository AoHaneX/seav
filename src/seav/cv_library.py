"""What the library of CVs shows and in which order (pure, no Qt): search, filters, sorts, selection by range.

The CVs themselves stay in `cv_manager` (names, kinds, order). Here only the *view* of them is worked out: which ids
are visible, in what order, and what a Shift-click selects. Nothing here changes a CV, and the manual order (`ordre`)
is only ever read: a filter or an automatic sort never rewrites it.
"""

from __future__ import annotations

import time
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from . import checks, cv_manager

VIEW_LIST, VIEW_GRID = "liste", "grille"
VIEWS = (VIEW_LIST, VIEW_GRID)

SORT_MANUAL, SORT_NAME, SORT_CREATED, SORT_MODIFIED, SORT_QUALITY = (
    "manuel",
    "nom",
    "creation",
    "modification",
    "qualite",
)
SORTS = (
    (SORT_MANUAL, "Ordre manuel"),
    (SORT_NAME, "Nom (A → Z)"),
    (SORT_CREATED, "Création (récents d’abord)"),
    (SORT_MODIFIED, "Modification (récents d’abord)"),
    (SORT_QUALITY, "Qualité (problèmes d’abord)"),
)

# The state of a CV for the quality filter and sort; "" = not checked yet (it matches no quality filter).
QUALITY_BLOCKING, QUALITY_TO_CHECK, QUALITY_OK = "bloquant", "a_verifier", "ok"
QUALITY_STATES = (
    (QUALITY_BLOCKING, "Erreur bloquante"),
    (QUALITY_TO_CHECK, "À vérifier"),
    (QUALITY_OK, "Sans problème"),
)
_QUALITY_RANK = {QUALITY_BLOCKING: 0, QUALITY_TO_CHECK: 1, QUALITY_OK: 2, "": 3}

ORIGIN_ASSISTANT, ORIGIN_MANUAL = "assistant", "manuel"
LAYOUTS = (("graphique", "CV graphique"), ("ats", "CV ATS"))


def ago(then: float, now: float) -> str:
    """ "à l’instant", "il y a 5 min", "il y a 3 h", "hier", "il y a 4 jours", then the date, in French."""
    seconds = max(0.0, now - then)
    if seconds < 60:
        return "à l’instant"
    if seconds < 3600:
        return f"il y a {int(seconds // 60)} min"
    if seconds < 86400:
        return f"il y a {int(seconds // 3600)} h"
    days = int(seconds // 86400)
    if days == 1:
        return "hier"
    if days < 30:
        return f"il y a {days} jours"
    return "le " + time.strftime("%d/%m/%Y", time.localtime(then))


def quality_state(counts: Mapping[str, int] | None) -> str:
    """The worst thing a CV has to say, from its severity counts (None: not checked yet)."""
    if counts is None:
        return ""
    if counts.get(checks.BLOQUANT):
        return QUALITY_BLOCKING
    if counts.get(checks.A_VERIFIER):
        return QUALITY_TO_CHECK
    return QUALITY_OK


def layout_of(cv: Mapping[str, Any]) -> str:
    return "ats" if cv.get("template") == "ats.html" else "graphique"


def origin_of(cv: Mapping[str, Any]) -> str:
    return ORIGIN_ASSISTANT if cv_manager.is_assistant(cv) else ORIGIN_MANUAL


def plain(text: Any) -> str:
    """Lower case without accents, so that « ingenieur » finds « Ingénieur »."""
    decomposed = unicodedata.normalize("NFKD", str(text or "")).casefold()
    return "".join(char for char in decomposed if not unicodedata.combining(char))


@dataclass(frozen=True)
class Filters:
    """What the toolbar asks to show; an empty field asks for everything."""

    text: str = ""
    kind: str = ""  # cv_manager.TYPE_REFERENCE | TYPE_UNIQUE
    origin: str = ""  # ORIGIN_ASSISTANT | ORIGIN_MANUAL
    language: str = ""  # code of a library
    layout: str = ""  # "graphique" | "ats"
    quality: str = ""  # one of QUALITY_STATES

    @property
    def active(self) -> bool:
        return any((self.text.strip(), self.kind, self.origin, self.language, self.layout, self.quality))

    def but(self, **changes: str) -> Filters:
        return replace(self, **changes)


def matches(cv: Mapping[str, Any], filters: Filters, quality: str = "") -> bool:
    if filters.text.strip():
        wanted = plain(filters.text).split()
        haystack = plain(f"{cv_manager.display_name(cv)} {cv.get('titre', '')}")
        if not all(word in haystack for word in wanted):
            return False
    if filters.kind and cv_manager.cv_type(cv) != filters.kind:
        return False
    if filters.origin and origin_of(cv) != filters.origin:
        return False
    if filters.language and str(cv.get("langue") or "") != filters.language:
        return False
    if filters.layout and layout_of(cv) != filters.layout:
        return False
    return not (filters.quality and quality != filters.quality)


def visible_ids(
    cvs: Mapping[str, Mapping[str, Any]],
    filters: Filters = Filters(),  # noqa: B008 - frozen
    sort: str = SORT_MANUAL,
    *,
    quality: Mapping[str, str] | None = None,
    created: Mapping[str, float] | None = None,
    modified: Mapping[str, float] | None = None,
) -> list[str]:
    """The ids to show, in the order to show them. `cvs` is in manual order (the order of the list): that order breaks
    every tie, so that a sort is stable and « Ordre manuel » is simply `cvs` itself."""
    state = quality or {}
    ids = [cv_id for cv_id, cv in cvs.items() if matches(cv, filters, state.get(cv_id, ""))]
    if sort == SORT_NAME:
        ids.sort(key=lambda cv_id: plain(cv_manager.display_name(cvs[cv_id])))
    elif sort == SORT_CREATED:
        ids.sort(key=lambda cv_id: -(created or {}).get(cv_id, 0.0))
    elif sort == SORT_MODIFIED:
        ids.sort(key=lambda cv_id: -(modified or {}).get(cv_id, 0.0))
    elif sort == SORT_QUALITY:
        ids.sort(key=lambda cv_id: _QUALITY_RANK[state.get(cv_id, "")])
    return ids


def created_time(cv: Mapping[str, Any]) -> float | None:
    """When the CV was made (its `cree`), or None for a CV that does not say (the caller then asks its file)."""
    try:
        return datetime.fromisoformat(str(cv.get("cree"))).timestamp()
    except ValueError:
        return None


def can_reorder(filters: Filters, sort: str) -> bool:
    """Dragging changes the manual order, so it is only offered when what is shown IS the manual order."""
    return sort == SORT_MANUAL and not filters.active


def span(shown: Sequence[str], anchor: str, target: str) -> list[str]:
    """The ids from `anchor` to `target` in the order shown, both included (the Shift-click range)."""
    if anchor not in shown or target not in shown:
        return [target] if target in shown else []
    first, last = sorted((shown.index(anchor), shown.index(target)))
    return list(shown[first : last + 1])


def problems_text(titles: Sequence[str], limit: int = 6) -> str:
    """The tooltip of a quality mark: the problems found, one per line (the first `limit`, then how many remain)."""
    if not titles:
        return "Aucun problème détecté."
    lines = [f"• {title}" for title in titles[:limit]]
    if len(titles) > limit:
        lines.append(f"… et {len(titles) - limit} autre{'s' if len(titles) - limit > 1 else ''}")
    return "\n".join(lines)
