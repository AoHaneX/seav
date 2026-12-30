"""The library of themes: the *style* of a CV kept under a name, to give to other CVs (ADR 0024, pure, no Qt).

A theme is an ``apparence`` block without anything that belongs to a CV: no section to break before, no choice to show
the photo, no rung of the density that was measured on one CV's text. Everything else is in it: colours, fonts, banner
(with its decorative picture, kept in the theme's own folder), columns, margins, titles, skills, bullets, photo shape,
and how the density is chosen. A CV that gets a theme keeps a *copy* of the block (and a small ``apparence.theme``
mark that says where it came from): changing or deleting a theme never changes a CV that already has it.

Three sorts of themes live side by side: the built-in ones (code, `themes_builtin`), the four quick retouches that used to
be the « modèles d'apparence » (`appearance_model.LOOKS`: they only set a few parts and merge into the CV's look), and
the user's own, one folder each in ``<root>/themes/<id>/`` (``theme.json`` and the pictures it uses). The favourites and
the default theme are two small settings in ``reglages.json``. The looks the user saved before themes existed are read
once into that folder (`migrate_looks`); the old setting is left where it was.
"""

from __future__ import annotations

import copy
import json
import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from . import appearance_model, images, recovery, themes_builtin

FORMAT = 1
THEMES_DIR = "themes"
THEME_FILE = "theme.json"
NAME_MAX, DESCRIPTION_MAX, THEMES_MAX = 40, 160, 60
FAVOURITES_MAX = 100
SETTING = "themes"  # in reglages.json: {"favoris": [id...], "defaut": id}
MIGRATED = "themes_migres"
SCOPES = {"complet": "Remplace tout le style du CV", "retouche": "Ne change que quelques réglages"}
FULL, RETOUCH = "complet", "retouche"
ID_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?")
MARK = "theme"  # the key of the mark a CV keeps in its ``apparence`` block: {"id": theme id}
MAX_JSON_BYTES = 256 * 1024


class ThemeError(ValueError):
    """Something a theme cannot do; the message is French and says what to do. `code` is the API error code."""

    def __init__(self, message: str, code: str = "invalid_input") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Theme:
    id: str
    name: str
    block: dict[str, Any]
    description: str = ""
    builtin: bool = False
    scope: str = FULL
    created: str = ""
    pictures: dict[str, bytes] = field(default_factory=dict, compare=False, repr=False)

    @property
    def picture_ids(self) -> list[str]:
        image = _part(self.block, "banniere").get("image")
        return [image] if isinstance(image, str) else []


def _part(block: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = block.get(key)
    return value if isinstance(value, Mapping) else {}


# ------------------------------------------------------------------------------------------------ names and ids


def clean_name(name: Any) -> str:
    text = " ".join(str(name or "").split())
    if not text or len(text) > NAME_MAX:
        raise ThemeError(f"Le nom d’un thème fait de 1 à {NAME_MAX} caractères.")
    return text


def slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:30].strip("-")
    return text or "theme"


def new_id(name: str, taken: set[str]) -> str:
    base = slug(name)
    candidate, number = base, 2
    while candidate in taken:
        candidate = f"{base}-{number}"
        number += 1
    return candidate


# ------------------------------------------------------------------------------------------------ the style of a block


def style_of(block: Any) -> dict[str, Any]:
    """What of an ``apparence`` block belongs in a theme: the style, without what belongs to the CV."""
    kept = appearance_model.normalise(copy.deepcopy(block) if isinstance(block, Mapping) else {})
    kept.pop("pagination", None)  # the sections this CV starts a page with
    kept.pop(MARK, None)
    photo = kept.get("photo")
    if isinstance(photo, dict):
        photo.pop("afficher", None)  # whether this CV shows the photo of the profile
        if not photo:
            del kept["photo"]
    dens = kept.get("densite")
    if isinstance(dens, dict):
        for measured in ("niveau", "niveau_ats", "colonne"):  # found for the text of one CV by the optimiser
            dens.pop(measured, None)
        if not dens:
            del kept["densite"]
    return kept


def sanitised(block: Any) -> dict[str, Any]:
    """`style_of` for a block that comes from outside (an imported file, an assistant): only the keys this version
    knows are kept, so that nothing unknown can ever reach the page."""
    source = block if isinstance(block, Mapping) else {}
    known: dict[str, Any] = {}
    for key in appearance_model.KEYS:
        value = source.get(key)
        if isinstance(value, Mapping):
            allowed = appearance_model.SUB_KEYS.get(key)
            known[key] = {k: v for k, v in value.items() if allowed is None or k in allowed}
        elif value is not None:
            known[key] = value
    return style_of(known)


_PART_OF = {"style": "modele", "colonnes": "modele"}  # `appearance_model.effective` splits the model in two


def _comparable(block: Mapping[str, Any]) -> dict[str, Any]:
    """The style of a block with every default written out (a setting put back to its default equals one never set),
    and without what is a copy's own: the id of its picture and the average colour that follows it."""
    result = appearance_model.effective(style_of(block))
    banner = dict(result["banniere"])
    for derived in ("image", "moyenne"):
        if derived in banner:
            banner[derived] = "…"
    result["banniere"] = banner
    return result


def differences(block: Any, theme: Theme) -> list[str]:
    """The parts of the style of `block` that are not the theme's, in the order of `appearance_model.KEYS` (empty:
    the CV has exactly this theme). A retouch is compared on the parts it sets only."""
    block = block or {}
    mine = _comparable(block)
    theirs = _comparable(appearance_model.apply_look(block, theme.block) if theme.scope == RETOUCH else theme.block)
    wrong = {_PART_OF.get(key, key) for key in mine if key != "pagination" and mine[key] != theirs.get(key)}
    return [key for key in appearance_model.KEYS if key in wrong]


def origin(block: Any) -> str:
    """The id of the theme a CV's block says it came from, "" when it does not say."""
    mark = block.get(MARK) if isinstance(block, Mapping) else None
    value = mark.get("id") if isinstance(mark, Mapping) else None
    return value if isinstance(value, str) else ""


def merged(block: Mapping[str, Any], changes: Mapping[str, Any]) -> dict[str, Any]:
    """`block` with `changes` laid over it part by part, the way `appearance.set` does (a part set to None goes away)."""
    result = copy.deepcopy(dict(block))
    for part, new in changes.items():
        if new is None:
            result.pop(part, None)
        elif isinstance(new, Mapping):
            current = result.get(part)
            result[part] = {**(current if isinstance(current, dict) else {}), **copy.deepcopy(dict(new))}
        else:
            raise ThemeError(f"« {part} » doit être un objet (ou null).")
    return result


def apply_to_block(
    block: Any,
    theme: Theme,
    *,
    picture: Callable[[str], bytes | None] = lambda _id: None,
) -> tuple[dict[str, Any], dict[str, bytes]]:
    """(the new ``apparence`` block of a CV that gets `theme`, the pictures to put in the workspace's store).

    A full theme replaces the whole style and keeps what belongs to the CV (its page breaks, whether it shows the photo);
    a retouch only sets its own parts. `picture(id)` tells which bytes the workspace already holds under an id: the
    picture of a theme keeps its id when the store has none under it or the same bytes, else it gets a new one."""
    current = appearance_model.normalise(copy.deepcopy(block) if isinstance(block, Mapping) else {})
    if theme.scope == RETOUCH:
        return appearance_model.apply_look(current, theme.block), {}
    result = copy.deepcopy(theme.block)
    pictures: dict[str, bytes] = {}
    banner = result.get("banniere")
    if isinstance(banner, dict) and isinstance(banner.get("image"), str):
        old = banner["image"]
        data = theme.pictures.get(old)
        if data is None:
            raise ThemeError(f"L’image du thème « {theme.name} » est introuvable : enregistrez-le de nouveau.")
        held = picture(old)
        banner["image"] = old if held in (None, data) else images.new_id([old])
        pictures[banner["image"]] = data
    if isinstance(current.get("pagination"), dict):
        result["pagination"] = current["pagination"]
    shown = _part(current, "photo").get("afficher")
    if shown:
        result["photo"] = {**_part(result, "photo"), "afficher": True}
    result[MARK] = {"id": theme.id}
    return appearance_model.normalise(result), pictures


# ------------------------------------------------------------------------------------------------ built-in themes


def builtin_themes() -> list[Theme]:
    """The themes that come with the application: the designed ones, then the four quick retouches."""
    found = [
        Theme(key, spec["name"], appearance_model.normalise(copy.deepcopy(spec["block"])), spec["description"], True)
        for key, spec in themes_builtin.THEMES.items()
    ]
    found += [
        Theme(key, name, appearance_model.normalise(copy.deepcopy(block)), note, True, RETOUCH)
        for key, (name, note, block) in appearance_model.LOOKS.items()
    ]
    return found


# ------------------------------------------------------------------------------------------------ the user's themes


def _folder(root: Path | str) -> Path:
    return Path(root) / THEMES_DIR


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def _load(folder: Path) -> Theme | None:
    """One theme folder as a theme, None when it is not a good one (it is left alone, never deleted)."""
    try:
        if folder.is_symlink() or not folder.is_dir():
            return None
        path = folder / THEME_FILE
        if path.is_symlink() or path.stat().st_size > MAX_JSON_BYTES:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("id") != folder.name or not ID_PATTERN.fullmatch(folder.name):
        return None
    try:
        name = clean_name(data.get("nom"))
    except ThemeError:
        return None
    block = appearance_model.normalise(data.get("apparence") if isinstance(data.get("apparence"), dict) else {})
    if appearance_model.problems(block, name):
        return None
    pictures: dict[str, bytes] = {}
    theme = Theme(
        folder.name,
        name,
        block,
        str(data.get("description") or "")[:DESCRIPTION_MAX],
        False,
        str(data["portee"]) if data.get("portee") in SCOPES else FULL,
        str(data.get("cree") or ""),
    )
    for identifier in theme.picture_ids:
        try:
            file = folder / f"{identifier}{images.EXTENSION}"
            picture = file.read_bytes() if images.valid_id(identifier) and not file.is_symlink() else b""
        except OSError:
            picture = b""
        if picture and len(picture) <= images.MAX_STORED_BYTES and images.sniff(picture):
            pictures[identifier] = picture
    if len(pictures) != len(theme.picture_ids):  # the picture is gone: the theme stays, without its banner
        block.pop("banniere", None)
        return replace(theme, block=block)
    return replace(theme, pictures=pictures)


def user_themes(root: Path | str) -> list[Theme]:
    migrate_looks(root)
    folder = _folder(root)
    if not folder.is_dir():
        return []
    found = [theme for child in sorted(folder.iterdir()) if (theme := _load(child)) is not None]
    return sorted(found, key=lambda theme: (theme.created, theme.name.casefold()))


def all_themes(root: Path | str) -> list[Theme]:
    return [*builtin_themes(), *user_themes(root)]


def find(root: Path | str, key: str) -> Theme:
    """A theme by its id, or by its name (whatever the case)."""
    wanted = str(key or "").strip()
    if not wanted:
        raise ThemeError("Il manque le thème.")
    for themes in (builtin_themes(), None):  # the ones that ship first: they need no folder
        if themes is None:
            themes = user_themes(root)
        for theme in themes:
            if theme.id == wanted:
                return theme
        for theme in themes:
            if theme.name.casefold() == wanted.casefold():
                return theme
    raise ThemeError(f"Aucun thème « {wanted} » (themes.list les donne).", "not_found")


def _check_name(root: Path | str, name: str, *, own: str = "") -> str:
    name = clean_name(name)
    if any(theme.name.casefold() == name.casefold() and theme.id != own for theme in all_themes(root)):
        raise ThemeError(f"Un thème s’appelle déjà « {name} » : choisissez un autre nom.")
    return name


def _save(root: Path | str, theme: Theme) -> Theme:
    folder = _folder(root) / theme.id
    document = {
        "format": FORMAT,
        "id": theme.id,
        "nom": theme.name,
        "description": theme.description,
        "portee": theme.scope,
        "cree": theme.created,
        "apparence": theme.block,
    }
    for identifier, data in theme.pictures.items():
        _write(folder / f"{identifier}{images.EXTENSION}", data)
    _write(folder / THEME_FILE, json.dumps(document, ensure_ascii=False, indent=1).encode("utf-8"))
    return theme


def _prepare(block: Any, pictures: Callable[[str], bytes | None]) -> tuple[dict[str, Any], dict[str, bytes]]:
    """The style of `block` and the bytes of the picture it uses (copied into the theme: the source may go away)."""
    style = style_of(block)
    problems = appearance_model.problems(style, "thème")
    if problems:
        raise ThemeError(" ".join(problems))
    kept: dict[str, bytes] = {}
    banner = style.get("banniere")
    if isinstance(banner, dict) and isinstance(banner.get("image"), str):
        data = pictures(banner["image"])
        if data is None:
            raise ThemeError("L’image de la bannière est introuvable : choisissez-la de nouveau avant d’enregistrer.")
        kept[banner["image"]] = data
    return style, kept


def create(
    root: Path | str,
    name: str,
    block: Any,
    *,
    description: str = "",
    pictures: Callable[[str], bytes | None] = lambda _id: None,
    scope: str = FULL,
) -> Theme:
    """Keep the style of `block` as a new user theme. French `ThemeError`."""
    if sum(1 for _ in user_themes(root)) >= THEMES_MAX:
        raise ThemeError(f"Vous avez déjà {THEMES_MAX} thèmes : supprimez-en un d’abord.")
    name = _check_name(root, name)
    style, kept = _prepare(block, pictures)
    if not style:
        raise ThemeError("Ce CV suit le style de base : il n’y a aucun réglage à enregistrer dans un thème.")
    taken = {theme.id for theme in all_themes(root)}
    theme = Theme(
        new_id(name, taken),
        name,
        style,
        str(description or "").strip()[:DESCRIPTION_MAX],
        False,
        scope if scope in SCOPES else FULL,
        datetime.now().replace(microsecond=0).isoformat(),
        kept,
    )
    return _save(root, theme)


def _own(root: Path | str, key: str) -> Theme:
    theme = find(root, key)
    if theme.builtin:
        raise ThemeError(f"« {theme.name} » est un thème fourni : dupliquez-le pour en faire un thème à vous.")
    return theme


def update(
    root: Path | str,
    key: str,
    *,
    name: str | None = None,
    description: str | None = None,
    block: Any = None,
    pictures: Callable[[str], bytes | None] = lambda _id: None,
) -> Theme:
    """Change a theme of the user: its name, its description, its style (`block` replaces it). French `ThemeError`."""
    theme = _own(root, key)
    new_name = _check_name(root, name, own=theme.id) if name is not None else theme.name
    style, kept = (theme.block, theme.pictures) if block is None else _prepare(block, pictures)
    if block is not None and not style:
        raise ThemeError("Ce CV suit le style de base : il n’y a aucun réglage à enregistrer dans un thème.")
    new = replace(
        theme,
        name=new_name,
        description=theme.description if description is None else str(description).strip()[:DESCRIPTION_MAX],
        block=style,
        pictures=kept,
    )
    saved = _save(root, new)
    for stale in set(theme.pictures) - set(kept):
        (_folder(root) / theme.id / f"{stale}{images.EXTENSION}").unlink(missing_ok=True)
    return saved


def duplicate(
    root: Path | str, key: str, name: str, changes: Mapping[str, Any] | None = None, description: str | None = None
) -> Theme:
    """A new user theme that starts as a copy of any theme (built-in or not), with `changes` laid over its style.
    A retouch becomes a full theme only when it is given a whole style: it stays a retouch otherwise."""
    source = find(root, key)
    style = merged(source.block, changes or {})
    problems = appearance_model.problems(appearance_model.normalise(style), "thème")
    if problems:
        raise ThemeError(" ".join(problems))
    return create(
        root,
        name,
        style,
        description=source.description if description is None else description,
        pictures=lambda identifier: source.pictures.get(identifier),
        scope=source.scope,
    )


def rename(root: Path | str, key: str, name: str) -> Theme:
    return update(root, key, name=name)


def delete(root: Path | str, key: str) -> Theme:
    """Remove a theme of the user (the CVs that got it keep their copy). Its folder is only emptied of what is ours."""
    theme = _own(root, key)
    folder = _folder(root) / theme.id
    for child in folder.iterdir():
        if child.is_file() and (child.name == THEME_FILE or child.suffix in (images.EXTENSION, ".tmp")):
            child.unlink()
    try:
        folder.rmdir()
    except OSError:
        pass  # something that is not ours is in it: left alone
    settings = _settings(root)
    _save_settings(
        root,
        {
            "favoris": [item for item in settings["favoris"] if item != theme.id],
            "defaut": settings["defaut"] if settings["defaut"] != theme.id else "",
        },
    )
    return theme


# ------------------------------------------------------------------------------------------------ favourites, default


def _settings(root: Path | str) -> dict[str, Any]:
    saved = recovery.read_setting(Path(root), SETTING)
    saved = saved if isinstance(saved, dict) else {}
    favourites = saved.get("favoris")
    default = saved.get("defaut")
    return {
        "favoris": [item for item in favourites if isinstance(item, str)][:FAVOURITES_MAX]
        if isinstance(favourites, list)
        else [],
        "defaut": default if isinstance(default, str) else "",
    }


def _save_settings(root: Path | str, settings: Mapping[str, Any]) -> None:
    recovery.write_setting(Path(root), SETTING, {"favoris": list(settings["favoris"]), "defaut": settings["defaut"]})


def favourites(root: Path | str) -> list[str]:
    known = {theme.id for theme in all_themes(root)}
    return [item for item in _settings(root)["favoris"] if item in known]


def set_favourite(root: Path | str, key: str, on: bool) -> Theme:
    theme = find(root, key)
    settings = _settings(root)
    others = [item for item in settings["favoris"] if item != theme.id]
    settings["favoris"] = [*others, theme.id] if on else others
    _save_settings(root, settings)
    return theme


def default_id(root: Path | str) -> str:
    wanted = _settings(root)["defaut"]
    return wanted if wanted and any(theme.id == wanted for theme in all_themes(root)) else ""


def default_theme(root: Path | str) -> Theme | None:
    """The theme the user prefers (a new CV gets it), None when none was chosen or it is gone."""
    wanted = default_id(root)
    return find(root, wanted) if wanted else None


def set_default(root: Path | str, key: str | None) -> Theme | None:
    """Choose the preferred theme (None: no preference, a new CV is made as before)."""
    settings = _settings(root)
    theme = find(root, key) if key else None
    settings["defaut"] = theme.id if theme else ""
    _save_settings(root, settings)
    return theme


# ------------------------------------------------------------------------------------------------ the looks of before


def migrate_looks(root: Path | str) -> int:
    """Once: the looks saved before themes existed ({name: block} in the old setting) become user themes. The old
    setting stays untouched; a look that cannot be a theme (name taken, invalid) is left out. Returns how many."""
    root = Path(root)
    if not root.is_dir() or recovery.read_setting(root, MIGRATED):
        return 0
    legacy = recovery.look_templates(root)
    if not legacy:
        return 0
    recovery.write_setting(root, MIGRATED, True)  # first: a failure below never makes the same looks come back
    count = 0
    for name, block in legacy.items():
        try:
            create(root, name, block, description="Ancien modèle d’apparence, devenu un thème.")
            count += 1
        except (ThemeError, OSError):
            continue
    return count


# ------------------------------------------------------------------------------------------------ compact views


def summary(theme: Theme, root: Path | str | None = None) -> dict[str, Any]:
    """The short description of a theme (what a list shows)."""
    row: dict[str, Any] = {
        "id": theme.id,
        "name": theme.name,
        "builtin": theme.builtin,
        "scope": theme.scope,
        "description": theme.description,
    }
    if root is not None:
        row["favorite"] = theme.id in favourites(root)
        row["default"] = theme.id == default_id(root)
    return row
