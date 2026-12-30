"""The backups of the workspace: list them, say what is in one, restore one (no Qt).

Every save, migration, import and restore leaves a folder in ``backups/``. Restoring puts the content of one back, after a
copy of the CURRENT data in a new backup of its own; a backup is never deleted by anything but the user's explicit
"Supprimer les sauvegardes de plus de N jours" (ADR 0009). A folder that is odd or partial is listed and explained, never a
reason to fail.
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from . import data_package as package
from . import images, model

KIND_SAVE, KIND_MIGRATION, KIND_IMPORT = "enregistrement", "migration", "import"
KIND_DELETED, KIND_IMAGES, KIND_RESTORE, KIND_OTHER = "CV supprimé", "images", "avant restauration", "autre"
KIND_CLEANUP = "avant nettoyage"  # E1 (ADR 0012): the saved state before the removal of example data
KIND_LIBRARY_IMPORT = "avant import de bibliothèque"  # E3 (ADR 0014): before a library is replaced by a file
PREFIXES = {
    "migration-v1-": KIND_MIGRATION,
    "migration-v2-": KIND_MIGRATION,
    "import-": KIND_IMPORT,
    "avant-restauration-": KIND_RESTORE,
    "avant-nettoyage-": KIND_CLEANUP,
    "avant-import-de-bibliotheque-": KIND_LIBRARY_IMPORT,
}


@dataclass
class Backup:
    name: str
    path: Path
    when: datetime
    kind: str
    size: int
    cv_names: list[str]
    image_count: int
    restorable: bool
    note: str  # why it cannot be restored (empty when it can)

    def label(self) -> str:
        return f"{self.when:%d/%m/%Y %H:%M:%S} — {self.kind}"


def _when(name: str, path: Path) -> datetime:
    for prefix in PREFIXES:
        name = name.removeprefix(prefix)
    try:
        return datetime.strptime(name[:15], "%Y%m%d-%H%M%S")
    except ValueError:
        try:
            return datetime.fromtimestamp(path.stat().st_mtime)
        except OSError:
            return datetime.fromtimestamp(0)


def folder_size(path: Path) -> int:
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file() and not item.is_symlink():
                total += item.stat().st_size
        except OSError:
            continue
    return total


def _cv_name(path: Path) -> str:
    try:
        document = yaml.safe_load(path.read_bytes())
        name = str(document.get("nom", "")).strip() if isinstance(document, dict) else ""
    except (OSError, yaml.YAMLError):
        name = ""
    return name or path.stem


def _profile_format(path: Path) -> int | None:
    """The `format_version` written in the `profil.yaml` of a backup (None when it cannot be told)."""
    try:
        document = yaml.safe_load((path / model.PROFILE_FILE).read_bytes())
    except (OSError, yaml.YAMLError):
        return None
    version = document.get("format_version") if isinstance(document, dict) else None
    return version if isinstance(version, int) and not isinstance(version, bool) else None


def describe(root: Path, path: Path, current_cvs: set[str]) -> Backup:
    """One entry of `backups/`, tolerant of whatever the folder contains."""
    name = path.name
    kind = next((value for prefix, value in PREFIXES.items() if name.startswith(prefix)), "")
    cv_files = sorted(path.joinpath(model.CVS_DIR).glob("*.yaml")) if path.joinpath(model.CVS_DIR).is_dir() else []
    picture_ids = images.stored_ids(path)
    has_profile = (path / model.PROFILE_FILE).is_file()
    if not kind:
        stem = name[:15]
        if not (len(stem) == 15 and stem[8] == "-" and stem[:8].isdigit() and stem[9:].isdigit()):
            kind = KIND_OTHER
        elif any(item.stem not in current_cvs for item in cv_files):
            kind = KIND_DELETED
        elif picture_ids:
            kind = KIND_IMAGES
        else:
            kind = KIND_SAVE
    version = _profile_format(path) if has_profile else None
    if version is not None and version < model.FORMAT_VERSION:
        restorable, note = (
            False,
            (
                f"Ancien format (version {version}) : cette version ne sait pas le restaurer, car le profil n’y est pas "
                "rangé par langue. Les fichiers sont intacts dans ce dossier : la version précédente de SeaV peut les "
                "rouvrir (copiez-les dans son dossier de travail)."
            ),
        )
    elif version is not None and version > model.FORMAT_VERSION:
        restorable, note = False, f"Format plus récent (version {version}) : mettez l’application à jour."
    elif has_profile and cv_files:
        restorable, note = True, ""
    elif picture_ids and not has_profile:
        restorable, note = True, ""  # pictures only: they are added back, nothing else changes
    elif (path / "data").exists() or (path / "versions").exists():
        restorable, note = False, "Ancien format (version 1) : ouvrez le dossier pour récupérer vos fichiers à la main."
    elif not any(path.iterdir()):
        restorable, note = False, "Cette sauvegarde est vide."
    else:
        restorable, note = False, "Cette sauvegarde est incomplète (il manque le profil ou les CV)."
    return Backup(
        name, path, _when(name, path), kind, folder_size(path), [_cv_name(c) for c in cv_files], len(picture_ids),
        restorable, note,
    )  # fmt: skip


def list_backups(root: Path) -> list[Backup]:
    """Every folder of `backups/`, newest first (files that are not folders are ignored)."""
    folder = Path(root) / package.BACKUPS
    if not folder.is_dir():
        return []
    try:
        current = set(model.cv_ids(root))
    except model.ModelError:
        current = set()
    found = []
    for path in folder.iterdir():
        try:
            if path.is_dir() and not path.is_symlink():
                found.append(describe(root, path, current))
        except OSError:
            continue
    return sorted(found, key=lambda entry: entry.when, reverse=True)


def usage(root: Path) -> int:
    folder = Path(root) / package.BACKUPS
    return folder_size(folder) if folder.is_dir() else 0


def format_size(size: int) -> str:
    return f"{size / 1024:.0f} Ko" if size < 1024 * 1024 else f"{size / 1024 / 1024:.1f} Mo"


def restore(root: Path, backup: Backup) -> Path:
    """Put `backup` back as the workspace; returns the new backup of the state it replaced. Raises PackageError (French).

    The CVs and profile of the workspace become those of the backup (a CV made since then is in the safety copy); the
    pictures are added to those already there, never removed. Nothing changes unless the result is a valid model.
    """
    root = Path(root)
    if not backup.restorable:
        raise package.PackageError(backup.note or "Cette sauvegarde ne peut pas être restaurée.")
    staging = Path(tempfile.mkdtemp(prefix=".restore-", dir=root))
    try:
        package.copy_data(root, staging)  # the current data first ...
        if (backup.path / model.PROFILE_FILE).is_file():
            for entry in (model.PROFILE_FILE, model.LIBRARIES_DIR, model.CVS_DIR):  # ... then the backup's own over it
                target = staging / entry
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink(missing_ok=True)
        package.copy_data(backup.path, staging)
        package.validate_staging(staging)  # a backup with only pictures leaves the current model, which must be whole
        return package.replace_workspace(root, staging, "avant-restauration")
    except OSError as error:
        raise package.PackageError(
            f"La restauration a échoué : {error}. Vos fichiers n’ont pas été modifiés."
        ) from error
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def purge_candidates(root: Path, days: int, now: datetime | None = None) -> list[Backup]:
    """The backups older than `days` days, except those of a migration (the only copy of the folder before it)."""
    limit = (now or datetime.now()) - timedelta(days=days)
    return [entry for entry in list_backups(root) if entry.when < limit and entry.kind != KIND_MIGRATION]


def purge(entries: list[Backup]) -> int:
    """Delete exactly these backups; returns how many went."""
    removed = 0
    for entry in entries:
        shutil.rmtree(entry.path, ignore_errors=True)
        removed += not entry.path.exists()
    return removed
