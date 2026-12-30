"""The ``.seavtheme`` file: one theme in a portable archive, written and read with the same care as a stranger's file (ADR 0024).

A ZIP with exactly these entries and no others::

    manifest.json        {"format": "seav-theme", "version": 1, "id", "nom", "description", "cree", "application", "images"}
    theme.json           {"portee": "complet" | "retouche", "apparence": {...}}
    assets/img-xxxxxxxx.jpg   the decorative picture(s) the style uses, as plain JPEG
    thumbnail.png        the miniature of the gallery (SeaV draws its own again when it imports)

A theme file is *data*: it holds settings and pictures, never a style sheet, a script, a font, a link or a path. Reading
it refuses anything else (a name outside this list, a folder, a link, an encrypted or oversized entry, a zip that
inflates too far, a picture that is not one), keeps from ``apparence`` only the keys this version knows and checks the
result with the same rules as any CV's look; nothing in it can reach the printed page except as a validated colour,
number or choice. A file written by a newer format is refused with a message that says so.
"""

from __future__ import annotations

import json
import re
import stat
import zipfile
from pathlib import Path
from typing import Any

from . import __version__, appearance_model, images, themes

EXTENSION = ".seavtheme"
FORMAT_NAME = "seav-theme"
VERSION = 1
MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_ENTRIES = 8
MAX_TOTAL = 14 * 1024 * 1024  # what the entries may weigh once unpacked
LIMITS = {"manifest.json": 64 * 1024, "theme.json": themes.MAX_JSON_BYTES, "thumbnail.png": 512 * 1024}
ASSET = re.compile(r"assets/(img-[0-9a-f]{8})\.jpg")
FIXED_TIME = (2026, 1, 1, 0, 0, 0)  # the same theme always gives the same bytes


class PackageError(ValueError):
    """A theme file that cannot be written or read; the message is French."""


def write(theme: themes.Theme, destination: Path | str, thumbnail: bytes | None = None) -> Path:
    """Write `theme` as a ``.seavtheme`` file at `destination` (the extension is added when missing)."""
    path = Path(destination)
    if path.suffix.casefold() != EXTENSION:
        path = path.with_name(path.name + EXTENSION)
    if path.is_symlink():
        raise PackageError("Ce fichier est un lien : choisissez un nom de fichier ordinaire.")
    manifest = {
        "format": FORMAT_NAME,
        "version": VERSION,
        "id": theme.id,
        "nom": theme.name,
        "description": theme.description,
        "cree": theme.created,
        "application": f"SeaV {__version__}",
        "images": sorted(theme.pictures),
    }
    body = {"portee": theme.scope, "apparence": theme.block}
    temporary = path.with_name(path.name + ".tmp")
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:

            def add(name: str, data: bytes) -> None:
                info = zipfile.ZipInfo(name, FIXED_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                archive.writestr(info, data)

            add("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"))
            add("theme.json", json.dumps(body, ensure_ascii=False, indent=1).encode("utf-8"))
            for identifier in sorted(theme.pictures):
                add(f"assets/{identifier}{images.EXTENSION}", theme.pictures[identifier])
            if thumbnail:
                add("thumbnail.png", thumbnail)
        temporary.replace(path)
    except OSError as error:
        temporary.unlink(missing_ok=True)
        raise PackageError(f"Le fichier ne peut pas être écrit ici : {error.strerror or error}.") from error
    return path


def _entries(archive: zipfile.ZipFile) -> dict[str, bytes]:
    """The bytes of every entry, after the checks that need no decoding (names, kinds, sizes)."""
    infos = archive.infolist()
    if len(infos) > MAX_ENTRIES:
        raise PackageError("Ce fichier contient trop d’éléments pour être un thème SeaV.")
    found: dict[str, bytes] = {}
    total = 0
    for info in infos:
        name = info.filename
        limit = LIMITS.get(name) or (images.MAX_STORED_BYTES if ASSET.fullmatch(name) else 0)
        if not limit:
            raise PackageError(f"Ce fichier contient « {name[:40]} », qui n’a pas sa place dans un thème : refusé.")
        if name in found:
            raise PackageError("Ce fichier contient deux fois le même élément : refusé.")
        if info.flag_bits & 0x1:
            raise PackageError("Ce fichier est chiffré : un thème SeaV ne l’est jamais.")
        if stat.S_ISLNK(info.external_attr >> 16) or info.is_dir():
            raise PackageError("Ce fichier contient un lien ou un dossier : refusé.")
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or info.file_size > limit:
            raise PackageError(f"L’élément « {name} » est trop gros ou mal compressé : refusé.")
        with archive.open(info) as stream:
            data = stream.read(limit + 1)  # never more than the limit, whatever the header says
        if len(data) > limit:
            raise PackageError(f"L’élément « {name} » est plus gros que ce qu’il annonce : refusé.")
        total += len(data)
        if total > MAX_TOTAL:
            raise PackageError("Ce fichier, une fois ouvert, est beaucoup trop gros pour un thème : refusé.")
        found[name] = data
    return found


def _json(data: bytes, what: str) -> dict[str, Any]:
    def refuse(constant: str) -> Any:
        raise ValueError(constant)

    try:
        value = json.loads(data.decode("utf-8"), parse_constant=refuse)
    except (UnicodeDecodeError, ValueError):
        raise PackageError(f"Le fichier « {what} » du thème est abîmé.") from None
    if not isinstance(value, dict):
        raise PackageError(f"Le fichier « {what} » du thème n’a pas le bon format.")
    return value


def read(path: Path | str) -> themes.Theme:
    """The theme in a ``.seavtheme`` file, checked: its id is only a suggestion (the library gives its own).
    Raises PackageError (French) for anything that is not a good theme file."""
    from . import theme_media  # Qt images: only a theme with a picture needs them, and only here

    source = Path(path)
    try:
        if source.is_symlink() or not source.is_file():
            raise PackageError("Ce fichier est introuvable ou n’est pas un fichier ordinaire.")
        if source.stat().st_size > MAX_FILE_BYTES:
            raise PackageError("Ce fichier est trop gros pour être un thème SeaV.")
        with zipfile.ZipFile(source) as archive:
            entries = _entries(archive)
    except (zipfile.BadZipFile, OSError, NotImplementedError, RuntimeError):
        raise PackageError("Ce fichier n’est pas un thème SeaV lisible (archive abîmée).") from None
    if "manifest.json" not in entries or "theme.json" not in entries:
        raise PackageError("Ce fichier n’est pas un thème SeaV : il manque son descriptif.")
    manifest, body = _json(entries["manifest.json"], "manifest"), _json(entries["theme.json"], "theme")
    if manifest.get("format") != FORMAT_NAME:
        raise PackageError("Ce fichier n’est pas un thème SeaV.")
    version = manifest.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise PackageError("La version de ce thème est illisible.")
    if version > VERSION:
        raise PackageError(
            "Ce thème a été fait par une version plus récente de SeaV : mettez SeaV à jour pour l’ouvrir."
        )
    try:
        name = themes.clean_name(manifest.get("nom"))
    except themes.ThemeError as error:
        raise PackageError(str(error)) from None
    block = themes.sanitised(body.get("apparence"))
    found = appearance_model.problems(block, "thème")
    if found:
        raise PackageError("Ce thème contient des réglages impossibles : " + " ".join(found))
    wanted = themes.Theme("", name, block).picture_ids
    stored = {ASSET.fullmatch(entry).group(1): data for entry, data in entries.items() if ASSET.fullmatch(entry)}  # type: ignore[union-attr]
    if set(stored) != set(wanted):
        raise PackageError("Les images du thème ne sont pas celles que son style annonce : refusé.")
    thumbnail = entries.get("thumbnail.png")
    if thumbnail is not None and not thumbnail.startswith(images.FORMATS["png"]):
        raise PackageError("La miniature de ce thème n’est pas une image PNG : refusé.")
    pictures: dict[str, bytes] = {}
    for identifier, data in stored.items():
        try:
            pictures[identifier] = theme_media.reencode(data)
        except images.ImageError as error:
            raise PackageError(f"L’image du thème est refusée : {error}") from None
    scope = body.get("portee")
    return themes.Theme(
        "",
        name,
        block,
        str(manifest.get("description") or "")[: themes.DESCRIPTION_MAX],
        False,
        scope if scope in themes.SCOPES else themes.FULL,
        "",
        pictures,
    )


def import_theme(root: Path | str, path: Path | str, name: str | None = None) -> themes.Theme:
    """Read a theme file and keep it in the library under a new id (`name` or the name in the file; a name that is
    taken is refused: the caller picks another). French `PackageError` or `ThemeError`."""
    theme = read(path)
    return themes.create(
        root,
        name or theme.name,
        theme.block,
        description=theme.description,
        pictures=lambda identifier: theme.pictures.get(identifier),
        scope=theme.scope,
    )
