"""The choice of a rubrique: a tree with counters and a partly-chosen look, search, all/none, reorder, and a cancel that
changes nothing (offscreen)."""

from __future__ import annotations

import copy

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from seav import cv_manager, itemkinds, model
from seav.cv_editor import CVEditor
from seav.section_picker import SectionPicker


def ids_of(profile, identifier, field):
    return [row["id"] for row in itemkinds.describe(itemkinds.get(profile, identifier))[field]]


@pytest.fixture
def parent(qt_app):
    window = QWidget()
    yield window
    window.close()


@pytest.fixture
def rows():
    return [(f"a{n}", f"Acquis {n}", n <= 2) for n in range(1, 6)]


def test_a_group_shows_its_counters_and_a_partly_chosen_look(parent, rows):
    dialog = SectionPicker("Formation", parent)
    dialog.add_group("f1", "Master", True, [("acquis", "Acquis", rows)])
    dialog.add_group("f2", "BTS", False, [("acquis", "Acquis", [("b1", "Un", True)])])
    box, children = dialog.groups["f1"]
    assert box.checkState() == Qt.CheckState.PartiallyChecked and box.isChecked() and len(children) == 5
    assert (
        dialog.entries["f1"].counter.text() == "2/5"
        and dialog.entries["f1"].parts["acquis"].counter.text() == "Acquis · 2/5"
    )
    assert dialog.groups["f2"][0].checkState() == Qt.CheckState.Unchecked and not dialog.entries["f2"].body.isEnabled()
    assert dialog.summary.text() == "1 sur 2 sélectionné"

    for key in ("a3", "a4", "a5"):
        children[key].setChecked(True)
    assert box.checkState() == Qt.CheckState.Checked  # all of it: the plain look

    box.click()  # off: what is inside is kept, but cannot be touched
    assert box.checkState() == Qt.CheckState.Unchecked and not dialog.entries["f1"].body.isEnabled()
    box.click()
    assert box.checkState() == Qt.CheckState.Checked and children["a5"].isChecked()
    children["a1"].setChecked(False)
    assert box.checkState() == Qt.CheckState.PartiallyChecked
    dialog.deleteLater()


def test_the_filter_shows_the_chosen_or_the_left_out_and_restore_goes_back_to_the_opening(parent, rows):
    dialog = SectionPicker("Formation", parent)
    dialog.add_group("f1", "Master", True, [("acquis", "Acquis", rows)])
    dialog.add_group("f2", "BTS", False, [("acquis", "Acquis", [("b1", "Un", True)])])
    dialog.show()
    part = dialog.entries["f1"].parts["acquis"]
    dialog.show_box.setCurrentIndex(dialog.show_box.findData("on"))
    assert dialog.entries["f1"].frame.isVisibleTo(dialog) and not dialog.entries["f2"].frame.isVisibleTo(dialog)
    assert [i for i in part.order if part.frames[i].isVisibleTo(dialog)] == ["a1", "a2"]
    dialog.show_box.setCurrentIndex(dialog.show_box.findData("off"))
    assert dialog.entries["f2"].frame.isVisibleTo(dialog)  # the element left out
    assert [i for i in part.order if part.frames[i].isVisibleTo(dialog)] == [
        "a3",
        "a4",
        "a5",
    ]  # and what is left out inside
    dialog.select_all.click()  # « Tout sélectionner » takes what is shown: the left-out ones, nothing else changes
    assert dialog.entries["f2"].box.isChecked() and all(b.isChecked() for b in part.boxes.values())
    dialog.show_box.setCurrentIndex(0)
    dialog.restore.click()
    assert not dialog.entries["f2"].box.isChecked()
    assert [i for i, b in part.boxes.items() if b.isChecked()] == ["a1", "a2"]
    dialog.deleteLater()


def test_all_none_and_the_search_act_on_what_is_shown(parent, rows):
    dialog = SectionPicker("Formation", parent)
    dialog.add_group("f1", "Master", False, [("acquis", "Acquis", rows)])
    dialog.add_group("f2", "BTS", False, [("acquis", "Acquis", [("b1", "Réseau", False)])])

    dialog.select_all.click()
    assert dialog.chosen() == ["f1", "f2"] and all(box.isChecked() for box in dialog.groups["f1"][1].values())
    dialog.select_none.click()
    assert dialog.chosen() == []

    dialog.search.setText("réseau")  # only BTS matches
    dialog.select_all.click()
    assert dialog.chosen() == ["f2"] and not dialog.groups["f1"][0].isChecked()
    assert dialog.entries["f1"].frame.isHidden() and not dialog.entries["f2"].frame.isHidden()
    dialog.search.setText("")
    assert not dialog.entries["f1"].frame.isHidden()

    dialog.search.setText("acquis 3")  # a row of an element: the element stays, the other rows go
    part = dialog.entries["f1"].parts["acquis"]
    assert not part.frames["a3"].isHidden() and part.frames["a2"].isHidden()
    dialog.deleteLater()


def test_none_under_a_filter_never_unticks_what_the_filter_hides(parent, rows):
    dialog = SectionPicker("Formation", parent)
    dialog.add_group("f1", "Master", True, [("acquis", "Acquis", rows)])  # a1 and a2 chosen, a3 to a5 left out
    part = dialog.entries["f1"].parts["acquis"]
    dialog.show_box.setCurrentIndex(dialog.show_box.findData("off"))
    dialog.select_none.click()  # the rows shown are the left-out ones: nothing to untick, the chosen ones stay
    assert dialog.chosen() == ["f1"] and [i for i, b in part.boxes.items() if b.isChecked()] == ["a1", "a2"]
    dialog.show_box.setCurrentIndex(dialog.show_box.findData("on"))
    dialog.select_none.click()  # now the chosen rows are the ones shown: the element has nothing left and goes
    assert dialog.chosen() == []
    dialog.deleteLater()


def test_the_arrows_reorder_the_elements_and_the_rows_inside_them(parent, rows):
    dialog = SectionPicker("Formation", parent)
    dialog.add_group("f1", "Master", True, [("acquis", "Acquis", rows)])
    dialog.add_group("f2", "BTS", True)
    names = {button.accessibleName() for button in dialog.findChildren(QWidget) if button.accessibleName()}
    assert "Descendre Master" in names and "Monter Acquis 3" in names

    dialog._move_group("f1", 1)
    dialog._move_group("f1", 1)  # already last: nothing
    assert dialog.chosen() == ["f2", "f1"]
    part = dialog.entries["f1"].parts["acquis"]
    for box in part.boxes.values():
        box.setChecked(True)
    dialog._move_row(part, "a1", -1)  # already first: nothing
    dialog._move_row(part, "a5", -1)
    assert dialog.chosen_in("f1", "acquis") == ["a1", "a2", "a3", "a5", "a4"]
    dialog.deleteLater()


# -- through the editor, on a formation that holds five acquis
@pytest.fixture
def library(workspace):
    profile = model.load_profile(workspace)
    formation = itemkinds.add(
        profile,
        "formation",
        {"titre": "Master", "organisme": "Université", "acquis": [f"Acquis {n}" for n in range(1, 6)]},
    )
    return profile, formation.id, ids_of(profile, formation.id, "acquis")


@pytest.fixture
def editor(qt_app, workspace, library):
    profile = library[0]
    cv = model.load_cv(workspace, "web")
    widget = CVEditor()
    widget.resize(700, 900)
    widget.open(cv, profile, "Web")
    widget.show()
    QApplication.processEvents()
    yield widget
    widget.close()


def choose(monkeypatch, steps, accept=True):
    def run(dialog):
        steps(dialog)
        return SectionPicker.DialogCode.Accepted if accept else SectionPicker.DialogCode.Rejected

    monkeypatch.setattr(SectionPicker, "exec", run)


def test_cancel_changes_nothing_not_even_after_ticking_everything(editor, library, monkeypatch):
    cv, profile = editor.cv, editor.profile
    before, saved = copy.deepcopy(cv), copy.deepcopy(profile)
    choose(monkeypatch, lambda dialog: dialog.select_all.click(), accept=False)
    editor._choose_section("formation")
    assert cv == before and profile == saved


def test_apply_writes_the_chosen_acquis_in_the_order_of_the_rows(editor, library, monkeypatch):
    profile, identifier, acquis = library
    cv = editor.cv
    assert identifier not in cv["formations"]

    def steps(dialog):
        assert not dialog.groups[identifier][0].isChecked()  # a new element of the library: not chosen by itself
        dialog.groups[identifier][0].click()
        boxes = dialog.groups[identifier][1]
        assert not any(box.isChecked() for box in boxes.values())  # and none of its acquis either
        boxes[acquis[3]].setChecked(True)
        boxes[acquis[1]].setChecked(True)
        part = dialog.entries[identifier].parts["acquis"]
        dialog._move_row(part, acquis[3], 1)  # the fourth, one row down: after the second
        assert dialog.groups[identifier][0].checkState() == Qt.CheckState.PartiallyChecked

    choose(monkeypatch, steps)
    editor._choose_section("formation")

    assert identifier in cv["formations"]
    assert cv["sous_formations"][identifier] == [acquis[1], acquis[3]]


def test_the_composer_says_what_the_cv_leaves_out_of_the_library(editor, library):
    profile, identifier, acquis = library
    editor.cv["formations"].append(identifier)
    editor.cv["sous_formations"] = {identifier: [acquis[0], acquis[1]]}
    editor.changed.emit()
    text, tip = editor.library_summary.text(), editor.library_summary.toolTip()
    assert text.startswith("Pas dans ce CV : ") and "Master" in text and "(acquis) 2/5" in text
    assert "Acquis 3" in tip  # the items themselves are in the tooltip
    cv_manager.select_everything(profile, editor.cv)
    editor.changed.emit()
    assert editor.library_summary.text() == "Tout ce que la bibliothèque contient est dans ce CV."


def test_the_picker_opens_on_what_the_cv_chose_and_remembers_it(editor, library, monkeypatch):
    profile, identifier, acquis = library
    cv = editor.cv
    cv["formations"].append(identifier)
    cv["sous_formations"] = {identifier: [acquis[2], acquis[0]]}
    seen = {}

    def steps(dialog):
        seen["rows"] = dialog.entries[identifier].parts["acquis"].order
        seen["state"] = dialog.groups[identifier][0].checkState()

    choose(monkeypatch, steps)
    editor.refresh(cv, profile, "Web", {})
    editor._choose_section("formation")
    assert seen["rows"][:2] == [acquis[2], acquis[0]]  # the chosen first, in the order of the CV, then the others
    assert seen["state"] == Qt.CheckState.PartiallyChecked
    assert cv["sous_formations"] == {identifier: [acquis[2], acquis[0]]}  # nothing changed: nothing rewritten


def test_unchecking_an_element_keeps_what_it_had_chosen_for_when_it_comes_back(editor, library, monkeypatch):
    profile, identifier, acquis = library
    cv = editor.cv
    cv["formations"].append(identifier)
    cv["sous_formations"] = {identifier: [acquis[0]]}
    choose(monkeypatch, lambda dialog: dialog.groups[identifier][0].click())
    editor.refresh(cv, profile, "Web", {})
    editor._choose_section("formation")
    assert identifier not in cv["formations"] and cv["sous_formations"] == {identifier: [acquis[0]]}


def test_a_format_with_its_own_selection_gets_its_own_sub_selection(editor, library, monkeypatch):
    profile, identifier, acquis = library
    cv = editor.cv
    editor.switches["formation"].click()

    def steps(dialog):
        dialog.groups[identifier][0].click()
        dialog.groups[identifier][1][acquis[4]].setChecked(True)

    choose(monkeypatch, steps)
    editor._choose_section("formation", "ats")
    assert cv["formats"]["ats"]["sous_formations"] == {identifier: [acquis[4]]}
    assert not cv.get("sous_formations")  # the graphic format is untouched


def test_the_buttons_of_the_rubriques_show_how_many_of_how_much(editor):
    label = model.SECTION_LABELS["experiences"]
    chosen, total = cv_manager.selected_counts(editor.profile, editor.cv)["experiences"]
    button = editor.compose_buttons["experiences", None]
    assert button.text().endswith(f"{chosen}/{total}")  # (a narrow page cuts the title, never the counter)
    assert button.accessibleName() == f"Composer : {label}, {chosen} sur {total}"

    editor.lists["experiences"].rows[0].eye.setChecked(False)  # the eye on the page changes the count as well
    assert button.text().endswith(f"{chosen - 1}/{total}")
    assert button.accessibleName() == f"Composer : {label}, {chosen - 1} sur {total}"
