"""The items of a library as the local API sees them: kinds, fields, lookup by id, add, update, remove, move (no Qt).

Everything works on a COMPOSED profile (`model.compose`): one dict that holds the common data and the library of one
language. A function here changes the dict it is given in place and returns what it did; callers work on a copy and
decide what to keep. Ids are never typed by a user: `model.new_id` makes them, and they never change.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from . import model

MAX_TEXT = 4000  # characters of one field: far above any CV line, far below a runaway paste


@dataclass(frozen=True)
class Kind:
    name: str  # what the API calls it
    key: str  # the profile list or dict that holds it ("experiences"); the parent's for a child kind
    id_kind: str  # key of `model.ID_PREFIXES`
    fields: tuple[str, ...]  # the text fields an assistant may write (`id` never)
    label: tuple[str, ...]  # fields that name an item on screen, in order
    parent: str | None = None  # "experience" for a mission, "competence" for a chip
    selection: str | None = None  # key of a CV selection that can choose it (a mission or a chip: its parent's)
    flags: tuple[str, ...] = ()  # boolean fields
    field: str | None = None  # for an item of a sub-list (`model.SUBLISTS`): the field of its parent that holds it


def _kind(name: str, key: str, id_kind: str, spec: Mapping[str, Any], label: tuple[str, ...], **more: Any) -> Kind:
    fields = tuple(k for k, v in spec.items() if k != "id" and not isinstance(v, (bool, list, dict)))
    flags = tuple(k for k, v in spec.items() if isinstance(v, bool))
    return Kind(name, key, id_kind, fields, label, flags=flags, **more)


KINDS: dict[str, Kind] = {
    kind.name: kind
    for kind in (
        _kind("lien", "liens", "lien", model.LINK_SPEC, ("label",), selection="liens"),
        _kind("langue", "langues", "langue", model.LANGUAGE_SPEC, ("nom",), selection="langues"),
        _kind(
            "formation", "formations", "formation", model.EDUCATION_SPEC, ("titre", "organisme"), selection="formations"
        ),
        _kind(
            "experience",
            "experiences",
            "experience",
            model.EXPERIENCE_SPEC,
            ("poste", "entreprise"),
            selection="experiences",
        ),
        Kind("mission", "experiences", "mission", ("texte",), ("texte",), parent="experience", selection="experiences"),
        Kind("competence", "competences", "competence", ("titre",), ("titre",), selection="competences"),
        Kind(
            "pastille", "competences", "element", ("texte",), ("texte",), parent="competence", selection="competences"
        ),
        _kind("projet", "projets", "projet", model.PROJECT_SPEC, ("nom",), selection="projets"),
        _kind(
            "certification",
            "certifications",
            "certification",
            model.CERTIFICATION_SPEC,
            ("titre", "organisme"),
            selection="certifications",
        ),
        _kind("interet", "centres_interet", "interet", model.INTEREST_SPEC, ("texte",), selection="centres_interet"),
        _kind(
            "transversale",
            "competences_transversales",
            "transversale",
            model.TRANSVERSAL_SPEC,
            ("texte",),
            selection="competences_transversales",
        ),
        _kind(
            "complement",
            "complements",
            "complement",
            model.COMPLEMENT_SPEC,
            ("titre", "texte"),
            selection="complements",
        ),
        _kind("recommandation", "recommandations", "recommandation", model.RECOMMENDATION_SPEC, ("auteur", "citation")),
    )
}
PARENT_OF_LIST = {
    "experiences": "experience",
    "formations": "formation",
    "projets": "projet",
    "certifications": "certification",
}
for _key, _fields in model.SUBLISTS.items():  # "formation.acquis": an item of the sub-list `acquis` of a formation
    for _field in _fields:
        _spec = model.sublist_spec(_key, _field)
        _name = f"{PARENT_OF_LIST[_key]}.{_field}"
        KINDS[_name] = Kind(
            _name,
            _key,
            "sous",
            tuple(k for k in _spec if k != "id"),
            ("texte",),
            parent=PARENT_OF_LIST[_key],
            selection=model.SUBLIST_SELECTIONS[_key],
            field=_field,
        )
SUB_KINDS = {(kind.parent, kind.field): kind for kind in KINDS.values() if kind.field}
URL_FIELDS = {"url", "github"}
STRICT_URL_KINDS = {"certification"}  # the others accept the softer rule of the older formats (`model.address_problem`)


class ItemError(ValueError):
    """An item operation that cannot be done; the message is French and says what to change."""

    def __init__(self, message: str, code: str = "invalid_input") -> None:
        super().__init__(message)
        self.code = code


@dataclass
class Located:
    """One item found in a profile: its kind, id, the live dict (or text holder) and its parent's id."""

    kind: Kind
    id: str
    parent: str | None
    holder: Any  # the dict of the item; for a mission, the missions dict of its experience

    def texts(self) -> dict[str, str]:
        if self.kind.name == "mission":
            return {"texte": str(self.holder[self.id])}
        return {name: str(self.holder.get(name, "")) for name in self.kind.fields if self.holder.get(name, "") != ""}

    def label(self) -> str:
        parts = [str(self.texts().get(name, "")).strip() for name in self.kind.label]
        text = " — ".join(part for part in parts if part)
        return text if len(text) <= 80 else text[:79].rstrip() + "…"


def iter_items(profile: Mapping[str, Any]) -> Iterator[Located]:
    """Every item of the profile, kind by kind, in profile order (missions and chips after their parent)."""
    for kind in KINDS.values():
        if kind.parent:
            continue
        entries = profile.get(kind.key)
        if kind.name == "competence" and isinstance(entries, dict):
            for identifier, group in entries.items():
                yield Located(kind, identifier, None, group)
                for chip in group.get("elements", ()):
                    yield Located(KINDS["pastille"], chip["id"], identifier, chip)
        elif kind.name == "projet" and isinstance(entries, dict):
            for identifier, project in entries.items():
                yield Located(kind, identifier, None, project)
                yield from _sub_items(kind, identifier, project)
        elif isinstance(entries, list):
            for item in entries:
                yield Located(kind, item["id"], None, item)
                if kind.name == "experience":
                    for mission in item["missions"]:
                        yield Located(KINDS["mission"], mission, item["id"], item["missions"])
                yield from _sub_items(kind, item["id"], item)


def _sub_items(parent: Kind, identifier: str, holder: Mapping[str, Any]) -> Iterator[Located]:
    """The items of the sub-lists of one item (after its missions), list after list."""
    if parent.key in model.SUBLISTS:
        for field, item in model.sub_items(holder, parent.key):
            yield Located(SUB_KINDS[(parent.name, field)], item["id"], identifier, item)


def index(profile: Mapping[str, Any]) -> dict[str, Located]:
    """Every item by id (the first one when an id is used twice: see `duplicates`)."""
    found: dict[str, Located] = {}
    for item in iter_items(profile):
        found.setdefault(item.id, item)
    return found


def duplicates(profile: Mapping[str, Any]) -> list[str]:
    """Ids used by more than one item. New ids never clash (`model.new_id`), a hand-edited file may."""
    seen: set[str] = set()
    twice: list[str] = []
    for item in iter_items(profile):
        if item.id in seen and item.id not in twice:
            twice.append(item.id)
        seen.add(item.id)
    return twice


def find(profile: Mapping[str, Any], identifier: str) -> Located | None:
    return index(profile).get(identifier)


def get(profile: Mapping[str, Any], identifier: str) -> Located:
    found = find(profile, identifier)
    if found is None:
        raise ItemError(f"Aucun élément « {identifier} » dans cette bibliothèque.", "not_found")
    if identifier in duplicates(profile):
        raise ItemError(
            f"L’identifiant « {identifier} » est utilisé par plusieurs éléments de cette bibliothèque : "
            "il faut d’abord corriger le fichier (Mon profil).",
            "ambiguous",
        )
    return found


def describe(found: Located) -> dict[str, Any]:
    """The item as the API shows it: kind, id, parent, label and its fields."""
    out: dict[str, Any] = {"id": found.id, "kind": found.kind.name, "label": found.label(), **found.texts()}
    for name in found.kind.flags:
        out[name] = bool(found.holder.get(name))
    if found.parent:
        out["parent"] = found.parent
    if found.kind.name == "experience":
        out["missions"] = [{"id": key, "texte": text} for key, text in found.holder["missions"].items()]
    elif found.kind.name == "competence":
        out["pastilles"] = [{"id": chip["id"], "texte": chip["texte"]} for chip in found.holder["elements"]]
    if found.kind.key in model.SUBLISTS and not found.kind.parent:
        for field in model.SUBLISTS[found.kind.key]:
            rows = [item for name, item in model.sub_items(found.holder, found.kind.key) if name == field]
            if rows:
                out[field] = [{k: v for k, v in row.items() if v != ""} for row in rows]
    return out


# ------------------------------------------------------------------------------------------------ validation


def clean_fields(kind: Kind, fields: Mapping[str, Any]) -> dict[str, Any]:
    """The fields of an add or an update, checked and trimmed. Raises ItemError (French) naming the field."""
    allowed = {*kind.fields, *kind.flags}
    if kind.name == "experience":
        allowed |= {"missions"}
    if kind.name == "competence":
        allowed |= {"pastilles"}
    if not kind.parent and kind.key in model.SUBLISTS:
        allowed |= {field for field in model.SUBLISTS[kind.key] if field != "liens"}  # (the links: one by one)
    unknown = sorted(set(fields) - allowed)
    if unknown:
        raise ItemError(
            f"« {kind.name} » n’a pas de champ {', '.join(unknown)} (champs : {', '.join(sorted(allowed))})."
        )
    clean: dict[str, Any] = {}
    for name, value in fields.items():
        if name in kind.flags:
            if not isinstance(value, bool):
                raise ItemError(f"« {name} » doit être vrai ou faux.")
            clean[name] = value
        elif name in ("missions", "pastilles") or name in model.SUBLISTS.get(kind.key, ()):
            if not isinstance(value, list) or not all(isinstance(text, str) for text in value):
                raise ItemError(f"« {name} » doit être une liste de textes.")
            clean[name] = [" ".join(text.split()) for text in value if text.strip()]
        else:
            if not isinstance(value, str):
                raise ItemError(f"« {name} » doit être un texte.")
            text = value.strip()
            if len(text) > MAX_TEXT:
                raise ItemError(f"« {name} » est trop long ({MAX_TEXT} caractères au plus).")
            if name == "affichage" and text not in model.DISPLAYS:
                raise ItemError(f"« affichage » doit être {' ou '.join(model.DISPLAYS)}.")
            if name in URL_FIELDS and text:
                reason = model.url_problem(text) if kind.name in STRICT_URL_KINDS else model.address_problem(text)
                if reason:
                    raise ItemError(f"« {name} » : {reason}")
            clean[name] = text
    return clean


def _taken(profile: Mapping[str, Any]) -> dict[str, set[str]]:
    return model.used_ids(profile)


def _new_id(profile: Mapping[str, Any], kind: Kind, taken: dict[str, set[str]]) -> str:
    identifier = model.new_id(kind.id_kind, taken[kind.id_kind])
    taken[kind.id_kind].add(identifier)
    return identifier


# ------------------------------------------------------------------------------------------------ changes


def add(
    profile: dict[str, Any],
    kind_name: str,
    fields: Mapping[str, Any],
    parent: str | None = None,
    position: int | None = None,
) -> Located:
    """Add an item (in place) and return it. A mission needs its experience, a chip its skill group (`parent`)."""
    kind = KINDS.get(kind_name)
    if kind is None:
        raise ItemError(f"Genre d’élément inconnu : {kind_name} (au choix : {', '.join(KINDS)}).")
    clean = clean_fields(kind, fields)
    taken = _taken(profile)
    if kind.parent:
        owner = get(profile, parent or "")
        if owner.kind.name != kind.parent:
            raise ItemError(f"Une {kind.name} se rattache à un élément de genre « {kind.parent} » (parent).")
        if not clean.get("texte"):
            raise ItemError(f"Un élément de genre « {kind.name} » a besoin d’un texte.")
        identifier = _new_id(profile, kind, taken)
        if kind.field:
            if kind.name.endswith(".liens") and not clean.get("url"):
                raise ItemError("Un lien a besoin d’un « texte » (son libellé) et d’une « url ».")
            sub_list = owner.holder.setdefault(kind.field, [])
            sub_list.insert(
                position if position is not None else len(sub_list),
                {**model.sublist_spec(kind.key, kind.field), **clean, "id": identifier},
            )
        elif kind.name == "mission":
            missions = owner.holder["missions"]
            _insert(missions, identifier, clean["texte"], position)
        else:
            chips = owner.holder["elements"]
            chips.insert(position if position is not None else len(chips), {"id": identifier, "texte": clean["texte"]})
        return get(profile, identifier)
    if parent:
        raise ItemError(f"Un élément de genre « {kind.name} » n’a pas de parent.")
    main = kind.label[0]
    if kind.name != "competence" and not clean.get(main) and not (kind.name == "complement" and clean.get("texte")):
        raise ItemError(f"Il faut au moins le champ « {main} ».")
    if kind.name == "competence" and not clean.get("titre"):
        raise ItemError("Il faut le champ « titre » (la catégorie).")
    identifier = _new_id(profile, kind, taken)
    subs = {field: clean.pop(field) for field in model.SUBLISTS.get(kind.key, ()) if field in clean}
    if kind.name == "competence":
        chips = [
            {"id": _new_id(profile, KINDS["pastille"], taken), "texte": text} for text in clean.get("pastilles", [])
        ]
        _insert(profile["competences"], identifier, {"titre": clean["titre"], "elements": chips}, position)
    elif kind.name == "projet":
        project = {**model.PROJECT_SPEC, **{k: v for k, v in clean.items()}}
        _add_subs(profile, kind, project, subs, taken)
        _insert(profile["projets"], identifier, project, position)
    else:
        item = model.blank_item(kind.key, identifier)
        item.update({k: v for k, v in clean.items() if k not in ("missions",)})
        if kind.name == "experience":
            item["missions"] = {_new_id(profile, KINDS["mission"], taken): text for text in clean.get("missions", [])}
        _add_subs(profile, kind, item, subs, taken)
        entries = profile[kind.key]
        entries.insert(position if position is not None else len(entries), item)
    return get(profile, identifier)


def _add_subs(profile: Mapping[str, Any], kind: Kind, holder: dict, subs: Mapping[str, list[str]], taken: Any) -> None:
    """Give a new item the sub-lists it was created with (lists of texts)."""
    for field, texts in subs.items():
        if texts:
            sub_kind = SUB_KINDS[(kind.name, field)]
            holder[field] = [{"id": _new_id(profile, sub_kind, taken), "texte": text} for text in texts]


def _insert(container: dict[str, Any], key: str, value: Any, position: int | None) -> None:
    """Insert into a dict at a position (dicts keep their order, and the order is the one the user sees)."""
    items = list(container.items())
    items.insert(position if position is not None else len(items), (key, value))
    container.clear()
    container.update(items)


def update(profile: dict[str, Any], identifier: str, fields: Mapping[str, Any]) -> dict[str, tuple[str, str]]:
    """Change fields of an item (in place); returns {field: (before, after)} for what really changed."""
    found = get(profile, identifier)
    clean = clean_fields(found.kind, fields)
    changes: dict[str, tuple[str, str]] = {}
    for name, value in clean.items():
        if name in ("missions", "pastilles") or name in model.SUBLISTS.get(found.kind.key, ()):
            raise ItemError(f"« {name} » se modifie élément par élément (genre « {name.rstrip('s')} »).")
        before = found.holder[found.id] if found.kind.name == "mission" else found.holder.get(name, "")
        if before == value:
            continue
        if found.kind.name == "mission":
            found.holder[found.id] = value
        else:
            found.holder[name] = value
        changes[name] = (
            before if isinstance(before, str) else str(before),
            value if isinstance(value, str) else str(value),
        )
    return changes


def remove(profile: dict[str, Any], identifier: str) -> Located:
    """Take an item out of the library (in place), with its missions or chips; returns what was removed."""
    found = get(profile, identifier)
    if found.kind.field:
        owner = get(profile, found.parent or "").holder
        owner[found.kind.field] = [item for item in owner[found.kind.field] if item["id"] != found.id]
        if not owner[found.kind.field]:
            del owner[found.kind.field]  # a sub-list with no item is not written
    elif found.kind.name == "mission":
        del found.holder[found.id]
    elif found.kind.name == "pastille":
        found.holder["elements"][:] = [chip for chip in found.holder["elements"] if chip["id"] != found.id]
    elif found.kind.name in ("competence", "projet"):
        del profile[found.kind.key][found.id]
    else:
        profile[found.kind.key][:] = [item for item in profile[found.kind.key] if item["id"] != found.id]
    return found


def move(profile: dict[str, Any], identifier: str, position: int) -> int:
    """Put an item at `position` (0 = first; beyond the end = last) among its siblings; returns the final position."""
    found = get(profile, identifier)
    if found.kind.field:
        items = get(profile, found.parent or "").holder[found.kind.field]
        index = next(i for i, item in enumerate(items) if item["id"] == identifier)
        position = max(0, min(position, len(items) - 1))
        items.insert(position, items.pop(index))
        return position
    if found.kind.name == "mission":
        container: Any = profile_experience(profile, found.parent)["missions"]
        items = list(container.items())
        index = next(i for i, (key, _) in enumerate(items) if key == identifier)
    elif found.kind.name in ("competence", "projet"):
        container = profile[found.kind.key]
        items = list(container.items())
        index = next(i for i, (key, _) in enumerate(items) if key == identifier)
    elif found.kind.name == "pastille":
        items = found.holder["elements"]
        index = next(i for i, chip in enumerate(items) if chip["id"] == identifier)
        position = max(0, min(position, len(items) - 1))
        items.insert(position, items.pop(index))
        return position
    else:
        items = profile[found.kind.key]
        index = next(i for i, item in enumerate(items) if item["id"] == identifier)
        position = max(0, min(position, len(items) - 1))
        items.insert(position, items.pop(index))
        return position
    position = max(0, min(position, len(items) - 1))
    items.insert(position, items.pop(index))
    container.clear()
    container.update(items)
    return position


def profile_experience(profile: Mapping[str, Any], identifier: str | None) -> dict[str, Any]:
    for item in profile["experiences"]:
        if item["id"] == identifier:
            return item
    raise ItemError(f"Aucune expérience « {identifier} ».", "not_found")
