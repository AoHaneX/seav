"""The suggestions search the whole library and read the offer apart from the CV's title (ADR 0027)."""

from __future__ import annotations

from test_api import ask, ok

from seav import coverage

OFFER = "Nous recherchons une développeuse FastAPI pour concevoir des API REST sécurisées avec PostgreSQL."
LIBRARY = {
    "nom": "Camille Test",
    "experiences": [
        {
            "poste": "Développeuse Python",
            "entreprise": "Atelier Océan",
            "periode": "2024 – 2026",
            "missions": ["Conception d'une API REST avec FastAPI et PostgreSQL pour le suivi des commandes."],
        }
    ],
    "competences": [
        {"titre": "Backend et collecte", "elements": ["Django", "DRF", "FastAPI", "JWT", "API REST"]},
        {"titre": "Langages", "elements": ["Java", "Oracle", "SQL"]},
    ],
}


def suggestions(root, cv, **args):
    return ok(root, "document.suggest", {"cv": cv, "measure": False, "limit": 12, **args})["items"]


def make_cv(root, title, **extra):
    ok(root, "import.apply", {"data": LIBRARY})
    return ok(root, "document.create", {"name": title, "select": "none", "title": title, **extra})["cv"]


def test_a_skill_of_a_group_the_cv_does_not_print_is_offered_with_its_group(blank_workspace):
    root = blank_workspace
    cv = make_cv(root, "CV vierge")
    rows = suggestions(root, cv, offer=OFFER)
    chips = {row["label"]: row for row in rows if row["type"] == "chip"}
    assert {"FastAPI", "API REST"} <= set(chips)
    group = chips["FastAPI"]["parent"]
    assert chips["FastAPI"]["parent_selected"] is False and chips["FastAPI"]["parent_label"] == "Backend et collecte"
    assert "Django" not in chips  # what the offer does not ask stays out
    picks = [row for row in rows if row["label"] in ("FastAPI", "API REST")]
    select = coverage.select_args(picks)
    assert select["competences"] == [group]  # the group comes with the skills the offer asks
    assert sorted(select["pastilles"][group]) == sorted(row["id"] for row in picks)
    ok(root, "document.select", {"cv": cv, **select, "mode": "add"})
    printed = ok(root, "document.get", {"cv": cv})
    assert "Backend et collecte" in str(printed["selection"]) or group in str(printed)


def test_a_mission_of_an_experience_the_cv_does_not_print_is_offered_with_it(blank_workspace):
    root = blank_workspace
    cv = make_cv(root, "CV vierge")
    row = next(row for row in suggestions(root, cv, offer=OFFER) if row["type"] == "mission")
    assert row["parent_selected"] is False and row["parent_label"].startswith("Développeuse Python")
    select = coverage.select_args([row])
    assert select["experiences"] == [{"id": row["parent"], "missions": [row["id"]]}]


def test_a_group_picked_as_a_whole_keeps_all_its_skills():
    rows = [
        {"rubric": "competences", "part": "item", "id": "g", "parent": ""},
        {"rubric": "competences", "part": "pastilles", "id": "c1", "parent": "g", "parent_selected": False},
    ]
    select = coverage.select_args(rows)
    assert select == {"competences": ["g"]}


def test_the_job_title_of_the_cv_never_becomes_a_keyword_of_the_offer(blank_workspace):
    root = blank_workspace
    cv = make_cv(root, "Développeur Java junior")
    rows = suggestions(root, cv, offer=OFFER)
    java = next((row for row in rows if row["label"] == "Java"), None)
    assert java is None or "Java" not in java["matched_offer_keywords"]  # said by the title, not asked by the offer
    fast = next(row for row in rows if row["label"] == "FastAPI")
    assert "FastAPI" in fast["matched_offer_keywords"] and fast["offer_relevance"] >= 30
    assert all(
        value % 5 == 0 for value in (fast["offer_relevance"], fast["transferable_relevance"], fast["complementarity"])
    )
    answer = ask(root, "document.suggest", {"cv": cv, "measure": False, "offer": "Java Spring Boot", "limit": 12})
    java = next(row for row in answer["result"]["items"] if row["label"] == "Java")
    assert java["matched_offer_keywords"] == ["Java"]  # the offer does ask it: now it counts
