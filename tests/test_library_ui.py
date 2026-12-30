"""E3: the libraries in the window (offscreen): selector, management, creation, import, undo, save, draft, walk.

A three-language workspace is built on disk from the fictional demo data: fr (default, four CVs), en (a copy with
one CV of its own) and de (empty, no CV).
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import copy
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest
from editor_helpers import edit, name_box
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton

from seav import cv_manager, libraries, model, profile_markdown, recovery
from seav.cv_list import NewCv
from seav.import_dialog import ImportDialog
from seav.library_dialogs import (
    IMPORT_NEW,
    IMPORT_REPLACE,
    START_COPY,
    START_EMPTY,
    START_IMPORT,
    START_TEMPLATE,
    DuplicateDialog,
    LabelDialog,
    LibrariesDialog,
    LibraryImport,
    LibraryImportDialog,
    NewLibrary,
    NewLibraryDialog,
)
from seav.profile_editors import SPACE_COMMON, SPACE_LIBRARY
from seav.window import APPEARANCE, CVS, EXPORTS, HOME, PREVIEW, PROFILE, MainWindow


def build(root: Path, archived_de: bool = False) -> model.Workspace:
    """fr + en (copy with its own CV) + de (empty), written to `root` through the model."""
    ws = model.load_workspace(root)
    ws = libraries.duplicate(ws, "fr", "en", "English")
    profile = model.compose(ws.common, ws.libraries["en"])
    ws.cvs["english-cv"] = cv_manager.blank_cv(profile, "english-cv", "English CV", order=9, langue="en")
    cv_manager.select_everything(profile, ws.cvs["english-cv"])  # a new CV is empty: this one shows the whole library
    ws = libraries.create_empty(ws, "de", "Deutsch")
    if archived_de:
        ws = libraries.archive(ws, "de")
    model.save_workspace(root, ws)
    return model.load_workspace(root)


def disk(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and p.relative_to(root).parts[0] not in ("backups", "recovery", ".seav-write.lock")
    }


@pytest.fixture
def three(qt_app, workspace):
    build(workspace)
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(
        exec=lambda: None, addButton=lambda *a: object(), clickedButton=lambda: None
    )
    window.opened = []
    window.open_path = lambda path: window.opened.append(Path(path))
    window.errors = []
    window.show_error = lambda title, text, status=None: window.errors.append((title, text))
    window.confirmed = True
    window._confirm = lambda title, text, yes: window.asked.append((title, text, yes)) or window.confirmed
    window.asked = []
    yield window
    window.dirty = False
    window.close()


def ctl(window):
    return window.library_ctl


def labels_of(window):
    return list(window.selector.languages)


# --------------------------------------------------------------------------------------------- selector


def test_the_spaces_bar_lists_the_common_space_then_the_active_languages(three):
    selector = three.selector
    assert selector.common_button.text() == "Informations communes"
    assert selector.common_button.accessibleName() == "Espace : Informations communes"
    assert labels_of(three) == ["fr", "en", "de"] and selector.current() == "fr"
    assert (
        selector.languages["fr"].isChecked()
        and "Français" in selector.languages["fr"].text()
        and not selector.languages["fr"].icon().isNull()
    )  # the main one
    assert "langue principale" in selector.languages["fr"].accessibleName()
    assert selector.languages["en"].icon().isNull()
    assert selector.manage_button.accessibleName() and "Langues" in selector.manage_button.text()
    assert all(button.focusPolicy() for button in selector.focus_order())


def test_the_common_space_and_the_languages_are_three_places_of_one_profile(three):
    selector, editor = three.selector, three.profile_editor
    selector.common_button.click()
    assert editor.space() == SPACE_COMMON and selector.common_button.isChecked()
    assert editor.available_sections() == ["identite", "liens"]
    selector.languages["en"].click()
    assert three.library_code == "en" and editor.space() == SPACE_LIBRARY and selector.languages["en"].isChecked()
    editor.space_requested.emit(SPACE_COMMON)  # « Ouvrir Informations communes » of a card
    assert selector.common_button.isChecked() and three.library_code == "en"
    editor.show_section("experiences")  # a page of the languages: the bar follows
    assert selector.languages["en"].isChecked() and editor.space() == SPACE_LIBRARY


def test_the_main_language_is_chosen_from_the_common_space(three):
    editor = three.profile_editor
    editor.set_space(SPACE_COMMON)
    combo = next(w for w in editor.findChildren(QComboBox) if w.accessibleName() == "Langue principale du profil")
    combo.setCurrentIndex(combo.findData("en"))
    combo.activated.emit(combo.currentIndex())
    assert model.default_library(three.common) == "en" and three.dirty


def test_an_archived_library_is_not_in_the_selector(three):
    ctl(three).archive("de")
    assert labels_of(three) == ["fr", "en"]
    ctl(three).restore("de")
    assert labels_of(three) == ["fr", "en", "de"]


def test_the_language_is_said_once_by_the_tabs_not_on_every_card(three):
    editor = three.profile_editor
    for space, key in ((SPACE_COMMON, "identite"), (SPACE_COMMON, "liens"), (SPACE_LIBRARY, "experiences")):
        editor.set_space(space)
        editor.show_section(key)
        tags = [label for label in editor._pages[key].findChildren(QLabel) if label.objectName() == "scopeTag"]
        assert not tags, (space, key)
    ctl(three).switch("en")
    editor.show_section("experiences")
    assert not [w for w in editor._pages["experiences"].findChildren(QLabel) if w.objectName() == "scopeTag"]
    assert three.selector.current() == "en"  # the language is told by the tabs, once


def test_switching_keeps_every_unsaved_edit_in_every_library(three):
    name_box(three).setText("Camille Test")  # common data
    edit(three, lambda p: p.update(localisation="Lyon"))
    ctl(three).switch("en")
    assert three.library_code == "en" and three.profile["nom"] == "Camille Test"  # common: shared
    assert three.profile["localisation"] != "Lyon"
    edit(three, lambda p: p.update(localisation="London"))
    ctl(three).switch("de")
    ctl(three).switch("fr")
    assert three.profile["localisation"] == "Lyon" and three.dirty
    ctl(three).switch("en")
    assert three.profile["localisation"] == "London"
    ws = three._workspace_now()
    assert ws.libraries["fr"]["localisation"] == "Lyon" and ws.libraries["en"]["localisation"] == "London"
    assert ws.common["nom"] == "Camille Test"


def test_switching_is_not_an_edit(three):
    ctl(three).switch("en")
    assert not three.dirty and not three._history.can_undo
    three.undo()  # nothing to undo
    assert three.library_code == "en"


def test_save_writes_every_library_and_only_changes_what_changed(three, workspace):
    before = disk(workspace)
    edit(three, lambda p: p.update(localisation="Lyon"))
    ctl(three).switch("en")
    edit(three, lambda p: p.update(localisation="London"))
    assert three.save()
    after = disk(workspace)

    assert after["bibliotheques/de.yaml"] == before["bibliotheques/de.yaml"]
    assert after["cvs/english-cv.yaml"] == before["cvs/english-cv.yaml"]
    assert b"Lyon" in after["bibliotheques/fr.yaml"] and b"London" in after["bibliotheques/en.yaml"]
    assert b"London" not in after["bibliotheques/fr.yaml"] and b"Lyon" not in after["bibliotheques/en.yaml"]
    assert not three.dirty


def test_editing_a_library_never_changes_the_bytes_of_another(three, workspace):
    before = disk(workspace)
    ctl(three).switch("en")
    edit(three, lambda p: p.update(localisation="London", methode="Careful."))
    three.save()
    after = disk(workspace)
    for name in before:
        if name not in ("bibliotheques/en.yaml",):
            assert after[name] == before[name], name


def test_the_cvs_of_a_language_follow_only_their_own_library(three):
    fr_cvs = copy.deepcopy(three.cvs)
    ctl(three).switch("en")
    edit(three, lambda p: p.update(experiences=[]))
    three._follow_profile()
    assert three.cvs["english-cv"]["experiences"] == []
    assert three.other_cvs == fr_cvs  # the French CVs were not touched
    ctl(three).switch("fr")
    assert three.cvs == fr_cvs


# ------------------------------------------------------------------------------------------ undo / redo


def test_undo_and_redo_cross_libraries(three):
    edit(three, lambda p: p.update(localisation="Lyon"))
    three._commit_history()
    ctl(three).switch("en")
    edit(three, lambda p: p.update(localisation="London"))
    three._commit_history()
    three.undo()
    assert three.library_code == "en" and three.profile["localisation"] != "London"
    three.undo()
    assert three.library_code == "fr" and not three.dirty
    three.redo()
    three.redo()
    assert three.library_code == "en" and three.profile["localisation"] == "London" and three.dirty
    ctl(three).switch("fr")
    assert three.profile["localisation"] == "Lyon"


@pytest.mark.parametrize("action", ["set_default", "rename", "archive", "duplicate", "delete", "create"])
def test_every_operation_is_one_undoable_edit(three, action):
    ctl(three)._ask_label = lambda ws, code: "Anglais"
    ctl(three)._ask_duplicate = lambda ws, code: ("it", "Italiano")
    ctl(three)._ask_create = lambda ws: NewLibrary("es", "Español", START_EMPTY, "")
    before = three._snapshot()
    steps = len(three._history._states)
    target = {"set_default": "en", "rename": "en", "archive": "en", "duplicate": "fr", "delete": "de"}
    done = getattr(ctl(three), action)(target[action]) if action != "create" else ctl(three).create()
    assert done and three.dirty and len(three._history._states) == steps + 1
    assert three._snapshot() != before
    three.undo()
    assert three._same_state(three._snapshot(), before) and not three.dirty
    three.redo()
    assert three.dirty and not three._same_state(three._snapshot(), before)


# ------------------------------------------------------------------------------------- the actions


def test_set_default_and_rename_update_every_list(three):
    assert ctl(three).set_default("en")
    assert model.default_library(three.common) == "en" and not three.selector.languages["en"].icon().isNull()
    assert labels_of(three)[0] == "en"  # the main language comes first
    ctl(three)._ask_label = lambda ws, code: "Anglais"
    assert ctl(three).rename("en")
    assert three.selector.languages["en"].text().startswith("Anglais")
    assert three._library_labels()["en"] == "Anglais"
    three.show_page(CVS)
    assert any("Anglais" in b.text() for b in three.cv_list.others_card.findChildren(QPushButton))


def test_archive_hides_the_library_and_keeps_its_cvs_and_a_notice_says_so(three):
    assert ctl(three).archive("en")
    assert labels_of(three) == ["fr", "de"]
    entries = three._other_cv_entries()
    assert [(e.name, e.label, e.archived) for e in entries] == [("English CV", "English", True)]
    three.show_page(CVS)
    texts = " ".join(label.text() for label in three.cv_list.others_card.findChildren(QLabel))
    assert "est archivée" in texts and "Bibliothèque archivée" in texts
    assert "english-cv" in three._workspace_now().cvs and "en" in three._workspace_now().libraries
    assert ctl(three).restore("en") and labels_of(three) == ["fr", "en", "de"]


def test_archiving_the_library_on_screen_shows_the_default_one(three):
    ctl(three).switch("en")
    assert ctl(three).archive("en")
    assert three.library_code == "fr" and labels_of(three) == ["fr", "de"]


def test_the_default_library_cannot_be_archived_from_the_window(three):
    assert not ctl(three).archive("fr") and three.errors and not three.dirty


def test_a_confirmation_that_is_refused_changes_nothing(three):
    three.confirmed = False
    assert not ctl(three).archive("en") and not ctl(three).delete("de") and not three.dirty
    assert three.asked and labels_of(three) == ["fr", "en", "de"]


def test_delete_is_refused_while_a_cv_uses_the_library_and_archiving_is_proposed(three):
    shown = []
    ctl(three)._refuse = lambda problem, item: shown.append((problem, item.code)) and False
    before = three._snapshot()
    assert not ctl(three).delete("en")
    assert shown and "English CV" in shown[0][0] and "archivez" in shown[0][0] and shown[0][1] == "en"
    assert not three.dirty and three._same_state(three._snapshot(), before)
    assert not ctl(three).delete("fr")  # the default one
    assert "par défaut" in shown[1][0]


def test_the_refusal_can_turn_into_an_archive(three):
    ctl(three)._refuse = lambda problem, item: True
    assert ctl(three).delete("en") and libraries.entry(three._workspace_now(), "en").archived


def test_deleting_a_library_is_real_at_the_save_and_copies_the_file_first(three, workspace):
    assert ctl(three).delete("de")
    assert (workspace / "bibliotheques" / "de.yaml").exists() and labels_of(three) == ["fr", "en"]
    three.undo()
    assert labels_of(three) == ["fr", "en", "de"] and not three.dirty
    three.redo()
    three.save()
    assert not (workspace / "bibliotheques" / "de.yaml").exists()
    backup = max((workspace / "backups").iterdir(), key=lambda p: p.name)
    assert (backup / "bibliotheques" / "de.yaml").exists()


def test_after_the_cvs_of_a_library_are_deleted_the_library_can_be_deleted(three):
    ctl(three).switch("en")
    three.confirm_cv = True
    three._confirm_delete = lambda name: True
    three.delete_cv("english-cv")
    assert not three.cvs and three.cv_list.total == 4
    ctl(three).switch("fr")
    assert ctl(three).delete("en")


def test_duplicate_makes_an_independent_copy_and_shows_it(three):
    ctl(three)._ask_duplicate = lambda ws, code: ("de-ch", "Deutsch (CH)")
    assert ctl(three).duplicate("fr")
    assert three.library_code == "de-ch" and three.profile["experiences"]
    ws = three._workspace_now()
    assert [e["id"] for e in ws.libraries["de-ch"]["experiences"]] == [
        e["id"] for e in ws.libraries["fr"]["experiences"]
    ]
    edit(three, lambda p: p["experiences"][0].update(poste="Entwickler"))
    assert three._workspace_now().libraries["fr"]["experiences"][0]["poste"] != "Entwickler"


def test_create_empty_copy_import_and_template(three, workspace, tmp_path):
    ctl(three)._ask_create = lambda ws: NewLibrary("es", "Español", START_EMPTY, "")
    assert ctl(three).create() and three.library_code == "es" and not three.profile["experiences"]
    assert three.profile["nom"] == three._workspace_now().common["nom"]  # the common data is there

    ctl(three)._ask_create = lambda ws: NewLibrary("it", "Italiano", START_COPY, "fr")
    assert ctl(three).create() and three.library_code == "it" and three.profile["experiences"]

    path = tmp_path / "modele.md"
    ctl(three)._ask_create = lambda ws: NewLibrary("pt", "Português", START_TEMPLATE, "fr")
    ctl(three)._ask_template_path = lambda code: str(path)
    assert ctl(three).create() and three.library_code == "pt"
    text = path.read_text("utf-8")
    assert "Langue cible : Português (pt). Langue source : Français (fr)." in text and "cible=pt source=fr" in text
    assert three.profile["experiences"] == []  # a template creates an empty library


def test_a_cancelled_template_creates_nothing(three):
    ctl(three)._ask_create = lambda ws: NewLibrary("pt", "Português", START_TEMPLATE, "fr")
    ctl(three)._ask_template_path = lambda code: ""
    assert not ctl(three).create() and "pt" not in three._workspace_now().libraries and not three.dirty


def test_a_bad_creation_is_refused_with_a_message(three):
    ctl(three)._ask_create = lambda ws: NewLibrary("fr", "Doublon", START_EMPTY, "")
    assert not ctl(three).create() and three.errors and not three.dirty


# ----------------------------------------------------------- import of Markdown into the NEW library


def test_import_into_a_new_library_targets_that_library_and_never_the_french_one(three):
    fr_before = copy.deepcopy(three._workspace_now().libraries["fr"])
    seen = {}

    def ask_import():
        seen["target"] = (three.library_code, three._library_labels()[three.library_code])
        dialog = ImportDialog(
            lambda: three.profile_editor.profile(strict=False),
            three.profile_editor.reserved_ids,
            None,
            three,
            None,
            target=seen["target"],
        )
        seen["label"] = dialog.target_label.text()
        dialog.paste.setPlainText("## Langues\n- English : native\n## Compétences transversales\n- Teamwork\n")
        dialog.analyse_pasted()
        assert dialog.outcome is not None
        return dialog.outcome

    three._ask_import = ask_import
    ctl(three)._ask_create = lambda ws: NewLibrary("en-gb", "English (UK)", START_IMPORT, "")
    assert ctl(three).create()

    assert seen["target"] == ("en-gb", "English (UK)") and seen["label"] == "Bibliothèque cible : English (UK) (en-gb)"
    ws = three._workspace_now()
    assert [row["nom"] for row in ws.libraries["en-gb"]["langues"]] == ["English"]
    assert ws.libraries["en-gb"]["competences_transversales"] == [
        {"id": ws.libraries["en-gb"]["competences_transversales"][0]["id"], "texte": "Teamwork"}
    ]
    assert ws.libraries["fr"] == fr_before


def test_cancelling_the_import_takes_the_new_empty_library_back(three):
    three._ask_import = lambda: None
    ctl(three)._ask_create = lambda ws: NewLibrary("en-gb", "English (UK)", START_IMPORT, "")
    assert ctl(three).create()
    assert three.library_code == "fr" and "en-gb" not in three._workspace_now().libraries and not three.dirty


def test_the_import_dialog_always_shows_its_target_and_the_menu_import_uses_the_edited_library(three):
    shown = []

    class Probe(ImportDialog):
        def exec(self):
            shown.append((self.target_label.text(), self.target_code))
            return 0

    import seav.window as window_module

    original = window_module.ImportDialog
    window_module.ImportDialog = Probe
    try:
        three.import_profile()
        ctl(three).switch("en")
        three.import_profile()
    finally:
        window_module.ImportDialog = original
    assert shown == [("Bibliothèque cible : Français (fr)", "fr"), ("Bibliothèque cible : English (en)", "en")]


def test_a_translation_template_for_another_language_warns_at_import(qt_app):
    template = profile_markdown.translation_template(model.normalise_profile({}), ("en", "English"), ("fr", "Français"))
    asked = []
    dialog = ImportDialog(lambda: model.normalise_profile({}), lambda: {}, None, None, None, target=("fr", "Français"))
    dialog.confirm_mismatch = lambda: asked.append(True) or False
    dialog.paste.setPlainText(
        template.replace("## Compétences transversales", "## Compétences transversales\n- Teamwork")
    )
    dialog.analyse_pasted()
    assert dialog.language_mismatch() and "ATTENTION" in dialog.report_box[1].toPlainText()
    assert "« en »" in dialog.mismatch_text()
    dialog.accept_import()
    assert asked == [True] and dialog.result() == 0  # refused: nothing accepted
    same = ImportDialog(lambda: model.normalise_profile({}), lambda: {}, None, None, None, target=("en", "English"))
    same.paste.setPlainText(template)
    same.analyse_pasted()
    assert not same.language_mismatch() and "ATTENTION" not in same.report_box[1].toPlainText()


# --------------------------------------------------------------------------------------- export, import


def test_export_then_import_as_new_gives_the_same_library(three, tmp_path):
    out = tmp_path / "bibliotheque-en.yaml"
    ctl(three)._ask_export_path = lambda code: str(out)
    assert ctl(three).export("en") and out.exists()
    assert ctl(three).export("en")  # a second export never overwrites the first
    assert (tmp_path / "bibliotheque-en (2).yaml").exists()
    first_bytes = out.read_bytes()

    ctl(three)._ask_library_path = lambda: str(out)
    ctl(three)._ask_library_import = lambda loaded, ws: LibraryImport(IMPORT_NEW, "en-us", "English (US)")
    assert ctl(three).import_file() and three.library_code == "en-us"
    ws = three._workspace_now()
    assert model.dumps({**ws.libraries["en-us"], "code": "en"}) == model.dumps(ws.libraries["en"])
    three.save()
    assert out.read_bytes() == first_bytes


def test_a_hostile_library_file_changes_nothing(three, tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("format_bibliotheque: 1\nx: &a [1]\ny: *a\n", encoding="utf-8")
    ctl(three)._ask_library_path = lambda: str(bad)
    before = three._snapshot()
    assert not ctl(three).import_file()
    assert three.errors and "Rien n’a été modifié" in three.errors[0][1] and not three.dirty
    assert three._same_state(three._snapshot(), before)


def test_replacing_a_library_asks_in_detail_backs_up_and_is_one_undoable_edit(three, workspace, tmp_path):
    out = tmp_path / "x.yaml"
    ws = three._workspace_now()
    smaller = copy.deepcopy(ws)
    smaller.libraries["en"]["experiences"] = smaller.libraries["en"]["experiences"][:1]
    out.write_text(libraries.file_text(smaller, "en", "1.0"), encoding="utf-8")
    original_en = model.dumps(ws.libraries["en"])
    ctl(three)._ask_library_path = lambda: str(out)
    ctl(three)._ask_library_import = lambda loaded, w: LibraryImport(IMPORT_REPLACE, "en", "")

    assert ctl(three).import_file()

    title, text, yes = three.asked[-1]
    assert title == "Remplacer cette bibliothèque ?" and "Expériences :" in text and "English CV" not in text
    assert "backups" in text and "1 CV" in text and yes == "Remplacer la bibliothèque"
    assert len(three._workspace_now().libraries["en"]["experiences"]) == 1 and three.dirty
    backup = next(p for p in (workspace / "backups").iterdir() if p.name.startswith("avant-import-de-bibliotheque-"))
    assert (backup / "bibliotheques" / "en.yaml").read_text("utf-8") == original_en
    three.undo()
    assert model.dumps(three._workspace_now().libraries["en"]) == original_en and not three.dirty


def test_replace_that_is_not_confirmed_changes_nothing_and_makes_no_backup(three, workspace, tmp_path):
    out = tmp_path / "x.yaml"
    out.write_text(libraries.file_text(three._workspace_now(), "en", "1.0"), encoding="utf-8")
    ctl(three)._ask_library_path = lambda: str(out)
    ctl(three)._ask_library_import = lambda loaded, w: LibraryImport(IMPORT_REPLACE, "en", "")
    three.confirmed = False
    assert not ctl(three).import_file() and not three.dirty
    assert not any(p.name.startswith("avant-import") for p in (workspace / "backups").iterdir())


# ------------------------------------------------------------------------------------------ Mes CV


def test_mes_cv_shows_the_language_of_each_cv_and_lists_the_other_languages(three):
    three.show_page(CVS)
    rows = three.cv_list.tiles
    tags = [
        label.accessibleName() for label in three.cv_list.findChildren(QLabel) if label.property("scope") == "language"
    ]
    assert tags.count("Langue : Français") == len(rows) == 4
    assert three.cv_list.others_card.isVisible() or not three.cv_list.others_card.isHidden()
    assert [(e.name, e.label, e.archived) for e in three._other_cv_entries()] == [("English CV", "English", False)]
    ctl(three).switch("en")
    assert list(three.cv_list.tiles) == ["english-cv"] and len(three._other_cv_entries()) == 4
    assert any(label.accessibleName() == "Langue : English" for label in three.cv_list.findChildren(QLabel))
    ctl(three).switch("de")
    assert (
        three.cv_list.tiles == {} and three.cv_list.count.text() == "Aucun CV en Deutsch · 4 en Français · 1 en English"
    )


def test_a_new_cv_belongs_to_the_edited_library(three):
    ctl(three).switch("en")
    three._ask_new_cv = lambda: NewCv("Second CV", "en", "blank", "", "moderne", 2)
    three.new_cv()
    assert three.cvs[cv_manager.new_id("Second CV", ())]["langue"] == "en"
    assert all(cv["langue"] == "fr" for cv in three.other_cvs.values())


def test_an_empty_library_can_start_with_a_first_cv_and_the_other_languages_stay_previewable(three):
    ctl(three).switch("de")
    assert not three.cvs and three.version_combo.count() == len(three.other_cvs) > 0  # the CVs of fr and en
    three.open_in_browser = lambda html: three.opened.append(html)
    three.preview_in_browser()
    assert three.opened and "navigateur" in three.status.text()
    three._ask_new_cv = lambda: NewCv("Mon CV allemand", "de", "blank", "", "moderne", 2)
    three.new_cv()
    assert [cv["langue"] for cv in three.cvs.values()] == ["de"]


def test_without_any_cv_nothing_can_be_previewed(three):
    three.cvs, three.other_cvs = {}, {}
    three._cvs_changed()
    three.preview_in_browser()
    assert "Aucun CV" in three.status.text() and three.version_combo.count() == 0


# --------------------------------------------------------------------------------------- the draft


def test_the_draft_holds_every_library_and_is_offered_after_a_crash(three, workspace):
    ctl(three)._ask_label = lambda ws, code: "Anglais"
    ctl(three).rename("en")
    ctl(three).switch("en")
    edit(three, lambda p: p.update(localisation="London"))
    three._edit_stamp += 1
    assert three.autosave_now()
    draft = recovery.read_draft(workspace)
    assert set(draft.workspace.libraries) == {"fr", "en", "de"} and draft.code == "en"
    assert draft.workspace.libraries["en"]["localisation"] == "London"
    assert libraries.entry(draft.workspace, "en").label == "Anglais"
    three.dirty = False

    second = MainWindow()
    second._ask_recovery = lambda draft: "restore"
    second._box = three._box
    try:
        assert second.offer_recovery()
        assert second.library_code == "en" and second.profile["localisation"] == "London" and second.dirty
        assert second._library_labels()["en"] == "Anglais"
        assert {"fr", "en", "de"} == set(second._workspace_now().libraries)
        assert "english-cv" in second.cvs
    finally:
        second.dirty = False
        second.close()


def test_the_data_package_export_covers_unsaved_state_after_a_save(three, workspace, tmp_path):
    ctl(three).archive("de")
    three.save()
    target = three.export_data()
    assert target is not None and target.exists()
    import zipfile

    assert {"bibliotheques/fr.yaml", "bibliotheques/en.yaml", "bibliotheques/de.yaml"} <= set(
        zipfile.ZipFile(target).namelist()
    )


# ------------------------------------------------------------------------------------ walk and no network


def test_the_window_walks_every_space_on_each_library_without_network(three, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network access")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    for code in ("fr", "en", "de"):
        ctl(three).switch(code)
        for space in (HOME, PROFILE, CVS, APPEARANCE, EXPORTS, PREVIEW):
            three.goto(space)
            QApplication.processEvents()
        for section, _ in three.profile_editor.section_titles():
            three.profile_editor.show_section(section)
        assert not three.errors


def test_the_management_dialog_lists_three_libraries_with_an_archived_section(three):
    ctl(three).archive("de")
    dialog = LibrariesDialog(ctl(three).entries, lambda: three.library_code, three)
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    assert "Archivées" in texts and "Archivée" in texts and "Par défaut" in texts and "1 CV" in texts
    assert ("restore", "de") in dialog.buttons and ("archive", "de") not in dialog.buttons
    assert ("delete", "fr") in dialog.buttons and ("default", "fr") not in dialog.buttons
    assert ("edit", "de") not in dialog.buttons and ("edit", "en") in dialog.buttons
    fired = []
    dialog.action_requested.connect(lambda action, code: fired.append((action, code)))
    dialog.buttons[("rename", "en")].click()
    dialog.buttons[("restore", "de")].click()
    assert fired == [("rename", "en"), ("restore", "de")]
    for button in dialog.buttons.values():
        assert button.accessibleName() and button.focusPolicy()


def test_the_creation_dialog_validates_and_returns_the_choice(three):
    dialog = NewLibraryDialog(libraries.entries(three._workspace_now()), three)
    assert dialog.accept_button.isEnabled() and dialog.code() in ("de", "es")
    assert "fr" not in [dialog.language.itemData(i) for i in range(dialog.language.count())]
    other = dialog.language.findData("")
    dialog.language.setCurrentIndex(other)
    dialog.label_edit.setText("Brasil")
    dialog.code_edit.setText("pt-br")
    assert dialog.code() == "pt-br" and dialog.accept_button.isEnabled()
    dialog.code_edit.setText("CON")
    assert not dialog.accept_button.isEnabled() and dialog.problem.text()
    dialog.code_edit.setText("fr")
    assert not dialog.accept_button.isEnabled()
    dialog.code_edit.setText("pt-br")
    dialog.radios[START_COPY].setChecked(True)
    request = dialog.request()
    assert request == NewLibrary("pt-br", "Brasil", START_COPY, "fr") and dialog.source.isEnabled()
    dialog.radios[START_EMPTY].setChecked(True)
    assert dialog.request().source == "" and not dialog.source.isEnabled()
    assert len(dialog.radios) == 4


def test_the_other_dialogs_check_their_fields(three):
    ws = three._workspace_now()
    items = libraries.entries(ws)
    duplicate = DuplicateDialog(items[0], items, "xx", three)
    duplicate.code_edit.setText("en")
    assert not duplicate.accept_button.isEnabled()
    duplicate.code_edit.setText("sv")
    assert duplicate.accept_button.isEnabled() and (duplicate.code(), duplicate.label()) == ("sv", "Français (copie)")
    rename = LabelDialog(items[1], ["Français", "Deutsch"], three)
    rename.label_edit.setText("Deutsch")
    assert not rename.accept_button.isEnabled()
    rename.label_edit.setText("Anglais")
    assert rename.accept_button.isEnabled() and rename.label() == "Anglais"


def test_the_import_dialog_shows_what_replacing_means(three):
    ws = three._workspace_now()
    loaded = libraries.parse_file(libraries.file_text(ws, "en", "1.0").encode())
    dialog = LibraryImportDialog(loaded, ws, three)
    assert dialog.mode() == IMPORT_NEW and dialog.code_edit.text() == "en-v2" and dialog.accept_button.isEnabled()
    dialog.code_edit.setText("fr")
    assert not dialog.accept_button.isEnabled()
    dialog.replace_radio.setChecked(True)
    details = dialog.details.toPlainText()
    assert "REMPLACÉE" in details and "Expériences :" in details and "English CV" in details
    assert dialog.choice() == LibraryImport(IMPORT_REPLACE, "en", "")


def test_the_dialogs_fit_a_900_by_600_window(three):
    ws = three._workspace_now()
    items = libraries.entries(ws)
    for dialog in (
        LibrariesDialog(ctl(three).entries, lambda: "fr", three),
        NewLibraryDialog(items, three),
        DuplicateDialog(items[0], items, "xx", three),
        LabelDialog(items[0], [], three),
        LibraryImportDialog(libraries.parse_file(libraries.file_text(ws, "en", "1.0").encode()), ws, three),
    ):
        hint = dialog.minimumSizeHint()
        assert hint.width() <= 780 and hint.height() <= 580, type(dialog).__name__
        assert dialog.minimumWidth() <= 900 and dialog.minimumHeight() <= 600
    hint = three.selector.minimumSizeHint()  # (sizeHint of a flow layout depends on its last width)
    assert hint.width() <= 620 and hint.height() <= 160
    #  # (offscreen has no real font: wider than on screen)
    assert three.minimumWidth() == 900 and three.selector.layout().heightForWidth(300) <= 260  # it wraps, never clips


def test_the_file_menu_has_the_libraries_entry(three):
    assert "Bibliothèques (langues)…" in [action.text() for action in three.menu_actions]


def test_the_state_of_the_workspace_round_trips_through_the_snapshot(three):
    ctl(three)._ask_duplicate = lambda ws, code: ("sv", "Svenska")
    ctl(three).duplicate("fr")
    snapshot = three._snapshot()
    ctl(three).switch("fr")
    three._restore(snapshot)
    assert three.library_code == "sv" and set(three._workspace_now().libraries) == {"fr", "en", "de", "sv"}


def test_the_selector_is_in_the_tab_order_before_the_profile_sections(three):
    three._fix_tab_order()
    chain = [three.profile_ai_button, *three.selector.focus_order()]
    for first, second in zip(chain, chain[1:], strict=False):
        assert first.nextInFocusChain() is second
    assert three.selector.manage_button.nextInFocusChain() in three.profile_editor.findChildren(QPushButton)
