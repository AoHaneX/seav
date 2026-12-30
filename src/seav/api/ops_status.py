"""status.*: what is in the workspace, what the API can do, what was done lately (no Qt)."""

from __future__ import annotations

from collections import Counter
from typing import Any

from .. import __version__, concurrency, cv_manager, generation_prefs, itemkinds, libraries, model, overrides, suivi
from .agent import OPS, op
from .core import API_VERSION, MAX_BATCH, MAX_TEXT, Call

RULES = (
    "Never invent an experience, a diploma, a certification, a skill, a level, a duration, a date or a figure: write only "
    "what the user or a document they gave says. A deduction is not a fact: « Java module with Oracle » says Java, "
    "Oracle and software development, not Spring Boot, not Java expertise, not years of Java.",
    "Say where an information comes from (`trust`: utilisateur, cv_fourni, document, dit_a_l_ia, reformulation, deduit, "
    "incertain) in items.add and import.apply. In the default `automatic` mode what the user typed, gave in a CV or a "
    "document or told you is usable at once, a deduction or a doubt waits in `to_review`; `assisted` and `strict` ask "
    "more. Without `trust`, items.add leaves the item « à confirmer ». The preferences (prefs.get) set the default mode.",
    "After an import answer the user once with the `message` (« N informations importées, M utilisables immédiatement, "
    "K à vérifier ») and go on: do not ask for a second validation of what they just gave. Settle many items at once with "
    "items.confirm (by `source`, `lot`, `kinds`, `trust`; confirm: true, only when the user asked) and take a whole import "
    "(`lot`) or grouped confirmation (`val-…`) back with items.undo. A contradiction is kept with its source "
    "(items.review shows it, items.resolve settles it).",
    "Library data (items.update on a filled field, profile.update, deletions) needs confirm: true: show the preview "
    "to the user first. Adding items and everything about a CV (create, select, reword, appearance) does not.",
    "For a CV for a job offer, ONE call does it: document.generate (offer, job_title; the preferences give the rest). "
    "document.plan shows the proposal first. SeaV searches the whole library (unselected experiences, skill groups, "
    "projects…), keeps what structures the career, says what the offer asks and the profile lacks (`missing_skills`: never "
    "add it), measures the print when it can and says `unavailable` when it cannot. Your part: the hook (`hook`), the "
    "wording (document.reword), translation, the choices only a person can make.",
    "A CV you create is marked as made by an assistant. Make one for a single application with type: unique; the "
    "CVs the user keeps stay type: reference. Adapting a CV for an application never changes the profile. Deleting CVs "
    "needs confirm: true after the user has seen which ones. Never send an application.",
    "To word something differently for one job, use document.reword: the library text is never changed by it.",
    "Check with search.similar (or items.add, which does it) before adding: do not create a second copy.",
    "Every write keeps a backup; the response has the new `revision`. Pass base_revision to detect a concurrent edit. "
    "`compact: true` on any call gives a shorter answer; read targeted (items.get with `fields`, search.find) rather "
    "than the whole library.",
    "The user's explicit instructions and the permissions and security rules of the connector always come first; the "
    "free `instruction` of the preferences never overrides them.",
)


def _counts(profile: dict[str, Any]) -> dict[str, int]:
    counted = Counter(item.kind.name for item in itemkinds.iter_items(profile))
    return {name: counted[name] for name in itemkinds.KINDS if counted[name]}


def capabilities() -> dict[str, Any]:
    """What this machine can do right now, so that an assistant plans before it prints: the PDF engine may be blocked
    (a sandbox without a desktop), and then every measure is unavailable but the content can still be judged. The check
    is one probe, made once. `layout_estimation` is false: SeaV never reports a fill it did not print (a measure is a
    measure); `composition_estimate` is true: document.plan gives an order of magnitude, flagged `basis: estimate`."""
    try:
        from ..pdf_engine import environment_blocker, failure_reason

        blocker = environment_blocker()
    except ImportError:  # no Qt WebEngine at all
        blocker = "Qt WebEngine n’est pas installé."
        reason = "render_engine_unavailable"
    else:
        reason = failure_reason(blocker) if blocker else ""
    pdf = not blocker
    return {
        "html_render": True,
        "pdf_render": pdf,
        "docx_export": True,
        "content_diagnosis": True,
        "layout_measurement": pdf,
        "layout_estimation": False,
        "composition_estimate": True,
        **({} if pdf else {"pdf_render_reason": reason, "pdf_render_detail": blocker}),
    }


@op("status.get")
def get(call: Call) -> dict[str, Any]:
    """The state of the workspace: libraries, CVs, what waits for the user, the latest changes, and what this machine
    can do (`capabilities`: PDF render and layout measurement, Word export, content diagnosis)."""
    session = call.read()
    ws = session.work
    shown = []
    for entry in libraries.entries(ws):
        profile = model.compose(ws.common, ws.libraries[entry.code])
        waiting = suivi.pending(profile)
        shown.append(
            {
                "code": entry.code,
                "label": entry.label,
                "default": entry.default,
                "archived": entry.archived,
                "items": _counts(profile),
                "to_confirm": sum(1 for row in waiting if row["statut"] == suivi.PENDING),
                "to_translate": sum(1 for row in waiting if row["statut"] == suivi.TO_TRANSLATE),
                "conflicts": len(suivi.conflicts(profile)),
                "cvs": list(entry.cv_ids),
            }
        )
    cvs = []
    for cv_id, cv in ws.cvs.items():
        own = model.compose(ws.common, ws.libraries[cv["langue"]]) if cv["langue"] in ws.libraries else None
        cvs.append(
            {
                "id": cv_id,
                "name": cv_manager.display_name(cv),
                "library": cv["langue"],
                "title": cv["titre"],
                "format": "ats" if cv["template"] == "ats.html" else "graphique",
                "max_pages": cv["max_pages"],
                "rewordings": sum(len(fields) for fields in overrides.table(cv).values()),
                "blocked_by_unconfirmed": len(suivi.pending_for_cv(own, cv)) if own is not None else 0,
            }
        )
    first = model.compose(ws.common, ws.libraries[session.default_code])
    return {
        "app": {"name": "SeaV", "version": __version__, "api": API_VERSION},
        "revision": session.revision,
        "capabilities": capabilities(),
        "window_open": concurrency.window_open(call.root),
        "default_library": session.default_code,
        "identity": {key: first.get(key, "") for key in ("nom", "email", "telephone")},
        "libraries": shown,
        "cvs": cvs,
        "preferences": generation_prefs.compact(generation_prefs.get(call.root)),
        "recent_changes": concurrency.journal_tail(call.root, 5),
        "rules": list(RULES),
    }


@op("status.schema")
def schema(call: Call) -> dict[str, Any]:
    """What the fields, kinds and settings of the data are: read it once before writing."""
    kinds = {}
    for name, kind in itemkinds.KINDS.items():
        row: dict[str, Any] = {
            "fields": [*kind.fields, *kind.flags],
            "named_by": list(kind.label),
            "can_be_in_a_cv": kind.selection is not None,
            "reword_per_cv": list(overrides.OVERRIDABLE.get(name, ())),
        }
        if kind.parent:
            row["parent"] = kind.parent
        if name == "experience":
            row["also"] = {"missions": "list of texts (at creation)"}
        if name == "competence":
            row["also"] = {"pastilles": "list of texts (at creation): the chips of the group"}
        kinds[name] = row
    return {
        "kinds": kinds,
        "language_levels": list(model.LANGUAGE_LEVELS),
        "experience_display": list(model.DISPLAYS),
        "sections": dict(model.SECTION_LABELS),
        "default_sections": {
            "graphique": list(model.DEFAULT_GRAPHIC_SECTIONS),
            "ats": list(model.DEFAULT_ATS_SECTIONS),
        },
        "cv_formats": list(model.FORMATS),
        "cv_types": list(model.CV_TYPES),
        "cv_provenances": ["assistant", "manual"],
        "tracking": {
            "status": list(suivi.STATUSES),
            "origin": list(suivi.ORIGINS),
            "fields": list(suivi.FIELDS),
        },
        "limits": {"batch_entries": MAX_BATCH, "text_characters": MAX_TEXT, "field_characters": itemkinds.MAX_TEXT},
        "operations": {name: {"write": found.write} for name, found in sorted(OPS.items())},
        "rules": list(RULES),
    }


@op("status.journal")
def journal(call: Call) -> dict[str, Any]:
    """The latest changes made through the API (what an assistant did), newest last."""
    limit = call.args.integer("limit", 20, low=1, high=200) or 20
    session = call.read()
    return {"revision": session.revision, "changes": concurrency.journal_tail(call.root, limit)}
