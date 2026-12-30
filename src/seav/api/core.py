"""The core of the local API: errors, argument checks and the session that reads and writes the workspace (no Qt).

An operation is a function `handler(call)`. It reads its arguments through `call.args` (typed, unknown names refused),
opens the workspace with `call.read()` or `call.write()` and, for a write, ends with `session.commit(...)`. Everything a
write does is validated first, saved with a backup in one all-or-nothing step, and recorded in the API journal.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import concurrency, document, itemkinds, model

API_VERSION = 1
MAX_BATCH = 100  # entries of one batch call
MAX_TEXT = 20_000  # characters of one text argument (a pasted CV is the largest thing sent)


class ApiError(Exception):
    """An operation that cannot be done. `code` is stable (see `agent.ERROR_CODES`), `message` is French."""

    def __init__(self, code: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


class NeedsConfirmation(Exception):
    """The operation would replace or remove something that exists. Nothing was changed: the answer says what, and the
    same call with `confirm: true` does it (only after the person agreed)."""

    def __init__(self, message: str, preview: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.preview = preview


# ------------------------------------------------------------------------------------------------ arguments


class Args:
    """The arguments of a call. Each accessor marks the name as read; `finish` refuses any name nobody read."""

    def __init__(self, data: Any) -> None:
        if data is None:
            data = {}
        if not isinstance(data, Mapping):
            raise ApiError("invalid_input", "« args » doit être un objet.")
        self.data = dict(data)
        self.seen: set[str] = set()

    def has(self, name: str) -> bool:
        self.seen.add(name)
        return name in self.data and self.data[name] is not None

    def raw(self, name: str, default: Any = None) -> Any:
        self.seen.add(name)
        value = self.data.get(name)
        return default if value is None else value

    def text(self, name: str, *, required: bool = False, default: str = "", limit: int = MAX_TEXT) -> str:
        value = self.raw(name)
        if value is None:
            if required:
                raise ApiError("invalid_input", f"Il manque « {name} ».")
            return default
        if not isinstance(value, str):
            raise ApiError("invalid_input", f"« {name} » doit être un texte.")
        if len(value) > limit:
            raise ApiError("invalid_input", f"« {name} » est trop long ({limit} caractères au plus).")
        if required and not value.strip():
            raise ApiError("invalid_input", f"« {name} » ne peut pas être vide.")
        return value

    def flag(self, name: str, default: bool = False) -> bool:
        value = self.raw(name)
        if value is None:
            return default
        if not isinstance(value, bool):
            raise ApiError("invalid_input", f"« {name} » doit être vrai ou faux.")
        return value

    def integer(self, name: str, default: int | None = None, low: int = 0, high: int = 10_000) -> int | None:
        value = self.raw(name)
        if value is None:
            return default
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ApiError("invalid_input", f"« {name} » doit être un entier de {low} à {high}.")
        return value

    def number(self, name: str, default: float | None = None, low: float = 0.0, high: float = 10_000.0) -> float | None:
        value = self.raw(name)
        if value is None:
            return default
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise ApiError("invalid_input", f"« {name} » doit être un nombre de {low:g} à {high:g}.")
        return float(value)

    def choice(self, name: str, options: Sequence[str], *, default: str | None = None, required: bool = False) -> str:
        value = self.raw(name)
        if value is None:
            if required or default is None:
                raise ApiError("invalid_input", f"Il manque « {name} » (au choix : {', '.join(options)}).")
            return default
        if not isinstance(value, str) or value not in options:
            raise ApiError("invalid_input", f"« {name} » doit être l’un de : {', '.join(options)}.")
        return value

    def mapping(self, name: str, *, required: bool = False) -> dict[str, Any]:
        value = self.raw(name)
        if value is None:
            if required:
                raise ApiError("invalid_input", f"Il manque « {name} ».")
            return {}
        if not isinstance(value, Mapping):
            raise ApiError("invalid_input", f"« {name} » doit être un objet.")
        return dict(value)

    def entries(self, name: str, *, required: bool = False, limit: int = MAX_BATCH) -> list[dict[str, Any]]:
        """A list of objects (a batch), at most `limit` of them."""
        value = self.raw(name)
        if value is None:
            if required:
                raise ApiError("invalid_input", f"Il manque « {name} » (une liste d’objets).")
            return []
        if not isinstance(value, list) or not all(isinstance(entry, Mapping) for entry in value):
            raise ApiError("invalid_input", f"« {name} » doit être une liste d’objets.")
        if len(value) > limit:
            raise ApiError(
                "invalid_input", f"« {name} » a trop d’entrées ({limit} au plus : faites-en plusieurs appels)."
            )
        return [dict(entry) for entry in value]

    def strings(self, name: str, *, required: bool = False, limit: int = MAX_BATCH) -> list[str]:
        value = self.raw(name)
        if value is None:
            if required:
                raise ApiError("invalid_input", f"Il manque « {name} » (une liste de textes).")
            return []
        if not isinstance(value, list) or not all(isinstance(entry, str) for entry in value):
            raise ApiError("invalid_input", f"« {name} » doit être une liste de textes.")
        if len(value) > limit:
            raise ApiError("invalid_input", f"« {name} » a trop d’entrées ({limit} au plus).")
        return list(value)

    def finish(self) -> None:
        unknown = sorted(set(self.data) - self.seen)
        if unknown:
            raise ApiError(
                "invalid_input",
                f"Paramètre(s) inconnu(s) : {', '.join(unknown)}.",
                {"inconnus": unknown, "connus": sorted(self.seen)},
            )


def entry_args(entry: Mapping[str, Any], where: str) -> Args:
    """The `Args` of one entry of a batch; errors say which entry."""
    return _Located(entry, where)


class _Located(Args):
    def __init__(self, data: Mapping[str, Any], where: str) -> None:
        super().__init__(data)
        self.where = where

    def finish(self) -> None:
        try:
            super().finish()
        except ApiError as error:
            raise ApiError(error.code, f"{self.where} : {error.message}", error.details) from None


def located(where: str, action: Callable[[], Any]) -> Any:
    """Run `action`; an ApiError or item error it raises is rephrased with `where` (the entry of a batch)."""
    try:
        return action()
    except ApiError as error:
        raise ApiError(error.code, f"{where} : {error.message}", error.details) from None
    except itemkinds.ItemError as error:
        raise ApiError(error.code, f"{where} : {error}") from None


# ------------------------------------------------------------------------------------------------ paths


def resolve_inside(path: str, folders: Sequence[Path], *, must_exist: bool = True) -> Path:
    """`path` as an absolute path inside one of `folders`, or ApiError("permission_denied").

    The check is on the resolved path (links and `..` followed), so a link cannot lead out of an allowed folder.
    """
    if not isinstance(path, str) or not path.strip():
        raise ApiError("invalid_input", "Il manque un chemin de fichier.")
    try:
        target = Path(path).expanduser().resolve(strict=must_exist)
    except (OSError, RuntimeError, ValueError):
        raise ApiError("not_found", "Ce fichier ou ce dossier est introuvable.") from None
    for folder in folders:
        try:
            target.relative_to(folder.resolve())
            return target
        except (ValueError, OSError):
            continue
    raise ApiError(
        "permission_denied",
        "Ce chemin n’est pas dans un dossier autorisé : l’utilisateur doit l’ajouter aux dossiers autorisés de "
        "ReefKit Tools.",
    )


# ------------------------------------------------------------------------------------------------ the session


@dataclass
class Call:
    """What a handler gets: the arguments, the workspace folder and what the caller allowed."""

    op: str
    args: Args
    root: Path
    dry_run: bool = False
    allow_dirs: tuple[Path, ...] = ()
    _session: Session | None = field(default=None, repr=False)

    def read(self) -> Session:
        return self._open(write=False)

    def write(self) -> Session:
        return self._open(write=True)

    def _open(self, write: bool) -> Session:
        if self._session is None:
            self._session = Session(self, write)
        elif write and not self._session.write:
            raise RuntimeError("the session was opened for reading")
        return self._session

    def close(self) -> None:
        """Release the write lock now (the agent does it at the end of every call anyway)."""
        if self._session is not None:
            self._session.close()

    def reopen_for_write(self) -> Session:
        """Take the lock again after `close()` (a long job in between): the workspace is read afresh, so the caller
        checks that what it worked on has not changed."""
        self._session = None
        return self.write()

    def folders(self, *more: str) -> tuple[Path, ...]:
        """The folders a file path may be in: those the caller allowed, plus `import` and `output` of the workspace."""
        own = tuple(self.root / name for name in ("import", "output", *more))
        return (*self.allow_dirs, *own)


class Session:
    """The workspace as loaded under the write lock, and the edits made to it until `commit`.

    `ws` is what was on the disk; `work` is a deep copy that handlers change (libraries, CVs, registry), and `edit`
    gives the composed profile of one library to change (put back, with the CVs following it, by `commit`).
    """

    def __init__(self, call: Call, write: bool) -> None:
        self.call = call
        self.root = call.root
        self.write = write
        self.lock = concurrency.WriteLock(self.root)
        try:
            self.lock.acquire()
        except concurrency.LockTimeout as error:
            raise ApiError("locked", str(error)) from None
        try:
            if not (self.root / model.PROFILE_FILE).is_file():
                raise ApiError(
                    "not_configured",
                    "SeaV n’a pas encore de données : ouvrez l’application une première fois pour créer votre espace.",
                )
            try:
                self.ws = model.load_workspace(self.root)
            except model.ModelError as error:
                raise ApiError("data_error", f"Les données de SeaV ne sont pas lisibles : {error}") from None
            self.revision = concurrency.revision(self.root)
            self.work = copy.deepcopy(self.ws)
            self._edits: dict[str, tuple[dict, dict]] = {}
            wanted = call.args.raw("base_revision")
            if write and wanted is not None and wanted != self.revision:
                raise ApiError(
                    "conflict",
                    "Les données ont changé depuis votre dernière lecture : relisez-les (status.get) avant de modifier.",
                    {"revision": self.revision},
                )
        except BaseException:
            self.lock.release()
            raise

    def close(self) -> None:
        self.lock.release()

    # -- libraries
    @property
    def default_code(self) -> str:
        code = model.default_library(self.work.common)
        if code is None:
            raise ApiError("data_error", "Aucune bibliothèque n’est déclarée.")
        return code

    def code(self, args: Args, name: str = "library") -> str:
        """The library an operation works on: `name` in the arguments, else the default library."""
        code = args.text(name, default="", limit=64) or self.default_code
        if code not in self.work.libraries:
            raise ApiError(
                "not_found",
                f"La bibliothèque « {code} » n’existe pas (disponibles : {', '.join(self.work.libraries)}).",
            )
        return code

    def profile(self, code: str) -> dict[str, Any]:
        """The composed profile of a library as it is now (do not change it: use `edit`)."""
        if code in self._edits:
            return self._edits[code][1]
        return model.compose(self.work.common, self.work.libraries[code])

    def edit(self, code: str) -> dict[str, Any]:
        """The composed profile of a library, to change in place; `commit` puts it back and the CVs follow."""
        if code not in self._edits:
            if self._edits:
                raise ApiError("invalid_input", "Une seule bibliothèque peut être modifiée par appel.")
            original = model.compose(self.work.common, self.work.libraries[code])
            self._edits[code] = (original, copy.deepcopy(original))
        return self._edits[code][1]

    def cvs_of(self, code: str) -> dict[str, dict]:
        return {cv_id: cv for cv_id, cv in self.work.cvs.items() if cv["langue"] == code}

    def cv(self, args: Args, name: str = "cv") -> tuple[str, dict]:
        cv_id = args.text(name, required=True, limit=64)
        cv = self.work.cvs.get(cv_id)
        if cv is None:
            raise ApiError("not_found", f"Aucun CV « {cv_id} » (disponibles : {', '.join(self.work.cvs)}).")
        return cv_id, cv

    # -- saving
    def commit(self, summary: str, **extra: Any) -> dict[str, Any]:
        """Check, save with a backup and journal what the handler changed. Returns the fields every write answer has:
        `changed`, `revision` (the new one), `backup`; with `dry_run` nothing is written and `dry_run` is true."""
        self.call.args.finish()
        for code, (original, edited) in self._edits.items():
            profile, cvs = document.assemble(edited, self.cvs_of(code), previous=original, langue=code)
            common, library = model.decompose(profile, self.work.common, self.work.libraries[code])
            self.work.common, self.work.libraries[code] = common, library
            self.work.cvs.update(cvs)
        self._edits.clear()
        before, after = model.workspace_documents(self.ws), model.workspace_documents(self.work)
        if before == after:
            return {"changed": False, "revision": self.revision, **extra}
        try:
            model.validate_workspace(self.work)
        except model.ModelError as error:
            raise ApiError("invalid_input", f"Cette modification rendrait les données invalides : {error}") from None
        if self.call.dry_run:
            return {"changed": True, "dry_run": True, "revision": self.revision, **extra}
        if not self.write:
            raise RuntimeError("commit on a read session")
        theme_path = self.root / "styles" / "theme.css"
        try:
            theme = theme_path.read_text(encoding="utf-8")
        except OSError:
            raise ApiError("data_error", "Le fichier styles/theme.css est introuvable.") from None
        try:
            backup, _ = document.save_all(self.root, self.work, self.ws, theme, None, label="api")
        except model.ModelError as error:
            raise ApiError("invalid_input", str(error)) from None
        except OSError as error:
            raise ApiError("io_error", document.describe_write_error(error)) from None
        revision = concurrency.revision(self.root)
        concurrency.journal(
            self.root,
            {
                "op": self.call.op,
                "resume": summary,
                "sauvegarde": backup.name,
                "revision_avant": self.revision,
                "revision": revision,
            },
        )
        self.revision = revision
        return {"changed": True, "revision": revision, "backup": backup.name, **extra}
