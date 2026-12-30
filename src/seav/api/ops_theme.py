"""theme.*: the library of themes, for assistants (ADR 0024, no Qt but for the thumbnail of an exported file).

A theme is the style of a CV kept under a name (see `themes.py`). These operations list and read the themes, make,
change, duplicate, rename and delete the user's own, mark favourites and the default theme, give a theme to one CV or to
several, and move a theme through a ``.seavtheme`` file. Nothing here touches the content of a CV, and a theme that
changes never changes a CV that already has it.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .. import appearance_model, images, theme_package, themes
from .agent import compactor, op
from .core import ApiError, Args, Call, NeedsConfirmation, Session, resolve_inside

NONE = "none"  # `theme: "none"` of document.create: a CV with no theme, whatever the default theme is
SCOPES = ("all", "builtin", "mine", "favorites")


def failing(action: Callable[[], Any]) -> Any:
    """Run `action`; the French errors of the library of themes become API errors (with their own code)."""
    try:
        return action()
    except themes.ThemeError as error:
        raise ApiError(error.code, str(error)) from None
    except theme_package.PackageError as error:
        raise ApiError("invalid_input", str(error)) from None


def workspace_picture(root: Path) -> Callable[[str], bytes | None]:
    """The bytes of a picture of the workspace by its id (None when there is none)."""

    def read(identifier: str) -> bytes | None:
        try:
            path = images.path_for(root, identifier)
            return path.read_bytes() if path.is_file() and not path.is_symlink() else None
        except (OSError, images.ImageError):
            return None

    return read


def _put_pictures(root: Path, pictures: dict[str, bytes]) -> None:
    """Write the pictures a theme brings into the workspace's ``images`` folder (an id already there is left alone)."""
    for identifier, data in pictures.items():
        path = images.path_for(root, identifier)
        if path.exists():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_bytes(data)
        temporary.replace(path)


def give_theme(call: Call, cv: dict[str, Any], theme: themes.Theme) -> dict[str, Any]:
    """Give a theme to a CV of the session (in place): the block it now has. A dry run writes nothing."""
    block, pictures = failing(
        lambda: themes.apply_to_block(cv.get("apparence"), theme, picture=workspace_picture(call.root))
    )
    found = appearance_model.problems(block, "apparence")
    if found:
        raise ApiError("invalid_input", "Thème refusé : " + " ".join(found))
    if pictures and not call.dry_run:
        _put_pictures(call.root, pictures)
    cv["apparence"] = block
    return block


def _theme_arg(call: Call, name: str = "theme", *, required: bool = True) -> themes.Theme | None:
    key = call.args.text(name, required=required, limit=80)
    return failing(lambda: themes.find(call.root, key)) if key else None


def _theme(call: Call) -> themes.Theme:
    """The theme a call names (required)."""
    theme = _theme_arg(call)
    if theme is None:  # `args.text(required=True)` already refused a missing one
        raise ApiError("invalid_input", "Donnez « theme » (l’id ou le nom d’un thème).")
    return theme


def _row(call: Call, theme: themes.Theme) -> dict[str, Any]:
    return themes.summary(theme, call.root)


def _view(call: Call, theme: themes.Theme) -> dict[str, Any]:
    return {
        **_row(call, theme),
        "apparence": theme.block,
        "pictures": sorted(theme.pictures),
        "warnings": appearance_model.warnings(theme.block),
    }


def _changes(args: Args) -> dict[str, Any]:
    """The `apparence` a call lays over a theme: parts to change, a part set to null goes away."""
    given = args.mapping("apparence")
    unknown = sorted(set(given) - set(appearance_model.KEYS))
    if unknown:
        raise ApiError("invalid_input", f"Partie(s) inconnue(s) : {', '.join(unknown)}.")
    if any(isinstance(value, dict) and value.get("image") for value in [given.get("banniere")]):
        raise ApiError("invalid_input", "Une image ne se règle pas par l’API : elle vient d’un CV (« from_cv »).")
    return given


# ------------------------------------------------------------------------------------------------ reading


@op("theme.list")
def theme_list(call: Call) -> dict[str, Any]:
    """The themes: `scope` all (default) | builtin | mine | favorites. Each has an id (stable: use it everywhere),
    a name, `builtin`, `scope` (complet: replaces the whole style of a CV; retouche: only sets a few parts),
    `favorite`, `default`. Also the default theme: the one a new CV gets when no look is asked."""
    wanted = call.args.choice("scope", SCOPES, default="all")
    call.args.finish()
    everything = failing(lambda: themes.all_themes(call.root))
    favourites = set(themes.favourites(call.root))
    chosen = {
        "all": everything,
        "builtin": [t for t in everything if t.builtin],
        "mine": [t for t in everything if not t.builtin],
        "favorites": [t for t in everything if t.id in favourites],
    }[wanted]
    return {
        "themes": [_row(call, theme) for theme in chosen],
        "default": themes.default_id(call.root),
        "favorites": themes.favourites(call.root),
    }


@compactor("theme.list")
def _list_short(result: dict[str, Any]) -> dict[str, Any]:
    rows = [
        [t["id"], t["name"], "retouche" if t["scope"] == "retouche" else "fourni" if t["builtin"] else "perso"]
        for t in result["themes"]
    ]
    return {"themes": rows, "default": result["default"], "favorites": result["favorites"]}


@op("theme.get")
def theme_get(call: Call) -> dict[str, Any]:
    """One theme: its `apparence` (the style it gives), its pictures and the readability warnings of its colours."""
    theme = _theme(call)
    call.args.finish()
    return _view(call, theme)


@compactor("theme.get")
def _get_short(result: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in result.items() if key not in ("description", "warnings") or value}


@op("theme.default")
def theme_default(call: Call) -> dict[str, Any]:
    """The theme the user prefers (a CV made without a look gets it), or null."""
    call.args.finish()
    theme = failing(lambda: themes.default_theme(call.root))
    return {"default": _row(call, theme) if theme else None}


# ------------------------------------------------------------------------------------------------ the user's themes


def _source(call: Call, session: Session) -> tuple[dict[str, Any], Callable[[str], bytes | None]]:
    """The style a call gives a theme: that of the CV `from_cv`, with its picture read from the workspace."""
    _, cv = session.cv(call.args, "from_cv")
    return copy.deepcopy(cv.get("apparence") or {}), workspace_picture(call.root)


@op("theme.create", write=True)
def theme_create(call: Call) -> dict[str, Any]:
    """Keep a style as a new theme of the user: that of the CV `from_cv` (everything but its personal parts: page
    breaks, whether the photo shows, the density rung measured on its text) or the `apparence` you give (the parts
    of appearance.get), with a `name` and a `description`. A banner picture of the CV is copied into the theme."""
    args = call.args
    session = call.write()
    name = args.text("name", required=True, limit=themes.NAME_MAX + 20)
    description = args.text("description", limit=themes.DESCRIPTION_MAX)
    if bool(args.has("from_cv")) == bool(args.has("apparence")):
        raise ApiError("invalid_input", "Donnez « from_cv » (un CV) ou « apparence » (les réglages), l’un des deux.")
    if args.has("from_cv"):
        block, pictures = _source(call, session)
    else:
        block, pictures = _changes(args), (lambda _id: None)
    args.finish()
    if call.dry_run:
        failing(lambda: themes.style_of(block))
        return {"changed": True, "dry_run": True, "name": name}
    theme = failing(lambda: themes.create(call.root, name, block, description=description, pictures=pictures))
    return {"changed": True, **_row(call, theme)}


@op("theme.update", write=True)
def theme_update(call: Call) -> dict[str, Any]:
    """Change a theme of the user (a built-in one is duplicated first): `name`, `description`, and its style, either
    laid over it part by part (`apparence`, a part set to null goes away) or replaced by that of a CV (`from_cv`).
    A change of style needs `confirm: true` (it replaces what the theme gives: the CVs that already got it keep theirs)."""
    args = call.args
    session = call.write()
    theme = _theme(call)
    name = args.text("name", limit=themes.NAME_MAX + 20) if args.has("name") else None
    description = args.text("description", limit=themes.DESCRIPTION_MAX) if args.has("description") else None
    confirm = args.flag("confirm")
    block: dict[str, Any] | None = None
    pictures: Callable[[str], bytes | None] = lambda _id: None  # noqa: E731
    if args.has("from_cv") and args.has("apparence"):
        raise ApiError("invalid_input", "Donnez « from_cv » ou « apparence », pas les deux.")
    if args.has("from_cv"):
        block, pictures = _source(call, session)
    elif args.has("apparence"):
        block = failing(lambda: themes.merged(theme.block, _changes(args)))
        pictures = lambda identifier: theme.pictures.get(identifier)  # noqa: E731
    args.finish()
    if name is None and description is None and block is None:
        raise ApiError(
            "invalid_input", "Rien à changer : donnez « name », « description », « apparence » ou « from_cv »."
        )
    if block is not None and not confirm:
        raise NeedsConfirmation(
            f"Le style du thème « {theme.name} » va être remplacé (les CV qui l’ont déjà gardent le leur).",
            {"theme": theme.id},
        )
    if call.dry_run:
        return {"changed": True, "dry_run": True, **_row(call, theme)}
    new = failing(
        lambda: themes.update(call.root, theme.id, name=name, description=description, block=block, pictures=pictures)
    )
    return {"changed": True, **_row(call, new)}


@op("theme.rename", write=True)
def theme_rename(call: Call) -> dict[str, Any]:
    """Rename a theme of the user: its id stays the same."""
    theme = _theme(call)
    name = call.args.text("name", required=True, limit=themes.NAME_MAX + 20)
    call.write()
    call.args.finish()
    if call.dry_run:
        failing(lambda: themes.clean_name(name))
        return {"changed": True, "dry_run": True, "id": theme.id, "name": name}
    return {"changed": True, **_row(call, failing(lambda: themes.rename(call.root, theme.id, name)))}


@op("theme.duplicate", write=True)
def theme_duplicate(call: Call) -> dict[str, Any]:
    """A new theme of the user that starts as a copy of any theme (a built-in one too), with `apparence` laid over it part
    by part: « duplique Bubble avec une palette verte » is one call. `name` is required, `description` optional."""
    args = call.args
    theme = _theme(call)
    name = args.text("name", required=True, limit=themes.NAME_MAX + 20)
    description = args.text("description", limit=themes.DESCRIPTION_MAX) if args.has("description") else None
    changes = _changes(args)
    call.write()
    args.finish()
    if call.dry_run:
        return {"changed": True, "dry_run": True, "name": name}
    made = failing(lambda: themes.duplicate(call.root, theme.id, name, changes, description))
    return {"changed": True, **_row(call, made)}


@op("theme.delete", write=True)
def theme_delete(call: Call) -> dict[str, Any]:
    """Delete a theme of the user (the CVs that got it keep their copy). Needs `confirm: true`."""
    theme = _theme(call)
    confirm = call.args.flag("confirm")
    call.write()
    call.args.finish()
    if theme.builtin:
        raise ApiError("invalid_input", f"« {theme.name} » est un thème fourni : il ne se supprime pas.")
    if not confirm:
        raise NeedsConfirmation(
            f"Le thème « {theme.name} » va être supprimé (les CV qui l’ont gardent leur copie).", {"theme": theme.id}
        )
    if not call.dry_run:
        failing(lambda: themes.delete(call.root, theme.id))
    return {"changed": True, "id": theme.id, "name": theme.name, **({"dry_run": True} if call.dry_run else {})}


@op("theme.favorite", write=True)
def theme_favorite(call: Call) -> dict[str, Any]:
    """Add a theme to the favourites (`favorite: true`, the default) or take it out (`false`)."""
    theme = _theme(call)
    on = call.args.flag("favorite", True)
    call.write()
    call.args.finish()
    if not call.dry_run:
        failing(lambda: themes.set_favourite(call.root, theme.id, on))
    return {"changed": True, "id": theme.id, "favorite": on}


@op("theme.set_default", write=True)
def theme_set_default(call: Call) -> dict[str, Any]:
    """Choose the user's preferred theme (`theme`): a CV made later without a look gets it. Without `theme`, no
    theme is preferred any more. Replacing or clearing a chosen default needs `confirm: true`."""
    theme = _theme_arg(call, required=False)
    confirm = call.args.flag("confirm")
    call.write()
    call.args.finish()
    current = themes.default_id(call.root)
    if current and (theme is None or theme.id != current) and not confirm:
        previous = failing(lambda: themes.find(call.root, current))
        raise NeedsConfirmation(
            f"Le thème préféré, « {previous.name} », va être "
            + (f"remplacé par « {theme.name} »." if theme else "retiré : un nouveau CV sera fait comme avant."),
            {"default": current},
        )
    if not call.dry_run:
        failing(lambda: themes.set_default(call.root, theme.id if theme else None))
    return {"changed": (theme.id if theme else "") != current, "default": theme.id if theme else ""}


# ------------------------------------------------------------------------------------------------ giving a theme


def targets(session: Session, args: Args) -> list[str]:
    """The CVs a call names: `cv`, `cvs`, every CV of a `library` (a language), or `all`."""
    chosen: set[str] = set()
    single, many = args.text("cv", limit=64), args.strings("cvs")
    library, everything = args.text("library", limit=64), args.flag("all")
    for cv_id in [single, *many]:
        if cv_id and cv_id not in session.work.cvs:
            raise ApiError("not_found", f"Aucun CV « {cv_id} » (disponibles : {', '.join(session.work.cvs)}).")
        if cv_id:
            chosen.add(cv_id)
    if library:
        if library not in session.work.libraries:
            raise ApiError("not_found", f"La bibliothèque « {library} » n’existe pas.")
        chosen |= set(session.cvs_of(library))
    if everything:
        chosen |= set(session.work.cvs)
    if not chosen:
        raise ApiError("invalid_input", "Nommez les CV : « cv », « cvs », « library » (une langue) ou « all ».")
    return [cv_id for cv_id in session.work.cvs if cv_id in chosen]


@op("theme.apply", write=True)
def theme_apply(call: Call) -> dict[str, Any]:
    """Give a theme (`theme`, default: the user's preferred one) to one CV (`cv`), several (`cvs`), all those of a
    language (`library`) or all (`all: true`). It replaces the style of those CVs (a retouch only its own parts) and
    keeps what belongs to each: its page breaks, whether it shows the photo. A CV that already has a style of its
    own makes the call ask for `confirm: true` first, listing them. Afterwards `document.optimize` fits the page."""
    args = call.args
    session = call.write()
    theme = _theme_arg(call, required=False) or failing(lambda: themes.default_theme(call.root))
    if theme is None:
        raise ApiError("invalid_input", "Nommez un thème (« theme ») : aucun thème préféré n’est choisi.")
    chosen = targets(session, args)
    confirm = args.flag("confirm")
    args.finish()
    own = [
        cv_id
        for cv_id in chosen
        if session.work.cvs[cv_id].get("apparence") and themes.differences(session.work.cvs[cv_id]["apparence"], theme)
    ]
    if own and not confirm:
        raise NeedsConfirmation(
            f"Le style de {len(own)} CV va être remplacé par le thème « {theme.name} » : {', '.join(own)}.",
            {"theme": theme.id, "cvs": own},
        )
    warnings: list[str] = []
    for cv_id in chosen:
        block = give_theme(call, session.work.cvs[cv_id], theme)
        warnings += [line for line in appearance_model.warnings(block) if line not in warnings]
    result = session.commit(f"Thème « {theme.name} » donné à {len(chosen)} CV", theme=theme.id, cvs=chosen)
    if warnings:
        result["warnings"] = warnings
    if theme.block.get("densite", {}).get("mode") == "automatique":
        result["next"] = "document.optimize"
    return result


# ------------------------------------------------------------------------------------------------ the portable file


@op("theme.export", write=True)
def theme_export(call: Call) -> dict[str, Any]:
    """Write a theme as a ``.seavtheme`` file (settings, picture and miniature; no personal data) in an allowed folder:
    `file` (default: the `output` folder of the workspace). A file that exists needs `confirm: true`."""
    args = call.args
    theme = _theme(call)
    wanted = args.text("file", limit=400)
    confirm = args.flag("confirm")
    call.read()
    args.finish()
    folders = call.folders()
    path = (
        resolve_inside(wanted, folders, must_exist=False)
        if wanted
        else call.root / "output" / f"{theme.id}{theme_package.EXTENSION}"
    )
    if path.suffix.casefold() != theme_package.EXTENSION:
        path = path.with_name(path.name + theme_package.EXTENSION)
    if path.exists() and not confirm:
        raise NeedsConfirmation(f"Le fichier « {path.name} » existe déjà : il serait remplacé.", {"file": str(path)})
    if call.dry_run:
        return {"changed": True, "dry_run": True, "file": str(path)}
    from .. import theme_media  # Qt images, drawn only for a file that is really written

    path.parent.mkdir(parents=True, exist_ok=True)
    written = failing(lambda: theme_package.write(theme, path, theme_media.png(theme.block)))
    return {"changed": True, "id": theme.id, "file": str(written)}


@op("theme.import", write=True)
def theme_import(call: Call) -> dict[str, Any]:
    """Add the theme of a ``.seavtheme`` file (in an allowed folder) to the library, under a new id; `name` replaces
    the name in the file. The file is only data and is checked strictly: anything that is not a plain style and picture
    is refused. A name that is taken is refused."""
    args = call.args
    wanted = args.text("file", required=True, limit=400)
    name = args.text("name", limit=themes.NAME_MAX + 20) or None
    call.write()
    args.finish()
    path = resolve_inside(wanted, call.folders())
    if call.dry_run:
        theme = failing(lambda: theme_package.read(path))
        return {"changed": True, "dry_run": True, "name": name or theme.name}
    theme = failing(lambda: theme_package.import_theme(call.root, path, name))
    return {"changed": True, **_row(call, theme)}
