"""The set of CVs and what a CV can show (pure, no Qt): names, ids, new and duplicated CVs, order, row texts.

A CV is a dict of the V2 model (`model.normalise_cv`). The functions here never modify their arguments; the window
keeps the CVs in an ordered dict whose order is the order of the list, `ordre` (1, 2, 3...) following it.
"""

from __future__ import annotations

import copy
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

from . import appearance_model, model

NAME_MAX_LENGTH = 60
JOINERS = (
    "\u200c\u200d"  # zero-width (non-)joiners are part of emoji sequences and of some scripts: not control characters
)
ID_STEM_LENGTH = 40  # the id is a file name: a slug of at most this many characters, then "-2", "-3"... if taken
DETAIL_LENGTH = 140  # a row wraps onto lines: the width of the page shows the label, not a cut at 60
FORMAT_NAMES = {"visuel.html": "CV graphique", "ats.html": "CV ATS"}  # the default format, as shown in the list
LAST_CV = "Il faut garder au moins un CV."
TYPE_REFERENCE, TYPE_UNIQUE = model.CV_TYPES  # a CV kept and reused, or one made for a single application
TYPE_NAMES = {TYPE_REFERENCE: "CV de référence", TYPE_UNIQUE: "CV de candidature unique"}
BADGE_UNIQUE, BADGE_ASSISTANT = "Unique", "IA"  # the two small badges of a CV in the library
PROVENANCE_ASSISTANT = model.CV_PROVENANCES[0]


def display_name(cv: Mapping[str, Any]) -> str:
    """The name shown to the user: `nom`, or the id of an old file that has none."""
    return str(cv["nom"]).strip() or str(cv["id"])


def names(cvs: Mapping[str, Mapping[str, Any]]) -> dict[str, str]:
    """{cv id: name shown}, in the order of the list."""
    return {cv_id: display_name(cv) for cv_id, cv in cvs.items()}


def clean_name(name: str) -> str:
    """The name with its spaces trimmed and collapsed."""
    return " ".join(name.split())


def _key(name: str) -> str:
    return unicodedata.normalize("NFKC", clean_name(name)).casefold()


def name_problem(name: str, others: Iterable[str]) -> str | None:
    """None when `name` can name a CV next to the CVs called `others`; otherwise the French reason."""
    cleaned = clean_name(name)
    if not cleaned:
        return "Donnez un nom à ce CV."
    if len(cleaned) > NAME_MAX_LENGTH:
        return f"Ce nom est trop long ({NAME_MAX_LENGTH} caractères au plus)."
    if any(unicodedata.category(character).startswith("C") and character not in JOINERS for character in cleaned):
        return "Ce nom contient un caractère que l’on ne peut pas afficher."
    if _key(cleaned) in {_key(other) for other in others}:
        return "Un autre CV porte déjà ce nom : choisissez-en un différent."
    return None


def slug(name: str) -> str:
    """A lowercase ASCII slug of a name for a file name ("Développeur web" -> "developpeur-web"); "cv" if none."""
    ascii_text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")[:ID_STEM_LENGTH].strip("-") or "cv"


def new_id(name: str, taken: Iterable[str]) -> str:
    """A valid CV id made from `name`, equal to none of `taken` (pass the ids in use and those of files still on disk)."""
    busy = set(taken)
    stem = slug(name)
    candidate, number = stem, 1
    while candidate in busy or not model.valid_cv_id(candidate):
        number += 1
        candidate = f"{stem}-{number}"
    return candidate


def copy_name(name: str, others: Iterable[str]) -> str:
    """ "X (copie)", or "X (copie 2)"... : the first name of that family that no CV has (cut to fit the limit)."""
    taken = {_key(other) for other in others}
    base = re.sub(r"\s*\(copie(?: \d+)?\)$", "", clean_name(name))  # a copy of a copy is a copy of the original
    base = base[: NAME_MAX_LENGTH - len(" (copie 99)")].rstrip()
    candidate, number = f"{base} (copie)", 1
    while _key(candidate) in taken:
        number += 1
        candidate = f"{base} (copie {number})"
    return candidate


def renumbered(cvs: Mapping[str, Mapping[str, Any]]) -> dict[str, dict]:
    """The CVs in the same order, `ordre` set to 1, 2, 3..."""
    return {cv_id: {**copy.deepcopy(dict(cv)), "ordre": number} for number, (cv_id, cv) in enumerate(cvs.items(), 1)}


def look_block(style: str = appearance_model.DEFAULT_STYLE, columns: int = appearance_model.DEFAULT_COLUMNS) -> dict:
    """The sparse `apparence` block of a model choice (style and number of columns): {} for the current look."""
    chosen: dict[str, Any] = {}
    if style != appearance_model.DEFAULT_STYLE:
        chosen["style"] = style
    if columns != appearance_model.DEFAULT_COLUMNS:
        chosen["colonnes"] = columns
    return {"modele": chosen} if chosen else {}


def look_summary(cv: Mapping[str, Any]) -> str:
    """The model of a CV in words ("Sobre · 1 colonne") for lists."""
    look = appearance_model.effective(cv.get("apparence"))
    columns = look["colonnes"]
    return (
        f"{appearance_model.STYLES.get(look['style'], look['style'])} · {columns} colonne{'s' if columns > 1 else ''}"
    )


def blank_cv(
    profile: Mapping[str, Any],
    cv_id: str,
    name: str,
    order: int = 0,
    langue: str = "",
    look: Mapping[str, Any] | None = None,
) -> dict:
    """A new EMPTY CV (ADR 0015): it selects nothing of the library (every list is written down empty, so that "no
    list" never means "everything"), the title is the name (a job target most of the time), the hook sentence is empty,
    graphic layout, one page. `langue` is the code of the library the CV is made from; it never changes afterwards.
    `look` is an `apparence` block (see `look_block`). `profile` is not read any more: the CV chooses later."""
    cv = {
        "id": cv_id,
        "nom": clean_name(name),
        "langue": langue,
        "ordre": order,
        "titre": clean_name(name),
        **{key: [] for key in model.OPTIONAL_REFERENCES},
    }
    if look:
        cv["apparence"] = copy.deepcopy(dict(look))
    return model.normalise_cv(cv)


def select_everything(profile: Mapping[str, Any], cv: dict[str, Any]) -> None:
    """Make `cv` show all of the library, in library order (the assistant's « Tout afficher »): changes `cv` in place."""
    cv["experiences"] = [{"id": item["id"], "missions": list(item["missions"])} for item in profile["experiences"]]
    cv["competences"] = list(profile["competences"])
    cv["projets"] = list(profile["projets"])
    cv["formations"] = [item["id"] for item in profile["formations"]]
    cv["langues"] = [item["id"] for item in profile["langues"]]
    for key in model.OPTIONAL_REFERENCES:
        cv[key] = [item["id"] for item in profile[key]]
    cv.pop("pastilles", None)
    cv.pop("liens", None)  # the links of the header: absent = all of them, new ones included
    for key, selection_key in model.SUBLIST_SELECTIONS.items():  # every sub-item of every item, in library order
        chosen = {
            parent: [item["id"] for _, item in subs]
            for parent, holder in model.parent_items(profile, key)
            if (subs := model.sub_items(holder, key))
        }
        if chosen:
            cv[selection_key] = chosen
        else:
            cv.pop(selection_key, None)
    for layout in model.FORMATS:  # a list of a format would still hide: the CV was empty, so it has none
        for key in model.FORMAT_SELECTIONS:
            cv["formats"][layout].pop(key, None)


def selected_counts(profile: Mapping[str, Any], cv: Mapping[str, Any]) -> dict[str, tuple[int, int]]:
    """{selection key: (chosen, in the library)} for what the CV shows in its graphic format (a missing optional list
    means "all of them")."""
    available = {key: len(rows) for key, rows in choices(profile).items()}
    return {
        key: (
            available[key]
            if model.selection(cv, "graphique", key) is None
            else len(model.selection(cv, "graphique", key)),
            total,
        )
        for key, total in available.items()
    }


def is_empty(profile: Mapping[str, Any], cv: Mapping[str, Any]) -> bool:
    """True when the CV shows nothing of a library that has something (the assistant of the empty CV is offered)."""
    counts = selected_counts(profile, cv)
    return any(total for _, total in counts.values()) and not any(chosen for chosen, _ in counts.values())


def duplicate_cv(cv: Mapping[str, Any], cv_id: str, name: str, order: int = 0) -> dict:
    """A copy of `cv` under another id and name (everything else is copied: its language, selections, formats,
    overrides). Its kind is kept; it is a new CV, so it is not an assistant's and it has no date yet (see `started`)."""
    copied = {key: value for key, value in copy.deepcopy(dict(cv)).items() if key not in ("provenance", "cree")}
    return model.normalise_cv({**copied, "id": cv_id, "nom": clean_name(name), "ordre": order})


def cv_type(cv: Mapping[str, Any]) -> str:
    """The kind of a CV: `TYPE_UNIQUE` or, for every other value and for the CVs of before, `TYPE_REFERENCE`."""
    return TYPE_UNIQUE if cv.get("type") == TYPE_UNIQUE else TYPE_REFERENCE


def is_unique(cv: Mapping[str, Any]) -> bool:
    return cv_type(cv) == TYPE_UNIQUE


def is_assistant(cv: Mapping[str, Any]) -> bool:
    """True only for a CV that says an assistant made it: nothing is ever guessed."""
    return cv.get("provenance") == PROVENANCE_ASSISTANT


def with_type(cv: Mapping[str, Any], kind: str) -> dict:
    """A copy of `cv` of this kind (ValueError for an unknown kind); the default kind is written as nothing."""
    if kind not in model.CV_TYPES:
        raise ValueError(f"Type de CV inconnu : {kind}.")
    return model.normalise_cv({**copy.deepcopy(dict(cv)), "type": kind})


def now_text() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def started(cv: Mapping[str, Any], *, kind: str = TYPE_REFERENCE, assistant: bool = False, now: str = "") -> dict:
    """A new CV (from `blank_cv` or `duplicate_cv`) with what the library keeps from its birth: its kind, whether an
    assistant made it, and the time it was made."""
    extra: dict[str, Any] = {"type": kind, "cree": now or now_text()}
    if assistant:
        extra["provenance"] = PROVENANCE_ASSISTANT
    return with_type({**copy.deepcopy(dict(cv)), **extra}, kind)


def inserted(cvs: Mapping[str, Mapping[str, Any]], cv: Mapping[str, Any], after: str | None = None) -> dict[str, dict]:
    """The CVs with `cv` added right after `after` (at the end when None), renumbered."""
    ordered: dict[str, Any] = {}
    for cv_id, other in cvs.items():
        ordered[cv_id] = other
        if cv_id == after:
            ordered[cv["id"]] = cv
    ordered.setdefault(cv["id"], cv)
    return renumbered(ordered)


def moved(cvs: Mapping[str, Mapping[str, Any]], cv_id: str, step: int) -> dict[str, dict]:
    """The CVs with `cv_id` moved by `step` places in the list (stopped at both ends), renumbered."""
    order = list(cvs)
    position = order.index(cv_id)
    target = max(0, min(len(order) - 1, position + step))
    order.insert(target, order.pop(position))
    return renumbered({key: cvs[key] for key in order})


def moved_group(cvs: Mapping[str, Mapping[str, Any]], ids: Iterable[str], step: int) -> dict[str, dict]:
    """The CVs with the group `ids` moved by `step` places (the group keeps its inner order and stops at the ends)."""
    chosen = set(ids)
    order = list(cvs)
    for _ in range(abs(step)):
        indexes = [i for i, key in enumerate(order) if key in chosen]
        if step < 0:
            for i in indexes:
                if i > 0 and order[i - 1] not in chosen:
                    order[i - 1], order[i] = order[i], order[i - 1]
        else:
            for i in reversed(indexes):
                if i < len(order) - 1 and order[i + 1] not in chosen:
                    order[i + 1], order[i] = order[i], order[i + 1]
    return renumbered({key: cvs[key] for key in order})


def moved_before(cvs: Mapping[str, Mapping[str, Any]], ids: Iterable[str], before: str | None) -> dict[str, dict]:
    """The CVs with the group `ids` (kept in its current order) put right before `before` (at the end when None).
    Dropping a group on one of its own members changes nothing."""
    chosen = set(ids)
    if before in chosen:
        return renumbered(cvs)
    group = [key for key in cvs if key in chosen]
    rest = [key for key in cvs if key not in chosen]
    at = rest.index(before) if before in rest else len(rest)
    return renumbered({key: cvs[key] for key in (*rest[:at], *group, *rest[at:])})


def without(cvs: Mapping[str, Mapping[str, Any]], ids: Iterable[str]) -> dict[str, dict]:
    """The CVs without those of `ids`, renumbered. The caller keeps at least one CV in the whole workspace."""
    gone = set(ids)
    return renumbered({key: cv for key, cv in cvs.items() if key not in gone})


def removed(cvs: Mapping[str, Mapping[str, Any]], cv_id: str) -> dict[str, dict]:
    """The CVs without `cv_id`, renumbered (ValueError, `LAST_CV`, when it is the only one)."""
    if len(cvs) <= 1:
        raise ValueError(LAST_CV)
    return renumbered({key: cv for key, cv in cvs.items() if key != cv_id})


# ------------------------------------------------------------------------------------------ what a CV can show


def _text(text: Any, empty: str) -> str:
    text = " ".join(str(text or "").split())
    if not text:
        return empty
    return text if len(text) <= DETAIL_LENGTH else text[: DETAIL_LENGTH - 1].rstrip() + "…"


def _join(*parts: Any) -> str:
    return " · ".join(" ".join(str(part).split()) for part in parts if str(part or "").strip())


def experience_title(item: Mapping[str, Any], number: int) -> str:
    return _text(_join(item["poste"], item["entreprise"]), f"Expérience {number}")


def choices(profile: Mapping[str, Any]) -> dict[str, list[tuple[str, str]]]:
    """Everything a CV can select, by selection key: [(id, text of the row)]. Ids are never part of the text."""
    return {
        "experiences": [
            (item["id"], experience_title(item, number)) for number, item in enumerate(profile["experiences"], 1)
        ],
        "formations": [
            (item["id"], _text(_join(item["titre"], item["organisme"]), "Formation sans titre"))
            for item in profile["formations"]
        ],
        "competences": [
            (key, _text(group["titre"], "Catégorie sans titre")) for key, group in profile["competences"].items()
        ],
        "langues": [
            (item["id"], _text(_join(item["nom"], item["niveau"]), "Langue sans nom")) for item in profile["langues"]
        ],
        "projets": [(key, _text(project["nom"], "Projet sans nom")) for key, project in profile["projets"].items()],
        "certifications": [
            (item["id"], _text(_join(item["titre"], item["organisme"]), "Certification sans titre"))
            for item in profile["certifications"]
        ],
        "centres_interet": [
            (item["id"], _text(item["texte"], "Centre d’intérêt vide")) for item in profile["centres_interet"]
        ],
        "competences_transversales": [
            (item["id"], _text(item["texte"], "Compétence vide")) for item in profile["competences_transversales"]
        ],
        "complements": [
            (item["id"], _text(item["titre"] or item["texte"], "Information sans titre"))
            for item in profile["complements"]
        ],
    }


def link_choices(profile: Mapping[str, Any]) -> list[tuple[str, str]]:
    """The links of the header a CV can choose, [(id, text of the row)]: not in `choices`, which feeds the empty-CV
    assistant (a CV that lists no link shows them all, so they never make a CV "empty")."""
    return [(item["id"], _text(item["label"] or item["url"], "Lien sans nom")) for item in profile["liens"]]


def mission_choices(profile: Mapping[str, Any], experience_id: str) -> list[tuple[str, str]]:
    """The missions of one experience, [(id, text)], or [] when it has none (or is not in the profile)."""
    item = next((item for item in profile["experiences"] if item["id"] == experience_id), None)
    missions = item["missions"] if item else {}
    return [(key, _text(text, "Mission sans texte")) for key, text in missions.items()]


def sub_choices(profile: Mapping[str, Any], key: str, parent_id: str) -> list[tuple[str, str, list[tuple[str, str]]]]:
    """The sub-lists of one item that hold something, [(field, title, [(id, text)])], in the order of `model.SUBLISTS`
    (empty when the item has none, or is not in the profile)."""
    holder = dict(model.parent_items(profile, key)).get(parent_id, {})
    return [
        (
            field,
            title,
            [(item["id"], _text(item["texte"] or item.get("url"), "Élément vide")) for item in holder[field]],
        )
        for field, title in model.SUBLISTS.get(key, {}).items()
        if holder.get(field)
    ]


def chip_choices(profile: Mapping[str, Any], group: str) -> list[tuple[str, str]]:
    """The chips of one skill group, [(id, text)]."""
    entry = profile["competences"].get(group)
    return [(chip["id"], _text(chip["texte"], "Pastille vide")) for chip in (entry["elements"] if entry else ())]


def chip_moved(
    cvs: Mapping[str, dict[str, Any]], chip: str, source: str, target: str, target_before: Sequence[str]
) -> None:
    """A chip changed category in the profile: every CV that chooses its chips one by one keeps showing it (now under
    `target`, after the others) where it showed it, and does not show it where it was hidden. `target_before` are the
    chips `target` had before the move: a CV that showed every chip of `target` then keeps showing exactly those. A CV
    with no choice of chips at all (every chip of every category it shows) follows the profile, as before."""
    for cv in cvs.values():
        for holder in (cv, *(cv["formats"][layout] for layout in model.FORMATS)):
            mapping = holder.get("pastilles")
            if mapping is None:
                continue
            was_shown = chip in mapping.get(source, [chip])  # no entry for `source`: all its chips are shown
            if chip in mapping.get(source, ()):
                mapping[source] = [other for other in mapping[source] if other != chip]
            if target in mapping:
                if was_shown and chip not in mapping[target]:
                    mapping[target] = [*mapping[target], chip]
            elif not was_shown:
                mapping[target] = list(target_before)  # "every chip" must not start to include this one


def ordered(choices: list[tuple[str, str]], shown: list[str]) -> list[tuple[str, str, bool]]:
    """The rows of a list of choices: [(id, text, shown)], the shown ids first in their order, then the hidden ones in
    the order of `choices`. An id that is not a choice is dropped, a repeated one is shown once."""
    labels = dict(choices)
    order = [identifier for identifier in dict.fromkeys(shown) if identifier in labels]
    order += [identifier for identifier, _ in choices if identifier not in order]
    return [(identifier, labels[identifier], identifier in shown) for identifier in order]


def item_ids(profile: Mapping[str, Any]) -> dict[str, set[str]]:
    """The ids of everything a CV can select, by list: the keys of `choices`, "missions:<experience id>" and
    "chips:<group id>" (the editor tells what is new in the profile by comparing two of these)."""
    found = {key: {identifier for identifier, _ in rows} for key, rows in choices(profile).items()}
    for item in profile["experiences"]:
        found[f"missions:{item['id']}"] = set(item["missions"])
    for group, entry in profile["competences"].items():
        found[f"chips:{group}"] = {chip["id"] for chip in entry["elements"]}
    for key in model.SUBLISTS:
        for parent, holder in model.parent_items(profile, key):
            found[f"subs:{parent}"] = {item["id"] for _, item in model.sub_items(holder, key)}
    return found


def new_items(profile: Mapping[str, Any], baseline: Mapping[str, set[str]]) -> dict[str, set[str]]:
    """What `profile` has that `baseline` (an earlier `item_ids`) did not: {list: ids}, only the lists with news."""
    current = item_ids(profile)
    return {key: fresh for key, ids in current.items() if (fresh := ids - baseline.get(key, set()))}
