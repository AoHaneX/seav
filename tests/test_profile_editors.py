"""Offscreen tests of the profile editors (QTest): round trips, ids, chips, languages, reordering, errors, names."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QToolButton,
    QWidget,
)

from seav import model
from seav.profile_editors import (
    CATEGORIES,
    CATEGORY_OF,
    SPACE_CATEGORIES,
    SPACE_COMMON,
    SPACE_LIBRARY,
    ProfileEditor,
    ProfileError,
)
from seav.profile_widgets import ChipField, email_hint, phone_hint, split_chips, url_hint
from seav.widgets import ElidedLabel
from seav.workspace import DEMO, ensure_workspace


@pytest.fixture
def starter(tmp_path: Path) -> dict:
    return model.load_profile(ensure_workspace(tmp_path / "SeaV", DEMO))


@pytest.fixture
def make(qt_app):
    """Build editors shown on screen (offscreen); they are closed at the end of the test."""
    made: list[ProfileEditor] = []

    def build(profile: dict, width: int = 900, height: int = 700) -> ProfileEditor:
        editor = ProfileEditor(profile)
        editor.resize(width, height)
        editor.show()
        settle(editor)
        made.append(editor)
        return editor

    yield build
    for editor in made:
        editor.close()
        editor.deleteLater()


def settle(editor: ProfileEditor) -> None:
    for _ in range(3):
        editor.settle()
        QApplication.processEvents()


def named(editor: ProfileEditor, name: str, kind: type = QWidget) -> list:
    return [w for w in editor.findChildren(kind) if w.accessibleName() == name]


def one(editor: ProfileEditor, name: str, kind: type = QWidget):
    found = named(editor, name, kind)
    assert len(found) == 1, f"{name!r}: {len(found)} widgets"
    return found[0]


def type_text(widget: QLineEdit, text: str) -> None:
    widget.setFocus()
    widget.selectAll()
    QTest.keyClicks(widget, text)


def click(widget: QWidget) -> None:
    assert widget.isEnabled(), widget.accessibleName()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def chip_names(editor: ProfileEditor) -> list[str]:
    return [w.accessibleName() for w in editor.findChildren(QAbstractButton) if w.objectName() == "skillChip"]


def rich(starter: dict) -> dict:
    profile = copy.deepcopy(starter)
    profile["extra_cle"] = {"garde": [1, 2]}
    profile["formations"][0]["note_interne"] = "gardée"
    profile["liens"][0]["couleur"] = "rouge"
    profile["certifications"] = [
        {"id": "cer-1", "titre": "PIX", "organisme": "Pix", "date": "2026", "url": "https://pix.fr", "x": 1}
    ]
    profile["centres_interet"] = [{"id": "cen-1", "texte": "Escalade"}, {"id": "cen-2", "texte": "Lecture"}]
    profile["competences_transversales"] = [{"id": "tra-1", "texte": "Rigueur"}]
    profile["complements"] = [{"id": "cpl-1", "titre": "Permis B", "texte": "Oui"}]
    profile["github"] = "https://github.com/camille"
    return profile


# ---------------------------------------------------------------------------------------- shape and round trip
def test_the_navigation_lists_ten_categories_in_order(make, starter):
    editor = make(starter)

    assert [key for key, _ in editor.section_titles()] == [
        "identite",
        "liens",
        "experiences",
        "formations",
        "competences",
        "langues",
        "projets",
        "certifications",
        "complements",
        "autres",
    ]
    assert all(title and title[0].isupper() for _, title in editor.section_titles())
    assert editor.section_titles() == list(CATEGORIES)
    assert editor.available_sections() == list(SPACE_CATEGORIES[SPACE_LIBRARY])  # the texts of a language
    editor.set_space(SPACE_COMMON)
    assert editor.available_sections() == ["identite", "liens"]  # what every language shares


def test_show_section_switches_page_and_refuses_unknown_keys(make, starter):
    editor = make(starter)
    seen: list[str] = []
    editor.section_changed.connect(seen.append)

    editor.show_section("langues")

    assert editor.current_section() == "langues"
    assert seen == ["langues"]
    with pytest.raises(ValueError, match="inconnue"):
        editor.show_section("nimportequoi")


def test_the_starter_profile_round_trips_unchanged(make, starter):
    before = copy.deepcopy(starter)

    editor = make(starter)

    assert editor.profile() == before
    assert starter == before  # the editor works on a copy
    model.validate(editor.profile(), {})


def test_a_rich_profile_with_unknown_keys_round_trips_on_every_page(make, starter):
    profile = rich(starter)
    editor = make(profile)

    for key, _ in editor.section_titles():
        editor.show_section(key)
        settle(editor)
        assert editor.profile() == profile, key

    result = editor.profile()
    assert result["extra_cle"] == {"garde": [1, 2]}
    assert result["formations"][0]["note_interne"] == "gardée"
    assert result["liens"][0]["couleur"] == "rouge"
    assert result["certifications"][0]["x"] == 1


def test_a_profile_without_ids_gets_them_and_a_bare_chip_is_accepted(make, starter):
    profile = copy.deepcopy(starter)
    profile["formations"][0]["id"] = ""
    profile["competences"]["#1"]["elements"][0] = "Texte nu"

    result = make(profile).profile()

    assert result["formations"][0]["id"].startswith("for-")
    assert result["competences"]["#1"]["elements"][0]["texte"] == "Texte nu"
    assert result["competences"]["#1"]["elements"][0]["id"].startswith("ele-")
    model.validate(result, {})


def test_editing_a_text_changes_only_that_value_and_keeps_every_id(make, starter):
    editor = make(starter)
    ids_before = model.used_ids(editor.profile())
    editor.show_section("formations")
    settle(editor)

    type_text(one(editor, "Formation 1 : Intitulé", QLineEdit), "  BTS Services informatiques  ")

    result = editor.profile()
    assert result["formations"][0]["titre"] == "BTS Services informatiques"  # trimmed when collected
    assert model.used_ids(result) == ids_before
    expected = copy.deepcopy(starter)
    expected["formations"][0]["titre"] = "BTS Services informatiques"
    assert result == expected


def test_load_restores_exactly_what_was_given_and_keeps_the_section(make, starter):
    editor = make(starter)
    editor.show_section("formations")
    settle(editor)
    type_text(one(editor, "Formation 1 : Intitulé", QLineEdit), "Autre chose")
    click(editor.findChildren(QAbstractButton, "add")[0])
    settle(editor)
    emitted: list[int] = []
    editor.changed.connect(lambda: emitted.append(1))

    editor.load(starter)  # what the history does on "undo"
    settle(editor)

    assert editor.current_section() == "formations"
    assert editor.profile() == starter
    assert one(editor, "Formation 1 : Intitulé", QLineEdit).text() == starter["formations"][0]["titre"]
    assert not emitted  # loading is not an edit


def test_load_shows_the_new_data_on_pages_not_yet_visited(make, starter):
    editor = make(starter)
    other = copy.deepcopy(starter)
    other["langues"] = [{"id": "lan-7", "nom": "Japonais", "niveau": "notions"}]

    editor.load(other)
    editor.show_section("langues")
    settle(editor)

    assert [e.text() for e in editor.findChildren(QLineEdit) if e.accessibleName().startswith("Langue ")] == [
        "Japonais"
    ]


# --------------------------------------------------------------------------------------------- ids
def test_new_items_get_prefixed_ids_that_the_user_never_sees(make, starter):
    editor = make(starter)
    ids_before = model.used_ids(editor.profile())
    for key, noun in (("formations", "formation"), ("projets", "projet"), ("liens", "lien")):
        editor.show_section(key)
        settle(editor)
        click(editor.findChildren(QAbstractButton, "add")[-1])
        settle(editor)
        # an empty row is not part of the profile: fill it in
        field = {
            "formations": "Formation 4 : Intitulé",
            "projets": "Projet 6 : Nom du projet",
            "liens": "Lien 3 : Nom affiché",
        }[key]
        type_text(one(editor, field, QLineEdit), f"Un {noun}")

    result = editor.profile()
    assert result["formations"][-1]["id"].startswith("for-")
    assert result["liens"][-1]["id"].startswith("lie-")
    new_project = [key for key in result["projets"] if key not in ids_before["projet"]]
    assert len(new_project) == 1 and new_project[0].startswith("pro-")
    visible = " ".join(w.text() for w in editor.findChildren(QLabel)) + " ".join(
        w.text() for w in editor.findChildren(QLineEdit)
    )
    assert new_project[0] not in visible and result["formations"][-1]["id"] not in visible
    model.validate(result, {})


def test_an_id_deleted_during_the_session_is_never_given_again(make, starter, monkeypatch):
    draws = iter(["aaaaaaaa", "aaaaaaaa", "bbbbbbbb", "bbbbbbbb", "cccccccc"])
    monkeypatch.setattr(model.secrets, "token_hex", lambda _n: next(draws))
    editor = make(starter)
    editor.show_section("langues")
    settle(editor)

    click(editor.findChildren(QAbstractButton, "add")[-1])
    settle(editor)
    first = editor._data["langues"][-1]["id"]
    click(one(editor, "Supprimer Langue 4", QAbstractButton))
    settle(editor)
    click(editor.findChildren(QAbstractButton, "add")[-1])
    settle(editor)

    assert first == "lan-aaaaaaaa"
    assert editor._data["langues"][-1]["id"] == "lan-bbbbbbbb"  # not the id removed a moment ago


def test_ids_removed_before_a_load_stay_reserved(make, starter, monkeypatch):
    editor = make(starter)
    without = copy.deepcopy(starter)
    removed = without["langues"].pop()["id"]
    editor.load(without)
    draws = iter([removed.split("-")[1], "dddddddd"])
    monkeypatch.setattr(model.secrets, "token_hex", lambda _n: next(draws))

    editor.show_section("langues")
    settle(editor)
    click(editor.findChildren(QAbstractButton, "add")[-1])

    assert editor._data["langues"][-1]["id"] == "lan-dddddddd"


def test_a_removed_chip_id_is_reserved_too(make, starter, monkeypatch):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)
    victim = editor._data["competences"]["#1"]["elements"][0]
    click(one(editor, "Compétence Python, catégorie Python et programmation : supprimer", QAbstractButton))
    draws = iter([victim["id"].split("-")[1], "eeeeeeee"])
    monkeypatch.setattr(model.secrets, "token_hex", lambda _n: next(draws))

    type_text(one(editor, "Ajouter une compétence, catégorie Python et programmation", QLineEdit), "Rust")
    QTest.keyClick(editor.focusWidget(), Qt.Key.Key_Return)

    assert editor._data["competences"]["#1"]["elements"][-1]["id"] == "ele-eeeeeeee"


# -------------------------------------------------------------------------------------------- chips
def category_input(name: str = "Python et programmation") -> str:
    return f"Ajouter une compétence, catégorie {name}"


def test_a_chip_is_added_by_typing_and_pressing_enter(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)
    changes: list[int] = []
    editor.changed.connect(lambda: changes.append(1))

    field = one(editor, category_input(), QLineEdit)
    type_text(field, "Rust")
    QTest.keyClick(field, Qt.Key.Key_Return)
    settle(editor)

    chips = editor.profile()["competences"]["#1"]["elements"]
    assert [chip["texte"] for chip in chips][-1] == "Rust"
    assert chips[-1]["id"].startswith("ele-")
    assert one(editor, category_input(), QLineEdit).text() == ""
    assert changes
    assert "Compétence Rust, catégorie Python et programmation : supprimer" in chip_names(editor)


def test_a_renamed_chip_keeps_its_id_and_a_twin_in_the_same_category_is_refused(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)
    field = next(f for f in editor.findChildren(ChipField) if "Python" in f.texts())
    before = dict(field._items[0])
    changes: list[int] = []
    editor.changed.connect(lambda: changes.append(1))

    assert field.rename_at(0, "  Python 3 ")
    assert field._items[0] == {"id": before["id"], "texte": "Python 3"} and changes
    assert not field.rename_at(0, "SCRIPTS ET AUTOMATISATION")  # (any case) already in this category
    assert not field.rename_at(0, "   ")
    assert field._items[0]["texte"] == "Python 3"


def test_a_chip_goes_to_another_category_with_its_id_and_the_cvs_follow(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)
    moved: list[tuple] = []
    editor.chip_moved.connect(lambda *args: moved.append(args))
    source = editor._data["competences"]["#1"]
    chip = dict(source["elements"][1])
    before = [e["id"] for e in editor._data["competences"]["#2"]["elements"]]
    field = next(f for f in editor.findChildren(ChipField) if f._items is source["elements"])

    assert ("#2", "Web et API") in field._moves()
    field.move_requested.emit(1, "#2")
    settle(editor)

    assert chip not in editor._data["competences"]["#1"]["elements"]
    assert editor._data["competences"]["#2"]["elements"][-1] == chip  # same id, same text
    assert moved == [(chip["id"], "#1", "#2", before)]
    again = next(f for f in editor.findChildren(ChipField) if f._items is editor._data["competences"]["#2"]["elements"])
    assert chip["texte"] in again.texts()


def test_a_skill_written_in_two_categories_is_told_not_refused(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)
    field = one(editor, category_input("Web et API"), QLineEdit)
    type_text(field, "Python")
    QTest.keyClick(field, Qt.Key.Key_Return)
    settle(editor)

    texts = [chip["texte"] for chip in editor.profile()["competences"]["#2"]["elements"]]
    assert texts[-1] == "Python"  # added, as two categories may both want it
    notes = [w.text() for w in editor.findChildren(QLabel) if w.objectName() == "warn" and not w.isHidden()]
    assert any("existe aussi dans" in text and "Python et programmation" in text for text in notes)
    editor._refresh("competences")  # rebuilt: the page lists the possible duplicates
    settle(editor)
    assert any("Doublons possibles" in w.text() and "Python (" in w.text() for w in editor.findChildren(QLabel))


def test_a_comma_separated_paste_adds_several_chips_and_duplicates_are_refused_politely(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)

    field = one(editor, category_input(), QLineEdit)
    type_text(field, "Go, python ,Zig;  ,Go")
    QTest.keyClick(field, Qt.Key.Key_Return)
    settle(editor)

    texts = [chip["texte"] for chip in editor.profile()["competences"]["#1"]["elements"]]
    assert texts[-2:] == ["Go", "Zig"]  # "python" exists (any case), the second "Go" is a repeat of the first
    assert texts.count("Python") == 1
    message = [w for w in editor.findChildren(QLabel) if w.objectName() == "warn" and not w.isHidden()]
    assert message and "« python »" in message[0].text() and "déjà" in message[0].text()


def test_a_chip_already_there_changes_nothing_and_keeps_the_typed_text(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)
    before = editor.profile()
    changes: list[int] = []
    editor.changed.connect(lambda: changes.append(1))

    field = one(editor, category_input(), QLineEdit)
    type_text(field, "Python")
    QTest.keyClick(field, Qt.Key.Key_Return)

    assert editor.profile() == before
    assert not changes
    assert field.text() == "Python"


def test_a_chip_is_removed_by_click_and_by_the_keyboard(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)
    name = "Compétence {} , catégorie Python et programmation : supprimer".replace(" ,", ",")

    click(one(editor, name.format("Python"), QAbstractButton))
    settle(editor)
    chip = one(editor, name.format("programmation orientée objet"), QAbstractButton)
    chip.setFocus()
    QTest.keyClick(chip, Qt.Key.Key_Delete)
    settle(editor)
    chip = one(editor, name.format("scripts et automatisation"), QAbstractButton)
    QTest.keyClick(chip, Qt.Key.Key_Backspace)
    settle(editor)

    assert [c["texte"] for c in editor.profile()["competences"]["#1"]["elements"]] == ["lecture de documentation"]
    assert editor.focusWidget() is one(editor, name.format("lecture de documentation"), QAbstractButton)


def test_arrow_keys_walk_between_chips_and_to_the_input(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)
    name = "Compétence {}, catégorie Python et programmation : supprimer"
    first = one(editor, name.format("Python"), QAbstractButton)
    second = one(editor, name.format("programmation orientée objet"), QAbstractButton)
    last = one(editor, name.format("lecture de documentation"), QAbstractButton)
    field = one(editor, category_input(), QLineEdit)

    first.setFocus()
    QTest.keyClick(first, Qt.Key.Key_Right)
    assert editor.focusWidget() is second
    QTest.keyClick(second, Qt.Key.Key_Left)
    assert editor.focusWidget() is first
    QTest.keyClick(first, Qt.Key.Key_End)
    assert editor.focusWidget() is last
    QTest.keyClick(last, Qt.Key.Key_Home)
    assert editor.focusWidget() is first
    QTest.keyClick(last, Qt.Key.Key_Right)  # after the last chip: the input
    assert editor.focusWidget() is field
    QTest.keyClick(field, Qt.Key.Key_Left)  # empty input: back to the last chip
    assert editor.focusWidget() is last


def test_the_search_box_filters_and_highlights_chips_across_categories(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)
    search = one(editor, "Rechercher une compétence dans toutes les catégories", QLineEdit)

    type_text(search, "git")
    settle(editor)

    shown = [w for w in editor.findChildren(QAbstractButton) if w.objectName() == "skillChip" and w.isVisible()]
    assert [w.accessibleName().split(",")[0] for w in shown] == ["Compétence Git", "Compétence GitHub"]
    assert all(w.property("match") for w in shown)
    cards = [w for w in editor.findChildren(QWidget) if w.objectName() == "subcard" and w.isVisible()]
    assert len(cards) == 1
    assert editor.profile() == starter  # searching never edits

    type_text(search, "zzzz")
    settle(editor)
    assert any(
        "Aucune compétence ne correspond à « zzzz »" in w.text() for w in editor.findChildren(QLabel) if w.isVisible()
    )

    search.clear()
    settle(editor)
    assert len([w for w in editor.findChildren(QAbstractButton) if w.objectName() == "skillChip"]) == sum(
        len(group["elements"]) for group in starter["competences"].values()
    )


def test_a_category_whose_name_matches_stays_whole(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)

    type_text(one(editor, "Rechercher une compétence dans toutes les catégories", QLineEdit), "web")
    settle(editor)

    assert "Compétence HTML, catégorie Web et API : supprimer" in [
        w.accessibleName() for w in editor.findChildren(QAbstractButton) if w.isVisible()
    ]


def test_renaming_a_category_renames_the_chips_accessible_names(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)

    type_text(one(editor, "Catégorie 1 : nom", QLineEdit), "Langages")

    assert "Compétence Python, catégorie Langages : supprimer" in chip_names(editor)
    assert editor.profile()["competences"]["#1"]["titre"] == "Langages"
    assert one(editor, "Ajouter une compétence, catégorie Langages", QLineEdit)


def test_categories_are_added_removed_and_reordered_with_stable_ids(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)
    order = list(starter["competences"])

    click(one(editor, "Descendre Catégorie 1 : Python et programmation", QAbstractButton))
    settle(editor)
    assert list(editor.profile()["competences"])[:2] == [order[1], order[0]]
    assert editor.focusWidget() is one(editor, "Descendre Catégorie 2 : Python et programmation", QAbstractButton)

    click(editor.findChildren(QAbstractButton, "add")[-1])
    settle(editor)
    type_text(one(editor, f"Catégorie {len(order) + 1} : nom", QLineEdit), "Nouvelle")
    new = [key for key in editor.profile()["competences"] if key not in order]
    assert len(new) == 1 and new[0].startswith("com-")
    assert editor.profile()["competences"][new[0]] == {"titre": "Nouvelle", "elements": []}

    click(one(editor, f"Supprimer Catégorie {len(order) + 1} : Nouvelle", QAbstractButton))
    settle(editor)
    assert list(editor.profile()["competences"]) == [order[1], order[0], *order[2:]]


def test_an_empty_new_category_is_not_part_of_the_profile(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)

    click(editor.findChildren(QAbstractButton, "add")[-1])
    settle(editor)

    assert editor.profile() == starter
    assert len(editor._data["competences"]) == len(starter["competences"]) + 1


def test_flat_chip_pages_edit_interests_and_transversal_skills(make, starter):
    editor = make(rich(starter))
    editor.show_section("interets")
    settle(editor)
    field = one(editor, "Ajouter un centre d’intérêt", QLineEdit)

    type_text(field, "Cinema, escalade")
    QTest.keyClick(field, Qt.Key.Key_Return)
    click(one(editor, "Centre d’intérêt Lecture : supprimer", QAbstractButton))
    editor.show_section("transversales")
    settle(editor)
    other = one(editor, "Ajouter une compétence transversale", QLineEdit)
    type_text(other, "Ecoute")
    QTest.keyClick(other, Qt.Key.Key_Return)

    result = editor.profile()
    assert [c["texte"] for c in result["centres_interet"]] == ["Escalade", "Cinema"]
    assert result["centres_interet"][-1]["id"].startswith("cen-")
    assert [c["texte"] for c in result["competences_transversales"]] == ["Rigueur", "Ecoute"]
    assert result["competences_transversales"][-1]["id"].startswith("tra-")
    model.validate(result, {})


def test_chip_field_helpers_split_and_report():
    assert split_chips(" a, b;c\n d ,,") == ["a", "b", "c", "d"]
    field_items: list[dict] = []
    removed: list[int] = []
    field = ChipField(
        field_items,
        noun="Compétence",
        add_label="Ajouter",
        empty_text="Rien",
        new_id=lambda: f"ele-{len(field_items)}",
        remember=lambda: removed.append(1),
    )
    field.input.setText("a, b")
    field.add_typed()
    field.remove_at(0)
    assert field_items == [{"id": "ele-1", "texte": "b"}] and removed == [1]


# ------------------------------------------------------------------------------------------ languages
def test_the_level_combo_suggests_levels_and_accepts_free_text(make, starter):
    editor = make(starter)
    editor.show_section("langues")
    settle(editor)
    combo = one(editor, "Niveau en Anglais", QComboBox)

    assert combo.isEditable()
    assert [combo.itemText(i) for i in range(combo.count())] == list(model.LANGUAGE_LEVELS)
    combo.setCurrentIndex(combo.findText("C1"))
    assert editor.profile()["langues"][1]["niveau"] == "C1"
    combo.setEditText("courant, avec accent québécois")

    assert editor.profile()["langues"][1]["niveau"] == "courant, avec accent québécois"
    assert combo.count() == len(model.LANGUAGE_LEVELS)  # free text is not added to the suggestions


def test_the_chevron_of_the_level_combo_opens_the_suggestions(make, starter):
    editor = make(starter)
    editor.show_section("langues")
    settle(editor)
    combo = one(editor, "Niveau en Anglais", QComboBox)

    QTest.mouseClick(combo, Qt.MouseButton.LeftButton, pos=QPoint(combo.width() - 14, combo.height() // 2))
    QApplication.processEvents()

    assert combo.view().isVisible()
    combo.hidePopup()


def test_empty_language_rows_are_ignored_and_a_level_alone_is_an_error(make, starter):
    editor = make(starter)
    editor.show_section("langues")
    settle(editor)

    click(editor.findChildren(QAbstractButton, "add")[-1])
    settle(editor)
    assert editor.profile() == starter

    one(editor, "Niveau en langue 4", QComboBox).setEditText("B1")
    with pytest.raises(ProfileError, match="Langues : la ligne n°4 a un niveau mais pas de langue") as error:
        editor.profile()
    assert error.value.section == "langues"
    assert editor.profile(strict=False)["langues"][-1]["niveau"] == "B1"


def test_a_language_written_twice_is_refused_politely_and_named(make, starter):
    editor = make(starter)
    editor.show_section("langues")
    settle(editor)
    click(editor.findChildren(QAbstractButton, "add")[-1])
    settle(editor)

    type_text(one(editor, "Langue 4 : nom", QLineEdit), "anglais")

    marked = [w for w in editor.findChildren(QLineEdit) if w.property("invalid")]
    assert [w.accessibleName() for w in marked] == ["Langue 4 : nom"]
    message = [w for w in editor.findChildren(QLabel) if w.objectName() == "warn" and w.isVisible()]
    assert message and "« anglais » apparaît déjà plus haut" in message[0].text()
    with pytest.raises(ProfileError, match="« anglais » apparaît deux fois \\(lignes 2 et 4\\)") as error:
        editor.profile()
    assert error.value.section == "langues"
    type_text(one(editor, "Langue 4 : nom", QLineEdit), "Italien")
    assert not [w for w in editor.findChildren(QLineEdit) if w.property("invalid")]
    with pytest.raises(
        ProfileError, match="« Italien » \\(ligne 4\\) n’a pas de niveau"
    ) as error:  # saving would say so
        editor.profile()
    assert error.value.section == "langues"
    editor.focus_first_problem()  # ... and the editor takes you to the row that needs a level
    assert one(editor, "Langue 4 : nom", QLineEdit).property("invalid")  # marked, so that it takes the focus
    one(editor, "Niveau en Italien", QComboBox).setEditText("B1")
    assert editor.profile()["langues"][-1]["nom"] == "Italien"


# --------------------------------------------------------------------------------------------- reorder
def test_languages_move_up_and_down_keeping_their_ids(make, starter):
    editor = make(starter)
    editor.show_section("langues")
    settle(editor)

    click(one(editor, "Monter Langue 3", QAbstractButton))
    settle(editor)

    result = editor.profile()["langues"]
    assert [item["id"] for item in result] == ["lan-1", "lan-3", "lan-2"]
    assert [item["nom"] for item in result] == ["Français", "Espagnol", "Anglais"]
    assert editor.focusWidget() is one(editor, "Monter Langue 2", QAbstractButton)
    assert not one(editor, "Monter Langue 1", QAbstractButton).isEnabled()
    assert not one(editor, "Descendre Langue 3", QAbstractButton).isEnabled()


def test_the_moved_row_keeps_the_keyboard_focus_on_an_enabled_arrow(make, starter):
    editor = make(starter)
    editor.show_section("formations")
    settle(editor)

    click(one(editor, "Descendre Formation 2 : Initiation à la programmation Python", QAbstractButton))
    settle(editor)

    # now last: its "down" arrow is disabled, so the focus went to its "up" arrow
    assert editor.focusWidget() is one(
        editor, "Monter Formation 3 : Initiation à la programmation Python", QAbstractButton
    )


def test_experiences_are_added_removed_and_reordered(make, starter):
    editor = make(starter)
    editor.show_section("experiences")
    settle(editor)

    click(one(editor, "Monter Expérience 3 : Stage d’observation", QAbstractButton))
    settle(editor)
    assert [e["id"] for e in editor.profile()["experiences"]] == ["exp-1", "exp-3", "exp-2"]

    click(one(editor, "Supprimer Expérience 2 : Stage d’observation", QAbstractButton))
    settle(editor)
    assert [e["id"] for e in editor.profile()["experiences"]] == ["exp-1", "exp-2"]

    click(editor.findChildren(QAbstractButton, "add")[-1])
    settle(editor)
    assert editor.profile()["experiences"] == starter["experiences"][:2]  # the empty new one is ignored
    type_text(one(editor, "Expérience 3 : Poste", QLineEdit), "Barista")
    new = editor.profile()["experiences"][-1]
    assert new["id"].startswith("exp-") and new["poste"] == "Barista"
    assert new["affichage"] == "missions" and new["missions"] == {}
    assert editor.focusWidget() is one(editor, "Expérience 3 : Poste", QLineEdit)


def test_missions_are_added_edited_moved_and_removed(make, starter):
    editor = make(starter)
    editor.show_section("experiences")
    settle(editor)
    missions = list(starter["experiences"][0]["missions"])

    click(one(editor, "Descendre mission 1 de l’expérience 1", QAbstractButton))
    settle(editor)
    assert list(editor.profile()["experiences"][0]["missions"])[:2] == [missions[1], missions[0]]
    assert (
        editor.profile()["experiences"][0]["missions"][missions[0]]
        == starter["experiences"][0]["missions"][missions[0]]
    )

    click(one(editor, "Supprimer mission 1 de l’expérience 1", QAbstractButton))
    settle(editor)
    assert list(editor.profile()["experiences"][0]["missions"]) == [missions[0], *missions[2:]]

    buttons = [w for w in editor.findChildren(QAbstractButton) if w.text().endswith("Ajouter une mission")]
    click(buttons[0])
    settle(editor)
    count = len(missions)  # 8 - 1 + 1
    last = one(editor, f"Expérience 1 : Mission {count} de l’expérience 1", QPlainTextEdit)
    last.setPlainText("  Nouvelle mission  ")
    result = editor.profile()["experiences"][0]["missions"]
    new_key = list(result)[-1]
    assert new_key.startswith("mis-") and result[new_key] == "Nouvelle mission"
    assert editor.focusWidget() is last


def test_an_empty_new_mission_is_dropped_and_both_texts_survive_a_display_switch(make, starter):
    editor = make(starter)
    editor.show_section("experiences")
    settle(editor)
    combo = one(editor, "Expérience 1 : Afficher comme", QComboBox)

    combo.setCurrentIndex(combo.findData("description"))
    settle(editor)
    description = one(editor, "Expérience 1 : Description", QPlainTextEdit)
    assert description.isVisible()
    description.setPlainText("Texte libre")
    combo.setCurrentIndex(combo.findData("missions"))
    settle(editor)

    result = editor.profile()["experiences"][0]
    assert result["affichage"] == "missions" and result["description"] == "Texte libre"
    assert result["missions"] == starter["experiences"][0]["missions"]
    assert not description.isVisible()


def test_projects_keep_their_dict_order_and_visibility_boxes_invert_the_flags(make, starter):
    editor = make(starter)
    editor.show_section("projets")
    settle(editor)
    order = list(starter["projets"])
    box = one(editor, "Projet 1 : Afficher dans le CV graphique", QAbstractButton)
    assert box.isChecked()

    click(box)
    click(one(editor, "Descendre Projet 1 : Suivi de budget", QAbstractButton))
    settle(editor)

    result = editor.profile()["projets"]
    assert list(result)[:2] == [order[1], order[0]]
    assert result[order[0]]["masquer_graphique"] is True
    assert result[order[0]]["masquer_ats"] is False


def test_links_have_two_visibility_boxes_and_a_separate_github_field(make, starter):
    editor = make(rich(starter))
    editor.show_section("liens")
    settle(editor)

    click(one(editor, "Lien 1 : Afficher dans les CV ATS", QAbstractButton))  # was hidden for ATS
    type_text(one(editor, "Adresse de votre profil", QLineEdit), "https://github.com/autre")

    result = editor.profile()
    assert result["liens"][0]["masquer_ats"] is False and result["liens"][0]["masquer_graphique"] is False
    assert result["github"] == "https://github.com/autre"
    assert len(result["liens"]) == 2  # github is not folded into the links


def test_removing_the_last_item_leaves_an_honest_empty_state_with_its_button(make, starter):
    editor = make(starter)
    editor.show_section("liens")
    settle(editor)

    click(one(editor, "Supprimer Lien 2 : LinkedIn", QAbstractButton))
    settle(editor)
    click(one(editor, "Supprimer Lien 1 : Portfolio", QAbstractButton))
    settle(editor)

    texts = [w.text() for w in editor.findChildren(QLabel) if w.isVisible()]
    assert any("Aucun lien pour l’instant" in text for text in texts)
    assert editor.profile()["liens"] == []
    add = [w for w in editor.findChildren(QAbstractButton, "add")]
    assert add and add[-1].text().endswith("Ajouter un lien")
    assert editor.focusWidget() is add[-1]


# -------------------------------------------------------------------------------------- errors, hints
def test_a_bad_certification_address_is_named_and_the_field_can_be_focused(make, starter):
    editor = make(rich(starter))
    editor.show_section("certifications")
    settle(editor)

    type_text(one(editor, "Certification 1 : Adresse de vérification", QLineEdit), "pix.fr")
    editor.show_section("identite")
    settle(editor)

    with pytest.raises(ProfileError, match=r"Certification 1 \(PIX\) : l’adresse doit commencer par https://") as error:
        editor.profile()
    assert error.value.section == "certifications"
    assert isinstance(error.value, ValueError)
    editor.focus_first_problem()
    settle(editor)
    assert editor.current_section() == "certifications"
    assert editor.focusWidget() is one(editor, "Certification 1 : Adresse de vérification", QLineEdit)
    assert editor.profile(strict=False)["certifications"][0]["url"] == "pix.fr"


def test_light_hints_never_block_typing_or_collecting(make, starter):
    editor = make(starter)
    editor.show_section("liens")
    settle(editor)
    field = one(editor, "Adresse e-mail", QLineEdit)

    type_text(field, "pas-une-adresse")

    warn = [w for w in editor.findChildren(QLabel) if w.objectName() == "warn" and w.isVisible()]
    assert warn and "e-mail" in warn[0].text()
    assert editor.profile()["email"] == "pas-une-adresse"
    type_text(field, "camille@example.org")
    assert not [w for w in editor.findChildren(QLabel) if w.objectName() == "warn" and w.isVisible()]


def test_hint_helpers():
    assert email_hint("") == email_hint("a@b.fr") == ""
    assert email_hint("a@b") and email_hint("a b@c.fr")
    assert phone_hint("") == phone_hint("+33 6 12 34 56 78") == phone_hint("06.12.34.56.78") == ""
    assert phone_hint("12") and phone_hint("appelez-moi")
    assert url_hint("") == url_hint("https://a.fr") == url_hint("HTTP://a.fr") == ""
    assert url_hint("github.com/x")


def test_the_a_confirmer_notes_and_other_notes_are_kept_and_editable(make, starter):
    editor = make(starter)
    editor.show_section("autres")
    settle(editor)
    notes = one(editor, "À confirmer : une chose par ligne", QPlainTextEdit)

    notes.setPlainText("Vérifier mon numéro\n\n  Relire le CV  ")
    editor.show_section("complements")
    settle(editor)
    type_text(one(editor, "Recommandation 1 : Auteur", QLineEdit), "Alex")
    one(editor, "Ma méthode", QPlainTextEdit).setPlainText("Je relis.")

    result = editor.profile()
    assert result["a_confirmer"] == ["Vérifier mon numéro", "Relire le CV"]
    assert result["recommandations"][0]["auteur"] == "Alex"
    assert result["methode"] == "Je relis."
    assert result["recommandations"][0]["id"] == "rec-1"


def test_complements_and_certifications_pages_add_items(make, starter):
    editor = make(starter)
    editor.show_section("complements")
    settle(editor)
    click(editor._targets[("complements", "add")])
    settle(editor)
    type_text(one(editor, "Information 1 : Titre", QLineEdit), "Permis B")
    one(editor, "Information 1 : Texte", QPlainTextEdit).setPlainText("Véhicule personnel")
    editor.show_section("certifications")
    settle(editor)
    click(editor.findChildren(QAbstractButton, "add")[-1])
    settle(editor)
    type_text(one(editor, "Certification 1 : Intitulé", QLineEdit), "PIX")

    result = editor.profile()
    assert result["complements"] == [
        {"id": result["complements"][0]["id"], "titre": "Permis B", "texte": "Véhicule personnel"}
    ]
    assert result["complements"][0]["id"].startswith("cpl-")
    assert result["certifications"][0]["titre"] == "PIX" and result["certifications"][0]["id"].startswith("cer-")
    model.validate(result, {})


# ----------------------------------------------------------------------------------------------- signals
def test_every_kind_of_edit_emits_changed(make, starter):
    editor = make(starter)
    count: list[int] = []
    editor.changed.connect(lambda: count.append(1))

    type_text(one(editor, "Ville", QLineEdit), "Nantes")
    after_text = len(count)
    editor.show_section("formations")
    settle(editor)
    assert len(count) == after_text  # navigating is not an edit
    click(editor.findChildren(QAbstractButton, "add")[-1])
    after_add = len(count)
    settle(editor)
    click(one(editor, "Supprimer Formation 4", QAbstractButton))

    assert after_text >= 1 and after_add == after_text + 1 and len(count) == after_add + 1


# ----------------------------------------------------------------------------------------- accessibility
CONTROLS = (QAbstractButton, QLineEdit, QPlainTextEdit, QComboBox)


@pytest.mark.parametrize(("space", "key"), [(space, key) for space, keys in SPACE_CATEGORIES.items() for key in keys])
def test_every_control_of_every_page_has_an_accessible_name_and_nothing_is_wider_than_the_page(
    make, starter, space, key
):
    editor = make(rich(starter), width=640, height=520)
    editor.set_space(space)
    editor.show_section(key)
    settle(editor)
    page = editor._pages[key]

    for widget in page.widget().findChildren(QWidget):
        if isinstance(widget, CONTROLS) and not widget.objectName().startswith("qt_"):
            if isinstance(widget, QLineEdit) and isinstance(widget.parent(), QComboBox):
                continue  # the editable part of a combo is named with it (checked below)
            assert widget.accessibleName() or getattr(widget, "text", lambda: "")(), (
                key,
                type(widget),
                widget.objectName(),
            )
    assert page.widget().minimumSizeHint().width() <= page.viewport().width()
    assert page.horizontalScrollBar().maximum() == 0


def test_the_editable_part_of_a_language_combo_is_named_too(make, starter):
    editor = make(starter)
    editor.show_section("langues")
    settle(editor)

    combo = one(editor, "Niveau en Anglais", QComboBox)

    assert combo.lineEdit().accessibleName() == "Niveau en Anglais"


def test_tab_order_follows_the_page_top_to_bottom(make, starter):
    editor = make(starter)
    editor.show_section("formations")
    settle(editor)
    first = one(editor, "Formation 1 : Intitulé", QLineEdit)
    first.setFocus()

    order = []
    for _ in range(4):
        QTest.keyClick(editor.focusWidget(), Qt.Key.Key_Tab)
        order.append(editor.focusWidget().accessibleName())

    assert order[0] == "Formation 1 : Établissement"
    assert order[1] == "Formation 1 : Période"
    assert order[2] == "Formation 1 : Détail"


def test_the_navigation_buttons_name_their_section(make, starter):
    editor = make(starter)

    names = [w.accessibleName() for w in editor.findChildren(QAbstractButton) if w.objectName() == "catNav"]

    assert [name.split(",")[0] for name in names] == [f"Section {title}" for _, title in CATEGORIES]
    assert "3 éléments" in next(name for name in names if name.startswith("Section Langues parlées"))


# ------------------------------------------------------------------------------- review of the end of stage E3
@pytest.mark.parametrize(
    ("section", "name", "edit", "message"),
    [
        ("liens", "Lien 1 : Adresse", lambda p, url: p["liens"][0].update(url=url), r"Lien 1 \(Portfolio\)"),
        ("liens", "Adresse de votre profil", lambda p, url: p.update(github=url), "Profil GitHub"),
        (
            "projets",
            "Projet 1 : Adresse",
            lambda p, url: next(iter(p["projets"].values())).update(url=url),
            "Projet 1",
        ),
    ],
)
def test_an_address_that_is_not_a_web_address_is_refused_on_its_page_and_its_field_is_marked(
    make, starter, section, name, edit, message
):
    profile = copy.deepcopy(starter)
    edit(profile, "javascript:alert(1)")
    editor = make(profile)

    with pytest.raises(ProfileError, match=message + r".*seules les adresses web") as error:
        editor.profile()
    assert error.value.section == section
    editor.focus_first_problem()
    settle(editor)
    assert editor.current_section() == section
    assert one(editor, name, QLineEdit).property("invalid")
    assert "refusée à l’enregistrement" in url_hint("javascript:alert(1)")
    with pytest.raises(ProfileError):
        editor.check_addresses()  # what the preview asks: the same sentence, never a file name or a key


def test_no_language_at_all_is_allowed_but_a_language_without_a_level_is_refused_by_the_editor_itself(make, starter):
    profile = copy.deepcopy(starter)
    profile["langues"] = []
    editor = make(profile)

    assert editor.profile()["langues"] == []  # a blank profile must be saveable (ADR 0012)

    profile["langues"] = [{"id": "lan-1", "nom": "Italien", "niveau": ""}]
    editor.load(profile)
    with pytest.raises(ProfileError, match="« Italien » \\(ligne 1\\) n’a pas de niveau"):
        editor.profile()
    editor.focus_first_problem()
    settle(editor)
    assert one(editor, "Langue 1 : nom", QLineEdit).property("invalid")  # the row to fix is marked and focused
    assert [w for w in editor.findChildren(QLabel) if w.objectName() == "warn" and "n’a pas de niveau" in w.text()]


def test_anglais_and_english_are_the_same_language_for_the_editor(make, starter):
    editor = make(starter)
    editor.show_section("langues")
    settle(editor)
    click(editor.findChildren(QAbstractButton, "add")[-1])
    settle(editor)

    type_text(one(editor, "Langue 4 : nom", QLineEdit), "English")

    assert [w.accessibleName() for w in editor.findChildren(QLineEdit) if w.property("invalid")] == ["Langue 4 : nom"]
    with pytest.raises(ProfileError, match="« English » apparaît deux fois \\(lignes 2 et 4\\)"):
        editor.profile()


def test_a_level_typed_before_the_language_is_marked_at_once(make, starter):
    editor = make(starter)
    editor.show_section("langues")
    settle(editor)
    click(editor.findChildren(QAbstractButton, "add")[-1])
    settle(editor)

    one(editor, "Niveau en langue 4", QComboBox).setEditText("B1")

    assert [w.accessibleName() for w in editor.findChildren(QLineEdit) if w.property("invalid")] == ["Langue 4 : nom"]
    assert [w for w in editor.findChildren(QLabel) if w.objectName() == "warn" and "pas de langue" in w.text()]


def test_a_chip_with_an_ampersand_shows_it_and_gets_no_keyboard_mnemonic(make, starter):
    profile = copy.deepcopy(starter)
    profile["competences"]["#1"]["elements"].append({"id": "ele-99", "texte": "R&D"})
    editor = make(profile)
    editor.show_section("competences")
    settle(editor)

    chip = one(editor, "Compétence R&D, catégorie Python et programmation : supprimer", QAbstractButton)

    assert chip.text() == "R&&D  ×" and chip.shortcut().isEmpty()


def test_a_long_chip_is_cut_with_dots_but_keeps_its_whole_name_and_texts_are_trimmed(make, starter):
    profile = copy.deepcopy(starter)
    long_text = "compétence " * 30
    profile["competences"]["#1"]["elements"] += [
        {"id": "ele-98", "texte": long_text.strip()},
        {"id": "ele-99", "texte": "  Rust  "},
    ]
    editor = make(profile)
    editor.show_section("competences")
    settle(editor)

    chips = {w.accessibleName(): w for w in editor.findChildren(QAbstractButton) if w.objectName() == "skillChip"}
    long_chip = next(chip for name, chip in chips.items() if long_text.strip() in name)

    field = long_chip.parentWidget().parentWidget()  # the chip field: a chip is cut only when it would not fit it
    assert long_chip.text().endswith("…  ×") and long_chip.sizeHint().width() <= field.width()
    assert long_text.strip() in long_chip.toolTip()
    assert editor.profile()["competences"]["#1"]["elements"][-1]["texte"] == "Rust"


def test_removing_a_chip_says_so_and_how_to_take_it_back(make, starter):
    editor = make(starter)
    editor.show_section("competences")
    settle(editor)
    said: list[str] = []
    editor.notice.connect(said.append)

    click(one(editor, "Compétence Python, catégorie Python et programmation : supprimer", QAbstractButton))

    assert said == ["« Python » supprimé. Ctrl+Z pour annuler."]


def test_very_long_unbreakable_texts_never_push_the_buttons_or_the_page_off_screen(make, starter):
    word = "x" * 100
    profile = copy.deepcopy(starter)
    profile["experiences"][0]["poste"] = word
    profile["formations"][0]["titre"] = word
    profile["liens"][0]["label"] = word
    profile["competences"]["#1"]["titre"] = word
    profile["competences"]["#1"]["elements"][0]["texte"] = word
    editor = make(profile, width=640, height=520)

    for key in ("experiences", "formations", "liens", "competences"):
        editor.show_section(key)
        settle(editor)
        page = editor._pages[key]
        assert page.horizontalScrollBar().maximum() == 0, key
        for tool in page.widget().findChildren(QToolButton):
            assert tool.mapTo(page.viewport(), tool.rect().topRight()).x() <= page.viewport().width(), key


def test_the_card_of_a_long_title_shows_its_start_and_the_whole_title_in_a_tooltip(make, starter):
    profile = copy.deepcopy(starter)
    profile["formations"][0]["titre"] = "Un titre vraiment très long " * 8
    editor = make(profile, width=640, height=520)
    editor.show_section("formations")
    settle(editor)

    title = next(w for w in editor.findChildren(ElidedLabel) if w.text().startswith("Un titre vraiment"))

    assert title.text() in title.toolTip()  # elided: the tooltip is the full text
    assert QLabel.text(title).endswith("…") and QLabel.text(title).count("\n") == 1  # drawn on two lines at most


def test_each_new_kind_page_has_a_button_that_asks_the_window_to_show_it_in_the_cvs(make, starter):
    editor = make(starter)
    asked: list[str] = []
    editor.show_in_cvs.connect(asked.append)

    for section, rubrique in (
        ("certifications", "certifications"),
        ("interets", "centres_interet"),
        ("transversales", "competences_transversales"),
        ("complements", "complements"),
    ):
        editor.show_section(section)
        settle(editor)
        label = model.SECTION_LABELS[rubrique]
        button = next(
            w
            for w in editor._pages[CATEGORY_OF.get(section, section)].widget().findChildren(QAbstractButton)
            if w.accessibleName() == f"Afficher la rubrique {label} dans mes CV"
        )
        click(button)
        assert asked[-1] == rubrique

    assert asked == ["certifications", "centres_interet", "competences_transversales", "complements"]


def test_the_to_confirm_list_comes_first_on_its_page(make, starter):
    editor = make(starter)
    editor.show_section("autres")
    settle(editor)

    page = editor._pages["autres"].widget()
    notes = one(editor, "À confirmer : une chose par ligne", QPlainTextEdit)
    review = one(editor, "Examiner les éléments à confirmer", QAbstractButton)

    assert notes.mapTo(page, notes.rect().topLeft()).y() < review.mapTo(page, review.rect().topLeft()).y() or (
        notes.mapTo(page, notes.rect().topLeft()).x() < review.mapTo(page, review.rect().topLeft()).x()
    )
    assert dict(CATEGORIES)["autres"].startswith("Éléments à confirmer")


def test_tab_reaches_the_section_that_is_shown_not_the_first_one(make, starter):
    editor = make(starter)
    editor.show_section("langues")
    settle(editor)

    stops = [
        b.accessibleName() for b in editor.findChildren(QAbstractButton) if b.focusPolicy() & Qt.FocusPolicy.TabFocus
    ]

    assert [name.split(",")[0] for name in stops if name.startswith("Section")] == ["Section Langues parlées"]


def test_the_identity_page_has_an_optional_photo_card_with_named_buttons(make, starter):
    from test_images import encoded, synthetic

    editor = make(starter)
    editor.set_space(SPACE_COMMON)
    editor.show_section("identite")
    assert editor.photo_id() == ""
    names = {button.accessibleName(): button for button in editor.findChildren(QAbstractButton)}
    assert names["Choisir la photo du profil"].isEnabled() and not names["Retirer la photo du profil"].isEnabled()
    asked = []
    editor.photo_requested.connect(lambda: asked.append(True))
    names["Choisir la photo du profil"].click()
    assert asked == [True]

    editor.picture_source = lambda identifier: encoded(synthetic(40, 40), "JPG")
    changes = []
    editor.changed.connect(lambda: changes.append(True))
    editor.set_photo("img-0123abcd")
    assert editor.photo_id() == "img-0123abcd" and changes
    assert editor.profile()["photo"] == "img-0123abcd"
    names = {button.accessibleName(): button for button in editor.findChildren(QAbstractButton)}
    assert names["Retirer la photo du profil"].isEnabled()
    names["Retirer la photo du profil"].click()
    assert editor.photo_id() == "" and "photo" not in editor.profile()


def test_the_acquis_of_a_formation_are_added_edited_moved_and_removed_with_stable_ids(make, starter):
    editor = make(starter)
    editor.show_section("formations")
    settle(editor)
    assert "acquis" not in editor.profile()["formations"][0]  # nothing is written for a list nobody filled in
    for number in (1, 2, 3):
        click(one(editor, "Formation 1 : ajouter dans acquis", QAbstractButton))
        settle(editor)
        one(editor, f"Formation 1 : Acquis n°{number}", QPlainTextEdit).setPlainText(f"  Acquis {number}  ")
    rows = editor.profile()["formations"][0]["acquis"]
    assert [row["texte"] for row in rows] == ["Acquis 1", "Acquis 2", "Acquis 3"]  # trimmed
    assert len({row["id"] for row in rows}) == 3 and all(row["id"].startswith("sou-") for row in rows)
    click(one(editor, "Descendre acquis n°1 (Formation 1)", QAbstractButton))
    settle(editor)
    moved = editor.profile()["formations"][0]["acquis"]
    assert [row["texte"] for row in moved] == ["Acquis 2", "Acquis 1", "Acquis 3"]
    assert [row["id"] for row in moved] == [rows[1]["id"], rows[0]["id"], rows[2]["id"]]  # the ids follow the texts
    click(one(editor, "Supprimer acquis n°2 (Formation 1)", QAbstractButton))
    settle(editor)
    assert [row["texte"] for row in editor.profile()["formations"][0]["acquis"]] == ["Acquis 2", "Acquis 3"]


def test_an_empty_sub_item_is_dropped_and_an_emptied_list_is_not_written(make, starter):
    editor = make(starter)
    editor.show_section("experiences")
    settle(editor)
    click(one(editor, "Expérience 1 : ajouter dans réalisations", QAbstractButton))
    settle(editor)  # a new row nobody filled in
    assert "realisations" not in editor.profile()["experiences"][0]


def test_a_project_link_is_kept_with_its_label_and_an_address_that_cannot_be_printed_is_refused(make, starter):
    editor = make(starter)
    editor.show_section("projets")
    settle(editor)
    click(one(editor, "Projet 1 : ajouter dans liens", QAbstractButton))
    settle(editor)
    one(editor, "Projet 1 : Liens n°1, nom affiché", QLineEdit).setText("Code source")
    address = one(editor, "Projet 1 : Liens n°1, adresse", QLineEdit)
    address.setText("https://example.com/code")
    link = next(iter(editor.profile()["projets"].values()))["liens"][0]
    assert (link["texte"], link["url"]) == ("Code source", "https://example.com/code") and link["id"].startswith("sou-")
    address.setText("javascript:alert(1)")
    with pytest.raises(ProfileError, match="Projet 1"):
        editor.profile()
