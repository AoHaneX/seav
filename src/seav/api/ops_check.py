"""validate.*, export.*: quality checks, PDF export, backups and data packages (Qt only when a PDF is printed)."""

from __future__ import annotations

import dataclasses
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import (
    __version__,
    backups,
    checks,
    concurrency,
    data_package,
    docx_export,
    engine,
    fill,
    itemkinds,
    model,
    overrides,
    progress,
    suivi,
)
from .agent import op
from .core import ApiError, Call, NeedsConfirmation, Session, resolve_inside

MAX_FINDINGS = 60
MAX_PDF_BATCH = 6


def _finding(finding: checks.Finding) -> dict[str, Any]:
    target = finding.target
    return {
        "id": finding.id,
        "severity": finding.severity,
        "format": finding.format,
        "title": finding.title,
        "explanation": finding.explanation,
        "how_to_fix": finding.how_to_fix,
        **({"where": dataclasses.asdict(target)} if dataclasses.is_dataclass(target) else {}),
    }


def _theme(session: Session) -> str:
    try:
        return (session.root / "styles" / "theme.css").read_text(encoding="utf-8")
    except OSError:
        return ""


def _tally(findings: list[checks.Finding]) -> dict[str, int]:
    return {name: sum(1 for item in findings if item.severity == name) for name in checks.SEVERITIES}


def _layout_view(measures: dict[str, Any]) -> dict[str, Any]:
    view = {}
    for fmt, row in measures.items():
        measure = row["measure"]
        view[fmt] = {
            "printable": row["ok"],
            "message": row["message"],
            **({"pages": measure.pages, "verdict": measure.verdict} if measure is not None else {}),
            **({"fill": measure.fill.as_dict()} if measure is not None and measure.fill is not None else {}),
        }
    return view


def review(
    session: Session, cv_id: str, cv: dict[str, Any], *, final: bool = False, measures: dict[str, Any] | None = None
) -> dict[str, Any]:
    """The quality checks of a CV as the API answers them (`measures`: the pages measured, when asked)."""
    profile = session.profile(cv["langue"])
    theme = _theme(session)
    html = checks.ats_html(profile, cv, theme)
    findings = checks.check_cv(
        profile,
        cv,
        theme=theme,
        measurements={fmt: row["measure"] for fmt, row in (measures or {}).items() if row["measure"] is not None},
        html={"ats": html} if html else None,
        final=final,
        example=progress.starter_example(),
    )
    blocking = [item for item in findings if item.severity == checks.BLOQUANT]
    result: dict[str, Any] = {
        "cv": cv_id,
        "counts": _tally(findings),
        "ready_for_final": not engine.final_blockers(profile, cv) and not blocking,
        "findings": [_finding(item) for item in findings[:MAX_FINDINGS]],
        "findings_omitted": max(0, len(findings) - MAX_FINDINGS),
    }
    if measures is not None:
        result["layout"] = _layout_view(measures)
    stale = [row for row in overrides.listing(profile, cv) if row["stale"]]
    if stale:
        result["stale_rewordings"] = [{key: row[key] for key in ("id", "field", "original", "text")} for row in stale]
    shown = suivi.visible_ids(profile, cv)
    waiting = [row for row in suivi.pending(profile, (suivi.TO_TRANSLATE,)) if row["id"] in shown]
    if waiting:
        result["not_translated_shown"] = waiting
    return result


@op("validate.cv")
def validate_cv(call: Call) -> dict[str, Any]:
    """The quality checks of a CV (findings: blocking, to check, advice). `final: true` judges it as a final export;
    `measure: true` also prints it in memory to check the layout and the number of pages (a few seconds)."""
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    final = args.flag("final")
    measure = args.flag("measure")
    measures: dict[str, Any] | None = None
    if measure:
        from .rendering import measure_cv

        call.close()  # the lock is not needed while the page is measured
        measures = measure_cv(call.root, cv_id, session.profile(cv["langue"]), cv)
    return review(session, cv_id, cv, final=final, measures=measures)


@op("validate.final")
def validate_final(call: Call) -> dict[str, Any]:
    """What would stop a final PDF of this CV (no printing): « à confirmer » marks, missing contacts, unconfirmed items."""
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    profile = session.profile(cv["langue"])
    blockers = engine.final_blockers(profile, cv)
    return {
        "cv": cv_id,
        "ready": not blockers,
        "blockers": blockers,
        "items_to_confirm": suivi.pending_for_cv(profile, cv),
    }


@op("validate.workspace")
def validate_workspace(call: Call) -> dict[str, Any]:
    """The integrity of all the data: file problems, duplicated ids, bad tracking, what waits for the user."""
    session = call.read()
    ws = session.work
    problems = model.check_workspace(ws)
    per_library = {}
    for code, library in ws.libraries.items():
        profile = model.compose(ws.common, library)
        per_library[code] = {
            "duplicated_ids": itemkinds.duplicates(profile),
            "tracking_problems": suivi.problems(profile),
            "to_confirm": len(suivi.pending(profile, (suivi.PENDING,))),
            "to_translate": len(suivi.pending(profile, (suivi.TO_TRANSLATE,))),
        }
    stale = {
        cv_id: [
            row["id"]
            for row in overrides.listing(model.compose(ws.common, ws.libraries[cv["langue"]]), cv)
            if row["stale"]
        ]
        for cv_id, cv in ws.cvs.items()
        if cv["langue"] in ws.libraries
    }
    ok = not problems and not any(row["duplicated_ids"] or row["tracking_problems"] for row in per_library.values())
    return {
        "ok": ok,
        "problems": problems[:MAX_FINDINGS],
        "libraries": per_library,
        "stale_rewordings": {cv_id: ids for cv_id, ids in stale.items() if ids},
    }


# ------------------------------------------------------------------------------------------------ export


def _output_files(root: Path) -> list[dict[str, Any]]:
    rows = []
    folder = root / "output"
    if folder.is_dir():
        for path in folder.glob("*.pdf"):
            if path.name.endswith(".pending.pdf") or not path.is_file():
                continue
            info = path.stat()
            rows.append(
                {
                    "name": path.name,
                    "size_kb": max(1, round(info.st_size / 1024)),
                    "date": datetime.fromtimestamp(info.st_mtime).isoformat(timespec="seconds"),
                }
            )
    return sorted(rows, key=lambda row: row["date"], reverse=True)


@op("export.pdf")
def export_pdf(call: Call) -> dict[str, Any]:
    """Print CVs to PDF (checked, read back, never over an existing file). `cv` or `cvs`; `formats` (graphique, ats; default:
    the CV's own); `final: true` refuses what is not ready for sending. `dest_dir` also copies the PDFs to an allowed folder."""
    args = call.args
    session = call.read()
    wanted = [args.text("cv", limit=64)] if args.has("cv") else args.strings("cvs", limit=MAX_PDF_BATCH)
    if not wanted:
        raise ApiError("invalid_input", "Donnez « cv » (un identifiant) ou « cvs » (une liste).")
    formats = args.strings("formats", limit=2)
    unknown = [item for item in formats if item not in model.FORMATS]
    if unknown:
        raise ApiError(
            "invalid_input", f"Format(s) inconnu(s) : {', '.join(unknown)} (au choix : {', '.join(model.FORMATS)})."
        )
    final = args.flag("final")
    dest = args.text("dest_dir", limit=1000)
    folder = resolve_inside(dest, call.folders()) if dest else None
    args.finish()
    plan = []
    for cv_id in dict.fromkeys(wanted):
        cv = session.work.cvs.get(cv_id)
        if cv is None:
            raise ApiError("not_found", f"Aucun CV « {cv_id} ».")
        profile = session.profile(cv["langue"])
        if final:
            blockers = engine.final_blockers(profile, cv)
            if blockers:
                raise ApiError(
                    "invalid_input", f"« {cv_id} » n’est pas prêt pour un export final.", {"blockers": blockers}
                )
        if not (profile.get("nom") or "").strip():
            raise ApiError("invalid_input", "Le profil n’a pas de nom : rien à imprimer pour l’instant.")
        plan.append((cv_id, cv, profile, formats or ["ats" if cv["template"] == "ats.html" else "graphique"]))
    if call.dry_run:
        return {"dry_run": True, "would_print": [{"cv": item[0], "formats": item[3]} for item in plan]}
    call.close()  # printing takes seconds: the files are not held meanwhile
    from .rendering import page_count, print_cv

    made: list[dict[str, Any]] = []
    verified: list[str] = []
    for cv_id, cv, profile, fmts in plan:
        printed = print_cv(call.root, cv_id, fmts, final, profile, cv)
        verified += printed["verified"]
        for fmt, path in zip(fmts, printed["files"], strict=True):
            row = {"cv": cv_id, "format": fmt, "name": path.name, "pages": page_count(path), "folder": "output"}
            read = fill.of_pdf(path, fmt, int(cv.get("max_pages") or 1), printed["measures"].get(fmt))
            if read is not None:
                row.update(words=read.words, fill_pct=read.percent, remaining_mm=round(read.remaining_mm))
            if folder is not None:
                target = engine.next_available_path(folder / path.name)
                shutil.copy2(path, target)
                row["copied_as"] = target.name
            made.append(row)
    concurrency.journal(
        call.root, {"op": call.op, "resume": f"{len(made)} PDF créé(s)", "fichiers": [row["name"] for row in made]}
    )
    return {"files": made, "verified": list(dict.fromkeys(verified)), "final": final}


@op("export.docx")
def export_docx(call: Call) -> dict[str, Any]:
    """Write CVs as Word files (.docx) to edit them in Word or LibreOffice: one column, the CV's own sections, order and
    rewordings, real links, no picture and no decor (the ATS content, not the graphic page: it does not replace the
    PDF). `cv` or `cvs`; `final: true` refuses what is not ready for sending; `dest_dir` also copies the files there."""
    args = call.args
    session = call.read()
    wanted = [args.text("cv", limit=64)] if args.has("cv") else args.strings("cvs", limit=MAX_PDF_BATCH)
    if not wanted:
        raise ApiError("invalid_input", "Donnez « cv » (un identifiant) ou « cvs » (une liste).")
    final = args.flag("final")
    dest = args.text("dest_dir", limit=1000)
    folder = resolve_inside(dest, call.folders()) if dest else None
    args.finish()
    plan = []
    for cv_id in dict.fromkeys(wanted):
        cv = session.work.cvs.get(cv_id)
        if cv is None:
            raise ApiError("not_found", f"Aucun CV « {cv_id} ».")
        profile = session.profile(cv["langue"])
        blockers = engine.final_blockers(profile, cv) if final else []
        if blockers:
            raise ApiError("invalid_input", f"« {cv_id} » n’est pas prêt pour un export final.", {"blockers": blockers})
        if not (profile.get("nom") or "").strip():
            raise ApiError("invalid_input", "Le profil n’a pas de nom : rien à écrire pour l’instant.")
        plan.append((cv_id, cv, profile))
    if call.dry_run:
        return {"dry_run": True, "would_write": [item[0] for item in plan]}
    made: list[dict[str, Any]] = []
    for cv_id, cv, profile in plan:
        path = docx_export.write_cv(profile, cv, call.root / "output")
        row = {"cv": cv_id, "name": path.name, "folder": "output"}
        if folder is not None:
            target = engine.next_available_path(folder / path.name)
            shutil.copy2(path, target)
            row["copied_as"] = target.name
        made.append(row)
    concurrency.journal(
        call.root,
        {"op": call.op, "resume": f"{len(made)} fichier(s) Word créé(s)", "fichiers": [r["name"] for r in made]},
    )
    return {"files": made, "final": final}


@op("export.list")
def export_list(call: Call) -> dict[str, Any]:
    call.read()
    return {"folder": "output", "files": _output_files(call.root)[:100]}


@op("export.data_package")
def export_data_package(call: Call) -> dict[str, Any]:
    """A zip of all the data in an allowed folder."""
    args = call.args
    session = call.read()
    folder = resolve_inside(args.text("dest_dir", required=True, limit=1000), call.folders())
    if call.dry_run:
        return {"dry_run": True}
    try:
        path = data_package.export_all(session.root, folder, __version__)
    except (data_package.PackageError, OSError) as error:
        raise ApiError("io_error", f"Export impossible : {error}") from None
    return {"file": path.name, "folder": str(path.parent)}


@op("export.backups")
def export_backups(call: Call) -> dict[str, Any]:
    limit = call.args.integer("limit", 30, low=1, high=200) or 30
    call.read()
    rows = backups.list_backups(call.root)
    return {
        "total": len(rows),
        "backups": [
            {
                "name": row.name,
                "date": row.when.isoformat(timespec="seconds"),
                "kind": row.kind,
                "cvs": row.cv_names,
                "restorable": row.restorable,
                **({"why_not": row.note} if row.note else {}),
            }
            for row in rows[:limit]
        ],
    }


@op("export.restore", write=True)
def export_restore(call: Call) -> dict[str, Any]:
    """Put a backup back as the data. The current state is saved first in a new backup. Needs `confirm: true`."""
    args = call.args
    session = call.write()
    name = args.text("backup", required=True, limit=120)
    confirm = args.flag("confirm")
    found = next((row for row in backups.list_backups(call.root) if row.name == name), None)
    if found is None:
        raise ApiError("not_found", f"Aucune sauvegarde « {name} » (export.backups les liste).")
    if not found.restorable:
        raise ApiError("invalid_input", found.note or "Cette sauvegarde ne peut pas être restaurée.")
    if not confirm:
        raise NeedsConfirmation(
            "Les données actuelles vont être remplacées par cette sauvegarde (une copie des données actuelles est gardée).",
            {"backup": name, "date": found.when.isoformat(timespec="seconds"), "cvs": found.cv_names},
        )
    args.finish()
    if call.dry_run:
        return {"dry_run": True, "changed": True, "revision": session.revision}
    try:
        safety = backups.restore(call.root, found)
    except (data_package.PackageError, OSError) as error:
        raise ApiError("io_error", str(error)) from None
    revision = concurrency.revision(call.root)
    concurrency.journal(
        call.root,
        {
            "op": call.op,
            "resume": f"Sauvegarde {name} restaurée",
            "sauvegarde": safety.name,
            "revision_avant": session.revision,
            "revision": revision,
        },
    )
    return {"changed": True, "revision": revision, "backup": safety.name}
