"""Pure document logic of the editor: opening the workspace, the model as edited, preview documents, backup and
atomic save (no Qt).

The profile editor shows ONE library at a time as a composed, V2-shaped profile (`model.compose`, the facade of ADR
0013) beside the CVs of that library: `{"profile": ..., "cvs": {...}}`. `base` is that view as it was loaded or last
saved (`view`). Since E3 (ADR 0014) the window keeps the WHOLE workspace in memory (`load_all`, every library and every
CV) and saves it as one (`save_all`); `load_base` / `save_state` stay for one library.
"""

from __future__ import annotations

import copy
import shutil
import stat
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from . import images, model
from .languages import canonical_name, validate_languages

NO_CV = "Le dossier cvs ne contient aucun CV : l’application a besoin d’au moins un CV."


def load_base(root: Path, library: str | None = None) -> dict[str, Any]:
    """Read the workspace (validated) as the editor sees it: {"profile": composed profile of the library, "cvs": the
    CVs of that language, "common", "library", "code"}; the library is the default one unless given. Raises
    ModelError (French message); nothing is written."""
    ws = model.load_workspace(root)
    code = library or model.default_library(ws.common)
    if code is None or code not in ws.libraries:
        raise model.ModelError(f"La bibliothèque « {code} » n’existe pas.")
    cvs = {cv_id: cv for cv_id, cv in ws.cvs.items() if cv["langue"] == code}
    if not cvs:
        raise model.ModelError(NO_CV)
    return {
        "profile": model.compose(ws.common, ws.libraries[code]),
        "cvs": cvs,
        "common": ws.common,
        "library": ws.libraries[code],
        "code": code,
    }


def load_all(root: Path) -> model.Workspace:
    """The whole workspace, validated: the common data, EVERY library and EVERY CV (what the window keeps in memory).
    Raises ModelError (French message); nothing is written."""
    ws = model.load_workspace(root)
    if not ws.cvs:
        raise model.ModelError(NO_CV)
    return ws


def view(ws: model.Workspace, code: str) -> dict[str, Any]:
    """The workspace as `load_base` shows it for one library: composed profile and the CVs of that language."""
    return {
        "profile": model.compose(ws.common, ws.libraries[code]),
        "cvs": {cv_id: cv for cv_id, cv in ws.cvs.items() if cv["langue"] == code},
        "common": ws.common,
        "library": ws.libraries[code],
        "code": code,
    }


def assemble(
    profile: Mapping[str, Any],
    cvs: Mapping[str, Mapping[str, Any]],
    previous: Mapping[str, Any] | None = None,
    langue: str | None = None,
) -> tuple[dict, dict[str, dict]]:
    """The (composed profile, cvs) as edited: pure, the arguments are never modified.

    The profile is normalised and gets ids for items that lack one; the CVs follow it (`model.propagate`, `previous`
    being the profile they were last made to agree with, `langue` the library being edited) and are normalised; their
    order is the order of `cvs`. A CV that has no language yet gets `langue`.
    """
    profile = model.ensure_ids(model.normalise_profile(copy.deepcopy(profile)))
    followed = model.propagate(profile, cvs, previous, langue)
    result = {cv_id: model.normalise_cv(cv) for cv_id, cv in followed.items()}
    if langue:
        result = {
            cv_id: cv if cv["langue"] else model.normalise_cv({**cv, "langue": langue}) for cv_id, cv in result.items()
        }
    return profile, result


def is_empty(profile: Mapping[str, Any], cv: Mapping[str, Any]) -> bool:
    """True when there is nothing at all to print: a blank profile and a CV without title or hook (ADR 0012)."""
    profile = model.normalise_profile(profile)
    texts = [
        profile.get(key)
        for key in ("nom", "localisation", "email", "telephone", "disponibilite", "github", "photo", "methode")
    ]
    texts += [cv.get("titre", ""), cv.get("accroche", "")]
    lists = [
        profile[key] for key in model.PROFILE_SPEC if isinstance(profile[key], (list, dict)) and key != "a_confirmer"
    ]
    return not any(str(text or "").strip() for text in texts) and not any(lists)


def _check(profile: Mapping[str, Any]) -> dict:
    """The checks of the editor that come before the model's own: the languages (trimmed, one level each)."""
    profile = copy.deepcopy(dict(profile))
    rows = profile.get("langues") or []
    cleaned = validate_languages(rows)
    for row, clean in zip(rows, cleaned, strict=True):  # keep the id of each row, take the trimmed texts
        row.update(clean)
    return profile


def preview_profile(profile: Mapping[str, Any]) -> dict[str, Any]:
    """The profile as the preview prints it: blank and duplicate language rows are ignored (saving refuses them)."""
    profile = copy.deepcopy(dict(profile))
    rows: dict[str, dict] = {}
    for row in profile.get("langues", []):
        name, level = str(row.get("nom", "")).strip(), str(row.get("niveau", "")).strip()
        if not name:
            continue
        kept = rows.setdefault(canonical_name(name), {**row, "nom": name, "niveau": level})
        kept["niveau"] = kept["niveau"] or level
    profile["langues"] = list(rows.values())
    return profile


def preview_documents(profile: Mapping[str, Any], cv: Mapping[str, Any]) -> dict[str, Any]:
    """The documents the preview prints: `preview_profile`, and the CV without the language rows it left out (in its
    shared list and in the list of each format that has its own)."""
    shown = preview_profile(profile)
    kept = {row["id"] for row in shown["langues"]}
    dropped = {row["id"] for row in profile.get("langues", [])} - kept
    cv = copy.deepcopy(dict(cv))
    for holder in (cv, *(cv.get("formats", {}).get(layout, {}) for layout in model.FORMATS)):
        if "langues" in holder:
            holder["langues"] = [identifier for identifier in holder["langues"] if identifier not in dropped]
    return {"profil": shown, "cv": cv}


def _same_as_disk(backup: Path, root: Path) -> bool:
    """True when every file of the backup is still, byte for byte, where it was copied from."""
    try:
        return all(
            (root / path.relative_to(backup)).read_bytes() == path.read_bytes()
            for path in backup.rglob("*")
            if path.is_file()
        )
    except OSError:
        return False


def _picture_changes(
    root: Path, profile: Mapping[str, Any], cvs: Mapping[str, Mapping[str, Any]], pictures: images.ImageStore
) -> tuple[dict[Path, bytes], list[Path]]:
    """(the picture files to write, the picture files nobody uses any more) for a save of this model."""
    used = images.references(profile, cvs)
    write: dict[Path, bytes] = {}
    for identifier in sorted(used):
        data = pictures.get(identifier)
        path = images.path_for(root, identifier)
        if data is not None:
            write[path] = data
        elif not path.is_file():
            raise model.ModelError(
                f"L’image « {identifier} » est introuvable : choisissez-la de nouveau (Apparence ou Mon profil)."
            )
    unused = [images.path_for(root, identifier) for identifier in images.stored_ids(root) if identifier not in used]
    return write, unused


def save_state(
    root: Path,
    profile: Mapping[str, Any],
    cvs: Mapping[str, Mapping[str, Any]],
    base: Mapping[str, Any],
    theme: str,
    pictures: images.ImageStore | None = None,
) -> tuple[Path, dict[str, Any]]:
    """Validate first, back up the files, then atomically replace each file that changed (and delete the CV files that
    are no longer in `cvs`, after they were copied into the backup folder).

    `profile` and `cvs` are the edited model as `assemble` returns it. Returns (backup folder, the saved base: the
    model as written, with the ids of the new items). A state that was not modified leaves every file byte-identical (a
    backup folder is still made: it is the trace of each save). Nothing is written when anything is invalid, including
    a file written by a newer format, or when no CV is left.

    With `pictures` (the session's `images.ImageStore`) the pictures the model uses are written to `images/` in the same
    all-or-nothing write, and those nobody uses any more are deleted in it, after a copy in the backup folder: a
    picture is never lost by a save, and until then undo can bring it back.
    """
    root = Path(root)
    if not cvs:
        raise model.ModelError(NO_CV)
    profile = model.ensure_ids(model.normalise_profile(_check(profile)))
    cvs = {cv_id: model.normalise_cv(cv) for cv_id, cv in cvs.items()}  # no `propagate` here: a CV may hide things
    model.validate(profile, cvs)
    documents = (base["common"], base["library"]) if "common" in base else model.context(root, base.get("code"))
    written, unused = _picture_changes(root, profile, cvs, pictures) if pictures is not None else ({}, [])
    backup = root / "backups" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    files = [
        root / model.PROFILE_FILE,
        *sorted((root / model.LIBRARIES_DIR).glob("*.yaml")),
        *sorted((root / model.CVS_DIR).glob("*.yaml")),
        root / "styles" / "theme.css",
        *unused,
    ]
    try:
        for path in files:
            if path.exists():
                destination = backup / path.relative_to(root)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, destination)
                # a read-only original must not make its backup undeletable
                destination.chmod(destination.stat().st_mode | stat.S_IWRITE)
        saved, saved_profile = model.save_composed(
            root,
            profile,
            cvs,
            previous=(base["profile"], base["cvs"]),
            extra_files={root / "styles" / "theme.css": theme, **written},  # with the others: all of them or none
            removed=[cv_id for cv_id in base["cvs"] if cv_id not in cvs],
            extra_deletions=unused,
            base=documents,
        )
    except (model.ModelError, OSError):
        if _same_as_disk(backup, root):  # nothing was changed: the backup would only be clutter
            shutil.rmtree(backup, ignore_errors=True)
        raise  # else a rollback failed part-way: the backup holds the only copy of the previous files
    code = next(iter(saved.libraries))
    return backup, {
        "profile": saved_profile,
        "cvs": saved.cvs,
        "common": saved.common,
        "library": saved.libraries[code],
        "code": code,
    }


def _clean_library(code: str, library: Mapping[str, Any]) -> dict:
    """`_check` for a library document: the spoken languages are trimmed and checked, the message names the library."""
    library = copy.deepcopy(dict(library))
    try:
        cleaned = validate_languages(library.get("langues") or [])
    except ValueError as error:
        raise model.ModelError(f"Bibliothèque « {code} » : {error}") from error
    for row, clean in zip(library.get("langues") or [], cleaned, strict=True):
        row.update(clean)
    return library


def save_all(
    root: Path,
    ws: model.Workspace,
    saved: model.Workspace,
    theme: str,
    pictures: images.ImageStore | None = None,
    label: str = "",
) -> tuple[Path, model.Workspace]:
    """`save_state` for the whole workspace: every library and every CV, one all-or-nothing write.

    `ws` is the edited workspace, `saved` the one that was loaded or last saved (an unchanged file is not rewritten).
    `label` (a plain word, like "api") is added to the name of the backup folder to tell who made the save.
    The files of the libraries and of the CVs that are gone from `ws` are copied into the backup folder, then deleted in
    the same write. Returns (backup folder, the saved workspace, with the ids of the new items).
    """
    root = Path(root)
    if not ws.cvs:
        raise model.ModelError(NO_CV)
    ws = model.Workspace(
        model.normalise_common(ws.common),
        {code: model.normalise_library(_clean_library(code, lib), code) for code, lib in ws.libraries.items()},
        {cv_id: model.normalise_cv(cv) for cv_id, cv in ws.cvs.items()},
    )
    model.validate_workspace(ws)
    written, unused = _picture_changes(root, ws.common, ws.cvs, pictures) if pictures is not None else ({}, [])
    backup = root / "backups" / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + (f"-{label}" if label else ""))
    files = [
        root / model.PROFILE_FILE,
        *sorted((root / model.LIBRARIES_DIR).glob("*.yaml")),
        *sorted((root / model.CVS_DIR).glob("*.yaml")),
        root / "styles" / "theme.css",
        *unused,
    ]
    try:
        for path in files:
            if path.exists():
                destination = backup / path.relative_to(root)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, destination)
                destination.chmod(destination.stat().st_mode | stat.S_IWRITE)
        result = model.save_workspace(
            root,
            ws,
            saved,
            extra_files={root / "styles" / "theme.css": theme, **written},
            removed=[cv_id for cv_id in saved.cvs if cv_id not in ws.cvs],
            extra_deletions=unused,
            removed_libraries=[code for code in saved.libraries if code not in ws.libraries],
        )
    except (model.ModelError, OSError):
        if _same_as_disk(backup, root):
            shutil.rmtree(backup, ignore_errors=True)
        raise
    return backup, result


def describe_write_error(error: OSError) -> str:
    """A French sentence for a file that could not be written (the operating system's text is in its language)."""
    name = Path(str(error.filename2 or error.filename or "")).name.removesuffix(".tmp")
    which = f"Le fichier « {name} »" if name else "Un fichier"
    return (
        f"{which} n’a pas pu être écrit : il est peut-être en lecture seule, ouvert dans un autre programme, "
        "ou le disque est plein. Vos fichiers n’ont pas été modifiés."
    )
