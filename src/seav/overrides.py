"""Texts reworded for one CV only (`surcharges` of a CV file): the library is never changed (no Qt).

    surcharges:
      mis-1a2b3c4d:                 # id of the item in the library of the CV's language
        texte:
          texte: Pilotage d’un projet de 4 personnes   # what this CV prints
          base: 3fa94c1e                                # fingerprint of the library text it was written from

`apply` gives the profile as THIS CV prints it. A CV without `surcharges` is printed from the profile itself (same
object, same bytes as before this feature). When the library text changes afterwards, `listing` flags the rewording
as `stale` (the CV still prints its own text: nothing changes by itself). The three actions of a person are: reword
here (`put`), change the library (the profile editor), go back to the library text (`clear`).
"""

from __future__ import annotations

import copy
import hashlib
from collections.abc import Mapping
from typing import Any

from . import itemkinds

KEY = "surcharges"
TEXT_MAX = 4000
OVERRIDABLE: dict[str, tuple[str, ...]] = {  # kind -> the fields a CV may word its own way
    "experience": ("poste", "description"),
    "mission": ("texte",),
    "projet": ("nom", "type", "description", "stack"),
    "formation": ("titre", "detail"),
    "pastille": ("texte",),
    "interet": ("texte",),
    "transversale": ("texte",),
    "complement": ("titre", "texte"),
    "certification": ("titre",),
}
OVERRIDABLE.update({name: ("texte",) for name, kind in itemkinds.KINDS.items() if kind.field})  # sub-list items


class OverrideError(ValueError):
    """A rewording that cannot be recorded; the message is French."""


def fingerprint(text: str) -> str:
    """8 hex digits of the text with its spaces folded: tells whether a library text changed since a rewording."""
    return hashlib.sha256(" ".join(str(text).split()).encode("utf-8")).hexdigest()[:8]


def table(cv: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    raw = cv.get(KEY)
    if not isinstance(raw, Mapping):
        return {}
    return {str(key): dict(value) for key, value in raw.items() if isinstance(value, Mapping) and value}


def apply(profile: Mapping[str, Any], cv: Mapping[str, Any]) -> Mapping[str, Any]:
    """The profile as `cv` prints it: a deep copy with its rewordings in place, or `profile` itself when it has none."""
    entries = table(cv)
    if not entries:
        return profile
    result = copy.deepcopy(dict(profile))
    known = itemkinds.index(result)
    for identifier, fields in entries.items():
        found = known.get(identifier)
        if found is None:
            continue  # the item is gone from the library: `propagate` drops the rewording at the next edit
        for field, value in fields.items():
            if field in OVERRIDABLE.get(found.kind.name, ()) and isinstance(value, Mapping):
                text = value.get("texte")
                if isinstance(text, str) and text.strip():
                    if found.kind.name == "mission":
                        found.holder[found.id] = text
                    else:
                        found.holder[field] = text
    return result


def put(cv: dict[str, Any], profile: Mapping[str, Any], identifier: str, field: str, text: str) -> str:
    """Record that `cv` words `field` of an item its own way (in place); returns the library text it replaces."""
    found = itemkinds.get(profile, identifier)
    allowed = OVERRIDABLE.get(found.kind.name, ())
    if field not in allowed:
        raise OverrideError(
            f"Un élément de genre « {found.kind.name} » ne se reformule pas par CV"
            + (f" (champs possibles : {', '.join(allowed)})." if allowed else ".")
        )
    if not isinstance(text, str) or not text.strip():
        raise OverrideError("Le texte reformulé ne peut pas être vide (pour revenir à la bibliothèque : le rétablir).")
    if len(text) > TEXT_MAX:
        raise OverrideError(f"Le texte reformulé est trop long ({TEXT_MAX} caractères au plus).")
    original = found.texts().get(field, "")
    entries = table(cv)
    entries.setdefault(identifier, {})[field] = {"texte": " ".join(text.split()), "base": fingerprint(original)}
    cv[KEY] = entries
    return original


def clear(cv: dict[str, Any], identifier: str, field: str | None = None) -> list[str]:
    """Go back to the library text (in place): one field, or every rewording of the item. Returns what was removed."""
    entries = table(cv)
    mine = entries.get(identifier, {})
    gone = list(mine) if field is None else [field] if field in mine else []
    for name in gone:
        del mine[name]
    if not mine:
        entries.pop(identifier, None)
    if entries:
        cv[KEY] = entries
    else:
        cv.pop(KEY, None)
    return gone


def prune(cv: dict[str, Any], profile: Mapping[str, Any]) -> list[str]:
    """Drop the rewordings of items that left the library (in place); returns their ids."""
    entries = table(cv)
    if not entries:
        return []
    known = {found.id for found in itemkinds.iter_items(profile)}
    gone = [identifier for identifier in entries if identifier not in known]
    if gone:
        kept = {key: value for key, value in entries.items() if key in known}
        if kept:
            cv[KEY] = kept
        else:
            cv.pop(KEY, None)
    return gone


def listing(profile: Mapping[str, Any], cv: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The rewordings of a CV: item, field, library text, own text, and `stale` when the library text moved on."""
    rows = []
    known = itemkinds.index(profile)
    for identifier, fields in table(cv).items():
        found = known.get(identifier)
        if found is None:
            continue
        for field, value in fields.items():
            if not isinstance(value, Mapping):
                continue
            original = found.texts().get(field, "")
            rows.append(
                {
                    "id": identifier,
                    "kind": found.kind.name,
                    "label": found.label(),
                    "field": field,
                    "original": original,
                    "text": value.get("texte", ""),
                    "stale": value.get("base") != fingerprint(original),
                }
            )
    return rows


def problems(cv: Mapping[str, Any], where: str) -> list[str]:
    """Why the `surcharges` of a CV file are not valid (French sentences that start with `where`)."""
    raw = cv.get(KEY)
    if raw is None:
        return []
    if not isinstance(raw, Mapping):
        return [f"{where} : « surcharges » n’a pas le bon format."]
    found = []
    for identifier, fields in raw.items():
        if not isinstance(fields, Mapping):
            found.append(f"{where} : « surcharges » {identifier} n’est pas une fiche valide.")
            continue
        for field, value in fields.items():
            ok = (
                isinstance(value, Mapping)
                and isinstance(value.get("texte"), str)
                and len(value["texte"]) <= TEXT_MAX
                and (value.get("base") is None or isinstance(value.get("base"), str))
            )
            if not ok:
                found.append(f"{where} : « surcharges » {identifier} / {field} n’est pas valide.")
    return found
