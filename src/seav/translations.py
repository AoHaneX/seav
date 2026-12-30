"""Correspondences between the versions of an element in the libraries of a workspace (ADR 0018, no Qt).

Two items of two libraries are versions of the same element when they carry the same `ref` (the optional key the model
already allowed, ADR 0013) and are of the same kind. A `ref` is only a name for the link (`tr-1`, `tr-2`…): it says
nothing about which language is the source. Nothing is ever translated, copied or synchronised by itself: every function
here is called by an explicit action of the user (or of an assistant that was asked), changes only what it names, and
leaves the texts of the other versions alone.

Everything works on the library documents (`ws.libraries[code]`, the dicts of `bibliotheques/<code>.yaml`), in place;
callers work on a copy and decide what to keep, like `itemkinds`. A missing link, a version « à traduire » or « à
confirmer » (the `suivi` of the library) are different things: a link may exist whatever the state of the text.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from . import itemkinds, model, suivi

KINDS = tuple(
    name for name, kind in itemkinds.KINDS.items() if kind.parent is None and name not in ("lien", "langue")
)  # what can have versions: not the links (shared by every language), nor the languages spoken, nor a mission or a chip
CARD_KINDS = ("experience", "formation", "competence", "projet", "certification", "complement", "recommandation")
REF_PATTERN = re.compile(r"tr-(\d+)")
OK, TO_TRANSLATE, TO_CONFIRM, MISSING = "ok", suivi.TO_TRANSLATE, suivi.PENDING, "missing"


class TranslationError(ValueError):
    """A correspondence that cannot be made; the message is French and says what to do instead."""

    def __init__(self, message: str, code: str = "invalid_input") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Version:
    """The version of an element in one library: where it is, how it reads, and the state of its text."""

    code: str
    id: str
    label: str
    state: str  # OK, TO_TRANSLATE or TO_CONFIRM


@dataclass(frozen=True)
class Row:
    """An element of a library and its versions in the other libraries (None: no version there yet)."""

    id: str
    kind: str
    label: str
    state: str
    versions: dict[str, Version | None]


def ref_of(found: itemkinds.Located) -> str:
    value = found.holder.get("ref") if found.kind.parent is None else None
    return value if isinstance(value, str) else ""


def _linkable(library: Mapping[str, Any]) -> Iterator[itemkinds.Located]:
    for found in itemkinds.iter_items(library):
        if found.kind.name in KINDS:
            yield found


def _state(library: Mapping[str, Any], identifier: str) -> str:
    return suivi.status_of(library, identifier) or OK


def _version(code: str, library: Mapping[str, Any], found: itemkinds.Located) -> Version:
    return Version(code, found.id, found.label(), _state(library, found.id))


def _members(libraries: Mapping[str, Mapping[str, Any]], kind: str, ref: str) -> dict[str, list[itemkinds.Located]]:
    """The items of a kind that carry `ref`, by library."""
    found: dict[str, list[itemkinds.Located]] = {}
    for code, library in libraries.items():
        for item in _linkable(library):
            if item.kind.name == kind and ref_of(item) == ref:
                found.setdefault(code, []).append(item)
    return found


class Index:
    """Every linked element of the workspace by (kind, ref): built once, asked for each element of a page."""

    def __init__(self, libraries: Mapping[str, Mapping[str, Any]]) -> None:
        self._by_ref: dict[tuple[str, str], dict[str, list[Version]]] = {}
        for code, library in libraries.items():
            for found in _linkable(library):
                if ref := ref_of(found):
                    self._by_ref.setdefault((found.kind.name, ref), {}).setdefault(code, []).append(
                        _version(code, library, found)
                    )

    def versions(self, code: str, kind: str, ref: str) -> dict[str, Version]:
        """The versions of an element of library `code` in the other libraries (only where there is exactly one:
        a doubtful link is ignored rather than guessed)."""
        have = self._by_ref.get((kind, ref), {}) if ref else {}
        return {other: items[0] for other, items in have.items() if other != code and len(items) == 1}


def versions_of(libraries: Mapping[str, Mapping[str, Any]], code: str, identifier: str) -> dict[str, Version]:
    """The versions of an item in the other libraries."""
    mine = itemkinds.find(libraries[code], identifier)
    if mine is None or mine.kind.name not in KINDS:
        return {}
    return Index(libraries).versions(code, mine.kind.name, ref_of(mine))


def overview(
    libraries: Mapping[str, Mapping[str, Any]],
    code: str,
    targets: list[str] | None = None,
    kinds: set[str] | None = None,
) -> list[Row]:
    """Every element of library `code` with its version in each target library (default: all the other libraries)."""
    wanted = [
        other for other in (targets if targets is not None else libraries) if other != code and other in libraries
    ]
    index = Index(libraries)
    rows = []
    for found in _linkable(libraries[code]):
        if (kinds is not None and found.kind.name not in kinds) or suivi.is_archived(libraries[code], found.id):
            continue
        have = index.versions(code, found.kind.name, ref_of(found))
        rows.append(
            Row(
                found.id,
                found.kind.name,
                found.label(),
                _state(libraries[code], found.id),
                {other: have.get(other) for other in wanted},
            )
        )
    return rows


def summary(
    libraries: Mapping[str, Mapping[str, Any]], code: str, targets: list[str], kinds: set[str] | None = None
) -> dict[str, dict[str, int]]:
    """For each target library: how many elements of `code` have no version there, and how many versions there are
    still to translate or to confirm."""
    counts = {other: {"missing": 0, "to_translate": 0, "to_confirm": 0} for other in targets if other != code}
    for row in overview(libraries, code, targets, kinds):
        for other, version in row.versions.items():
            if version is None:
                counts[other]["missing"] += 1
            elif version.state == TO_TRANSLATE:
                counts[other]["to_translate"] += 1
            elif version.state == TO_CONFIRM:
                counts[other]["to_confirm"] += 1
    return counts


@dataclass
class Info:
    """What the window shows about the languages of the element being edited: the other (active) libraries by label,
    their versions of each element, and the counts of what is missing there."""

    code: str
    labels: dict[str, str]
    libraries: Mapping[str, Mapping[str, Any]]

    def __post_init__(self) -> None:
        self._index = Index(self.libraries)

    def versions(self, kind: str, ref: str) -> dict[str, Version]:
        return {c: v for c, v in self._index.versions(self.code, kind, ref).items() if c in self.labels}

    def summary(self) -> dict[str, dict[str, int]]:
        return summary(self.libraries, self.code, list(self.labels))


# ------------------------------------------------------------------------------------------------ changes


def new_ref(libraries: Mapping[str, Mapping[str, Any]]) -> str:
    """A name for a link that no item of the workspace uses."""
    highest = 0
    for library in libraries.values():
        for found in _linkable(library):
            matched = REF_PATTERN.fullmatch(ref_of(found))
            if matched:
                highest = max(highest, int(matched.group(1)))
    return f"tr-{highest + 1}"


def _get(libraries: Mapping[str, Mapping[str, Any]], code: str, identifier: str) -> itemkinds.Located:
    if code not in libraries:
        raise TranslationError(f"La bibliothèque « {code} » n’existe pas.", "not_found")
    found = itemkinds.find(libraries[code], identifier)
    if found is None:
        raise TranslationError(f"Aucun élément « {identifier} » dans la bibliothèque « {code} ».", "not_found")
    if found.kind.name not in KINDS:
        raise TranslationError(
            f"Un élément de genre « {found.kind.name} » n’a pas de version dans une autre langue "
            f"(genres possibles : {', '.join(KINDS)}).",
            "invalid_input",
        )
    return found


def kind_of(libraries: Mapping[str, Mapping[str, Any]], code: str, identifier: str) -> str:
    """The kind of an element that can have versions (TranslationError otherwise)."""
    return _get(libraries, code, identifier).kind.name


def link(
    libraries: dict[str, dict[str, Any]],
    first: tuple[str, str],
    second: tuple[str, str],
    *,
    replace: bool = False,
) -> str:
    """Say that two elements of two libraries are versions of one another (in place); returns the `ref` they share.

    Refused when they are not of the same kind, when one of them already is linked to something else and `replace` is
    not set (`code` is "conflict"), or when a library would then hold two versions of the same element."""
    (code_a, id_a), (code_b, id_b) = first, second
    if code_a == code_b:
        raise TranslationError("Deux versions d’un même élément sont dans deux bibliothèques différentes.")
    found_a, found_b = _get(libraries, code_a, id_a), _get(libraries, code_b, id_b)
    if found_a.kind.name != found_b.kind.name:
        raise TranslationError(
            f"« {found_a.label()} » est un élément de genre {found_a.kind.name}, « {found_b.label()} » de genre "
            f"{found_b.kind.name} : seuls deux éléments du même genre peuvent être liés."
        )
    ref_a, ref_b = ref_of(found_a), ref_of(found_b)
    if ref_a and ref_b and ref_a != ref_b and not replace:
        raise TranslationError(
            "Ces éléments ont déjà chacun leurs autres versions : les lier détacherait la deuxième version de ses "
            "autres langues.",
            "conflict",
        )
    ref = ref_a or ref_b or new_ref(libraries)
    members = _members(libraries, found_a.kind.name, ref)
    for code, wanted in ((code_a, id_a), (code_b, id_b)):
        taken = [item for item in members.get(code, []) if item.id != wanted]
        if taken and not replace:
            raise TranslationError(
                f"La bibliothèque « {code} » a déjà une version de cet élément (« {taken[0].label()} ») : "
                "détachez-la d’abord.",
                "conflict",
            )
        for item in taken:  # replaced: the former version stays in its library, no longer linked
            del item.holder["ref"]
    found_a.holder["ref"] = found_b.holder["ref"] = ref
    return ref


def unlink(libraries: dict[str, dict[str, Any]], code: str, identifier: str) -> bool:
    """Detach one version from the others (in place); only this item changes. False when it was not linked."""
    found = _get(libraries, code, identifier)
    if not ref_of(found):
        return False
    del found.holder["ref"]
    return True


def _fields_of(found: itemkinds.Located) -> dict[str, Any]:
    fields: dict[str, Any] = {name: text for name, text in found.texts().items()}
    fields.update({name: bool(found.holder.get(name)) for name in found.kind.flags})
    if found.kind.name == "experience":
        fields["missions"] = [str(text) for text in found.holder["missions"].values()]
    elif found.kind.name == "competence":
        fields["pastilles"] = [str(chip["texte"]) for chip in found.holder["elements"]]
    if not found.kind.parent:  # the sub-lists (acquis, réalisations...), but the links: those are copied with the item
        for field, item in model.sub_items(found.holder, found.kind.key) if found.kind.key in model.SUBLISTS else ():
            if field != "liens":
                fields.setdefault(field, []).append(str(item["texte"]))
    return fields


def create_version(
    libraries: dict[str, dict[str, Any]],
    source: tuple[str, str],
    target: str,
    *,
    fields: Mapping[str, Any] | None = None,
    origin: str = "utilisateur",
    pending: bool = False,
    note: str = "",
) -> itemkinds.Located:
    """Add to library `target` a version of an element of another library, linked to it (in place).

    Without `fields` the new element starts as a copy of the source (new ids) marked « à traduire » : the texts are still
    in the other language. With `fields` (what an assistant was given to write) it holds those texts, « à confirmer »
    when `pending`. The source element only receives the `ref` of the link. Refused when `target` already has a version."""
    code, identifier = source
    found = _get(libraries, code, identifier)
    if target == code or target not in libraries:
        raise TranslationError(f"La bibliothèque « {target} » n’existe pas ou est celle de l’élément.", "not_found")
    have = versions_of(libraries, code, identifier).get(target)
    if have is not None:
        raise TranslationError(
            f"« {found.label()} » a déjà une version en « {target} » (« {have.label} ») : modifiez-la plutôt.",
            "conflict",
        )
    copied = fields is None
    try:
        created = itemkinds.add(libraries[target], found.kind.name, _fields_of(found) if copied else fields or {})
    except itemkinds.ItemError as error:
        raise TranslationError(str(error), error.code) from error
    ref = ref_of(found) or new_ref(libraries)
    found.holder["ref"] = created.holder["ref"] = ref
    today = date.today().isoformat()
    family = [created.id]
    if created.kind.name == "experience":
        family += list(created.holder["missions"])
    elif created.kind.name == "competence":
        family += [chip["id"] for chip in created.holder["elements"]]
    if copied and created.kind.name == "projet":  # a link has the same address in every language
        for link in found.holder.get("liens", ()):
            itemkinds.add(
                libraries[target], "projet.liens", {"texte": link["texte"], "url": link["url"]}, parent=created.id
            )
    if created.kind.key in model.SUBLISTS:
        family += [item["id"] for _, item in model.sub_items(created.holder, created.kind.key)]
    for item_id in family:
        if copied:
            suivi.put(
                libraries[target],
                item_id,
                statut=suivi.TO_TRANSLATE,
                origine=origin,
                source=f"copie de {code}",
                date=today,
            )
        else:
            suivi.put(
                libraries[target],
                item_id,
                statut=suivi.PENDING if pending else "",
                origine=origin,
                source=f"traduction de {code}",
                date=today,
                note=note,
            )
    return created


def tag_for_translation(library: dict[str, Any], source: str) -> int:
    """Mark every item of a library copied from another language « à traduire » (what already waits for a confirmation
    keeps its status). Works on the library document itself. Returns the number of items marked."""
    today = date.today().isoformat()
    marked = 0
    for found in list(itemkinds.iter_items(library)):
        if suivi.status_of(library, found.id):
            continue
        suivi.put(
            library, found.id, statut=suivi.TO_TRANSLATE, origine="utilisateur", source=f"copie de {source}", date=today
        )
        marked += 1
    return marked


def link_copy(libraries: dict[str, dict[str, Any]], source: str, copy_code: str) -> int:
    """A library was just copied from `source` (ids are kept): link every element to its copy. Returns how many."""
    count = 0
    for found in list(_linkable(libraries[source])):
        twin = itemkinds.find(libraries[copy_code], found.id)
        if twin is None or twin.kind.name != found.kind.name or ref_of(twin) or twin.holder.get("ref"):
            continue
        ref = ref_of(found) or new_ref(libraries)
        found.holder["ref"] = twin.holder["ref"] = ref
        count += 1
    return count


def after_copy(libraries: dict[str, dict[str, Any]], source: str, copy_code: str) -> int:
    """A library was just copied from `source`: every element is linked to its copy and the copy is marked « à
    traduire » (a copy still reads in the language of its source). Returns the number of items marked."""
    link_copy(libraries, source, copy_code)
    return tag_for_translation(libraries[copy_code], source)


# ------------------------------------------------------------------------------------------------ comparing

FIELD_LABELS = {
    "poste": "Poste",
    "entreprise": "Entreprise",
    "contrat": "Contrat",
    "periode": "Période",
    "description": "Description",
    "affichage": "Affichage",
    "titre": "Titre",
    "organisme": "Organisme",
    "date": "Date",
    "url": "Adresse",
    "nom": "Nom",
    "niveau": "Niveau",
    "texte": "Texte",
    "auteur": "Auteur",
    "citation": "Citation",
    "lieu": "Lieu",
    "detail": "Détail",
    "missions": "Missions",
    "pastilles": "Compétences",
}


def comparison(
    libraries: Mapping[str, Mapping[str, Any]], first: tuple[str, str], second: tuple[str, str]
) -> list[tuple[str, str, str]]:
    """The two versions side by side: (field label, text in the first, text in the second), every field of either."""
    found_a, found_b = _get(libraries, *first), _get(libraries, *second)
    fields_a, fields_b = _fields_of(found_a), _fields_of(found_b)
    rows = []
    for name in dict.fromkeys([*fields_a, *fields_b]):
        texts = []
        for fields in (fields_a, fields_b):
            value = fields.get(name, "")
            texts.append("\n".join(f"• {line}" for line in value) if isinstance(value, list) else str(value))
        if isinstance(fields_a.get(name, ""), bool) or isinstance(fields_b.get(name, ""), bool):
            continue  # a switch (masquer_…) is not a text to compare
        rows.append((FIELD_LABELS.get(name, name.capitalize()), texts[0], texts[1]))
    return rows
