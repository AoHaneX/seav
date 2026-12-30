"""The draft safety net (autosave) and the small settings file (no Qt).

The draft is a copy of the edited state in ``<root>/recovery/draft/`` (the same layout as a workspace, plus
``meta.json``: it holds the common document, EVERY library and EVERY CV, and says which library was on screen). It is NEVER read as the user's
files and never replaces ``profil.yaml``, ``bibliotheques/`` or ``cvs/``: it is only offered after a crash, and it is
deleted by a normal save or when the user discards it (ADR 0009). Writing it is atomic: a new folder is built beside the
old one, then swapped in. A draft of the previous format (version 2) cannot be read any more: `read_draft` says so
(`OldDraftError`) and the window sets it aside, it is never deleted silently.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import appearance_model, images, model

RECOVERY = "recovery"
DRAFT = "draft"
SETTINGS = "reglages.json"
INTERVAL_MS = 30_000  # fixed: the user chooses only whether the draft is kept
IDLE_MS = 8_000  # ... and a draft is also written this long after the last edit


class DraftError(ValueError):
    """A draft that cannot be read; the message is French."""


class OldDraftError(DraftError):
    """A draft written by the previous format: kept aside for the user, not offered."""


@dataclass
class Draft:
    written: datetime
    profile: dict[str, Any]
    cvs: dict[str, dict[str, Any]]
    theme: str
    pictures: dict[str, bytes]
    appearance: dict[str, Any]
    code: str = ""
    common: dict[str, Any] = field(default_factory=dict)
    library: dict[str, Any] = field(default_factory=dict)
    workspace: model.Workspace | None = None  # every library and every CV, when the draft holds them all

    def when(self) -> str:
        return f"le {self.written:%d/%m/%Y} à {self.written:%H:%M}"


def _folder(root: Path) -> Path:
    return Path(root) / RECOVERY / DRAFT


def write_draft(
    root: Path,
    profile: Mapping[str, Any],
    cvs: Mapping[str, Mapping[str, Any]],
    theme: str,
    pictures: Mapping[str, bytes],
    appearance: Mapping[str, Any],
    base: Mapping[str, Any] | None = None,
) -> bool:
    """Write the draft; False (nothing changed) when the state is not a valid model yet. OSError is the caller's.

    `profile` is the composed profile of the library being edited and `cvs` its CVs; `base` (the window's, with
    `common`, `library` and `code`) says what the profile was composed from, else the files on disk do.
    """
    try:
        common, library = (base["common"], base["library"]) if base and "common" in base else model.context(root)
        saved, composed = model.compose_state(profile, cvs, common, library)
    except model.ModelError:
        return False  # half typed: the previous draft stays
    return write_workspace_draft(root, saved, theme, pictures, appearance, next(iter(saved.libraries)))


def write_workspace_draft(
    root: Path,
    ws: model.Workspace,
    theme: str,
    pictures: Mapping[str, bytes],
    appearance: Mapping[str, Any],
    code: str,
) -> bool:
    """Write the draft of the WHOLE edited workspace (common data, every library, every CV; `code` is the library the
    window was showing). False (nothing changed) when it is not a valid model yet."""
    try:
        ws = model.Workspace(
            model.normalise_common(ws.common),
            {c: model.normalise_library(lib, c) for c, lib in ws.libraries.items()},
            {k: model.normalise_cv(cv) for k, cv in ws.cvs.items()},
        )
        every = {e["code"] for e in model.registry(ws.common)} <= set(ws.libraries)
        model.validate_workspace(ws, None if every else set(ws.libraries))
    except model.ModelError:
        return False  # half typed: the previous draft stays
    saved, cvs = ws, ws.cvs
    folder = _folder(root)
    new, old = folder.with_name(DRAFT + ".new"), folder.with_name(DRAFT + ".old")
    shutil.rmtree(new, ignore_errors=True)
    (new / model.CVS_DIR).mkdir(parents=True)
    (new / "styles").mkdir()
    for name, text in model.workspace_documents(saved).items():
        (new / name).parent.mkdir(parents=True, exist_ok=True)
        (new / name).write_bytes(text.encode("utf-8"))
    (new / "styles" / "theme.css").write_bytes(theme.encode("utf-8"))
    for identifier in sorted(images.references(saved.common, cvs)):
        if identifier in pictures:
            path = images.path_for(new, identifier)
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(pictures[identifier])
    meta = {
        "written": datetime.now().isoformat(timespec="seconds"),
        "appearance": dict(appearance),
        "library": code,
    }
    (new / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    shutil.rmtree(old, ignore_errors=True)
    if folder.exists():
        folder.rename(old)
    new.rename(folder)  # a crash between the two renames leaves `draft.old`, which `read_draft` also knows
    shutil.rmtree(old, ignore_errors=True)
    return True


def has_draft(root: Path) -> bool:
    folder = _folder(root)
    return folder.is_dir() or folder.with_name(DRAFT + ".old").is_dir()


def read_draft(root: Path) -> Draft:
    """The draft, validated like any workspace. Raises DraftError (French) when it is missing or damaged."""
    folder = _folder(root)
    if not folder.is_dir():
        folder = folder.with_name(DRAFT + ".old")
    try:
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        written = datetime.fromisoformat(meta["written"])
        appearance = meta["appearance"]
        common = model.load_common(folder)  # (a draft of the previous format stops here, see OldDraftError)
        code = str(meta.get("library") or model.default_library(common) or "")
        registered = [e["code"] for e in model.registry(common)]
        complete = all((folder / model.LIBRARIES_DIR / f"{c}.yaml").is_file() for c in registered)
        ws = model.load_workspace(folder, only=None if complete else [code])
        cvs_of_code = {k: cv for k, cv in ws.cvs.items() if cv["langue"] == code}
        profile = model.compose(ws.common, ws.libraries[code])
        cvs = cvs_of_code
        theme = (folder / "styles" / "theme.css").read_text(encoding="utf-8")
        missing = images.references(ws.common, ws.cvs) - set(images.stored_ids(folder))
        if not ws.cvs or not isinstance(appearance, dict) or missing:
            raise ValueError("incomplet")
        pictures = {i: images.path_for(folder, i).read_bytes() for i in images.stored_ids(folder)}
    except model.OldFormatError as error:
        raise OldDraftError(
            "Le brouillon de récupération vient d’une version précédente de SeaV : il ne peut plus être rouvert."
        ) from error
    except (OSError, ValueError, KeyError, TypeError, model.ModelError) as error:
        raise DraftError(f"Le brouillon de récupération est abîmé ou incomplet ({error}).") from error
    return Draft(
        written,
        profile,
        cvs,
        theme,
        pictures,
        appearance,
        ws.libraries[code]["code"],
        ws.common,
        ws.libraries[code],
        ws if complete else None,
    )


def clear_draft(root: Path) -> None:
    """Remove the draft (and what a crash left beside it). Never raises: a leftover draft is only offered once more."""
    for name in (DRAFT, DRAFT + ".new", DRAFT + ".old"):
        shutil.rmtree(_folder(root).with_name(name), ignore_errors=True)


def quarantine(root: Path) -> Path:
    """Move a damaged draft aside (``recovery/abime-<stamp>``) instead of deleting it; returns the new folder."""
    folder = _folder(root)
    source = folder if folder.is_dir() else folder.with_name(DRAFT + ".old")
    target = folder.with_name("abime-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    source.rename(target)
    clear_draft(root)
    return target


# ------------------------------------------------------------------------------------------------- settings


def _settings(root: Path) -> dict[str, Any]:
    try:
        data = json.loads((Path(root) / SETTINGS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_setting(root: Path, key: str, value: Any) -> None:
    """Write one setting and keep the others (the file is replaced whole, atomically)."""
    path = Path(root) / SETTINGS
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps({**_settings(root), key: value}, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def autosave_enabled(root: Path) -> bool:
    return _settings(root).get("sauvegarde_automatique", True) is not False


def set_autosave(root: Path, enabled: bool) -> None:
    _save_setting(root, "sauvegarde_automatique", enabled)


def read_setting(root: Path, key: str, default: Any = None) -> Any:
    """One setting of ``reglages.json`` as it is, `default` when it is not there."""
    return _settings(root).get(key, default)


def write_setting(root: Path, key: str, value: Any) -> None:
    """Keep one setting of ``reglages.json`` (the others stay; the file is replaced whole, atomically)."""
    _save_setting(root, key, value)


INTERFACE = "interface"


def ui_pref(root: Path, key: str, default: Any = None) -> Any:
    """A display preference (sidebar folded, last category...) as the user left it, `default` when missing."""
    saved = _settings(root).get(INTERFACE)
    return saved.get(key, default) if isinstance(saved, dict) else default


def set_ui_pref(root: Path, key: str, value: Any) -> None:
    saved = _settings(root).get(INTERFACE)
    _save_setting(root, INTERFACE, {**(saved if isinstance(saved, dict) else {}), key: value})


LOOKS = "modeles_apparence"
LOOK_NAME_MAX, LOOKS_MAX = 40, 30


def look_templates(root: Path) -> dict[str, dict[str, Any]]:
    """The looks the user saved ({name: appearance block}), the ones that are still valid, in the order saved."""
    saved = _settings(root).get(LOOKS)
    saved = saved if isinstance(saved, dict) else {}
    found = {}
    for name, block in saved.items():
        block = appearance_model.template_block(block)
        if isinstance(name, str) and name.strip() and not appearance_model.problems(block, name):
            found[name] = block
    return found


def save_look_template(root: Path, name: str, block: Mapping[str, Any]) -> dict[str, Any]:
    """Keep the look `block` under `name` (replacing a look of that name); returns what was kept. French `ValueError`."""
    name = " ".join(str(name).split())
    if not name or len(name) > LOOK_NAME_MAX:
        raise ValueError(f"Le nom d’un modèle d’apparence fait de 1 à {LOOK_NAME_MAX} caractères.")
    taken = {key.casefold() for key in appearance_model.LOOKS} | {
        text[0].casefold() for text in appearance_model.LOOKS.values()
    }
    if name.casefold() in taken:
        raise ValueError(f"« {name} » est le nom d’un modèle fourni : choisissez-en un autre.")
    kept = appearance_model.template_block(block)
    if not kept:
        raise ValueError("Ce CV suit le style de base : il n’y a aucun réglage à enregistrer.")
    found = appearance_model.problems(kept, "apparence")
    if found:
        raise ValueError(" ".join(found))
    saved = look_templates(root)
    if name not in saved and len(saved) >= LOOKS_MAX:
        raise ValueError(f"Vous avez déjà {LOOKS_MAX} modèles d’apparence : supprimez-en un d’abord.")
    _save_setting(root, LOOKS, {**saved, name: kept})
    return kept


def delete_look_template(root: Path, name: str) -> bool:
    saved = look_templates(root)
    if name not in saved:
        return False
    del saved[name]
    _save_setting(root, LOOKS, saved)
    return True


LIBRARY_VIEW = "bibliotheque_cv"


def library_view(root: Path, views: Sequence[str], sorts: Sequence[str]) -> tuple[str, str]:
    """(view, sort) of the library of CVs as the user left them: the first of each when missing or not understood."""
    saved = _settings(root).get(LIBRARY_VIEW)
    saved = saved if isinstance(saved, dict) else {}
    view, sort = saved.get("vue"), saved.get("tri")
    return (str(view) if view in views else views[0], str(sort) if sort in sorts else sorts[0])


def set_library_view(root: Path, view: str, sort: str) -> None:
    _save_setting(root, LIBRARY_VIEW, {"vue": view, "tri": sort})
