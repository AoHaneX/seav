"""`compact: true` on any call: the same answer, shorter (no Qt).

An assistant pays for every character it reads. The long form of an answer repeats what it already knows (labels beside
the fields they come from, the rules of status.get, the explanation of every finding); the short form keeps the ids, a
short label and what is needed to decide, and leaves the rest to the call without `compact`. A list of items becomes
`columns` + `rows`. Nothing is lost for good: the same call without `compact` gives everything, and what a short answer
leaves out is never needed to write (ids and fields are always there).
"""

from __future__ import annotations

from typing import Any

from .agent import compactor


def _clean(value: Any) -> Any:
    """The value without its empty texts, lists and objects (False and 0 are answers: they stay)."""
    if isinstance(value, dict):
        kept = {key: _clean(item) for key, item in value.items()}
        return {key: item for key, item in kept.items() if item not in ("", None, [], {})}
    if isinstance(value, list):
        return [_clean(item) for item in value]
    return value


def _rows(items: list[dict[str, Any]], *names: str) -> dict[str, Any]:
    """`columns` + `rows` for a list of dicts; a column nobody fills is left out."""
    used = [name for name in names if any(item.get(name) not in (None, "") for item in items)]
    return {"columns": used, "rows": [[item.get(name, "") for name in used] for item in items]}


@compactor("status.get")
def _status_get(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "revision": result["revision"],
        "window_open": result["window_open"],
        "default_library": result["default_library"],
        "libraries": [
            _clean({key: lib[key] for key in ("code", "items", "to_confirm", "to_translate", "cvs")})
            for lib in result["libraries"]
        ],
        "cvs": [
            _clean(
                {
                    "id": cv["id"],
                    "name": cv["name"],
                    "library": cv["library"],
                    "format": cv["format"],
                    "rewordings": cv["rewordings"],
                    "blocked_by_unconfirmed": cv["blocked_by_unconfirmed"],
                }
            )
            for cv in result["cvs"]
        ],
    }


@compactor("status.schema")
def _status_schema(result: dict[str, Any]) -> dict[str, Any]:
    kinds = {
        name: _clean(
            {
                "fields": row["fields"],
                "parent": row.get("parent"),
                "in_cv": row["can_be_in_a_cv"],
                "reword": row["reword_per_cv"],
                "also": row.get("also"),
            }
        )
        for name, row in result["kinds"].items()
    }
    return {
        "kinds": kinds,
        "sections": list(result["sections"]),
        "cv_formats": result["cv_formats"],
        "cv_types": result["cv_types"],
        "limits": result["limits"],
    }


@compactor("profile.get")
def _profile_get(result: dict[str, Any]) -> dict[str, Any]:
    short = _clean(
        {
            "library": result["library"],
            "revision": result["revision"],
            "identity": result["identity"],
            "notes_to_confirm": result["notes_to_confirm"],
            "counts": {name: count for name, count in result["counts"].items() if count},
        }
    )
    if "items" in result:
        short["items"] = {kind: [[row["id"], row["label"]] for row in rows] for kind, rows in result["items"].items()}
    return short


@compactor("items.list")
def _items_list(result: dict[str, Any]) -> dict[str, Any]:
    short = {key: value for key, value in result.items() if key != "items"}
    short.update(_rows(result["items"], "id", "kind", "label", "parent"))
    return short


@compactor("items.get")
def _items_get(result: dict[str, Any]) -> dict[str, Any]:
    return {
        **result,
        "items": [_clean({key: value for key, value in item.items() if key != "label"}) for item in result["items"]],
    }


@compactor("search.find")
def _search_find(result: dict[str, Any]) -> dict[str, Any]:
    short = {key: value for key, value in result.items() if key != "matches"}
    matches = result["matches"]
    if any("score" in row for row in matches):  # ranked: the best sub-items go under their item
        short["columns"] = ["id", "kind", "label", "score", "matched", "children"]
        short["rows"] = [
            [
                row["id"],
                row["kind"],
                row["label"],
                row["score"],
                row.get("matched", []),
                [[child["id"], child["label"], child["score"]] for child in row.get("children", ())],
            ]
            for row in matches
        ]
    else:
        short.update(_rows(matches, "id", "kind", "label", "parent"))
    return short


@compactor("document.list")
def _document_list(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "revision": result["revision"],
        **_rows(result["cvs"], "id", "name", "type", "library", "format", "provenance", "unconfirmed_items"),
    }


def _ids(rows: list[dict[str, Any]]) -> list[str]:
    return [row["id"] for row in rows]


def _view(view: dict[str, Any]) -> dict[str, Any]:
    """A selection without its labels: ids only (the library gives the labels)."""
    short: dict[str, Any] = {}
    for key, value in view.items():
        if key == "experiences":
            short[key] = [{"id": row["id"], "missions": _ids(row["missions"])} for row in value]
        elif key == "competences":
            short[key] = [
                {"id": row["id"], **({"chips": _ids(row["chips"])} if "chips" in row else {})} for row in value
            ]
        elif key == "details":
            short[key] = {parent: _ids(rows) for parent, rows in value.items()}
        else:
            short[key] = _ids(value)
    return short


@compactor("document.get")
def _document_get(result: dict[str, Any]) -> dict[str, Any]:
    views = {fmt: _view(view) for fmt, view in result["selection"].items()}
    first = next(iter(views.values()))
    selection = {"both": first} if all(view == first for view in views.values()) else views
    short = {
        key: result[key] for key in ("id", "name", "library", "title", "format", "max_pages", "type", "provenance")
    }
    return _clean(
        {
            **short,
            "hook": result["hook"],
            "sections": result["sections"],
            "section_titles": result["section_titles"],
            "selection": selection,
            "rewordings": [[row["id"], row["field"]] for row in result["rewordings_detail"]],
            "unconfirmed": [row["id"] for row in result["unconfirmed"]],
        }
    )


@compactor("document.preview")
def _document_preview(result: dict[str, Any]) -> dict[str, Any]:
    return _clean(result)


def _findings(result: dict[str, Any]) -> dict[str, Any]:
    short = {
        key: value
        for key, value in result.items()
        if key not in ("findings", "stale_rewordings", "not_translated_shown")
    }
    short["findings"] = [[row["severity"], row["id"], row["title"]] for row in result["findings"]]
    if "stale_rewordings" in result:
        short["stale_rewordings"] = _ids(result["stale_rewordings"])
    if "not_translated_shown" in result:
        short["not_translated_shown"] = _ids(result["not_translated_shown"])
    return _clean(short)


@compactor("validate.cv")
def _validate_cv(result: dict[str, Any]) -> dict[str, Any]:
    return _findings(result)


@compactor("document.compose")
def _document_compose(result: dict[str, Any]) -> dict[str, Any]:
    short = {key: value for key, value in result.items() if key not in ("backup", "note", "reworded", "look", "check")}
    if "reworded" in result:
        short["reworded"] = [[row["id"], row["field"]] for row in result["reworded"]]
    if "check" in result:
        short["check"] = _findings(result["check"])
    return _clean(short)


@compactor("items.add")
def _items_add(result: dict[str, Any]) -> dict[str, Any]:
    short = {key: value for key, value in result.items() if key not in ("backup", "note", "added")}
    short["added"] = [[row["id"], row["kind"], row["label"]] for row in result["added"]]
    return short


@compactor("items.update")
def _items_update(result: dict[str, Any]) -> dict[str, Any]:
    short = {key: value for key, value in result.items() if key not in ("backup", "note", "updated")}
    short["updated"] = [[row["id"], [change["field"] for change in row["changes"]]] for row in result["updated"]]
    return short


@compactor("document.reword")
def _document_reword(result: dict[str, Any]) -> dict[str, Any]:
    short = {key: value for key, value in result.items() if key not in ("backup", "note", "reworded")}
    short["reworded"] = [[row["id"], row["field"]] for row in result["reworded"]]
    return short
