"""The density of a CV (ADR 0021): how tight or airy its page is, from one choice to seventeen settings (pure, no Qt).

The ``densite`` part of a CV's ``apparence`` block holds the mode and, for the personalised mode, the settings::

    densite:
      mode: equilibre            # automatique | compact | equilibre (default, never written) | aere | personnalise
      objectif: une_page         # automatique: what the optimiser aimed at (`GOALS`)
      niveau: -2                 # automatique: the rung of the ladder it found (-6 tight … +24 airy, by eighths)
      colonne: 126               # automatique: the main column (mm) the optimiser balanced the two columns with
      cible: 92                  # the fill aimed at, in % of the last page (default 90: « Équilibré »), whatever the mode
      perso: {interligne: 108, marge_h: 2}      # personnalise: only what differs from `PARAMS`' base

Every setting is a number whose base value (100 %, 0 mm) leaves the page exactly as the style sheets draw it. The
settings are applied *on top of* the older choices of « Espacement », « Marges » and « Titres » (they multiply what those
give), so a CV that never heard of density prints byte for byte as before. The ladder gives the optimiser one
dimension to search: the spaces shrink or grow first, then the line height, the margins, and the text last.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

MODES = {
    "automatique": "Automatique",
    "compact": "Compact",
    "equilibre": "Équilibré",
    "aere": "Aéré",
    "personnalise": "Personnalisé",
}
DEFAULT_MODE = "equilibre"
MODE_NOTES = {
    "automatique": "Choisie par « Optimiser la mise en page » pour remplir la page voulue, puis gardée telle quelle.",
    "compact": "Espaces, interligne et marges resserrés : plus de contenu sur la page, texte inchangé.",
    "equilibre": "La mise en page d’origine.",
    "aere": "Espaces, interligne et marges élargis : une page plus respirante, qui se remplit plus vite.",
    "personnalise": "Chaque réglage à la main.",
}
TARGET_MIN, TARGET_MAX, DEFAULT_TARGET = 60, 98, 90  # the fill aimed at, in % of the last page
TARGETS = {"aere": ("Aéré", 80), "equilibre": ("Équilibré", 90), "dense": ("Dense", 95)}  # the presets of Apparence
TARGET_BAND = 1  # points over the target that still count as on target
TARGET_OVER = 3  # points over it that are taken when they are nearer to it than the last rung under it
GOALS = {
    "auto": "Choisir les pages et remplir",
    "une_page": "Tenir sur une page",
    "deux_pages": "Tenir sur deux pages",
    "libre": "Remplir les pages actuelles",
    "lisibilite": "Maximiser la lisibilité",
    "espace": "Exploiter l’espace restant",
}
GOAL_PAGES = {"une_page": 1, "deux_pages": 2}  # the goals that set the page limit exactly (the others only raise it)
HAND_MODES = ("compact", "aere", "personnalise")  # the densities a person chose: an optimisation asks before replacing
RUNG_MIN, RUNG_MAX = -6, 24  # up to +6 the spaces and the line height grow; after it the text alone, in small steps
FINE = 8  # the rungs are told by eighths: a rung is 8 to 24 points of fill, an eighth 1 to 3
RAMP_END, TEXT_END = 6, 160  # the last rung of the ramps, and the text size (%) the ladder ends at
TYPO = "typo"  # the family of ladder the optimiser writes since ADR 0025 (`objectif: typo`): the text grows first
LADDER_NAMES = {TYPO: "Typographie d’abord"}  # the families that are not a goal (a CV may hold one in `objectif`)
IDEAL_TEXT_PT = 11.0  # the optimiser never makes the running text bigger than this
COMPACT_RUNG, AIRY_RUNG = -3, 3


@dataclass(frozen=True)
class Param:
    label: str
    unit: str  # "%" (1.0 = the style sheet's own value) or "mm" (a change, 0 = as drawn)
    low: float
    high: float
    graphic: bool = False  # the graphic format only


# Order = order of the panel. `col_principale` is 0 when the layout's own column width stands.
PARAMS: dict[str, Param] = {
    "texte": Param("Taille du texte (tout le CV)", "%", 80, TEXT_END),
    "nom": Param("Taille du nom", "%", 70, 140),
    "poste": Param("Taille de l’intitulé du poste", "%", 70, 140),
    "titres": Param("Taille des titres de rubriques", "%", 70, 140),
    "interligne": Param("Interligne", "%", 85, 130),
    "paragraphes": Param("Espace entre les paragraphes", "%", 0, 300),
    "missions": Param("Espace entre les missions", "%", 0, 300),
    "experiences": Param("Espace entre les expériences", "%", 0, 300),
    "projets": Param("Espace entre les projets", "%", 0, 300),
    "rubriques": Param("Espace entre les rubriques", "%", 0, 300),
    "competences": Param("Espace entre les compétences", "%", 0, 300),
    "listes": Param("Espace autour des listes à puces", "%", 0, 300),
    "marge_h": Param("Marges à gauche et à droite", "mm", -8, 10),
    "marge_v": Param("Marges en haut et en bas", "mm", -8, 10),
    "col_principale": Param("Largeur de la colonne principale (0 : selon la disposition)", "mm", 0, 150, True),
    "col_gap": Param("Espace entre les deux colonnes", "mm", -4, 8, True),
    "entete": Param("Hauteur de l’en-tête", "mm", -12, 12, True),
}
BASE: dict[str, float] = {key: (100 if param.unit == "%" else 0) for key, param in PARAMS.items()}
COLUMN_MM = (100, 150)  # the main column, when it is set (the side column takes the rest of the 210 mm)

# The ladder: parameter -> (value at the tight end, value at the airy end, first rung, last rung of the move). Beyond its
# last rung a parameter stays at its end value. Spaces move first, then the line height, the margins, the text last.
RAMPS: dict[str, tuple[float, ...]] = {
    "paragraphes": (40, 220, 1, 4),
    "missions": (35, 240, 1, 4),
    "experiences": (45, 230, 1, 4),
    "projets": (45, 230, 1, 4),
    "rubriques": (45, 240, 1, 4),
    "competences": (45, 230, 1, 4),
    "listes": (40, 220, 1, 4),
    "interligne": (90, 118, 2, 5),
    "marge_h": (-4, 4, 3, 5),
    "marge_v": (-3, 4, 3, 5),
    "entete": (-8, 6, 4, 5),
    "texte": (92, 110, 4, 6),
}
# « Maximiser la lisibilité » enlarges the text early and gives the line height first.
READABLE_RAMPS = {**RAMPS, "texte": (92, 112, 1, 4), "interligne": (90, 122, 1, 3)}


# The typographic ladder (ADR 0025): the tight side is the classic one; on the airy side the text and the line height
# move first and the spaces stop at 150–160 % instead of 220–240 % (a CV that fills its page by growing the gaps
# instead of the text looks empty, not comfortable). Entries: (tight end, airy end, first, last) of the tight side, then
# (first, last) of the airy side.
TYPO_RAMPS: dict[str, tuple[float, ...]] = {
    "paragraphes": (40, 150, 1, 4, 2, 6),
    "missions": (35, 150, 1, 4, 2, 6),
    "experiences": (45, 150, 1, 4, 2, 6),
    "projets": (45, 150, 1, 4, 2, 6),
    "rubriques": (45, 160, 1, 4, 2, 6),
    "competences": (45, 150, 1, 4, 2, 6),
    "listes": (40, 150, 1, 4, 2, 6),
    "interligne": (90, 116, 2, 5, 1, 4),
    "marge_h": (-4, 3, 3, 5, 4, 6),
    "marge_v": (-3, 3, 3, 5, 4, 6),
    "entete": (-8, 4, 4, 5, 5, 6),
    "texte": (92, 128, 4, 6, 1, 6),
}


def ramps_for(goal: str | None) -> dict[str, tuple[float, ...]]:
    """The ramps of the ladder a CV's `objectif` names: `typo` (ADR 0025), `lisibilite` (text first, before it), else the
    classic ones (the ladder of every CV optimised before the typographic one: their rungs keep their meaning)."""
    if goal == TYPO:
        return TYPO_RAMPS
    return READABLE_RAMPS if goal == "lisibilite" else RAMPS


def goal_name(key: Any) -> str:
    """The French name of an `objectif` (a goal or a ladder family), empty when unknown."""
    return GOALS.get(key) or LADDER_NAMES.get(key) or ""


def at_rung(rung: float, goal: str | None = None) -> dict[str, float]:
    """The values of every setting at `rung` of the ladder (0 = the page as drawn; between two rungs the settings are
    interpolated)."""
    rung = max(RUNG_MIN, min(RUNG_MAX, float(rung)))
    values = dict(BASE)
    if rung == 0:
        return values
    steps = abs(rung)
    for key, (tight, airy, first, last, *airy_steps) in ramps_for(goal).items():
        if rung > 0 and airy_steps:
            first, last = airy_steps
        share = max(0.0, min(1.0, (steps - (first - 1)) / (last - first + 1)))
        end = tight if rung < 0 else airy
        values[key] = round(BASE[key] + (end - BASE[key]) * share, 1)
    if rung > RAMP_END:  # the spaces stay at their airy end: only the text grows, in small steps
        start = values["texte"]
        values["texte"] = round(start + (TEXT_END - start) * (rung - RAMP_END) / (RUNG_MAX - RAMP_END), 1)
    return values


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _rung(level: Any) -> Any:
    """A rung as it is kept: on the eighths grid, whole when it is whole (anything else is left for `problems`)."""
    if not _number(level) or not math.isfinite(level):
        return level
    snapped = round(level * FINE) / FINE
    return int(snapped) if snapped == int(snapped) else snapped


def normalise(block: Any) -> Any:
    """The canonical form of a ``densite`` block: known keys only, defaults dropped; ``{}`` when nothing is left. A
    value of the wrong kind is kept as it is, for `problems` to report."""
    if not isinstance(block, Mapping):
        return block
    result: dict[str, Any] = {}
    mode = block.get("mode")
    if mode is not None and mode != DEFAULT_MODE:
        result["mode"] = mode.strip() if isinstance(mode, str) else mode
    goal = block.get("objectif")
    if goal not in (None, ""):
        result["objectif"] = goal.strip() if isinstance(goal, str) else goal
    for key in ("niveau", "niveau_ats"):  # the ATS format can have a rung of its own (its text is bigger, ADR 0023)
        if block.get(key) is not None:
            result[key] = _rung(block[key])
    for key, default in (("colonne", None), ("cible", DEFAULT_TARGET)):
        value = block.get(key)
        if value is not None and value != default:
            result[key] = round(value, 1) if isinstance(value, float) and math.isfinite(value) else value
    custom = block.get("perso")
    if isinstance(custom, Mapping):
        kept = {
            key: (round(float(value), 1) if _number(value) else value)
            for key, value in custom.items()
            if key in PARAMS and value is not None and value != BASE[key]
        }
        kept.update({key: value for key, value in custom.items() if key not in PARAMS and value is not None})
        if kept:
            result["perso"] = {key: kept[key] for key in (*PARAMS, *kept) if key in kept}
    elif custom is not None:
        result["perso"] = custom
    return result


def problems(block: Any, where: str) -> list[str]:
    """What is wrong in a normalised ``densite`` block, as French sentences that start with `where`."""
    if block is None:
        return []
    if not isinstance(block, Mapping):
        return [f"{where} : « apparence / densite » n’a pas le bon format."]
    found: list[str] = []
    mode = block.get("mode", DEFAULT_MODE)
    if not (isinstance(mode, str) and mode in MODES):
        found.append(f"{where} : la densité « {mode} » est inconnue (au choix : {', '.join(MODES)}).")
    goal = block.get("objectif")
    if goal is not None and not (isinstance(goal, str) and (goal in GOALS or goal in LADDER_NAMES)):
        found.append(f"{where} : l’objectif « {goal} » est inconnu (au choix : {', '.join([*GOALS, *LADDER_NAMES])}).")
    for key, label in (("niveau", "le niveau de densité"), ("niveau_ats", "le niveau de densité du CV ATS")):
        level = block.get(key)
        if level is not None and not (_number(level) and RUNG_MIN <= level <= RUNG_MAX):
            found.append(f"{where} : {label} doit être un nombre de {RUNG_MIN} à {RUNG_MAX}.")
    target = block.get("cible")
    if target is not None and not (_number(target) and TARGET_MIN <= target <= TARGET_MAX):
        found.append(f"{where} : le remplissage visé doit être entre {TARGET_MIN} et {TARGET_MAX} %.")
    column = block.get("colonne")
    if column is not None and not (_number(column) and COLUMN_MM[0] <= column <= COLUMN_MM[1]):
        found.append(f"{where} : la colonne principale doit mesurer de {COLUMN_MM[0]} à {COLUMN_MM[1]} mm.")
    custom = block.get("perso")
    if custom is not None and not isinstance(custom, Mapping):
        found.append(f"{where} : « densite / perso » n’a pas le bon format.")
    elif isinstance(custom, Mapping):
        for key, value in custom.items():
            if key not in PARAMS:
                found.append(f"{where} : le réglage de densité « {key} » est inconnu (au choix : {', '.join(PARAMS)}).")
                continue
            param = PARAMS[key]
            allowed = (value == 0) if key == "col_principale" else False
            if not _number(value) or not (param.low <= value <= param.high or allowed):
                found.append(
                    f"{where} : « {param.label} » doit être entre {param.low:g} et {param.high:g} {param.unit}."
                )
            elif key == "col_principale" and value and not COLUMN_MM[0] <= value <= COLUMN_MM[1]:
                found.append(
                    f"{where} : la colonne principale doit mesurer de {COLUMN_MM[0]} à {COLUMN_MM[1]} mm (ou 0)."
                )
    return found


def effective(block: Any, fmt: str | None = None) -> dict[str, float]:
    """The value of every setting for a ``densite`` block (the base values for a CV that has none). `fmt` "ats": the
    ATS format reads its own `niveau_ats` when the block has one (else it shares `niveau` with the graphic format)."""
    block = normalise(block or {})
    mode = block.get("mode", DEFAULT_MODE) if isinstance(block, Mapping) else DEFAULT_MODE
    if not isinstance(block, Mapping) or not isinstance(mode, str) or mode not in MODES:
        return dict(BASE)
    if mode == "compact":
        return at_rung(COMPACT_RUNG)
    if mode == "aere":
        return at_rung(AIRY_RUNG)
    if mode == "automatique":
        own = block.get("niveau_ats") if fmt == "ats" else None
        level = own if _number(own) else block.get("niveau", 0)
        values = at_rung(float(level) if isinstance(level, (int, float)) else 0.0, block.get("objectif"))
        if _number(block.get("colonne")):
            values["col_principale"] = block["colonne"]
        return values
    values = dict(BASE)
    if mode == "personnalise" and isinstance(block.get("perso"), Mapping):
        values.update({k: v for k, v in block["perso"].items() if k in PARAMS and _number(v)})
    return values


def is_default(block: Any) -> bool:
    return effective(block) == BASE


def automatic(
    goal: str,
    rung: float,
    column: float | None = None,
    target: float | None = None,
    ats_rung: float | None = None,
) -> dict[str, Any]:
    """The block that records what the optimiser found (`ats_rung`: the rung of the ATS format when it has its own)."""
    return normalise(
        {
            "mode": "automatique",
            "objectif": goal,
            "niveau": rung,
            "niveau_ats": ats_rung,
            "colonne": column,
            "cible": target,
        }
    )


def target_of(block: Any) -> int:
    """The fill aimed at (% of the last page) for a ``densite`` block: its `cible`, else the default."""
    value: Any = block.get("cible") if isinstance(block, Mapping) else None
    return round(value) if _number(value) and TARGET_MIN <= value <= TARGET_MAX else DEFAULT_TARGET


def text_pt(layout_pt: float, scale: float, values: Mapping[str, float]) -> float:
    """The running text size in points once the CV's scale and the density's text setting are applied."""
    return layout_pt * scale * values["texte"] / 100


@dataclass
class Outcome:
    """What « Optimiser la mise en page » found for one CV (`optimize.LayoutSearch`); nothing is changed until `apply`."""

    goal: str
    ok: bool  # the CV holds the goal at the rung found
    rung: (
        float | None
    )  # the rung of the ladder (None: nothing found); the graphic format's when the ATS one has its own
    pages_wanted: int  # the page limit the result holds
    before: dict[str, dict[str, Any]]  # format -> `fill.Fill.as_dict()` of the CV as it is
    after: dict[str, dict[str, Any]]  # the same at the rung found (the best reading when nothing fits)
    message: str
    suggestions: tuple[str, ...] = ()
    renders: int = 0  # prints made to find it
    ladder: str = ""  # the family of the ladder the rung belongs to (the goal when empty): « lisibilite » or the goal
    column: float | None = None  # the main column (mm) the two columns were balanced with
    cible: int = DEFAULT_TARGET  # the fill aimed at, in % of the last page
    rung_ats: float | None = None  # the rung of the ATS format when it was searched on its own (both formats asked)
    formats: tuple[str, ...] = ()  # the formats the search measured ("graphique", "ats"); only a single one matters

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "ok": self.ok,
            "goal": self.goal,
            "rung": self.rung,
            "pages": self.pages_wanted,
            "before": self.before,
            "after": self.after,
            "message": self.message,
            "renders": self.renders,
            "target_fill": self.cible,
        }
        if self.column is not None:
            out["column_mm"] = self.column
        if self.rung_ats is not None:
            out["rung_ats"] = self.rung_ats
        if self.suggestions:
            out["suggestions"] = list(self.suggestions)
        return out


def replaced(cv: Mapping[str, Any], goal: str) -> list[str]:
    """What an optimisation for `goal` would overwrite in `cv` (settings only, never the content): the density a person
    chose and a page limit it would lower. Empty: nothing of the person's is replaced."""
    found = []
    current = (cv.get("apparence") or {}).get("densite")
    if isinstance(current, Mapping) and current.get("mode") in HAND_MODES:
        found.append(f"la densité « {MODES[current['mode']]} » choisie pour ce CV")
    wanted, limit = GOAL_PAGES.get(goal), int(cv.get("max_pages") or 1)
    if wanted is not None and limit > wanted:
        found.append(f"la limite de {limit} pages (ramenée à {wanted})")
    return found


def rung_of(block: Any, fmt: str, ladder: str | None = None) -> float | None:
    """The rung `fmt` ("graphique" or "ats") prints at under a ``densite`` `block`, told in the steps of `ladder`: 0 for the
    default density, the stored one for the automatic mode (the ATS format's own when it has one), the fixed rungs of
    « compact » and « aéré ». None when there is none to keep: a custom density, or steps that mean other settings."""
    block = normalise(block or {})
    mode = block.get("mode", DEFAULT_MODE) if isinstance(block, Mapping) else None
    family: str | None = None
    if mode == DEFAULT_MODE:
        found = 0.0
    elif mode in ("compact", "aere"):
        found = float(COMPACT_RUNG if mode == "compact" else AIRY_RUNG)
    elif mode == "automatique":
        own = block.get("niveau_ats") if fmt == "ats" else None
        level = own if _number(own) else block.get("niveau", 0)
        found, family = (float(level) if isinstance(level, (int, float)) else 0.0), block.get("objectif")
    else:
        return None
    return found if found == 0 or ramps_for(family) is ramps_for(ladder) else None


def apply(cv: dict[str, Any], outcome: Outcome, previous: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """`cv` with the density (and the page limit) of `outcome` written into it: only the layout changes, never the
    content. Returns what was there before ({"densite", "max_pages"}), for `restore`. A search that measured a single
    format moves only its rung: the other format keeps the one it has (when it has one, see `rung_of`)."""
    block = dict(cv.get("apparence") or {})
    before = {"densite": block.get("densite"), "max_pages": cv.get("max_pages")}
    if outcome.ok and outcome.rung is not None:
        ladder = outcome.ladder or outcome.goal
        graphic, ats, column = outcome.rung, outcome.rung_ats, outcome.column
        if outcome.formats == ("ats",):  # the search moved the shared rung but measured the ATS format only
            graphic, ats = rung_of(before["densite"], "graphique", ladder) or 0.0, outcome.rung
            kept = before["densite"].get("colonne") if isinstance(before["densite"], Mapping) else None
            column = kept if _number(kept) else None
        elif outcome.formats == ("graphique",):
            ats = rung_of(before["densite"], "ats", ladder)
        block["densite"] = automatic(ladder, graphic, column, outcome.cible, ats)
        cv["apparence"] = block
        limited = outcome.goal in GOAL_PAGES
        cv["max_pages"] = outcome.pages_wanted if limited else max(int(cv.get("max_pages") or 1), outcome.pages_wanted)
    return before


def restore(cv: dict[str, Any], before: Mapping[str, Any]) -> None:
    """Put back what `apply` returned."""
    block = dict(cv.get("apparence") or {})
    if before.get("densite"):
        block["densite"] = before["densite"]
    else:
        block.pop("densite", None)
    if block:
        cv["apparence"] = block
    else:
        cv.pop("apparence", None)
    if before.get("max_pages") is not None:
        cv["max_pages"] = before["max_pages"]
