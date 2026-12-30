"""How an item answers a job offer (ADR 0026): the lexicon, what must never be confused, and a score with readable parts."""

from __future__ import annotations

import pytest

from seav import offer_match as om

SAME = [
    ("PostgreSQL", "Postgres"),
    ("JavaScript", "JS"),
    ("TypeScript", "TS"),
    ("Django REST Framework", "DRF"),
    ("API REST", "REST API"),
    ("POO", "OOP"),
    ("tests unitaires", "unit testing"),
    ("CI/CD", "intégration continue"),
    ("S3", "Amazon S3"),
    ("back-end", "backend"),
    ("front-end", "frontend"),
    ("Kubernetes", "k8s"),
]
APART = [
    ("Java", "JavaScript"),
    ("C++", "C#"),
    ("SQL", "NoSQL"),
    ("React", "React Native"),
    ("Docker", "Kubernetes"),
]


def concepts_of(text: str) -> set[str]:
    return {c for c in om.concepts(text) if not c.startswith("w:")}


@pytest.mark.parametrize(("one", "other"), SAME)
def test_two_spellings_of_one_thing_are_one_concept(one, other):
    assert concepts_of(one) == concepts_of(other) != set()


@pytest.mark.parametrize(("one", "other"), APART)
def test_look_alikes_are_never_merged(one, other):
    assert concepts_of(one) and concepts_of(other) and not concepts_of(one) & concepts_of(other)
    aim = om.aim_of(f"Poste : {one}")
    assert (
        om.fit(other, aim).matched == ()
    )  # an item about the other one does not answer this offer (at most it is near)


def test_a_french_word_is_not_a_technology():
    assert "ci-cd" not in om.concepts("voir le document ci-joint et ci-dessous")
    assert "cpp" not in om.concepts("c'est une bonne équipe") and "csharp" not in om.concepts("c'est une bonne équipe")


def test_an_item_that_answers_the_offer_outranks_a_neighbour_which_outranks_a_stranger():
    aim = om.aim_of("Développeur Java : Java, tests unitaires")
    direct, neighbour, stranger = (om.fit(text, aim) for text in ("Java", "JUnit", "Vue.js"))
    assert direct.relevance > neighbour.relevance > stranger.relevance == 0
    assert direct.matched == ("Java",) and not direct.related
    assert neighbour.related and "Java" in neighbour.related and not neighbour.matched  # near, never "knows how to"
    assert "sans le dire" in neighbour.reason


def test_a_score_has_readable_parts_and_one_match_never_says_one_hundred():
    aim = om.aim_of("Python, Django, PostgreSQL, API REST, Docker", printed="Python")
    one = om.fit("Docker", aim)
    assert 0 < one.relevance < 60 and set(one.parts) == {"direct", "transferable", "complementarity", "redundancy"}
    many = om.fit("API REST Django PostgreSQL Docker", aim)
    assert many.relevance > one.relevance and many.relevance <= 100 and many.confidence == "high"


def test_what_the_cv_already_says_is_worth_less_than_what_it_adds():
    aim = om.aim_of("Python, Docker", printed="Python")
    assert om.fit("Docker", aim).relevance > om.fit("Python", aim).relevance


def test_the_same_item_is_read_differently_by_two_offers():
    java = om.aim_of("Développeur Java Spring Oracle")
    front = om.aim_of("Développeur front-end Vue.js TypeScript")
    mission = "Créé un jeu de démineur en Vue.js."
    assert om.fit(mission, java).relevance == 0 < om.fit(mission, front).relevance


def test_the_job_of_the_item_counts_for_less_than_its_own_words():
    aim = om.aim_of("Développeur Python")
    own = om.fit("Scripts Python d'import", aim, "Développeur Java")
    around = om.fit("Reprise d'un module", aim, "Développeur Python")
    assert own.relevance > around.relevance > 0 and around.around == ("Python",)


def test_a_name_the_offer_capitalises_counts_even_when_the_lexicon_does_not_know_it():
    aim = om.aim_of("Développeur confirmé. Vous maîtrisez Rust et Terraform ; la rigueur est appréciée.")
    assert om.fit("Rust avancé", aim).relevance >= 25 and om.fit("Rust avancé", aim).confidence == "medium"
    assert om.fit("Déploiement avec Terraform", aim).relevance >= 25
    assert om.fit("Rigueur dans le suivi des tickets", aim).relevance < 25  # a common word is not a technology


def test_the_words_the_reports_tell_back_are_the_offers_own_spelling():
    names = set(om.aim_of("Ingénieur DevOps : Prometheus, tests d'API, installateurs Windows.").names.values())
    assert {"Devops", "Prometheus", "API", "Windows"} <= names  # not « Devop », « Prometheu », « Api », « Window »
