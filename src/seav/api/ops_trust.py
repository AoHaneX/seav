"""items.review|undo|resolve|reassess, prefs.get|set: what waits for a person, taking it back, preferences (no Qt).

An import or an addition settles by itself what its source and the validation mode allow (ops_items); these operations
look at what is left, undo a whole import or a whole grouped confirmation, settle the contradictions an import kept,
re-read what an older import left « à confirmer » against the sources the user still has, and give the assistant its
preferences (ADR 0027).
"""

from __future__ import annotations

import re
import secrets
from datetime import date
from typing import Any

from .. import generation_prefs, itemkinds, profile_import, suivi, trust
from .agent import op
from .core import ApiError, Args, Call, NeedsConfirmation, entry_args, resolve_inside
from .ops_items import (
    IMPORT_SUFFIXES,
    PREVIEW_ROWS,
    _group_preview,
    _matching,
    delete_items,
)

SOURCE_TEXT_MAX = 400_000  # characters of one source document used to check items


def _why(row: dict[str, Any]) -> str:
    if row.get("note"):
        return str(row["note"])
    level = row.get("confiance")
    return (
        trust.TRUST_LABELS[level]
        if level in trust.TRUST_LABELS
        else f"importé avant les niveaux de confiance ({row.get('source', 'source inconnue')})"
    )


# ------------------------------------------------------------------------------------------------ review


@op("items.review")
def items_review(call: Call) -> dict[str, Any]:
    """What is left to look at in a library: counts, the pending items grouped by source, the first ones with why they
    wait, and the contradictions an import kept. Compact by design (the count says how many there are)."""
    args = call.args
    session = call.read()
    code = session.code(args)
    limit = args.integer("limit", PREVIEW_ROWS, low=1, high=200) or PREVIEW_ROWS
    offset = args.integer("offset", 0, low=0, high=100_000) or 0
    profile = session.profile(code)
    entries = suivi.table(profile)
    every = list(itemkinds.iter_items(profile))
    pending = suivi.pending(profile, (suivi.PENDING,))
    translate = sum(1 for found in every if entries.get(found.id, {}).get("statut") == suivi.TO_TRANSLATE)
    sources: dict[str, dict[str, Any]] = {}
    for row in pending:
        group = sources.setdefault(
            str(row.get("source") or "—"), {"source": str(row.get("source") or "—"), "pending": 0, "kinds": {}}
        )
        group["pending"] += 1
        group["kinds"][row["kind"]] = group["kinds"].get(row["kind"], 0) + 1
    conflicts = suivi.conflicts(profile)
    return {
        "library": code,
        "revision": session.revision,
        "totals": {
            "items": len(every),
            "confirmed": len(every) - len(pending) - translate,
            "to_confirm": len(pending),
            "to_translate": translate,
            "conflicts": len(conflicts),
        },
        "by_source": sorted(sources.values(), key=lambda group: -group["pending"])[:10],
        "to_review": [
            {k: row[k] for k in ("id", "kind", "label") if k in row} | {"why": _why(row)}
            for row in pending[offset : offset + limit]
        ],
        **({"next_offset": offset + limit} if len(pending) > offset + limit else {}),
        "conflicts": conflicts[:limit],
    }


# ------------------------------------------------------------------------------------------------ undo


@op("items.undo", write=True)
def items_undo(call: Call) -> dict[str, Any]:
    """Take back a whole import or addition (`lot` of its answer: its items are deleted, a copy stays in the backups;
    needs `confirm: true`), or a whole grouped confirmation (`lot` « val-… »: its items wait again)."""
    args = call.args
    session = call.write()
    code = session.code(args)
    lot = args.text("lot", required=True, limit=64).strip()
    confirm = args.flag("confirm")
    profile = session.edit(code)
    if lot.startswith("val-"):
        back = suivi.unconfirm(profile, lot)
        if not back:
            raise ApiError("not_found", f"Aucune confirmation groupée « {lot} » dans cette bibliothèque.")
        return session.commit(f"{len(back)} confirmation(s) annulée(s)", library=code, waiting_again=len(back))
    ids = suivi.in_lot(profile, lot)
    if not ids:
        raise ApiError("not_found", f"Aucun import ni ajout « {lot} » dans cette bibliothèque.")
    for identifier, mine in suivi.table(profile).items():  # the contradictions this import kept go with it
        kept = [row for row in mine.get("conflit", ()) if not row.get("source", "").endswith(f"[{lot}]")]
        if len(kept) != len(mine.get("conflit", ())):
            suivi.put(profile, identifier, conflit=kept)
    return delete_items(session, code, profile, ids, confirm, "{n} élément(s) retiré(s) avec leur import", lot=lot)


# ------------------------------------------------------------------------------------------------ conflicts


@op("items.resolve", write=True)
def items_resolve(call: Call) -> dict[str, Any]:
    """Settle the contradictions kept on an item: `keep: existing` (the library's value stays) or `imported` (a later
    source's value replaces it: needs `confirm: true`). `field` limits it to one field."""
    args = call.args
    session = call.write()
    code = session.code(args)
    identifier = args.text("id", required=True, limit=64)
    keep = args.choice("keep", ("existing", "imported"), required=True)
    only = args.text("field", limit=64).strip()
    confirm = args.flag("confirm")
    profile = session.edit(code)
    found = itemkinds.get(profile, identifier)
    rows = [row for row in suivi.entry(profile, identifier).get("conflit", ()) if not only or row["champ"] == only]
    if not rows:
        raise ApiError("not_found", f"Aucune contradiction gardée sur « {identifier} ».")
    if keep == "imported":
        replaces = {
            row["champ"]: {"before": found.texts().get(row["champ"], ""), "after": row["valeur"]} for row in rows
        }
        if not confirm:
            raise NeedsConfirmation(
                "Ceci remplace des valeurs de la bibliothèque par celles d’une autre source.", {"replaces": replaces}
            )
        itemkinds.update(profile, identifier, {row["champ"]: row["valeur"] for row in rows})
    left = [row for row in suivi.entry(profile, identifier).get("conflit", ()) if row not in rows]
    suivi.put(profile, identifier, conflit=left)
    return session.commit(
        f"Contradiction résolue ({keep})", library=code, id=identifier, resolved=[row["champ"] for row in rows]
    )


# ------------------------------------------------------------------------------------------------ re-evaluation


def _corpus(call: Call, args: Args) -> list[tuple[str, str]]:
    """[(name, normalized text)] of the source documents the call hands over (`sources`: {name, markdown | path})."""
    out = []
    for index, entry in enumerate(args.entries("sources")):
        one = entry_args(entry, f"sources[{index}]")
        name = one.text("name", limit=120).strip()
        if one.has("markdown") == one.has("path"):
            raise ApiError("invalid_input", f"sources[{index}] : donnez « markdown » ou « path » (l’un des deux).")
        if one.has("markdown"):
            text = one.text("markdown", required=True, limit=SOURCE_TEXT_MAX)
        else:
            path = resolve_inside(one.text("path", required=True, limit=1000), call.folders())
            if path.suffix.lower() not in (*IMPORT_SUFFIXES, ".csv"):
                raise ApiError(
                    "invalid_input", f"sources[{index}] : format non géré ({path.suffix or 'sans extension'})."
                )
            if path.stat().st_size > SOURCE_TEXT_MAX * 2:
                raise ApiError("invalid_input", f"sources[{index}] : fichier trop volumineux.")
            text = path.read_bytes().decode("utf-8-sig", errors="replace")
            name = name or path.name
        one.finish()
        out.append((name or f"source {index + 1}", profile_import.key(text[:SOURCE_TEXT_MAX])))
    return out


def _says(corpus: str, text: str) -> bool:
    """Whether a source says this text (compared like the duplicates: no accents, case or spacing)."""
    wanted = profile_import.key(text)
    return bool(wanted) and re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", corpus) is not None


@op("items.reassess", write=True)
def items_reassess(call: Call) -> dict[str, Any]:
    """Re-read what older imports left « à confirmer » against `sources` (the user's original documents: {name,
    markdown|path}): what a source says word for word becomes usable (`as_trust`, default cv_fourni; `trust` only selects), the rest stays.
    Without sources nothing is claimed verified: the answer only groups what waits by source. In `strict` mode (or
    for a trust the mode does not settle) it needs `confirm: true`. `dry_run` shows the result. Undo: items.undo."""
    args = call.args
    session = call.write()
    code = session.code(args)
    mode = args.choice("validation_mode", trust.MODES, default="") or generation_prefs.validation_mode(call.root)
    confidence = args.choice("as_trust", ("cv_fourni", "document", "dit_a_l_ia"), default="cv_fourni")
    confirm = args.flag("confirm")
    corpora = _corpus(call, args)
    profile = session.edit(code)
    rows, _ = _matching(profile, args)
    kept: list[dict[str, Any]] = []
    matched: dict[str, str] = {}  # id -> name of the source that says it
    for row in rows:
        found = itemkinds.find(profile, row["id"])
        if found is None:
            continue
        texts = found.texts()
        parts = [texts.get(name, "") for name in found.kind.label if texts.get(name, "")]
        why = trust.doubts(found.kind.name, texts) or (
            ["niveau de confiance faible"] if row.get("confiance") in ("deduit", "incertain") else []
        )
        hit = (
            next((name for name, corpus in corpora if parts and all(_says(corpus, part) for part in parts)), "")
            if not why
            else ""
        )
        if hit:
            matched[row["id"]] = hit
        else:
            kept.append(
                {
                    "id": row["id"],
                    "kind": row["kind"],
                    "label": row["label"],
                    "why": why or ["absent des sources fournies"],
                }
            )
    sources: dict[str, int] = {}
    for row in rows:
        sources[str(row.get("source") or "—")] = sources.get(str(row.get("source") or "—"), 0) + 1
    result: dict[str, Any] = {
        "library": code,
        "verified": bool(corpora),
        "checked": len(rows),
        "confirmed": len(matched),
        "still_waiting": len(kept),
        "by_source": [
            {"source": name, "pending": count} for name, count in sorted(sources.items(), key=lambda s: -s[1])[:10]
        ],
        "to_review": kept[:PREVIEW_ROWS],
        "message": _sentence_reassess(len(rows), len(matched), len(kept), bool(corpora)),
    }
    if not matched:
        return session.commit("Réévaluation : rien à confirmer", **result)
    if not trust.settles(mode, confidence) and not confirm:
        raise NeedsConfirmation(
            f"{len(matched)} élément(s) trouvés mot pour mot dans vos sources seraient marqués confirmés.",
            _group_preview([row for row in rows if row["id"] in matched]),
        )
    lot = f"val-{date.today():%Y%m%d}-{secrets.token_hex(3)}"
    for identifier, name in matched.items():
        suivi.put(profile, identifier, confiance=confidence, note=f"retrouvé dans {name}"[: suivi.TEXT_MAX])
    done = suivi.confirm(profile, list(matched), by="reevaluation", lot=lot)
    return session.commit(f"Réévaluation : {len(done)} élément(s) confirmé(s)", lot=lot, **result)


def _sentence_reassess(checked: int, confirmed: int, left: int, verified: bool) -> str:
    if not verified:
        return f"{checked} information(s) en attente, aucune source fournie : rien n’a pu être vérifié."
    return f"{checked} information(s) relues : {confirmed} retrouvée(s) dans vos sources et utilisable(s), {left} à vérifier."


# ------------------------------------------------------------------------------------------------ preferences


@op("prefs.get")
def prefs_get(call: Call) -> dict[str, Any]:
    """The preferences « Génération avec une IA » of the workspace (language, theme, formats, pages, target fill,
    strategy, editorial tone, autonomy, validation mode, free instruction). `compact: true`: the short form."""
    call.args.finish()
    prefs = generation_prefs.get(call.root)
    return {"preferences": prefs, "defaults_changed": generation_prefs.compact(prefs)}


@op("prefs.set", write=True)
def prefs_set(call: Call) -> dict[str, Any]:
    """Change preferences: `preferences` is a (partial) object, groups merge; `reset: true` goes back to the defaults.
    The free `instruction` never overrides a permission, a security rule or a restriction on files."""
    args = call.args
    call.write()
    patch = args.mapping("preferences")
    reset = args.flag("reset")
    args.finish()
    if not patch and not reset:
        raise ApiError("invalid_input", "Donnez « preferences » (objet) ou « reset: true ».")
    try:
        if call.dry_run:
            prefs = generation_prefs.preview(call.root, patch, reset)
        else:
            prefs = generation_prefs.reset(call.root) if reset else generation_prefs.get(call.root)
            prefs = generation_prefs.update(call.root, patch) if patch else prefs
    except generation_prefs.PrefsError as error:
        raise ApiError("invalid_input", str(error)) from None
    return {"changed": True, "preferences": prefs, **({"dry_run": True} if call.dry_run else {})}
