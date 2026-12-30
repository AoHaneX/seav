"""translations.*: the versions of an element in the other languages (no Qt, ADR 0018).

An assistant reads which elements have a version in each language, and stores the translation it was asked to write
(never a machine translation made here). What it adds is « à confirmer » until the user checked it, the other versions
are never touched, and linking two elements that already have other versions needs `confirm: true`.
"""

from __future__ import annotations

from typing import Any

from .. import libraries, search, suivi, translations
from .agent import op
from .core import ApiError, Args, Call, NeedsConfirmation, Session, entry_args, located

STATUS_NAMES = {
    translations.OK: "confirmed",
    translations.TO_TRANSLATE: suivi.TO_TRANSLATE,
    translations.TO_CONFIRM: suivi.PENDING,
}


def _error(error: translations.TranslationError, where: str = "") -> ApiError:
    prefix = f"{where} : " if where else ""
    return ApiError("not_found" if error.code == "not_found" else "invalid_input", f"{prefix}{error}")


def _existing(session: Session, code: str, name: str) -> str:
    if code not in session.work.libraries:
        raise ApiError(
            "not_found",
            f"La bibliothèque « {code} » ({name}) n’existe pas (disponibles : {', '.join(session.work.libraries)}).",
        )
    return code


def _kinds(args: Args) -> set[str] | None:
    names = args.strings("kinds")
    unknown = [name for name in names if name not in translations.KINDS]
    if unknown:
        raise ApiError(
            "invalid_input",
            f"Genre(s) sans version dans une autre langue : {', '.join(unknown)} (au choix : {', '.join(translations.KINDS)}).",
        )
    return set(names) or None


def _version(version: translations.Version | None) -> dict[str, str] | None:
    if version is None:
        return None
    return {"id": version.id, "label": version.label, "status": STATUS_NAMES[version.state]}


@op("translations.list")
def translations_list(call: Call) -> dict[str, Any]:
    """The elements of a library with their version in the other languages: [{id, kind, label, status, versions:
    {code: null (missing) | {id, label, status}}}], and for each language how many are missing, to translate or to confirm."""
    args = call.args
    session = call.read()
    code = session.code(args)
    work = session.work
    wanted = args.text("target", limit=64)
    targets = (
        [_existing(session, wanted, "target")]
        if wanted
        else [entry.code for entry in libraries.active(work) if entry.code != code]
    )
    kinds = _kinds(args)
    missing_only = args.flag("missing_only")
    limit = args.integer("limit", 100, low=1, high=200) or 100
    offset = args.integer("offset", 0, low=0, high=100_000) or 0
    rows = translations.overview(work.libraries, code, targets, kinds)
    if missing_only:
        rows = [row for row in rows if any(version is None for version in row.versions.values())]
    return {
        "library": code,
        "revision": session.revision,
        "targets": targets,
        "summary": translations.summary(work.libraries, code, targets, kinds),
        "total": len(rows),
        "items": [
            {
                "id": row.id,
                "kind": row.kind,
                "label": row.label,
                "status": STATUS_NAMES[row.state],
                "versions": {other: _version(version) for other, version in row.versions.items()},
            }
            for row in rows[offset : offset + limit]
        ],
    }


@op("translations.add", write=True)
def translations_add(call: Call) -> dict[str, Any]:
    """Store the translations an assistant wrote (a batch of {id, target, fields}): a new element in the `target` language,
    linked to the element `id` of `library`. `fields` are the texts of the target language (nothing is translated here).
    They are « à confirmer » unless `user_confirmed`; a language that already has a version, or an element that looks like
    one already there (it is reported: link it with translations.link), is not added."""
    args = call.args
    session = call.write()
    code = session.code(args)
    default_target = args.text("target", limit=64)
    entries = args.entries("entries", required=True)
    confirmed = args.flag("user_confirmed")
    allow_similar = args.flag("allow_similar")
    libs = session.work.libraries
    added, skipped = [], []
    for index, entry in enumerate(entries):
        where = f"entries[{index}]"
        one = entry_args(entry, where)
        identifier = one.text("id", required=True, limit=64)
        target = one.text("target", limit=64) or default_target
        fields = one.mapping("fields", required=True)
        one.finish()
        if not target:
            raise ApiError("invalid_input", f"{where} : il manque « target » (la langue de la traduction).")
        _existing(session, target, "target")
        try:
            kind = translations.kind_of(libs, code, identifier)
            if not allow_similar and (like := located(where, lambda: search.similar(libs[target], kind, fields))):
                skipped.append({"entry": index, "reason": "similar", "similar_to": like})
                continue
            created = translations.create_version(
                libs, (code, identifier), target, fields=fields, origin="assistant", pending=not confirmed
            )
        except translations.TranslationError as error:
            raise _error(error, where) from None
        except ValueError as error:  # an item error (text too long, unknown field…) from itemkinds
            raise ApiError("invalid_input", f"{where} : {error}") from None
        added.append(
            {
                "entry": index,
                "id": created.id,
                "library": target,
                "version_of": identifier,
                "label": created.label(),
                "status": "confirmed" if confirmed else suivi.PENDING,
            }
        )
    result = session.commit(f"{len(added)} traduction(s) ajoutée(s)", library=code, added=added, skipped=skipped)
    result["note"] = "Ces éléments ne sont dans aucun CV : choisissez-les avec document.select."
    return result


@op("translations.link", write=True)
def translations_link(call: Call) -> dict[str, Any]:
    """Say that the element `id` of `library` and the element `with_id` of `with_library` are two versions of one element
    (two elements of the same kind, in two libraries). Their texts are not touched. If one of them already has other
    versions, the answer asks for `confirm: true` (the former version is then only detached, never deleted)."""
    args = call.args
    session = call.write()
    code = session.code(args)
    identifier = args.text("id", required=True, limit=64)
    other = _existing(session, args.text("with_library", required=True, limit=64), "with_library")
    other_id = args.text("with_id", required=True, limit=64)
    confirm = args.flag("confirm")
    libs = session.work.libraries
    try:
        try:
            ref = translations.link(libs, (code, identifier), (other, other_id))
        except translations.TranslationError as error:
            if error.code != "conflict":
                raise
            if not confirm:
                raise NeedsConfirmation(str(error), {"conflict": str(error)}) from None
            ref = translations.link(libs, (code, identifier), (other, other_id), replace=True)
    except translations.TranslationError as error:
        raise _error(error) from None
    return session.commit("Versions liées", library=code, id=identifier, with_library=other, with_id=other_id, ref=ref)


@op("translations.unlink", write=True)
def translations_unlink(call: Call) -> dict[str, Any]:
    """Detach the element `id` from its versions in the other languages (nothing is deleted or changed in any text)."""
    args = call.args
    session = call.write()
    code = session.code(args)
    identifier = args.text("id", required=True, limit=64)
    try:
        done = translations.unlink(session.work.libraries, code, identifier)
    except translations.TranslationError as error:
        raise _error(error) from None
    return session.commit("Version détachée", library=code, id=identifier, unlinked=done)
