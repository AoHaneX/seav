"""Put a parsed template into the profile: what an import adds, skips, replaces (pure, no Qt, no network, ADR 0011).

`build` never touches the profile it is given: it returns the profile as it would be, validated, with the list of what
changes. The window applies the result as one ordinary, undoable edit; if the result is not valid nothing happens.
"""

from __future__ import annotations

import copy
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from . import model, progress
from .profile_markdown import IDENTITY, SECTION_BY_KEY, SECTIONS

ADD, REPLACE = "add", "replace"


class ImportRefused(ValueError):
    """The result of the import is not a valid profile; the message is French and nothing was changed."""


def key(text: Any) -> str:
    """How two texts are compared to find a duplicate: no accents, no case, one kind of space, apostrophe and dash."""
    text = unicodedata.normalize("NFKD", str(text or "").replace("’", "'"))
    text = "".join(char for char in text if not unicodedata.combining(char)).casefold()
    text = re.sub(r"[‐‑‒–—−]", "-", text)
    return re.sub(r"\s+", " ", text).strip()


# The identity of an item of each list: two items with the same key are the same item.
KEYS: dict[str, Callable[[Mapping[str, Any]], tuple[str, ...]]] = {
    "liens": lambda i: (key(i["label"]), key(i["url"]).rstrip("/")),
    "langues": lambda i: (key(i["nom"]),),
    "formations": lambda i: (key(i["titre"]), key(i["organisme"]), key(i["periode"])),
    "experiences": lambda i: (key(i["poste"]), key(i["entreprise"]), key(i["periode"])),
    "competences": lambda i: (key(i["titre"]),),
    "projets": lambda i: (key(i["nom"]),),
    "certifications": lambda i: (key(i["titre"]), key(i["organisme"])),
    "centres_interet": lambda i: (key(i["texte"]),),
    "competences_transversales": lambda i: (key(i["texte"]),),
    "complements": lambda i: (key(i["titre"]), key(i["texte"])),
}
LABELS = {  # how an item is named on screen
    "liens": lambda i: i["label"],
    "langues": lambda i: f"{i['nom']} ({i['niveau']})" if i["niveau"] else i["nom"],
    "formations": lambda i: i["titre"],
    "experiences": lambda i: f"{i['poste']} — {i['entreprise']}" if i["entreprise"] else i["poste"],
    "competences": lambda i: f"{i['titre']} ({len(i['elements'])})",
    "projets": lambda i: i["nom"],
    "certifications": lambda i: i["titre"],
    "centres_interet": lambda i: i["texte"],
    "competences_transversales": lambda i: i["texte"],
    "complements": lambda i: i["titre"] or i["texte"],
}
CONTENT = {  # the fields of an item that the file fills (the ones an existing item may take when it is kept)
    "liens": ("url",),
    "langues": ("niveau",),
    "formations": ("detail",),
    "experiences": ("contrat", "description"),
    "certifications": ("date", "url"),
    "projets": ("type", "description", "stack", "url"),
    "complements": ("texte",),
}


@dataclass
class SectionOutcome:
    key: str
    title: str
    new: list[str] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    kept: list[str] = field(
        default_factory=list
    )  # REPLACE: already there, kept (with its id, so the CVs still show it)
    skipped: list[str] = field(default_factory=list)  # left out because of « Ne pas importer les éléments à confirmer »
    before: int = 0
    after: int = 0
    replaced: bool = False

    @property
    def touched(self) -> bool:
        return bool(self.new or self.duplicates or self.removed or self.notes or self.kept or self.skipped)


@dataclass
class Outcome:
    profile: dict[str, Any]
    sections: list[SectionOutcome]
    changed: bool
    mode: str

    @property
    def added(self) -> int:
        return sum(len(section.new) for section in self.sections)

    @property
    def removed(self) -> int:
        return sum(len(section.removed) for section in self.sections)

    def lines(self) -> list[str]:
        """What will happen, per section, in French."""
        out: list[str] = []
        for section in self.sections:
            if not section.touched:
                continue
            out.append(section.title)
            out += [f"  Nouveau : {text}" for text in section.new]
            out += [f"  Déjà dans votre profil, ignoré : {text}" for text in section.duplicates]
            out += [f"  Déjà présent, gardé avec ses réglages : {text}" for text in section.kept]
            out += [f"  Conservé tel quel : {text}" for text in section.notes]
            out += [f"  Non importé (à confirmer) : {text}" for text in section.skipped]
            out += [f"  Retiré de votre profil : {text}" for text in section.removed]
        return out or ["Rien à ajouter : tout ce que contient le fichier est déjà dans votre profil."]

    def replace_warning(self) -> str:
        """The sentence list of the confirmation of « Remplacer mon profil »."""
        rows = [
            f"- {section.title} : {section.before} actuel(s) remplacé(s) par {section.after} du fichier"
            + (f" ({len(section.removed)} retiré(s))" if section.removed else "")
            for section in self.sections
            if section.replaced
        ]
        rows += [
            f"- {section.title} : les champs remplis du fichier remplacent les vôtres"
            for section in self.sections
            if section.key == IDENTITY and section.new
        ]
        return "\n".join(rows)


def _pairs(profile: Mapping[str, Any], name: str) -> list[tuple[str, dict[str, Any]]]:
    value = profile[name]
    return list(value.items()) if isinstance(value, dict) else [(item["id"], item) for item in value]


def _store(profile: dict[str, Any], name: str, pairs: list[tuple[str, dict[str, Any]]]) -> None:
    profile[name] = dict(pairs) if isinstance(profile[name], dict) else [item for _, item in pairs]


def build(
    profile: Mapping[str, Any],
    draft: Mapping[str, Any],
    flags: Mapping[str, Mapping[int, list[str]]] | None = None,
    mode: str = ADD,
    skip_confirm: bool = False,
    reserved: Mapping[str, Iterable[str]] | None = None,
) -> Outcome:
    """The profile after importing `draft` (see `profile_markdown.parse`), without touching `profile`.

    ADD appends what is new and never changes an existing text. REPLACE puts the file's items instead of the current
    ones in every section the file fills (a section the file leaves empty is kept); an item that is still there keeps
    its id, so the CVs keep showing it. A field the file leaves empty never erases an existing one.
    `reserved` holds ids that must not come back (deleted in this session). Raises `ImportRefused`.
    """
    flags = flags or {}
    original = model.ensure_ids(model.normalise_profile(copy.deepcopy(dict(profile))))
    result = copy.deepcopy(original)
    taken = model.used_ids(result)
    for kind, identifiers in (reserved or {}).items():
        taken.setdefault(kind, set()).update(identifiers)

    def new_id(kind: str) -> str:
        identifier = model.new_id(kind, taken[kind])
        taken[kind].add(identifier)
        return identifier

    replace = mode == REPLACE
    outcomes = [SectionOutcome(section.key, section.title) for section in SECTIONS]
    by_key = {outcome.key: outcome for outcome in outcomes}
    confirm_lines: list[str] = []

    # identity: only the fields the file fills ; an existing text is only replaced in REPLACE mode
    identity = by_key[IDENTITY]
    marked = flags.get(IDENTITY, {}).get(0, [])
    example = progress.starter_example()
    for fld in SECTION_BY_KEY[IDENTITY].fields:
        value = str(draft.get(fld.key) or "").strip()
        if not value:
            continue
        if skip_confirm and fld.label in marked:
            identity.skipped.append(fld.label)
            continue
        if fld.label in marked:
            confirm_lines.append(f"Identité : {fld.label}")
        current = str(result.get(fld.key) or "").strip()
        if key(current) == key(value):
            continue
        # A text left over from the starter example is not the user's: the file replaces it even when adding.
        placeholder = bool(current) and key(current) == key(example.get(fld.key))
        if not current or replace or placeholder:
            result[fld.key] = value
            identity.new.append(f"{fld.label} : {value}")
            if current:
                identity.removed.append(f"{fld.label} : {current} (remplacé)")
        else:
            identity.notes.append(f"{fld.label} : « {current} » (le fichier propose « {value} »)")
    identity.replaced = replace and bool(identity.new)

    def make(name: str, item: Mapping[str, Any]) -> tuple[str, dict[str, Any]]:
        if name == "competences":
            return new_id("competence"), {
                "titre": item["titre"],
                "elements": [{"id": new_id("element"), "texte": text} for text in item["elements"]],
            }
        if name == "projets":
            return new_id("projet"), {
                **copy.deepcopy(model.PROJECT_SPEC),
                **{k: item[k] for k in model.PROJECT_SPEC if k in item},
            }
        item = {"texte": item} if isinstance(item, str) else item
        identifier = new_id(model.LIST_KINDS[name])
        base = model.blank_item(name, identifier)
        base.update({k: v for k, v in item.items() if k in base and k not in ("id", "missions")})
        if name == "experiences":
            base["missions"] = {new_id("mission"): text for text in item["missions"]}
        return identifier, base

    def refresh(name: str, old: dict[str, Any], item: Mapping[str, Any]) -> None:
        """A kept item takes what the file fills in (REPLACE): ids of its missions and chips stay when the text does."""
        for field_name in CONTENT.get(name, ()):
            if item.get(field_name):
                old[field_name] = item[field_name]
        if name == "experiences":
            old["affichage"] = item["affichage"]
            known = {key(text): mission for mission, text in old["missions"].items()}
            old["missions"] = {known.get(key(text)) or new_id("mission"): text for text in item["missions"]}
        elif name == "competences":
            known = {key(chip["texte"]): chip["id"] for chip in old["elements"]}
            old["elements"] = [
                {"id": known.get(key(text)) or new_id("element"), "texte": text} for text in item["elements"]
            ]

    for section in SECTIONS[1:]:
        name, outcome = section.key, by_key[section.key]
        wanted: list[tuple[int, Any]] = []
        for index, item in enumerate(draft.get(name) or []):
            title = _label(name, item)
            marked = flags.get(name, {}).get(index, [])
            if skip_confirm and marked:
                outcome.skipped.append(title)
            else:
                wanted.append((index, item))
                if marked:
                    confirm_lines.append(f"{section.title} : {title} ({', '.join(marked)})")
        if not wanted:
            continue
        old = _pairs(result, name)
        outcome.before = len(old)
        out = list(old) if not replace else []
        index_of = KEYS[name]
        known = {index_of(item): (identifier, item) for identifier, item in reversed(old)}  # the first of a kind wins
        seen: set[tuple[str, ...]] = set(known) if not replace else set()
        for _, item in wanted:
            item_key = _draft_key(name, item)
            title = _label(name, item)
            if item_key in seen:
                if not (name == "competences" and not replace and _add_chips(out, item_key, item, new_id, outcome)):
                    outcome.duplicates.append(title)
                continue
            seen.add(item_key)
            if replace and item_key in known:
                identifier, kept = known[item_key]
                kept = copy.deepcopy(kept)
                refresh(name, kept, item)
                out.append((identifier, kept))
                outcome.kept.append(title)
            else:
                out.append(make(name, item))
                outcome.new.append(title)
        if replace:
            kept_ids = {identifier for identifier, _ in out}
            outcome.removed = [LABELS[name](item) for identifier, item in old if identifier not in kept_ids]
            outcome.replaced = True
        outcome.after = len(out)
        _store(result, name, out)

    lines = result["a_confirmer"] if isinstance(result.get("a_confirmer"), list) else []
    result["a_confirmer"] = lines + [
        f"{text} : à confirmer (import du modèle)"
        for text in confirm_lines
        if f"{text} : à confirmer (import du modèle)" not in lines
    ]
    result = model.normalise_profile(result)
    try:
        model.validate(result, {})
    except model.ModelError as error:
        raise ImportRefused(f"Le profil obtenu ne serait pas valide : {error}") from error
    return Outcome(result, outcomes, result != original, mode)


def _draft_key(name: str, item: Mapping[str, Any]) -> tuple[str, ...]:
    return KEYS[name](_as_model(name, item))


def _as_model(name: str, item: Any) -> dict[str, Any]:
    """A draft item as the fields `KEYS` and `LABELS` read (interests are plain strings in the draft)."""
    if isinstance(item, str):
        return {"texte": item}
    defaults = {
        "organisme": "",
        "periode": "",
        "entreprise": "",
        "texte": "",
        "elements": [],
        "niveau": "",
        "titre": "",
        "url": "",
        "label": "",
        "nom": "",
    }
    return {**defaults, **item}


def _label(name: str, item: Any) -> str:
    return LABELS[name](_as_model(name, item))


def _add_chips(
    out: list[tuple[str, dict[str, Any]]],
    group_key: tuple[str, ...],
    item: Mapping[str, Any],
    new_id: Callable[[str], str],
    outcome: SectionOutcome,
) -> bool:
    """A skill group that exists already: the chips of the file it does not have yet are appended to it."""
    added = False
    for _, group in out:
        if KEYS["competences"](group) == group_key:
            have = {key(chip["texte"]) for chip in group["elements"]}
            for text in item["elements"]:
                if key(text) not in have:
                    have.add(key(text))
                    group["elements"].append({"id": new_id("element"), "texte": text})
                    outcome.new.append(f"{text} (dans « {group['titre']} »)")
                    added = True
            break
    return added
