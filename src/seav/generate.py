"""A first CV for a job, composed from the whole library with no model (ADR 0027, no Qt).

An assistant gives the job (an offer, a title); SeaV reads every selectable thing of the library (`coverage.nodes`),
scores it apart on four readings and picks in five levels:

1. what the offer asks word for word (direct matches: skills, missions, projects, acquis);
2. what it comes near (transferable skills: a Python backend job for a Java offer);
3. the experiences that structure a career (duration, recency, contract, missions): kept even when they say nothing of
   the offer, with several missions, so a two-year alternance never vanishes behind a one-month internship;
4. the projects that show something;
5. the rest that a complete CV carries (formations, languages, certifications, transferable soft skills, extras).

The estimate of the room a pick takes is an order of magnitude (`coverage.LINE_*`), never a measure: the real print
refines it (`document.improve`), and without a print engine the answer says it is an estimate. Nothing here invents
anything: every pick is an item the library already holds, and what the offer asks for and the library lacks is said.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from . import coverage, itemkinds, offer_match, profile_import

STRATEGIES = ("balanced", "targeted", "career", "technical", "generalist", "custom")
LINES_PER_PAGE = 62  # printed lines of a page of mixed content (an estimate, calibrated on real prints)
HEADER_LINES = 9  # the banner, the title and the hook
DIRECT_MIN = 30  # offer_relevance from which something answers the offer
TRANSFER_MIN = 40
FILLER_MIN = 12  # score under which nothing is added just to fill a page
STRUCTURING_VALUE = 60
STRUCTURING_MISSIONS = 4  # missions kept of a structuring experience, besides what the offer asks
NOW_WORDS = ("aujourd", "present", "en cours", "actuel", "current", "now", "ce jour")
MONTHS = {
    "janvier": 1, "janv": 1, "january": 1, "jan": 1,
    "fevrier": 2, "fev": 2, "february": 2, "feb": 2,
    "mars": 3, "march": 3, "mar": 3,
    "avril": 4, "april": 4, "avr": 4, "apr": 4,
    "mai": 5, "may": 5,
    "juin": 6, "june": 6, "jun": 6,
    "juillet": 7, "july": 7, "juil": 7, "jul": 7,
    "aout": 8, "august": 8, "aug": 8,
    "septembre": 9, "sept": 9, "september": 9, "sep": 9,
    "octobre": 10, "october": 10, "oct": 10,
    "novembre": 11, "november": 11, "nov": 11,
    "decembre": 12, "december": 12, "dec": 12,
}  # fmt: skip
CONTRACT_WEIGHT = {"alternance": 1.0, "apprentissage": 1.0, "cdi": 1.0, "cdd": 0.8, "freelance": 0.8, "stage": 0.6}
ESSENTIAL = 1  # priorities up to this one are kept whatever the room estimate says
WEIGHTS = ("offer", "transfer", "value", "complement")


@dataclass(frozen=True)
class Strategy:
    """How much each reading weighs (they add up to 1), how many projects, and a habit for skills."""

    offer: float
    transfer: float
    value: float
    complement: float
    projects: int = 3
    skills: int = 14  # chips beyond the direct matches, so that the skills section reads complete


PRESETS = {
    "balanced": Strategy(0.45, 0.20, 0.25, 0.10),
    "targeted": Strategy(0.65, 0.15, 0.10, 0.10, projects=2, skills=10),
    "career": Strategy(0.25, 0.10, 0.55, 0.10, projects=2, skills=10),
    "technical": Strategy(0.45, 0.30, 0.15, 0.10, projects=4, skills=20),
    "generalist": Strategy(0.25, 0.25, 0.30, 0.20, projects=3, skills=16),
}


def strategy_of(name: str, weights: Mapping[str, float] | None = None) -> Strategy:
    """A preset, or `custom` with its own weights (offer, transfer, value, complement), normalised to 1."""
    if name != "custom":
        return PRESETS[name]
    base = PRESETS["balanced"]
    raw = {key: max(0.0, float((weights or {}).get(key, getattr(base, key)))) for key in WEIGHTS}
    total = sum(raw.values()) or 1.0
    return Strategy(raw["offer"] / total, raw["transfer"] / total, raw["value"] / total, raw["complement"] / total)


# ------------------------------------------------------------------------------------------------ periods


def parse_period(text: str, today: date | None = None) -> tuple[int, int] | None:
    """(start, end) of a free-text period as months since the year 0, or None when no year can be read.
    « Mars 2025 – aujourd’hui », « Janvier – février 2023 », « 2022 – 2024 », « 2023 »."""
    today = today or date.today()
    plain = profile_import.key(text)
    cut = min((plain.find(word) for word in NOW_WORDS if word in plain), default=-1)
    current = cut >= 0
    head = plain[:cut] if current else plain
    years = [int(y) for y in re.findall(r"\b((?:19|20)\d{2})\b", head)]
    months = [MONTHS[w] for w in re.findall(r"[a-z]+", head) if w in MONTHS]
    if not years and not current:
        return None
    start_year = min(years) if years else today.year
    if current:
        return start_year * 12 + (months[0] if months else 1), today.year * 12 + today.month
    end_year = max(years)
    if not months:  # years only: from the middle of the first to the middle of the last (« 2022 – 2024 » is two years)
        return (
            (start_year * 12 + 7, end_year * 12 + 6)
            if end_year > start_year
            else (start_year * 12 + 1, start_year * 12 + 6)
        )
    first, last = months[0], months[-1] if len(months) > 1 else months[0]
    return start_year * 12 + first, end_year * 12 + last


def months_of(period: tuple[int, int] | None) -> int:
    return 0 if period is None else max(1, period[1] - period[0] + 1)


# ------------------------------------------------------------------------------------------------ values


def _recent(period: tuple[int, int] | None, today: date) -> float:
    """1 for what ended within a year, down to 0 six years ago (unknown: a middle value)."""
    if period is None:
        return 0.5
    ago = (today.year * 12 + today.month - period[1]) / 12
    return 1.0 if ago <= 1 else max(0.0, 1 - (ago - 1) / 5)


def experience_value(item: Mapping[str, Any], today: date | None = None) -> tuple[int, int, bool]:
    """(value 0-100, months, structuring) of an experience: how much it weighs in a career, whatever the offer says."""
    today = today or date.today()
    period = parse_period(str(item.get("periode", "")), today)
    months = months_of(period)
    contract = profile_import.key(item.get("contrat", ""))
    weight = next((w for word, w in CONTRACT_WEIGHT.items() if word in contract), 0.5)
    missions = item.get("missions") or {}
    bulk = min(1.0, len(missions) / 6)
    value = round(100 * (0.35 * min(1.0, months / 24) + 0.25 * _recent(period, today) + 0.2 * bulk + 0.2 * weight))
    structuring = months >= 12 or (weight >= 0.8 and months >= 6) or value >= STRUCTURING_VALUE
    return value, months, structuring


def specificity(text: str) -> float:
    """0 to 1: how concrete a line is (long enough to say something, with figures or a named tool)."""
    return min(1.0, len(text) / 110) * 0.8 + (0.2 if re.search(r"\d", text) else 0.0)


# ------------------------------------------------------------------------------------------------ the plan


@dataclass
class Pick:
    node: coverage.Node
    level: int  # 1 direct, 2 transferable, 3 structuring, 4 project, 5 complement
    readings: dict[str, int]
    score: float
    lines: float
    reason: str
    matched: tuple[str, ...] = ()
    transferable: tuple[str, ...] = ()
    priority: int = 5

    def row(self, bundled: bool) -> dict[str, Any]:
        """A row of `coverage.select_args`."""
        row: dict[str, Any] = {"rubric": self.node.rubric, "part": self.node.part, "id": self.node.id}
        if self.node.parent:
            row["parent"] = self.node.parent
            if bundled:
                row["parent_selected"] = False
        return row


@dataclass
class Plan:
    picks: list[Pick] = field(default_factory=list)
    left: list[Pick] = field(default_factory=list)  # what the library holds, scored, and the plan did not take
    missing: list[str] = field(default_factory=list)
    near: dict[str, list[str]] = field(
        default_factory=dict
    )  # asked, not said, close to what the library says: {asked: [owned]}
    asked: int = 0
    covered: int = 0
    pages: int = 1
    budget_lines: float = 0.0
    lines: float = 0.0
    hook: str = ""
    select: dict[str, Any] = field(default_factory=dict)

    @property
    def fill_estimate(self) -> int:
        return round(100 * self.lines / self.budget_lines) if self.budget_lines else 0

    @property
    def match(self) -> dict[str, Any]:
        share = self.covered / self.asked if self.asked else 1.0
        level = "strong" if share >= 0.67 else "partial" if share >= 0.34 else "weak"
        return {"level": level, "covered": self.covered, "asked": self.asked}

    def counts(self, profile: Mapping[str, Any]) -> dict[str, int]:
        """What the selection holds, by kind (read from `select`, so what a pick brings with it is counted)."""
        select, by_id = self.select, itemkinds.index(profile)
        missions = 0
        for row in select.get("experiences", ()):
            held = row["missions"]
            missions += len(by_id[row["id"]].holder["missions"]) if held == "all" else len(held)
        return {
            "experiences": len(select.get("experiences", ())),
            "missions": missions,
            "skills": sum(len(ids) for ids in select.get("pastilles", {}).values()),
            "projects": len(select.get("projets", ())),
            "education": len(select.get("formations", ())),
            "certifications": len(select.get("certifications", ())),
        }


def _lines(node: coverage.Node) -> float:
    """The printed lines of a node (an order of magnitude)."""
    text = math.ceil(len(node.label) / coverage.LINE_CHARS)
    if node.part == "missions" or node.part not in ("item", "pastilles"):
        return float(max(1, text))
    if node.part == "pastilles":
        return 0.2
    return {
        "experiences": 2.5,
        "projets": 3.5,
        "formations": 2.5,
        "certifications": 1.5,
        "competences": 1.2,
        "langues": 0.6,
        "centres_interet": 0.4,
        "competences_transversales": 1.0,
        "complements": 1.5,
    }.get(node.rubric, 1.0)


def _value(node: coverage.Node, holder: Any, structure: Mapping[str, tuple[int, int, bool]], today: date) -> int:
    """The professional value of a node, 0-100: what it weighs for a reader of a career, whatever the offer says."""
    if node.rubric == "experiences":
        base = structure[node.id if node.part == "item" else node.parent][0]
        return base if node.part == "item" else round(0.6 * base + 40 * specificity(node.label))
    if node.rubric == "projets":
        data = holder if isinstance(holder, Mapping) else {}
        return round(
            40
            + 60 * (0.4 * bool(data.get("description")) + 0.3 * bool(data.get("stack")) + 0.3 * bool(data.get("url")))
        )
    if node.rubric == "formations":
        period = parse_period(str((holder or {}).get("periode", "")), today) if isinstance(holder, Mapping) else None
        return round(50 + 50 * _recent(period, today))
    return {
        "certifications": 70,
        "langues": 60,
        "competences": 50,
        "competences_transversales": 45,
        "complements": 40,
        "centres_interet": 25,
    }.get(node.rubric, 40)


def _level(node: coverage.Node, readings: Mapping[str, int], structuring: bool) -> tuple[int, int]:
    """(level, priority): the level tells why it is there, the priority which goes first when the room runs out."""
    if readings["offer_relevance"] >= DIRECT_MIN:
        return 1, 0
    if node.rubric == "experiences" and structuring:
        return 3, 1
    if readings["transferable_relevance"] >= TRANSFER_MIN:
        return 2, 2
    if node.rubric == "projets":
        return 4, 3
    return 5, 4


def plan_for(
    profile: Mapping[str, Any],
    listed: Sequence[coverage.Node],
    *,
    offer: str = "",
    title: str = "",
    strategy: Strategy = PRESETS["balanced"],
    max_pages: int = 1,
    preferred_pages: int = 1,
    target_fill: int = 92,
    transferable: bool = True,
    important_experiences: bool = True,
    projects: bool = True,
    certifications: bool = True,
    complements: bool = True,
    today: date | None = None,
) -> Plan:
    """The first composition for a job: what to select (`Plan.select`: the arguments of `document.select`), why, what the
    offer asks that the library does not say, and an estimate of the room it takes."""
    today = today or date.today()
    by_id = itemkinds.index(profile)
    aim = offer_match.aim_of(offer, title, "")
    names = {(n.rubric, n.id): n.label for n in listed if n.part == "item"}
    structure = {
        n.id: experience_value(by_id[n.id].holder, today)
        for n in listed
        if n.rubric == "experiences" and n.part == "item" and n.id in by_id
    }
    scored: list[Pick] = []
    said: set[str] = set()
    near: set[str] = set()
    for node in listed:
        holder = by_id[node.id].holder if node.id in by_id else None
        read = offer_match.fit(node.label, aim, names.get((node.rubric, node.parent), "")) if not aim.empty else None
        readings = (
            offer_match.readings(read.parts)
            if read
            else {"offer_relevance": 0, "transferable_relevance": 0, "complementarity": 0}
        )
        if read:
            said.update(read.concepts)
            near.update(read.related)  # (names)
        value = _value(node, holder, structure, today)
        structuring = (
            node.rubric == "experiences"
            and structure.get(node.id if node.part == "item" else node.parent, (0, 0, False))[2]
        )
        level, priority = _level(node, readings, bool(structuring))
        readings["professional_value"] = value
        score = (
            strategy.offer * readings["offer_relevance"]
            + strategy.transfer * readings["transferable_relevance"]
            + strategy.value * value
            + strategy.complement * readings["complementarity"]
        )
        reason = (read.reason if read and read.reason else "") or (
            "Expérience qui structure le parcours." if level == 3 else "Apporte de la matière au CV."
        )
        scored.append(
            Pick(
                node,
                level,
                readings,
                round(score, 1),
                _lines(node),
                reason,
                read.matched if read else (),
                read.related if read else (),
                priority,
            )
        )
    plan = Plan()
    asked = [c for c in aim.weights if aim.knows(c)] if aim.offered else []
    plan.asked = len(asked)
    plan.covered = sum(1 for c in asked if c in said)
    plan.missing = [aim.names[c] for c in asked if c not in said][:10]  # asked and the profile does not say it
    for name in plan.missing:
        owned = list(dict.fromkeys(m for pick in scored if name in pick.transferable for m in pick.matched))[:2]
        if owned:
            plan.near[name] = owned  # close to something it does say: a transferable skill, never a claim

    chosen: dict[tuple[str, str], Pick] = {}

    def take(pick: Pick) -> None:
        chosen.setdefault((pick.node.part, pick.node.id), pick)

    switches = {"projets": projects, "certifications": certifications, "complements": complements}
    missions_of: dict[str, list[Pick]] = {}
    for pick in scored:
        if pick.node.part == "missions":
            missions_of.setdefault(pick.node.parent, []).append(pick)
    for pick in scored:
        rubric, part = pick.node.rubric, pick.node.part
        if not switches.get(rubric, True) or (rubric, part) == ("competences", "item"):
            continue  # (a group comes with the chips that were picked, never alone)
        if pick.level == 1 or (pick.level == 2 and transferable):
            if (rubric, part) != ("experiences", "item"):
                take(pick)
        if pick.level == 3 and (rubric, part) == ("experiences", "item") and important_experiences:
            ranked = sorted(missions_of.get(pick.node.id, ()), key=lambda m: -m.score)
            for mission in ranked[:STRUCTURING_MISSIONS]:
                mission.priority, mission.level = min(mission.priority, ESSENTIAL), 3
                take(mission)
            if not ranked:
                take(pick)
    for pick in sorted(
        (p for p in scored if p.node.rubric == "projets" and p.node.part == "item"), key=lambda p: -p.score
    )[: strategy.projects if projects else 0]:
        take(pick)
    for pick in sorted((p for p in scored if p.node.part == "pastilles"), key=lambda p: -p.score)[: strategy.skills]:
        take(pick)
    for pick in scored:
        if pick.node.part == "item" and (
            pick.node.rubric in ("formations", "langues") or (pick.node.rubric == "certifications" and certifications)
        ):
            take(pick)
    for rubric, limit in (("competences_transversales", 3), ("complements", 2), ("centres_interet", 2)):
        if switches.get(rubric, True):
            for pick in sorted((p for p in scored if p.node.rubric == rubric), key=lambda p: -p.score)[:limit]:
                take(pick)
    # pages and the room
    essential = sum(p.lines for p in chosen.values() if p.priority <= ESSENTIAL)
    pages = max(1, preferred_pages)
    while essential + HEADER_LINES > 1.1 * LINES_PER_PAGE * pages and pages < max_pages:
        pages += 1
    plan.pages = pages
    plan.budget_lines = LINES_PER_PAGE * pages * target_fill / 100
    total = HEADER_LINES + sum(p.lines for p in chosen.values())
    # too much: give back what comes last (never what the offer asks or what structures the career)
    for pick in sorted(chosen.values(), key=lambda p: (-p.priority, p.score)):
        if total <= plan.budget_lines:
            break
        if pick.priority > ESSENTIAL:
            del chosen[(pick.node.part, pick.node.id)]
            total -= pick.lines
    # too little: the best of the rest, by what each is worth for the room it takes
    with_items = {p.node.parent for p in chosen.values() if p.node.rubric == "experiences" and p.node.parent}
    pool = sorted(
        (
            p
            for p in scored
            if (p.node.part, p.node.id) not in chosen
            and p.node.part in ("item", "missions", "pastilles")
            and (p.node.rubric, p.node.part) not in (("competences", "item"), ("experiences", "item"))
            and switches.get(p.node.rubric, True)
        ),
        key=lambda p: -offer_match.space_value(round(p.score), max(1, round(p.lines))),
    )
    for pick in pool:
        if total >= plan.budget_lines:
            break
        if pick.score < FILLER_MIN or (pick.node.part == "missions" and pick.node.parent not in with_items):
            continue  # (a mission of an experience the CV does not hold would bring the experience for one line)
        take(pick)
        total += pick.lines
    plan.picks = sorted(chosen.values(), key=lambda p: (p.priority, -p.score))
    plan.left = sorted(
        (
            p
            for p in scored
            if (p.node.part, p.node.id) not in chosen
            and p.score > 0
            and (p.node.rubric, p.node.part) not in (("competences", "item"), ("experiences", "item"))
        ),
        key=lambda p: -p.score,
    )
    plan.lines = round(total, 1)
    selected_items = {(p.node.rubric, p.node.id) for p in plan.picks if p.node.part == "item"}
    rows = [
        p.row(bundled=(p.node.rubric, p.node.parent) not in selected_items)
        for p in plan.picks
        if not ((p.node.rubric, p.node.part) == ("experiences", "item") and missions_of.get(p.node.id))
    ]
    plan.select = coverage.select_args(rows)
    top = [name for pick in sorted(plan.picks, key=lambda p: -p.readings["offer_relevance"]) for name in pick.matched][
        :4
    ]
    shown = ", ".join(dict.fromkeys(top))
    plan.hook = (f"{title.strip()} — {shown}." if title.strip() else f"{shown}.") if top else ""  # no title: no guess
    return plan
