"""Finding items of a library, and telling when two are probably the same (no Qt).

An assistant that enriches a profile must not add a second copy of what is already there. `similar` compares a
candidate to the existing items of its kind (accents, case, spacing and dashes do not count: `profile_import.key`),
`duplicates` finds the pairs already in a library, `find` is a plain text search and `rank` orders the items of a
library by how well they answer a text (a job offer) with plain word counts: no model, nothing sent anywhere.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from difflib import SequenceMatcher
from typing import Any

from . import itemkinds
from .profile_import import key

THRESHOLD = 0.86  # similarity of two identities above which they are reported as probably the same
IDENTITY_EXTRA = {"experience": ("periode",), "formation": ("periode",)}


def identity(kind_name: str, fields: Mapping[str, Any]) -> str:
    """The text that tells an item apart from the others of its kind (what the user would call it)."""
    kind = itemkinds.KINDS[kind_name]
    names = (*kind.label, *IDENTITY_EXTRA.get(kind_name, ()))
    return " | ".join(str(fields.get(name) or "").strip() for name in names if str(fields.get(name) or "").strip())


def _identity_of(found: itemkinds.Located) -> str:
    return identity(found.kind.name, found.texts())


def score(first: str, second: str) -> float:
    """0..1: how alike two identities are (1 = the same once accents, case and spaces are ignored)."""
    a, b = key(first), key(second)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    shorter, longer = sorted((a, b), key=len)
    if len(shorter) >= 12 and shorter in longer:  # one is the other with more words around it
        return max(0.92, len(shorter) / len(longer))
    return SequenceMatcher(None, a, b).ratio()


def similar(
    profile: Mapping[str, Any],
    kind_name: str,
    fields: Mapping[str, Any],
    parent: str | None = None,
    threshold: float = THRESHOLD,
) -> list[dict[str, Any]]:
    """The items of the library that look like a candidate of this kind, best first: [{id, label, score}].

    A mission or a chip is only compared with those of its own experience or skill group (the same sentence may
    belong to two jobs).
    """
    candidate = identity(kind_name, fields)
    found = []
    for item in itemkinds.iter_items(profile):
        if item.kind.name != kind_name or (item.kind.parent and item.parent != parent):
            continue
        value = score(candidate, _identity_of(item))
        if value >= threshold:
            found.append({"id": item.id, "label": item.label(), "score": round(value, 2)})
    return sorted(found, key=lambda row: -row["score"])


def duplicates(profile: Mapping[str, Any], threshold: float = THRESHOLD) -> list[dict[str, Any]]:
    """Groups of items of the same kind that look alike: [{kind, items: [{id, label}], score}]."""
    items = list(itemkinds.iter_items(profile))
    groups: list[dict[str, Any]] = []
    done: set[tuple[str, str]] = set()
    for index, first in enumerate(items):
        if (first.kind.name, first.id) in done:
            continue
        group = [first]
        best = 0.0
        for second in items[index + 1 :]:
            if second.kind.name != first.kind.name or (first.kind.parent and second.parent != first.parent):
                continue
            if first.kind.name == "recommandation":
                continue
            value = score(_identity_of(first), _identity_of(second))
            if value >= threshold:
                group.append(second)
                best = max(best, value)
        if len(group) > 1:
            done.update((member.kind.name, member.id) for member in group)
            groups.append(
                {
                    "kind": first.kind.name,
                    "score": round(best, 2),
                    "items": [{"id": member.id, "label": member.label()} for member in group],
                }
            )
    return groups


def find(
    profile: Mapping[str, Any], query: str, kinds: set[str] | None = None, limit: int = 20
) -> list[dict[str, Any]]:
    """Items whose text contains every word of `query` (accents and case ignored), best first."""
    words = key(query).split()
    if not words:
        return []
    found = []
    for item in itemkinds.iter_items(profile):
        if kinds is not None and item.kind.name not in kinds:
            continue
        text = key(" ".join(item.texts().values()))
        if all(word in text for word in words):
            exact = key(query) in text
            found.append((0 if exact else 1, len(text), item))
    found.sort(key=lambda row: row[:2])
    return [
        {
            "id": item.id,
            "kind": item.kind.name,
            "label": item.label(),
            **({"parent": item.parent} if item.parent else {}),
        }
        for _, _, item in found[:limit]
    ]


STOP_WORDS = frozenset(
    "le la les un une des du de d l et ou au aux en dans par pour sur avec sans sous ce ces cet cette son sa ses leur "
    "leurs nos vos notre votre nous vous ils elles il elle on est sont etre avoir ont qui que quoi dont ne pas plus "
    "ainsi comme afin entre vers chez the and or of to in for at by with from is are be as an our your you we will "
    "this that these those it its their they have has not but if".split()
)
CHILDREN_SHOWN = 8  # the best sub-items shown under an item of a ranked answer


def _stem(word: str) -> str:
    # shortcut: a crude stem (six letters), enough to match développeur / développement; not a real lemmatiser
    return word[:6] if len(word) > 6 else word


def _stems(text: str) -> set[str]:
    return {
        _stem(word)
        for word in re.findall(r"[a-z0-9][a-z0-9+#]*", key(text))
        if word not in STOP_WORDS and len(word) > 1
    }


def rank(
    profile: Mapping[str, Any], text: str, kinds: set[str] | None = None, limit: int = 20, offset: int = 0
) -> tuple[int, list[dict[str, Any]]]:
    """(total, rows): the items of a library that answer `text` (a job offer, keywords), best first. Each row is an item
    that holds something ({id, kind, label, score, matched, children: [the best of its missions, acquis, chips...]});
    `score` is 0-100 against the best row. A word that few items hold counts more than a word that many hold."""
    wanted = _stems(text)
    if not wanted:
        return 0, []
    items = list(itemkinds.iter_items(profile))
    stems = {(item.kind.name, item.id): _stems(" ".join(item.texts().values())) for item in items}
    weight = {word: math.log(1 + len(items) / (1 + sum(word in held for held in stems.values()))) for word in wanted}
    own: dict[str, tuple[float, list[str]]] = {}
    for item in items:
        hit = sorted(wanted & stems[item.kind.name, item.id])
        if hit:
            own[item.id] = (sum(weight[word] for word in hit), hit)
    children: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        if item.parent and item.id in own:
            children.setdefault(item.parent, []).append(
                {"id": item.id, "kind": item.kind.name, "label": item.label(), "score": own[item.id][0]}
            )
    rows = []
    for item in items:
        if item.kind.parent or (kinds is not None and item.kind.name not in kinds):
            continue
        below = sorted(children.get(item.id, ()), key=lambda row: -row["score"])
        points = own.get(item.id, (0.0, []))
        total = points[0] + sum(row["score"] for row in below)
        if total:
            rows.append((total, points[1], item, below))
    rows.sort(key=lambda row: -row[0])
    best = rows[0][0] if rows else 1.0
    out = [
        {
            "id": item.id,
            "kind": item.kind.name,
            "label": item.label(),
            "score": round(100 * total / best),
            **({"matched": matched} if matched else {}),
            **(
                {"children": [{**row, "score": round(100 * row["score"] / best)} for row in below[:CHILDREN_SHOWN]]}
                if below
                else {}
            ),
        }
        for total, matched, item, below in rows
    ]
    return len(out), out[offset : offset + limit]
