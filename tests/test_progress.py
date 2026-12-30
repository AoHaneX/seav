"""How far the profile is from a usable CV: honest steps (pure logic, no Qt)."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from seav import model, progress, workspace


def starter():
    """The starter workspace, as the model loads it: only example texts."""
    profile, cvs = model.load_model(workspace.DEMO)
    return profile, cvs


def steps_by_key(profile, cvs, example=True):
    items = progress.steps(profile, cvs, progress.starter_example() if example else None)
    return {step.key: step for step in items}


def completed():
    """A profile of a real person: nothing of it comes from the starter, nothing is left to confirm."""
    profile, cvs = starter()
    profile.update(nom="Camille Martin", localisation="Lyon", email="camille@mail.fr", telephone="06 12 34 56 78")
    profile["a_confirmer"] = []
    profile["experiences"] = [
        model.blank_item("experiences", "exp-1") | {"poste": "Vendeuse", "entreprise": "Boulangerie Dupont"}
    ]
    profile["formations"] = [model.blank_item("formations", "for-1") | {"titre": "CAP Commerce", "organisme": "CFA"}]
    profile["competences"] = {
        "#1": {
            "titre": "Vente",
            "elements": [{"id": f"ele-{n}", "texte": text} for n, text in enumerate(("Caisse", "Accueil", "Conseil"))],
        }
    }
    profile["langues"] = [
        {"id": "lan-1", "nom": "Français", "niveau": "langue maternelle"},
        {"id": "lan-2", "nom": "Anglais", "niveau": "B1"},
    ]
    profile["projets"] = {}
    profile["recommandations"], profile["liens"] = [], []
    profile["methode"] = ""
    for cv in cvs.values():
        cv["accroche"] = "Vendeuse motivée, je cherche un poste en boulangerie."
    return profile, cvs


def test_the_starter_files_count_for_nothing():
    profile, cvs = starter()

    items = progress.steps(profile, cvs, progress.starter_example())

    assert [step.key for step in items] == [
        "identite",
        "accroche",
        "parcours",
        "formations",
        "competences",
        "langues",
        "export",
    ]
    assert not any(step.done for step in items) and progress.percentage(items) == 0


def test_without_the_example_only_the_obvious_placeholders_are_caught():
    profile, cvs = starter()

    done = {key for key, step in steps_by_key(profile, cvs, example=False).items() if step.done}

    assert "identite" not in done and "accroche" not in done and "parcours" not in done  # "Prénom NOM", "Votre ville"
    assert {"formations", "competences", "langues"} <= done  # example texts nobody can tell from real ones


def test_a_complete_profile_is_one_hundred_percent():
    profile, cvs = completed()

    items = progress.steps(profile, cvs, progress.starter_example())

    assert all(step.done for step in items) and progress.percentage(items) == 100
    assert [step.space for step in items if step.key == "export"] == ["exports"]


@pytest.mark.parametrize(
    ("edit", "key", "section", "hint"),
    [
        (lambda p, c: p.update(nom="Prénom NOM"), "identite", "identite", "nom"),
        (lambda p, c: p.update(email="", telephone=""), "identite", "identite", "e-mail"),
        (
            lambda p, c: p.update(email="prenom.nom@example.com", telephone="+33 6 00 00 00 00"),
            "identite",
            "identite",
            "e-mail",
        ),
        (lambda p, c: [cv.update(accroche="") for cv in c.values()], "accroche", None, "phrase"),
        (lambda p, c: [cv.update(accroche="Je vis à Votre ville") for cv in c.values()], "accroche", None, "phrase"),
        (lambda p, c: p.update(experiences=[], projets={}), "parcours", "experiences", "expérience"),
        (lambda p, c: p.update(formations=[]), "formations", "formations", "formation"),
        (lambda p, c: p["competences"]["#1"]["elements"].pop(), "competences", "competences", "3 compétences"),
        (lambda p, c: p.update(langues=[]), "langues", "langues", "langue"),
        (lambda p, c: p.update(a_confirmer=["Vérifier mon numéro"]), "export", "autres", "Vérifier mon numéro"),
        (lambda p, c: p.update(email=""), "export", "identite", "e-mail"),
    ],
)
def test_each_missing_thing_undoes_only_its_step_and_says_where_to_go(edit, key, section, hint):
    profile, cvs = completed()
    edit(profile, cvs)

    items = steps_by_key(profile, cvs)

    undone = [step for step in items.values() if not step.done]
    assert key in [step.key for step in undone]
    step = items[key]
    assert hint.casefold() in step.hint.casefold()
    assert step.section == section or (key == "accroche" and step.section in cvs)
    assert step.space == {"accroche": "cvs", "export": "profil"}.get(key, "profil")


def test_a_project_alone_is_a_journey_and_leads_to_the_projects():
    profile, cvs = completed()
    profile["experiences"] = []
    profile["projets"] = {"site": model.PROJECT_SPEC | {"nom": "Mon site", "description": "Un site."}}

    step = steps_by_key(profile, cvs)["parcours"]

    assert step.done and step.section == "projets" and "1 projet" in step.hint


def test_an_example_item_left_untouched_is_not_filled_in_but_a_changed_one_is():
    profile, cvs = completed()
    example = progress.starter_example()
    profile["formations"] = [copy.deepcopy(example["formations"][1])]  # the "Python initiation" of the starter, as is
    assert not steps_by_key(profile, cvs)["formations"].done
    profile["formations"][0]["periode"] = "Été 2023"
    assert steps_by_key(profile, cvs)["formations"].done


def test_skills_count_only_when_they_differ_from_the_example():
    profile, cvs = completed()
    example = progress.starter_example()
    profile["competences"] = copy.deepcopy(example["competences"])
    assert not steps_by_key(profile, cvs)["competences"].done
    profile["competences"]["#1"]["titre"] = (
        "Mon groupe"  # the same chips under another category name: still the example
    )
    assert not steps_by_key(profile, cvs)["competences"].done
    profile["competences"]["#1"]["elements"] = [
        {"id": f"ele-n{n}", "texte": text} for n, text in enumerate(("Rust", "Go", "Zig"))
    ]
    profile["competences"] = {"#1": profile["competences"]["#1"]}
    assert steps_by_key(profile, cvs)["competences"].done


def test_the_languages_of_the_example_are_to_be_checked_not_taken_for_granted():
    profile, cvs = completed()
    profile["langues"] = copy.deepcopy(progress.starter_example()["langues"])

    step = steps_by_key(profile, cvs)["langues"]

    assert not step.done and "exemple" in step.hint
    profile["langues"].pop()  # only part of the example is left: still the example
    assert not steps_by_key(profile, cvs)["langues"].done
    profile["langues"].append({"id": "lan-9", "nom": "Italien", "niveau": "notions"})
    assert steps_by_key(profile, cvs)["langues"].done


def test_example_text_that_is_still_there_keeps_the_final_export_step_undone():
    profile, cvs = completed()
    example = progress.starter_example()
    profile["experiences"].append(copy.deepcopy(example["experiences"][1]))  # "Agence Exemple · Votre ville"
    profile["localisation"] = "Votre ville"

    step = steps_by_key(profile, cvs)["export"]

    assert not step.done and "1 expérience" in step.hint and "1 coordonnée" in step.hint
    assert step.space == "profil" and step.section == "identite"
    assert progress.percentage(progress.steps(profile, cvs, example)) < 100


def test_the_final_export_step_needs_the_name_and_the_contacts_first():
    profile, cvs = starter()
    profile["a_confirmer"] = []  # the only thing the engine's final gate looks at

    step = steps_by_key(profile, cvs)["export"]

    assert not step.done and step.section == "identite" and "coordonnées" in step.hint


def test_the_real_name_is_empty_for_a_placeholder():
    example = progress.starter_example()
    assert progress.real_name({"nom": "Camille Martin"}, example) == "Camille Martin"
    assert progress.real_name({"nom": "Prénom NOM"}, example) == ""
    assert progress.real_name({"nom": "  "}, example) == ""
    assert progress.real_name({"nom": example["nom"]}, example) == ""


def test_the_percentage_rounds_to_a_whole_number_and_an_empty_list_is_zero():
    profile, cvs = completed()
    items = progress.steps(profile, cvs, progress.starter_example())
    assert progress.percentage(items[:3]) == 100
    undone = [progress.Step("x", "x", False, "", "profil")]
    assert progress.percentage([*items[:2], *undone]) == 67
    assert progress.percentage([]) == 0


def test_the_sections_a_step_leads_to_exist_in_the_profile_editor_list():
    profile, cvs = starter()
    sections = {step.section for step in progress.steps(profile, cvs) if step.space == "profil" and step.section}
    assert sections <= set(progress.SECTION_KEYS)


@pytest.mark.parametrize("home_is_set", [True, False])
def test_the_pure_modules_load_no_widget_library(tmp_path, home_is_set):
    """The modules the rules call Qt-free stay so (a subprocess: nothing else may have imported Qt before)."""
    import os
    import subprocess
    import sys

    code = (
        "import sys; import seav.model, seav.migration, seav.languages, seav.document, seav.cv_manager, "
        "seav.history, seav.engine, seav.progress; "
        "print(sorted(name for name in sys.modules if name.startswith('PySide6.Qt') and name != 'PySide6.QtCore'))"
    )
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
    env.pop("SEAV_HOME", None)
    if home_is_set:
        env["SEAV_HOME"] = str(tmp_path / "home")

    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True).stdout

    assert out.strip() == "[]"  # QtCore alone may be there (the Documents folder lookup), never a widget or a GUI part
