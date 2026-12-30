"""items.*, import.*: the items of a library (add, change, confirm, archive, delete) and bulk import (no Qt).

What an assistant adds is tagged in the library's `suivi` as « à confirmer » with where it came from; it is never
printed in a final CV before the user confirmed it. Nothing that exists is replaced without `confirm: true`.
"""

from __future__ import annotations

import json
import secrets
from datetime import date
from typing import Any

from .. import generation_prefs, itemkinds, model, profile_import, profile_markdown, search, suivi, trust
from .agent import op
from .core import ApiError, Args, Call, NeedsConfirmation, entry_args, located, resolve_inside

SOURCE_LIMIT = 300
PREVIEW_ROWS = 20  # rows of a preview: the count says the rest
STATUS_FILTERS = ("any", suivi.PENDING, suivi.TO_TRANSLATE, "confirmed")
SECTION_KIND = {  # section of an import draft -> kind of item
    "liens": "lien",
    "langues": "langue",
    "formations": "formation",
    "experiences": "experience",
    "competences": "competence",
    "projets": "projet",
    "certifications": "certification",
    "centres_interet": "interet",
    "competences_transversales": "transversale",
    "complements": "complement",
}
IMPORT_SUFFIXES = (".md", ".markdown", ".txt", ".json")
FACT_FIELDS = {  # what a later source may contradict (a description reworded is not a contradiction)
    "experiences": ("periode", "contrat"),
    "formations": ("periode", "organisme"),
    "langues": ("niveau",),
    "certifications": ("date", "organisme"),
    "projets": ("type",),
}


def _kinds(args: Args, name: str = "kinds") -> set[str] | None:
    names = args.strings(name)
    unknown = [item for item in names if item not in itemkinds.KINDS]
    if unknown:
        raise ApiError(
            "invalid_input", f"Genre(s) inconnu(s) : {', '.join(unknown)} (au choix : {', '.join(itemkinds.KINDS)})."
        )
    return set(names) or None


def _family(found: itemkinds.Located) -> list[str]:
    """The id of an item and of what it holds (its missions, chips, acquis, technologies...)."""
    family = [found.id]
    if found.kind.name == "experience":
        family += found.holder["missions"]
    elif found.kind.name == "competence":
        family += (chip["id"] for chip in found.holder["elements"])
    if found.kind.key in model.SUBLISTS and not found.kind.parent:
        family += (item["id"] for _, item in model.sub_items(found.holder, found.kind.key))
    return family


def _tag(
    profile: dict[str, Any],
    identifiers: list[str],
    *,
    pending: bool,
    origin: str,
    source: str,
    note: str = "",
    confidence: str = "",
    lot: str = "",
    by: str = "",
) -> None:
    today = date.today().isoformat()
    for identifier in identifiers:
        suivi.put(
            profile,
            identifier,
            statut=suivi.PENDING if pending else "",
            origine=origin,
            source=source,
            date=today,
            note=note,
            confiance=confidence,
            lot=lot,
            valide_par="" if pending else by,
        )


def _new_lot() -> str:
    return f"lot-{date.today():%Y%m%d}-{secrets.token_hex(3)}"


def _mode(args: Args, call: Call) -> str:
    """The validation mode of a call: its `validation_mode`, else the workspace's preference (automatic by default)."""
    return args.choice("validation_mode", trust.MODES, default="") or generation_prefs.validation_mode(call.root)


def _grade(
    profile: dict[str, Any],
    identifiers: list[str],
    *,
    mode: str,
    confidence: str,
    origin: str,
    source: str,
    lot: str,
    uncertain: list[str],
    doubt: bool = True,
) -> dict[str, Any]:
    """Tag new items one by one: usable at once when the source and the mode allow it and nothing is doubtful, else
    « à confirmer » with the reason. Returns the counts and the items to look at."""
    usable, review = 0, []
    by_id = itemkinds.index(profile)
    for identifier in identifiers:
        found = by_id[identifier]
        texts = found.texts()
        reasons = (
            trust.doubts(found.kind.name, texts) if doubt and confidence != "utilisateur" else []
        )  # typed: not doubted
        level = confidence
        if uncertain and trust.flagged(uncertain, found.label(), texts):
            level, reasons = "incertain", [*reasons, "signalé comme incertain par l’assistant"]
        sure = trust.settles(mode, level) and not reasons
        _tag(
            profile,
            [identifier],
            pending=not sure,
            origin=origin,
            source=source,
            note="; ".join(reasons),
            confidence=level,
            lot=lot,
            by="automatique",
        )
        if sure:
            usable += 1
        else:
            review.append(
                {
                    "id": identifier,
                    "kind": found.kind.name,
                    "label": found.label(),
                    "why": reasons or [trust.TRUST_LABELS[level]],
                }
            )
    return {"usable_now": usable, "to_review": review}


def _sentence(total: int, usable: int, review: int, conflicts: int = 0) -> str:
    text = f"{total} information(s) importée(s), {usable} utilisable(s) immédiatement et {review} élément(s) à vérifier"
    return text + (f", {conflicts} contradiction(s) gardée(s) avec leur source" if conflicts else "")


# ------------------------------------------------------------------------------------------------ reading


@op("items.list")
def items_list(call: Call) -> dict[str, Any]:
    """The items of a library, filtered by kind, parent or status. Without `kinds`, the top-level kinds (missions and chips
    come inside their experience or skill group)."""
    args = call.args
    session = call.read()
    code = session.code(args)
    kinds = _kinds(args)
    parent = args.text("parent", limit=64)
    status = args.choice("status", STATUS_FILTERS, default="any")
    archived = args.flag("include_archived")
    limit = args.integer("limit", 100, low=1, high=200) or 100
    offset = args.integer("offset", 0, low=0, high=100_000) or 0
    profile = session.profile(code)
    rows = []
    for found in itemkinds.iter_items(profile):
        if kinds is None and found.kind.parent:
            continue
        if kinds is not None and found.kind.name not in kinds:
            continue
        if parent and found.parent != parent:
            continue
        mine = suivi.status_of(profile, found.id)
        if (status == "confirmed" and mine) or (status in suivi.STATUSES and mine != status):
            continue
        if not archived and suivi.is_archived(profile, found.id):
            continue
        rows.append(found)
    return {
        "library": code,
        "revision": session.revision,
        "total": len(rows),
        "items": [suivi.present(profile, found) for found in rows[offset : offset + limit]],
        **({"next_offset": offset + limit} if len(rows) > offset + limit else {}),
    }


@op("items.get")
def items_get(call: Call) -> dict[str, Any]:
    """Items by id, with their fields, sub-lists (missions, acquis...) and tracking; `fields` keeps only the fields you name."""
    args = call.args
    session = call.read()
    code = session.code(args)
    identifiers = args.strings("ids", required=True)
    wanted = args.strings("fields")
    profile = session.profile(code)
    items = [suivi.present(profile, itemkinds.get(profile, item)) for item in identifiers]
    if wanted:  # only these fields (and the id and the kind): a long description is read when it is needed
        items = [{key: value for key, value in item.items() if key in ("id", "kind", *wanted)} for item in items]
    return {"library": code, "items": items}


# ------------------------------------------------------------------------------------------------ writing


@op("items.add", write=True)
def items_add(call: Call) -> dict[str, Any]:
    """Add items (a batch). Each entry: {kind, fields, parent?, position?, source?}. What looks like an existing item
    is not added (it is reported with the id it resembles) unless `allow_similar`. New items are « à confirmer »
    unless `user_confirmed` (the user said so). They are in no CV yet: choose them with document.select."""
    args = call.args
    session = call.write()
    code = session.code(args)
    entries = args.entries("entries", required=True)
    default_source = args.text("source", limit=SOURCE_LIMIT).strip()
    confirmed = args.flag("user_confirmed")
    # without `trust` the assistant did not say where it knows this from: it waits for the person, as before
    confidence = args.choice("trust", suivi.TRUSTS, default="utilisateur" if confirmed else "deduit")
    mode = _mode(args, call)
    lot = _new_lot()
    allow_similar = args.flag("allow_similar")
    profile = session.edit(code)
    added, skipped = [], []
    for index, entry in enumerate(entries):
        where = f"entries[{index}]"
        one = entry_args(entry, where)
        kind = one.choice("kind", tuple(itemkinds.KINDS), required=True)
        fields = one.mapping("fields", required=True)
        parent = one.text("parent", limit=64) or None
        position = one.integer("position", None, low=0, high=10_000)
        source = one.text("source", limit=SOURCE_LIMIT).strip() or default_source or "ajouté par un assistant"
        one.finish()
        if not allow_similar:
            like = located(where, lambda: search.similar(profile, kind, fields, parent))
            if like:
                skipped.append({"entry": index, "reason": "similar", "similar_to": like})
                continue
        found = located(where, lambda: itemkinds.add(profile, kind, fields, parent, position))
        graded = _grade(
            profile,
            _family(found),
            mode="automatic" if confirmed else mode,
            confidence=confidence,
            origin="assistant",
            source=source,
            lot=lot,
            uncertain=[],
        )
        waiting = bool(graded["to_review"])
        added.append(
            {
                "entry": index,
                "id": found.id,
                "kind": kind,
                "label": found.label(),
                "status": suivi.PENDING if waiting else "confirmed",
                **({"why": graded["to_review"][0]["why"]} if waiting else {}),
            }
        )
    result = session.commit(
        f"{len(added)} élément(s) ajouté(s)",
        library=code,
        added=added,
        skipped=skipped,
        **({"lot": lot} if added else {}),
    )
    result["note"] = "Ces éléments ne sont dans aucun CV : choisissez-les avec document.select."
    return result


@op("items.update", write=True)
def items_update(call: Call) -> dict[str, Any]:
    """Change fields of items (a batch of {id, fields}). Replacing a filled field of an item the user owns needs
    `confirm: true`; the items an assistant added and nobody confirmed yet can be corrected freely."""
    args = call.args
    session = call.write()
    code = session.code(args)
    entries = args.entries("entries", required=True)
    confirm = args.flag("confirm")
    profile = session.edit(code)
    changed, replaced = [], []
    for index, entry in enumerate(entries):
        where = f"entries[{index}]"
        one = entry_args(entry, where)
        identifier = one.text("id", required=True, limit=64)
        fields = one.mapping("fields", required=True)
        one.finish()
        mine = suivi.status_of(profile, identifier)
        changes = located(where, lambda: itemkinds.update(profile, identifier, fields))
        if not changes:
            continue
        rows = [{"field": name, "before": before, "after": after} for name, (before, after) in changes.items()]
        changed.append({"id": identifier, "changes": rows})
        if mine == suivi.TO_TRANSLATE:
            suivi.put(profile, identifier, statut="")  # a text written over a copy to translate: it is translated
        elif mine != suivi.PENDING:
            kept = [row for row in rows if row["before"].strip()]
            if kept:
                replaced.append(
                    {"id": identifier, "label": itemkinds.get(profile, identifier).label(), "changes": kept}
                )
    if replaced and not confirm:
        raise NeedsConfirmation("Ceci remplace des textes déjà dans la bibliothèque.", {"replaces": replaced})
    return session.commit(f"{len(changed)} élément(s) modifié(s)", library=code, updated=changed)


@op("items.set_status", write=True)
def items_set_status(call: Call) -> dict[str, Any]:
    """Flag items « à confirmer » or « à traduire » (with an optional note), so that the user looks at them."""
    args = call.args
    session = call.write()
    code = session.code(args)
    identifiers = args.strings("ids", required=True)
    status = args.choice("status", suivi.STATUSES, required=True)
    note = args.text("note", limit=suivi.TEXT_MAX)
    profile = session.edit(code)
    for identifier in identifiers:
        itemkinds.get(profile, identifier)
        suivi.put(profile, identifier, statut=status, **({"note": note} if note else {}))
    return session.commit(f"{len(identifiers)} élément(s) marqué(s) {status}", library=code, ids=identifiers)


def _matching(profile: dict[str, Any], args: Args) -> tuple[list[dict[str, Any]], bool]:
    """The pending items a grouped selection names: (rows, whether the call named a group)."""
    source = profile_import.key(args.text("source", limit=SOURCE_LIMIT))
    lot, origin = args.text("lot", limit=64).strip(), args.choice("origin", suivi.ORIGINS, default="")
    kinds, confidence = _kinds(args), args.choice("trust", suivi.TRUSTS, default="")
    group = bool(source or lot or origin or kinds or confidence)
    rows = [
        row
        for row in suivi.pending(profile, (suivi.PENDING,))
        if (not source or source in profile_import.key(row.get("source", "")))
        and (not lot or row.get("lot") == lot)
        and (not origin or row.get("origine") == origin)
        and (kinds is None or row["kind"] in kinds)
        and (not confidence or row.get("confiance") == confidence)
    ]
    return rows, group


def _group_preview(rows: list[dict[str, Any]]) -> dict[str, Any]:
    kinds: dict[str, int] = {}
    for row in rows:
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
    shown = rows[:PREVIEW_ROWS]
    return {
        "count": len(rows),
        "by_kind": kinds,
        "items": shown,
        **({"more": len(rows) - len(shown)} if len(rows) > len(shown) else {}),
    }


@op("items.confirm", write=True)
def items_confirm(call: Call) -> dict[str, Any]:
    """Mark items as confirmed (the user checked them, or asked for it). Needs `confirm: true`. Name them by `ids`, or by
    group: `all: true`, or `source` (text of the source), `lot` (an import or an addition), `origin`, `kinds` (a
    category), `trust`. The answer has a `lot` to undo the whole confirmation (items.undo)."""
    args = call.args
    session = call.write()
    code = session.code(args)
    everything = args.flag("all")
    identifiers = args.strings("ids")
    confirm = args.flag("confirm")
    profile = session.edit(code)
    grouped, group = _matching(profile, args)
    if bool(identifiers) == bool(everything or group):
        raise ApiError(
            "invalid_input",
            "Donnez « ids », ou un groupe : « all: true », « source », « lot », « origin », « kinds », « trust ».",
        )
    if identifiers:
        wanted: set[str] = set()
        for identifier in identifiers:
            found = itemkinds.find(profile, identifier)
            if found is None:
                raise ApiError("not_found", f"Aucun élément « {identifier} » dans cette bibliothèque.")
            wanted.update(_family(found))  # confirming an experience or a skill group confirms what it holds
        rows = [row for row in suivi.pending(profile) if row["id"] in wanted]
    else:
        rows = grouped
    if not rows:
        return session.commit("Rien à confirmer", library=code, confirmed=[])
    if not confirm:
        raise NeedsConfirmation(
            f"{len(rows)} élément(s) seraient marqués comme confirmés : l’utilisateur doit les avoir relus ou l’avoir demandé.",
            _group_preview(rows),
        )
    lot = f"val-{date.today():%Y%m%d}-{secrets.token_hex(3)}"
    done = suivi.confirm(profile, [row["id"] for row in rows], by="utilisateur", lot=lot)
    return session.commit(
        f"{len(done)} élément(s) confirmé(s)",
        library=code,
        confirmed=done,
        count=len(done),
        lot=lot,
    )


@op("items.archive", write=True)
def items_archive(call: Call) -> dict[str, Any]:
    """Archive items (kept in the library, left out of the lists and of `select: all`) or bring them back (`restore: true`)."""
    args = call.args
    session = call.write()
    code = session.code(args)
    identifiers = args.strings("ids", required=True)
    back = args.flag("restore")
    profile = session.edit(code)
    for identifier in identifiers:
        itemkinds.get(profile, identifier)
        suivi.put(profile, identifier, archive=not back)
    return session.commit(
        f"{len(identifiers)} élément(s) {'restauré(s)' if back else 'archivé(s)'}", library=code, ids=identifiers
    )


def delete_items(
    session: Any, code: str, profile: dict[str, Any], identifiers: list[str], confirm: bool, summary: str, **extra: Any
) -> dict[str, Any]:
    """Remove items for good (a copy stays in the backups); without `confirm` only the preview: what goes and which CVs
    show it. Shared by items.delete and the undo of an import."""
    targets = [itemkinds.get(profile, identifier) for identifier in identifiers]
    family = {member for found in targets for member in _family(found)}
    used = {
        cv_id: sorted(family & suivi.visible_ids(profile, cv, any_section=True))
        for cv_id, cv in session.cvs_of(code).items()
        if family & suivi.visible_ids(profile, cv, any_section=True)
    }
    if not confirm:
        raise NeedsConfirmation(
            f"{len(targets)} élément(s) vont être supprimés de la bibliothèque « {code} ».",
            {
                "items": [
                    {"id": found.id, "kind": found.kind.name, "label": found.label()}
                    for found in targets[:PREVIEW_ROWS]
                ],
                "count": len(targets),
                "shown_in_cvs": used,
            },
        )
    removed = []
    for identifier in identifiers:
        found = itemkinds.find(profile, identifier)
        if found is not None:
            removed.append({"id": found.id, "label": found.label()})
            itemkinds.remove(profile, identifier)
    suivi.prune(profile)
    return session.commit(
        summary.format(n=len(removed)), library=code, removed=removed, cvs_updated=sorted(used), **extra
    )


@op("items.delete", write=True)
def items_delete(call: Call) -> dict[str, Any]:
    """Delete items for good (a copy stays in the backups). Needs `confirm: true`; the preview lists the CVs that show them."""
    args = call.args
    session = call.write()
    code = session.code(args)
    identifiers = args.strings("ids", required=True)
    confirm = args.flag("confirm")
    profile = session.edit(code)
    return delete_items(session, code, profile, identifiers, confirm, "{n} élément(s) supprimé(s)")


@op("items.move", write=True)
def items_move(call: Call) -> dict[str, Any]:
    args = call.args
    session = call.write()
    code = session.code(args)
    identifier = args.text("id", required=True, limit=64)
    position = args.integer("position", None, low=0, high=10_000)
    if position is None:
        raise ApiError("invalid_input", "Il manque « position » (0 = en premier).")
    profile = session.edit(code)
    itemkinds.get(profile, identifier)
    final = itemkinds.move(profile, identifier, position)
    return session.commit("Élément déplacé", library=code, id=identifier, position=final)


# ------------------------------------------------------------------------------------------------ import


def _text_field(value: Any, where: str, limit: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ApiError("invalid_input", f"{where} doit être un texte.")
    text = value.strip()
    if len(text) > limit:
        raise ApiError("invalid_input", f"{where} est trop long ({limit} caractères au plus).")
    return text


def draft_from_data(data: Any) -> dict[str, Any]:
    """An import draft from JSON of the shape `profile_markdown.draft_of` gives (checked, never trusted)."""
    if not isinstance(data, dict):
        raise ApiError("invalid_input", "« data » doit être un objet (voir import.template pour sa forme).")
    draft = profile_markdown.empty_draft()
    known = {*profile_markdown.IDENTITY_KEYS, *(section.key for section in profile_markdown.SECTIONS[1:])}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ApiError(
            "invalid_input",
            f"Clé(s) inconnue(s) dans « data » : {', '.join(unknown)} (connues : {', '.join(sorted(known))}).",
        )
    for name in profile_markdown.IDENTITY_KEYS:
        draft[name] = _text_field(data.get(name), f"data.{name}", profile_markdown.SHORT_LIMIT)
    for section in profile_markdown.SECTIONS[1:]:
        rows = data.get(section.key)
        if rows is None:
            continue
        if not isinstance(rows, list) or len(rows) > profile_markdown.MAX_ITEMS:
            raise ApiError(
                "invalid_input",
                f"data.{section.key} doit être une liste de {profile_markdown.MAX_ITEMS} éléments au plus.",
            )
        out: list[Any] = []
        for number, row in enumerate(rows):
            where = f"data.{section.key}[{number}]"
            if section.layout == "bullets":
                text = _text_field(row, where, profile_markdown.LONG_LIMIT)
                if text:
                    out.append(text)
                continue
            if not isinstance(row, dict):
                raise ApiError("invalid_input", f"{where} doit être un objet.")
            keys = [section.title_field.key if section.title_field else "", *(field.key for field in section.fields)]
            extra = sorted(set(row) - set(keys))
            if extra:
                raise ApiError(
                    "invalid_input", f"{where} : champ(s) inconnu(s) {', '.join(extra)} (connus : {', '.join(keys)})."
                )
            item: dict[str, Any] = {}
            for field in (section.title_field, *section.fields):
                if field is None:
                    continue
                if field.kind == "list":
                    texts = row.get(field.key) or []
                    if not isinstance(texts, list) or len(texts) > profile_markdown.MAX_ITEMS:
                        raise ApiError("invalid_input", f"{where}.{field.key} doit être une liste de textes.")
                    item[field.key] = [
                        text
                        for text in (_text_field(t, f"{where}.{field.key}", profile_markdown.LONG_LIMIT) for t in texts)
                        if text
                    ]
                    continue
                limit = profile_markdown.LONG_LIMIT if field.kind == "long" else profile_markdown.SHORT_LIMIT
                text = _text_field(row.get(field.key), f"{where}.{field.key}", limit)
                if text and field.kind in ("url", "strict_url"):
                    reason = model.url_problem(text) if field.kind == "strict_url" else model.address_problem(text)
                    if reason:
                        raise ApiError("invalid_input", f"{where}.{field.key} : {reason}")
                item[field.key] = text
            title = section.title_field.key if section.title_field else ""
            if title and not item.get(title):
                raise ApiError("invalid_input", f"{where} : « {title} » est obligatoire.")
            if section.key == "experiences":
                item["affichage"] = item.get("affichage") or profile_markdown.default_display(item)
                if item["affichage"] not in model.DISPLAYS:
                    raise ApiError("invalid_input", f"{where}.affichage doit être {' ou '.join(model.DISPLAYS)}.")
            out.append(item)
        draft[section.key] = out
    return draft


def _read_source(call: Call, args: Args) -> tuple[dict[str, Any], dict[str, Any], list[str], str]:
    """(draft, flags, report lines, a short name of the source) from `data`, `markdown` or `path`."""
    given = [name for name in ("data", "markdown", "path") if args.has(name)]
    if len(given) != 1:
        raise ApiError(
            "invalid_input", "Donnez exactement un de : « data » (JSON), « markdown » (texte) ou « path » (fichier)."
        )
    if given[0] == "data":
        return draft_from_data(args.raw("data")), {}, [], ""
    if given[0] == "markdown":
        parsed = profile_markdown.parse(args.text("markdown", required=True, limit=profile_markdown.MAX_BYTES))
        label = ""
    else:
        path = resolve_inside(args.text("path", required=True, limit=1000), call.folders())
        if path.suffix.lower() not in IMPORT_SUFFIXES:
            raise ApiError(
                "invalid_input",
                f"Format de fichier non géré ({path.suffix or 'sans extension'}) : {', '.join(IMPORT_SUFFIXES)}.",
            )
        if path.stat().st_size > profile_markdown.MAX_BYTES:
            raise ApiError("invalid_input", "Ce fichier est trop volumineux.")
        raw = path.read_bytes()
        label = path.name
        if path.suffix.lower() == ".json":
            try:
                return draft_from_data(json.loads(raw.decode("utf-8-sig"))), {}, [], label
            except ValueError as error:
                if isinstance(error, ApiError):
                    raise
                raise ApiError("invalid_input", "Ce fichier JSON n’est pas lisible.") from None
        parsed = profile_markdown.parse_bytes(raw)
    if not parsed.importable:
        raise ApiError("invalid_input", "Rien d’exploitable dans ce texte.", parsed.report.lines())
    return parsed.draft, parsed.flags, parsed.report.lines(), label


def _contradictions(name: str, existing: dict[str, Any], item: Any, owner: str) -> list[dict[str, Any]]:
    """The facts an imported item says differently from the item of the library it matches (both are kept)."""
    imported = profile_import._as_model(name, item)
    return [
        {"id": owner, "field": field, "existing": str(existing[field]), "imported": str(imported[field])}
        for field in FACT_FIELDS.get(name, ())
        if isinstance(imported.get(field), str)
        and str(existing.get(field) or "").strip()
        and imported[field].strip()
        and profile_import.key(existing[field]) != profile_import.key(imported[field])
    ]


def _plan(
    profile: dict[str, Any],
    draft: dict[str, Any],
    flags: dict[str, Any],
    allow_similar: bool,
    detect_conflicts: bool = True,
) -> dict[str, Any]:
    """What importing `draft` into `profile` (ADD) gives: the new profile, the report and the new ids."""
    similar: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    extras: list[tuple[str, str]] = []  # (experience id, text of a mission to add to it)
    kept_draft = dict(draft)
    for name, kind in SECTION_KIND.items():
        existing = profile_import._pairs(profile, name)
        index_of = profile_import.KEYS[name]
        known = {index_of(item): identifier for identifier, item in existing}
        by_id = dict(existing)
        kept: list[Any] = []
        for item in draft.get(name) or []:
            title = profile_import._label(name, item)
            exact = profile_import._draft_key(name, item) in known
            if exact:
                kept.append(item)
                if detect_conflicts:
                    owner = known[profile_import._draft_key(name, item)]
                    conflicts += _contradictions(name, by_id[owner], item, owner)
                if name == "experiences":  # the experience is there: only its new missions are added to it
                    owner = known[profile_import._draft_key(name, item)]
                    held = next(row for row in profile["experiences"] if row["id"] == owner)
                    have = {profile_import.key(text) for text in held["missions"].values()}
                    for text in item.get("missions", []):
                        if profile_import.key(text) in have:
                            continue
                        like = (
                            [] if allow_similar else search.similar(profile, "mission", {"texte": text}, parent=owner)
                        )
                        if like:
                            similar.append({"kind": "mission", "label": text, "similar_to": like})
                        else:
                            extras.append((owner, text))
                continue
            like = [] if allow_similar else search.similar(profile, kind, profile_import._as_model(name, item))
            if like:
                similar.append({"kind": kind, "label": title, "similar_to": like})
                if detect_conflicts and like[0]["id"] in by_id:
                    conflicts += _contradictions(name, by_id[like[0]["id"]], item, like[0]["id"])
            else:
                kept.append(item)
        kept_draft[name] = kept
    outcome = profile_import.build(profile, kept_draft, flags)
    result = outcome.profile
    for owner, text in extras:
        itemkinds.add(result, "mission", {"texte": text}, parent=owner)
    before = set(itemkinds.index(profile))
    new_ids = [found.id for found in itemkinds.iter_items(result) if found.id not in before]
    sections = [
        {"section": section.title, "new": section.new, "duplicates": section.duplicates, "notes": section.notes}
        for section in outcome.sections
        if section.new or section.duplicates or section.notes
    ]
    return {
        "profile": result,
        "new_ids": new_ids,
        "conflicts": conflicts,
        "report": {
            "sections": sections,
            "similar_not_added": similar,
            "missions_added_to_existing_experiences": [text for _, text in extras],
        },
    }


def _import(call: Call, apply: bool) -> dict[str, Any]:
    args = call.args
    session = call.write() if apply else call.read()
    code = session.code(args)
    draft, flags, lines, name = _read_source(call, args)
    allow_similar = args.flag("allow_similar")
    confirmed = args.flag("user_confirmed")
    given = next(key for key in ("data", "markdown", "path") if args.has(key))
    mode = "automatic" if confirmed else _mode(args, call)
    confidence = args.choice(
        "trust", suivi.TRUSTS, default="utilisateur" if confirmed else trust.DEFAULT_IMPORT_TRUST[given]
    )
    explicit = args.flag("confirm_explicit_facts", True)  # False: everything waits, whatever the mode says
    review = args.flag("review_uncertain_facts", True)  # False: the doubts the engine finds are not listed either
    detect = args.flag("detect_conflicts", True)
    uncertain = args.strings("uncertain")
    source = args.text("source", limit=SOURCE_LIMIT).strip() or (f"import du fichier {name}" if name else "import")
    profile = session.edit(code) if apply else session.profile(code)
    plan = _plan(profile, draft, flags, allow_similar, detect)
    result: dict[str, Any] = {
        "library": code,
        "added": len(plan["new_ids"]),
        "report": plan["report"],
        "reading": lines,
        "validation_mode": mode,
    }
    if not apply:
        args.finish()
        return {**result, "preview": True, "conflicts": plan["conflicts"]}
    profile.clear()
    profile.update(plan["profile"])
    lot = _new_lot()
    graded = _grade(
        profile,
        plan["new_ids"],
        mode=mode if explicit else "strict",
        confidence=confidence,
        origin="import",
        source=source,
        lot=lot,
        uncertain=uncertain,
        doubt=review,
    )
    stored = _keep_conflicts(profile, plan["conflicts"], f"{source} [{lot}]")
    result.update(
        lot=lot,
        new_ids=plan["new_ids"],
        usable_now=graded["usable_now"],
        to_review=graded["to_review"],
        conflicts=stored,
        message=_sentence(len(plan["new_ids"]), graded["usable_now"], len(graded["to_review"]), len(stored)),
        note="Ces éléments sont dans la bibliothèque mais dans aucun CV : créez le CV (document.compose ou document.generate).",
    )
    return session.commit(f"Import : {len(plan['new_ids'])} élément(s)", **result)


def _keep_conflicts(profile: dict[str, Any], conflicts: list[dict[str, Any]], source: str) -> list[dict[str, Any]]:
    """Record on each item the value a later source gives differently: the library's own value stays where it is."""
    seen: set[tuple[str, str, str]] = set()
    stored = []
    for row in conflicts:
        mark = (row["id"], row["field"], profile_import.key(row["imported"]))
        if mark in seen:
            continue
        seen.add(mark)
        held = list(suivi.entry(profile, row["id"]).get("conflit", ()))
        held.append({"champ": row["field"], "valeur": row["imported"], "source": source})
        suivi.put(profile, row["id"], conflit=held[-suivi.CONFLICT_MAX :])
        stored.append({k: row[k] for k in ("id", "field", "existing", "imported")})
    return stored


@op("import.preview")
def import_preview(call: Call) -> dict[str, Any]:
    """What importing data would add (nothing is written). Source: `data` (JSON), `markdown` (text) or `path` (file)."""
    return _import(call, apply=False)


@op("import.apply", write=True)
def import_apply(call: Call) -> dict[str, Any]:
    """Add what is new from a source to the library. Never changes an existing text; exact duplicates are ignored and
    near-duplicates are reported (add them anyway with `allow_similar`). New items are « à confirmer »."""
    return _import(call, apply=True)


@op("import.template")
def import_template(call: Call) -> dict[str, Any]:
    """The Markdown template of the import (empty, or filled with the library) and the shape of the JSON `data`."""
    args = call.args
    session = call.read()
    code = session.code(args)
    filled = args.flag("with_library")
    shape = {
        section.key: (
            ["texte"]
            if section.layout == "bullets"
            else [{field.key: field.kind for field in (section.title_field, *section.fields) if field}]
        )
        for section in profile_markdown.SECTIONS[1:]
    }
    return {
        "markdown": profile_markdown.template(session.profile(code) if filled else None),
        "data_shape": {"identity": list(profile_markdown.IDENTITY_KEYS), **shape},
        "notes": [
            "experiences[].missions et competences[].elements sont des listes de textes ; affichage : missions | description.",
            "Une adresse doit commencer par https:// ou http://. Ne remplissez que ce que la source dit.",
        ],
        "allowed_suffixes": list(IMPORT_SUFFIXES),
    }
