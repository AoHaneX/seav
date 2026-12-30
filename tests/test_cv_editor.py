"""The editor of one CV on the V2 model: fields, selections, per-format overrides, missions, chips, refresh."""

from __future__ import annotations

import copy

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QScrollArea

from seav import cv_editor, cv_manager, model, selection_list
from seav.cv_editor import CVEditor


@pytest.fixture
def profile(workspace):
    return model.load_profile(workspace)


@pytest.fixture
def cv(workspace):
    return model.load_cv(workspace, "web")


@pytest.fixture
def editor(qt_app, profile, cv):
    widget = CVEditor()
    widget.resize(700, 900)
    widget.open(cv, profile, "Web")
    widget.show()
    QApplication.processEvents()
    yield widget
    widget.close()


def texts(widget):
    return [label.text() for label in widget.findChildren(QLabel)]


def test_the_fields_show_the_cv_and_write_into_it_in_place_and_say_changed(editor, cv):
    seen = []
    editor.changed.connect(lambda: seen.append(1))
    assert editor.title_edit.text() == cv["titre"] and editor.pages_combo.currentData() == 1
    assert editor.format_combo.currentData() == "ats.html"

    editor.title_edit.setText("  Nouveau titre ")
    editor.hook_edit.setPlainText("Une accroche.")
    editor.pages_combo.setCurrentIndex(editor.pages_combo.findData(3))
    editor.format_combo.setCurrentIndex(editor.format_combo.findData("visuel.html"))

    assert (cv["titre"], cv["accroche"], cv["max_pages"], cv["template"]) == (
        "Nouveau titre",
        "Une accroche.",
        3,
        "visuel.html",
    )
    assert len(seen) == 4
    assert [editor.pages_combo.itemData(i) for i in range(editor.pages_combo.count())] == [1, 2, 3, 4, 5]


def test_the_fields_have_accessible_names_that_say_which_cv_they_belong_to(editor):
    assert editor.title_edit.accessibleName() == "Titre du CV Web"
    assert editor.pages_combo.accessibleName() == "Nombre de pages maximum du CV Web"
    assert editor.format_combo.accessibleName() == "Format par défaut du CV Web"
    assert editor.lists["projets"].accessibleName() == "Projets du CV Web"


def test_every_section_has_a_list_and_a_row_per_item_of_the_profile_shown_first(editor, cv, profile):
    assert editor.lists["projets"].identifiers() == ["bibliotheque", "portfolio", "meteo", "budget", "quiz"]
    assert editor.lists["projets"].shown_identifiers() == cv["projets"]
    assert editor.lists["experiences"].shown_identifiers() == ["exp-1", "exp-2", "exp-3"]
    assert editor.lists["rubriques:ats"].shown_identifiers() == cv["formats"]["ats"]["rubriques"]
    for key in ("competences", "formations", "langues", "rubriques:graphique"):
        assert key in editor.lists
    assert all(
        profile["projets"][i]["nom"] in row.label.text()
        for i, row in zip(editor.lists["projets"].identifiers(), editor.lists["projets"].rows, strict=True)
    )


def test_hiding_and_moving_a_row_writes_the_selection_of_the_cv(editor, cv):
    projects = editor.lists["projets"]
    projects.row("portfolio").eye.click()
    projects.move_to("meteo", 0)

    assert cv["projets"] == ["meteo", "bibliotheque"]
    editor.lists["rubriques:ats"].row("langues").eye.click()
    assert "langues" not in cv["formats"]["ats"]["rubriques"] and "langues" in cv["formats"]["graphique"]["rubriques"]


def test_the_selection_is_shared_by_default_and_the_switch_gives_the_ats_its_own(editor, cv):
    assert "projets" not in cv["formats"]["ats"] and "projets:ats" not in editor.lists
    assert editor.switches["projets"].text() == cv_editor.TO_SEPARATE

    editor.switches["projets"].click()

    assert cv["formats"]["ats"]["projets"] == ["bibliotheque", "portfolio", "meteo"]  # copied from the shared list
    assert editor.switches["projets"].text() == cv_editor.TO_SHARED
    assert (
        {"projets:graphique", "projets:ats"} <= set(editor.lists)
        and "projets" not in editor.lists
        and editor.switches["projets"].hasFocus()
    )
    editor.lists["projets:ats"].row("portfolio").eye.click()
    assert cv["formats"]["ats"]["projets"] == ["bibliotheque", "meteo"] and cv["projets"] == [
        "bibliotheque",
        "portfolio",
        "meteo",
    ]
    editor.lists["projets:graphique"].row("quiz").eye.click()  # the graphic list edits the shared selection
    assert cv["projets"][-1] == "quiz" and "quiz" not in cv["formats"]["ats"]["projets"]


def test_each_format_resolves_its_own_selection_when_they_are_separate(editor, cv, profile):
    editor.switches["projets"].click()
    editor.lists["projets:ats"].row("portfolio").eye.click()  # hidden only in the ATS format
    editor.lists["projets:graphique"].row("meteo").eye.click()  # hidden only in the graphic format

    graphic = [project["nom"] for project in model.resolve_composed(profile, cv, "graphique")["projets"]]
    ats = [project["nom"] for project in model.resolve_composed(profile, cv, "ats")["projets"]]

    names = {key: profile["projets"][key]["nom"] for key in ("bibliotheque", "portfolio", "meteo")}
    assert graphic == [names["bibliotheque"], names["portfolio"]]
    assert ats == [names["bibliotheque"], names["meteo"]]


def test_switching_back_returns_to_the_shared_selection_without_asking_and_announces_it(editor, cv):
    said = []
    editor.announce.connect(said.append)
    editor.switches["projets"].click()
    editor.lists["projets:ats"].row("portfolio").eye.click()
    changes = []
    editor.changed.connect(lambda: changes.append(1))

    editor.switches["projets"].click()

    assert "projets" not in cv["formats"]["ats"] and "projets:ats" not in editor.lists and changes
    assert editor.switches["projets"].text() == cv_editor.TO_SEPARATE
    assert any("reprend la sélection" in text for text in said)


def test_an_optional_section_without_item_in_the_profile_says_so_and_offers_the_profile(editor):
    seen = []
    editor.profile_requested.connect(seen.append)
    block = editor.blocks["certifications"]

    assert "Aucune certification dans votre profil" in " ".join(texts(block))
    assert "certifications" not in editor.lists and "certifications" not in editor.switches
    button = next(b for b in block.findChildren(QPushButton) if b.text() == "Ouvrir Mon profil")
    button.click()
    assert seen == ["certifications"]


def test_an_optional_section_with_items_starts_with_all_of_them_and_a_hide_makes_it_explicit(qt_app, workspace, cv):
    profile = model.load_profile(workspace)
    profile["certifications"] = [
        model.blank_item("certifications", f"cer-{n}") | {"titre": f"Cert {n}"} for n in (1, 2)
    ]
    widget = CVEditor()
    widget.open(cv, profile, "Web")

    assert widget.lists["certifications"].shown_identifiers() == ["cer-1", "cer-2"] and "certifications" not in cv
    widget.lists["certifications"].row("cer-1").eye.click()

    assert cv["certifications"] == ["cer-2"]


def test_the_links_card_starts_with_all_links_and_an_eye_writes_the_cv_list_without_troubling_the_assistant(
    qt_app, workspace, cv
):
    profile = model.load_profile(workspace)
    profile["liens"] = [
        model.blank_item("liens", f"lie-{n}") | {"label": n, "url": f"https://example.org/{n}"} for n in ("a", "b")
    ]
    widget = CVEditor()
    widget.open(cv, profile, "Web")
    widget.show()
    QApplication.processEvents()

    assert widget.lists["liens"].shown_identifiers() == ["lie-a", "lie-b"] and "liens" not in cv
    assert "liens" not in cv_manager.choices(profile) and not cv_manager.is_empty(profile, cv)
    widget.lists["liens"].row("lie-a").eye.click()
    assert cv["liens"] == ["lie-b"]
    widget.switches["liens"].click()  # the ATS gets its own list, copied from the shared one
    assert cv["formats"]["ats"]["liens"] == ["lie-b"] and "liens:ats" in widget.lists
    widget.close()


def test_the_links_card_without_a_link_offers_the_profile(qt_app, workspace, cv):
    profile = model.load_profile(workspace)
    profile["liens"] = []
    widget = CVEditor()
    widget.open(cv, profile, "Web")
    seen = []
    widget.profile_requested.connect(seen.append)
    block = widget.blocks["liens"]

    assert "Aucun lien dans votre profil" in " ".join(texts(block)) and "liens" not in widget.lists
    next(b for b in block.findChildren(QPushButton) if b.text() == "Ouvrir Mon profil").click()
    assert seen == ["liens"]
    widget.close()


def test_missions_are_folded_by_default_summarised_and_edited_per_experience(editor, cv):
    disclosure = editor.disclosures["missions:exp-1"]
    assert not disclosure.body.isVisibleTo(editor) and disclosure.button.text() == "Missions · 4/8"
    assert "exp-1" not in disclosure.button.text()
    row = editor.lists["experiences"].row("exp-1").frame  # the access is ON the experience, not in a block below
    assert row.isAncestorOf(disclosure) and not editor.lists["experiences"].row("exp-2").frame.isAncestorOf(disclosure)

    disclosure.button.click()
    missions = editor.lists["missions:exp-1"]
    assert disclosure.body.isVisibleTo(editor) and missions.shown_identifiers() == cv["experiences"][0]["missions"]
    missions.row("outils").eye.click()

    assert cv["experiences"][0]["missions"] == ["scripts", "correction", "tests", "equipe", "outils"]
    assert disclosure.button.text() == "Missions · 5/8"
    assert "missions:exp-2" not in editor.lists  # a description-only experience has no mission list


def test_a_hidden_experience_keeps_the_missions_chosen_for_it_while_the_page_is_open(editor, cv):
    editor.lists["missions:exp-1"].row("outils").eye.click()
    editor.lists["experiences"].row("exp-1").eye.click()
    assert [entry["id"] for entry in cv["experiences"]] == ["exp-2", "exp-3"]

    editor.lists["experiences"].row("exp-1").eye.click()

    assert next(e for e in cv["experiences"] if e["id"] == "exp-1")["missions"] == [
        "scripts",
        "correction",
        "tests",
        "equipe",
        "outils",
    ]


def test_the_ats_can_choose_other_missions_than_the_graphic_format(editor, cv):
    editor.switches["experiences"].click()
    editor.lists["missions:exp-1:ats"].row("scripts").eye.click()

    ats = model.selection(cv, "ats", "experiences")
    assert ats[0]["missions"] == ["correction", "tests", "equipe"]
    assert cv["experiences"][0]["missions"] == ["scripts", "correction", "tests", "equipe"]


def test_chips_are_all_shown_until_some_are_hidden_and_all_again_stays_an_explicit_choice(editor, cv):
    assert "pastilles" not in cv and editor.disclosures["chips:#1"].button.text() == "Pastilles · toutes (4)"
    assert editor.lists["competences"].row("#1").frame.isAncestorOf(editor.disclosures["chips:#1"])
    first = editor.lists["chips:#1"]

    first.row("ele-2").eye.click()
    assert cv["pastilles"] == {"#1": ["ele-1", "ele-3", "ele-4"]}
    assert editor.disclosures["chips:#1"].button.text() == "Pastilles · 3/4"

    first.row("ele-2").eye.click()  # every chip again: still written out, a chip added to the profile later stays out
    assert cv["pastilles"] == {"#1": ["ele-1", "ele-2", "ele-3", "ele-4"]}
    first.move_to("ele-2", 3)  # another order is a choice to remember
    assert cv["pastilles"] == {"#1": ["ele-1", "ele-3", "ele-4", "ele-2"]}


def test_chips_follow_the_same_separate_switch_as_their_category(editor, cv):
    editor.switches["competences"].click()
    editor.lists["chips:#1:ats"].row("ele-1").eye.click()

    assert cv["formats"]["ats"]["pastilles"] == {"#1": ["ele-2", "ele-3", "ele-4"]}
    assert "pastilles" not in cv


def test_what_is_new_in_the_profile_is_noted_on_the_hidden_rows_only(qt_app, profile, cv):
    widget = CVEditor()
    widget.open(cv, profile, "Web", {"projets": {"quiz", "portfolio"}, "formations": {"for-1"}})

    quiz = widget.lists["projets"].row("quiz")
    assert quiz.note.text() == selection_list.NEW_NOTE
    assert widget.lists["projets"].row("portfolio").note.text() == ""  # shown: nothing to point out
    assert widget.lists["formations"].row("for-1").note.text() == ""


def test_refreshing_after_a_profile_edit_keeps_the_scroll_and_the_focused_control(qt_app, profile, cv):
    area = QScrollArea()
    area.setWidgetResizable(True)
    widget = CVEditor()
    area.setWidget(widget)
    area.resize(700, 400)
    widget.open(cv, profile, "Web")
    area.show()
    area.activateWindow()
    height = -1
    for _ in range(100):  # let the layout settle (its height stops changing), or the scroll bar cannot hold a position
        QTest.qWait(50)
        if area.verticalScrollBar().maximum() == height:
            break
        height = area.verticalScrollBar().maximum()
    assert area.verticalScrollBar().maximum() > 300
    widget.lists["projets"].row("budget").eye.setFocus()
    area.verticalScrollBar().setValue(300)
    changed = copy.deepcopy(profile)
    changed["projets"]["quiz"]["nom"] = "Quiz renommé"

    widget.refresh(cv, changed, "Web", {})
    QTest.qWait(50)

    assert area.verticalScrollBar().value() == 300
    assert QApplication.focusWidget().accessibleName().startswith("Suivi de budget")
    assert "Quiz renommé" in " ".join(r.label.text() for r in widget.lists["projets"].rows)
    area.close()


def test_the_open_folds_stay_open_across_a_refresh_of_the_same_cv_only(qt_app, profile, cv):
    widget = CVEditor()
    widget.open(cv, profile, "Web")
    widget.disclosures["missions:exp-1"].button.click()

    widget.refresh(cv, profile, "Web", {})
    assert widget.disclosures["missions:exp-1"].button.isChecked()

    widget.open({**cv_manager.duplicate_cv(cv, "autre", "Autre")}, profile, "Autre")
    assert not widget.disclosures["missions:exp-1"].button.isChecked()


@pytest.mark.parametrize("accept", [False, True])
def test_section_picker_missions(editor, cv, profile, monkeypatch, accept):
    from seav.section_picker import SectionPicker

    original = copy.deepcopy(cv)
    library = copy.deepcopy(profile)

    def choose(dialog):
        parent, missions = dialog.groups["exp-1"]
        assert parent.isChecked() and len(missions) == 8
        missions["outils"].click()
        return SectionPicker.DialogCode.Accepted if accept else SectionPicker.DialogCode.Rejected

    monkeypatch.setattr(SectionPicker, "exec", choose)
    editor._choose_section("experiences")
    if accept:
        original["experiences"][0]["missions"].append("outils")
    assert cv == original
    assert profile == library


def test_section_picker_only_ats_skills(editor, cv, monkeypatch):
    from seav.section_picker import SectionPicker

    editor.switches["competences"].click()

    def choose(dialog):
        dialog.groups["#1"][1]["ele-1"].click()
        return SectionPicker.DialogCode.Accepted

    monkeypatch.setattr(SectionPicker, "exec", choose)
    editor._choose_section("competences", "ats")
    assert "pastilles" not in cv
    assert len(cv["formats"]["ats"]["pastilles"]["#1"]) == 3
