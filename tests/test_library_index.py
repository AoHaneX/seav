"""library.index: the compact index an assistant reads first, and the differential answer (ADR 0027)."""

from __future__ import annotations

import json

from test_api import DATA, ok


def test_the_index_is_a_fraction_of_the_full_list_and_flags_what_waits(blank_workspace):
    root = blank_workspace
    ok(root, "import.apply", {"data": DATA, "validation_mode": "strict"})
    index = ok(root, "library.index")
    assert index["counts"]["experience"] == 1 and index["counts"]["competence"] == 1
    experience = index["items"]["experience"][0]
    assert experience[1] == "Développeuse Rust — Atelier Océan" and experience[2] == "?"  # waits for confirmation
    full = ok(root, "items.list", {"limit": 200})
    assert len(json.dumps(index, ensure_ascii=False)) < len(json.dumps(full, ensure_ascii=False)) / 2
    deep = ok(root, "library.index", {"depth": 1, "kinds": ["competence"]})
    children = deep["items"]["competence"][0][3]
    assert [row[1] for row in children] == ["Rust", "Python"] and list(deep["items"]) == ["competence"]


def test_only_what_changed_comes_back_with_a_known_revision(blank_workspace):
    root = blank_workspace
    ok(root, "import.apply", {"data": DATA})
    seen = ok(root, "library.index")["revision"]
    assert ok(root, "library.index", {"since_revision": seen}) == {
        "library": "fr",
        "revision": seen,
        "unchanged": True,
    }
    added = ok(
        root, "items.add", {"entries": [{"kind": "interet", "fields": {"texte": "Voile"}}], "trust": "utilisateur"}
    )
    delta = ok(root, "library.index", {"since_revision": seen})
    assert delta["added"] == [added["added"][0]["id"]] and delta["removed"] == [] and "items" not in delta
    unknown = ok(root, "library.index", {"since_revision": "inconnue"})
    assert unknown["diff"] == "unavailable" and unknown["items"]  # an unknown revision: the whole index, said so
