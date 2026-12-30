"""Full export and import of the user's data, and the all-or-nothing replacement of the workspace files (no Qt).

A package is one ``.zip`` with a ``manifest.json`` (package format, application version, date, SHA-256 of every file)
and exactly the data files: ``profil.yaml``, ``bibliotheques/<code>.yaml``, ``cvs/<id>.yaml``, ``images/<id>.jpg``,
``styles/theme.css``. A package of the previous format (1: no libraries) is refused with an explanation. PDFs
(``output/``) and ``backups/`` are never in it. Importing is defensive: the zip is hostile until proven otherwise
(names, symbolic links, sizes, hashes, the model itself) and it is unpacked into a staging folder first; nothing of the
workspace is touched before the whole package is valid and the user confirmed (ADR 0009).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
import zlib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from . import images, model

PACKAGE_FORMAT = 2  # 2: bibliotheques/ (format 3 of the data); 1 was the single-profile package
MANIFEST = "manifest.json"
THEME = "styles/theme.css"
ENTRIES = (
    model.PROFILE_FILE,
    model.LIBRARIES_DIR,
    model.CVS_DIR,
    images.IMAGES_DIR,
    THEME,
)  # what an import or a restore replaces
BACKUPS = "backups"
MAX_ENTRIES = 1000
MAX_TOTAL = 200 * 1024 * 1024  # bytes once unpacked
MAX_ZIP = 250 * 1024 * 1024
LIMITS = {"yaml": 2 * 1024 * 1024, "css": 1024 * 1024, "image": images.MAX_STORED_BYTES, "manifest": 1024 * 1024}
_HEX = re.compile(r"[0-9a-f]{64}")


class PackageError(ValueError):
    """A package or a replacement that cannot be used; the message is French and names the problem."""


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def data_files(root: Path) -> list[str]:
    """The data files of a workspace as package names (POSIX, relative): only ordinary files named as the app names them."""
    root = Path(root)
    names = []
    candidates = [root / model.PROFILE_FILE, root / THEME]
    candidates += sorted((root / model.LIBRARIES_DIR).glob("*.yaml")) if (root / model.LIBRARIES_DIR).is_dir() else []
    candidates += sorted((root / model.CVS_DIR).glob("*.yaml")) if (root / model.CVS_DIR).is_dir() else []
    candidates += [root / images.IMAGES_DIR / f"{i}{images.EXTENSION}" for i in images.stored_ids(root)]
    for path in candidates:
        relative = path.relative_to(root).as_posix()
        ok = path.is_file() and not path.is_symlink()
        if ok and path.parent.name == model.CVS_DIR:
            ok = model.valid_cv_id(path.stem)
        elif ok and path.parent.name == model.LIBRARIES_DIR:
            ok = model.valid_library_code(path.stem)
        if ok:
            names.append(relative)
    return names


def copy_data(source: Path, destination: Path) -> int:
    """Copy the data files of `source` into `destination`, keeping the layout; returns how many."""
    names = data_files(source)
    for name in names:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / name, target)
        target.chmod(target.stat().st_mode | stat.S_IWRITE)  # a read-only original must not make its copy undeletable
    return len(names)


# ------------------------------------------------------------------------------------------------- export


def export_all(root: Path, folder: Path, app_version: str) -> Path:
    """Write every data file into ONE new zip in `folder` and return its path. Atomic (a temporary file, then a rename),
    and never over an existing file: the next free name is taken."""
    root, folder = Path(root), Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    names = data_files(root)
    if model.PROFILE_FILE not in names:
        raise PackageError("Il n’y a pas de profil à exporter.")
    payload = {name: (root / name).read_bytes() for name in names}
    manifest = {
        "format_version": PACKAGE_FORMAT,
        "app_version": app_version,
        "created": datetime.now().isoformat(timespec="seconds"),
        "files": {name: sha256(data) for name, data in payload.items()},
    }
    base = f"SeaV-donnees-{datetime.now():%Y%m%d-%H%M%S}"
    handle, temporary_name = tempfile.mkstemp(prefix=".export-", suffix=".tmp", dir=folder)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(handle, "wb") as stream, zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(MANIFEST, json.dumps(manifest, indent=2, ensure_ascii=False))
            for name, data in payload.items():
                archive.writestr(name, data)
        counter = 0
        while True:
            target = folder / (f"{base}.zip" if not counter else f"{base}_{counter}.zip")
            try:
                os.rename(temporary, target)  # refuses to replace a file on Windows
                return target
            except FileExistsError:
                counter += 1
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


# ------------------------------------------------------------------------------------------------- import


@dataclass
class PackageInfo:
    """What a valid package holds, and where it was unpacked (`staging`, to hand to `replace_workspace`)."""

    staging: Path
    created: str
    app_version: str
    cv_names: list[str]
    library_names: list[str]
    image_count: int
    file_count: int
    size: int
    source: Path = field(default_factory=Path)

    def summary(self) -> str:
        return (
            f"Créé le {self.created.replace('T', ' à ')} par la version {self.app_version}.\n"
            f"Bibliothèques : {', '.join(self.library_names)}.\n"
            f"CV : {', '.join(self.cv_names)}.\nImages : {self.image_count}. Fichiers : {self.file_count}."
        )

    def cleanup(self) -> None:
        shutil.rmtree(self.staging, ignore_errors=True)


def _kind(name: str) -> str | None:
    """The limit class of an expected file name, None for a name that must not be in a package."""
    path = PurePosixPath(name)
    if name == model.PROFILE_FILE:
        return "yaml"
    if name == THEME:
        return "css"
    if len(path.parts) == 2 and path.parts[0] == model.CVS_DIR and path.suffix == ".yaml":
        return "yaml" if model.valid_cv_id(path.stem) else None
    if len(path.parts) == 2 and path.parts[0] == model.LIBRARIES_DIR and path.suffix == ".yaml":
        return "yaml" if model.valid_library_code(path.stem) else None
    if len(path.parts) == 2 and path.parts[0] == images.IMAGES_DIR and path.suffix == images.EXTENSION:
        return "image" if images.valid_id(path.stem) else None
    return None


def _unsafe_name(name: str) -> bool:
    """A name that could leave the folder: absolute, drive letter, backslash, `..`, empty or `.` part, control character."""
    parts = name.split("/")
    return (
        not name
        or name.startswith("/")
        or "\\" in name
        or re.match(r"[A-Za-z]:", name) is not None
        or any(part in ("", ".", "..") for part in parts)
        or any(ord(char) < 32 for char in name)
    )


def _read_limited(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    with archive.open(info) as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise PackageError(f"« {info.filename} » est plus gros que ce qu’il annonce : l’archive est refusée.")
    return data


def inspect_package(zip_path: Path, root: Path) -> PackageInfo:
    """Check the zip from end to end and unpack it into a staging folder inside `root`; raises PackageError (French)
    and leaves nothing behind when anything is wrong. The workspace is never modified."""
    zip_path = Path(zip_path)
    try:
        size = zip_path.stat().st_size
    except OSError as error:
        raise PackageError(f"Impossible de lire ce fichier : {error}") from error
    if size > MAX_ZIP:
        raise PackageError("Cette archive est trop volumineuse pour être des données de SeaV.")
    staging = Path(tempfile.mkdtemp(prefix=".import-", dir=root))
    try:
        return _unpack(zip_path, staging)
    except zipfile.BadZipFile:
        shutil.rmtree(staging, ignore_errors=True)
        raise PackageError("Ce fichier n’est pas une archive .zip valide (ou elle est abîmée).") from None
    except (OSError, NotImplementedError, RuntimeError, zlib.error) as error:
        shutil.rmtree(staging, ignore_errors=True)
        raise PackageError(f"Cette archive est illisible : {error}") from error
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _unpack(zip_path: Path, staging: Path) -> PackageInfo:
    with zipfile.ZipFile(zip_path) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ENTRIES:
            raise PackageError("Cette archive contient trop de fichiers pour être des données de SeaV.")
        files: dict[str, zipfile.ZipInfo] = {}
        total = 0
        for entry in entries:
            name = entry.filename
            if _unsafe_name(name.removesuffix("/")):
                raise PackageError(f"L’archive contient un chemin dangereux : « {name} ». Import refusé.")
            if (entry.external_attr >> 16) & 0o170000 == stat.S_IFLNK:
                raise PackageError(f"L’archive contient un lien symbolique (« {name} »). Import refusé.")
            if entry.is_dir():
                continue
            if entry.flag_bits & 0x1:
                raise PackageError("L’archive est protégée par un mot de passe : elle ne vient pas de SeaV.")
            if name in files:
                raise PackageError(f"« {name} » apparaît deux fois dans l’archive. Import refusé.")
            kind = "manifest" if name == MANIFEST else _kind(name)
            if kind is None:
                raise PackageError(f"L’archive contient un fichier inattendu : « {name} ». Import refusé.")
            if entry.file_size > LIMITS[kind]:
                raise PackageError(f"« {name} » est beaucoup trop gros ({entry.file_size // 1024} Ko). Import refusé.")
            total += entry.file_size
            if total > MAX_TOTAL:
                raise PackageError("L’archive est trop volumineuse une fois dépaquetée. Import refusé.")
            files[name] = entry
        if MANIFEST not in files:
            raise PackageError(
                "Ce fichier n’est pas un export de SeaV : « manifest.json » est absent. "
                "(Les anciens dossiers de la version 1 ne s’importent pas : ouvrez-les directement dans le logiciel.)"
            )
        manifest = _check_manifest(_read_limited(archive, files[MANIFEST], LIMITS["manifest"]))
        listed = manifest["files"]
        content = set(files) - {MANIFEST}
        if content != set(listed):
            extra, missing = sorted(content - set(listed)), sorted(set(listed) - content)
            what = f"« {extra[0]} » n’est pas déclaré" if extra else f"« {missing[0]} » est déclaré mais absent"
            raise PackageError(f"Le contenu de l’archive ne correspond pas à son manifeste : {what}.")
        if model.PROFILE_FILE not in content:
            raise PackageError("L’archive ne contient pas de profil (profil.yaml).")
        if not any(name.startswith(model.LIBRARIES_DIR + "/") for name in content):
            raise PackageError("L’archive ne contient aucune bibliothèque (bibliotheques/<langue>.yaml).")
        for name in sorted(content):
            data = _read_limited(archive, files[name], LIMITS[_kind(name) or "yaml"])
            if sha256(data) != listed[name]:
                raise PackageError(f"« {name} » est abîmé : son empreinte ne correspond pas au manifeste.")
            if name.startswith(images.IMAGES_DIR + "/") and images.sniff(data) is None:
                raise PackageError(f"« {name} » n’est pas une image PNG, JPEG ou WebP.")
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    (staging / images.IMAGES_DIR).mkdir(exist_ok=True)
    (staging / model.CVS_DIR).mkdir(exist_ok=True)
    (staging / model.LIBRARIES_DIR).mkdir(exist_ok=True)
    workspace = _validated(staging)
    cvs = workspace.cvs
    return PackageInfo(
        staging=staging,
        created=str(manifest["created"]),
        app_version=str(manifest["app_version"]),
        cv_names=[str(cv["nom"]).strip() or cv_id for cv_id, cv in cvs.items()],
        library_names=[
            f"{entry.get('libelle') or entry.get('code')} ({entry.get('code')})"
            for entry in model.registry(workspace.common)
        ],
        image_count=len(images.stored_ids(staging)),
        file_count=len(content),
        size=total,
        source=zip_path,
    )


def _validated(folder: Path) -> model.Workspace:
    """The workspace of a staged folder (common data, every library, every CV), validated, with every picture it uses
    present. Raises PackageError."""
    try:
        workspace = model.load_workspace(folder)
    except model.ModelError as error:
        raise PackageError(f"Le contenu n’est pas utilisable : {error}") from error
    if not workspace.cvs:
        raise PackageError("Le contenu ne contient aucun CV : au moins un est nécessaire.")
    missing = sorted(images.references(workspace.common, workspace.cvs) - set(images.stored_ids(folder)))
    if missing:
        raise PackageError(f"L’image « {missing[0]} » utilisée par vos CV n’est pas dans l’archive.")
    return workspace


def validate_staging(folder: Path) -> model.Workspace:
    """`_validated` for the callers that build a staged workspace themselves (the restore of a backup)."""
    return _validated(folder)


def _check_manifest(data: bytes) -> dict[str, Any]:
    try:
        manifest = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise PackageError("Le manifeste (manifest.json) est illisible : l’archive est refusée.") from None
    if not isinstance(manifest, dict):
        raise PackageError("Le manifeste (manifest.json) est invalide.")
    version = manifest.get("format_version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise PackageError("Le manifeste n’indique pas le format de l’archive.")
    if version > PACKAGE_FORMAT:
        raise PackageError(
            f"Cette archive vient d’une version plus récente de SeaV (format {version} ; cette version comprend "
            f"le format {PACKAGE_FORMAT}). Mettez l’application à jour : rien n’a été modifié."
        )
    listed = manifest.get("files")
    if version < 1 or not isinstance(listed, dict):
        raise PackageError("Le manifeste est invalide (format ou liste de fichiers).")
    if version < PACKAGE_FORMAT:
        raise PackageError(
            "Cette archive a été exportée par une version précédente de SeaV : le profil y est un seul fichier, sans "
            "bibliothèques par langue, et il ne peut pas être importé tel quel (la langue de vos textes ne se devine pas). "
            "Rien n’a été modifié. Pour la récupérer, ouvrez-la avec la version précédente de SeaV, ou dézippez-la "
            "dans un dossier vide utilisé comme dossier de travail : il sera converti au lancement, après la question "
            "sur la langue."
        )
    for name, digest in listed.items():
        if not isinstance(digest, str) or not _HEX.fullmatch(digest):
            raise PackageError(f"Le manifeste donne une empreinte invalide pour « {name} ».")
    for key in ("created", "app_version"):
        if not isinstance(manifest.get(key), str):
            raise PackageError(f"Le manifeste est incomplet (« {key} » manque).")
    return manifest


# ------------------------------------------------------------------------------------ replacing the workspace


def backup_current(root: Path, prefix: str) -> Path:
    """A full copy of the data files in `backups/<prefix>-<stamp>/`, checked byte for byte before anything else happens."""
    root = Path(root)
    backup = root / BACKUPS / f"{prefix}-{stamp()}"
    copy_data(root, backup)
    backup.mkdir(parents=True, exist_ok=True)
    for name in data_files(root):
        if (backup / name).read_bytes() != (root / name).read_bytes():
            raise PackageError("La copie de sécurité de vos fichiers n’est pas identique : rien n’a été remplacé.")
    return backup


def replace_workspace(root: Path, staging: Path, prefix: str) -> Path:
    """Back up the current data (`backups/<prefix>-<stamp>/`), then put the staged `profil.yaml`, `bibliotheques/`, `cvs/`, `images/` and
    `styles/theme.css` in their place, all or nothing: a failure part-way puts every moved entry back. Returns the backup
    folder. The caller validated `staging` (and it is consumed). Never touches `output/` or `backups/`."""
    root, staging = Path(root), Path(staging)
    backup = backup_current(root, prefix)
    old = root / f".remplace-{stamp()}"
    moved: list[list[Any]] = []  # [entry, had an old one, new one is in place]
    try:
        for entry in ENTRIES:
            current, new = root / entry, staging / entry
            had_old = current.exists()
            if had_old:
                (old / entry).parent.mkdir(parents=True, exist_ok=True)
                os.replace(current, old / entry)
            moved.append([entry, had_old, False])
            if new.exists():
                current.parent.mkdir(parents=True, exist_ok=True)
                os.replace(new, current)
                moved[-1][2] = True
    except BaseException:
        rolled_back = True
        for entry, had_old, placed in reversed(moved):
            current = root / entry
            try:
                if placed and current.exists():
                    (staging / entry).parent.mkdir(parents=True, exist_ok=True)
                    os.replace(current, staging / entry)
                if had_old:
                    os.replace(old / entry, current)
            except OSError:
                rolled_back = False  # the backup made above holds the previous files; `old` is kept too
        if rolled_back:
            shutil.rmtree(old, ignore_errors=True)
        raise
    shutil.rmtree(old, ignore_errors=True)
    shutil.rmtree(staging, ignore_errors=True)
    return backup
