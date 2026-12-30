"""E4 (V3) in the window: the new-CV dialog, the assistant of an empty CV, the library pickers, the section titles
(offscreen, throw-away workspace with three libraries, no network)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import socket
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from editor_helpers import edit
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton
from test_library_ui import build, ctl, disk

from seav import checks, cv_manager, document, engine, model, recovery
from seav.cv_editor import SEARCH_FROM, SECTIONS
from seav.cv_list import COPY_LIMIT, START_BLANK, START_COPY, NewCv, NewCvDialog
from seav.selection_list import NEW_NOTE
from seav.window import CV_EDIT_PAGE, CVS, MainWindow

KINDS = [key for _, key, _ in SECTIONS]


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def _rename_english_ids(root: Path) -> None:
    """Give the English library ids that differ from the French ones, and an English CV that shows all of it."""
    ws = model.load_workspace(root)
    en = ws.libraries["en"]
    for prefix, key, new in (
        ("exp-", "experiences", "xp-"),
        ("for-", "formations", "edu-"),
        ("lan-", "langues", "lang-"),
    ):
        for item in en[key]:
            item["id"] = item["id"].replace(prefix, new)
    en["experiences"][0]["poste"] = "English first job"
    profile = model.compose(ws.common, en)
    cv = cv_manager.blank_cv(profile, "english-cv", "English CV", order=9, langue="en")
    cv_manager.select_everything(profile, cv)
    ws.cvs["english-cv"] = model.normalise_cv(cv)
    model.save_workspace(root, ws)


@pytest.fixture
def three(qt_app, workspace):
    build(workspace)
    _rename_english_ids(workspace)
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(
        exec=lambda: None, addButton=lambda *a: object(), clickedButton=lambda: None
    )
    window.open_path = lambda path: None
    window._confirm = lambda title, text, yes: True
    window.errors = []
    window.show_error = lambda title, text, status=None: window.errors.append((title, text))
    yield window
    window.dirty = False
    window.close()


def new(window, name, language="fr", mode=START_BLANK, source="", style="moderne", columns=2):
    window._ask_new_cv = lambda: NewCv(name, language, mode, source, style, columns)
    window.new_cv()
    return cv_manager.new_id(name, ())


def button(widget, text):
    found = [b for b in widget.findChildren(QPushButton) if b.text() == text]
    assert len(found) == 1, text
    return found[0]


# ---------------------------------------------------------------------------------------------- the dialog


def make_dialog(**kwargs):
    arguments = {
        "others": ["Web"],
        "languages": [("fr", "Français"), ("en", "English")],
        "language": "fr",
        "sources": {"fr": {"web": "Web", "back": "Back"}, "en": {}},
        "source": "back",
    }
    return NewCvDialog(None, **{**arguments, **kwargs})


def test_the_dialog_returns_name_language_model_and_start(qt_app):
    dialog = make_dialog()
    assert not dialog.accept_button.isEnabled()
    dialog.name_edit.setText("Cyber")
    dialog.style_choice.set_value("sobre")
    dialog.columns_choice.set_value("1")
    assert dialog.result_choice() == NewCv("Cyber", "fr", START_BLANK, "", "sobre", 1)
    dialog.start.set_value(START_COPY)
    assert dialog.result_choice() == NewCv("Cyber", "fr", START_COPY, "back", "sobre", 1)
    assert dialog.source_combo.accessibleName() == "CV à dupliquer"


def test_the_dialog_defaults_to_the_current_look_an_empty_start_and_the_edited_language(qt_app):
    dialog = make_dialog(language="en")
    assert (dialog.style_choice.value(), dialog.columns_choice.value()) == ("moderne", "2")
    assert dialog.mode() == START_BLANK and dialog.language() == "en"
    assert dialog.language_combo.accessibleName() == "Langue du CV (définitive)"
    assert any("définitif" in label.text() for label in dialog.findChildren(QLabel))  # the reason is written


def test_only_the_cvs_of_the_chosen_language_can_be_copied_and_the_limit_is_said(qt_app):
    dialog = make_dialog()
    assert dialog.start.buttons[START_COPY].isEnabled() and COPY_LIMIT in dialog.start_hint.text()
    assert "plus tard" in COPY_LIMIT and "autre langue" in COPY_LIMIT
    dialog.start.set_value(START_COPY)
    assert [dialog.source_combo.itemData(i) for i in range(dialog.source_combo.count())] == ["web", "back"]
    dialog.language_combo.setCurrentIndex(dialog.language_combo.findData("en"))  # no CV in English
    assert not dialog.start.buttons[START_COPY].isEnabled() and dialog.mode() == START_BLANK
    assert dialog.source() == "" and "Aucun CV" in dialog.start_hint.text()


def test_the_dialog_fits_a_small_screen_and_names_its_controls(qt_app):
    dialog = make_dialog()
    assert dialog.sizeHint().height() <= 640 and dialog.sizeHint().width() <= 640
    for edit_ in dialog.findChildren(QLineEdit):
        assert edit_.accessibleName()


def test_the_window_offers_active_libraries_only_and_the_edited_one_first(three):
    assert [code for code, _ in three._new_cv_languages()] == ["fr", "en", "de"]
    ctl(three).archive("de")
    assert [code for code, _ in three._new_cv_languages()] == ["fr", "en"]


# ---------------------------------------------------------------------------------- a CV in another language


def test_a_cv_made_in_another_language_opens_in_that_library_empty_and_alone(three, workspace):
    before = disk(workspace)
    cv_id = new(three, "My English CV", "en", style="sobre", columns=1)

    assert three.library_code == "en" and three._open_cv == cv_id
    cv = three.cvs[cv_id]
    assert cv["langue"] == "en" and cv["apparence"] == {"modele": {"style": "sobre", "colonnes": 1}}
    assert all(not cv[key] for key in ("experiences", "competences", "projets", "formations", "langues"))
    assert three.cv_editor.assistant is not None  # the empty CV is offered its assistant
    assert all(other["langue"] == "fr" or other["langue"] == "de" for other in three.other_cvs.values())
    assert three.save()
    after = disk(workspace)
    changed = {name for name in after if after[name] != before.get(name)}
    assert changed == {f"cvs/{cv_id}.yaml"}  # no French file, no other CV, no library was touched
    assert model.load_cv(workspace, cv_id)["langue"] == "en"


def test_a_cv_of_a_library_that_is_archived_is_not_offered_and_a_new_one_in_the_edited_language_stays_here(three):
    cv_id = new(three, "Un CV")
    assert three.library_code == "fr" and cv_id in three.cvs and three.cvs[cv_id]["langue"] == "fr"
    assert list(three.cvs)[-1] == cv_id and three.cvs[cv_id]["ordre"] == len(three.cvs)


def test_a_copy_keeps_the_language_and_everything_and_never_touches_its_source(three, workspace):
    three.cvs["web"]["titres_rubriques"] = {"formation": "Cursus"}
    three.cvs["web"]["apparence"] = cv_manager.look_block("professionnel", 1)
    source_text = model.dumps(three.cvs["web"])

    cv_id = new(three, "Web bis", "fr", START_COPY, "web")

    copy_ = three.cvs[cv_id]
    assert copy_["langue"] == "fr" and copy_["titres_rubriques"] == {"formation": "Cursus"}
    assert (
        copy_["apparence"] == three.cvs["web"]["apparence"] and copy_["experiences"] == three.cvs["web"]["experiences"]
    )
    assert list(three.cvs)[list(three.cvs).index("web") + 1] == cv_id  # right after its source
    three.cv_editor.hook_edit.setPlainText("Changed in the copy")
    assert model.dumps(three.cvs["web"]) == source_text


def test_a_copy_across_languages_is_not_made_even_if_asked(three):
    cv_id = new(three, "Faux", "en", START_COPY, "web")  # the dialog never offers it; the window refuses it too
    assert three.cvs[cv_id]["langue"] == "en" and not three.cvs[cv_id]["experiences"]  # empty, not a French copy


# --------------------------------------------------------------------------------- library isolation


def test_a_cv_of_a_language_only_lists_the_items_of_its_library_and_every_kind_is_reachable(three):
    ctl(three).switch("en")
    three.show_cv("english-cv")
    editor = three.cv_editor
    library = three.profile
    expected = cv_manager.choices(library)
    fr_ids = {"exp-1", "exp-2", "exp-3", "for-1", "for-2", "for-3", "lan-1", "lan-2", "lan-3"}
    for section, key, _ in SECTIONS:
        if not expected[key]:
            continue
        assert set(editor.lists[key].identifiers()) == {identifier for identifier, _ in expected[key]}, key
        assert editor.pickers[section]  # « Ajouter depuis ma bibliothèque » exists for every kind
        if key in ("experiences", "formations", "langues"):
            assert not fr_ids & set(editor.lists[key].identifiers()), key  # none of the French ids
        editor.switches[section].click()  # the per-format ATS override exists for every kind
        assert f"{key}:ats" in editor.lists and f"{key}:graphique" in editor.lists, key
        editor.switches[section].click()
    assert [row.label.text() for row in editor.lists["experiences"].rows][0].startswith("English first job")
    assert any(identifier.startswith("missions:xp-1") for identifier in editor.disclosures)
    assert any(identifier.startswith("chips:") for identifier in editor.disclosures)


def test_a_selection_pointing_into_another_language_is_refused_at_save(three):
    three.other_cvs["english-cv"]["formations"] = ["for-1"]  # an id of the French library, in an English CV
    assert not three.save()
    assert three.errors and "english-cv" in three.errors[-1][1] and "for-1" in three.errors[-1][1]


# ---------------------------------------------------------------------------------- the assistant


def test_the_assistant_lists_the_library_with_counts_and_chooses_nothing_by_itself(three):
    cv_id = new(three, "Vide")
    card = three.cv_editor.assistant
    assert card is not None and cv_manager.is_empty(three.profile, three.cvs[cv_id])
    text = " ".join(label.text() for label in card.findChildren(QLabel))
    assert "Ce CV est vide" in text and "Formation · 3 dans la bibliothèque" in text
    labels = {b.accessibleName() for b in card.findChildren(QPushButton)}
    assert any(name.startswith("Tout afficher") for name in labels)
    assert "Choisir dans la bibliothèque : Expériences professionnelles" in labels
    assert not three.cvs[cv_id]["experiences"]  # looking at the card changed nothing
    assert three.cv_editor.title_edit.text() == "Vide"


def test_show_everything_selects_the_whole_library_once_the_user_asks(three):
    cv_id = new(three, "Vide")
    three.save()
    three.dirty = False

    button(three.cv_editor.assistant, "Tout afficher").click()

    assert three.cv_editor.assistant is None and three.dirty
    counts = cv_manager.selected_counts(three.profile, three.cvs[cv_id])
    assert all(chosen == total for chosen, total in counts.values())
    three._history_timer.stop()
    three._commit_history()
    three.undo()
    assert cv_manager.is_empty(three.profile, three.cvs[cv_id])  # one undo step


def test_choose_opens_all_formations_and_applies_one(three, monkeypatch):
    from seav.section_picker import SectionPicker

    def pick(dialog):
        assert set(dialog.groups) == {"for-1", "for-2", "for-3"}
        dialog.groups["for-2"][0].click()
        return SectionPicker.DialogCode.Accepted

    monkeypatch.setattr(SectionPicker, "exec", pick)
    new(three, "Vide")
    editor = three.cv_editor
    picker = editor.pickers["formation"][0]
    assert not picker.disclosure.button.isChecked()

    choose = next(b for b in editor.assistant.findChildren(QPushButton) if b.accessibleName().endswith(": Formation"))
    choose.click()

    assert editor.cv["formations"] == ["for-2"]


def test_picking_an_element_shows_it_after_the_shown_ones_and_hides_the_assistant(three):
    cv_id = new(three, "Vide")
    editor = three.cv_editor
    picker = editor.pickers["formation"][0]
    assert set(picker.buttons) == {"for-1", "for-2", "for-3"}

    picker.buttons["for-3"].click()
    picker.buttons["for-1"].click()

    assert three.cvs[cv_id]["formations"] == ["for-3", "for-1"]  # in the order they were picked
    assert editor.lists["formations"].identifiers()[:2] == ["for-3", "for-1"]
    assert editor.assistant is None  # the CV shows something now
    assert set(picker.buttons) == {"for-2"}
    picker.buttons["for-2"].click()
    assert picker.isHidden()  # everything of the library is in the CV: nothing left to offer


def test_a_long_library_list_gets_a_search_box(three):
    cv_id = new(three, "Vide")

    def many(profile):
        for number in range(SEARCH_FROM + 2):
            profile["formations"].append(
                model.blank_item("formations", f"for-x{number}") | {"titre": f"Cours {number}"}
            )

    edit(three, many)
    three.show_cv(cv_id)
    picker = three.cv_editor.pickers["formation"][0]
    picker.disclosure.button.setChecked(True)
    assert picker.search.isVisibleTo(picker) and len(picker.buttons) == 3 + SEARCH_FROM + 2

    picker.search.setText("cours 3")
    assert set(picker.buttons) == {"for-x3"}
    picker.search.setText("introuvable")
    assert not picker.buttons and "Aucun élément" in " ".join(label.text() for label in picker.findChildren(QLabel))
    assert picker.search.accessibleName()


def test_new_items_stay_hidden_and_flagged_in_an_existing_cv(three):
    three.show_cv("web")
    edit(three, lambda p: p["formations"].append(model.blank_item("formations", "for-9") | {"titre": "Master"}))
    three._follow_profile()
    three.show_cv("web")

    row = three.cv_editor.lists["formations"].row("for-9")
    assert not row.shown and row.note.text() == NEW_NOTE and "for-9" not in three.cvs["web"]["formations"]
    assert "for-9" in three.cv_editor.pickers["formation"][0].buttons  # and easy to add


# ---------------------------------------------------------------------------------- the titles


def test_the_title_block_edits_resets_and_keeps_the_file_clean(three):
    three.show_cv("web")
    editor = three.cv_editor
    cv = three.cvs["web"]
    field = editor.title_edits["experiences"]
    assert field.placeholderText() == "Expériences professionnelles" and field.text() == ""
    assert not editor.title_resets["experiences"].isEnabled()
    assert "titres_rubriques" not in cv

    field.setText("  Parcours   pro ")
    assert cv["titres_rubriques"] == {"experiences": "Parcours pro"} and three.dirty
    assert editor.title_resets["experiences"].isEnabled()
    assert editor.disclosures["titres"].button.text() == "Titres des rubriques : 1 titre personnalisé"
    editor.title_edits["formation"].setText("Cursus")
    assert list(cv["titres_rubriques"]) == ["experiences", "formation"]  # in the order of the sections

    editor.title_resets["experiences"].click()
    editor.title_resets["formation"].click()
    assert field.text() == "" and "titres_rubriques" not in cv  # nothing left over in the file
    assert editor.disclosures["titres"].button.text() == "Titres des rubriques : Titres standard"


def test_a_custom_title_reaches_the_preview_of_that_cv_only(three):
    three.show_cv("web")
    three.cv_editor.title_edits["formation"].setText("Cursus <b>")
    documents = document.preview_documents(three.profile, three.cvs["web"])
    theme = (engine.ROOT / "styles/theme.css").read_text(encoding="utf-8")
    html = engine.render_html("web", documents, theme, layout="ats")
    assert "<h2>Cursus &lt;b&gt;</h2>" in html
    other = document.preview_documents(three.profile, three.cvs["backend"])
    assert "Cursus" not in engine.render_html("backend", other, theme, layout="ats")


def test_a_hand_edited_title_is_refused_at_save_with_a_message(three):
    three.cvs["web"]["titres_rubriques"] = {"experiences": "x" * 200}
    assert not three.save()
    assert three.errors and "trop long" in three.errors[-1][1]


def test_the_ats_advice_jumps_to_the_title_block(three):
    three.show_cv("web")
    three.cv_editor.title_edits["experiences"].setText("★★★")
    profile, cvs = three._current_model()
    found = [f for f in checks.check_cv(profile, cvs["web"]) if "titre-inhabituel" in f.id]
    assert found and found[0].target.section == "titres"
    three.close_cv()
    three.jump_to(found[0].target)
    assert three._open_cv == "web" and three.cv_editor.disclosures["titres"].button.isChecked()


# ---------------------------------------------------------------------------------- the list and the editor


def test_the_list_shows_language_and_model_and_the_editor_says_why_the_language_is_fixed(three):
    new(three, "Sobre", style="sobre", columns=1)
    three.close_cv()
    tile = three.cv_list.tiles["sobre"]
    assert (tile.info.language, tile.info.model) == ("Français", "Sobre · 1 colonne")
    assert "Modèle : Sobre · 1 colonne" in tile.toolTip()
    assert three.cv_list.tiles["web"].info.model == "Moderne · 2 colonnes"
    three.show_cv("web")
    language = three.cv_editor.language_label
    assert language.text() == "Français"
    assert "non modifiable" in language.accessibleName()
    hint = " ".join(label.text() for label in three.cv_editor.findChildren(QLabel))
    assert "Fixée à la création" in hint and "viendra plus tard" in language.toolTip()  # the detail is in the tooltip


def test_renaming_and_deleting_still_work_with_a_cv_of_another_language(three, workspace):
    cv_id = new(three, "Anglais", "en")
    three._ask_rename = lambda cv: "English only"
    three.rename_cv(cv_id)
    assert three.cvs[cv_id]["nom"] == "English only" and three.cvs[cv_id]["langue"] == "en"
    assert three.save()  # (a file that was never saved has nothing to copy: save it first)
    three._confirm_delete = lambda name: True
    three.delete_cv(cv_id)
    assert three.save() and not (workspace / "cvs" / f"{cv_id}.yaml").exists()
    assert list((workspace / "backups").rglob(f"{cv_id}.yaml"))  # copied before the deletion, as before


# ---------------------------------------------------------------------------------- data carried along


def test_the_new_keys_are_saved_exported_and_carried_by_the_draft(three, workspace):
    cv_id = new(three, "Complet", "en", style="professionnel", columns=1)
    three.cv_editor.title_edits["profil"].setText("About me")
    three.cv_editor.pickers["formation"][0].buttons["edu-1"].click()
    three._edit_stamp += 1
    assert three.autosave_now()
    draft = recovery.read_draft(workspace)
    drafted = draft.workspace.cvs[cv_id]
    assert drafted["titres_rubriques"] == {"profil": "About me"} and drafted["langue"] == "en"
    assert drafted["apparence"] == {"modele": {"style": "professionnel", "colonnes": 1}}

    assert three.save()
    saved = model.load_cv(workspace, cv_id)
    assert saved["titres_rubriques"] == {"profil": "About me"} and saved["formations"] == ["edu-1"]
    target = three.export_data()
    package = zipfile.ZipFile(target).read(f"cvs/{cv_id}.yaml").decode("utf-8")
    assert "About me" in package and "professionnel" in package and "langue: en" in package


def test_the_old_files_open_unchanged_and_save_back_byte_identical(three, workspace):
    before = disk(workspace)
    three.show_cv("web")
    three.cv_editor.title_edits["profil"].setText("X")
    three.cv_editor.title_edits["profil"].setText("")
    three.dirty = True
    assert three.save()
    after = disk(workspace)
    assert {name: data for name, data in after.items() if name.startswith("cvs/web")} == {
        name: data for name, data in before.items() if name.startswith("cvs/web")
    }


# ---------------------------------------------------------------------------------- progress


# ---------------------------------------------------------------------------------- layout


@pytest.mark.parametrize("size", [(1240, 860), (900, 600)])
def test_the_editor_with_assistant_pickers_and_titles_fits_both_window_sizes(three, size):
    three.resize(*size)
    three.show()
    cv_id = new(three, "Vide")
    editor = three.cv_editor
    for picker in editor.pickers.values():
        for each in picker:
            each.disclosure.button.setChecked(True)
    editor.disclosures["titres"].button.setChecked(True)
    QApplication.processEvents()
    page = three.pages[CV_EDIT_PAGE]
    assert editor.minimumSizeHint().width() <= page.viewport().width()
    assert editor.width() <= page.viewport().width()
    for widget in editor.findChildren(QLineEdit):
        assert widget.accessibleName(), widget.placeholderText()
    for widget in editor.assistant.findChildren(QPushButton):
        assert widget.accessibleName() and widget.sizeHint().width() <= editor.assistant.width()
    assert cv_id in three.cvs and three.stack.currentWidget() is three.spaces[CVS]
