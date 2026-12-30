"""`seav --api request.json response.json`: the local API that assistants (through ReefKit Tools) use (no Qt here).

The window is not needed and nothing listens on the network: ReefKit Tools starts the program with two file names, it
reads one request and writes one answer, then ends. The envelope is the one of the other ReefKit applications:

    request  {"api": 1, "op": "items.add", "args": {...}, "dry_run": false, "allow_dirs": ["C:/..."]}
    answer   {"ok": true,  "result": {...}}
             {"ok": false, "error": {"code": "not_found", "message": "...", "details": ...}}

An operation that would replace or remove something returns `ok: true` with `done: false` and
`needs_confirmation: true` (and what would change): the same call with `confirm: true` does it.
The workspace is the user's own (`SEAV_HOME` or Documents\\SeaV): a request can never name another one, and file paths
are only accepted inside the folders the caller allowed (`allow_dirs`) and the `import` and `output` folders.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import __version__, itemkinds, model, overrides, suivi, workspace
from .core import API_VERSION, ApiError, Args, Call, NeedsConfirmation

MAX_REQUEST_BYTES = 8 * 1024 * 1024
VERBOSE_KEYS = ("backup", "note", "how")  # said once, in the documentation: a short answer leaves them out
ERROR_CODES = (
    "invalid_input",  # a wrong or missing argument, or a change that would make the data invalid
    "not_found",  # an id, a CV, a library, a file that does not exist
    "permission_denied",  # a path outside the allowed folders
    "conflict",  # `base_revision` is not the current one
    "locked",  # another program is saving: retry
    "not_configured",  # SeaV was never opened
    "data_error",  # the workspace files cannot be read
    "io_error",  # a file could not be written
    "unsupported",  # unknown operation or API version
    "internal",
)


@dataclass(frozen=True)
class Op:
    name: str
    handler: Callable[[Call], dict[str, Any]]
    write: bool


OPS: dict[str, Op] = {}
COMPACT: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {}  # operation -> its short form (see `compact.py`)


def op(
    name: str, *, write: bool = False
) -> Callable[[Callable[[Call], dict[str, Any]]], Callable[[Call], dict[str, Any]]]:
    """Register an operation (`domain.action`); `write` is for the list of capabilities and the permission of the tool."""

    def register(handler: Callable[[Call], dict[str, Any]]) -> Callable[[Call], dict[str, Any]]:
        OPS[name] = Op(name, handler, write)
        return handler

    return register


def compactor(
    name: str,
) -> Callable[[Callable[[dict[str, Any]], dict[str, Any]]], Callable[[dict[str, Any]], dict[str, Any]]]:
    """Register the short form of the answer of an operation, used when the call says `compact: true`."""

    def register(short: Callable[[dict[str, Any]], dict[str, Any]]) -> Callable[[dict[str, Any]], dict[str, Any]]:
        COMPACT[name] = short
        return short

    return register


def load_operations() -> None:
    from . import (  # noqa: F401 - importing registers the operations
        compact,
        ops_check,
        ops_document,
        ops_generate,
        ops_improve,
        ops_index,
        ops_items,
        ops_layout,
        ops_library,
        ops_status,
        ops_theme,
        ops_translations,
        ops_trust,
    )


def compact_default(result: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in result.items() if key not in VERBOSE_KEYS}


def _error(code: str, message: str, details: Any = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return {"ok": False, "error": error}


def handle(request: Any, root: Path | None = None) -> dict[str, Any]:
    """The answer to one request (a dict). Never raises."""
    try:
        load_operations()
        if not isinstance(request, dict):
            return _error("invalid_input", "La demande doit être un objet JSON.")
        if request.get("api") != API_VERSION:
            return _error("unsupported", f"Version d’API non gérée : {request.get('api')!r} (attendu : {API_VERSION}).")
        name = request.get("op")
        if not isinstance(name, str) or name not in OPS:
            return _error("unsupported", f"Opération inconnue : {name!r}.", {"operations": sorted(OPS)})
        dry_run = request.get("dry_run", False)
        if not isinstance(dry_run, bool):
            return _error("invalid_input", "« dry_run » doit être vrai ou faux.")
        allowed = request.get("allow_dirs") or []
        if not isinstance(allowed, list) or not all(isinstance(item, str) for item in allowed):
            return _error("invalid_input", "« allow_dirs » doit être une liste de chemins.")
        folders = tuple(Path(item).expanduser().resolve() for item in allowed if item.strip())
        home = root if root is not None else workspace.default_root()
        args = Args(request.get("args"))
        short = args.flag("compact")  # every operation takes it: a shorter answer (what only repeats is left out)
        call = Call(name, args, Path(home), dry_run, folders)
        try:
            result = OPS[name].handler(call)
            call.args.finish()
        finally:
            call.close()
        return {"ok": True, "result": COMPACT.get(name, compact_default)(result) if short else result}
    except NeedsConfirmation as stop:
        return {
            "ok": True,
            "result": {
                "done": False,
                "needs_confirmation": True,
                "message": stop.message,
                "preview": stop.preview,
                "how": "Montrez ceci à l’utilisateur ; s’il est d’accord, refaites le même appel avec confirm: true.",
            },
        }
    except ApiError as error:
        return _error(error.code, error.message, error.details)
    except itemkinds.ItemError as error:
        return _error(error.code, str(error))
    except (model.ModelError, suivi.SuiviError, overrides.OverrideError) as error:
        return _error("invalid_input", str(error))
    except ValueError as error:  # the French errors of the engines (import, libraries, packages, PDF checks)
        return _error("invalid_input", str(error))
    except OSError as error:
        return _error("io_error", f"Un fichier n’a pas pu être lu ou écrit : {type(error).__name__}.")
    except Exception as error:  # noqa: BLE001 - the caller must always get an answer
        return _error("internal", f"Erreur interne : {type(error).__name__}.")


def _read_request(path: Path) -> Any:
    try:
        if path.stat().st_size > MAX_REQUEST_BYTES:
            return _error("invalid_input", "La demande est trop volumineuse.")
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        return _error("invalid_input", f"La demande n’est pas un fichier JSON lisible ({type(error).__name__}).")


def _write_response(path: Path, response: dict[str, Any]) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(response, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(temporary, path)


def run(request_path: Path, response_path: Path) -> int:
    """The `--api` entry point: 0 when an answer (even an error one) was written, 2 when it could not be."""
    request = _read_request(Path(request_path))
    if isinstance(request, dict) and request.get("ok") is False and "error" in request:  # the request was unreadable
        response = request
    else:
        home = workspace.default_root()
        try:
            workspace.adopt_legacy_folder(home)  # a workspace of the former name is copied once, never moved
        except OSError:
            pass  # the call then says that SeaV has no data yet
        response = handle(request, home)
    try:
        _write_response(Path(response_path), response)
    except OSError:
        return 2
    return 0


def version_info() -> dict[str, Any]:
    return {"api": API_VERSION, "version": __version__}
