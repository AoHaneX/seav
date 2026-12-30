"""Where an item of the library comes from and whether it is confirmed: the `suivi` of a library (no Qt).

`suivi` is a dict of the library file (`bibliotheques/<code>.yaml`), kept by the model as an unknown key, indexed by item
id, so that missions and chips (plain texts) have a place for it too:

    suivi:
      mis-1a2b3c4d:
        statut: a_confirmer      # absent = confirmed. "a_traduire": added by a copy of another language, not translated
        origine: assistant       # utilisateur | assistant | import
        source: https://...      # where the information was read (a document, an address): free text
        date: 2026-12-27         # when it was added
        note: ...
        archive: true            # kept in the library, left out of new CVs
        confiance: cv_fourni     # how sure the source is (`trust.TRUSTS`)
        lot: lot-20261231-ab12c3 # the import or addition that brought it (to undo it as a whole)
        valide_par: automatique  # how it stopped waiting: automatique | utilisateur | reevaluation
        lot_validation: ...      # the grouped confirmation that settled it (to undo it as a whole)
        conflit: [{champ, valeur, source}]  # what a later source says differently: both values are kept until resolved

A final export is refused while an item a CV shows is « a_confirmer » (`pending_for_cv`): what an assistant added is
never printed in a final CV before a person confirmed it. Nothing here is ever deduced from a text.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from datetime import date as _date
from typing import Any

from . import itemkinds, model

KEY = "suivi"
PENDING = "a_confirmer"
TO_TRANSLATE = "a_traduire"
STATUSES = (PENDING, TO_TRANSLATE)
SUB_FIELDS = tuple(dict.fromkeys(field for fields in model.SUBLISTS.values() for field in fields))  # sub-list names
ORIGINS = ("utilisateur", "assistant", "import")
FIELDS = (
    "statut",
    "origine",
    "source",
    "date",
    "note",
    "archive",
    "confiance",
    "lot",
    "valide_par",
    "lot_validation",
    "conflit",
)
TRUSTS = ("utilisateur", "cv_fourni", "document", "dit_a_l_ia", "reformulation", "deduit", "incertain")
VALIDATED_BY = ("automatique", "utilisateur", "reevaluation")
CONFLICT_MAX = 5  # competing values kept per item
TEXT_MAX = 300
CONFLICT_TEXT_MAX = 1000
STATUS_LABELS = {PENDING: "À confirmer", TO_TRANSLATE: "À traduire"}


class SuiviError(ValueError):
    """A tracking value that cannot be recorded; the message is French."""


def table(profile: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The tracking entries of a profile or library, tolerant: anything that is not an entry is ignored."""
    raw = profile.get(KEY)
    if not isinstance(raw, Mapping):
        return {}
    return {str(key): dict(value) for key, value in raw.items() if isinstance(value, Mapping) and value}


def entry(profile: Mapping[str, Any], identifier: str) -> dict[str, Any]:
    return table(profile).get(identifier, {})


def status_of(profile: Mapping[str, Any], identifier: str) -> str:
    return str(entry(profile, identifier).get("statut") or "")


def is_archived(profile: Mapping[str, Any], identifier: str) -> bool:
    return entry(profile, identifier).get("archive") is True


def _clean_conflict(value: Any) -> Any:
    if value in (None, "", []):
        return None
    if not isinstance(value, list) or len(value) > CONFLICT_MAX:
        raise SuiviError(f"« conflit » doit être une liste de {CONFLICT_MAX} valeurs au plus.")
    rows = []
    for row in value:
        if (
            not isinstance(row, Mapping)
            or not {"champ", "valeur"} <= set(row)
            or set(row) - {"champ", "valeur", "source"}
        ):
            raise SuiviError("« conflit » : chaque valeur a un champ, une valeur et une source.")
        if not all(isinstance(row.get(k, ""), str) for k in ("champ", "valeur", "source")):
            raise SuiviError("« conflit » : champ, valeur et source sont des textes.")
        rows.append(
            {
                "champ": row["champ"][:TEXT_MAX],
                "valeur": row["valeur"][:CONFLICT_TEXT_MAX],
                **({"source": row["source"][:TEXT_MAX]} if row.get("source") else {}),
            }
        )
    return rows


def _clean(name: str, value: Any) -> Any:
    if name == "conflit":
        return _clean_conflict(value)
    if name == "archive":
        if not isinstance(value, bool):
            raise SuiviError("« archive » doit être vrai ou faux.")
        return value or None
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise SuiviError(f"« {name} » doit être un texte.")
    text = " ".join(value.split())
    if name == "statut" and text not in STATUSES:
        raise SuiviError(f"« statut » doit être {' ou '.join(STATUSES)} (vide : confirmé).")
    if name == "origine" and text not in ORIGINS:
        raise SuiviError(f"« origine » doit être {' ou '.join(ORIGINS)}.")
    if name == "confiance" and text not in TRUSTS:
        raise SuiviError(f"« confiance » doit être {' ou '.join(TRUSTS)}.")
    if name == "valide_par" and text not in VALIDATED_BY:
        raise SuiviError(f"« valide_par » doit être {' ou '.join(VALIDATED_BY)}.")
    if name == "date":
        try:
            _date.fromisoformat(text)
        except ValueError:
            raise SuiviError("« date » doit s’écrire AAAA-MM-JJ.") from None
    if len(text) > TEXT_MAX:
        raise SuiviError(f"« {name} » est trop long ({TEXT_MAX} caractères au plus).")
    return text


def put(profile: dict[str, Any], identifier: str, **fields: Any) -> dict[str, Any]:
    """Record tracking values for an item (in place); an empty value (or False for `archive`) removes that value.
    An entry with nothing left is removed. Returns the entry as it is now."""
    unknown = sorted(set(fields) - set(FIELDS))
    if unknown:
        raise SuiviError(f"Suivi : champ inconnu {', '.join(unknown)} (au choix : {', '.join(FIELDS)}).")
    current = table(profile)
    mine = current.get(identifier, {})
    for name, value in fields.items():
        clean = _clean(name, value)
        if clean is None:
            mine.pop(name, None)
        else:
            mine[name] = clean
    ordered = {name: mine[name] for name in FIELDS if name in mine}
    if ordered:
        current[identifier] = ordered
    else:
        current.pop(identifier, None)
    _store(profile, current)
    return ordered


def _store(profile: dict[str, Any], entries: dict[str, dict[str, Any]]) -> None:
    if entries:
        profile[KEY] = entries
    else:
        profile.pop(KEY, None)  # no tracking = the file is as it was before this feature


def confirm(profile: dict[str, Any], identifiers: Iterable[str], by: str = "", lot: str = "") -> list[str]:
    """Mark items as confirmed (in place), noting who settled them (`by`) and in which grouped confirmation (`lot`);
    returns the ids that really were waiting for it."""
    done = []
    for identifier in identifiers:
        if status_of(profile, identifier) in STATUSES:
            put(profile, identifier, statut="", valide_par=by, lot_validation=lot)
            done.append(identifier)
    return done


def unconfirm(profile: dict[str, Any], lot: str) -> list[str]:
    """Put back « à confirmer » every item a grouped confirmation settled (in place); returns their ids."""
    back = [identifier for identifier, mine in table(profile).items() if mine.get("lot_validation") == lot]
    for identifier in back:
        put(profile, identifier, statut=PENDING, valide_par="", lot_validation="")
    return back


def in_lot(profile: Mapping[str, Any], lot: str) -> list[str]:
    """The ids a given import or addition brought in."""
    return [identifier for identifier, mine in table(profile).items() if mine.get("lot") == lot]


def conflicts(profile: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The items that keep a competing value (to be resolved by a person), with what the library says and what a later
    source says."""
    rows = []
    entries = table(profile)
    for found in itemkinds.iter_items(profile):
        mine = entries.get(found.id)
        if mine and mine.get("conflit"):
            rows.append({"id": found.id, "kind": found.kind.name, "label": found.label(), "conflicts": mine["conflit"]})
    return rows


def prune(profile: dict[str, Any]) -> list[str]:
    """Drop the entries of items that no longer exist (in place); returns their ids."""
    known = {found.id for found in itemkinds.iter_items(profile)}
    current = table(profile)
    gone = [identifier for identifier in current if identifier not in known]
    if gone:
        _store(profile, {key: value for key, value in current.items() if key in known})
    return gone


def problems(profile: Mapping[str, Any]) -> list[str]:
    """Why the tracking of a library is not valid (French), for the checks of the API."""
    raw = profile.get(KEY)
    if raw is None:
        return []
    if not isinstance(raw, Mapping):
        return ["suivi : n’a pas le bon format."]
    found = []
    for identifier, value in raw.items():
        if not isinstance(value, Mapping):
            found.append(f"suivi : « {identifier} » n’est pas une fiche valide.")
            continue
        for name, item in value.items():
            try:
                if name not in FIELDS:
                    raise SuiviError(f"champ inconnu « {name} ».")
                _clean(name, item)
            except SuiviError as error:
                found.append(f"suivi : « {identifier} » : {error}")
    return found


# ------------------------------------------------------------------------------------------------ queries


def present(profile: Mapping[str, Any], found: itemkinds.Located) -> dict[str, Any]:
    """An item as the API shows it: its fields, its `tracking`, and the tracking of its missions or chips."""
    data = itemkinds.describe(found)
    mine = entry(profile, found.id)
    if mine:
        data["tracking"] = mine
    for children in (data.get("missions", ()), data.get("pastilles", ()), *(data.get(f, ()) for f in SUB_FIELDS)):
        for child in children:
            below = entry(profile, child["id"])
            if below:
                child["tracking"] = below
    return data


def describe(profile: Mapping[str, Any], identifier: str) -> dict[str, Any]:
    """The tracking of one item as the API shows it (empty dict when there is none)."""
    return copy.deepcopy(entry(profile, identifier))


def pending(profile: Mapping[str, Any], statuses: Iterable[str] = STATUSES) -> list[dict[str, Any]]:
    """Every item that waits for a person, with what we know about it, in library order."""
    wanted = set(statuses)
    entries = table(profile)
    rows = []
    for found in itemkinds.iter_items(profile):
        mine = entries.get(found.id)
        if mine and mine.get("statut") in wanted:
            rows.append({"id": found.id, "kind": found.kind.name, "label": found.label(), **mine})
    return rows


def visible_ids(profile: Mapping[str, Any], cv: Mapping[str, Any], any_section: bool = False) -> set[str]:
    """The ids of the items a CV prints in at least one format (selected, and not hidden in that format).

    With `any_section` the sections a format leaves out count too: the ids the CV selects, printed or not.
    """
    shown: set[str] = set()
    groups = profile.get("competences") or {}
    for layout in model.FORMATS:
        hide = "masquer_ats" if layout == "ats" else "masquer_graphique"
        sections = set(model.SECTION_IDS if any_section else cv["formats"][layout]["rubriques"])
        if "experiences" in sections:
            for chosen in model.selection(cv, layout, "experiences") or ():
                shown.add(chosen["id"])
                shown.update(chosen["missions"])  # shortcut: counted even if the experience prints its description
        if "competences" in sections:
            chips = model.selection(cv, layout, "pastilles", {}) or {}
            for group in model.selection(cv, layout, "competences") or ():
                shown.add(group)
                every = [chip["id"] for chip in (groups.get(group) or {}).get("elements", ())]
                shown.update(chips.get(group, every))
        for section, key in (("projets", "projets"), ("formation", "formations"), ("langues", "langues")):
            if section in sections:
                shown.update(model.selection(cv, layout, key) or ())
        for selection_key in model.SUBLIST_SELECTIONS.values():  # shortcut: counted even if the parent is not printed
            shown.update(i for ids in (model.selection(cv, layout, selection_key, {}) or {}).values() for i in ids)
        for key in model.OPTIONAL_REFERENCES:
            if key in sections:
                chosen_ids = model.selection(cv, layout, key)
                shown.update(
                    item["id"] for item in profile.get(key, ()) if chosen_ids is None or item["id"] in chosen_ids
                )
        shown.update(link["id"] for link in model.selected_links(profile, cv, layout) if not link.get(hide))
    return shown


def pending_for_cv(profile: Mapping[str, Any], cv: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The items waiting for confirmation that this CV would print (what blocks its final export)."""
    shown = visible_ids(profile, cv)
    return [row for row in pending(profile, (PENDING,)) if row["id"] in shown]
