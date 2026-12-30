"""Compose a CV for a job from the whole library (ADR 0027): periods, what structures a career, the honest plan, the
generation with and without a print engine, and the profile left alone."""

from __future__ import annotations

from datetime import date

import pytest
from test_api import ask, ok
from test_api_improve import failed_prints

from seav import generate, itemkinds
from seav.api import rendering

TODAY = date(2026, 12, 31)
JAVA_OFFER = (
    "Développeur Java junior : conception et maintenance d'applications Java avec Spring Boot, Hibernate, SQL et Oracle, "
    "tests unitaires JUnit, Git, intégration continue."
)
LIBRARY = {
    "nom": "Camille Test",
    "email": "camille@example.org",
    "telephone": "06 01 02 03 04",
    "experiences": [
        {
            "poste": "Développeuse Python Junior",
            "entreprise": "Atelier Océan",
            "contrat": "Alternance",
            "periode": "Mars 2025 – aujourd'hui",
            "missions": [
                "Développement et maintenance de collecteurs en Python par extraction de données.",
                "Automatisation de la validation des fichiers YAML et des déploiements en CI/CD.",
                "Fiabilisation de bibliothèques Python internes : correction de défauts et ajout de tests pytest.",
                "Prise en charge autonome du cycle complet de correctifs et d'évolutions.",
            ],
        },
        {
            "poste": "Développeuse Java",
            "entreprise": "Département",
            "contrat": "Stage",
            "periode": "Mai – juin 2022",
            "missions": [
                "Développement en Java d'un module d'import de fichiers Excel vers Oracle.",
                "Écriture de tests unitaires du module.",
            ],
        },
        {
            "poste": "Développeuse JavaScript",
            "entreprise": "Musée",
            "contrat": "Stage",
            "periode": "Janvier – février 2023",
            "missions": ["Création d'une interface en Vue.js pour le catalogue."],
        },
    ],
    "competences": [
        {"titre": "Langages", "elements": ["Java", "Python", "SQL", "Oracle", "JavaScript"]},
        {"titre": "Outils", "elements": ["Git", "Docker", "pytest"]},
    ],
    "projets": [
        {
            "nom": "ReefKit",
            "type": "Personnel",
            "description": "Suite d'applications de bureau en Python.",
            "stack": "Python, PySide6",
        }
    ],
    "formations": [{"titre": "Licence informatique", "organisme": "Université", "periode": "2021 – 2024"}],
    "langues": [{"nom": "Anglais", "niveau": "B2"}],
}


@pytest.fixture
def library(blank_workspace):
    ok(blank_workspace, "import.apply", {"data": LIBRARY})
    return blank_workspace


def labels(root, ids):
    found = {row["id"]: row["label"] for row in ok(root, "items.list", {"limit": 200})["items"]}
    return [found.get(i, i) for i in ids]


@pytest.mark.parametrize(
    ("text", "months", "ends_now"),
    [
        ("Mars 2025 – aujourd'hui – fin d'alternance prévue en mars 2027", 22, True),
        ("Janvier – février 2023", 2, False),
        ("Mai – juin 2022", 2, False),
        ("2022 – 2024", 24, False),
        ("2023", 6, False),
        ("Septembre 2021 – présent", 64, True),
    ],
)
def test_the_free_text_periods_of_real_cvs_are_read(text, months, ends_now):
    period = generate.parse_period(text, TODAY)
    assert generate.months_of(period) == months
    assert (period[1] == TODAY.year * 12 + TODAY.month) is ends_now


def test_a_period_without_a_year_is_unknown_not_empty():
    assert generate.parse_period("", TODAY) is None and generate.parse_period("quelques mois", TODAY) is None


def test_a_two_year_alternance_structures_a_career_and_a_short_internship_does_not():
    alternance = {
        "periode": "Mars 2024 – aujourd'hui",
        "contrat": "Alternance",
        "missions": {f"m{i}": "x" for i in range(6)},
    }
    internship = {"periode": "Mai – juin 2022", "contrat": "Stage", "missions": {"a": "x", "b": "y"}}
    long = generate.experience_value(alternance, TODAY)
    short = generate.experience_value(internship, TODAY)
    assert long[2] and not short[2] and long[0] > short[0] + 30


def test_custom_weights_are_normalised():
    strategy = generate.strategy_of("custom", {"offer": 2, "transfer": 0, "value": 2, "complement": 0})
    assert strategy.offer == strategy.value == 0.5 and strategy.transfer == 0


def test_the_plan_keeps_what_structures_the_career_and_what_the_offer_asks(library):
    plan = ok(library, "document.plan", {"offer": JAVA_OFFER, "job_title": "Développeur Java junior", "explain": True})
    items = {row["id"]: row for row in plan["items"]}
    texts = [row["label"] for row in items.values()]
    assert any("Développement en Java d'un module" in text for text in texts)  # the Java internship: asked directly
    assert any("CI/CD" in text or "pytest" in text for text in texts)  # the alternance is kept whatever the offer says
    assert not any("Vue.js" in text for text in texts)  # a short internship about something else is not
    java = next(row for row in items.values() if "module d'import" in row["label"])
    assert java["level"] == 1 and "Java" in java["matched_offer_keywords"] and java["offer_relevance"] >= 30
    structuring = [row for row in items.values() if row["level"] == 3]
    assert structuring and all(row["professional_value"] >= 60 for row in structuring)  # what the alternance weighs
    assert plan["match"]["level"] in ("strong", "partial") and plan["hook_suggestion"].startswith(
        "Développeur Java junior"
    )


def test_what_the_offer_asks_and_the_profile_lacks_is_said_never_added(library):
    plan = ok(library, "document.plan", {"offer": JAVA_OFFER, "job_title": "Développeur Java junior", "explain": True})
    assert {"Spring", "Hibernate"} <= set(plan["missing_skills"])
    assert plan["transferable_from"]  # said as close to Java, never as a skill of the person
    held = {found.id for found in itemkinds.iter_items(_profile_of(library))}
    assert {row["id"] for row in plan["items"]} <= held  # every pick is an item the library already holds
    assert "Spring" not in " ".join(row["label"] for row in plan["items"])
    assert "Ne pas l’inventer" in " ".join(plan["recommendations"])


def _profile_of(root):
    from seav.api import core

    call = core.Call("t", core.Args({}), root)
    try:
        return call.read().profile("fr")
    finally:
        call.close()


def test_a_weak_match_is_honest_and_the_cv_is_still_complete(library):
    plan = ok(
        library,
        "document.plan",
        {"offer": "Ingénieur firmware embarqué : Rust, C++, FreeRTOS, microcontrôleurs, CAN bus."},
    )
    assert plan["match"]["level"] == "weak" and plan["match"]["covered"] == 0
    assert "Correspondance faible" in " ".join(plan["recommendations"])
    assert (
        plan["selected"]["experiences"] >= 1 and plan["selected"]["education"] == 1
    )  # still a whole CV, nothing invented
    assert "Rust" in plan["missing_skills"]


def test_generate_makes_a_new_cv_and_leaves_the_profile_and_the_other_cvs_alone(library):
    ok(library, "document.create", {"name": "Mon CV de référence", "select": "all", "type": "reference"})
    before = ok(library, "items.list", {"limit": 200})["items"]
    other = ok(library, "document.get", {"cv": "mon-cv-de-reference"})
    made = ok(
        library,
        "document.generate",
        {"offer": JAVA_OFFER, "job_title": "Développeur Java junior", "optimize_layout": False, "name": "Offre Java"},
    )
    assert made["applied"] and made["type"] == "unique" and made["cv"] == "offre-java"
    assert made["hook"]["source"] == "template" and made["layout"]["measurement_status"] == "not_requested"
    assert made["status"] == "ready_unmeasured" and made["estimate"]["basis"] == "estimate"
    assert ok(library, "items.list", {"limit": 200})["items"] == before  # the profile is untouched
    assert ok(library, "document.get", {"cv": "mon-cv-de-reference"}) == other
    mine = ok(library, "document.get", {"cv": "offre-java"})
    assert mine["title"] == "Développeur Java junior" or "Java" in str(mine)


def test_an_offer_alone_gives_a_hook_from_the_cv_and_never_a_made_up_title(library):
    made = ok(library, "document.generate", {"offer": JAVA_OFFER, "optimize_layout": False, "name": "Sans poste"})
    assert (
        made["hook"]["source"] == "template" and made["hook"]["text"].endswith(".") and "—" not in made["hook"]["text"]
    )
    assert "Aucun poste visé" in " ".join(made["recommendations"])
    assert not any("accroche-vide" in str(issue) for issue in made["issues"])
    assert ok(library, "document.get", {"cv": "sans-poste"})["title"] == ""  # told, not guessed


def test_generate_with_an_agent_hook_and_a_dry_run(library):
    args = {
        "offer": JAVA_OFFER,
        "job_title": "Développeur Java junior",
        "optimize_layout": False,
        "hook": "Mon accroche.",
    }
    preview = ok(library, "document.generate", args, dry_run=True)
    assert preview["dry_run"] and not preview["applied"] and preview["select"]
    assert ask(library, "document.get", {"cv": "developpeur-java-junior"})["ok"] is False  # nothing was made
    made = ok(library, "document.generate", args)
    assert made["hook"] == {"text": "Mon accroche.", "source": "agent"}


def test_without_a_print_engine_the_cv_is_made_and_nothing_is_taken_out_for_want_of_a_measure(library, monkeypatch):
    monkeypatch.setattr(rendering, "measure_cv", failed_prints("render_engine_unavailable"))
    made = ok(
        library,
        "document.generate",
        {"offer": JAVA_OFFER, "job_title": "Développeur Java junior", "name": "Sans moteur"},
    )
    assert made["layout"] == {"measurement_status": "unavailable"}
    assert made["status"] == "ready_unmeasured", (made["issues"], made.get("to_confirm_shown"))
    assert not [name for name in made["issues"] if name.startswith("measure.")]  # advice, not a problem of the CV
    assert made["selected"]["experiences"] >= 2 and made["selected"]["missions"] >= 4
    assert "non mesurée" in " ".join(made["recommendations"])


def test_generating_needs_a_job_and_the_preferences_are_the_defaults(library):
    assert ask(library, "document.plan", {})["error"]["code"] == "invalid_input"
    ok(library, "prefs.set", {"preferences": {"strategy": "career", "autonomy": {"application_cvs": False}}})
    plan = ok(library, "document.plan", {"job_title": "Développeur"})
    assert plan["strategy"] == "career"
    made = ok(library, "document.generate", {"job_title": "Développeur", "optimize_layout": False})
    assert made["type"] == "reference"
