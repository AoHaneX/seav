"""Find what may still be shipped example data in a workspace, and remove it on request (pure, no Qt, ADR 0012).

Detection is deliberately narrow. A profile item (an experience with its missions, a formation, a skill group with its
chips, a project, a link, a language...) or a whole CV is a candidate only when the hash of its full normalised content is
the hash of an item of the shipped demonstration data. Normalisation only folds case, spaces and typographic characters;
two texts that merely look alike never match, and nothing partial matches. The result is "maybe examples": the caller
shows it and the user decides; nothing here deletes anything by itself.

A CV is compared by what it says and what it selects: its text fields and the content of the example items it selects.
What it selects from the user's own items is ignored for the comparison (a CV of the demonstration that received new
items from an import is still that CV) and is listed as `extras`, because removing the CV would lose that selection.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from . import cv_manager, model, workspace

PREFERENCES_FILE = "exemples-ecartes.yaml"  # in the workspace folder; not part of the data package (ADR 0012)
FIELD_KEYS = ("nom", "localisation", "email", "telephone", "disponibilite", "github", "methode")
FIELD_LABELS = {
    "nom": "Nom",
    "localisation": "Ville",
    "email": "E-mail",
    "telephone": "Téléphone",
    "disponibilite": "Disponibilité",
    "github": "GitHub",
    "methode": "Façon de travailler",
}
# (kind, group title in the dialog, singular noun), in screen order.
KINDS = (
    ("champ", "Coordonnées et textes", "texte"),
    ("liens", "Liens", "lien"),
    ("experiences", "Expériences", "expérience"),
    ("formations", "Formations", "formation"),
    ("competences", "Groupes de compétences", "groupe de compétences"),
    ("langues", "Langues", "langue"),
    ("projets", "Projets", "projet"),
    ("certifications", "Certifications", "certification"),
    ("centres_interet", "Centres d’intérêt", "centre d’intérêt"),
    ("competences_transversales", "Compétences transversales", "compétence transversale"),
    ("complements", "Compléments", "complément"),
    ("recommandations", "Recommandations", "recommandation"),
    ("a_confirmer", "Points à confirmer", "point à confirmer"),
    ("cv", "CV d’exemple", "CV"),
)
GROUPS = {kind: title for kind, title, _ in KINDS}
NOUNS = {kind: noun for kind, _, noun in KINDS}
LIST_KINDS = tuple(model.LIST_KINDS)  # the profile lists whose items carry an `id`
SELECTION_KEYS = ("competences", "projets", "formations", "langues", *model.OPTIONAL_REFERENCES)  # of a CV
GENERIC_KINDS = frozenset({"langues"})  # "Français, langue maternelle" is the example and also a very common truth

_TYPOGRAPHY = str.maketrans(
    {"’": "'", "‘": "'", "“": '"', "”": '"', "«": '"', "»": '"', "–": "-", "—": "-", "−": "-", "…": "..."}
)


def _fold(value: Any) -> Any:
    """Every string folded (NFKC, typographic characters, case, spaces); the structure is kept."""
    if isinstance(value, str):
        return " ".join(unicodedata.normalize("NFKC", value).translate(_TYPOGRAPHY).casefold().split())
    if isinstance(value, Mapping):
        return {str(key): _fold(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_fold(item) for item in value]
    return value


def _hash(kind: str, content: Any) -> str:
    text = json.dumps(_fold(content), sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return f"{kind}:{hashlib.sha256(text.encode('utf-8')).hexdigest()[:32]}"


def _content(kind: str, item: Mapping[str, Any]) -> Any:
    """What makes an item what it is: all its fields but its internal identifiers (ids, dict keys, mission keys)."""
    if kind == "competences":
        return {
            "titre": item.get("titre", ""),
            "elements": [chip.get("texte", "") for chip in item.get("elements", ())],
        }
    content = {key: value for key, value in item.items() if key != "id"}
    if kind == "experiences":
        content["missions"] = list((item.get("missions") or {}).values())
    return content


@dataclass(frozen=True)
class Candidate:
    """Something that may be an example. `key` locates it (an id, a dict key, a field name, an index)."""

    kind: str
    key: str
    label: str
    digest: str
    lines: tuple[str, ...] = ()  # what it contains, for the preview
    extras: tuple[str, ...] = ()  # a CV only: what it selects that is not an example

    @property
    def ref(self) -> str:
        return f"{self.kind}/{self.key}"


def _short(text: Any, limit: int = 70) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _label(kind: str, item: Any) -> str:
    if kind == "a_confirmer":
        return _short(item)
    parts: tuple[Any, ...]
    if kind == "experiences":
        parts = (item.get("poste"), item.get("entreprise"))
    elif kind in ("formations", "certifications"):
        parts = (item.get("titre"), item.get("organisme"))
    elif kind == "competences":
        parts = (item.get("titre"),)
    elif kind == "langues":
        parts = (item.get("nom"), item.get("niveau"))
    elif kind == "projets":
        parts = (item.get("nom"),)
    elif kind == "liens":
        parts = (item.get("label"), item.get("url"))
    elif kind == "recommandations":
        parts = (item.get("auteur"), item.get("citation"))
    else:
        parts = (item.get("titre"), item.get("texte"))
    return _short(" · ".join(str(part).strip() for part in parts if str(part or "").strip())) or NOUNS[kind]


def _lines(kind: str, item: Any) -> tuple[str, ...]:
    if kind == "experiences":
        return tuple(_short(text, 90) for text in (item.get("missions") or {}).values()) or (
            _short(item.get("description"), 90),
        )
    if kind == "competences":
        return (", ".join(chip["texte"] for chip in item.get("elements", ())),)
    if kind in ("projets", "formations"):
        return (_short(item.get("description") or item.get("detail"), 90),)
    return ()


def _items(profile: Mapping[str, Any]) -> list[tuple[str, str, Any]]:
    """Every item of the profile as (kind, key, item) in screen order; the fields and the to-confirm list included."""
    found: list[tuple[str, str, Any]] = [("champ", key, profile.get(key, "")) for key in FIELD_KEYS]
    for kind, _, _ in KINDS:
        if kind in ("champ", "cv", "a_confirmer"):
            continue
        source = profile.get(kind)
        if isinstance(source, Mapping):
            found += [(kind, str(key), item) for key, item in source.items() if isinstance(item, Mapping)]
        else:
            found += [(kind, str(item.get("id", "")), item) for item in source or () if isinstance(item, Mapping)]
    found += [("a_confirmer", str(index), text) for index, text in enumerate(profile.get("a_confirmer") or ())]
    return found


def _item_digest(kind: str, key: str, item: Any) -> str:
    if kind == "champ":
        return _hash(kind, [key, item])
    if kind == "a_confirmer":
        return _hash(kind, item)
    return _hash(kind, _content(kind, item))


def _item_digests(profile: Mapping[str, Any]) -> dict[tuple[str, str], str]:
    """{(kind, key): digest} of the non-empty items (an empty field or item is never an example)."""
    return {
        (kind, key): _item_digest(kind, key, item)
        for kind, key, item in _items(profile)
        if (item if kind in ("champ", "a_confirmer") else any(_content(kind, item).values())) and str(item).strip()
    }


# ------------------------------------------------------------------------------------------------ the CVs


def _signature(cv: Mapping[str, Any], digests: Mapping[tuple[str, str], str], keep: frozenset[str]) -> tuple[Any, list]:
    """What a CV says: its text fields and, for each selection, the digests of the selected items that are in `keep`.
    Returns (signature, the selected items that are not in `keep`)."""
    extras: list[tuple[str, str]] = []

    def pick(kind: str, key: str) -> str | None:
        digest = digests.get((kind, key))
        if digest in keep:
            return digest
        extras.append((kind, key))
        return None

    def select(scope: Mapping[str, Any]) -> dict[str, Any]:
        found: dict[str, Any] = {}
        for entry_key, value in scope.items():
            if entry_key == "experiences":
                rows = []
                for entry in value:
                    digest = pick("experiences", entry["id"])
                    if digest is not None:
                        rows.append([digest, list(entry["missions"])])
                found[entry_key] = rows
            elif entry_key in SELECTION_KEYS:
                found[entry_key] = [d for d in (pick(entry_key, i) for i in value) if d is not None]
            else:
                found[entry_key] = copy.deepcopy(value)
        return found

    body = {key: value for key, value in cv.items() if key not in ("ordre", "formats")}
    signature: dict[str, Any] = select(body)
    signature["formats"] = {
        name: select(own) if isinstance(own, Mapping) else own for name, own in (cv.get("formats") or {}).items()
    }
    return signature, extras


def _mission_texts(profile: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    return {item["id"]: dict(item["missions"]) for item in profile.get("experiences", ())}


def _texted(cv: Mapping[str, Any], profile: Mapping[str, Any]) -> dict[str, Any]:
    """The CV with its mission keys replaced by mission texts (keys are internal; texts are what is compared)."""
    texts = _mission_texts(profile)
    result = copy.deepcopy(dict(cv))
    for scope in (result, *result.get("formats", {}).values()):
        if isinstance(scope, dict) and isinstance(scope.get("experiences"), list):
            for entry in scope["experiences"]:
                entry["missions"] = [texts.get(entry["id"], {}).get(mission, mission) for mission in entry["missions"]]
    return result


def _cv_digest(cv: Mapping[str, Any], profile: Mapping[str, Any], keep: frozenset[str]) -> tuple[str, list]:
    digests = _item_digests(profile)
    # the selections name items by id or key: give them the digest-based names of `_signature`
    index = {(kind, key): digest for (kind, key), digest in digests.items()}
    signature, extras = _signature(_texted(cv, profile), index, keep)
    return _hash("cv", signature), extras


@cache
def demo_data() -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """The shipped demonstration profile and CVs, read once (never modified: copy before use)."""
    return model.load_model(workspace.DEMO)


@cache
def _demo_digests() -> frozenset[str]:
    profile, _ = demo_data()
    return frozenset(_item_digests(profile).values())


@cache
def demo_cv_digests() -> frozenset[str]:
    profile, cvs = demo_data()
    keep = _demo_digests()
    return frozenset(_cv_digest(cv, profile, keep)[0] for cv in cvs.values())


# ------------------------------------------------------------------------------------------------ detection


@dataclass(frozen=True)
class Findings:
    candidates: tuple[Candidate, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.candidates)

    @property
    def significant(self) -> bool:
        """True when there is more than a very common item (a language such as "Français") : worth a notice."""
        return any(candidate.kind not in GENERIC_KINDS for candidate in self.candidates)

    def by_kind(self) -> list[tuple[str, list[Candidate]]]:
        return [
            (kind, rows) for kind, _, _ in KINDS if (rows := [c for c in self.candidates if c.kind == kind])
        ]  # fmt: skip

    def count(self) -> int:
        return len(self.candidates)


def detect(
    profile: Mapping[str, Any],
    cvs: Mapping[str, Mapping[str, Any]],
    dismissed: frozenset[str] | set[str] = frozenset(),
) -> Findings:
    """What may be an example in `profile` and `cvs` (normalised), without the digests in `dismissed`."""
    shipped = _demo_digests()
    digests = _item_digests(profile)
    found: list[Candidate] = []
    for kind, key, item in _items(profile):
        digest = digests.get((kind, key))
        if digest is None or digest not in shipped or digest in dismissed:
            continue
        label = f"{FIELD_LABELS[key]} : {_short(item)}" if kind == "champ" else _label(kind, item)
        found.append(Candidate(kind, key, label, digest, () if kind == "champ" else _lines(kind, item)))
    for cv_id, cv in cvs.items():
        digest, extras = _cv_digest(cv, profile, shipped)
        if digest in demo_cv_digests() and digest not in dismissed:
            found.append(
                Candidate(
                    "cv", cv_id, cv_manager.display_name(cv), digest, (), tuple(_selected_labels(profile, extras))
                )
            )
    return Findings(tuple(found))


def _selected_labels(profile: Mapping[str, Any], extras: list[tuple[str, str]]) -> list[str]:
    labels = {(kind, key): _label(kind, item) for kind, key, item in _items(profile) if kind not in ("champ",)}
    return list(dict.fromkeys(labels.get(pair, pair[1]) for pair in extras))


# ------------------------------------------------------------------------------------------------ cleaning


@dataclass
class Plan:
    """What `plan` would do: the result, and what to tell the user before they confirm."""

    profile: dict[str, Any]
    cvs: dict[str, dict[str, Any]]
    count: int = 0
    removed: list[tuple[str, str]] = field(default_factory=list)  # (group title, label) of every profile item removed
    removed_cvs: list[str] = field(default_factory=list)  # names of the CVs removed
    lost: dict[str, list[str]] = field(default_factory=dict)  # name of a CV kept -> what it will no longer show
    lost_with_cv: dict[str, list[str]] = field(default_factory=dict)  # name of a CV removed -> its own items lost
    blank_cv: str = ""  # name of the empty CV created because every CV was removed


def plan(
    profile: Mapping[str, Any],
    cvs: Mapping[str, Mapping[str, Any]],
    findings: Findings,
    selected: set[str],
) -> Plan:
    """The profile and CVs once the candidates whose `ref` is in `selected` are removed, CVs made to agree with the
    profile (`model.propagate`), and the description of the change. Arguments are untouched; the result is validated
    (ModelError otherwise)."""
    old = model.normalise_profile(copy.deepcopy(dict(profile)))
    new = copy.deepcopy(old)
    chosen = [c for c in findings.candidates if c.ref in selected]
    result = Plan(new, {})
    removed_keys: dict[str, set[str]] = {}
    for candidate in chosen:
        if candidate.kind != "cv":
            removed_keys.setdefault(candidate.kind, set()).add(candidate.key)
            result.removed.append((GROUPS[candidate.kind], candidate.label))
    for kind, keys in removed_keys.items():
        if kind == "champ":
            for key in keys:
                new[key] = ""
        elif kind == "a_confirmer":
            new[kind] = [text for index, text in enumerate(new[kind]) if str(index) not in keys]
        elif isinstance(new[kind], dict):
            new[kind] = {key: item for key, item in new[kind].items() if key not in keys}
        else:
            new[kind] = [item for item in new[kind] if item["id"] not in keys]
    gone_cvs = {c.key for c in chosen if c.kind == "cv"}
    kept = {cv_id: copy.deepcopy(dict(cv)) for cv_id, cv in cvs.items() if cv_id not in gone_cvs}
    result.removed_cvs = [cv_manager.display_name(cvs[cv_id]) for cv_id in cvs if cv_id in gone_cvs]
    for candidate in chosen:
        if candidate.kind == "cv":
            result.lost_with_cv[candidate.label] = list(candidate.extras)
    if not kept:
        name = "Mon CV"
        language = next((str(cv.get("langue", "")) for cv in cvs.values()), "")  # the CVs of a window share it
        blank = cv_manager.blank_cv(new, cv_manager.new_id(name, set(cvs)), name, 1, language)
        blank["titre"] = ""
        kept = {blank["id"]: blank}
        result.blank_cv = name
    result.cvs = model.propagate(new, cv_manager.renumbered(kept), old)  # (all CVs share the one language)
    result.cvs = {cv_id: model.normalise_cv(cv) for cv_id, cv in result.cvs.items()}
    result.lost = _lost(old, removed_keys, kept, cvs)
    result.count = len(chosen)
    model.validate(new, result.cvs)
    return result


def _lost(
    old: Mapping[str, Any],
    removed: Mapping[str, set[str]],
    kept: Mapping[str, Mapping[str, Any]],
    original: Mapping[str, Mapping[str, Any]],
) -> dict[str, list[str]]:
    """For each CV kept, the labels of the removed items it showed (an optional list that is absent showed them all)."""
    labels = {
        (kind, key): _label(kind, item) for kind, key, item in _items(old) if kind not in ("champ", "a_confirmer")
    }
    lost: dict[str, list[str]] = {}
    for cv_id, cv in kept.items():
        found: list[str] = []
        for scope in (cv, *cv["formats"].values()):
            for kind in ("experiences", *SELECTION_KEYS):
                if kind not in scope:
                    if kind in model.OPTIONAL_REFERENCES and kind in removed:
                        found += [labels[(kind, key)] for key in removed[kind] if (kind, key) in labels]
                    continue
                shown = [entry["id"] for entry in scope[kind]] if kind == "experiences" else scope[kind]
                found += [
                    labels[(kind, key)] for key in shown if key in removed.get(kind, ()) and (kind, key) in labels
                ]
        if found:
            lost[cv_manager.display_name(original.get(cv_id, cv))] = list(dict.fromkeys(found))
    return lost


# ------------------------------------------------------------------------------------------------ preferences


def load_dismissed(root: Path) -> frozenset[str]:
    """The digests the user said are their own data ("Ce sont mes données"); anything odd in the file is ignored."""
    try:
        document = yaml.safe_load((Path(root) / PREFERENCES_FILE).read_bytes())
    except (OSError, yaml.YAMLError):
        return frozenset()
    rows = document.get("ecartes") if isinstance(document, dict) else None
    return frozenset(row for row in rows or () if isinstance(row, str) and re.fullmatch(r"[a-z_]+:[0-9a-f]{32}", row))


def save_dismissed(root: Path, digests: frozenset[str] | set[str]) -> None:
    """Write the preference file atomically (a temporary file next to it, then a replace)."""
    document = {"format_version": 1, "ecartes": sorted(digests)}
    model.write_text(Path(root) / PREFERENCES_FILE, yaml.safe_dump(document, sort_keys=False, allow_unicode=True))
