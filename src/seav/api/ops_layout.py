"""Layout operations: how full a CV is, what it leaves out, and the search for its density (ADR 0021).

`document.fill` prints a CV in memory and reads its fill (pages, words, share of the last page, room left, columns) and,
on request, whether everything it selects is in the printed text. `document.optimize` changes only the layout (the
density and the page limit) so that the CV holds the pages asked, never its content: choosing or rewording is
`document.select` / `document.reword`, on an explicit request. `document.unused` and `document.compare` read the
selection. Printing needs Qt (`rendering`, imported when needed).
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from .. import backups, checks, coverage, density, fidelity, model
from .agent import op
from .core import ApiError, Call, NeedsConfirmation
from .ops_document import _cv_profile

PRIORITIES = ("equilibre", "lisibilite", "espaces")  # espaces: the gaps grow before the text (the ladder of before)
GOAL_ALIASES = {  # the names of the window's cards (and of ADR 0025), then the native ones
    "auto": "auto",
    "one_page": "une_page",
    "two_pages": "deux_pages",
    "readability": "lisibilite",
    "space": "espace",
    "fill": "libre",
}
PRIORITY_ALIASES = {"balance": "equilibre", "text": "lisibilite", "readability": "lisibilite", "spacing": "espaces"}


def backup_cv(folder: Path, cv_id: str) -> dict[str, Any] | None:
    """The CV `cv_id` as the backup `folder` holds it (None: that backup does not hold it, or not in a readable form)."""
    try:
        return model.load_cv(folder, cv_id) if (folder / model.CVS_DIR / f"{cv_id}.yaml").is_file() else None
    except (model.ModelError, OSError):
        return None


def _formats(args: Any, cv: dict[str, Any]) -> list[str]:
    formats = args.strings("formats", limit=2)
    unknown = [item for item in formats if item not in model.FORMATS]
    if unknown:
        raise ApiError(
            "invalid_input", f"Format(s) inconnu(s) : {', '.join(unknown)} (au choix : {', '.join(model.FORMATS)})."
        )
    return formats or ["ats" if cv["template"] == "ats.html" else "graphique"]


def _advice(room_mm: float, profile: dict[str, Any], cv: dict[str, Any], fmt: str) -> dict[str, Any] | None:
    """What could use the room left, in order of importance for a reader (`coverage.suggest`): the library's missions,
    items and chips that the CV leaves out, `fits` telling which come in the room. An order of magnitude, not a promise:
    nothing is added until the person agrees; then `document.select` (`select` holds the arguments that add the ones
    that fit), `document.fill` to check."""
    if room_mm < coverage.ROOM_HINT_MM:
        return None
    found = coverage.suggest(profile, cv, fmt, room_mm)
    fitting = [row for row in found["items"] if row.get("fits")]
    return {
        "room_mm": round(room_mm),
        "about": f"environ {found['room_lines']} lignes de texte",
        "candidates": found["items"],
        "more": max(0, found["total"] - len(found["items"])),
        "select": {**coverage.select_args(fitting), "mode": "add", "layout": fmt} if fitting else None,
        "how": "À proposer à la personne, jamais à ajouter seul : document.select (mode add) pour ajouter, puis document.fill pour vérifier ; ou document.optimize pour agrandir la mise en page sans rien ajouter.",
    }


@op("document.fill")
def document_fill(call: Call) -> dict[str, Any]:
    """How full a CV is, from a real print (nothing is kept): per format, `pages`, `words`, `fill_pct` (share of the last
    page that holds text), `remaining_mm`, `level` (spacieux | equilibre | juste | depasse), the columns' share and notes.
    `verify: true` also checks that every selected text is in the printed one (`missing`); `advice: true` lists what the
    library could still add when there is room. `formats` (default: the CV's own)."""
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    formats = _formats(args, cv)
    verify, advice = args.flag("verify"), args.flag("advice")
    args.finish()
    profile = _cv_profile(session, cv)
    snapshot = copy.deepcopy(cv)
    call.close()  # printing takes seconds: the lock is not held meanwhile
    from . import rendering

    rows = rendering.measure_cv(call.root, cv_id, profile, snapshot, formats, text=verify, flow=True)
    result: dict[str, Any] = {"cv": cv_id, "formats": {}}
    for fmt, row in rows.items():
        measure = row["measure"]
        entry: dict[str, Any] = {"printable": row["ok"]}
        if not row["ok"]:
            entry["message"] = row["message"]
        elif measure is not None and measure.fill is not None:
            entry.update(measure.fill.as_dict())
            if verify and row.get("text") is not None:
                context = model.resolve_composed(
                    model.normalise_profile(profile), model.normalise_cv(snapshot), checks.ENGINE_LAYOUT[fmt]
                )
                entry["fidelity"] = fidelity.check(context, row["text"]).summary()
            if advice and (hint := _advice(measure.fill.remaining_mm, profile, snapshot, fmt)):
                entry["advice"] = hint
        result["formats"][fmt] = entry
    return result


@op("document.unused")
def document_unused(call: Call) -> dict[str, Any]:
    """What the library has that a CV does not print, by rubric (items left out; for the items it prints, the missions,
    chips and sub-items left out), with the counters (« Expériences 3/3, Atelier Océan missions 6/8 »). `format`
    (default: the CV's own), `limit` per list (default 12)."""
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    fmt = args.choice("format", model.FORMATS, default="ats" if cv["template"] == "ats.html" else "graphique")
    limit = args.integer("limit", default=12, low=1, high=100) or 12
    profile = _cv_profile(session, cv)
    return {
        "cv": cv_id,
        "format": fmt,
        "counters": [
            {k: v for k, v in row.items() if k != "label"} | {"label": row["label"]}
            for row in coverage.counters(profile, cv, fmt)
        ],
        "unused": coverage.unused(profile, cv, fmt, limit),
    }


@op("document.compare")
def document_compare(call: Call) -> dict[str, Any]:
    """Two CVs of the same library side by side, or a CV against one of its backups (`with_backup`: a folder of `backups/` or
    `last`): per rubric, what only the first prints, what only the second prints and how many items both print. `cv` and
    `with_cv`; `format` (default: the first CV's own). `layout_diff: true` adds what differs in the layout only (the text
    size, the gaps, the line height, the page limit, the look: the differences, nothing else); `measure: true` prints both
    and adds their pages, fill, columns and issues (a few seconds). Two libraries compare only by `layout` or `measure`."""
    args = call.args
    session = call.read()
    first_id, first = session.cv(args)
    version = args.text("with_backup", limit=120)
    if version:
        if args.has("with_cv"):
            raise ApiError("invalid_input", "Donnez « with_cv » ou « with_backup », pas les deux.")
        found = [entry for entry in backups.list_backups(call.root) if backup_cv(entry.path, first_id) is not None]
        entry = next((e for e in found if version in ("last", e.name)), None)
        if entry is None:
            raise ApiError("not_found", f"Aucune sauvegarde de « {first_id} » ne correspond à « {version} ».")
        second_id, second = f"{first_id}@{entry.name}", backup_cv(entry.path, first_id) or {}
    else:
        second_id, second = session.cv(args, "with_cv")
    layout, measure = args.flag("layout_diff"), args.flag("measure")
    fmt = args.choice("format", model.FORMATS, default="ats" if first["template"] == "ats.html" else "graphique")
    limit = args.integer("limit", default=12, low=1, high=100) or 12
    args.finish()
    same = first["langue"] == second["langue"]
    if not same and not (layout or measure):
        raise ApiError(
            "invalid_input", "Ces deux CV n’ont pas la même bibliothèque : ils ne se comparent pas élément par élément."
        )
    profile = _cv_profile(session, first)
    result: dict[str, Any] = {"first": first_id, "second": second_id, "format": fmt}
    if same:
        result["rubrics"] = coverage.compare(
            coverage.nodes(profile, first, fmt), coverage.nodes(profile, second, fmt), limit
        )
    if layout or measure:
        from . import ops_improve

        snapshots = [
            (first_id, copy.deepcopy(first), copy.deepcopy(profile)),
            (second_id, copy.deepcopy(second), copy.deepcopy(_cv_profile(session, second))),
        ]
        theme = ops_improve.theme_of(session)
        call.close()
        result.update(ops_improve.compare_layouts(call, snapshots, theme, measure))
    return result


def _confirm_replacing(cv: dict[str, Any], goal: str) -> None:
    found = density.replaced(cv, goal)
    if found:
        raise NeedsConfirmation(
            f"L’optimisation remplace {' et '.join(found)} (le contenu ne change pas).",
            {"densite": (cv.get("apparence") or {}).get("densite"), "max_pages": cv.get("max_pages")},
        )


def _undo(cv_id: str, before: dict[str, Any], cv: dict[str, Any]) -> list[dict[str, Any]]:
    """The calls, in order, that put the layout back as `density.apply` found it."""
    calls: list[dict[str, Any]] = [{"op": "appearance.reset", "args": {"cv": cv_id, "parts": ["densite"]}}]
    if before["densite"]:
        calls.append({"op": "appearance.set", "args": {"cv": cv_id, "values": {"densite": before["densite"]}}})
    if before["max_pages"] != cv["max_pages"]:
        calls.append({"op": "document.set", "args": {"cv": cv_id, "max_pages": before["max_pages"]}})
    return calls


@op("document.optimize", write=True)
def document_optimize(call: Call) -> dict[str, Any]:
    """Change only the layout (density, page limit) so that the CV holds a page count and fills it, content untouched.
    `goal`: une_page (default) | deux_pages | auto (the fewest pages that read well, up to two) | libre (keep today's
    pages, fill them) | lisibilite (never tighter, text larger) | espace (never tighter, use the room). `target_fill`:
    the share of the last page to fill, 60 to 98 % (default: the CV's own `densite.cible`, else 90 %; the presets of the
    app are 80, 90 and 95). `priority`: equilibre (default) and lisibilite (the text and the line height grow first, up
    to a comfortable size, the gaps stop at 150 %) | espaces (the gaps grow before the text, as before ADR 0025). `advice: true` lists what the library could still add when the CV stays emptier than
    asked (the person chooses: nothing is added). `formats` (default: both, each searched on its own rung: the graphic
    format's `densite.niveau`, the ATS format's `densite.niveau_ats`; one alone moves only its own rung and leaves the
    other format unmeasured, said in `warning`). `apply: false` (or `dry_run`) only reports. Nothing is deleted or shortened: when it cannot fit, `ok` is false and
    `suggestions` say what to do (more pages, other format, which long items to cut: an editorial choice, made on
    request). `undo` holds the calls that put the layout back."""
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    goal = args.choice("goal", (*density.GOALS, *GOAL_ALIASES), default="une_page")
    goal = GOAL_ALIASES.get(goal, goal)
    formats = args.strings("formats", limit=2)
    unknown = [item for item in formats if item not in model.FORMATS]
    if unknown:
        raise ApiError(
            "invalid_input", f"Format(s) inconnu(s) : {', '.join(unknown)} (au choix : {', '.join(model.FORMATS)})."
        )
    formats = formats or list(model.FORMATS)  # one density serves both formats: measured together, the stricter decides
    target = args.integer("target_fill", low=density.TARGET_MIN, high=density.TARGET_MAX)
    priority = args.choice("priority", (*PRIORITIES, *PRIORITY_ALIASES), default="equilibre")
    classic = PRIORITY_ALIASES.get(priority, priority) == "espaces"
    advice = args.flag("advice")
    apply = args.flag("apply", True)
    confirm = args.flag("confirm")
    args.finish()
    if apply and not call.dry_run and not confirm:
        _confirm_replacing(cv, goal)
    snapshot = copy.deepcopy(cv)
    profile = _cv_profile(session, cv)
    call.close()
    from . import rendering

    outcome = rendering.optimize_cv(call.root, cv_id, profile, snapshot, goal, formats, target, classic)
    result: dict[str, Any] = {"cv": cv_id, **outcome.as_dict(), "applied": False}
    if advice:
        hints = {
            fmt: hint
            for fmt, row in outcome.after.items()
            if row and (hint := _advice(row.get("remaining_mm", 0), profile, snapshot, fmt))
        }
        result["advice"] = hints or "Rien à ajouter : la mise en page remplit déjà ce que la sélection permet."
    unmeasured = [fmt for fmt in model.FORMATS if fmt not in formats]
    if unmeasured:
        result["warning"] = (
            f"Le format {', '.join(unmeasured)} n’a pas été mesuré : il garde son échelon d’avant (sauf une densité "
            "personnalisée, remplacée) ; vérifiez-le avec document.fill avant d’exporter."
        )
    if not (apply and outcome.ok) or call.dry_run:
        return result
    session = call.reopen_for_write()
    _, cv = session.cv(args)
    if cv != snapshot or _cv_profile(session, cv) != profile:
        raise ApiError("conflict", "Le CV ou sa bibliothèque ont changé pendant l’optimisation : relancez-la.")
    before = density.apply(cv, outcome)
    done = session.commit(f"CV « {cv_id} » : mise en page optimisée ({density.GOALS[goal]})", cv=cv_id)
    result.update(applied=True, changed=done["changed"], revision=done["revision"], backup=done.get("backup"))
    result["undo"] = _undo(cv_id, before, cv)
    return result
