"""Operations on the libraries of the workspace, and the library file (export and import), without Qt (ADR 0014).

Every operation takes a `model.Workspace` and returns a NEW one (the argument is never changed): the window applies the
result in memory as one undoable edit and the files only change at the save. A refusal is a `LibraryError` whose
message is a French sentence that says what to do instead. The notions stay apart: a LIBRARY is a body of content
written in one language; the language of a CV is `cv["langue"]` (the code of its library); the languages one speaks are
a section of a library; the language of the interface is French only (`interface_langue`, no screen).

A library file (`bibliotheque-<code>.yaml`) is one library with a small header (format, code, label, application version,
date, content hash). Reading one treats it as hostile: size, anchors, depth, control characters, then the model's own
validation (ids unique, addresses, types). `ref` of items is never touched here: links between languages are `translations.py`'s (ADR 0018).
"""

from __future__ import annotations

import copy
import hashlib
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from . import content_languages, model

LIBRARY_FORMAT = 1  # the version of the library FILE (not of the workspace format)
FILE_PREFIX = "bibliotheque-"
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_DEPTH = 14
MAX_NODES = 60_000
MAX_TEXT = 20_000
LABEL_MAX = 40
HEADER_KEYS = ("format_bibliotheque", "code", "libelle", "version_application", "date", "empreinte", "bibliotheque")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
_HEX = re.compile(r"[0-9a-f]{64}")

SECTION_NAMES = {  # library key -> how the screen names it
    "localisation": "Ville",
    "disponibilite": "Disponibilité",
    "langues": "Langues parlées",
    "formations": "Formations",
    "experiences": "Expériences",
    "competences": "Compétences (catégories)",
    "projets": "Projets",
    "certifications": "Certifications",
    "centres_interet": "Centres d’intérêt",
    "competences_transversales": "Compétences transversales",
    "complements": "Informations complémentaires",
    "recommandations": "Recommandations",
    "methode": "Méthode de travail",
    "a_confirmer": "À confirmer",
}


class LibraryError(ValueError):
    """A refused operation or an unusable library file; the message is French."""


@dataclass(frozen=True)
class Entry:
    """One library as the screens list it."""

    code: str
    label: str
    default: bool
    archived: bool
    cv_ids: tuple[str, ...]  # the CVs written in it

    @property
    def title(self) -> str:
        """The name to show: label and code, « Français (fr) »."""
        return f"{self.label} ({self.code})"


# ------------------------------------------------------------------------------------------------ reading


def entries(ws: model.Workspace) -> list[Entry]:
    """Every library of the registry, in registry order."""
    result = []
    for entry in model.registry(ws.common):
        code = entry["code"]
        users = tuple(cv_id for cv_id, cv in ws.cvs.items() if cv.get("langue") == code)
        result.append(Entry(code, entry["libelle"], entry["defaut"] is True, entry["archivee"] is True, users))
    return result


def entry(ws: model.Workspace, code: str) -> Entry:
    found = next((item for item in entries(ws) if item.code == code), None)
    if found is None:
        raise LibraryError(f"La bibliothèque « {code} » n’existe pas.")
    return found


def active(ws: model.Workspace) -> list[Entry]:
    """The libraries that selectors and new-CV choices offer: the ones not archived."""
    return [item for item in entries(ws) if not item.archived]


def users(ws: model.Workspace, code: str) -> list[str]:
    """The ids of the CVs written in the library `code`."""
    return list(entry(ws, code).cv_ids)


def cv_list(ws: model.Workspace, code: str) -> str:
    """« A, B et C » : the names of the CVs of a library, for a sentence."""
    names = [str(ws.cvs[cv_id].get("nom") or cv_id) for cv_id in users(ws, code)]
    return ", ".join(f"« {name} »" for name in names)


def label_problem(label: str, others: Iterable[str] = ()) -> str | None:
    """Why `label` cannot name a library (French), None when it can. `others` are the labels already used."""
    text = label.strip()
    if not text:
        return "Donnez un nom à la bibliothèque (par exemple « English »)."
    if len(text) > LABEL_MAX:
        return f"Ce nom est trop long : {LABEL_MAX} caractères au plus."
    if _CONTROL.search(text) or "\n" in text or "\t" in text:
        return "Ce nom contient un caractère que l’application n’accepte pas."
    if text.casefold() in {other.strip().casefold() for other in others}:
        return "Une autre bibliothèque porte déjà ce nom."
    return None


def code_problem(code: str, taken: Iterable[str] = ()) -> str | None:
    """Why `code` cannot be the code of a new library (French), None when it can."""
    if not model.valid_library_code(code):
        return f"Ce code de langue n’est pas valide : {model.LIBRARY_CODE_RULE}."
    if code in set(taken):
        return f"Il y a déjà une bibliothèque « {code} »."
    return None


def suggested_label(code: str) -> str:
    return content_languages.display_name(code)


def free_code(ws: model.Workspace, wanted: str) -> str:
    """`wanted`, or `wanted-v2`, `wanted-v3`... : the first code no library has."""
    taken = {item.code for item in entries(ws)}
    candidate, number = wanted, 1
    while candidate in taken or not model.valid_library_code(candidate):
        number += 1
        candidate = f"{wanted}-v{number}"
    return candidate[:20]


def free_label(ws: model.Workspace, wanted: str) -> str:
    """`wanted`, or `wanted (2)`, `wanted (3)`... : the first name no library has (cut to the length limit)."""
    return free_label_from(entries(ws), wanted)


def free_label_from(items: Iterable[Entry], wanted: str) -> str:
    taken = {item.label.casefold() for item in items}
    base = wanted.strip()[: LABEL_MAX - 5].rstrip()
    candidate, number = base, 1
    while candidate.casefold() in taken:
        number += 1
        candidate = f"{base} ({number})"
    return candidate


# ---------------------------------------------------------------------------------------------- operations


def _copy(ws: model.Workspace) -> model.Workspace:
    return model.Workspace(copy.deepcopy(ws.common), copy.deepcopy(ws.libraries), copy.deepcopy(ws.cvs))


def _registry(ws: model.Workspace) -> list[dict]:
    return ws.common["bibliotheques"]


def _add(ws: model.Workspace, code: str, label: str, library: dict) -> model.Workspace:
    taken = [item.code for item in entries(ws)]
    problem = code_problem(code, taken) or label_problem(label, [item.label for item in entries(ws)])
    if problem:
        raise LibraryError(problem)
    result = _copy(ws)
    _registry(result).append({"code": code, "libelle": label.strip(), "defaut": False, "archivee": False})
    result.libraries[code] = model.normalise_library(library, code)
    return result


def create_empty(ws: model.Workspace, code: str, label: str) -> model.Workspace:
    """A new, empty library."""
    return _add(ws, code, label, {})


def duplicate(ws: model.Workspace, source: str, code: str, label: str) -> model.Workspace:
    """A new library that starts as a copy of `source` (to be translated). Item ids are kept: they are unique inside
    each library. `ref` is left as it is here: callers that want the copy linked to its original call
    `translations.after_copy` (ADR 0018)."""
    entry(ws, source)
    return _add(ws, code, label, copy.deepcopy(ws.libraries[source]))


def set_default(ws: model.Workspace, code: str) -> model.Workspace:
    found = entry(ws, code)
    if found.archived:
        raise LibraryError(
            f"« {found.label} » est archivée : restaurez-la avant d’en faire la bibliothèque par défaut."
        )
    result = _copy(ws)
    for item in _registry(result):
        item["defaut"] = item["code"] == code
    return result


def rename(ws: model.Workspace, code: str, label: str) -> model.Workspace:
    """Change the name shown (the code and the file keep their names)."""
    entry(ws, code)
    problem = label_problem(label, [item.label for item in entries(ws) if item.code != code])
    if problem:
        raise LibraryError(problem)
    result = _copy(ws)
    next(item for item in _registry(result) if item["code"] == code)["libelle"] = label.strip()
    return result


def archive(ws: model.Workspace, code: str) -> model.Workspace:
    """Hide a library from the selectors and the choices of a new CV; its file and its CVs stay."""
    found = entry(ws, code)
    if found.default:
        raise LibraryError(
            f"« {found.label} » est la bibliothèque par défaut : choisissez d’abord une autre bibliothèque par défaut."
        )
    result = _copy(ws)
    next(item for item in _registry(result) if item["code"] == code)["archivee"] = True
    return result


def restore(ws: model.Workspace, code: str) -> model.Workspace:
    entry(ws, code)
    result = _copy(ws)
    next(item for item in _registry(result) if item["code"] == code)["archivee"] = False
    return result


def delete_problem(ws: model.Workspace, code: str) -> str | None:
    """Why the library cannot be deleted (a French sentence that proposes what to do), None when it can."""
    found = entry(ws, code)
    if found.default:
        return (
            f"« {found.label} » est la bibliothèque par défaut : elle ne peut pas être supprimée. "
            "Choisissez d’abord une autre bibliothèque par défaut."
        )
    if len(entries(ws)) <= 1:
        return "C’est votre seule bibliothèque : elle ne peut pas être supprimée."
    if found.cv_ids:
        number = len(found.cv_ids)
        return (
            f"{number} CV {'est rédigé' if number == 1 else 'sont rédigés'} dans « {found.label} » : "
            f"{cv_list(ws, code)}. Supprimez d’abord ces CV (Mes CV, en modifiant cette bibliothèque), "
            "ou archivez la bibliothèque : elle disparaît des choix, ses fichiers et ses CV restent intacts."
        )
    return None


def delete(ws: model.Workspace, code: str) -> model.Workspace:
    """Remove a library (its file is copied into `backups/` and deleted at the save). See `delete_problem`."""
    problem = delete_problem(ws, code)
    if problem:
        raise LibraryError(problem)
    result = _copy(ws)
    result.common["bibliotheques"] = [item for item in _registry(result) if item["code"] != code]
    del result.libraries[code]
    return result


def removed_codes(saved: model.Workspace, current: model.Workspace) -> list[str]:
    """The libraries that were on disk and are gone from `current` (their files are removed at the save)."""
    return [code for code in saved.libraries if code not in current.libraries]


# ------------------------------------------------------------------------------------------- the library file


@dataclass
class LibraryFile:
    code: str
    label: str
    library: dict  # normalised, stamped with `code`
    app_version: str
    date: str


def content_hash(library: Mapping[str, Any]) -> str:
    """SHA-256 of the library without its code (the same content has the same hash under any code)."""
    body = {key: value for key, value in library.items() if key not in ("code", "format_version")}
    return hashlib.sha256(model.dumps(body).encode("utf-8")).hexdigest()


def file_name(code: str) -> str:
    return f"{FILE_PREFIX}{code}.yaml"


def file_text(ws: model.Workspace, code: str, app_version: str, now: datetime | None = None) -> str:
    """The text of the library file of `code`."""
    found = entry(ws, code)
    library = ws.libraries[code]
    header = {
        "format_bibliotheque": LIBRARY_FORMAT,
        "code": code,
        "libelle": found.label,
        "version_application": app_version,
        "date": (now or datetime.now()).isoformat(timespec="seconds"),
        "empreinte": content_hash(library),
        "bibliotheque": library,
    }
    return model.dumps(header)


def write_new(path: Path, text: str) -> Path:
    """Write `text` to a NEW file: `path`, or `name (2).yaml`... ; an existing file is never replaced."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        target = path if number == 1 else path.with_name(f"{path.stem} ({number}){path.suffix}")
        try:
            descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        except FileExistsError:
            number += 1
            continue
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(text.encode("utf-8"))
        return target


def export_file(ws: model.Workspace, code: str, folder: Path, app_version: str) -> Path:
    """Write `bibliotheque-<code>.yaml` in `folder` (never over an existing file); returns its path."""
    return write_new(Path(folder) / file_name(code), file_text(ws, code, app_version))


def _scan(node: Any, depth: int, counter: list[int]) -> None:
    counter[0] += 1
    if counter[0] > MAX_NODES:
        raise LibraryError("Ce fichier contient beaucoup trop d’éléments pour une bibliothèque : il est refusé.")
    if depth > MAX_DEPTH:
        raise LibraryError("Ce fichier est imbriqué beaucoup trop profondément : il est refusé.")
    if isinstance(node, str):
        if len(node) > MAX_TEXT:
            raise LibraryError("Ce fichier contient un texte démesuré : il est refusé.")
        if _CONTROL.search(node):
            raise LibraryError("Ce fichier contient des caractères de contrôle ou invisibles : il est refusé.")
    elif isinstance(node, Mapping):
        for key, value in node.items():
            if not isinstance(key, str):
                raise LibraryError("Ce fichier contient une clé qui n’est pas du texte : il est refusé.")
            _scan(key, depth + 1, counter)
            _scan(value, depth + 1, counter)
    elif isinstance(node, list):
        for value in node:
            _scan(value, depth + 1, counter)
    elif not (node is None or isinstance(node, (bool, int, float))):
        raise LibraryError("Ce fichier contient une valeur d’un type inattendu : il est refusé.")


def parse_file(data: bytes) -> LibraryFile:
    """Read and validate a library file. Raises LibraryError (French); nothing is written anywhere."""
    if len(data) > MAX_FILE_BYTES:
        raise LibraryError("Ce fichier est trop gros pour être une bibliothèque : il est refusé.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise LibraryError("Ce fichier n’est pas un texte UTF-8 : ce n’est pas une bibliothèque.") from None
    try:
        if any(isinstance(event, yaml.AliasEvent) for event in yaml.parse(text, Loader=yaml.SafeLoader)):
            raise LibraryError("Ce fichier utilise des ancres YAML (& et *) : il est refusé par prudence.")
        document = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise LibraryError(f"Ce fichier {model.yaml_problem(error)}") from None
    except RecursionError:
        raise LibraryError("Ce fichier est imbriqué beaucoup trop profondément : il est refusé.") from None
    if not isinstance(document, dict) or "format_bibliotheque" not in document:
        raise LibraryError("Ce fichier n’est pas une bibliothèque de SeaV (l’en-tête « format_bibliotheque » manque).")
    version = document["format_bibliotheque"]
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise LibraryError("Le format de cette bibliothèque n’est pas valide.")
    if version > LIBRARY_FORMAT:
        raise LibraryError(
            f"Cette bibliothèque vient d’une version plus récente de SeaV (format {version} ; cette version "
            f"comprend le format {LIBRARY_FORMAT}). Mettez l’application à jour : rien n’a été modifié."
        )
    unknown = sorted(str(key) for key in document if key not in HEADER_KEYS)
    missing = [key for key in HEADER_KEYS if key not in document]
    if unknown or missing:
        what = f"la clé « {unknown[0]} » est inconnue" if unknown else f"la clé « {missing[0]} » manque"
        raise LibraryError(f"L’en-tête de ce fichier n’est pas valide : {what}.")
    _scan(document, 0, [0])
    code, label = document["code"], document["libelle"]
    if not model.valid_library_code(code):
        raise LibraryError(f"Le code de langue de ce fichier n’est pas valide : {model.LIBRARY_CODE_RULE}.")
    if not isinstance(label, str) or label_problem(label):
        raise LibraryError("Le nom de la bibliothèque dans ce fichier n’est pas valide.")
    if not isinstance(document["version_application"], str) or not isinstance(document["date"], str):
        raise LibraryError("L’en-tête de ce fichier n’est pas valide (version ou date).")
    body = document["bibliotheque"]
    if not isinstance(body, dict):
        raise LibraryError("Le contenu de la bibliothèque de ce fichier n’est pas valide.")
    inner = body.get("format_version", model.FORMAT_VERSION)
    if not isinstance(inner, int) or isinstance(inner, bool) or inner != model.FORMAT_VERSION:
        raise LibraryError("Le contenu de cette bibliothèque n’est pas dans le format de données de cette version.")
    if body.get("code", code) != code:
        raise LibraryError("Le code de l’en-tête et celui du contenu ne sont pas les mêmes : le fichier est refusé.")
    library = model.normalise_library(body, code)
    digest = document["empreinte"]
    if not isinstance(digest, str) or not _HEX.fullmatch(digest) or digest != content_hash(library):
        raise LibraryError("Ce fichier est abîmé ou a été modifié : son empreinte ne correspond pas à son contenu.")
    problems = model.check_workspace(model.Workspace(model.new_common(code), {code: library}, {}))
    if problems:
        raise LibraryError("Cette bibliothèque n’est pas utilisable :\n" + "\n".join(problems[:8]))
    return LibraryFile(code, label.strip(), library, document["version_application"], document["date"])


def read_file(path: Path) -> LibraryFile:
    """`parse_file` on a file of the disk (never more than the size limit is read)."""
    try:
        with open(path, "rb") as handle:
            data = handle.read(MAX_FILE_BYTES + 1)
    except OSError as error:
        raise LibraryError(f"Impossible de lire ce fichier : {error.strerror or error}.") from error
    return parse_file(data)


def import_as_new(ws: model.Workspace, loaded: LibraryFile, code: str, label: str) -> model.Workspace:
    """A new library, `code` and `label`, with the content of the file."""
    return _add(ws, code, label, loaded.library)


def _count(value: Any) -> int:
    if isinstance(value, (list, dict)):
        return len(value)
    return 1 if isinstance(value, str) and value.strip() else 0


def replacement_lines(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]:
    """What replacing a library by another changes, per part, for the confirmation (« Expériences : 3 → 5 »)."""
    lines = []
    for key, name in SECTION_NAMES.items():
        before, after = _count(old.get(key)), _count(new.get(key))
        if before or after:
            noun = "" if key in ("localisation", "disponibilite", "methode") else " élément(s)"
            lines.append(f"{name} : {before}{noun} → {after}{noun}" if noun else f"{name} : remplacé(e)")
    return lines


def import_replace(ws: model.Workspace, loaded: LibraryFile, code: str) -> model.Workspace:
    """The library `code` replaced by the content of the file; its name and its place in the list stay. The CVs of
    that language follow the new content (what no longer exists is taken out of their selections)."""
    entry(ws, code)
    result = _copy(ws)
    result.libraries[code] = model.normalise_library(loaded.library, code)
    before = model.compose(ws.common, ws.libraries[code])
    after = model.compose(result.common, result.libraries[code])
    followed = model.propagate(after, ws.cvs, before, code)
    result.cvs = {cv_id: model.normalise_cv(cv) for cv_id, cv in followed.items()}
    problems = model.check_workspace(result)
    if problems:
        raise LibraryError("Cette bibliothèque n’irait pas avec vos CV :\n" + "\n".join(problems[:8]))
    return result
