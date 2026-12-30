"""document.diagnose, suggest, improve, restore, verify and render: an assistant that reads, improves and checks a CV
(ADR 0025). Every rule is in `diagnose`, `coverage`, `density` and `optimize`, shared with the window; this file only
puts them behind the API, with the guards an assistant needs: nothing is applied unless asked (`apply: true`), the state
before is a backup (`document.restore`), what must not change is checked after the work (theme, colours, fonts, banner,
content), and a result that is worse than the start is reported and never written. No model of any kind is called.
"""

from __future__ import annotations

import copy
import dataclasses
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .. import (
    appearance_model,
    backups,
    checks,
    coverage,
    density,
    diagnose,
    engine,
    fidelity,
    fill,
    model,
    offer_match,
    progress,
    suivi,
)
from .agent import op
from .core import ApiError, Args, Call, NeedsConfirmation, Session, resolve_inside
from .ops_check import _theme
from .ops_document import _apply_select, _cv_profile
from .ops_layout import GOAL_ALIASES, PRIORITY_ALIASES, _confirm_replacing, _undo, backup_cv

DETAILS = ("ids", "summary", "full")
MODES = (
    "layout",
    "enrich",
    "full",
)  # 1: layout only | 2: + items of the library | 3: + take out what the offer does not need
LOCKS = ("theme", "layout", "colors", "fonts", "banner", "content", "pages")
SKIPPED = {"check.depasse-pages", "check.page-dense", "check.texte-petit"}  # said by the layout rules already
MAX_CVS = 30
MAX_RENDER_PAGES = 4
ROOM_USED = 0.85  # the share of the room left that a round of additions may take (a line estimate is not a measure)
MIN_RELEVANCE = 25  # with an offer, the items that say nothing about it are left out of the additions
TOLERANCE = 1  # points of fill: under it, nothing has progressed
SHARES = (1.0, 0.5, 0.25)  # the part of the room a round of additions takes: the whole, then fewer when it overflows


# ------------------------------------------------------------------------------------------------ arguments


def _formats(args: Args) -> list[str]:
    formats = args.strings("formats", limit=2)
    unknown = [item for item in formats if item not in model.FORMATS]
    if unknown:
        raise ApiError(
            "invalid_input", f"Format(s) inconnu(s) : {', '.join(unknown)} (au choix : {', '.join(model.FORMATS)})."
        )
    return list(dict.fromkeys(formats)) or list(model.FORMATS)


def _own_format(cv: Mapping[str, Any]) -> str:
    return "ats" if cv["template"] == "ats.html" else "graphique"


def _cv_ids(session: Session, args: Args) -> list[str]:
    """`cv`, `cvs` or `all: true`: the CVs a read concerns."""
    if args.flag("all"):
        found = list(session.work.cvs)
    elif args.has("cvs"):
        found = args.strings("cvs", limit=MAX_CVS)
    else:
        found = [args.text("cv", required=True, limit=64)]
    missing = [item for item in found if item not in session.work.cvs]
    if missing:
        raise ApiError("not_found", f"Aucun CV « {missing[0]} » (disponibles : {', '.join(session.work.cvs)}).")
    if len(found) > MAX_CVS:
        raise ApiError("invalid_input", f"{MAX_CVS} CV au plus par appel : faites-en plusieurs.")
    return list(dict.fromkeys(found))


# ------------------------------------------------------------------------------------------------ reading a CV


def _fill_of(measures: Mapping[str, Any] | None, fmt: str) -> fill.Fill | None:
    row = (measures or {}).get(fmt)
    measure = row.get("measure") if row else None
    return measure.fill if measure is not None else None


def _values(cv: Mapping[str, Any], fmt: str) -> dict[str, float]:
    return dict(appearance_model.effective(cv.get("apparence"), fmt)["densite"])


def _spacing(cv: Mapping[str, Any], fmt: str) -> int:
    values = _values(cv, fmt)
    return round(max(values.get(key, 100) for key in ("rubriques", "experiences", "missions")))


def _available(profile: Mapping[str, Any], cv: Mapping[str, Any], fmt: str) -> dict[str, int]:
    """What the library still holds that the CV does not print, by kind (zero left out)."""
    listed = coverage.nodes(profile, cv, fmt)
    printed = {(n.rubric, n.id) for n in listed if n.part == "item" and n.selected}
    out = {"missions": 0, "skills": 0, "experiences": 0, "projects": 0, "certifications": 0, "formations": 0}
    for node in listed:
        if node.selected:
            continue
        if node.part == "missions" and ("experiences", node.parent) in printed:
            out["missions"] += 1
        elif node.rubric == "competences" and (
            node.part == "item" or node.part == "pastilles" and ("competences", node.parent) in printed
        ):
            out["skills"] += 1
        elif node.part == "item":
            key = {"experiences": "experiences", "projets": "projects", "certifications": "certifications"}.get(
                node.rubric, "formations" if node.rubric == "formations" else ""
            )
            if key:
                out[key] += 1
    return {key: value for key, value in out.items() if value}


NOT_REQUESTED, MEASURED, REFUSED, PARTIAL = "not_requested", "measured", "refused", "partial"
FAILURE_STATUS = {"render_engine_unavailable": "unavailable", "timeout": "timeout", "render_failed": "failed"}


def _status(measures: Mapping[str, Any] | None, fmt: str) -> dict[str, Any]:
    """What became of the print of one format: `measurement_status` (measured | not_requested | unavailable | timeout |
    failed | refused: the engine turned the CV itself down, a verdict about its content), and the `reason` of a failure."""
    if measures is None:
        return {"measurement_status": NOT_REQUESTED}
    row = measures.get(fmt) or {}
    if _fill_of(measures, fmt) is not None:
        return {"measurement_status": MEASURED}
    reason = row.get("reason") or ""
    if not reason:
        return {"measurement_status": REFUSED}
    return {"measurement_status": FAILURE_STATUS.get(reason, "failed"), "reason": reason}


def _overall(states: Mapping[str, Mapping[str, Any]]) -> str:
    found = {state["measurement_status"] for state in states.values()}
    if len(found) == 1:
        return found.pop()
    return PARTIAL if MEASURED in found else next(iter(found - {MEASURED}), NOT_REQUESTED)


def _state(
    profile: Mapping[str, Any],
    cv: Mapping[str, Any],
    formats: Sequence[str],
    measures: Mapping[str, Any] | None,
    theme: str,
    target: int | None,
) -> tuple[list[diagnose.Issue], dict[str, Any]]:
    """The issues of a CV and its figures, from `measures` (the real prints, None: the settings alone). A print that
    could not be made says so (`measurement`) and leaves its figures empty: it is never read as an empty or a full page."""
    issues: list[diagnose.Issue] = []
    figures: dict[str, Any] = {
        "pages": {},
        "fill": {},
        "columns": {},
        "font_pt": {},
        "spacing_pct": {},
        "font_measured_pt": {},
        "measurement": {},
    }
    wanted = target or density.target_of((cv.get("apparence") or {}).get("densite"))
    empty = diagnose.is_empty(profile, cv, formats[0])
    room: bool | None = None
    for fmt in formats:
        read = _fill_of(measures, fmt)
        figures["font_pt"][fmt] = checks.effective_text_size(cv, fmt, theme)
        figures["spacing_pct"][fmt] = _spacing(cv, fmt)
        state = figures["measurement"][fmt] = _status(measures, fmt)
        status = state["measurement_status"]
        if read is None and status not in (NOT_REQUESTED, REFUSED):
            figures["pages"][fmt] = figures["fill"][fmt] = None
            message = (measures or {}).get(fmt, {}).get("message") or "Le moteur PDF n’a pas imprimé ce format."
            issues.append(diagnose.unmeasured(fmt, status, state["reason"], message))
        elif read is None and status == REFUSED:
            message = (measures or {}).get(fmt, {}).get("message") or "Le moteur PDF n’a pas imprimé ce format."
            issues.append(
                diagnose.Issue(
                    "layout.unprintable", diagnose.ERROR, "Impression impossible", message, fmt, (), ("fix_selection",)
                )
            )
            continue
        if not empty:  # an empty CV has nothing to lay out: "underfilled" would only say it is empty
            issues += diagnose.of_format(cv, fmt, read, theme, target)
        if read is not None:
            figures["pages"][fmt], figures["fill"][fmt] = read.pages, read.percent
            measured_text = (measures or {}).get(fmt, {}).get("measure")
            if measured_text is not None and measured_text.fonts.get("texte"):
                figures["font_measured_pt"][fmt] = measured_text.fonts["texte"]
            if len(read.columns) > 1:
                figures["columns"][fmt] = [round(share * 100) for _name, share in read.columns]
            room = bool(room) or (read.ratio < wanted / 100 - diagnose.UNDER_TARGET and read.level != fill.OVER)
    seen: dict[str, diagnose.Issue] = {}
    for fmt in formats:
        for issue in diagnose.content(profile, cv, fmt, room=room):
            first = seen.get(issue.id)
            if first is None:
                seen[issue.id] = issue
            elif first.format and first.format != issue.format and first.items == issue.items:
                seen[issue.id] = dataclasses.replace(first, format="")  # the same for both formats: said once
    if empty:
        issues.append(diagnose.empty())
    issues += seen.values()
    html = checks.ats_html(profile, cv, theme)
    findings = checks.check_cv(
        profile,
        cv,
        theme=theme,
        measurements={fmt: row["measure"] for fmt, row in (measures or {}).items() if row.get("measure") is not None},
        html={"ats": html} if html else None,
        example=progress.starter_example(),
    )
    issues += (item for item in diagnose.from_findings(findings) if item.id.split(":")[0] not in SKIPPED)
    return diagnose.ordered(issues), figures


def _short(issue: diagnose.Issue) -> str:
    """The id an assistant lists: the rule, and the format when it concerns one only."""
    return f"{issue.id}:{issue.format}" if issue.format and ":" not in issue.id else issue.id


def _row(
    cv_id: str,
    cv: Mapping[str, Any],
    profile: Mapping[str, Any],
    formats: Sequence[str],
    issues: Sequence[diagnose.Issue],
    figures: dict[str, Any],
    detail: str,
) -> dict[str, Any]:
    """One CV as the answer tells it: the figures an assistant decides from, then its issues (more or less told)."""
    row: dict[str, Any] = {"cv": cv_id, "needs_work": diagnose.needs_work(issues)}
    row["measurement_status"] = _overall(figures["measurement"])
    if row["measurement_status"] != MEASURED:
        row["measurement"] = figures["measurement"]
    for key in ("pages", "fill", "columns", "font_pt", "font_measured_pt", "spacing_pct"):
        if figures[key]:
            row[key] = figures[key]
        elif key in ("pages", "fill"):
            row[key] = None  # not measured: null, never 0 % or a full page
    row["font_source"] = {fmt: "measured" if fmt in figures["font_measured_pt"] else "configured" for fmt in formats}
    row["issues"] = [issue.as_dict(detail) if detail != "ids" else _short(issue) for issue in issues]
    if detail == "full":
        row["name"] = cv.get("nom") or cv_id
        row["library"] = cv["langue"]
        row["title"] = cv.get("titre", "")
    if available := _available(profile, cv, formats[0]):
        row["available"] = available
    return row


def _prints(
    root: Path, cv_id: str, profile: Mapping[str, Any], cv: Mapping[str, Any], formats: Sequence[str], **more: Any
) -> dict[str, Any]:
    """`rendering.measure_cv` that never raises for a print that failed: the row says so (`reason`)."""
    from . import rendering

    try:
        return rendering.measure_cv(root, cv_id, profile, cv, list(formats), flow=True, **more)
    except ApiError as error:
        if error.code != "internal":
            raise
        # the engine never answered: the print failed, which says nothing about the CV
        return {fmt: {"measure": None, "ok": False, "message": error.message, "reason": "timeout"} for fmt in formats}


def _measure(
    call: Call, cv_id: str, profile: Mapping[str, Any], cv: Mapping[str, Any], formats: Sequence[str], **more: Any
) -> dict[str, Any]:
    return _prints(call.root, cv_id, profile, cv, formats, **more)


@op("document.diagnose")
def document_diagnose(call: Call) -> dict[str, Any]:
    """What is wrong or could be better in one CV (`cv`), several (`cvs`) or all of them (`all: true`), by rules, from a
    real print unless `measure: false` (then the settings alone are judged: no page figure, no fill). Per CV: `pages`,
    `fill` (%, last page), `columns` (main, side), `font_pt`, `spacing_pct` (the widest gap setting), `available` (what the
    library could still add), `issues` with a stable id (`layout.underfilled`, `layout.unbalanced_columns`,
    `content.experience_thin`…): `detail` ids | summary (default: id, severity, title) | full (message, items, actions,
    `auto`: `document.improve` can do it alone, figures). Severity: error (certain) | recommendation (editorial) |
    suggestion (an option). Several CVs: only those that need work are listed (`only_issues: false`: all), the others in
    `clean`. `formats` (default both), `target_fill` (default: the CV's own)."""
    args = call.args
    session = call.read()
    wanted = _cv_ids(session, args)
    formats = _formats(args)
    detail = args.choice("detail", DETAILS, default="summary")
    measure = args.flag("measure", True)
    target = args.integer("target_fill", low=density.TARGET_MIN, high=density.TARGET_MAX)
    many = args.flag("all") or args.has("cvs")
    only = args.flag("only_issues", many)
    args.finish()
    theme = _theme(session)
    jobs = [
        (cv_id, copy.deepcopy(session.work.cvs[cv_id]), copy.deepcopy(_cv_profile(session, session.work.cvs[cv_id])))
        for cv_id in wanted
    ]
    call.close()  # the prints take seconds: the lock is not held meanwhile
    rows: list[dict[str, Any]] = []
    for cv_id, cv, profile in jobs:
        measures = _measure(call, cv_id, profile, cv, formats) if measure else None
        issues, figures = _state(profile, cv, formats, measures, theme, target)
        rows.append(_row(cv_id, cv, profile, formats, issues, figures, detail))
    if not many:
        return {**rows[0], "measured": measure, "formats": formats}
    shown = [row for row in rows if row["needs_work"] or not only]
    result: dict[str, Any] = {"checked": len(rows), "measured": measure, "formats": formats, "cvs": shown}
    if only:
        result["clean"] = [row["cv"] for row in rows if not row["needs_work"]]
    return result


# ------------------------------------------------------------------------------------------------ suggestions


def _pending_ok(args: Args) -> tuple[bool, bool]:
    """(offer what waits for a person too, a draft): `include_pending`, `draft_mode` (a draft: the pending items are
    offered, the answer says it is one), `confirmed_only` (default true: only what a person confirmed is offered)."""
    only, include, draft = args.flag("confirmed_only", True), args.flag("include_pending"), args.flag("draft_mode")
    if args.has("confirmed_only") and only and (include or draft):
        raise ApiError(
            "invalid_input",
            "confirmed_only: true contredit include_pending et draft_mode : choisissez l’un ou l’autre.",
        )
    return include or draft or not only, draft


PENDING_TEXT = "{n} information{s} pertinente{s} {est} disponible{s} dans votre profil, mais {elle} nécessite{t} encore une confirmation."


def _pending_message(count: int) -> str:
    many = count > 1
    return PENDING_TEXT.format(
        n=count,
        s="s" if many else "",
        est="sont" if many else "est",
        elle="elles" if many else "elle",
        t="nt" if many else "",
    )


def _candidates(
    profile: Mapping[str, Any],
    cv: Mapping[str, Any],
    fmt: str,
    room_mm: float | None,
    offer: str,
    limit: int,
    pending: bool = False,
) -> dict[str, Any]:
    """`coverage.suggest` for an offer, as the CV may use it: what a person confirmed (`confirmed: true`), and only with
    `pending` what waits for one (to confirm, to translate: it would block the final export), each marked with its
    `status` and `origin`. What was held back is counted (`held`) so that it can be said, never offered."""
    waiting = {row["id"]: row for row in suivi.pending(profile)}
    found = coverage.suggest(profile, cv, fmt, room_mm, limit * 3, offer, MIN_RELEVANCE if offer.strip() else 0)
    rows, held = [], 0
    for row in found["items"]:
        # a pick inside an item the CV does not print yet brings the item: if that one waits, so does the pick
        entry = waiting.get(row["id"]) or (waiting.get(row["parent"]) if row.get("parent_selected") is False else None)
        if entry is None:
            rows.append({**row, "confirmed": True, "status": "confirmed"})
        elif pending:
            rows.append(
                {
                    **row,
                    "confirmed": False,
                    "to_confirm": True,
                    "status": "to_translate" if entry["statut"] == suivi.TO_TRANSLATE else "to_confirm",
                    "origin": entry.get("origine", ""),
                }
            )
        else:
            held += 1
    return {**found, "items": rows[:limit], "held": held}


@op("document.suggest")
def document_suggest(call: Call) -> dict[str, Any]:
    """What the library could add to a CV, best first, each choosable alone: {rubric, type, label, id, parent, lines,
    impact_pct (of the page, an estimate), relevance (0-100: how much it answers `offer`, or the CV's own title and what it
    prints, without one), matched_keywords (what it says that the offer asks), related_keywords (what it only comes near:
    never a claim of mastery), reason, confidence, score_parts (direct, transferable, complementarity, redundancy), fits
    (in the room left), confirmed}. Local and deterministic: no model. Items that wait for confirmation or translation are
    not offered (`pending_relevant` says how many relevant ones are held back); `include_pending: true` (or `draft_mode`, a
    draft) offers them marked `to_confirm`, with their `status` and `origin`: nothing is ever confirmed here. Nothing is
    added: `select` holds the arguments of `document.select` that add the ones that fit. `format` (default: the CV's
    own), `offer` (the text of a job offer: what does not answer it is left out), `limit` (default 6), `measure: false`
    skips the print (no room figure, no `fits`)."""
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    fmt = args.choice("format", model.FORMATS, default=_own_format(cv))
    offer = args.text("offer", limit=6000)
    limit = args.integer("limit", default=6, low=1, high=20) or 6
    measure = args.flag("measure", True)
    pending, draft = _pending_ok(args)
    args.finish()
    profile = copy.deepcopy(_cv_profile(session, cv))
    snapshot = copy.deepcopy(cv)
    call.close()
    room: float | None = None
    figures: dict[str, Any] = {}
    if measure:
        measures = _measure(call, cv_id, profile, snapshot, [fmt])
        read = _fill_of(measures, fmt)
        figures["measurement_status"] = _status(measures, fmt)["measurement_status"]
        if read is not None:
            room = read.remaining_mm if read.pages <= read.max_pages else 0.0
            figures |= {"fill": read.percent, "pages": read.pages, "room_mm": round(room)}
    else:
        figures["measurement_status"] = NOT_REQUESTED
    found = _candidates(profile, snapshot, fmt, room, offer, limit, pending)
    fitting = [row for row in found["items"] if row.get("fits")]
    result = {
        "cv": cv_id,
        "format": fmt,
        **figures,
        "total": found["total"],
        "items": found["items"],
        "select": {**coverage.select_args(fitting), "mode": "add", "layout": fmt} if fitting else None,
        "how": "À proposer à la personne : document.select (mode add) avec « select », puis document.fill ou document.improve pour recaler la mise en page.",
    }
    if found["held"]:
        result["pending_relevant"] = found["held"]
        result["message"] = _pending_message(found["held"])
    if draft:
        result["draft"] = True
    if offer.strip() and not found["items"] and not found["held"]:
        result["message"] = "Rien dans la bibliothèque ne répond à cette offre."
    return result


# ------------------------------------------------------------------------------------------------ improvement


@dataclasses.dataclass
class Plan:
    mode: str
    goal: str
    formats: list[str]
    target: int | None
    classic: bool
    offer: str
    locks: frozenset[str]
    iterations: int
    pending: bool = False  # the items that wait for a person may be added too (marked « à confirmer »)
    min_pt: float | None = None  # the running text may not go below / above these sizes (None: automatic)
    max_pt: float | None = None
    keep: frozenset[str] = frozenset()  # ids that a removal never takes (what structures a career, what the offer asks)


def _frozen(cv: Mapping[str, Any], content: bool) -> dict[str, Any]:
    """What `improve` must leave as it is: everything but the density and the page limit (and, when it may add items,
    the selections)."""
    kept = {key: copy.deepcopy(value) for key, value in cv.items() if key not in ("max_pages", "apparence")}
    if content:
        kept.pop("formats", None)
    kept["apparence"] = {k: copy.deepcopy(v) for k, v in (cv.get("apparence") or {}).items() if k != "densite"}
    return kept


def _snapshot(
    cv: Mapping[str, Any], formats: Sequence[str], measures: Mapping[str, Any] | None, theme: str
) -> dict[str, Any]:
    """The figures that tell how a CV reads, for the before and after of an improvement."""
    out: dict[str, Any] = {"font_pt": {}, "spacing_pct": {}, "line_pct": {}, "fill": {}, "pages": {}}
    for fmt in formats:
        out["font_pt"][fmt] = checks.effective_text_size(cv, fmt, theme)
        out["spacing_pct"][fmt] = _spacing(cv, fmt)
        out["line_pct"][fmt] = round(_values(cv, fmt).get("interligne", 100))
        read = _fill_of(measures, fmt)
        if read is not None:
            out["fill"][fmt], out["pages"][fmt] = read.percent, read.pages
    return out


def _worse(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    plan: Plan,
    target: int,
    limit: int,
    *,
    strict_pages: bool = False,
) -> list[str]:
    """Why the result is worse than the start, in one sentence each (empty: it is not worse)."""
    reasons: list[str] = []
    for fmt in plan.formats:
        if fmt not in after["pages"] or fmt not in before["pages"]:
            continue
        held = before["pages"][fmt] <= limit
        if after["pages"][fmt] > (before["pages"][fmt] if strict_pages else max(limit, before["pages"][fmt])):
            reasons.append(f"{fmt} : {after['pages'][fmt]} pages au lieu de {before['pages'][fmt]}")
        elif held and after["font_pt"][fmt] < before["font_pt"][fmt] - 0.1:
            reasons.append(f"{fmt} : le texte a diminué ({before['font_pt'][fmt]} → {after['font_pt'][fmt]} pt)")
        elif held and abs(after["fill"][fmt] - target) > abs(before["fill"][fmt] - target) + TOLERANCE:
            reasons.append(
                f"{fmt} : le remplissage s’éloigne de la cible ({before['fill'][fmt]} → {after['fill'][fmt]} %)"
            )
    return reasons


def _additions(
    profile: dict[str, Any],
    work: dict[str, Any],
    plan: Plan,
    measures: Mapping[str, Any],
    target: int,
    share: float = 1.0,
) -> list[dict[str, Any]]:
    """Add to `work` the items of the library that fit the room each format has left: the `select` calls made."""
    done: list[dict[str, Any]] = []
    for fmt in plan.formats:
        read = _fill_of(measures, fmt)
        if read is None or read.pages > read.max_pages or read.ratio >= target / 100 - diagnose.UNDER_TARGET / 2:
            continue
        found = _candidates(profile, work, fmt, read.remaining_mm * ROOM_USED * share, plan.offer, 12, plan.pending)
        fitting = [row for row in found["items"] if row.get("fits")]
        if not fitting:
            continue
        payload = {**coverage.select_args(fitting), "mode": "add", "layout": fmt}
        _apply_select(profile, work, Args(payload))
        done.append(
            {
                "select": payload,
                "labels": [
                    f"{row['rubric']} › {row['label']}{' (à confirmer)' if row.get('to_confirm') else ''}"
                    for row in fitting
                ],
            }
        )
    return done


def _told(things: Mapping[str, Sequence[str]], formats: Sequence[str]) -> list[str]:
    """The things added (or taken out) once each, with the formats they concern when it is not all of them."""
    return [
        label if set(where) >= set(formats) else f"{label} [{', '.join(dict.fromkeys(where))}]"
        for label, where in things.items()
    ]


def _parent_label(listed: Sequence[coverage.Node], node: coverage.Node) -> str:
    return next((n.label for n in listed if n.part == "item" and n.rubric == node.rubric and n.id == node.parent), "")


def _removals(profile: dict[str, Any], work: dict[str, Any], plan: Plan, fmt: str, count: int) -> dict[str, Any] | None:
    """Take the `count` least relevant things the CV prints out of `work` (the library is never touched): missions and
    chips first, then whole items of the kinds that are only a complement. None: nothing is left to take out."""
    listed = coverage.nodes(profile, work, fmt)
    printed = " ".join(n.label for n in listed if n.selected and n.part in ("item", "pastilles"))
    aim = offer_match.aim_of(plan.offer, str(work.get("titre", "")), printed)
    pool = [
        n
        for n in listed
        if n.selected
        and n.id not in plan.keep
        and (
            n.part in ("missions", "pastilles")
            or (n.part == "item" and n.rubric in ("projets", "certifications", "centres_interet"))
        )
    ]
    scored = {(n.part, n.id): offer_match.fit(n.label, aim, _parent_label(listed, n)).relevance for n in pool}
    ranked = sorted(pool, key=lambda n: (scored[n.part, n.id], -listed.index(n)))
    picks = [n for n in ranked if scored[n.part, n.id] == 0][:count]
    if not picks:
        return None
    payload: dict[str, Any] = {"mode": "remove", "layout": fmt}
    experiences: dict[str, list[str]] = {}
    for node in picks:
        if node.part == "missions":
            experiences.setdefault(node.parent, []).append(node.id)
        elif node.part == "pastilles":
            payload.setdefault("pastilles", {}).setdefault(node.parent, []).append(node.id)
        else:
            payload.setdefault(node.rubric, []).append(node.id)
    if experiences:
        payload["experiences"] = [{"id": key, "missions": ids} for key, ids in experiences.items()]
    _apply_select(profile, work, Args(payload))
    return {"select": payload, "labels": [f"{n.rubric} › {n.short}" for n in picks]}


VERDICT_OF_REASON = {
    "render_engine_unavailable": "render_unavailable",
    "timeout": "timeout",
    "render_failed": "measurement_failed",
}
REFUSAL_TEXT = {
    "render_unavailable": "Le moteur de rendu PDF est indisponible.",
    "timeout": "La mesure du CV a pris trop de temps.",
    "measurement_failed": "La mesure du CV a échoué.",
}
# what remains possible without a print: judging the content, looking for what to add, reading the layout settings
WITHOUT_PRINT = ["diagnose_content", "suggest_content", "inspect_layout_settings"]


def _refused(
    work: dict[str, Any],
    plan: Plan,
    verdict: str,
    message: str,
    started: float,
    measures: Mapping[str, Any] | None,
    theme: str,
    profile: Mapping[str, Any],
    retryable: bool,
) -> dict[str, Any]:
    """The result of an improvement that did not start (an empty CV, a print that cannot be made): the CV is exactly as it
    was, and the verdict says why: never `not_fitting`, which is for a CV that really does not fit."""
    issues, _ = _state(profile, work, plan.formats, measures, theme, plan.target)
    figures = _snapshot(work, plan.formats, measures, theme)
    text = REFUSAL_TEXT.get(verdict, message)
    report = {
        "stopped": verdict,
        "iterations": [],
        "before": {**figures, "issues": [issue.id for issue in issues]},
        "after": {**figures, "issues": [issue.id for issue in issues]},
        "added": [],
        "removed": [],
        "regressions": [],
        "invariants": "kept",
        "renders": 0,
        "seconds": round(time.monotonic() - started, 1),
    }
    refusal = {
        "verdict": verdict,
        "message": text,
        "retryable": retryable,
        "available_actions": WITHOUT_PRINT if verdict != "insufficient_content" else ["suggest_content"],
        **({"detail": message} if message and message != text else {}),
    }
    return {"work": work, "steps": [], "outcome": None, "report": report, "measures": measures, "refusal": refusal}


def _improve(
    root: Path, cv_id: str, profile: dict[str, Any], cv: dict[str, Any], plan: Plan, theme: str
) -> dict[str, Any]:
    """The work, on a copy: measure, optimise the layout, add (and, at level 3, take out) items, measure again, and keep the
    best state seen. Returns {"work", "steps" (what to replay on the real CV), "outcome", "report"}; writes nothing."""
    from . import rendering

    started = time.monotonic()
    target = plan.target or density.target_of((cv.get("apparence") or {}).get("densite"))
    limit = int(cv.get("max_pages") or 1)
    work = copy.deepcopy(cv)
    if diagnose.is_empty(profile, work, plan.formats[0]):  # nothing to lay out: no print, no change
        return _refused(
            work, plan, "insufficient_content", diagnose.EMPTY_MESSAGE, started, None, theme, profile, False
        )
    measures0 = _prints(root, cv_id, profile, work, plan.formats)
    states = {fmt: _status(measures0, fmt) for fmt in plan.formats}
    broken = {fmt: row["reason"] for fmt, row in states.items() if row.get("reason")}
    if len(broken) == len(plan.formats):  # not one format could be measured: nothing is judged, nothing is touched
        reason = next(iter(broken.values()))
        message = (measures0.get(next(iter(broken))) or {}).get("message") or ""
        return _refused(work, plan, VERDICT_OF_REASON[reason], message, started, measures0, theme, profile, True)
    if broken:  # a format that cannot be measured is left alone; the others are improved
        plan = dataclasses.replace(plan, formats=[fmt for fmt in plan.formats if fmt not in broken])
    issues0, _ = _state(profile, work, plan.formats, measures0, theme, plan.target)
    before = _snapshot(work, plan.formats, measures0, theme)
    prints = 1
    steps: list[dict[str, Any]] = []
    added: dict[str, list[str]] = {}
    removed: dict[str, list[str]] = {}
    log: list[dict[str, Any]] = []
    outcome: Any = None
    stopped = "done"

    def optimise() -> Any:
        nonlocal prints, limit
        found = rendering.optimize_cv(
            root, cv_id, profile, work, plan.goal, plan.formats, plan.target, plan.classic, plan.min_pt, plan.max_pt
        )
        prints += found.renders
        if found.ok:
            density.apply(work, found)
            limit = int(work.get("max_pages") or 1)
        return found

    if "layout" not in plan.locks:
        outcome = optimise()
        log.append({"step": "layout", "ok": outcome.ok, "rung": outcome.rung})
    measures = measures0 if outcome is None or not outcome.ok else _prints(root, cv_id, profile, work, plan.formats)
    prints += 0 if measures is measures0 else 1
    if plan.mode != "layout":
        for number in range(1, plan.iterations + 1):
            good, kept_steps = copy.deepcopy(work), len(steps)
            gone = None
            for share in SHARES:  # a round that overflows is tried again with fewer items, before it is given up
                work, steps = copy.deepcopy(good), steps[:kept_steps]
                done = _additions(profile, work, plan, measures, target, share)
                if not done and plan.mode == "full" and share == SHARES[0]:
                    over = next(
                        (f for f in plan.formats if (r := _fill_of(measures, f)) is not None and r.pages > r.max_pages),
                        None,
                    )
                    gone = _removals(profile, work, plan, over, 3) if over else None
                    done = [gone] if gone else []
                if not done:
                    break
                steps += [{"select": item["select"]} for item in done]
                if gone is not None and "layout" not in plan.locks:
                    outcome = optimise()
                after = _prints(root, cv_id, profile, work, plan.formats)
                prints += 1
                moved = _snapshot(work, plan.formats, after, theme)
                bad = [] if gone else _worse(before, moved, plan, target, limit, strict_pages=True)
                log.append({"step": f"{'removal' if gone else 'addition'} {number}", "items": share, "worse": bad})
                if not bad or gone:
                    break
            if not done:
                work, steps = good, steps[:kept_steps]
                stopped = "nothing_to_add" if number == 1 else "done"
                break
            if bad:
                work, steps = (
                    good,
                    steps[:kept_steps],
                )  # even the smallest round made it worse: the state before is kept
                stopped = "regression"
                break
            gain = sum(
                abs(read.percent - target) - abs(moved["fill"][f] - target)
                for f in plan.formats
                if (read := _fill_of(measures, f)) is not None and f in moved["fill"]
            )
            if gain < TOLERANCE and not gone:
                work, steps = good, steps[:kept_steps]  # it added without getting nearer the target: not kept
                stopped = "no_progress"
                break
            for item in done:  # one line per thing, with the formats it went to when not to all of them
                for label in item["labels"]:
                    where = (removed if gone else added).setdefault(label, [])
                    where.append(item["select"]["layout"])
            measures = after
            if gone:
                stopped = "removed_to_fit"
                break
        else:
            stopped = "max_iterations"
        if (added or removed) and "layout" not in plan.locks:
            outcome = optimise()
            log.append({"step": "layout (final)", "ok": outcome.ok, "rung": outcome.rung})
            measures = _prints(root, cv_id, profile, work, plan.formats)
            prints += 1
    after_issues, _ = _state(profile, work, plan.formats, measures, theme, plan.target)
    final = _snapshot(work, plan.formats, measures, theme)
    problems = _worse(before, final, plan, target, limit)
    wanted = plan.mode != "layout"
    drift = _frozen(cv, wanted) != _frozen(work, wanted)
    held = (
        max((_candidates(profile, work, fmt, None, plan.offer, 12)["held"] for fmt in plan.formats), default=0)
        if wanted and not plan.pending
        else 0
    )  # relevant items that wait for a person: not added, but said
    report = {
        "stopped": stopped,
        "iterations": [row for row in log],
        "before": {**before, "issues": [issue.id for issue in issues0]},
        "after": {**final, "issues": [issue.id for issue in after_issues]},
        "added": _told(added, plan.formats),
        "removed": _told(removed, plan.formats),
        "regressions": problems,
        "invariants": "violated" if drift else "kept",
        "renders": prints,
        "seconds": round(time.monotonic() - started, 1),
        **({"unmeasured": broken} if broken else {}),
        **({"pending_relevant": held, "pending_message": _pending_message(held)} if held else {}),
    }
    return {"work": work, "steps": steps, "outcome": outcome, "report": report, "measures": measures}


def _goal(args: Args) -> str:
    name = args.choice("goal", (*GOAL_ALIASES, *density.GOALS), default="auto")
    return GOAL_ALIASES.get(name, name)


def _plan(args: Args) -> tuple[Plan, bool, bool]:
    mode = args.choice("mode", MODES, default="layout")
    goal = _goal(args)
    formats = _formats(args)
    target = args.integer("target_fill", low=density.TARGET_MIN, high=density.TARGET_MAX)
    priority = args.choice("priority", (*PRIORITY_ALIASES, "equilibre", "lisibilite", "espaces"), default="balance")
    priority = PRIORITY_ALIASES.get(priority, priority)
    locks = set(args.strings("lock", limit=len(LOCKS)))
    unknown = sorted(locks - set(LOCKS))
    if unknown:
        raise ApiError("invalid_input", f"Verrou(s) inconnu(s) : {', '.join(unknown)} (au choix : {', '.join(LOCKS)}).")
    if not args.flag("preserve_theme", True):
        raise ApiError(
            "invalid_input", "document.improve ne modifie jamais l’apparence : utilisez theme.apply pour cela."
        )
    if args.flag("preserve_content", mode == "layout") != (mode == "layout"):
        raise ApiError(
            "invalid_input",
            "preserve_content ne va qu’avec mode: layout (les modes enrich et full ajoutent des éléments).",
        )
    if mode != "layout" and "content" in locks:
        raise ApiError("invalid_input", "Le verrou « content » interdit les modes enrich et full.")
    iterations = args.integer("max_iterations", default=3, low=1, high=6) or 3
    pending, _draft = _pending_ok(args)
    min_pt = args.number("min_font_pt", low=5.0, high=14.0)
    max_pt = args.number("max_font_pt", low=6.0, high=16.0)
    if min_pt and max_pt and min_pt >= max_pt:
        raise ApiError("invalid_input", "min_font_pt doit être inférieur à max_font_pt.")
    plan = Plan(
        mode,
        goal,
        formats,
        target,
        priority == "espaces",
        args.text("offer", limit=6000),
        frozenset(locks),
        iterations,
        pending,
        min_pt,
        max_pt,
    )
    return plan, args.flag("apply"), args.flag("confirm")


@op("document.improve", write=True)
def document_improve(call: Call) -> dict[str, Any]:
    """Improve a CV on its own, on a copy, from real prints, and apply it only when asked. `mode`: layout (default: the
    density and the page limit only, the content is strictly the same) | enrich (also adds the items of the library that
    fit the room left, best first, against the CV's title and `offer`) | full (also takes out, to hold the page limit, the
    least useful missions, chips, projects and certifications for the offer: asks for `confirm`; the library is never
    changed). `goal` auto (default) | one_page | two_pages | readability | space | fill (or a goal of document.optimize);
    `target_fill` 60-98; `priority` balance (default) | text | spacing; `formats` (default both, each optimised on its
    own); `lock`: theme, layout, colors, fonts, banner, content, pages (a locked thing is never changed: theme, colors,
    fonts, banner and content are never touched by layout, and `lock: [pages]` refuses a page limit change);
    `max_iterations` 1-6 (default 3) bounds the rounds of additions; the work stops on its own at no progress or at a
    regression and keeps the best state. `apply: true` writes (a backup is made: `restore` is the call that puts it back;
    `undo` holds the calls for the layout alone). Answer: `before` and `after` (fill, pages, font_pt, spacing_pct, issues),
    `added`, `removed`, `invariants`, `regressions`."""
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    plan, apply, confirm = _plan(args)
    args.finish()
    if "layout" in plan.locks and plan.mode == "layout":
        raise ApiError("invalid_input", "Le verrou « layout » ne laisse rien à faire en mode layout : utilisez enrich.")
    if apply and not call.dry_run and not confirm and "layout" not in plan.locks:
        _confirm_replacing(cv, plan.goal)
    snapshot = copy.deepcopy(cv)
    profile = copy.deepcopy(_cv_profile(session, cv))
    theme = _theme(session)
    call.close()
    done = _improve(call.root, cv_id, profile, snapshot, plan, theme)
    report, outcome, work = done["report"], done["outcome"], done["work"]
    result: dict[str, Any] = {"cv": cv_id, "mode": plan.mode, "goal": plan.goal, "applied": False, **report}
    result.update(content_modified=False, layout_modified=False)
    if refusal := done.get("refusal"):  # nothing was changed, and the reason is not the CV's layout
        return {**result, "ok": False, **refusal}
    if outcome is not None:
        result.update(ok=outcome.ok, message=outcome.message)
        if outcome.suggestions:
            result["suggestions"] = list(outcome.suggestions)
    else:
        result["ok"] = True
    result["verdict"] = _verdict(result, report, work, snapshot)
    if result["verdict"] != "improved" or not apply or call.dry_run:
        return result
    if "pages" in plan.locks and int(work.get("max_pages") or 1) != int(snapshot.get("max_pages") or 1):
        result["verdict"] = "blocked_by_lock"
        return result
    if report["removed"] and not confirm:
        raise NeedsConfirmation(
            f"Retirer du CV (la bibliothèque reste intacte) : {'; '.join(report['removed'][:8])}.",
            {"removed": report["removed"], "added": report["added"]},
        )
    session = call.reopen_for_write()
    _, live = session.cv(args)
    if live != snapshot or _cv_profile(session, live) != profile:
        raise ApiError("conflict", "Le CV ou sa bibliothèque ont changé pendant l’amélioration : relancez-la.")
    for step in done["steps"]:
        _apply_select(profile, live, Args(step["select"]))
    before = (
        density.apply(live, outcome)
        if outcome is not None and outcome.ok
        else {"densite": None, "max_pages": live["max_pages"]}
    )
    saved = session.commit(f"CV « {cv_id} » : amélioré ({plan.mode})", cv=cv_id)
    result.update(applied=True, changed=saved["changed"], revision=saved["revision"])
    result.update(
        content_modified=bool(report["added"] or report["removed"]), layout_modified=outcome is not None and outcome.ok
    )
    if saved.get("backup"):
        result["backup"] = saved["backup"]
        result["restore"] = {
            "op": "document.restore",
            "args": {"cv": cv_id, "backup": saved["backup"], "confirm": True},
        }
    if not report["added"] and not report["removed"]:
        result["undo"] = _undo(cv_id, before, live)
    return result


def _verdict(
    result: Mapping[str, Any], report: Mapping[str, Any], work: Mapping[str, Any], cv: Mapping[str, Any]
) -> str:
    """improved | no_change | regression | invariants | cancelled | render_unavailable | timeout | measurement_failed |
    not_fitting: whether the work is worth writing. `not_fitting` is only for a CV that really does not fit: a print that
    failed is never one."""
    if report["invariants"] == "violated":
        return "invariants"
    if report["regressions"]:
        return "regression"
    if not result.get("ok", True):
        from ..pdf_engine import failure_reason

        message = str(result.get("message") or "")
        if message.startswith("Optimisation annulée"):
            return "cancelled"
        return VERDICT_OF_REASON.get(failure_reason(message), "not_fitting")
    return "improved" if work != cv else "no_change"


# ------------------------------------------------------------------------------------------------ compare


def theme_of(session: Session) -> str:
    return _theme(session)


def compare_layouts(
    call: Call, sides: Sequence[tuple[str, dict[str, Any], dict[str, Any]]], theme: str, measure: bool
) -> dict[str, Any]:
    """How two CVs (or a CV and its backup) differ in layout: only what differs. `measure` prints both (real pages, fill,
    columns, issues). `sides`: (id, cv, profile) twice; the session is closed."""
    (id_a, cv_a, profile_a), (id_b, cv_b, profile_b) = sides
    formats = list(model.FORMATS)
    one, two = _snapshot(cv_a, formats, None, theme), _snapshot(cv_b, formats, None, theme)
    changes: dict[str, Any] = {
        key: {fmt: [one[key][fmt], two[key][fmt]] for fmt in formats if one[key][fmt] != two[key][fmt]}
        for key in ("font_pt", "spacing_pct", "line_pct")
    }
    changes = {key: value for key, value in changes.items() if value}
    for key in ("max_pages", "template"):
        if cv_a.get(key) != cv_b.get(key):
            changes[key] = [cv_a.get(key), cv_b.get(key)]
    look_a, look_b = cv_a.get("apparence") or {}, cv_b.get("apparence") or {}
    other = [name for name in sorted({*look_a, *look_b} - {"densite"}) if look_a.get(name) != look_b.get(name)]
    if other:
        changes["appearance"] = other
    result: dict[str, Any] = {"layout_changes": changes or "identiques"}
    if measure:
        rows = {}
        for cv_id, cv, profile in ((id_a, cv_a, profile_a), (id_b, cv_b, profile_b)):
            issues, figures = _state(
                profile, cv, formats, _measure(call, str(cv["id"]), profile, cv, formats), theme, None
            )  # printed under its own id
            rows[cv_id] = {**{k: v for k, v in figures.items() if v}, "issues": [_short(i) for i in issues]}
        a, b = rows[id_a]["issues"], rows[id_b]["issues"]
        result["measured"] = rows
        result["issues_only_first"] = [i for i in a if i not in b]
        result["issues_only_second"] = [i for i in b if i not in a]
    return result


# ------------------------------------------------------------------------------------------------ restore


@op("document.restore", write=True)
def document_restore(call: Call) -> dict[str, Any]:
    """Put one CV back as it was in a backup (only that CV: the library and the other CVs stay as they are). `backup`: a
    folder of `backups/` (the `restore` of document.improve or `list_backups: true` gives them) or `last` (default): the newest that
    holds this CV and differs from today's. `list_backups: true` only lists up to 10 backups that hold the CV. Replacing the CV
    asks for `confirm`; the state replaced is itself backed up."""
    args = call.args
    session = call.write()
    cv_id, current = session.cv(args)
    wanted = args.text("backup", default="last", limit=120)
    listing = args.flag("list_backups")
    confirm = args.flag("confirm")
    args.finish()
    found = []
    for entry in backups.list_backups(call.root):
        then = backup_cv(entry.path, cv_id)
        if then is not None:
            found.append((entry, then, then != current))
    if listing:
        return {
            "cv": cv_id,
            "backups": [
                {"backup": e.name, "when": e.label(), "differs": differs, "restorable": e.restorable}
                for e, _then, differs in found[:10]
            ],
        }
    chosen = next((row for row in found if (row[0].name == wanted if wanted != "last" else row[2])), None)
    if chosen is None:
        raise ApiError(
            "not_found",
            f"Aucune sauvegarde de « {cv_id} » ne correspond à « {wanted} » (list_backups: true les donne).",
        )
    entry, then, differs = chosen
    if not entry.restorable:
        raise ApiError("invalid_input", entry.note or "Cette sauvegarde ne peut pas être restaurée.")
    if not differs:
        return {
            "cv": cv_id,
            "backup": entry.name,
            "restored": False,
            "message": "Le CV est déjà tel qu’il était dans cette sauvegarde.",
        }
    if not confirm:
        raise NeedsConfirmation(
            f"Le CV « {cv_id} » redevient celui de la sauvegarde du {entry.label()}.",
            {"backup": entry.name, "changes": _differences(current, then)},
        )
    session.work.cvs[cv_id] = then
    saved = session.commit(f"CV « {cv_id} » : restauré ({entry.name})", cv=cv_id)
    return {
        "cv": cv_id,
        "backup": entry.name,
        "restored": True,
        "changed": saved["changed"],
        "revision": saved["revision"],
        "replaced_state_backup": saved.get("backup"),
    }


def _differences(current: Mapping[str, Any], then: Mapping[str, Any]) -> list[str]:
    """The top-level parts of a CV that differ (the names are the CV's own keys; `densite` and `max_pages` told apart)."""
    keys = sorted({*current, *then} - {"apparence"})
    out = [key for key in keys if current.get(key) != then.get(key)]
    a, b = current.get("apparence") or {}, then.get("apparence") or {}
    out += [f"apparence.{key}" for key in sorted({*a, *b}) if a.get(key) != b.get(key)]
    return out


# ------------------------------------------------------------------------------------------------ verify


def _pdf_facts(pdf: Path) -> dict[str, Any]:
    """What can be read from the file itself: pages, sheet size (mm), pictures, links."""
    from pypdf import PdfReader

    reader = PdfReader(pdf)
    first = reader.pages[0]
    links: list[str] = []
    pictures = 0
    for page in reader.pages:
        pictures += len(page.images)
        for note in page.get("/Annots") or ():
            action = note.get_object().get("/A")
            uri = action.get_object().get("/URI") if action else None
            if uri:
                links.append(str(uri))
    to_mm = 25.4 / 72
    return {
        "pages": len(reader.pages),
        "size_mm": [round(float(first.mediabox.width) * to_mm), round(float(first.mediabox.height) * to_mm)],
        "pictures": pictures,
        "links": links,
    }


def _key(url: str) -> str:
    return url.strip().lower().removeprefix("mailto:").removeprefix("https://").removeprefix("http://").rstrip("/")


def _order(context: Mapping[str, Any], text: str) -> list[str]:
    """The sections whose texts all stand before the start of the section that should precede them (an ATS reading order
    that jumps). A text is searched forward only, so that a title repeated in the header proves nothing."""
    haystack = fidelity.normalise(text)
    needles: dict[str, list[str]] = {}
    for item in fidelity.expected(context)[0]:
        needles.setdefault(item.section, []).append(fidelity.normalise(item.text))
    jumps: list[str] = []
    start = 0
    for section, texts in needles.items():
        forward = [at for needle in texts if (at := haystack.find(needle, start)) >= 0]
        if forward:
            start = min(forward)
        elif any(needle in haystack for needle in texts):
            jumps.append(section)
    return jumps


def _verify_format(
    cv_id: str,
    cv: Mapping[str, Any],
    profile: Mapping[str, Any],
    fmt: str,
    pdf: Path,
    text: str,
    measure: Any,
    theme: str = "",
) -> dict[str, Any]:
    """The checks of one printed file (`pdf`, its `text`): each is {"ok"} or what failed; `not_checked` says what was not."""
    context = model.resolve_composed(
        model.normalise_profile(profile), model.normalise_cv(cv), checks.ENGINE_LAYOUT[fmt]
    )
    facts = _pdf_facts(pdf)
    limit = int(cv.get("max_pages") or 1)
    out: dict[str, Any] = {"pages": facts["pages"], "max_pages": limit, "size_mm": facts["size_mm"]}
    failed: list[str] = []
    if facts["pages"] > limit:
        failed.append("pages")
    if abs(facts["size_mm"][0] - 210) > 2 or abs(facts["size_mm"][1] - 297) > 2:
        failed.append("sheet_size")
    if len(text.strip()) < 40:
        failed.append("selectable_text")
    out["text_chars"] = len(text)
    read = fidelity.check(context, text)
    out["fidelity"] = read.summary()
    if not read.ok:
        failed.append("selected_items_present")
    documents = {"profil": model.normalise_profile(profile), "cv": model.normalise_cv(cv)}
    html = str(engine.render_html(cv_id, documents, layout=checks.ENGINE_LAYOUT[fmt]))
    _, links = checks.html_text_and_links(html)
    wanted = {_key(link): link for link in links if link.strip() and not link.startswith("#")}
    present = {_key(link) for link in facts["links"]}
    lost = [wanted[key] for key in wanted if key not in present]
    out["links"] = {
        "expected": len(wanted),
        "clickable": len(wanted) - len(lost),
        **({"missing": lost[:6]} if lost else {}),
    }
    if lost:
        failed.append("links_clickable")
    drawn = html.lower().count("<img")
    out["pictures"] = {"in_pdf": facts["pictures"], "expected": drawn}
    if fmt == checks.ATS and facts["pictures"]:
        failed.append("ats_without_pictures")
    elif drawn and not facts["pictures"]:
        failed.append("pictures_present")
    if fmt == checks.ATS:
        jumps = _order(context, text)
        out["reading_order"] = "ok" if not jumps else {"out_of_order": jumps}
        if jumps:
            failed.append("reading_order")
    found = checks.check_cv(profile, cv, theme=theme, measurements={fmt: measure} if measure is not None else None)
    geometry = [
        f.id
        for f in found
        if f.id in ("deborde-largeur", "colonne-coupee", "entete-coupe") and f.severity == checks.BLOQUANT
    ]
    out["truncation"] = "ok" if not geometry else geometry
    if geometry:
        failed.append("truncation")
    held = {item.section for item in fidelity.expected(context)[0]}
    rows = _checklist(out, failed, found, diagnose.layout_checks(fmt, measure, held))
    out["failed"] = failed
    out["advice"] = [name for name, row in rows.items() if row["status"] == "failed" and not row["blocking"]]
    out["checklist"] = {name: row["status"] for name, row in rows.items()}
    out["details"] = {
        name: row["detail"]
        for name, row in rows.items()
        if row.get("detail") and row["status"] in ("failed", "unavailable")
    }
    return out


def _checklist(
    out: Mapping[str, Any], failed: list[str], found: Sequence[checks.Finding], layout: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """Every check of one printed format in the same words (passed | failed | not_applicable | not_performed |
    unavailable): the PDF's own (pages, size, text, links, pictures, order, missing items) then those of the measure. The
    geometry checks that fail are blocking and join `failed`; the others (header, empty page, contrast…) are advice."""
    own = {
        "pages": "pages",
        "sheet_size": "sheet_size",
        "selectable_text": "selectable_text",
        "missing_information": "selected_items_present",
        "links": "links_clickable",
        "pictures": "pictures_present" if "pictures_present" in failed else "ats_without_pictures",
    }
    rows = {name: {"status": "failed" if key in failed else "passed", "blocking": True} for name, key in own.items()}
    rows["reading_order"] = (
        {"status": "failed" if "reading_order" in failed else "passed", "blocking": True}
        if "reading_order" in out
        else {
            "status": "not_applicable",
            "blocking": False,
            "detail": "Seul le CV ATS a un ordre de lecture à vérifier.",
        }
    )
    low = [f.title for f in found if f.id.startswith("contraste-")]
    rows["contrast"] = {
        "status": "failed" if low else "passed",
        "blocking": False,
        **({"detail": "; ".join(low[:3])} if low else {}),
    }
    rows.update(layout)
    if layout["overlap"]["status"] == "failed":  # the other geometry defects are `truncation`, already in `failed`
        failed.append("overlap")
    return rows


NOT_CHECKED = (
    (
        "overlaps",
        "Le recouvrement de deux éléments n’est mesuré que dans une même colonne, avec la mesure du moteur : sans mesure, il ne l’est pas.",
    ),
    *diagnose.NOT_MEASURED.items(),
)


@op("document.verify")
def document_verify(call: Call) -> dict[str, Any]:
    """Check the real PDF of a CV, printed in memory (or `file`: an exported PDF, with its `format`), and say what was
    measured, what failed and what could not be checked. Per format: pages against the limit, sheet size, selectable text,
    every selected text present, links clickable, pictures (none in ATS), ATS reading order, truncated columns or headers.
    Each format also has a `checklist` (every check as passed | failed | not_applicable | not_performed | unavailable, with
    `blocking`: overlap of entries, column overflow, cut header, oversized header, near-empty last page, empty sections,
    contrast) and `advice` (the non-blocking checks that failed).
    `validated` is true only when every check ran and passed, never when the engine could not print (`limitation`).
    `formats` (default both)."""
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    formats = _formats(args)
    exported = args.text("file", limit=1000)
    given = resolve_inside(exported, call.folders()) if exported else None
    args.finish()
    if given is not None and len(formats) != 1:
        raise ApiError("invalid_input", 'Avec « file », donnez un seul format (formats: ["ats"] ou ["graphique"]).')
    profile = copy.deepcopy(_cv_profile(session, cv))
    snapshot = copy.deepcopy(cv)
    theme = _theme(session)
    call.close()
    result: dict[str, Any] = {"cv": cv_id, "source": "file" if given else "print", "formats": {}}
    failed: list[str] = []
    try:
        with tempfile.TemporaryDirectory(prefix="seav-verify-") as scratch:
            kept = Path(scratch)
            if given is not None:
                measures: dict[str, Any] = {}
                files = {formats[0]: given}
                texts = {formats[0]: engine.pdf_text(given)}
            else:
                measures = _measure(call, cv_id, profile, snapshot, formats, text=True, keep=kept)
                files = {fmt: row["pdf"] for fmt, row in measures.items() if row.get("pdf")}
                texts = {fmt: row.get("text", "") for fmt, row in measures.items()}
                for fmt in formats:
                    if fmt not in files:
                        result["formats"][fmt] = {
                            "printed": False,
                            "message": (measures.get(fmt) or {}).get("message", ""),
                        }
                        failed.append(f"{fmt}: impression")
            for fmt, pdf in files.items():
                row = _verify_format(
                    cv_id, snapshot, profile, fmt, pdf, texts[fmt], (measures.get(fmt) or {}).get("measure"), theme
                )
                result["formats"][fmt] = row
                failed += [f"{fmt}: {name}" for name in row["failed"]]
    except ApiError:
        raise
    except Exception as error:  # noqa: BLE001 - a PDF engine that fails is a limit to tell, not a fault of the CV
        result["limitation"] = (
            f"Le PDF n’a pas pu être vérifié ({type(error).__name__}) : l’export ne doit pas être donné pour validé."
        )
        failed.append("verification")
    result["validated"] = not failed and "limitation" not in result
    result["failed"] = failed
    result["measured"] = ["pages", "taille de la feuille", "texte du PDF", "liens du PDF", "images du PDF"]
    done = {
        "overlaps" if name == "overlap" else name
        for row in result["formats"].values()
        for name, status in row.get("checklist", {}).items()
        if status in ("passed", "failed")
    }
    result["not_checked"] = [{"check": name, "reason": why} for name, why in NOT_CHECKED if name not in done]
    if given is not None:
        result["warning"] = (
            "Le PDF fourni est lu, pas mesuré : recouvrement, débordement, en-tête et remplissage restent « unavailable » ; "
            "`validated` ne porte que sur le contenu du fichier."
        )
    return result


# ------------------------------------------------------------------------------------------------ render


@op("document.render")
def document_render(call: Call) -> dict[str, Any]:
    """Pictures (PNG files, never inline data) of pages of the real PDF of a CV, to look at it on request: `format`
    (default: the CV's own), `pages` (default [1], at most 4), `width` in px (300-1200, default 700), `dest_dir` (an
    allowed folder; default: `output/apercus` of the workspace). The answer gives the file paths and the page count."""
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    fmt = args.choice("format", model.FORMATS, default=_own_format(cv))
    raw = args.raw("pages", [1])
    width = args.integer("width", default=700, low=300, high=1200) or 700
    asked = args.text("dest_dir", limit=1000)
    args.finish()
    if not (
        isinstance(raw, list)
        and 0 < len(raw) <= MAX_RENDER_PAGES
        and all(isinstance(p, int) and not isinstance(p, bool) and p >= 1 for p in raw)
    ):
        raise ApiError(
            "invalid_input", f"« pages » : une liste de 1 à {MAX_RENDER_PAGES} numéros de page (à partir de 1)."
        )
    pages = list(dict.fromkeys(raw))
    if asked:
        folder = resolve_inside(asked, call.folders())
    else:
        folder = call.root / "output" / "apercus"
    profile = copy.deepcopy(_cv_profile(session, cv))
    snapshot = copy.deepcopy(cv)
    call.close()
    from . import rendering

    with tempfile.TemporaryDirectory(prefix="seav-render-") as scratch:
        measures = _measure(call, cv_id, profile, snapshot, [fmt], keep=Path(scratch))
        pdf = (measures.get(fmt) or {}).get("pdf")
        if pdf is None:
            raise ApiError(
                "internal", (measures.get(fmt) or {}).get("message") or "Le moteur PDF n’a pas imprimé ce CV."
            )
        total = rendering.page_count(pdf)
        shown = [p for p in pages if p <= total]
        if not shown:
            raise ApiError("invalid_input", f"Ce CV n’a que {total} page{'s' if total > 1 else ''}.")
        stem = f"{cv_id}-{fmt}-{int(time.time())}"
        images = rendering.render_pages(pdf, shown, folder, stem, width)
    return {
        "cv": cv_id,
        "format": fmt,
        "pages": total,
        "images": images,
        "how": "Ouvrez ces fichiers pour voir la page ; ils ne contiennent aucune donnée hors de votre dossier.",
    }
