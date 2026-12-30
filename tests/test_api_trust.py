"""What an import settles by itself and what waits for a person (ADR 0027): validation modes, trust levels, grouped
confirmation, undo, contradictions kept with their source, re-evaluation of older imports and the preferences."""

from __future__ import annotations

import pytest
from test_api import DATA, ask, fails, ok

from seav import generation_prefs

SOURCE = "CV fourni par l'utilisateur"
NO_PERIOD = {
    "poste": "Technicien",
    "entreprise": "Atelier Sud",
    "periode": "",
    "missions": ["Dépannage de postes de travail."],
}


def waiting(root):
    return {row["id"]: row for row in ok(root, "items.list", {"status": "a_confirmer", "limit": 200})["items"]}


def total(root):
    return ok(root, "items.review")["totals"]


def test_an_import_of_the_users_own_cv_is_usable_at_once(blank_workspace):
    root = blank_workspace
    applied = ok(root, "import.apply", {"data": DATA, "source": SOURCE})
    assert applied["validation_mode"] == "automatic"
    assert applied["usable_now"] == len(applied["new_ids"]) and not applied["to_review"]
    assert applied["message"].startswith(f"{len(applied['new_ids'])} information(s) importée(s)")
    assert not waiting(root)
    first = ok(root, "items.get", {"ids": [applied["new_ids"][0]]})["items"][0]["tracking"]
    assert (
        first["confiance"] == "dit_a_l_ia" and first["lot"] == applied["lot"] and first["valide_par"] == "automatique"
    )


def test_what_is_doubtful_or_deduced_waits_whatever_the_mode(blank_workspace):
    root = blank_workspace
    data = {**DATA, "experiences": [*DATA["experiences"], NO_PERIOD]}
    applied = ok(root, "import.apply", {"data": data, "trust": "cv_fourni", "uncertain": ["Python"]})
    reasons = {row["label"]: row["why"] for row in applied["to_review"]}
    assert "période absente" in reasons["Technicien — Atelier Sud"][0]
    assert reasons["Python"] == ["signalé comme incertain par l’assistant"]
    assert applied["usable_now"] == len(applied["new_ids"]) - 2
    ids = ok(root, "items.add", {"entries": [{"kind": "interet", "fields": {"texte": "Voile"}}], "trust": "deduit"})
    assert ids["added"][0]["status"] == "a_confirmer"  # a deduction never becomes a fact
    silent = ok(root, "items.add", {"entries": [{"kind": "interet", "fields": {"texte": "Escalade"}}]})
    assert silent["added"][0]["status"] == "a_confirmer"  # no word on where it comes from: as before
    told = ok(
        root, "items.add", {"entries": [{"kind": "interet", "fields": {"texte": "Jardinage"}}], "trust": "utilisateur"}
    )
    assert told["added"][0]["status"] == "confirmed"


@pytest.mark.parametrize(
    ("mode", "trust", "settled"),
    [
        ("strict", "cv_fourni", False),
        ("assisted", "cv_fourni", True),
        ("assisted", "document", False),
        ("automatic", "document", True),
        ("automatic", "reformulation", True),
        ("automatic", "deduit", False),
    ],
)
def test_the_mode_and_the_trust_decide_what_is_usable(blank_workspace, mode, trust, settled):
    root = blank_workspace
    applied = ok(root, "import.apply", {"data": DATA, "validation_mode": mode, "trust": trust})
    assert (applied["usable_now"] == len(applied["new_ids"])) is settled
    assert bool(waiting(root)) is not settled


def test_the_workspace_preference_sets_the_default_mode(blank_workspace):
    root = blank_workspace
    ok(root, "prefs.set", {"preferences": {"autonomy": {"validation": "strict"}}})
    applied = ok(root, "import.apply", {"data": DATA})
    assert applied["validation_mode"] == "strict" and applied["usable_now"] == 0
    assert ok(root, "import.apply", {"data": {"centres_interet": ["Voile"]}, "validation_mode": "automatic"})[
        "usable_now"
    ]


def test_a_grouped_confirmation_is_one_decision_and_can_be_undone(blank_workspace):
    root = blank_workspace
    applied = ok(root, "import.apply", {"data": DATA, "validation_mode": "strict", "source": SOURCE})
    count = len(applied["new_ids"])
    assert total(root)["to_confirm"] == count
    stop = ask(root, "items.confirm", {"source": "cv fourni"})["result"]
    assert stop["needs_confirmation"] and stop["preview"]["count"] == count
    assert ok(root, "items.confirm", {"source": "autre source", "confirm": True})["confirmed"] == []
    done = ok(root, "items.confirm", {"lot": applied["lot"], "kinds": ["mission", "pastille"], "confirm": True})
    assert done["count"] == 4 and done["lot"].startswith("val-")  # two missions, two chips
    assert total(root)["to_confirm"] == count - 4
    back = ok(root, "items.undo", {"lot": done["lot"]})
    assert back["waiting_again"] == 4 and total(root)["to_confirm"] == count
    fails(root, "items.confirm", {"ids": ["x"], "source": "cv", "confirm": True}, "invalid_input")


def test_an_import_can_be_taken_back_as_a_whole(blank_workspace):
    root = blank_workspace
    before = total(root)["items"]
    applied = ok(root, "import.apply", {"data": DATA})
    assert total(root)["items"] > before
    stop = ask(root, "items.undo", {"lot": applied["lot"]})["result"]
    assert stop["needs_confirmation"] and stop["preview"]["count"] >= 1
    assert ok(root, "items.undo", {"lot": applied["lot"], "confirm": True})["removed"]
    assert total(root)["items"] == before
    fails(root, "items.undo", {"lot": "lot-inconnu", "confirm": True}, "not_found")


def test_a_contradiction_keeps_both_values_and_where_the_second_comes_from(blank_workspace):
    root = blank_workspace
    ok(root, "import.apply", {"data": DATA})
    later = {**DATA, "experiences": [{**DATA["experiences"][0], "periode": "2024 – 2027"}]}
    applied = ok(root, "import.apply", {"data": later, "source": "Ancien CV"})
    assert applied["added"] == 0 or not any(row["kind"] == "experience" for row in applied["to_review"])
    (conflict,) = applied["conflicts"]
    assert (conflict["field"], conflict["existing"], conflict["imported"]) == ("periode", "2024 – 2026", "2024 – 2027")
    experience = ok(root, "items.get", {"ids": [conflict["id"]]})["items"][0]
    assert experience["periode"] == "2024 – 2026"  # the library's value is untouched
    assert experience["tracking"]["conflit"][0]["valeur"] == "2024 – 2027"
    assert ok(root, "items.review")["totals"]["conflicts"] == 1
    stop = ask(root, "items.resolve", {"id": conflict["id"], "keep": "imported"})["result"]
    assert stop["needs_confirmation"]
    ok(root, "items.resolve", {"id": conflict["id"], "keep": "imported", "confirm": True})
    kept = ok(root, "items.get", {"ids": [conflict["id"]]})["items"][0]
    assert kept["periode"] == "2024 – 2027" and "conflit" not in kept.get("tracking", {})
    fails(root, "items.resolve", {"id": conflict["id"], "keep": "existing"}, "not_found")


def test_older_imports_are_re_read_against_the_sources_the_user_still_has(blank_workspace):
    root = blank_workspace
    ok(root, "import.apply", {"data": DATA, "validation_mode": "strict", "source": "import du fichier ancien-cv.md"})
    total_waiting = total(root)["to_confirm"]
    nothing = ok(root, "items.reassess", {})
    assert (
        nothing["verified"] is False and nothing["confirmed"] == 0 and "rien n’a pu être vérifié" in nothing["message"]
    )
    assert total(root)["to_confirm"] == total_waiting
    original = (
        "Développeuse Rust chez Atelier Océan. Écriture d'un service de traitement de fichiers en Rust. "
        "Langages : Rust, Python."
    )
    sources = [{"name": "ancien-cv.md", "markdown": original}]
    asked = ask(root, "items.reassess", {"sources": sources, "validation_mode": "strict"})["result"]
    assert asked["needs_confirmation"]
    done = ok(root, "items.reassess", {"sources": sources, "as_trust": "document", "origin": "import"})
    assert done["verified"] and done["confirmed"] == total_waiting - 1 and done["still_waiting"] == 1
    assert {
        row["tracking"].get("confiance") for row in ok(root, "items.list", {"status": "confirmed"})["items"][:3]
    } == {"document"}  # the level given is the one kept (« trust » would only have selected)
    (left,) = done["to_review"]
    assert "Organisation de la fête" in left["label"]  # a mission the source never says stays
    ok(root, "items.undo", {"lot": done["lot"]})
    assert total(root)["to_confirm"] == total_waiting


def test_the_preferences_have_defaults_and_refuse_what_is_not_valid(blank_workspace):
    root = blank_workspace
    default = ok(root, "prefs.get")["preferences"]
    assert default["target_fill"] == 92 and default["autonomy"]["validation"] == "automatic"
    changed = ok(root, "prefs.set", {"preferences": {"target_fill": 88, "editorial": {"tone": "technical"}}})
    assert changed["preferences"]["editorial"]["tone"] == "technical"
    assert changed["preferences"]["editorial"]["hook"] == "short"  # the rest of the group stays
    assert ok(root, "prefs.get")["defaults_changed"]["target_fill"] == 88
    fails(root, "prefs.set", {"preferences": {"target_fill": 20}}, "invalid_input")
    fails(root, "prefs.set", {"preferences": {"autonomy": {"validation": "whatever"}}}, "invalid_input")
    fails(root, "prefs.set", {"preferences": {"unknown": 1}}, "invalid_input")
    assert ok(root, "prefs.set", {"preferences": {"target_fill": 70}}, dry_run=True)["dry_run"]
    assert generation_prefs.get(root)["target_fill"] == 88  # a dry run keeps nothing
    assert ok(root, "prefs.set", {"reset": True})["preferences"]["target_fill"] == 92
