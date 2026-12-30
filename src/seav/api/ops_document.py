"""document.*, appearance.*: the CVs (variants of a library for one job) and how they look (no Qt).

A CV is a choice made in a library: which experiences, missions, skills, projects… it shows and in what order, a title,
a hook sentence, its own wording of some texts (`reword`) and its look. Nothing here changes the library.
"""

from __future__ import annotations

import copy
from typing import Any

from .. import appearance_model, checks, cv_manager, density, itemkinds, model, overrides, recovery, suivi, themes
from . import ops_check, ops_theme
from .agent import op
from .core import ApiError, Args, Call, NeedsConfirmation, Session, entry_args, located

TITLE_LIMIT = 200
HOOK_LIMIT = 1500
PROVENANCES = ("assistant", "manual")  # who made a CV: an assistant through this API, or a person in SeaV
LAYOUTS = ("both", *model.FORMATS)
MODES = ("replace", "add", "remove")
SIMPLE_KEYS = ("competences", "projets", "formations", "langues", *model.OPTIONAL_REFERENCES, "liens")
SELECTION_KINDS = {  # selection key -> kind of the items it lists
    "competences": "competence",
    "projets": "projet",
    "formations": "formation",
    "langues": "langue",
    "certifications": "certification",
    "centres_interet": "interet",
    "competences_transversales": "transversale",
    "complements": "complement",
    "liens": "lien",
}


def _cv_profile(session: Session, cv: dict[str, Any]) -> dict[str, Any]:
    if cv["langue"] not in session.work.libraries:
        raise ApiError("data_error", f"La bibliothèque « {cv['langue']} » de ce CV n’existe pas.")
    return session.profile(cv["langue"])


def _label_of(profile: dict[str, Any], identifier: str) -> str:
    found = itemkinds.find(profile, identifier)
    return found.label() if found else identifier


# ------------------------------------------------------------------------------------------------ reading


def _summary(session: Session, cv_id: str, cv: dict[str, Any]) -> dict[str, Any]:
    profile = _cv_profile(session, cv)
    return {
        "id": cv_id,
        "name": cv_manager.display_name(cv),
        "library": cv["langue"],
        "title": cv["titre"],
        "format": "ats" if cv["template"] == "ats.html" else "graphique",
        "max_pages": cv["max_pages"],
        "type": cv_manager.cv_type(cv),
        "provenance": PROVENANCES[0] if cv_manager.is_assistant(cv) else PROVENANCES[1],
        "created": cv.get("cree"),
        "rewordings": len(overrides.listing(profile, cv)),
        "unconfirmed_items": len(suivi.pending_for_cv(profile, cv)),
    }


@op("document.list")
def document_list(call: Call) -> dict[str, Any]:
    """The CVs, with their type (reference | unique) and provenance (assistant | manual); `type` and `provenance`
    keep only the CVs that match."""
    args = call.args
    kind = args.choice("type", model.CV_TYPES) if args.has("type") else ""
    provenance = args.choice("provenance", PROVENANCES) if args.has("provenance") else ""
    session = call.read()
    listed = [_summary(session, cv_id, cv) for cv_id, cv in session.work.cvs.items()]
    return {
        "revision": session.revision,
        "cvs": [row for row in listed if kind in ("", row["type"]) and provenance in ("", row["provenance"])],
    }


def _selection_view(profile: dict[str, Any], cv: dict[str, Any], fmt: str) -> dict[str, Any]:
    def labelled(ids: list[str]) -> list[dict[str, str]]:
        return [{"id": identifier, "label": _label_of(profile, identifier)} for identifier in ids]

    experiences = [
        {"id": row["id"], "label": _label_of(profile, row["id"]), "missions": labelled(row["missions"])}
        for row in model.selection(cv, fmt, "experiences") or ()
    ]
    chips = model.selection(cv, fmt, "pastilles", {}) or {}
    groups = []
    for group in model.selection(cv, fmt, "competences") or ():
        entry: dict[str, Any] = {"id": group, "label": _label_of(profile, group)}
        if group in chips:
            entry["chips"] = labelled(chips[group])
        groups.append(entry)
    view: dict[str, Any] = {"experiences": experiences, "competences": groups}
    details = {
        parent: labelled(ids)
        for key in model.SUBLIST_SELECTIONS.values()
        for parent, ids in (model.selection(cv, fmt, key, {}) or {}).items()
        if ids
    }
    if details:
        view["details"] = details  # what each item prints of its own réalisations, acquis, technologies...
    for key in SIMPLE_KEYS:
        if key != "competences":
            chosen = model.selection(cv, fmt, key)  # an optional kind without a list shows every item of the library
            view[key] = labelled([item["id"] for item in profile.get(key, ())] if chosen is None else list(chosen))
    return view


@op("document.get")
def document_get(call: Call) -> dict[str, Any]:
    """Everything that defines a CV: title, hook, sections and selections of each format, rewordings, look."""
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    profile = _cv_profile(session, cv)
    return {
        **_summary(session, cv_id, cv),
        "hook": cv["accroche"],
        **({"surtitre": cv["surtitre"]} if cv.get("surtitre") else {}),
        "sections": {fmt: list(cv["formats"][fmt]["rubriques"]) for fmt in model.FORMATS},
        "section_titles": model.custom_titles(cv),
        "selection": {fmt: _selection_view(profile, cv, fmt) for fmt in model.FORMATS},
        "rewordings_detail": overrides.listing(profile, cv),
        "unconfirmed": suivi.pending_for_cv(profile, cv),
        "appearance": cv.get("apparence", {}),
    }


@op("document.preview")
def document_preview(call: Call) -> dict[str, Any]:
    """The texts of the CV as they will be printed (with its rewordings), in one format. `parts` keeps only the parts
    you name (experiences, formations, projets...: the answer without `parts` lists them in `printed`)."""
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    fmt = args.choice("layout", model.FORMATS, default="graphique")
    parts = args.strings("parts")
    context = model.resolve_composed(_cv_profile(session, cv), cv, fmt)
    for key in ("apparence", "photo_id"):
        context.pop(key, None)
    stray = [part for part in parts if part not in context]
    if stray:
        raise ApiError(
            "invalid_input", f"Partie(s) inconnue(s) : {', '.join(stray)} (au choix : {', '.join(context)})."
        )
    return {"cv": cv_id, "layout": fmt, "printed": {part: context[part] for part in parts} if parts else context}


# ------------------------------------------------------------------------------------------------ CV life


def _give_first_theme(session: Session, cv: dict[str, Any], wanted: str, *, copied: bool) -> None:
    """A new CV gets the theme asked (`theme`, or "none" for none); a blank one with no look asked gets the user's
    preferred theme, if there is one. A copy keeps the look of its source."""
    root = session.call.root
    if wanted == ops_theme.NONE or (copied and not wanted):
        return
    theme = ops_theme.failing(lambda: themes.find(root, wanted) if wanted else themes.default_theme(root))
    if theme is not None:
        ops_theme.give_theme(session.call, cv, theme)


def _create(session: Session, args: Args) -> tuple[str, dict[str, Any]]:
    """Make a CV in the session (nothing is saved yet): its id and the dict that is kept."""
    name = cv_manager.clean_name(args.text("name", required=True, limit=cv_manager.NAME_MAX_LENGTH + 20))
    template = args.choice("format", model.FORMATS, default="graphique")
    source_id = args.text("copy_from", limit=64)
    wanted_all = args.choice("select", ("none", "all"), default="none") == "all"
    title = args.text("title", limit=TITLE_LIMIT).strip()
    hook = args.text("hook", limit=HOOK_LIMIT).strip()
    pages = args.integer("max_pages", None, low=1, high=model.MAX_PAGES_LIMIT)
    wanted_theme = args.text("theme", limit=80)
    ws = session.work
    given_kind = args.choice("type", model.CV_TYPES) if args.has("type") else ""
    problem = cv_manager.name_problem(name, cv_manager.names(ws.cvs).values())
    if problem:
        raise ApiError("invalid_input", problem)
    taken = {*ws.cvs, *model.cv_ids(session.root)}
    cv_id = cv_manager.new_id(name, taken)
    order = len(ws.cvs) + 1
    if source_id:
        source = ws.cvs.get(source_id)
        if source is None:
            raise ApiError("not_found", f"Aucun CV « {source_id} » à copier.")
        if args.has("library") and session.code(args) != source["langue"]:
            raise ApiError("invalid_input", "Une copie reste dans la langue de son CV d’origine.")
        cv = cv_manager.duplicate_cv(source, cv_id, name, order)
    else:
        code = session.code(args)
        profile = session.profile(code)
        cv = cv_manager.blank_cv(profile, cv_id, name, order, code)
        if wanted_all:
            cv_manager.select_everything(profile, cv)
            _drop(cv, {found.id for found in itemkinds.iter_items(profile) if suivi.is_archived(profile, found.id)})
    if template == "ats":
        cv["template"] = "ats.html"
    elif not source_id:
        cv["template"] = "visuel.html"
    if args.has("title") or not source_id:
        cv["titre"] = title or cv["titre"]
    if hook or not source_id:
        cv["accroche"] = hook
    if pages is not None:
        cv["max_pages"] = pages
    _give_first_theme(session, cv, wanted_theme, copied=bool(source_id))
    cv = cv_manager.started(cv, kind=given_kind or cv_manager.cv_type(cv), assistant=True)
    session.work.cvs = cv_manager.inserted(ws.cvs, model.normalise_cv(cv))
    return cv_id, session.work.cvs[cv_id]


@op("document.create", write=True)
def document_create(call: Call) -> dict[str, Any]:
    """A new CV in a library. `select`: none (default: you choose with document.select), all (the whole library) or a
    copy of an existing CV with `copy_from`. `type`: reference (default, a CV to keep) or unique (made for one
    application). A CV made here is marked as an assistant's (`provenance`). To make a CV and fill it in one call,
    use document.compose."""
    session = call.write()
    cv_id, cv = _create(session, call.args)
    given = themes.origin(cv.get("apparence"))
    return session.commit(
        f"CV « {cv_manager.display_name(cv)} » créé",
        cv=cv_id,
        type=cv_manager.cv_type(cv),
        provenance=PROVENANCES[0],
        **({"theme": given} if given else {}),
    )


@op("document.rename", write=True)
def document_rename(call: Call) -> dict[str, Any]:
    args = call.args
    session = call.write()
    cv_id, cv = session.cv(args)
    name = cv_manager.clean_name(args.text("name", required=True, limit=cv_manager.NAME_MAX_LENGTH + 20))
    problem = cv_manager.name_problem(name, [n for i, n in cv_manager.names(session.work.cvs).items() if i != cv_id])
    if problem:
        raise ApiError("invalid_input", problem)
    cv["nom"] = name
    return session.commit(f"CV « {cv_id} » renommé", cv=cv_id)


@op("document.delete", write=True)
def document_delete(call: Call) -> dict[str, Any]:
    args = call.args
    session = call.write()
    cv_id, cv = session.cv(args)
    confirm = args.flag("confirm")
    if len(session.work.cvs) <= 1:
        raise ApiError("invalid_input", cv_manager.LAST_CV)
    if not confirm:
        raise NeedsConfirmation(
            f"Le CV « {cv_manager.display_name(cv)} » va être supprimé (une copie reste dans les sauvegardes).",
            {"cv": cv_id, "rewordings": len(overrides.listing(_cv_profile(session, cv), cv))},
        )
    session.work.cvs = cv_manager.removed(session.work.cvs, cv_id)
    return session.commit(f"CV « {cv_id} » supprimé", cv=cv_id)


@op("document.delete_unique", write=True)
def document_delete_unique(call: Call) -> dict[str, Any]:
    """Delete CVs of type unique, nothing else: `cvs` lists the ids (default: every unique CV). A reference CV is
    refused by name, and so is a deletion that would leave no CV. Without `confirm: true` nothing is deleted: the answer
    lists the CVs concerned, to show to the user. The profile and the libraries are never touched."""
    args = call.args
    session = call.write()
    ws = session.work
    wanted = args.strings("cvs")
    unknown = [cv_id for cv_id in wanted if cv_id not in ws.cvs]
    if unknown:
        raise ApiError("not_found", f"Aucun CV « {unknown[0]} » (disponibles : {', '.join(ws.cvs)}).")
    kept = [cv_id for cv_id in wanted if not cv_manager.is_unique(ws.cvs[cv_id])]
    if kept:
        names = ", ".join(f"« {cv_manager.display_name(ws.cvs[cv_id])} »" for cv_id in kept)
        raise ApiError(
            "invalid_input",
            f"Refusé : {names} n’est pas un CV de candidature unique. Seuls ces CV se suppriment en lot : "
            "changez d’abord son type (document.set) si c’est bien voulu.",
        )
    targets = list(dict.fromkeys(wanted)) or [cv_id for cv_id, cv in ws.cvs.items() if cv_manager.is_unique(cv)]
    confirm = args.flag("confirm")
    if not targets:
        return session.commit("Aucun CV unique à supprimer", deleted=[])
    if len(targets) >= len(ws.cvs):
        raise ApiError("invalid_input", cv_manager.LAST_CV)
    concerned = [
        {"id": cv_id, "name": cv_manager.display_name(ws.cvs[cv_id]), "library": ws.cvs[cv_id]["langue"]}
        for cv_id in targets
    ]
    if not confirm:
        names = ", ".join(f"« {row['name']} »" for row in concerned)
        raise NeedsConfirmation(
            f"{len(concerned)} CV de candidature unique vont être supprimés : {names}. Une copie reste dans les "
            "sauvegardes ; les CV de référence et le profil ne sont pas touchés.",
            {"cvs": concerned, "count": len(concerned), "kept": len(ws.cvs) - len(concerned)},
        )
    session.work.cvs = cv_manager.without(ws.cvs, targets)
    return session.commit(f"{len(targets)} CV uniques supprimés", deleted=concerned)


def _apply_settings(args: Args, cv: dict[str, Any]) -> dict[str, Any]:
    """Change the settings of a CV in place; what changed, {setting: {before, after}}."""
    before = {key: cv[key] for key in ("titre", "accroche", "max_pages", "template")}
    before["type"] = cv_manager.cv_type(cv)
    before["surtitre"] = cv.get("surtitre", "")
    if args.has("surtitre"):  # the small line above the name of the graphic header; its look is the theme's
        line = " ".join(args.text("surtitre", limit=model.SURTITRE_MAX).split())
        if line:
            cv["surtitre"] = line
        else:
            cv.pop("surtitre", None)
    if args.has("type"):
        if args.choice("type", model.CV_TYPES, required=True) == cv_manager.TYPE_REFERENCE:
            cv.pop("type", None)  # the default kind is written as nothing
        else:
            cv["type"] = cv_manager.TYPE_UNIQUE
    if args.has("title"):
        cv["titre"] = args.text("title", limit=TITLE_LIMIT).strip()
    if args.has("hook"):
        cv["accroche"] = args.text("hook", limit=HOOK_LIMIT).strip()
    if args.has("max_pages"):
        cv["max_pages"] = args.integer("max_pages", 1, low=1, high=model.MAX_PAGES_LIMIT)
    if args.has("format"):
        cv["template"] = "ats.html" if args.choice("format", model.FORMATS, required=True) == "ats" else "visuel.html"
    sections = args.mapping("sections")
    for fmt, ids in sections.items():
        if fmt not in model.FORMATS or not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise ApiError(
                "invalid_input", f"« sections » : {{format: [rubriques]}} avec format parmi {', '.join(model.FORMATS)}."
            )
        unknown = [i for i in ids if i not in model.SECTION_IDS]
        if unknown:
            raise ApiError(
                "invalid_input",
                f"Rubrique(s) inconnue(s) : {', '.join(unknown)} (au choix : {', '.join(model.SECTION_IDS)}).",
            )
        cv["formats"][fmt]["rubriques"] = list(dict.fromkeys(ids))
    titles = args.mapping("section_titles")
    if titles:
        current = dict(cv.get("titres_rubriques") or {})
        for section, text in titles.items():
            if section not in model.SECTION_IDS:
                raise ApiError("invalid_input", f"Rubrique inconnue : {section}.")
            if text is None or text == "":
                current.pop(section, None)
                continue
            reason = model.title_problem(text)
            if reason:
                raise ApiError("invalid_input", f"Titre de la rubrique « {section} » : {reason}")
            current[section] = text.strip()
        if current:
            cv["titres_rubriques"] = current
        else:
            cv.pop("titres_rubriques", None)
    after = {key: cv[key] for key in before if key not in ("type", "surtitre")}
    after["type"] = cv_manager.cv_type(cv)
    after["surtitre"] = cv.get("surtitre", "")
    changes = {key: {"before": before[key], "after": after[key]} for key in before if before[key] != after[key]}
    return changes


@op("document.set", write=True)
def document_set(call: Call) -> dict[str, Any]:
    """The settings of a CV: title, hook, `surtitre` (the small line above the name), default format, page limit, the sections of each format and their titles,
    and its `type` (reference | unique; the provenance is a fact about how it was made and does not change)."""
    args = call.args
    session = call.write()
    cv_id, cv = session.cv(args)
    changes = _apply_settings(args, cv)
    return session.commit(f"CV « {cv_id} » : réglages", cv=cv_id, changes=changes)


# ------------------------------------------------------------------------------------------------ selection


def _drop(cv: dict[str, Any], gone: set[str]) -> None:
    """Take ids out of every list of the selections of a CV (in place)."""
    if not gone:
        return
    holders = [cv, *(cv["formats"][fmt] for fmt in model.FORMATS)]
    for holder in holders:
        if isinstance(holder.get("experiences"), list):
            holder["experiences"] = [
                {"id": row["id"], "missions": [m for m in row["missions"] if m not in gone]}
                for row in holder["experiences"]
                if row["id"] not in gone
            ]
        for key in SIMPLE_KEYS:
            if isinstance(holder.get(key), list):
                holder[key] = [item for item in holder[key] if item not in gone]
        if isinstance(holder.get("pastilles"), dict):
            holder["pastilles"] = {
                group: [chip for chip in chips if chip not in gone]
                for group, chips in holder["pastilles"].items()
                if group not in gone
            }


def _merge(current: list[Any], given: list[Any], mode: str) -> list[Any]:
    given = list(dict.fromkeys(given))
    if mode == "replace":
        return given
    if mode == "add":
        return [*current, *[item for item in given if item not in current]]
    return [item for item in current if item not in given]


def _current(profile: dict[str, Any], cv: dict[str, Any], layout: str, key: str) -> Any:
    fmt = "graphique" if layout == "both" else layout
    value = model.selection(cv, fmt, key)
    if value is None:  # an optional kind without a list shows all of its items
        value = {} if key in model.DICT_SELECTIONS else [item["id"] for item in profile.get(key, ())]
    return copy.deepcopy(value)


def _store(cv: dict[str, Any], layout: str, key: str, value: Any, dropped: set[str]) -> None:
    """Write a selection; for `both` the shared list wins, so a format's own list is dropped (and named in `dropped`)."""
    if layout == "both":
        cv[key] = value
        for fmt in model.FORMATS:
            if key in cv["formats"][fmt]:
                dropped.add(f"{fmt}:{key}")
            cv["formats"][fmt].pop(key, None)
    else:
        cv["formats"][layout][key] = value


def _known(profile: dict[str, Any], identifiers: list[str], kind: str, where: str) -> None:
    for identifier in identifiers:
        found = itemkinds.find(profile, identifier)
        if found is None or found.kind.name != kind:
            raise ApiError(
                "not_found", f"{where} : aucun élément de genre « {kind} » avec l’identifiant « {identifier} »."
            )


def _select_experiences(
    profile: dict[str, Any], cv: dict[str, Any], layout: str, given: list[dict[str, Any]], mode: str, dropped: set[str]
) -> None:
    rows = []
    index = {row["id"]: row for row in profile["experiences"]}
    for number, raw in enumerate(given):
        one = entry_args(raw, f"experiences[{number}]")
        identifier = one.text("id", required=True, limit=64)
        wanted = one.raw("missions", "all")
        one.finish()
        row = index.get(identifier)
        if row is None:
            raise ApiError("not_found", f"experiences[{number}] : aucune expérience « {identifier} ».")
        every = list(row["missions"])
        missions = every if wanted == "all" else wanted
        if not isinstance(missions, list) or not all(isinstance(m, str) for m in missions):
            raise ApiError("invalid_input", f"experiences[{number}].missions : « all » ou une liste d’identifiants.")
        stray = [m for m in missions if m not in every]
        if stray:
            raise ApiError(
                "not_found", f"experiences[{number}] : la mission « {stray[0]} » n’est pas dans cette expérience."
            )
        rows.append({"id": identifier, "missions": list(dict.fromkeys(missions)), "all": wanted == "all"})
    current = _current(profile, cv, layout, "experiences")
    by_id = {row["id"]: row for row in current}
    if mode == "replace":
        result = [{"id": row["id"], "missions": row["missions"]} for row in rows]
    elif mode == "add":
        for row in rows:
            if row["id"] in by_id:
                by_id[row["id"]]["missions"] = _merge(by_id[row["id"]]["missions"], row["missions"], "add")
            else:
                by_id[row["id"]] = {"id": row["id"], "missions": row["missions"]}
        result = list(by_id.values())
    else:
        result = []
        for row in current:
            gone = next((r for r in rows if r["id"] == row["id"]), None)
            if gone is None:
                result.append(row)
            elif not gone["all"]:
                result.append({"id": row["id"], "missions": [m for m in row["missions"] if m not in gone["missions"]]})
    _store(cv, layout, "experiences", result, dropped)


def _select_chips(
    profile: dict[str, Any], cv: dict[str, Any], layout: str, given: dict[str, Any], mode: str, dropped: set[str]
) -> None:
    groups = profile["competences"]
    current = _current(profile, cv, layout, "pastilles")
    for group, chips in given.items():
        if group not in groups:
            raise ApiError("not_found", f"pastilles : aucun groupe de compétences « {group} ».")
        if not isinstance(chips, list) or not all(isinstance(c, str) for c in chips):
            raise ApiError("invalid_input", f"pastilles.{group} doit être une liste d’identifiants.")
        every = [chip["id"] for chip in groups[group]["elements"]]
        stray = [c for c in chips if c not in every]
        if stray:
            raise ApiError("not_found", f"pastilles.{group} : la pastille « {stray[0]} » n’est pas dans ce groupe.")
        current[group] = _merge(current.get(group, every), chips, mode)
    _store(cv, layout, "pastilles", current, dropped)


def _select_details(
    profile: dict[str, Any], cv: dict[str, Any], layout: str, given: dict[str, Any], mode: str, dropped: set[str]
) -> None:
    """`details` {parent id: [sub-item ids] | "all"}: what an experience, a formation, a project or a certification prints
    of its own réalisations, acquis, technologies... The order of the ids is the order of printing."""
    by_key: dict[str, dict[str, list[str]]] = {}
    for parent, ids in given.items():
        found = itemkinds.find(profile, parent)
        if found is None or found.kind.parent or found.kind.key not in model.SUBLISTS:
            raise ApiError(
                "not_found",
                f"details : « {parent} » n’est ni une expérience, ni une formation, ni un projet, ni une certification.",
            )
        every = [item["id"] for _, item in model.sub_items(found.holder, found.kind.key)]
        chosen = every if ids == "all" else ids
        if not isinstance(chosen, list) or not all(isinstance(i, str) for i in chosen):
            raise ApiError("invalid_input", f"details.{parent} : « all » ou une liste d’identifiants.")
        stray = [i for i in chosen if i not in every]
        if stray:
            raise ApiError("not_found", f"details.{parent} : « {stray[0]} » n’est pas dans cet élément.")
        key = model.SUBLIST_SELECTIONS[found.kind.key]
        current = by_key.setdefault(key, _current(profile, cv, layout, key))
        current[parent] = _merge(current.get(parent, []), list(dict.fromkeys(chosen)), mode)
    for key, current in by_key.items():
        _store(cv, layout, key, {parent: ids for parent, ids in current.items() if ids}, dropped)


def _apply_select(profile: dict[str, Any], cv: dict[str, Any], args: Args) -> dict[str, Any]:
    """Change the selections of a CV in place; what the answer says: the layout, the counts, the lists dropped."""
    layout = args.choice("layout", LAYOUTS, default="both")
    mode = args.choice("mode", MODES, default="replace")
    if args.flag("all"):
        cv_manager.select_everything(profile, cv)
        _drop(cv, {found.id for found in itemkinds.iter_items(profile) if suivi.is_archived(profile, found.id)})
    dropped: set[str] = set()
    if args.has("experiences"):
        _select_experiences(profile, cv, layout, args.entries("experiences"), mode, dropped)
    if args.has("pastilles"):
        _select_chips(profile, cv, layout, args.mapping("pastilles"), mode, dropped)
    if args.has("details"):
        _select_details(profile, cv, layout, args.mapping("details"), mode, dropped)
    for key in SIMPLE_KEYS:
        if args.has(key):
            ids = args.strings(key)
            _known(profile, ids, SELECTION_KINDS[key], key)
            _store(cv, layout, key, _merge(_current(profile, cv, layout, key), ids, mode), dropped)
    fmt = "graphique" if layout == "both" else layout
    counts = {
        key: len(value) for key in ("experiences", *SIMPLE_KEYS) if (value := model.selection(cv, fmt, key)) is not None
    }
    details = sum(
        len(ids)
        for key in model.SUBLIST_SELECTIONS.values()
        for ids in (model.selection(cv, fmt, key, {}) or {}).values()
    )
    return {
        "layout": layout,
        "selected": {**counts, **({"details": details} if details else {})},
        "dropped_own": sorted(dropped),
    }


@op("document.select", write=True)
def document_select(call: Call) -> dict[str, Any]:
    """Choose what a CV shows, and in what order (the order of the lists). Only the keys you give change.

    `layout`: both (default) | graphique | ats (`both` writes the list the two formats share and drops the list of its own
    that a format had for that key: the answer names them in `dropped_own`). `mode`: replace (default) | add | remove. Keys: experiences
    [{id, missions: [ids] | "all"}], competences [group ids], pastilles {group: [chip ids]}, projets, formations, langues,
    certifications, centres_interet, competences_transversales, complements, liens (lists of ids; no `liens` = every link
    of the header); details {experience, formation, project or certification id: [ids of its réalisations, acquis,
    technologies... ] | "all"} (nothing of an item is printed but what is listed); or `all: true` for the whole library
    (archived items left out)."""
    args = call.args
    session = call.write()
    cv_id, cv = session.cv(args)
    done = _apply_select(_cv_profile(session, cv), cv, args)
    return session.commit(f"CV « {cv_id} » : sélection", cv=cv_id, **done)


# ------------------------------------------------------------------------------------------------ rewording


def _apply_reword(profile: dict[str, Any], cv: dict[str, Any], args: Args) -> tuple[list[dict], list[dict]]:
    """Reword texts for one CV in place: (what was reworded, what went back to the library text)."""
    entries = args.entries("entries")
    clears = args.entries("clear")
    if not entries and not clears:
        raise ApiError("invalid_input", "Donnez « entries » (textes à reformuler) ou « clear » (à rétablir).")
    done, cleared = [], []
    for index, raw in enumerate(entries):
        where = f"entries[{index}]"
        one = entry_args(raw, where)
        identifier = one.text("id", required=True, limit=64)
        field = one.text("field", default="texte", limit=32)
        text = one.text("text", required=True, limit=overrides.TEXT_MAX)
        one.finish()
        original = located(where, lambda: overrides.put(cv, profile, identifier, field, text))
        done.append({"id": identifier, "field": field, "original": original, "text": " ".join(text.split())})
    for index, raw in enumerate(clears):
        one = entry_args(raw, f"clear[{index}]")
        identifier = one.text("id", required=True, limit=64)
        only = one.text("field", limit=32) or None
        one.finish()
        cleared.append({"id": identifier, "fields": overrides.clear(cv, identifier, only)})
    return done, cleared


@op("document.reword", write=True)
def document_reword(call: Call) -> dict[str, Any]:
    """Word texts differently for this CV only; the library is never changed. `entries`: [{id, field, text}] (fields:
    mission → texte; experience → poste, description; project → nom, type, description, stack; …: status.schema lists
    them). `clear`: [{id, field?}] goes back to the library text. Write only what the library says, in other words."""
    args = call.args
    session = call.write()
    cv_id, cv = session.cv(args)
    done, cleared = _apply_reword(_cv_profile(session, cv), cv, args)
    return session.commit(f"CV « {cv_id} » : reformulations", cv=cv_id, reworded=done, cleared=cleared)


COMPOSE_PARTS = ("create", "settings", "select", "reword")


@op("document.compose", write=True)
def document_compose(call: Call) -> dict[str, Any]:
    """Make or complete a whole CV in ONE call, all or nothing (one validation, one backup, one journal line). `cv` (an
    existing CV) or `create` (what document.create takes: name, library, format, type, title, hook, max_pages,
    copy_from, select, theme); then, in this order, `settings` (what document.set takes), `select` (what document.select takes,
    with `details`), `reword` ({entries, clear} of document.reword) and `look` or `theme` (a theme of theme.list; a new CV gets the user's preferred theme when you ask for none).
    `check` (default true) adds the quality checks of the CV to the answer. Nothing is exported: use export.pdf /
    export.docx afterwards."""
    args = call.args
    session = call.write()
    parts = {name: args.mapping(name) for name in COMPOSE_PARTS}
    given = args.text("cv", limit=64)
    look = args.text("look", limit=recovery.LOOK_NAME_MAX) or args.text("theme", limit=80)
    check = args.flag("check", True)
    if bool(given) == bool(parts["create"]):
        raise ApiError("invalid_input", "Donnez « cv » (un CV existant) ou « create » (un nouveau CV), l’un des deux.")

    def sub(name: str) -> Args:
        return entry_args(parts[name], name)

    if given:
        cv_id, cv = session.cv(Args({"cv": given}))
    else:
        if look:  # a look is asked: the preferred theme is not laid under it
            parts["create"].setdefault("theme", ops_theme.NONE)
        made = sub("create")
        cv_id, cv = _create(session, made)
        made.finish()
    profile = _cv_profile(session, cv)
    result: dict[str, Any] = {"cv": cv_id}
    if parts["settings"]:
        one = sub("settings")
        result["changes"] = _apply_settings(one, cv)
        one.finish()
    if parts["select"]:
        one = sub("select")
        result.update(_apply_select(profile, cv, one))
        one.finish()
    if parts["reword"]:
        one = sub("reword")
        result["reworded"], result["cleared"] = _apply_reword(profile, cv, one)
        one.finish()
    if look:
        result["look"] = _apply_look(call, session, cv, look)
    done = session.commit(f"CV « {cv_id} » composé", **result)
    if check:
        done["check"] = ops_check.review(session, cv_id, session.work.cvs[cv_id])
    return done


# ------------------------------------------------------------------------------------------------ appearance

_PARTS = set(appearance_model.KEYS)
_NO_IMAGES = "Les images (photo, bannière image) ne se règlent pas par l’API : faites-le dans SeaV, page Apparence."


def _options() -> dict[str, Any]:
    options: dict[str, Any] = {
        "modele": {"style": list(appearance_model.STYLES), "colonnes": list(appearance_model.COLUMNS)},
        "banniere": {
            "type": [name for name in appearance_model.BANNER_TYPES if name != "image"],
            "modele": list(appearance_model.PRESETS),
            "couleur": "#RRGGBB (types unie et degrade : la première couleur)",
            "couleur2": "#RRGGBB (type degrade : la seconde)",
            "angle": "0 à 360 degrés, 0 vers le haut (type degrade, défaut 135)",
            "voile": f"0 à {appearance_model.VEIL_MAX} % (image : l’opacité du voile, défaut {appearance_model.VEIL_DEFAULT})",
            "filet": {
                "actif": "true | false (le liseré du haut : vrai seulement pour le modèle classique, par défaut)",
                "epaisseur": f"{appearance_model.RULE_MIN:g} à {appearance_model.RULE_MAX:g} mm",
                "couleur": "#RRGGBB",
            },
            "decorations": {
                "actif": "true | false (bulles et anneaux)",
                "couleur": "#RRGGBB",
                "taille": list(appearance_model.ORNAMENT_SIZES),
                "position": list(appearance_model.ORNAMENT_SIDES),
                "opacite": "0 à 100 %",
            },
            "textes": {key: "#RRGGBB (" + what + ")" for key, what in appearance_model.BANNER_TEXTS.items()},
        },
        "theme": {"id": "la marque du thème donné (posée par theme.apply, ne change rien à l’impression)"},
        "photo": {"afficher": "true | false (si le profil a une photo)", "forme": list(appearance_model.SHAPES)},
        "couleurs": {name: "#RRGGBB" for name in appearance_model.COLORS},
        "police": {"titres": list(appearance_model.TITLE_FONTS), "texte": list(appearance_model.BODY_FONTS)},
        "echelle": {
            "graphique": f"{appearance_model.SCALE_MIN} à {appearance_model.SCALE_MAX}",
            "ats": f"{appearance_model.SCALE_MIN} à {appearance_model.SCALE_MAX}",
        },
        "marges": {fmt: list(appearance_model.MARGINS) for fmt in model.FORMATS},
    }
    for part, keys in appearance_model.CHOICES.items():  # {part: {key: [values]}}, the first of each is not the default
        options.setdefault(part, {}).update({key: list(spec[1]) for key, spec in keys.items()})
    options["densite"] = {
        "mode": list(density.MODES),
        "objectif": list(density.GOALS),
        "niveau": f"nombre de {density.RUNG_MIN} (serré) à {density.RUNG_MAX} (aéré), par huitièmes, posé par document.optimize",
        "niveau_ats": "idem pour le CV ATS seul (son texte est plus gros) ; absent : il suit « niveau » ; posé par document.optimize",
        "cible": f"remplissage visé de la dernière page, {density.TARGET_MIN} à {density.TARGET_MAX} % (défaut {density.DEFAULT_TARGET} ; "
        + ", ".join(f"{label} {value}" for label, value in density.TARGETS.values())
        + ")",
        "perso": {
            key: f"{p.low:g} à {p.high:g} {p.unit} (base {density.BASE[key]:g})" for key, p in density.PARAMS.items()
        },
    }
    options["pagination"] = {
        "sauts": f"liste de rubriques (saut de page avant : {', '.join(appearance_model.PLACEABLE)})"
    }
    options["disposition"]["colonne_droite"] = (
        f"liste de rubriques parmi {', '.join(appearance_model.PLACEABLE)} (par défaut : "
        f"{', '.join(appearance_model.ASIDE_DEFAULT)})"
    )
    return options


@op("appearance.get")
def appearance_get(call: Call) -> dict[str, Any]:
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    block = cv.get("apparence", {})
    return {
        "cv": cv_id,
        "set": block,
        "effective": appearance_model.effective(block),
        "warnings": appearance_model.warnings(block),
        "options": _options(),
    }


def _check_block(block: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    block = appearance_model.normalise(block)
    banner = block.get("banniere", {}) if isinstance(block, dict) else {}
    if isinstance(banner, dict) and (banner.get("type") == "image" or "image" in banner or "moyenne" in banner):
        raise ApiError("invalid_input", _NO_IMAGES)
    found = appearance_model.problems(block, "apparence")
    if (
        isinstance(block, dict)
        and isinstance(block.get("photo"), dict)
        and block["photo"].get("afficher")
        and not profile.get("photo")
    ):
        found.append("apparence : le profil n’a pas de photo à afficher (ajoutez-la dans SeaV).")
    if found:
        raise ApiError("invalid_input", "Apparence refusée : " + " ".join(found))
    return block


@op("appearance.set", write=True)
def appearance_set(call: Call) -> dict[str, Any]:
    """Change the look of a CV: `values` has the parts to change ({modele: {style}, couleurs: {navy: "#..."}, …}); a part
    or value set to null goes back to the default. Parts: see `options` of appearance.get. The settings that only the
    graphic format follows are written all the same; the ATS page follows echelle, marges, police and espacement."""
    args = call.args
    session = call.write()
    cv_id, cv = session.cv(args)
    values = args.mapping("values", required=True)
    unknown = sorted(set(values) - _PARTS)
    if unknown:
        raise ApiError(
            "invalid_input", f"Partie(s) inconnue(s) : {', '.join(unknown)} (au choix : {', '.join(sorted(_PARTS))})."
        )
    block = copy.deepcopy(cv.get("apparence") or {})
    for part, new in values.items():
        if new is None:
            block.pop(part, None)
        elif isinstance(new, dict):
            current = block.get(part)
            block[part] = {**(current if isinstance(current, dict) else {}), **new}
        else:
            raise ApiError("invalid_input", f"« {part} » doit être un objet (ou null).")
    block = _check_block(block, _cv_profile(session, cv))
    if block:
        cv["apparence"] = block
    else:
        cv.pop("apparence", None)
    return session.commit(f"CV « {cv_id} » : apparence", cv=cv_id, set=block, warnings=appearance_model.warnings(block))


@op("appearance.reset", write=True)
def appearance_reset(call: Call) -> dict[str, Any]:
    args = call.args
    session = call.write()
    cv_id, cv = session.cv(args)
    parts = args.strings("parts")
    unknown = sorted(set(parts) - _PARTS)
    if unknown:
        raise ApiError("invalid_input", f"Partie(s) inconnue(s) : {', '.join(unknown)}.")
    block = {key: value for key, value in (cv.get("apparence") or {}).items() if parts and key not in parts}
    if block:
        cv["apparence"] = block
    else:
        cv.pop("apparence", None)
    return session.commit(f"CV « {cv_id} » : apparence rétablie", cv=cv_id)


@op("appearance.fix_contrast", write=True)
def appearance_fix_contrast(call: Call) -> dict[str, Any]:
    """Mend the low contrasts that `appearance.get` warns about by the smallest change: a colour nudged toward black
    or white (its hue stays), the veil of a banner picture raised. The style, banner model, layout and every colour that
    already reads stay. `apply: false` (default) only lists the `changes` (part, key, before, after, contrast before and
    after); `apply: true` writes them and gives `undo` (the `appearance.set` calls that put the old values back; absent
    for a banner picture: restore the `backup`). `remaining` is what no step can mend."""
    args = call.args
    apply = args.flag("apply")
    session = call.write() if apply else call.read()
    cv_id, cv = session.cv(args)
    theme = checks.theme_colours(ops_check._theme(session))
    before = copy.deepcopy(cv.get("apparence") or {})
    block, changes = appearance_model.contrast_fix(before, theme)
    result: dict[str, Any] = {
        "cv": cv_id,
        "changes": changes,
        "remaining": appearance_model.warnings(block, theme),
        "applied": False,
    }
    if not changes:
        result["message"] = "Aucun contraste à corriger." if not result["remaining"] else "Rien n’est réparable ici."
        return result
    if not apply:
        return result
    cv["apparence"] = block
    done = session.commit(f"CV « {cv_id} » : contraste corrigé", cv=cv_id)
    result.update(applied=not call.dry_run, backup=done.get("backup"), revision=done.get("revision"))
    if before.get("banniere", {}).get("type") != "image":
        parts = sorted({change["part"] for change in changes})
        kept = {part: before[part] for part in parts if part in before}
        result["undo"] = [{"op": "appearance.reset", "args": {"cv": cv_id, "parts": parts}}]
        if kept:
            result["undo"].append({"op": "appearance.set", "args": {"cv": cv_id, "values": kept}})
    return result


@op("appearance.copy", write=True)
def appearance_copy(call: Call) -> dict[str, Any]:
    """Give the look of one CV (`cv`, or `from_cv`) to the CVs of `to` (it replaces theirs; the backup of the call keeps them)."""
    args = call.args
    session = call.write()
    _, source = session.cv(args, "from_cv" if args.has("from_cv") else "cv")
    targets = args.strings("to", required=True)
    block = copy.deepcopy(source.get("apparence") or {})
    for target in targets:
        cv = session.work.cvs.get(target)
        if cv is None:
            raise ApiError("not_found", f"Aucun CV « {target} ».")
        if block:
            cv["apparence"] = copy.deepcopy(block)
        else:
            cv.pop("apparence", None)
    return session.commit("Apparence copiée", to=targets)


# ------------------------------------------------------------------------------------------------ looks (themes)
# The ready-made looks and the looks a person saved are themes now (theme.*, ADR 0024): these four operations keep
# their names and answers for the assistants that know them, and do the same thing as theme.list / theme.apply /
# theme.create / theme.delete.


@op("appearance.templates")
def appearance_templates(call: Call) -> dict[str, Any]:
    """The ready-made retouches (`looks`) and the themes the user saved (`personal`), each with the settings it applies.
    theme.list gives the whole library, the designed themes included."""
    found = ops_theme.failing(lambda: themes.all_themes(call.root))
    return {
        "looks": [
            {"id": theme.id, "name": theme.name, "note": theme.description, "block": theme.block}
            for theme in found
            if theme.builtin and theme.scope == themes.RETOUCH
        ],
        "personal": [{"name": theme.name, "block": theme.block} for theme in found if not theme.builtin],
    }


def _apply_look(call: Call, session: Session, cv: dict[str, Any], template: str) -> dict[str, Any]:
    """Give a CV a theme (an id or a name of theme.list), in place; the block it now has."""
    theme = ops_theme.failing(lambda: themes.find(call.root, template))
    return ops_theme.give_theme(call, cv, theme)


@op("appearance.apply_template", write=True)
def appearance_apply_template(call: Call) -> dict[str, Any]:
    """Give a CV a theme or a retouch (`template`: its id or its name, see theme.list): a theme replaces the style, a
    retouch only the parts it sets. theme.apply does the same for several CVs at once."""
    args = call.args
    session = call.write()
    cv_id, cv = session.cv(args)
    template = args.text("template", required=True, limit=80)
    block = _apply_look(call, session, cv, template)
    return session.commit(f"CV « {cv_id} » : thème « {template} »", cv=cv_id, set=block)


@op("appearance.save_template", write=True)
def appearance_save_template(call: Call) -> dict[str, Any]:
    """Keep the look of a CV under a name as a theme, to give it to other CVs later (a theme of that name is replaced,
    a built-in one never). theme.create does the same and also takes settings that come from no CV."""
    args = call.args
    session = call.read()
    cv_id, cv = session.cv(args)
    name = args.text("name", required=True, limit=recovery.LOOK_NAME_MAX)
    args.finish()
    if call.dry_run:
        return {"changed": True, "dry_run": True, "name": name, "cv": cv_id}
    block, pictures = copy.deepcopy(cv.get("apparence") or {}), ops_theme.workspace_picture(call.root)
    own = {theme.name.casefold(): theme for theme in themes.user_themes(call.root)}
    if name.casefold() in own:
        theme = ops_theme.failing(
            lambda: themes.update(call.root, own[name.casefold()].id, block=block, pictures=pictures)
        )
    else:
        theme = ops_theme.failing(lambda: themes.create(call.root, name, block, pictures=pictures))
    return {"changed": True, "name": theme.name, "cv": cv_id, "block": theme.block, "theme": theme.id}


@op("appearance.delete_template", write=True)
def appearance_delete_template(call: Call) -> dict[str, Any]:
    """Delete a theme the user saved (the CVs that got it keep it). theme.delete does the same (with `confirm`)."""
    name = call.args.text("name", required=True, limit=recovery.LOOK_NAME_MAX)
    call.args.finish()
    theme = ops_theme.failing(lambda: themes.find(call.root, name))
    if theme.builtin:
        raise ApiError("not_found", f"Aucun modèle d’apparence enregistré sous « {name} ».")
    if call.dry_run:
        return {"changed": True, "dry_run": True, "name": theme.name}
    ops_theme.failing(lambda: themes.delete(call.root, theme.id))
    return {"changed": True, "name": theme.name}
