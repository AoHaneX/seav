"""Where the user's CV files live, and the read-only resources shipped with the application.

The workspace holds everything the user edits (profil.yaml, bibliotheques/, cvs/, styles/theme.css) and everything the
application writes (backups/, output/). Templates, print stylesheets, fonts and the starter files (`blank/` for a
new workspace, `demo/` for the demonstration only) are
resources of the package and are never written to.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import migration, model

PACKAGE = Path(__file__).resolve().parent
TEMPLATES = PACKAGE / "templates"
STYLES = PACKAGE / "styles"
BLANK = PACKAGE / "blank"  # a really empty profile and one empty CV: the starter of a new workspace
DEMO = PACKAGE / "demo"  # fictional example data: the demonstration mode, tests and tools only, never a real workspace
FONT = PACKAGE / "assets" / "fonts" / "chakra-petch-bold.ttf"
HOME_VARIABLE = "SEAV_HOME"
LEGACY_HOME_VARIABLE = "ATELIER_CV_HOME"  # the variable of the first versions (Atelier CV): still honoured
FOLDER_NAME = "SeaV"
LEGACY_FOLDER_NAME = "Atelier CV"  # the folder of the first versions: copied once to FOLDER_NAME, never moved
ADOPTION_NOTE = "migration-atelier-cv.txt"
last_migration: migration.MigrationReport | None = None  # set by ensure_workspace when it converted a v1 workspace
last_adoption: Adoption | None = None  # set by adopt_legacy_folder when it copied the folder of Atelier CV


def documents_folder() -> Path:
    """The Documents folder as Windows shows it (it may be redirected, for instance to OneDrive)."""
    from PySide6.QtCore import QStandardPaths

    known = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    return Path(known) if known else Path.home() / "Documents"


def home_override() -> str | None:
    """The folder a variable asks for (tests, portable use), whichever name it has."""
    return os.environ.get(HOME_VARIABLE) or os.environ.get(LEGACY_HOME_VARIABLE) or None


def default_root() -> Path:
    """`SEAV_HOME` (or the older `ATELIER_CV_HOME`) when set, otherwise Documents\\SeaV."""
    override = home_override()
    if override:
        return Path(override).expanduser().resolve()
    return documents_folder() / FOLDER_NAME


@dataclass(frozen=True)
class Adoption:
    source: Path
    target: Path
    files: int

    @property
    def message(self) -> str:
        return (
            f"Vos données d’Atelier CV ont été copiées dans {self.target} ({self.files} fichiers vérifiés). "
            f"L’ancien dossier {self.source} est intact : vous pourrez le supprimer quand vous le voudrez."
        )


def _has_data(folder: Path) -> bool:
    return any((folder / name).exists() for name in (model.PROFILE_FILE, model.CVS_DIR, "data", "versions"))


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def adopt_legacy_folder(target: Path, source: Path | None = None) -> Adoption | None:
    """Copy the workspace of Atelier CV (Documents\\Atelier CV) to `target`, once, verified file by file, never moved.

    Nothing happens when a variable chose the folder, when there is nothing to copy, or when `target` already holds
    data. The copy is made beside `target`, compared byte for byte, then renamed into place: an interrupted copy
    leaves no half-filled workspace (and the old folder is never touched). Raises OSError when the copy fails.
    """
    global last_adoption
    if home_override():
        return None
    source = source if source is not None else documents_folder() / LEGACY_FOLDER_NAME
    if not source.is_dir() or not _has_data(source) or (target.exists() and _has_data(target)):
        return None
    staging = target.with_name(target.name + ".copie-en-cours")
    if staging.exists():
        shutil.rmtree(staging)
    skipped = {".atelier-cv.lock", ".atelier-cv-demo", ".seav.lock"}
    copied = 0
    try:
        for path in sorted(source.rglob("*")):
            relative = path.relative_to(source)
            if path.name in skipped or path.name.endswith(".tmp") or path.is_symlink():
                continue
            destination = staging / relative
            if path.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
            if destination.stat().st_size != path.stat().st_size or _digest(destination) != _digest(path):
                raise OSError(f"La copie de {relative} ne correspond pas à l’original.")
            copied += 1
        staging.mkdir(exist_ok=True)
        (staging / ADOPTION_NOTE).write_text(
            f"Copie des données d’Atelier CV faite par SeaV.\nOriginal : {source}\nFichiers : {copied}\n"
            "L’original n’a pas été modifié.\n",
            encoding="utf-8",
        )
        if target.exists():
            target.rmdir()  # an empty folder (data was checked above): the copy takes its place
        staging.rename(target)
    except OSError:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    last_adoption = Adoption(source, target, copied)
    return last_adoption


def ensure_workspace(root: Path, seed: Path = BLANK, library_code: str | None = None) -> Path:
    """Create the workspace, convert an older one (see migration.py), and copy the files of `seed` that are missing.

    A workspace of the v1 or v2 format is converted to the current one; the language of its texts (`library_code`) is
    never guessed: without it `migration.NeedsLanguageError` is raised and nothing is changed (`__main__` asks the
    user first, headless callers pass the code).

    `seed` is `BLANK` (an empty profile, one empty CV) unless the caller is the demonstration or a test. The seed profile and CVs are seeded only into a workspace that has neither `profil.yaml` nor `cvs/`: a CV
    the user deleted must not come back. A failed migration raises MigrationError and seeds nothing. Never
    overwrites a file.
    """
    global last_migration
    root.mkdir(parents=True, exist_ok=True)
    report = migration.migrate_if_needed(root, library_code)
    if isinstance(report, migration.NeedsLanguage):
        raise migration.NeedsLanguageError(
            "Vos données sont dans un ancien format : il faut d’abord dire dans quelle langue est rédigé votre profil."
        )
    if report is not None:
        last_migration = report
    fresh = not (root / model.PROFILE_FILE).exists() and not (root / model.CVS_DIR).exists()
    keep = (model.PROFILE_FILE, model.CVS_DIR, model.LIBRARIES_DIR)
    for source in seed.rglob("*"):
        relative = source.relative_to(seed)
        if source.is_file() and (fresh or relative.parts[0] not in keep):
            target = root / relative
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
    for folder in ("backups", "output"):
        (root / folder).mkdir(exist_ok=True)
    return root


def convert_if_needed(root: Path, ask_language: Callable[[], str | None]) -> bool:
    """Convert an older workspace before any window opens; False when the user cancelled (nothing was changed).

    When the conversion needs the language of the existing texts, `ask_language()` is called (the dialog of
    `__main__`, a fixed answer in tests): it returns a code, or None to cancel. The report is kept in `last_migration`.
    Raises `migration.MigrationError` / `model.ModelError` (French) when the workspace cannot be converted or read.
    """
    global last_migration
    root.mkdir(parents=True, exist_ok=True)
    result = migration.migrate_if_needed(root)
    if isinstance(result, migration.NeedsLanguage):
        code = ask_language()
        if code is None:
            return False
        result = migration.migrate_if_needed(root, code)
    if isinstance(result, migration.MigrationReport):
        last_migration = result
    return True


def thumbnails_folder(root: Path) -> Path:
    """Where the thumbnails of the CVs are kept: a cache, so never inside the workspace (nothing there is backed up,
    exported or synchronised). Beside the workspace when `SEAV_HOME` is set (tests, portable use), otherwise in the
    application data folder of the user, one folder per workspace."""
    root = Path(root)
    if home_override():
        return root.with_name(root.name + "-miniatures")
    base = os.environ.get("LOCALAPPDATA")
    name = hashlib.sha1(str(root.resolve()).lower().encode("utf-8"), usedforsecurity=False).hexdigest()[:10]
    return (Path(base) if base else Path.home() / ".local" / "share") / FOLDER_NAME / "miniatures" / name


DEMO_MARKER = ".seav-demo"  # only a folder that carries it is ever emptied by `prepare_demo`


def demo_root() -> Path:
    """The throw-away workspace of the demonstration mode: beside `SEAV_HOME` when it is set (tests, portable use),
    otherwise in the application data folder of the user (never inside Documents\\SeaV)."""
    if home_override():
        home = default_root()
        return home.with_name(home.name + "-demo")
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / FOLDER_NAME / "demo"


def is_demo(root: Path) -> bool:
    return (Path(root) / DEMO_MARKER).is_file()


def prepare_demo(real_root: Path) -> Path:
    """Empty and re-seed the demonstration workspace (fictional `DEMO` data); returns its folder. The folder is only
    ever deleted when it carries the demo marker, and never when it is, contains or is inside the real workspace."""
    demo, real = demo_root().resolve(), Path(real_root).resolve()
    if demo == real or real in demo.parents or demo in real.parents:
        raise OSError("Le dossier de démonstration chevauche votre dossier de travail : démonstration refusée.")
    if demo.exists():
        if not is_demo(demo):
            raise OSError(f"Le dossier de démonstration existe déjà et n’est pas le nôtre : {demo}")
        shutil.rmtree(demo)
    demo.mkdir(parents=True)
    (demo / DEMO_MARKER).write_text("Dossier jetable du mode démonstration.\n", encoding="utf-8")
    ensure_workspace(demo, DEMO)
    return demo
