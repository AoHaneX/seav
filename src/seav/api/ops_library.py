"""profile.*, library.*, search.*: the identity, the libraries (one per language) and the search of items (no Qt)."""

from __future__ import annotations

from typing import Any

from .. import __version__, itemkinds, libraries, model, profile_markdown, search, suivi, translations
from .agent import op
from .core import ApiError, Args, Call, NeedsConfirmation, resolve_inside

IDENTITY_FIELDS = ("nom", "email", "telephone", "github", "localisation", "disponibilite", "methode")
SHORT = 300  # characters of an identity field (the method text may be long)
LONG = 4000


def _library_error(error: libraries.LibraryError) -> ApiError:
    return ApiError("invalid_input", str(error))


# ------------------------------------------------------------------------------------------------ profile


@op("profile.get")
def profile_get(call: Call) -> dict[str, Any]:
    """The identity and the contact links of a library, and optionally every item of it."""
    args = call.args
    session = call.read()
    code = session.code(args)
    full = args.flag("include_items")
    profile = session.profile(code)
    result: dict[str, Any] = {
        "library": code,
        "revision": session.revision,
        "identity": {key: profile.get(key, "") for key in IDENTITY_FIELDS},
        "has_photo": bool(profile.get("photo")),
        "notes_to_confirm": list(profile.get("a_confirmer", [])),
        "counts": {
            name: sum(1 for found in itemkinds.iter_items(profile) if found.kind.name == name)
            for name in itemkinds.KINDS
        },
    }
    if full:
        grouped: dict[str, list[dict[str, Any]]] = {}
        for found in itemkinds.iter_items(profile):
            if found.kind.parent is None:
                grouped.setdefault(found.kind.name, []).append(suivi.present(profile, found))
        result["items"] = grouped
    return result


@op("profile.update", write=True)
def profile_update(call: Call) -> dict[str, Any]:
    """Change identity fields (name, e-mail, phone, address of the repository, place, availability, method text).
    Replacing a filled field needs `confirm: true`; filling an empty one does not."""
    args = call.args
    session = call.write()
    code = session.code(args)
    fields = args.mapping("fields", required=True)
    confirm = args.flag("confirm")
    unknown = sorted(set(fields) - set(IDENTITY_FIELDS))
    if unknown:
        raise ApiError(
            "invalid_input",
            f"Champ(s) inconnu(s) : {', '.join(unknown)} (au choix : {', '.join(IDENTITY_FIELDS)}). Les liens, langues, "
            "expériences… se gèrent avec items.*.",
        )
    profile = session.edit(code)
    changes: dict[str, dict[str, str]] = {}
    replaced: dict[str, dict[str, str]] = {}
    for name, value in fields.items():
        if not isinstance(value, str):
            raise ApiError("invalid_input", f"« {name} » doit être un texte.")
        text = " ".join(value.split()) if name != "methode" else value.strip()
        if len(text) > (LONG if name == "methode" else SHORT):
            raise ApiError("invalid_input", f"« {name} » est trop long.")
        if name == "github" and text and (reason := model.address_problem(text)):
            raise ApiError("invalid_input", f"« github » : {reason}")
        before = str(profile.get(name) or "")
        if before == text:
            continue
        changes[name] = {"before": before, "after": text}
        if before.strip():
            replaced[name] = changes[name]
        profile[name] = text
    if replaced and not confirm:
        raise NeedsConfirmation("Ceci remplace des informations déjà saisies.", {"replaces": replaced})
    return session.commit("Identité : " + ", ".join(changes) if changes else "Identité", library=code, changes=changes)


# ------------------------------------------------------------------------------------------------ libraries


def _describe(session: Any, entry: libraries.Entry) -> dict[str, Any]:
    profile = model.compose(session.work.common, session.work.libraries[entry.code])
    waiting = suivi.pending(profile)
    return {
        "code": entry.code,
        "label": entry.label,
        "default": entry.default,
        "archived": entry.archived,
        "cvs": list(entry.cv_ids),
        "items": sum(1 for _ in itemkinds.iter_items(profile)),
        "to_confirm": sum(1 for row in waiting if row["statut"] == suivi.PENDING),
        "to_translate": sum(1 for row in waiting if row["statut"] == suivi.TO_TRANSLATE),
    }


@op("library.list")
def library_list(call: Call) -> dict[str, Any]:
    session = call.read()
    return {"revision": session.revision, "libraries": [_describe(session, e) for e in libraries.entries(session.work)]}


@op("library.create", write=True)
def library_create(call: Call) -> dict[str, Any]:
    """A new library (a language): empty, or a copy of another one (`copy_from`) whose items are marked « à traduire »."""
    args = call.args
    session = call.write()
    code = args.text("code", required=True, limit=20).strip()
    source = args.text("copy_from", limit=64).strip()
    label = args.text("label", limit=60).strip() or libraries.suggested_label(code)
    ws = session.work
    label = libraries.free_label(ws, label)
    try:
        if source:
            session.work = libraries.duplicate(ws, source, code, label)
            marked = translations.after_copy(session.work.libraries, source, code)
        else:
            session.work = libraries.create_empty(ws, code, label)
            marked = 0
    except libraries.LibraryError as error:
        raise _library_error(error) from None
    return session.commit(f"Bibliothèque « {code} » créée", library=code, label=label, marked_to_translate=marked)


@op("library.update", write=True)
def library_update(call: Call) -> dict[str, Any]:
    """Rename a library, make it the default one, archive or restore it (what you pass is what changes)."""
    args = call.args
    session = call.write()
    code = session.code(args, "code") if args.has("code") else session.default_code
    label = args.text("label", limit=60).strip()
    make_default = args.flag("default")
    archived = args.raw("archived")
    if archived is not None and not isinstance(archived, bool):
        raise ApiError("invalid_input", "« archived » doit être vrai ou faux.")
    try:
        ws = session.work
        if label:
            ws = libraries.rename(ws, code, label)
        if make_default:
            ws = libraries.set_default(ws, code)
        if archived is True:
            ws = libraries.archive(ws, code)
        elif archived is False:
            ws = libraries.restore(ws, code)
    except libraries.LibraryError as error:
        raise _library_error(error) from None
    session.work = ws
    return session.commit(f"Bibliothèque « {code} » modifiée", library=code)


@op("library.delete", write=True)
def library_delete(call: Call) -> dict[str, Any]:
    args = call.args
    session = call.write()
    code = session.code(args, "code")
    confirm = args.flag("confirm")
    problem = libraries.delete_problem(session.work, code)
    if problem:
        raise ApiError("invalid_input", problem)
    if not confirm:
        profile = session.profile(code)
        raise NeedsConfirmation(
            f"La bibliothèque « {code} » et ses {sum(1 for _ in itemkinds.iter_items(profile))} éléments vont être "
            "supprimés (une copie reste dans les sauvegardes).",
            {"library": code},
        )
    session.work = libraries.delete(session.work, code)
    return session.commit(f"Bibliothèque « {code} » supprimée", library=code)


@op("library.export")
def library_export(call: Call) -> dict[str, Any]:
    """The content of a library: `yaml` (the shareable library file), `json` (the data) or `markdown` (the import template
    filled with it). With `dest_dir` the yaml file is written there instead (inside an allowed folder)."""
    args = call.args
    session = call.read()
    code = session.code(args)
    kind = args.choice("format", ("yaml", "json", "markdown"), default="json")
    dest = args.text("dest_dir", limit=1000)
    if dest:
        if kind != "yaml":
            raise ApiError(
                "invalid_input", "Un fichier ne s’écrit qu’au format « yaml » (la bibliothèque partageable)."
            )
        folder = resolve_inside(dest, call.folders())
        if call.dry_run:
            return {"library": code, "dry_run": True}
        path = libraries.export_file(session.work, code, folder, __version__)
        return {"library": code, "file": path.name, "folder": str(path.parent)}
    if kind == "yaml":
        return {"library": code, "format": "yaml", "text": libraries.file_text(session.work, code, __version__)}
    if kind == "markdown":
        return {"library": code, "format": "markdown", "text": profile_markdown.template(session.profile(code))}
    return {"library": code, "format": "json", "data": session.work.libraries[code]}


@op("library.import", write=True)
def library_import(call: Call) -> dict[str, Any]:
    """Add a library from a library file (`text` or `path`), or replace one (`mode: replace`, needs `confirm: true`)."""
    args = call.args
    session = call.write()
    mode = args.choice("mode", ("new", "replace"), default="new")
    text, path = args.text("text", limit=2_000_000), args.text("path", limit=1000)
    if bool(text) == bool(path):
        raise ApiError("invalid_input", "Donnez le fichier de bibliothèque soit en « text », soit en « path ».")
    try:
        loaded = (
            libraries.parse_file(text.encode("utf-8"))
            if text
            else libraries.read_file(resolve_inside(path, call.folders()))
        )
        ws = session.work
        if mode == "new":
            code = args.text("code", limit=20).strip() or libraries.free_code(ws, loaded.code)
            label = args.text("label", limit=60).strip() or libraries.free_label(ws, loaded.label)
            session.work = libraries.import_as_new(ws, loaded, code, label)
            return session.commit(f"Bibliothèque « {code} » importée", library=code, label=label)
        code = session.code(args, "code")
        confirm = args.flag("confirm")
        if not confirm:
            raise NeedsConfirmation(
                f"La bibliothèque « {code} » va être remplacée par le contenu du fichier.",
                {"changes": libraries.replacement_lines(ws.libraries[code], loaded.library)},
            )
        session.work = libraries.import_replace(ws, loaded, code)
        return session.commit(f"Bibliothèque « {code} » remplacée par un fichier", library=code)
    except libraries.LibraryError as error:
        raise _library_error(error) from None


# ------------------------------------------------------------------------------------------------ search


def _kinds(args: Args) -> set[str] | None:
    names = args.strings("kinds")
    unknown = [name for name in names if name not in itemkinds.KINDS]
    if unknown:
        raise ApiError(
            "invalid_input", f"Genre(s) inconnu(s) : {', '.join(unknown)} (au choix : {', '.join(itemkinds.KINDS)})."
        )
    return set(names) or None


@op("search.find")
def search_find(call: Call) -> dict[str, Any]:
    """Find items by words. `mode: all` (default): the items whose text holds every word of `query`. `mode: ranked`:
    `query` may be a whole job offer; the items that hold something, best first, each with its best missions, acquis,
    chips... under it (a local count of the words, no model): the assistant decides what to keep. `kinds` filters the
    items (for `ranked`, the top-level ones); `limit` and `offset` page through the answer."""
    args = call.args
    session = call.read()
    code = session.code(args)
    mode = args.choice("mode", ("all", "ranked"), default="all")
    query = args.text("query", required=True, limit=6000 if mode == "ranked" else 300)
    kinds = _kinds(args)
    limit = args.integer("limit", 20, low=1, high=100) or 20
    offset = args.integer("offset", 0, low=0, high=100_000) or 0
    profile = session.profile(code)
    if mode == "ranked":
        total, rows = search.rank(profile, query, kinds, limit, offset)
        return {"library": code, "total": total, "matches": rows, **_more(total, offset, limit)}
    found = search.find(profile, query, kinds, offset + limit + 1)
    page = found[offset : offset + limit]
    return {
        "library": code,
        "matches": page,
        **({"next_offset": offset + limit} if len(found) > offset + limit else {}),
    }


def _more(total: int, offset: int, limit: int) -> dict[str, Any]:
    return {"next_offset": offset + limit} if total > offset + limit else {}


@op("search.similar")
def search_similar(call: Call) -> dict[str, Any]:
    """Existing items that look like a candidate (`kind` + `fields`, and `parent` for a mission or a chip): check before adding."""
    args = call.args
    session = call.read()
    code = session.code(args)
    kind = args.choice("kind", tuple(itemkinds.KINDS), required=True)
    fields = args.mapping("fields", required=True)
    parent = args.text("parent", limit=64) or None
    threshold = float(args.raw("threshold", search.THRESHOLD))
    if not 0.5 <= threshold <= 1:
        raise ApiError("invalid_input", "« threshold » doit être entre 0,5 et 1.")
    profile = session.profile(code)
    return {"library": code, "similar": search.similar(profile, kind, fields, parent, threshold)}


@op("search.duplicates")
def search_duplicates(call: Call) -> dict[str, Any]:
    args = call.args
    session = call.read()
    code = session.code(args)
    threshold = float(args.raw("threshold", search.THRESHOLD))
    if not 0.5 <= threshold <= 1:
        raise ApiError("invalid_input", "« threshold » doit être entre 0,5 et 1.")
    return {"library": code, "groups": search.duplicates(session.profile(code), threshold)}
