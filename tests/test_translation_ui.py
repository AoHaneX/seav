"""ADR 0018 in the window (offscreen): the languages of an element on its card, the actions that create, link, compare
and detach versions, and the summary of what is missing. Nothing is translated, and every action is one undo step."""

# ruff: noqa: F811 - `three` is the fixture of test_library_ui, imported to be reused
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from editor_helpers import settle
from PySide6.QtWidgets import QPushButton
from test_library_ui import three  # noqa: F401 - the fixture: fr (default) + en (a copy, not linked) + de (empty)

from seav import itemkinds, model, suivi, translations
from seav.translation_controller import CREATE_MISSING
from seav.translation_widgets import COMPARE, CREATE, LINK, OPEN, UNLINK, ComparisonDialog, TranslationStrip
from seav.window import MainWindow


def strips(window, section):
    window.profile_editor.show_section(section)
    settle(window)
    return window.profile_editor.findChildren(TranslationStrip)


def docs(window):
    return window.library_ctl.workspace().libraries


def first_item(window, kind, code="fr"):
    return next(found for found in itemkinds.iter_items(docs(window)[code]) if found.kind.name == kind)


def test_each_card_says_which_languages_the_element_exists_in(three):
    found = strips(three, "formations")

    assert found and {code for strip in found for code in strip.buttons} == {"en", "de"}
    first = found[0]
    assert first.buttons["en"].text() == "English · manquante" and first.buttons["de"].property("state") == "missing"
    assert first.actions_of("en") == [
        "Créer la version English à partir de celle-ci (à traduire)",
        "Lier à un élément existant…",
    ]
    assert first.buttons["en"].accessibleName() == "Version English : manquante"


def test_a_single_language_shows_no_strip(workspace, qt_app):
    window = MainWindow()

    assert strips(window, "formations") == []
    window.profile_editor.show_section("autres")
    settle(window)
    assert not [b for b in window.profile_editor.findChildren(QPushButton) if "Créer les versions" in b.text()]


def test_creating_a_version_copies_it_marked_to_translate_and_opens_it(three):
    source = first_item(three, "formation")
    before = dict(source.holder)

    three.translation_ctl.request(CREATE, "formation", source.id, "de")

    assert three.library_code == "de"
    ws = three.library_ctl.workspace()
    created = translations.versions_of(ws.libraries, "fr", source.id)["de"]
    assert created.state == translations.TO_TRANSLATE
    assert suivi.status_of(ws.libraries["de"], created.id) == suivi.TO_TRANSLATE
    german = itemkinds.get(ws.libraries["de"], created.id)
    assert german.holder["titre"] == source.holder["titre"]  # a copy: the text still is in the source language
    assert {k: v for k, v in ws.libraries["fr"].items() if k != "formations"}  # the source library is still there
    fr = itemkinds.get(ws.libraries["fr"], source.id)
    assert {k: v for k, v in fr.holder.items() if k != "ref"} == {k: v for k, v in before.items() if k != "ref"}
    strip = strips(three, "formations")
    assert strip and "fr" in strip[0].buttons and strip[0].buttons["fr"].text() == "Français · présente"
    three.undo()
    assert "de" in three.libs and not translations.versions_of(docs(three), "fr", source.id)


def test_two_existing_elements_are_linked_without_touching_their_texts(three):
    source = first_item(three, "formation")
    english = first_item(three, "formation", "en")
    before = (dict(source.holder), dict(english.holder))
    three.translation_ctl._ask_element = lambda label, items: english.id

    three.translation_ctl.request(LINK, "formation", source.id, "en")

    ws = three.library_ctl.workspace()
    assert translations.versions_of(ws.libraries, "fr", source.id)["en"].id == english.id
    after = (itemkinds.get(ws.libraries["fr"], source.id).holder, itemkinds.get(ws.libraries["en"], english.id).holder)
    for now, was in zip(after, before, strict=True):
        assert {k: v for k, v in now.items() if k != "ref"} == was
    assert three.library_code == "fr"


def test_a_version_is_compared_side_by_side_read_only_then_detached(three):
    source = first_item(three, "experience")
    three.translation_ctl.request(CREATE, "experience", source.id, "en")
    three._language_chosen("fr")
    shown = []
    three.translation_ctl._show_comparison = shown.append

    three.translation_ctl.request(COMPARE, "experience", source.id, "en")

    dialog = shown[0]
    assert isinstance(dialog, ComparisonDialog) and dialog.cells
    assert any(left.text() == source.holder["poste"] for left, _ in dialog.cells)
    three.translation_ctl.request(UNLINK, "experience", source.id, "en")
    ws = three.library_ctl.workspace()
    assert translations.versions_of(ws.libraries, "fr", source.id) == {}
    assert len(list(itemkinds.iter_items(ws.libraries["en"]))) >= len(list(itemkinds.iter_items(ws.libraries["fr"])))


def test_opening_a_version_shows_that_language(three):
    source = first_item(three, "formation")
    three.translation_ctl.request(CREATE, "formation", source.id, "en")
    three._language_chosen("fr")

    three.translation_ctl.request(OPEN, "formation", source.id, "en")

    assert three.library_code == "en" and three.profile_editor.space() == "bibliotheque"


def test_the_missing_versions_are_created_at_once_after_a_confirmation(three):
    ws = three.library_ctl.workspace()
    total = len(translations.overview(ws.libraries, "fr", ["de"]))
    three.profile_editor.show_section("autres")
    settle(three)
    button = next(
        b
        for b in three.profile_editor.findChildren(QPushButton)
        if b.text() == "Créer les versions manquantes en Deutsch…"
    )
    assert button.isEnabled()

    three.confirmed = False
    three.translation_ctl.request(CREATE_MISSING, "", "", "de")
    assert translations.summary(docs(three), "fr", ["de"])["de"]["missing"] == total  # declined: nothing happened
    three.confirmed = True
    three.translation_ctl.request(CREATE_MISSING, "", "", "de")

    counts = translations.summary(docs(three), "fr", ["de"])["de"]
    assert counts == {"missing": 0, "to_translate": total, "to_confirm": 0}
    assert three.library_code == "fr" and three.asked
    for _ in range(2):
        three.undo()
    assert translations.summary(docs(three), "fr", ["de"])["de"]["missing"] == total


def test_a_version_of_a_half_typed_profile_is_refused_politely(three):
    three.translation_ctl.request(CREATE, "formation", "does-not-exist", "de")

    assert three.errors and "Aucun élément" in three.errors[-1][1]


def test_a_copied_library_is_linked_and_marked_in_the_window(three):
    from seav.library_dialogs import START_COPY, NewLibrary

    three.library_ctl._ask_create = lambda ws: NewLibrary("it", "Italiano", START_COPY, "fr")
    three.library_ctl.create()

    ws = three.library_ctl.workspace()
    counts = translations.summary(ws.libraries, "fr", ["it"])["it"]
    assert counts["missing"] == 0 and counts["to_translate"] > 0
    model.validate_workspace(ws)
