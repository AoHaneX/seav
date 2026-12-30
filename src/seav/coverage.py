"""What a CV selects out of the library, and what it leaves out (ADR 0021): counters, unused items, two CVs side by side.

Qt-free. Everything is read from `cv_manager.choices` (what the library offers) and `model.selection` (what the CV
asks for in one format), so it answers the same as the pickers do. The unit is a `Node`: one thing a CV can select, with
the item it belongs to (a mission belongs to its experience, a chip to its skill group, an acquis to its formation).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, cast

from . import cv_manager, model, offer_match

RUBRICS = {
    "experiences": "Expériences",
    "competences": "Compétences",
    "projets": "Projets",
    "formations": "Formations",
    "langues": "Langues",
    "certifications": "Certifications",
    "centres_interet": "Centres d’intérêt",
    "competences_transversales": "Compétences transversales",
    "complements": "Informations complémentaires",
}
LABEL_LENGTH = 70


@dataclass(frozen=True)
class Node:
    rubric: str  # a key of RUBRICS
    part: str  # "item", "missions", "pastilles", or the field of a sub-list (realisations, acquis, technologies…)
    id: str
    label: str
    parent: str  # the id of the item it belongs to ("" for an item)
    selected: bool

    @property
    def short(self) -> str:
        return self.label if len(self.label) <= LABEL_LENGTH else self.label[: LABEL_LENGTH - 1].rstrip() + "…"


def nodes(profile: Mapping[str, Any], cv: Mapping[str, Any], fmt: str = "graphique") -> list[Node]:
    """Every selectable thing of the library, in library order, with whether the CV selects it in `fmt`."""
    found: list[Node] = []
    offered = cv_manager.choices(profile)
    for rubric in RUBRICS:
        chosen = model.selection(cv, fmt, rubric)
        rows = (
            {str(row["id"]): row for row in chosen or () if isinstance(row, Mapping)} if rubric == "experiences" else {}
        )
        selected = set(rows) if rubric == "experiences" else {str(i) for i in chosen or ()}
        everything = chosen is None  # an optional kind without a list shows every item
        for identifier, label in offered[rubric]:
            on = everything or identifier in selected
            found.append(Node(rubric, "item", identifier, label, "", on))
            if rubric == "experiences":
                row_missions = {str(m) for m in (rows.get(identifier) or {}).get("missions", ())}
                for mission, text in cv_manager.mission_choices(profile, identifier):
                    found.append(
                        Node(
                            rubric,
                            "missions",
                            mission,
                            text,
                            identifier,
                            on and (everything or mission in row_missions),
                        )
                    )
            if rubric == "competences":
                chips = model.selection(cv, fmt, "pastilles", {}) or {}
                shown = chips.get(identifier)
                for chip, text in cv_manager.chip_choices(profile, identifier):
                    found.append(
                        Node(rubric, "pastilles", chip, text, identifier, on and (shown is None or chip in shown))
                    )
            if rubric in model.SUBLIST_SELECTIONS:
                picked = model.selection(cv, fmt, model.SUBLIST_SELECTIONS[rubric], {}) or {}
                for field, _title, items in cv_manager.sub_choices(profile, rubric, identifier):
                    found.extend(
                        Node(rubric, field, sub, text, identifier, on and sub in (picked.get(identifier) or ()))
                        for sub, text in items
                    )
    return found


def counters(profile: Mapping[str, Any], cv: Mapping[str, Any], fmt: str = "graphique") -> list[dict[str, Any]]:
    """For each rubric with something in the library: {rubric, label, chosen, total, parts: [...]}; the parts are the
    lists inside the chosen items (« Atelier Océan : missions 6/8 »), only where something is left out."""
    rows = []
    listed = nodes(profile, cv, fmt)
    for rubric, label in RUBRICS.items():
        items = [n for n in listed if n.rubric == rubric and n.part == "item"]
        if not items:
            continue
        parts = []
        for item in items:
            if not item.selected:
                continue
            groups: dict[str, list[Node]] = {}
            for node in listed:
                if node.rubric == rubric and node.parent == item.id:
                    groups.setdefault(node.part, []).append(node)
            for part, members in groups.items():
                if any(not m.selected for m in members):
                    parts.append(
                        {
                            "item": item.short,
                            "part": part,
                            "chosen": sum(m.selected for m in members),
                            "total": len(members),
                        }
                    )
        rows.append(
            {
                "rubric": rubric,
                "label": label,
                "chosen": sum(i.selected for i in items),
                "total": len(items),
                "parts": parts,
            }
        )
    return rows


def unused(
    profile: Mapping[str, Any], cv: Mapping[str, Any], fmt: str = "graphique", limit: int = 12
) -> dict[str, dict[str, Any]]:
    """What the library has that the CV does not print, by rubric: items left out, then (for the items it prints) the
    missions, chips and sub-items left out. At most `limit` of each list; `more` says how many were cut."""
    listed = nodes(profile, cv, fmt)
    selected_items = {(n.rubric, n.id) for n in listed if n.part == "item" and n.selected}
    result: dict[str, dict[str, Any]] = {}
    for rubric, label in RUBRICS.items():
        left_out = [n for n in listed if n.rubric == rubric and n.part == "item" and not n.selected]
        inside = [
            n
            for n in listed
            if n.rubric == rubric and n.part != "item" and not n.selected and (rubric, n.parent) in selected_items
        ]
        if not left_out and not inside:
            continue
        entry: dict[str, Any] = {"label": label}
        if left_out:
            entry["items"] = [{"id": n.id, "label": n.short} for n in left_out[:limit]]
            if len(left_out) > limit:
                entry["more_items"] = len(left_out) - limit
        if inside:
            grouped: dict[str, list[dict[str, str]]] = {}
            for node in inside[:limit]:
                grouped.setdefault(f"{node.parent}/{node.part}", []).append({"id": node.id, "label": node.short})
            entry["inside"] = grouped
            if len(inside) > limit:
                entry["more_inside"] = len(inside) - limit
        result[rubric] = entry
    return result


# What a reader values most first: the missions of the experiences the CV prints, then whole experiences, projects, chips,
# skills, formations, certifications, then the rest (languages, transferable skills, extras, interests).
SUGGEST_ORDER = {
    ("experiences", "missions"): 0,
    ("experiences", "item"): 1,
    ("projets", "item"): 2,
    ("competences", "pastilles"): 3,
    ("competences", "item"): 4,
    ("formations", "item"): 5,
    ("certifications", "item"): 6,
    ("langues", "item"): 8,
    ("competences_transversales", "item"): 9,
    ("complements", "item"): 10,
    ("centres_interet", "item"): 11,
}
ROOM_HINT_MM = 25  # below this, a CV has no room worth filling
PAGE_USABLE_MM = 240  # the height of a column of a page, to turn lines into a share of the page (an estimate)
LINE_CHARS = 90  # characters of a printed line of a mission (an order of magnitude)
LINE_MM = 4.0  # height of one printed line, in mm (the same order of magnitude)
HEADED = ("experiences", "projets", "formations", "certifications")  # an item of these has a title line and dates


Candidate = tuple[
    int, Node, int, offer_match.Fit | None
]  # position, the node, its printed lines (an estimate), its fit
KIND_BONUS = {0: 6.0, 1: 4.0, 2: 3.0, 3: 2.0, 4: 2.0, 5: 2.0, 6: 1.0}  # `SUGGEST_ORDER` as a small habit, not a rule
REPEAT_PENALTY = 30.0  # a pick that says what a better one already says is worth this much less (share of its concepts)
TYPE_NAMES = {"missions": "mission", "pastilles": "chip"}
RUBRIC_TYPES = {
    "experiences": "experience",
    "competences": "skill",
    "projets": "project",
    "formations": "formation",
    "certifications": "certification",
    "langues": "language",
    "centres_interet": "interest",
    "competences_transversales": "transferable_skill",
    "complements": "extra",
}


def suggest(
    profile: Mapping[str, Any],
    cv: Mapping[str, Any],
    fmt: str = "graphique",
    room_mm: float | None = None,
    limit: int = 8,
    offer: str = "",
    min_relevance: int = 0,
) -> dict[str, Any]:
    """What the library could add to a CV, best first: {rubric, type, label, part, id, parent, lines (an estimate), fits}.
    Nothing is added: the person chooses, then `select_args` gives what `document.select` takes. The lists inside an item
    (réalisations, acquis…) are offered only when the CV already chooses them one by one.

    The order is a score you can read (`offer_match`, ADR 0026): how much the item answers the job `offer` (or, without
    one, the CV's own title and what it prints), what it only comes near, what it adds that the CV does not say, what it
    would repeat, and what it costs in lines; the kind of item is a small habit (the missions of what is printed first),
    never a rule. Each pick lowers the worth of those that say the same. `min_relevance` leaves out what answers less (an
    offer: nothing is exempt; without one, the missions of what the CV already prints stay: they strengthen it). With room
    given, `fits` is true for what still fits after the better ones, so a small item can follow one that did not."""
    listed = nodes(profile, cv, fmt)
    selected_items = {(n.rubric, n.id) for n in listed if n.part == "item" and n.selected}
    names = {(n.rubric, n.id): n.label for n in listed if n.part == "item"}
    explicit = {rubric: model.selection(cv, fmt, field, {}) or {} for rubric, field in model.SUBLIST_SELECTIONS.items()}
    printed = " ".join(n.label for n in listed if n.selected and n.part in ("item", "pastilles"))
    aim = offer_match.aim_of(offer, str(cv.get("titre", "")), printed)
    found: list[Candidate] = []
    for position, node in enumerate(listed):
        if node.selected:
            continue
        inside = node.part != "item"
        # The whole library is searched, whatever the CV selects (ADR 0027): a skill or a mission of an item the CV does not
        # print yet is offered with its item (the answer says `parent_selected: false`, `select_args` adds the item).
        bundled = inside and (node.rubric, node.parent) not in selected_items
        if (
            inside
            and not bundled
            and node.part not in ("missions", "pastilles")
            and not explicit.get(node.rubric, {}).get(node.parent)
        ):
            continue
        rank = SUGGEST_ORDER.get((node.rubric, node.part), 7)
        lines = max(1, math.ceil(len(node.label) / LINE_CHARS)) + (
            2 if (node.part == "item" or bundled) and node.rubric in HEADED else 1 if bundled else 0
        )
        read = offer_match.fit(node.label, aim, names.get((node.rubric, node.parent), "")) if not aim.empty else None
        exempt = rank == 0 and not aim.offered
        if read is not None and read.relevance < min_relevance and not exempt:
            continue
        found.append((position, node, lines, read))
    unprinted = {(n.rubric, n.id) for n in listed if n.part == "item" and not n.selected}
    pool, chosen = list(found), cast(list[Candidate], [])
    said: set[str] = set()

    def worth(row: Candidate) -> tuple[float, int]:
        position, node, lines, read = row
        bonus = KIND_BONUS.get(SUGGEST_ORDER.get((node.rubric, node.part), 7), 0.0)
        repeated = REPEAT_PENALTY * offer_match.overlap(read.concepts, said) if read else 0.0
        return offer_match.space_value(read.relevance if read else 0, lines, bonus) - repeated, -position

    while pool and len(chosen) < limit:
        best = max(pool, key=worth)
        pool.remove(best)
        chosen.append(best)
        said.update(best[3].concepts if best[3] else ())
    budget = None if room_mm is None else int(room_mm // LINE_MM)
    used, rows = 0, []
    for _position, node, lines, read in chosen:
        row: dict[str, Any] = {
            "rubric": node.rubric,
            "type": TYPE_NAMES.get(node.part) or RUBRIC_TYPES.get(node.rubric, node.rubric),
            "label": node.short,
            "part": node.part,
            "id": node.id,
            "lines": lines,
            "estimated_lines": lines,
            "impact_pct": max(1, round(lines * LINE_MM / PAGE_USABLE_MM * 100)),
        }
        if read is not None:
            row["relevance"] = read.relevance
            row["matched_keywords"] = list(read.matched)
            if read.related:
                row["related_keywords"] = list(read.related)
            row["reason"] = read.reason or "Ne parle d’aucun point demandé."
            row["confidence"] = read.confidence
            row["score_parts"] = dict(read.parts)
            if (
                aim.offered
            ):  # the readings kept apart (ADR 0027): the offer's, the transferable, what it adds, the title's
                row.update(offer_match.readings(read.parts))
                row["matched_offer_keywords"] = list(read.matched)
                row["transferable_skills"] = list(read.related)
                if read.title:
                    row["matched_title_keywords"] = list(read.title)  # said by the CV's title, not asked by the offer
        if node.parent:
            row["parent"] = node.parent
            row["parent_label"] = names.get((node.rubric, node.parent), "")
            if (node.rubric, node.parent) in unprinted:
                row["parent_selected"] = False  # the item comes with it: select_args adds it
        if budget is not None:
            row["fits"] = used + lines <= budget
            used += lines if row["fits"] else 0
        rows.append(row)
    return {"room_lines": budget, "total": len(found), "items": rows}


def select_args(picks: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The arguments of `document.select` (`mode: add`) that add these suggestions: rows of `suggest`, as they are."""
    args: dict[str, Any] = {}
    experiences: dict[str, list[str] | str] = {}
    bring: list[tuple[str, str]] = []  # (rubric, item) of the picks inside an item the CV does not print yet
    for row in picks:
        if row.get("parent_selected") is False and row["part"] != "missions":
            bring.append((row["rubric"], row["parent"]))
        rubric, part, identifier, parent = row["rubric"], row["part"], row["id"], row.get("parent", "")
        if part == "item" and rubric == "experiences":
            experiences[identifier] = "all"
        elif part == "item":
            args.setdefault(rubric, []).append(identifier)
        elif part == "missions":
            if experiences.get(parent) != "all":
                experiences.setdefault(parent, []).append(identifier)  # type: ignore[union-attr]
        elif part == "pastilles":
            args.setdefault("pastilles", {}).setdefault(parent, []).append(identifier)
        else:
            args.setdefault("details", {}).setdefault(parent, []).append(identifier)
    for group in args.get("competences", ()):  # a group picked as a whole says all its chips: no restriction left
        args.get("pastilles", {}).pop(group, None)
    for rubric, item in bring:  # (after: a group brought by its chips keeps only the chips asked)
        if item not in args.setdefault(rubric, []):
            args[rubric].append(item)
    if not args.get("pastilles", True):
        del args["pastilles"]
    if experiences:
        args["experiences"] = [{"id": key, "missions": value} for key, value in experiences.items()]
    return args


def compare(first: list[Node], second: list[Node], limit: int = 12) -> dict[str, Any]:
    """Two CVs side by side: per rubric, what only the first prints, what only the second prints, what both print.
    The nodes must come from the same library (ids are the same)."""
    on_first = {(n.rubric, n.part, n.id): n for n in first if n.selected}
    on_second = {(n.rubric, n.part, n.id): n for n in second if n.selected}
    rubrics: dict[str, dict[str, Any]] = {}
    for rubric, label in RUBRICS.items():
        only_a = [n for k, n in on_first.items() if k[0] == rubric and k not in on_second]
        only_b = [n for k, n in on_second.items() if k[0] == rubric and k not in on_first]
        both = sum(1 for k in on_first if k[0] == rubric and k in on_second)
        if only_a or only_b or both:
            rubrics[rubric] = {
                "label": label,
                "both": both,
                "only_first": [n.short for n in only_a[:limit]]
                + ([f"… +{len(only_a) - limit}"] if len(only_a) > limit else []),
                "only_second": [n.short for n in only_b[:limit]]
                + ([f"… +{len(only_b) - limit}"] if len(only_b) > limit else []),
            }
    return rubrics
