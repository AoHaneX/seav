"""Migration of older workspaces to the current model: v1 -> v2 -> v3 (pure, no Qt).

`convert_v1` (v1 -> the V2-shaped composed profile and CVs) and `convert_v2` (V2 -> the V3 `Workspace`: common data,
ONE library, CVs) are the pure conversions. `migrate_if_needed` does them on disk, one step after the other (a v1
folder goes through both in one launch, each step with its own backup), and each step gives these guarantees:

* the files it replaces are first copied to ``backups/migration-v1-<timestamp>/`` or ``migration-v2-<timestamp>/`` and
  every copy is verified by hash, before anything else is written;
* the new files are built in memory, validated, written to a staging folder, reloaded from disk and compared with what
  was built, and only then moved into place (the v3 step: ``bibliotheques/``, then the CV files one by one, then
  ``profil.yaml``, the commit point; every intermediate state is read again by the next run);
* v1 files are removed only after the new files have been reloaded from their final place, and only the ones the backup
  holds identically; any failure before that leaves the old workspace as it was, with a French error that says where
  the backup is;
* an interrupted run is recoverable and re-running it gives the same result; a root whose ``profil.yaml`` is in the
  current format is never migrated again (see `migrate_if_needed`).

The language of the existing texts is NEVER guessed: the v3 step needs the library code from the caller; without it
`migrate_if_needed` returns `NeedsLanguage` and touches nothing. Nothing is ever deleted from ``backups/`` and
``output/`` is never touched. See docs/decisions/0004-modele-v2.md and 0013-modele-multilingue.md.
"""

from __future__ import annotations

import copy
import hashlib
import os
import re
import shutil
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from . import content_languages, model
from .languages import canonical_name, migrate_profile_languages

V1_DATA_KEYS = ("profil", "experiences", "competences", "projets")
LEGACY_ORDER = ("generaliste", "backend", "logiciel", "web")  # the v1 PROFILES: they keep their order
CV_LABELS = {"generaliste": "Généraliste"}  # what the v1 window called the CVs (others: capitalised id)
STAGING = ".migration-v2-staging"  # the v1 -> v2 step
STAGING_V3 = ".migration-v3-staging"  # the v2 -> v3 step
V2_VERSION = 2
RESERVED_V2_KEYS = (
    *model.COMMON_ONLY_KEYS,
    *model.LIBRARY_ONLY_KEYS,
)  # a v2 key of one of these names becomes `<key>_v2`
SLUG_MAX_LENGTH = 40  # leaves room for the "-2" suffixes of colliding names
BACKUP_PREFIX = "migration-v1-"
BACKUP_PREFIX_V2 = "migration-v2-"
V1_PROFILE_KEYS = {
    "nom",
    "localisation",
    "email",
    "telephone",
    "disponibilite",
    "liens",
    "github",
    "langues",
    "formations",
    "recommandations",
    "methode",
    "a_confirmer",
}
V1_VERSION_KEYS = {
    "nom",
    "titre",
    "template",
    "accroche",
    "missions",
    "competences",
    "projets",
    "max_pages",
    "rubriques_visuel",
    "rubriques_ats",
}


class MigrationError(RuntimeError):
    """The migration could not be done; the message is French and the old files are as they were."""


class NeedsLanguageError(MigrationError):
    """A workspace needs the v2 -> v3 step and the caller gave no library code (raised by `ensure_workspace`)."""


@dataclass
class NeedsLanguage:
    """Answer of `migrate_if_needed` when the language of the existing texts must be asked first. Nothing was changed."""

    source: str  # "v1" or "v2": the format of the workspace that was found


@dataclass
class MigrationReport:
    """What a successful migration did (the window shows `message` once)."""

    backup: Path
    moved: dict[str, list[str]] = field(default_factory=dict)  # new file -> the old files it comes from
    notes: list[str] = field(default_factory=list)  # French remarks: warnings, cleanups that were skipped
    library: str = ""  # the code of the library the existing texts went to (v3 step), "" for a v1 -> v2 only report
    earlier_backup: Path | None = None  # the backup of the v1 -> v2 step when a v1 folder went through both

    @property
    def message(self) -> str:
        if not self.library:
            text = (
                "Vos données ont été mises à jour vers le nouveau format. "
                f"Une copie de l’ancien format est dans backups\\{self.backup.name}"
            )
        else:
            text = (
                "Vos données ont été mises à jour vers le nouveau format (une bibliothèque par langue) : tous vos textes "
                f"sont dans la bibliothèque « {content_languages.display_name(self.library)} ». "
                f"Une copie de l’ancien format est dans backups\\{self.backup.name}"
            )
            if self.earlier_backup is not None:
                text += f" (et backups\\{self.earlier_backup.name} pour le tout premier format)"
        return " ".join([text, *self.notes])


# ------------------------------------------------------------------------------------------ conversion


def _mapping(value: Any, where: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise MigrationError(f"{where} : le contenu n’est pas une liste de champs.")
    return value


def _items(value: Any, where: str) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise MigrationError(f"{where} : une liste de fiches est attendue.")
    return value


def _with_id(item: Mapping[str, Any], identifier: str) -> dict:
    """The item with its new id; an `id` the v1 item already had is kept as `id_v1`."""
    rest = dict(item)
    previous = rest.pop("id", None)
    return {**rest, "id": identifier} | ({} if previous is None else {"id_v1": previous})


def _rename_reserved(item: dict, *keys: str) -> dict:
    """A copy where a key of the v1 item that v2 gives a meaning (`masquer_graphique`, `affichage`) is `<key>_v1`."""
    return {(f"{key}_v1" if key in keys else key): value for key, value in item.items()}


def _with_ids(items: list[dict], prefix: str) -> list[dict]:
    return [_with_id(item, f"{prefix}-{number}") for number, item in enumerate(items, start=1)]


def _keep_extras(source: Mapping[str, Any], known: set[str], reserved: set[str]) -> dict:
    """The unknown keys of a v1 document, under the same name (`<name>_v1` when v2 gives that name a meaning)."""
    return {
        (f"{key}_v1" if key in reserved else key): copy.deepcopy(value)
        for key, value in source.items()
        if key not in known
    }


def _legacy_group(group: Any, where: str) -> dict:
    """A skill group as v1 normalised it: legacy `texte` becomes the `elements` list."""
    group = dict(_mapping(group, where))
    if "elements" not in group:
        text = group.pop("texte", "") or ""
        group["elements"] = [item.strip() for item in str(text).split(",") if item.strip()]
    elif isinstance(group["elements"], str):
        group["elements"] = [item.strip() for item in group["elements"].splitlines() if item.strip()]
    if isinstance(group["elements"], list):  # v1 chips are texts, whatever the YAML held
        group["elements"] = [
            item if isinstance(item, str) else str(item) for item in group["elements"] if item is not None
        ]
    return group


def _slug(stem: str) -> str:
    folded = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", folded)[:SLUG_MAX_LENGTH].strip("-") or "cv"
    return f"{slug}-cv" if slug in model.WINDOWS_DEVICE_NAMES else slug


def _ordered_stems(stems) -> list[str]:
    """The version file names in the order of the CV list: the four v1 CVs first, then the others by name."""
    return sorted(
        stems, key=lambda stem: (LEGACY_ORDER.index(stem) if stem in LEGACY_ORDER else len(LEGACY_ORDER), stem)
    )


def _cv_ids(stems) -> dict[str, str]:
    """{version file stem: cv id}: the slug of the name, with `-2`... when two names give the same slug."""
    ids: dict[str, str] = {}
    for stem in _ordered_stems(stems):
        cv_id = _slug(stem)
        while cv_id in ids.values():
            cv_id += "-2"
        ids[stem] = cv_id
    return ids


def convert_v1(v1_docs: Mapping[str, Any]) -> tuple[dict, dict[str, dict], list[str]]:
    """Convert the v1 documents to a v2 model: (profile, {cv_id: cv}, French notes). Pure and deterministic.

    `v1_docs` = {"profil", "experiences", "competences", "projets": the four data documents (a missing optional one
    may be None), "versions": {file stem: version document}}. Legacy forms are normalised as v1 did (competences
    `texte`, `langues` as a text, projects' `masquer_ats`, the default `rubriques_*`); ids are deterministic
    (v1 keys kept, `lie-1`, `for-1`, `lan-1`, `exp-1`, `rec-1`, `ele-1` for the skill chips...); unknown keys are kept under the same name.
    Raises MigrationError (French) for data that cannot be carried over faithfully (for instance a CV that shows
    a mission or project that does not exist).
    """
    notes: list[str] = []
    old = _mapping(copy.deepcopy(v1_docs.get("profil")), "data/profil.yaml")
    if not old:
        raise MigrationError("data/profil.yaml est vide : rien à convertir.")
    before = list(old.get("a_confirmer") or []) if isinstance(old.get("a_confirmer"), list) else []
    language_extras: dict[str, dict] = {}  # the keys of a language the v1 normalisation does not know are kept
    rows = old.get("langues")
    for row in rows if isinstance(rows, list) else []:
        name = str(row.get("nom", row.get("langue", ""))).strip() if isinstance(row, dict) else ""
        if name:
            bucket = language_extras.setdefault(canonical_name(name), {})
            for key, value in row.items():
                if key not in ("nom", "niveau"):
                    bucket.setdefault(key, value)
    migrate_profile_languages(old)
    old["langues"] = [{**item, **language_extras.get(canonical_name(item["nom"]), {})} for item in old["langues"]]
    for removed in [item for item in before if item not in old["a_confirmer"]]:
        notes.append(f"Note retirée de « à confirmer » (obsolète, déjà traitée par la version 1) : {removed}")

    profile: dict[str, Any] = {key: old[key] for key in V1_PROFILE_KEYS if key in old}
    for key in ("liens", "langues", "formations", "recommandations"):
        profile[key] = _items(old.get(key), f"data/profil.yaml / {key}") if key != "langues" else old["langues"]
    profile["liens"] = [_rename_reserved(link, "masquer_graphique") for link in profile["liens"]]
    profile.update(_keep_extras(old, V1_PROFILE_KEYS, set(model.PROFILE_SPEC)))
    for key, prefix in (("liens", "lie"), ("langues", "lan"), ("formations", "for"), ("recommandations", "rec")):
        profile[key] = _with_ids(profile[key], prefix)

    experiences_doc = _mapping(copy.deepcopy(v1_docs.get("experiences")), "data/experiences.yaml")
    experiences: list[dict] = []
    main = _mapping(experiences_doc.get("principale"), "data/experiences.yaml / principale")
    if main:
        main["missions"] = {str(key): text for key, text in _mapping(main.get("missions"), "missions").items()}
        experiences.append(_with_id({**_rename_reserved(main, "affichage"), "affichage": "missions"}, "exp-1"))
    for stage in _items(experiences_doc.get("stages"), "data/experiences.yaml / stages"):
        entry = _with_id(
            {**_rename_reserved(stage, "affichage"), "contrat": "Stage", "affichage": "description"},
            f"exp-{len(experiences) + 1}",
        )
        if stage.get("contrat") not in (None, "", "Stage"):
            entry["contrat_v1"] = stage["contrat"]
        experiences.append(entry)
    profile["experiences"] = experiences
    leftovers = {key: value for key, value in experiences_doc.items() if key not in ("principale", "stages")}
    if leftovers:
        profile["reste_v1"] = {"experiences": leftovers}

    groups = _mapping(copy.deepcopy(v1_docs.get("competences")), "data/competences.yaml")
    profile["competences"] = {}
    for key, group in groups.items():
        if str(key) in profile["competences"]:
            raise MigrationError(f"data/competences.yaml : l’identifiant « {key} » apparaît deux fois.")
        profile["competences"][str(key)] = _legacy_group(group, f"data/competences.yaml / {key}")
    profile["projets"] = {}
    for key, project in _mapping(copy.deepcopy(v1_docs.get("projets")), "data/projets.yaml").items():
        if str(key) in profile["projets"]:
            raise MigrationError(f"data/projets.yaml : l’identifiant « {key} » apparaît deux fois.")
        project = _mapping(project, f"data/projets.yaml / {key}")
        profile["projets"][str(key)] = _rename_reserved(project, "masquer_graphique")

    profile = model.normalise_profile(profile)
    chips = [
        chip
        for group in profile["competences"].values()
        if isinstance(group["elements"], list)
        for chip in group["elements"]
    ]
    for number, chip in enumerate(chips, start=1):  # one counter for the whole profile: a chip id is unique
        chip["id"] = f"ele-{number}"
    cvs: dict[str, dict] = {}
    versions = _mapping(v1_docs.get("versions"), "versions")
    cv_ids = _cv_ids(versions)
    for position, stem in enumerate(cv_ids, start=1):
        where = f"versions/{stem}.yaml"
        version = _mapping(copy.deepcopy(versions[stem]), where)
        cv_id = cv_ids[stem]
        selections = {}
        for key, source, label in (
            ("missions", experiences[0]["missions"] if main else {}, "la mission"),
            ("competences", profile["competences"], "le groupe de compétences"),
            ("projets", profile["projets"], "le projet"),
        ):
            chosen = version.get(key) or []
            if not isinstance(chosen, list):
                raise MigrationError(f"{where} : « {key} » doit être une liste.")
            selections[key] = [str(item) for item in chosen]
            for identifier in selections[key]:
                if identifier not in source:
                    raise MigrationError(f"{where} : {label} « {identifier} » n’existe pas dans les données.")
        cv = {
            "id": cv_id,
            "nom": CV_LABELS.get(stem, stem.capitalize()),
            "ordre": position,
            "titre": version.get("titre"),
            "accroche": version.get("accroche"),
            "template": version.get("template") or "visuel.html",
            "max_pages": 1 if version.get("max_pages") is None else version["max_pages"],
            "experiences": [
                {"id": entry["id"], "missions": selections["missions"] if entry["id"] == "exp-1" and main else []}
                for entry in experiences
            ],
            "competences": selections["competences"],
            "projets": selections["projets"],
            "formations": [item["id"] for item in profile["formations"]],
            "langues": [item["id"] for item in profile["langues"]],
            "formats": {
                "graphique": {"rubriques": version.get("rubriques_visuel", list(model.DEFAULT_GRAPHIC_SECTIONS))},
                "ats": {"rubriques": version.get("rubriques_ats", list(model.DEFAULT_ATS_SECTIONS))},
            },
        }
        if "nom" in version and str(version["nom"]) != stem:
            cv["nom_v1"] = version["nom"]
        cv.update(_keep_extras(version, V1_VERSION_KEYS, set(model.CV_SPEC)))
        cvs[cv_id] = model.normalise_cv(cv)
    try:
        model.validate(profile, cvs)
    except model.ModelError as error:
        raise MigrationError(
            "Les données ne peuvent pas être converties fidèlement. Les fichiers cités ci-dessous portent les noms "
            "du nouveau format : profil.yaml rassemble le dossier data, cvs/<nom>.yaml est versions/<nom>.yaml.\n"
            f"{error}"
        ) from error
    return profile, cvs, notes


def _rename_item_refs(document: dict) -> bool:
    """Rename a `ref` key of a V2 item to `ref_v2` (the V3 model reserves `ref` for translation keys). True if any."""
    items: list[Any] = []
    for key in model.ITEM_SPECS:
        value = document.get(key)
        items += value if isinstance(value, list) else []
    for key in ("competences", "projets"):
        value = document.get(key)
        entries = list(value.values()) if isinstance(value, dict) else []
        items += entries
        items += [
            chip
            for entry in entries
            if isinstance(entry, dict) and isinstance(entry.get("elements"), list)
            for chip in entry["elements"]
        ]
    found = False
    for item in items:
        if isinstance(item, dict) and "ref" in item and "ref_v2" not in item:
            item["ref_v2"] = item.pop("ref")
            found = True
    return found


def convert_v2(
    profile: Mapping[str, Any], cvs: Mapping[str, Mapping[str, Any]], code: str
) -> tuple[model.Workspace, list[str]]:
    """Convert a V2 model to a V3 workspace: (workspace, French notes). Pure and deterministic.

    `profile` and `cvs` are the V2 documents (the composed shape). Common data goes to `profil.yaml`; everything else
    goes into ONE library whose code is `code` (the caller's choice, never guessed); every CV gets `langue: <code>`.
    Ids, selections, appearance, overrides, hidden items, section orders and the order of the CVs are carried over
    untouched; a V2 key that the V3 model reserves is kept as `<key>_v2`. Raises MigrationError when the result is not
    a valid V3 workspace (the V2 data was inconsistent).
    """
    if not model.valid_library_code(code):
        raise MigrationError(f"Le code de langue « {code} » n’est pas valable ({model.LIBRARY_CODE_RULE}).")
    notes: list[str] = []
    document = model.normalise_profile(copy.deepcopy(dict(profile)))
    for key in RESERVED_V2_KEYS:
        if key in document:
            document[f"{key}_v2"] = document.pop(key)
            notes.append(f"La clé « {key} » de votre profil est gardée sous le nom « {key}_v2 ».")
    if _rename_item_refs(document):
        notes.append(
            "Une clé « ref » de vos fiches est gardée sous le nom « ref_v2 » (« ref » a un sens dans le nouveau format)."
        )
    common, library = model.decompose(document, model.new_common(code), model.normalise_library({}, code))
    converted = {}
    for cv_id, cv in cvs.items():
        cv = copy.deepcopy(dict(cv))
        for key in model.RESERVED_CV_KEYS:  # a V2 key of that name never had this meaning: it is kept, renamed
            if key in cv:
                cv[f"{key}_v2"] = cv.pop(key)
                notes.append(f"La clé « {key} » du CV « {cv_id} » est gardée sous le nom « {key}_v2 ».")
        if "langue_v2" in cv:
            notes.append(f"La clé « langue » du CV « {cv_id} » est gardée sous le nom « langue_v2 ».")
        converted[cv_id] = model.normalise_cv({**cv, "langue": code})
    workspace = model.Workspace(common, {code: library}, converted)
    found = model.check_workspace(workspace)
    if found:
        raise MigrationError(
            "Les données ne peuvent pas être converties fidèlement vers le format à bibliothèques par langue. "
            "Les fichiers cités ci-dessous portent les noms du nouveau format : profil.yaml (données communes) et "
            f"bibliotheques/{code}.yaml (vos textes) viennent de l’ancien profil.yaml.\n" + "\n".join(found)
        )
    return workspace, notes


# ----------------------------------------------------------------------------------- the V2 files (older format)


def _v2_profile_text(profile: Mapping[str, Any]) -> str:
    return model.dumps({**profile, "format_version": V2_VERSION})


def _v2_cv_text(cv: Mapping[str, Any]) -> str:
    return model.dumps({**{key: value for key, value in cv.items() if key != "langue"}, "format_version": V2_VERSION})


def _write_v2(folder: Path, profile: Mapping[str, Any], cvs: Mapping[str, Mapping[str, Any]]) -> None:
    """Write a V2 workspace (the staging area of the v1 step): profil.yaml and cvs/<id>.yaml in format 2."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / model.CVS_DIR).mkdir(exist_ok=True)
    (folder / model.PROFILE_FILE).write_bytes(_v2_profile_text(profile).encode("utf-8"))
    for cv_id, cv in cvs.items():
        (folder / model.CVS_DIR / f"{cv_id}.yaml").write_bytes(_v2_cv_text(cv).encode("utf-8"))


def _load_yaml(path: Path, root: Path) -> dict:
    name = path.relative_to(root).as_posix()
    try:
        document = yaml.safe_load(path.read_bytes())
    except OSError as error:
        raise MigrationError(f"Le fichier {name} est illisible : {error}") from error
    except yaml.YAMLError as error:
        raise MigrationError(f"Le fichier {name} est illisible : il {model.yaml_problem(error)}") from error
    if not isinstance(document, dict):
        raise MigrationError(f"Le fichier {name} doit contenir une liste de champs.")
    return document


def read_v2(root: Path) -> tuple[dict, dict[str, dict], int]:
    """The V2 documents of a workspace: (profile, {cv_id: cv} in list order, how many CV files are already in the V3
    format). The CV files of a v2 -> v3 run that was interrupted are read too: they only differ by `langue`."""
    root = Path(root)
    profile_path = root / model.PROFILE_FILE
    document = _load_yaml(profile_path, root)
    if document.get("format_version") != V2_VERSION:
        raise MigrationError(
            "Le fichier profil.yaml n’est pas dans l’ancien format (2) : il ne peut pas être converti."
        )
    profile = model.normalise_profile(document)
    folder = root / model.CVS_DIR
    loaded, converted = [], 0
    for path in sorted(folder.glob("*.yaml")) if folder.is_dir() else []:
        if not model.valid_cv_id(path.stem):
            raise MigrationError(
                f"{model.CVS_DIR}/{path.stem}.yaml : le nom du fichier est invalide ({model.CV_ID_RULE}) ; "
                "renommez-le ou déplacez-le."
            )
        cv_document = _load_yaml(path, root)
        if cv_document.get("format_version") not in (V2_VERSION, model.FORMAT_VERSION):
            raise MigrationError(f"Le fichier {model.CVS_DIR}/{path.name} n’indique pas un format connu.")
        converted += cv_document.get("format_version") == model.FORMAT_VERSION
        cv_document.setdefault("id", path.stem)
        if cv_document["format_version"] == V2_VERSION and "langue" in cv_document:  # a V2 key of that name: kept
            cv_document["langue_v2"] = cv_document.pop("langue")
        cv = model.normalise_cv(cv_document)
        if cv["id"] != path.stem:
            raise MigrationError(f"{model.CVS_DIR}/{path.name} : « id » ({cv['id']!r}) doit être le nom du fichier.")
        loaded.append(cv)
    ordered = sorted(loaded, key=lambda cv: (cv["ordre"], cv["id"]))
    return profile, {cv["id"]: {**cv, "langue": ""} for cv in ordered}, converted


# ------------------------------------------------------------------------------------------- files


def is_v1(root: Path) -> bool:
    """True for a workspace that still has the v1 layout (`data/profil.yaml`)."""
    return (Path(root) / "data" / "profil.yaml").is_file()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_v1(root: Path) -> dict[str, Any]:
    """The v1 documents of a workspace, as `convert_v1` wants them (a missing optional file is None)."""
    root = Path(root)

    def load(path: Path) -> Any:
        try:
            return yaml.safe_load(path.read_bytes())
        except OSError as error:
            raise MigrationError(f"Le fichier {path.relative_to(root).as_posix()} est illisible : {error}") from error
        except yaml.YAMLError as error:
            name = path.relative_to(root).as_posix()
            raise MigrationError(f"Le fichier {name} est illisible : il {model.yaml_problem(error)}") from error

    docs: dict[str, Any] = {}
    for key in V1_DATA_KEYS:
        path = root / "data" / f"{key}.yaml"
        docs[key] = load(path) if path.is_file() else None
    folder = root / "versions"
    docs["versions"] = {path.stem: load(path) for path in sorted(folder.glob("*.yaml"))} if folder.is_dir() else {}
    return docs


def _v1_files(root: Path) -> list[Path]:
    """The v1 files this migration owns (and removes once they are safe): data/<4>.yaml and versions/*.yaml."""
    files = [root / "data" / f"{key}.yaml" for key in V1_DATA_KEYS]
    folder = root / "versions"
    files += sorted(folder.glob("*.yaml")) if folder.is_dir() else []
    return [path for path in files if path.is_file()]


def _backup(root: Path, prefix: str = BACKUP_PREFIX, sources: tuple[str, ...] | None = None) -> Path:
    """Copy `sources` (names under `root`) to backups/<prefix><stamp>/ and verify every file by hash. By default the v1
    files: data/, versions/ and styles/theme.css."""
    names = sources if sources is not None else ("data", "versions", "styles/theme.css")
    base = root / "backups"
    name = prefix + datetime.now().strftime("%Y%m%d-%H%M%S")
    destination = base / name
    counter = 1
    while destination.exists():
        counter += 1
        destination = base / f"{name}-{counter}"
    try:
        base.mkdir(exist_ok=True)
        destination.mkdir()
        for source in (root / part for part in names):
            paths = sorted(source.rglob("*")) if source.is_dir() else [source] if source.is_file() else []
            for path in paths:
                target = destination / path.relative_to(root)
                if path.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
                if not target.is_file() or _sha256(target) != _sha256(path):
                    raise MigrationError(f"la copie de {path.relative_to(root).as_posix()} diffère de l’original")
    except (OSError, MigrationError) as error:
        partial = f" ; elle est incomplète dans {destination}" if destination.exists() else ""
        raise MigrationError(
            f"La copie de sécurité de vos données n’a pas pu être faite ({error}){partial}. "
            "Vos fichiers n’ont pas été modifiés : la mise à jour est annulée."
        ) from error
    return destination


def _swap_in(root: Path, staging: Path, backup: Path) -> None:
    """Move the staged v2 files into place: `cvs/` first, `profil.yaml` last (the commit point)."""
    if not (staging / model.PROFILE_FILE).is_file() or not (staging / model.CVS_DIR).is_dir():
        raise MigrationError("Les fichiers préparés ont disparu (une autre instance de l’application ?).")
    aside = backup / "v2-ecarte"  # whatever an earlier interrupted run left is kept, never deleted
    live_cvs = root / model.CVS_DIR
    if live_cvs.exists():
        aside.mkdir(exist_ok=True)
        os.replace(live_cvs, aside / model.CVS_DIR)
    live_profile = root / model.PROFILE_FILE
    if live_profile.exists():
        aside.mkdir(exist_ok=True)
        shutil.copy2(live_profile, aside / model.PROFILE_FILE)
    os.replace(staging / model.CVS_DIR, live_cvs)
    os.replace(staging / model.PROFILE_FILE, live_profile)


def _undo_swap(root: Path, staging: Path, backup: Path) -> None:
    """Best effort: take the staged files back out of the workspace so that it is the v1 workspace again, and
    put back the `cvs/` that was set aside."""
    for name in (model.PROFILE_FILE, model.CVS_DIR):
        try:
            if (root / name).exists() and not (staging / name).exists():
                os.replace(root / name, staging / name)
        except OSError:
            pass  # a leftover is set aside by the next run
    try:
        aside = backup / "v2-ecarte" / model.CVS_DIR
        if aside.exists() and not (root / model.CVS_DIR).exists():
            os.replace(aside, root / model.CVS_DIR)
    except OSError:
        pass  # it stays in the backup


def _same_v2(read: tuple[dict, dict[str, dict], int], expected: tuple[Mapping[str, Any], Mapping[str, Any]]) -> bool:
    """True when the V2 files that were read hold exactly the profile and the CVs (same order) that were built."""
    profile, cvs, _ = read
    return profile == expected[0] and list(cvs.items()) == list(expected[1].items())


def _remove_v1(root: Path, backups: list[Path]) -> list[str]:
    """Remove the v1 files that a backup holds identically; the remarks list what was kept and why."""
    notes = []
    files = _v1_files(root)
    for path in sorted(files, key=lambda item: item.name == "profil.yaml"):  # data/profil.yaml last
        relative = path.relative_to(root)
        if not any((b / relative).is_file() and _sha256(b / relative) == _sha256(path) for b in backups):
            notes.append(f"{relative.as_posix()} n’a pas été supprimé : il diffère de la copie de sécurité.")
            continue
        try:
            path.unlink()
        except OSError as error:
            notes.append(f"{relative.as_posix()} n’a pas pu être supprimé ({error}) : il peut être effacé à la main.")
    for folder in (root / "versions", root / "data"):
        try:
            folder.rmdir()
        except OSError:
            pass  # not empty (a file the migration does not own) or locked: left alone
    return notes


def _migrate(root: Path) -> MigrationReport:
    """The v1 -> v2 step."""
    for name in ("data", "versions", "styles"):  # a link would make the backup and the clean-up leave the workspace
        folder = root / name
        isjunction = getattr(os.path, "isjunction", None)  # Python 3.12+; older: symlinks only
        if folder.is_symlink() or (isjunction is not None and isjunction(folder)):
            raise MigrationError(
                f"Le dossier {name} est un raccourci (lien) vers un autre emplacement : il ne peut pas être converti "
                "sans risque. Vos fichiers n’ont pas été modifiés : la mise à jour est annulée."
            )
    try:  # data that cannot be converted is refused before anything is written, not even a backup
        planned = convert_v1(read_v1(root))
    except MigrationError as error:
        raise MigrationError(f"{error}\nVos fichiers n’ont pas été modifiés : la mise à jour est annulée.") from error
    backup = _backup(root)
    staging = root / STAGING
    try:
        profile, cvs, notes = convert_v1(read_v1(root))
        if (profile, cvs) != planned[:2]:
            raise MigrationError("Vos fichiers ont changé pendant la mise à jour.")
        shutil.rmtree(staging, ignore_errors=True)
        _write_v2(staging, profile, cvs)  # (the CVs have no `langue` yet: that is the v3 step)
        staged = (profile, cvs)
        if not _same_v2(read_v2(staging), staged):
            raise MigrationError("Les fichiers préparés ne correspondent pas aux données d’origine.")
        try:
            _swap_in(root, staging, backup)
            if not _same_v2(read_v2(root), staged):
                raise MigrationError("Les fichiers installés ne correspondent pas aux données d’origine.")
        except Exception:  # a hard crash (not an Exception) leaves the leftovers that the next run sets aside
            _undo_swap(root, staging, backup)
            raise
    except Exception as error:
        shutil.rmtree(staging, ignore_errors=True)
        detail = str(error) if isinstance(error, (MigrationError, OSError)) else f"{type(error).__name__} : {error}"
        raise MigrationError(
            "La mise à jour de vos données vers le nouveau format a échoué ; vos fichiers n’ont pas été modifiés. "
            f"Une copie de sécurité est dans {backup}.\nDétail : {detail}"
        ) from error
    shutil.rmtree(staging, ignore_errors=True)
    moved = {
        model.PROFILE_FILE: [f"data/{key}.yaml" for key in V1_DATA_KEYS if (root / "data" / f"{key}.yaml").is_file()]
    }
    for stem, cv_id in _cv_ids(path.stem for path in _v1_files(root) if path.parent.name == "versions").items():
        moved[f"{model.CVS_DIR}/{cv_id}.yaml"] = [f"versions/{stem}.yaml"]
    notes += _remove_v1(root, [backup])
    return MigrationReport(backup=backup, moved=moved, notes=notes)


# ------------------------------------------------------------------------------------- the v2 -> v3 step


def _refuse_links(root: Path, names: tuple[str, ...]) -> None:
    for name in names:  # a link would make the backup and the clean-up leave the workspace
        folder = root / name
        isjunction = getattr(os.path, "isjunction", None)  # Python 3.12+; older: symlinks only
        if folder.is_symlink() or (isjunction is not None and isjunction(folder)):
            raise MigrationError(
                f"Le dossier {name} est un raccourci (lien) vers un autre emplacement : il ne peut pas être converti "
                "sans risque. Vos fichiers n’ont pas été modifiés : la mise à jour est annulée."
            )


def _swap_in_v3(root: Path, staging: Path, backup: Path) -> None:
    """Put the staged V3 files in place. Every move is atomic and every intermediate state is read again by a later
    run: `bibliotheques/` first (a V2 workspace ignores it), the CV files one by one (V2 and V3 ones read alike),
    `profil.yaml` last (the commit point)."""
    if not (staging / model.PROFILE_FILE).is_file() or not (staging / model.LIBRARIES_DIR).is_dir():
        raise MigrationError("Les fichiers préparés ont disparu (une autre instance de l’application ?).")
    aside = backup / "v3-ecarte"  # what an earlier interrupted run left is kept, never deleted
    live_libraries = root / model.LIBRARIES_DIR
    if live_libraries.exists():
        aside.mkdir(exist_ok=True)
        os.replace(live_libraries, aside / model.LIBRARIES_DIR)
    os.replace(staging / model.LIBRARIES_DIR, live_libraries)
    (root / model.CVS_DIR).mkdir(exist_ok=True)
    for path in sorted((staging / model.CVS_DIR).glob("*.yaml")):
        os.replace(path, root / model.CVS_DIR / path.name)
    os.replace(staging / model.PROFILE_FILE, root / model.PROFILE_FILE)


def _undo_swap_v3(root: Path, backup: Path) -> None:
    """Best effort after a failure: the V2 files come back from the verified copy, `bibliotheques/` is set aside."""
    try:
        for path in [backup / model.PROFILE_FILE, *sorted((backup / model.CVS_DIR).glob("*.yaml"))]:
            target = root / path.relative_to(backup)
            if not target.is_file() or target.read_bytes() != path.read_bytes():
                shutil.copy2(path, target)
        libraries = root / model.LIBRARIES_DIR
        if libraries.exists():
            (backup / "v3-ecarte").mkdir(exist_ok=True)
            os.replace(libraries, backup / "v3-ecarte" / model.LIBRARIES_DIR)
    except OSError:
        pass  # the next run reads whatever is there again; the verified copy holds the originals


def _migrate_v3(root: Path, code: str) -> MigrationReport:
    """The v2 -> v3 step: the existing texts go into the library `code`."""
    _refuse_links(root, (model.CVS_DIR, "images", "styles"))
    try:  # data that cannot be converted is refused before anything is written, not even a backup
        profile, cvs, already = read_v2(root)
        planned, notes = convert_v2(profile, cvs, code)
    except MigrationError as error:
        raise MigrationError(f"{error}\nVos fichiers n’ont pas été modifiés : la mise à jour est annulée.") from error
    backup = _backup(root, BACKUP_PREFIX_V2, (model.PROFILE_FILE, model.CVS_DIR, "images", "styles/theme.css"))
    staging = root / STAGING_V3
    try:
        again = read_v2(root)
        if convert_v2(again[0], again[1], code)[0] != planned:
            raise MigrationError("Vos fichiers ont changé pendant la mise à jour.")
        shutil.rmtree(staging, ignore_errors=True)
        saved = model.save_workspace(staging, planned)
        (staging / model.CVS_DIR).mkdir(exist_ok=True)  # no CV at all: an empty `cvs/` still moves in
        if saved != planned or model.load_workspace(staging) != saved:
            raise MigrationError("Les fichiers préparés ne correspondent pas aux données d’origine.")
        try:
            _swap_in_v3(root, staging, backup)
            if model.load_workspace(root) != saved:
                raise MigrationError("Les fichiers installés ne correspondent pas aux données d’origine.")
        except Exception:  # a hard crash (not an Exception) leaves intermediate states that the next run reads again
            _undo_swap_v3(root, backup)
            raise
    except Exception as error:
        shutil.rmtree(staging, ignore_errors=True)
        detail = str(error) if isinstance(error, (MigrationError, OSError)) else f"{type(error).__name__} : {error}"
        raise MigrationError(
            "La mise à jour de vos données vers le nouveau format a échoué ; vos fichiers n’ont pas été modifiés. "
            f"Une copie de sécurité est dans {backup}.\nDétail : {detail}"
        ) from error
    shutil.rmtree(staging, ignore_errors=True)
    if already:
        notes.append(
            "Une mise à jour précédente avait été interrompue : la copie des fichiers d’origine est la plus ancienne "
            "des dossiers backups\\migration-v2-…"
        )
    moved = {
        model.PROFILE_FILE: [model.PROFILE_FILE],
        f"{model.LIBRARIES_DIR}/{code}.yaml": [model.PROFILE_FILE],
        **{f"{model.CVS_DIR}/{cv_id}.yaml": [f"{model.CVS_DIR}/{cv_id}.yaml"] for cv_id in planned.cvs},
    }
    return MigrationReport(backup=backup, moved=moved, notes=notes, library=code)


def _dry_run(root: Path, source: str) -> None:
    """Before the user is asked anything: the same conversions in memory, so that data that cannot be converted is
    reported now, not after a question. Nothing is written."""
    try:
        if source == "v1":
            _refuse_links(root, ("data", "versions", "styles"))
            profile, cvs, _ = convert_v1(read_v1(root))
        else:
            _refuse_links(root, (model.CVS_DIR, "images", "styles"))
            profile, cvs, _ = read_v2(root)
        convert_v2(profile, cvs, content_languages.DEFAULT_CODE)
    except MigrationError as error:
        raise MigrationError(f"{error}\nVos fichiers n’ont pas été modifiés : la mise à jour est annulée.") from error


migrate_v1_to_v2 = _migrate  # the two steps are public: `migrate_if_needed` chains them, tests and tools run one
migrate_v2_to_v3 = _migrate_v3


def _profile_format(root: Path) -> int | None:
    """The `format_version` of `profil.yaml` (None when there is none). A file that cannot be read, has no format or
    comes from a NEWER format counts as being in the current one: nothing is converted or replaced, and opening it
    gives the French message that names the problem (damaged YAML, "mettez l’application à jour")."""
    path = root / model.PROFILE_FILE
    if not path.exists():
        return None
    try:
        model.read_document(path, model.PROFILE_FILE)
    except model.OldFormatError as error:
        return error.version
    except model.ModelError:
        pass
    return model.FORMAT_VERSION


def migrate_if_needed(root: Path, library_code: str | None = None) -> MigrationReport | NeedsLanguage | None:
    """Bring a workspace to the current format when it is older; None when there is nothing to do.

    A v1 folder (`data/`, `versions/`) is converted to v2 and then to v3, a v2 folder to v3. The v3 step needs
    `library_code`, the language of the existing texts: it is the caller's answer to the question asked to the user and
    is NEVER guessed. Without it, a workspace that needs the step is not touched and `NeedsLanguage` is returned.

    A `profil.yaml` in the current format always wins: a root that has one is never converted again, even when v1
    files are still there (an earlier run committed and then could not remove a locked file, or the user came back from
    an older version); those files are only cleaned up, and only the ones a backup holds identically. When that file
    cannot be read or was written by a newer format, the error is raised (French, nothing written): an older file must
    never replace what the user has edited since. Without `profil.yaml`, the v1 files win. Raises MigrationError
    (French) and leaves the old files as they were when anything fails.
    """
    root = Path(root)
    version = _profile_format(root)
    if version == model.FORMAT_VERSION:
        for leftover in (STAGING, STAGING_V3):  # a run killed after its commit leaves its staging folder behind
            shutil.rmtree(root / leftover, ignore_errors=True)
        if _v1_files(root):
            try:
                model.load_workspace(root)
            except model.FormatVersionError:
                raise
            except model.ModelError as error:
                raise model.ModelError(
                    f"{error}\nDes fichiers de l’ancien format (data, versions) sont encore présents : ils n’ont pas "
                    "remplacé vos fichiers actuels. Rien n’a été modifié."
                ) from error
            backups = sorted((root / "backups").glob(f"{BACKUP_PREFIX}*"), reverse=True)
            _remove_v1(root, [path for path in backups if path.is_dir()])
        return None
    if version is None:
        if is_v1(root):
            if library_code is None:
                _dry_run(root, "v1")
                return NeedsLanguage("v1")
            first = _migrate(root)
            try:
                second = _migrate_v3(root, library_code)
            except MigrationError as error:
                raise MigrationError(
                    f"Vos données de l’ancien format ont été converties une première fois (copie : {first.backup}) ; "
                    f"la dernière étape a échoué.\n{error}"
                ) from error
            lineage = {  # each new file -> the v1 files it comes from (through the v2 file of the first step)
                name: [origin for source in sources for origin in first.moved.get(source, [source])]
                for name, sources in second.moved.items()
            }
            return MigrationReport(
                backup=second.backup,
                moved=lineage,
                notes=[*first.notes, *second.notes],
                library=library_code,
                earlier_backup=first.backup,
            )
        if _v1_files(root) and not (root / model.CVS_DIR).exists():  # never seed a fictional CV next to real data
            raise MigrationError(
                "Le dossier contient des fichiers de l’ancien format (data, versions) mais pas data/profil.yaml : "
                "ils ne peuvent pas être convertis. Rien n’a été modifié ; remettez data/profil.yaml, ou déplacez ces "
                "fichiers pour repartir d’un dossier vide."
            )
        return None
    if version != V2_VERSION:
        raise MigrationError(
            f"Le fichier profil.yaml est dans le format {version}, que cette version ne sait pas convertir. "
            "Rien n’a été modifié."
        )
    if library_code is None:
        _dry_run(root, "v2")
        return NeedsLanguage("v2")
    report = _migrate_v3(root, library_code)
    if _v1_files(root):  # v1 leftovers next to a v2 profile: only the ones a backup holds identically go
        backups = sorted((root / "backups").glob(f"{BACKUP_PREFIX}*"), reverse=True)
        report.notes += _remove_v1(root, [path for path in backups if path.is_dir()])
    return report
