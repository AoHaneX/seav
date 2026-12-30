"""A whole session through the real window and the real profile editor (offscreen, on the starter workspace).

Open, read the progress on Accueil, fill the profile with the keyboard-and-mouse widgets, see the CV pages and the
preview follow, save, reopen (ids stable), then create the PDFs from the Exports space.
"""

from __future__ import annotations

import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
from types import SimpleNamespace

import pytest
from editor_helpers import identity_field, settle
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QComboBox, QLineEdit, QPlainTextEdit

from seav import engine, model, progress
from seav.selection_list import NEW_NOTE
from seav.window import CVS, EXPORTS, HOME, PROFILE, MainWindow


def open_window() -> MainWindow:
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    window.errors = []
    window.show_error = lambda title, text, status=None: window.errors.append((title, text))  # type: ignore[method-assign]
    window.opened = []
    window.open_path = lambda path: window.opened.append(Path(path))  # type: ignore[method-assign]
    window.show()
    return window


@pytest.fixture
def win(qt_app, workspace):
    window = open_window()
    yield window
    window.dirty = False
    window.close()


def widget(window, name: str, kind=QLineEdit):
    found = [w for w in window.profile_editor.findChildren(kind) if w.accessibleName() == name and w.isVisible()]
    assert len(found) == 1, f"{name!r}: {len(found)}"
    return found[0]


def type_into(field, text: str) -> None:
    field.setPlainText(text) if isinstance(field, QPlainTextEdit) else field.setText(text)


def press(button) -> None:
    assert button.isEnabled(), button.accessibleName()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def add_button(window) -> QAbstractButton:
    shown = [b for b in window.profile_editor.findChildren(QAbstractButton, "add") if b.isVisible()]
    return shown[-1]


def progress_of(window) -> tuple[int, dict[str, bool]]:
    window.show_page(HOME)
    return window.home.ring.percent, {card.step.key: card.step.done for card in window.home.cards}


def fill_profile(window) -> None:
    window.goto(PROFILE, "identite")
    settle(window)
    for key, text in (
        ("nom", "Camille Martin"),
        ("localisation", "Lyon"),
        ("email", "camille.martin@exemple.fr"),
        ("telephone", "06 12 34 56 78"),
    ):
        type_into(identity_field(window, key), text)

    window.goto(PROFILE, "liens")
    settle(window)
    type_into(widget(window, "Lien 1 : Nom affiché"), "Mon site")
    press(widget(window, "Lien 2 : Afficher dans les CV ATS", QAbstractButton))  # a link hidden in the ATS CV

    window.goto(PROFILE, "experiences")
    settle(window)
    type_into(widget(window, "Expérience 1 : Poste"), "Développeuse Python")
    press(
        next(b for b in window.profile_editor.findChildren(QAbstractButton) if b.text().endswith("Ajouter une mission"))
    )
    settle(window)
    missions = [w for w in window.profile_editor.findChildren(QPlainTextEdit) if "Mission" in w.accessibleName()]
    type_into(missions[-1], "Mission ajoutée à la main")
    press(add_button(window))  # a second experience
    settle(window)
    type_into(widget(window, "Expérience 4 : Poste"), "Technicienne support")
    type_into(widget(window, "Expérience 4 : Entreprise"), "Réseau Local")
    press(
        next(
            b
            for b in reversed(window.profile_editor.findChildren(QAbstractButton))
            if b.text().endswith("Ajouter une mission")
        )
    )
    settle(window)
    type_into(
        widget(window, "Expérience 4 : Mission 1 de l’expérience 4", QPlainTextEdit), "Assistance de premier niveau"
    )

    window.goto(PROFILE, "formations")
    settle(window)
    type_into(widget(window, "Formation 1 : Intitulé"), "Licence informatique")
    type_into(widget(window, "Formation 1 : Établissement"), "Université de Lyon")  # an example text left behind
    type_into(widget(window, "Formation 1 : Période"), "2019 – 2022")  # would keep the step undone

    window.goto(PROFILE, "competences")
    settle(window)
    chips = widget(window, "Ajouter une compétence, catégorie Python et programmation")
    for text in ("Qt", "Rust", "Tests"):  # (SQL is already an example chip: it would not count)
        chips.setFocus()
        chips.setText(text)
        QTest.keyClick(chips, Qt.Key.Key_Return)
        settle(window)

    window.goto(PROFILE, "langues")
    settle(window)
    level = next(c for c in window.profile_editor.findChildren(QComboBox) if c.accessibleName() == "Niveau en Anglais")
    level.setEditText("courant, C1")  # a free text next to the suggested levels

    window.goto(PROFILE, "projets")
    settle(window)
    press(add_button(window))
    settle(window)
    type_into(widget(window, "Projet 6 : Nom du projet"), "Planificateur d’équipe")

    window.goto(PROFILE, "certifications")
    settle(window)
    press(add_button(window))
    settle(window)
    type_into(widget(window, "Certification 1 : Intitulé"), "Certification PIX")
    type_into(widget(window, "Certification 1 : Adresse de vérification"), "https://pix.fr/verification")

    window.goto(PROFILE, "interets")
    settle(window)
    interest = widget(window, "Ajouter un centre d’intérêt")
    interest.setFocus()
    interest.setText("Escalade")
    QTest.keyClick(interest, Qt.Key.Key_Return)
    settle(window)


def test_filling_the_profile_moves_the_progress_and_reaches_the_cv_pages(win):
    percent, steps = progress_of(win)
    assert percent == 0 and not any(steps.values())
    fill_profile(win)
    after, steps = progress_of(win)
    assert after > percent and steps["identite"] and steps["parcours"] and steps["formations"]
    assert steps["competences"] and steps["langues"]

    new = win.profile
    assert [item["poste"] for item in new["experiences"]][-1] == "Technicienne support"
    assert new["certifications"][0]["titre"] == "Certification PIX" and new["centres_interet"][0]["texte"] == "Escalade"
    new_experience = new["experiences"][-1]
    win.show_page(CVS)  # the CVs follow the profile: the new experience arrives with its mission
    for cv_id in win.cv_ids:
        win.show_cv(cv_id)
        assert not win._editor_stale
        key = f"missions:{new_experience['id']}"
        assert win.cv_editor.lists[key].shown_identifiers() == list(new_experience["missions"])  # (if it is shown)
        assert new_experience["id"] not in win.cv_editor.lists["experiences"].shown_identifiers()  # ADR 0015
        assert win.cv_editor.lists["experiences"].row(new_experience["id"]).note.text() == NEW_NOTE


def test_a_saved_session_reopens_with_the_same_ids_and_the_same_files(win, workspace):
    fill_profile(win)
    assert win.save() is True and not win.errors
    saved_profile, saved_cvs = model.load_model(workspace)
    first = {path: path.read_bytes() for path in workspace.glob("*.yaml")}
    win.dirty = False
    win.close()

    again = open_window()
    try:
        assert again.base["profile"] == saved_profile and again.base["cvs"] == saved_cvs
        assert again.profile == saved_profile and not again.dirty
        assert again.save() is True  # nothing was edited: every id and every byte stays
        assert model.load_model(workspace) == (saved_profile, saved_cvs)
        assert {path: path.read_bytes() for path in workspace.glob("*.yaml")} == first
        ids = [e["id"] for e in saved_profile["experiences"]]
        assert len(ids) == len(set(ids)) == 4 and all(i.startswith("exp-") for i in ids)
    finally:
        again.dirty = False
        again.close()


def test_the_final_step_of_the_home_page_leads_to_the_to_do_list_then_to_what_is_left_of_the_example(win):
    fill_profile(win)
    win.show_page(HOME)
    card = next(card for card in win.home.cards if card.step.key == "export")
    assert not card.step.done and card.step.section == "autres"
    card.click()
    assert win.stack.currentWidget() is win.spaces[PROFILE] and win.profile_editor.current_section() == "autres"
    type_into(widget(win, "À confirmer : une chose par ligne", QPlainTextEdit), "")
    _, steps = progress_of(win)
    assert not steps["export"]  # the to-do list is empty, but example texts are still printed in the CV
    card = next(card for card in win.home.cards if card.step.key == "export")
    assert "exemple" in card.step.hint and card.step.space == "profil" and card.step.section
    left = progress.example_leftovers(win.profile, progress.starter_example())
    assert left and card.step.section == left[0][0]

    cleaned = win.profile  # the person replaces or removes every example item
    cleaned.update(liens=[], recommandations=[], methode="", localisation="Lyon")
    cleaned["formations"] = [item for item in cleaned["formations"] if item["titre"] == "Licence informatique"]
    cleaned["experiences"] = [
        item for item in cleaned["experiences"] if item["poste"] in {"Développeuse Python", "Technicienne support"}
    ]
    cleaned["projets"] = {k: v for k, v in cleaned["projets"].items() if v["nom"] == "Planificateur d’équipe"}
    cleaned["experiences"][0]["entreprise"] = "Atelier Dupont"  # typed over "Entreprise Exemple · Votre ville"
    win.profile_editor.load(cleaned)
    _, steps = progress_of(win)
    assert steps["export"]


def test_the_edit_survives_undo_and_redo_with_the_real_editor(win):
    before = copy.deepcopy(win.profile)
    win.goto(PROFILE, "identite")
    settle(win)
    type_into(identity_field(win, "nom"), "Camille Martin")
    win._commit_history()
    win.undo()
    assert win.profile == before and identity_field(win, "nom").text() == before["nom"]
    win.redo()
    assert win.profile["nom"] == "Camille Martin" and identity_field(win, "nom").text() == "Camille Martin"


@pytest.mark.slow
def test_the_pdfs_are_created_from_the_exports_space_and_listed(win, workspace, pump):
    fill_profile(win)
    win.show_page(EXPORTS)
    page = win.exports_page
    page.set_formats(["graphique", "ats"])
    win.export()
    assert pump(lambda: not win.busy, 240), "l’export n’a pas fini"
    names = sorted(file.name for file in (workspace / "output").glob("*.pdf"))
    assert len(names) == 2 and names[0].endswith("_ATS.pdf") and names[1].endswith("_graphique.pdf")
    assert sorted(b.accessibleName() for b in page.open_buttons) == sorted(f"Ouvrir {name}" for name in names)
    # the final render stays blocked while the to-do list of the starter is not empty
    page.draft.set_value("final")
    win.export()
    assert not win.busy and "Export final bloqué" in win.errors[-1][1]
    win.goto(PROFILE, "autres")
    type_into(widget(win, "À confirmer : une chose par ligne", QPlainTextEdit), "")
    win.export()
    assert pump(lambda: not win.busy, 240), "l’export final n’a pas fini"
    assert len(list((workspace / "output").glob("*.pdf"))) == 4
    assert engine.ROOT == workspace
