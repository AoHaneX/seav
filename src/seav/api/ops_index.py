"""library.index: the whole library as a compact index, and what changed since a revision (no Qt, ADR 0027).

An assistant that must choose among a hundred items does not need their texts: it needs stable ids, short labels and a
flag, then asks for the few it wants (`items.get` with `fields`). The index costs a fraction of `items.list`, and with
`since_revision` it only gives what changed since the revision the assistant last read.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .. import concurrency, itemkinds, model, suivi
from .agent import op
from .core import Call

LABEL_MAX = 60
CHIP_MAX = 40
JOURNAL_SCAN = 400


def _row(found: itemkinds.Located, entries: dict[str, dict[str, Any]], limit: int) -> list[Any]:
    mine = entries.get(found.id, {})
    flag = (
        ("?" if mine.get("statut") == suivi.PENDING else "")
        + ("!" if mine.get("conflit") else "")
        + ("a" if mine.get("archive") else "")
    )
    label = found.label()
    return [found.id, label if len(label) <= limit else label[: limit - 1] + "…", flag]


def _index(profile: dict[str, Any], depth: int) -> dict[str, list[list[Any]]]:
    """{kind: [[id, label, flags, children?]]}: top-level items; `depth` 1 adds, to each, the rows of its missions, chips
    and sub-items as a fourth element."""
    entries = suivi.table(profile)
    out: dict[str, list[list[Any]]] = {}
    top: dict[str, list[Any]] = {}
    for found in itemkinds.iter_items(profile):
        if found.kind.parent:
            if depth >= 1 and found.parent in top:
                top[found.parent][3].append(_row(found, entries, CHIP_MAX))
            continue
        row = [*_row(found, entries, LABEL_MAX)] + [[]] if depth >= 1 else _row(found, entries, LABEL_MAX)
        out.setdefault(found.kind.name, []).append(row)
        top[found.id] = row
    return out


def _before(root: Path, since: str) -> dict[str, Any] | None:
    """The profile of each library as it was at revision `since` (read from the backup the journal ties to it), or None."""
    for line in concurrency.journal_tail(root, JOURNAL_SCAN):
        if line.get("revision_avant") == since and line.get("sauvegarde"):
            folder = root / "backups" / str(line["sauvegarde"])
            try:
                common = model.load_common(folder)
                codes = [entry["code"] for entry in model.registry(common)]
                return {code: model.compose(common, model.load_library(folder, code)) for code in codes}
            except (model.ModelError, OSError, KeyError):
                return None
    return None


def _changes(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    before = {found.id: found for found in itemkinds.iter_items(old)}
    after = {found.id: found for found in itemkinds.iter_items(new)}
    old_track, new_track = suivi.table(old), suivi.table(new)
    changed = [
        found.id
        for identifier, found in after.items()
        if identifier in before
        and (found.texts() != before[identifier].texts() or old_track.get(identifier) != new_track.get(identifier))
    ]
    return {
        "added": [identifier for identifier in after if identifier not in before],
        "removed": [identifier for identifier in before if identifier not in after],
        "changed": changed,
    }


@op("library.index")
def library_index(call: Call) -> dict[str, Any]:
    """The library as a compact index: `items` {kind: [[id, label, flags]]} (flags, "" when none: ? waits for
    confirmation, ! keeps a contradiction, a archived), `counts`, `revision`. `depth: 1` adds, as a fourth element, the rows of its missions, chips and sub-items. `kinds` limits it. With `since_revision` (the `revision` of your last read) only what changed comes
    back: `added`, `removed`, `changed` ids (read them with items.get), or `diff: unavailable` and the whole index when that
    revision is not in the journal."""
    args = call.args
    session = call.read()
    code = session.code(args)
    since = args.text("since_revision", limit=80).strip()
    depth = args.integer("depth", 0, low=0, high=1) or 0
    wanted = set(args.strings("kinds"))
    profile = session.profile(code)
    base: dict[str, Any] = {"library": code, "revision": session.revision}
    if since and since == session.revision:
        return {**base, "unchanged": True}
    if since:
        old = _before(call.root, since)
        if old is not None and code in old:
            return {**base, "since": since, **_changes(old[code], profile)}
        base["diff"] = "unavailable"
    index = _index(profile, depth)
    if wanted:
        index = {kind: rows for kind, rows in index.items() if kind in wanted}
    return {**base, "counts": {kind: len(rows) for kind, rows in index.items()}, "items": index}
