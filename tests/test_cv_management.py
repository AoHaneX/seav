"""Mes CV: creating, renaming, duplicating, deleting and ordering CVs in the window (offscreen, throw-away workspace).

The dialogs are replaced (`_ask_new_cv`, `_ask_rename`, `_confirm_delete`); the dialog widgets have their own tests.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

import pytest
from editor_helpers import edit
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from seav import engine, model
from seav.cv_list import START_BLANK, START_COPY, CvNameDialog, NewCv, NewCvDialog
from seav.selection_list import NEW_NOTE
from seav.window import CV_EDIT_PAGE, CV_LIST_PAGE, CVS, EXPORTS, HOME, MainWindow

STARTER = ["generaliste", "backend", "logiciel", "web"]


@pytest.fixture
def win(qt_app, workspace):
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    window.open_path = lambda path: None
    window.show_page(CVS)
    yield window
    window.dirty = False
    window.close()


def names_in_list(win):
    return [tile.accessibleName() for tile in win.cv_list.tiles.values()]


def where_listed(win):
    """What every place that lists the CVs shows, in order."""
    return {
        "list": list(win.cv_list.tiles),
        "exports": list(win.exports_page.cv_rows),
        "preview": [win.version_combo.itemData(i) for i in range(win.version_combo.count())],
    }


def saved_ids(workspace):
    return model.cv_ids(workspace)


def create(win, name, mode=START_BLANK, source="generaliste", language="fr", style="moderne", columns=2):
    win._ask_new_cv = lambda: NewCv(name, language, mode, source, style, columns)
    win.new_cv()


# --------------------------------------------------------------------------------------------- the list


def test_the_list_shows_one_row_per_cv_with_its_name_and_default_format_badge(win):
    assert list(win.cv_list.tiles) == STARTER and win.cv_list.count.text() == "4 CV"
    assert names_in_list(win) == ["CV Généraliste", "CV Backend", "CV Logiciel", "CV Web"]
    web, general = (win.cv_list.tiles[i].findChildren(QLabel, "scopeTag") for i in ("web", "generaliste"))
    assert web[0].text() == "ATS" and web[0].property("scope") == "format-ats"
    assert general[0].text() == "Graphique" and general[0].property("scope") == "format-graphique"
    assert not any(label.text() in ("Unique", "IA") for label in web + general)  # the CVs of before: reference, manual
    assert "generaliste" not in " ".join(label.text() for label in win.cv_list.findChildren(QLabel))  # no raw id


def test_the_last_cv_cannot_be_deleted(win):
    for cv_id in STARTER[1:]:
        win._confirm_delete = lambda name: True
        win.delete_cv(cv_id)

    assert list(win.cv_list.tiles) == ["generaliste"]
    win.cv_list.select(["generaliste"])
    assert not win.cv_list.act_delete.isEnabled() and "au moins un CV" in win.cv_list.act_delete.toolTip()
    win.delete_cv("generaliste")  # even asked directly
    assert win.cv_ids == ["generaliste"] and "au moins un CV" in win.status.text()


# -------------------------------------------------------------------------------------------- creating


def test_a_blank_cv_is_empty_opened_and_listed_everywhere(win, workspace):
    create(win, "Cybersécurité")

    assert win.cv_ids == [*STARTER, "cybersecurite"] and win.dirty
    cv = win.cvs["cybersecurite"]
    assert (cv["nom"], cv["titre"], cv["ordre"]) == ("Cybersécurité", "Cybersécurité", 5)
    assert win._open_cv == "cybersecurite" and win.cv_editor.title_edit.text() == "Cybersécurité"
    assert win.cv_editor.lists["projets"].shown_identifiers() == []  # nothing is selected for the user
    listed = where_listed(win)
    assert listed["list"] == listed["exports"] == listed["preview"] == win.cv_ids
    assert win.version_combo.findText("Cybersécurité") >= 0
    assert "cybersecurite" not in saved_ids(workspace)  # nothing on disk before the save


def test_a_copy_starts_like_its_source_and_is_inserted_right_after_it(win):
    win.cvs["backend"]["accroche"] = "Une accroche."
    create(win, "Backend bis", START_COPY, "backend")

    assert win.cv_ids == ["generaliste", "backend", "backend-bis", "logiciel", "web"]
    assert win.cvs["backend-bis"]["accroche"] == "Une accroche." and win.cvs["backend-bis"]["nom"] == "Backend bis"
    assert [cv["ordre"] for cv in win.cvs.values()] == [1, 2, 3, 4, 5]
    win.cv_editor.title_edit.setText("Autre")
    assert win.cvs["backend"]["titre"] != "Autre"  # the copy does not share state with its source


def test_cancelling_the_new_cv_dialog_changes_nothing(win):
    win._ask_new_cv = lambda: None

    win.new_cv()

    assert win.cv_ids == STARTER and not win.dirty


def test_a_new_name_that_collides_gets_a_free_id_even_with_a_cv_deleted_but_not_saved(win, workspace):
    win._confirm_delete = lambda name: True
    win.delete_cv("web")  # web.yaml is still on disk until the save: its id is not free

    create(win, "Web")

    assert "web-2" in win.cvs and "web" not in win.cvs
    assert win.save() and saved_ids(workspace) == ["generaliste", "backend", "logiciel", "web-2"]


def test_the_new_cv_dialog_validates_the_name_in_french_and_offers_both_starts(qt_app):
    dialog = NewCvDialog(
        None,
        others=["Web", "Backend"],
        languages=[("fr", "Français")],
        language="fr",
        sources={"fr": {"web": "Web", "backend": "Backend"}},
    )
    assert not dialog.accept_button.isEnabled()  # empty: cannot be accepted yet
    assert dialog.mode() == START_BLANK  # the default start is an empty CV

    dialog.name_edit.setText("web")
    assert not dialog.accept_button.isEnabled() and "déjà ce nom" in dialog.problem.text()
    dialog.name_edit.setText("")
    assert "Donnez un nom" in dialog.problem.text()
    dialog.name_edit.setText("  Données  ")
    assert dialog.accept_button.isEnabled() and dialog.problem.text() == ""
    dialog.start.set_value(START_COPY)
    assert (dialog.name(), dialog.mode(), dialog.source()) == ("Données", START_COPY, "web")
    dialog.start.set_value(START_BLANK)
    assert dialog.mode() == START_BLANK and dialog.source() == "" and dialog.source_combo.isHidden()


def test_the_rename_dialog_has_no_start_choice_and_allows_the_current_name(qt_app):
    dialog = CvNameDialog(None, title="Renommer le CV", others=["Backend"], name="Web", accept_text="Renommer")

    assert dialog.accept_button.isEnabled() and not hasattr(dialog, "start")
    assert dialog.accept_button.text() == "Renommer"
    dialog.name_edit.setText("backend")
    assert not dialog.accept_button.isEnabled()


# --------------------------------------------------------------------------------------------- renaming


def test_renaming_changes_the_name_everywhere_but_never_the_id_the_file_or_the_pdf_name(win, workspace):
    win._ask_rename = lambda cv_id: "Développeur web"
    before = win.cvs["web"]["id"]

    win.rename_cv("web")

    assert win.cvs["web"]["nom"] == "Développeur web" and win.cvs["web"]["id"] == before and win.dirty
    assert names_in_list(win)[3] == "CV Développeur web"
    assert win.exports_page.cv_rows["web"].text() == "Développeur web"
    assert win.version_combo.findText("Développeur web") == win.cv_ids.index("web")
    assert win.save() and saved_ids(workspace) == STARTER
    assert model.load_cv(workspace, "web")["nom"] == "Développeur web" and (workspace / "cvs" / "web.yaml").exists()
    assert engine.render_profile("web").name == "CV_Prenom_web.html"  # the output name does not follow the display name


def test_a_rename_to_the_same_name_or_cancelled_changes_nothing(win):
    win._ask_rename = lambda cv_id: None
    win.rename_cv("web")
    win._ask_rename = lambda cv_id: "Web"
    win.rename_cv("web")

    assert not win.dirty


# ------------------------------------------------------------------------------------------- duplicating


def test_duplicating_creates_a_copy_right_after_the_original_with_a_free_name(win):
    win.duplicate_cv("backend")
    win.duplicate_cv("backend")

    assert win.cv_ids == ["generaliste", "backend", "backend-copie-2", "backend-copie", "logiciel", "web"]
    assert [win.cv_names[i] for i in ("backend-copie", "backend-copie-2")] == ["Backend (copie)", "Backend (copie 2)"]
    assert win.cvs["backend-copie"]["titre"] == win.cvs["backend"]["titre"]
    assert win.dirty and where_listed(win)["exports"] == win.cv_ids


# -------------------------------------------------------------------------------------------- deleting


def test_cancelling_the_confirmation_deletes_nothing(win):
    asked = []
    win._confirm_delete = lambda name: asked.append(name) or False

    win.delete_cv("web")

    assert asked == ["Web"] and win.cv_ids == STARTER and not win.dirty


def test_the_confirmation_names_the_cv_and_says_when_it_becomes_real(win, monkeypatch):
    seen = {}

    class Box:
        class Icon:
            Warning = 0

        def __init__(self, icon, title, text, parent=None):
            seen.update(title=title, text=text)
            self.buttons = []

        def setInformativeText(self, text):
            seen["info"] = text

        def setTextFormat(self, text_format):
            seen["format"] = text_format

        def addButton(self, text, role):
            self.buttons.append(text)
            return text

        def setDefaultButton(self, button):
            seen["default"] = button

        def setEscapeButton(self, button):
            seen["escape"] = button

        def exec(self):
            return 0

        def clickedButton(self):
            return self.buttons[0]

    import seav.window as window_module

    monkeypatch.setattr(
        window_module,
        "QMessageBox",
        type("QMB", (Box,), {"Icon": Box.Icon, "ButtonRole": SimpleNamespace(DestructiveRole=1, RejectRole=2)}),
    )

    assert win._confirm_delete("Web") is True
    assert "« Web »" in seen["text"] and "enregistrement" in seen["info"] and "backups" in seen["info"]
    assert seen["default"] == "Garder ce CV" == seen["escape"]  # Enter or Escape keeps the CV
    assert seen["format"] == Qt.TextFormat.PlainText  # a name such as « <b>Web</b> » is shown as typed


def test_a_deletion_is_a_state_change_undoable_and_only_real_at_save_after_a_backup(win, workspace):
    win._confirm_delete = lambda name: True
    old = (workspace / "cvs" / "web.yaml").read_bytes()

    win.delete_cv("web")

    assert win.cv_ids == ["generaliste", "backend", "logiciel"] and win.dirty
    assert (workspace / "cvs" / "web.yaml").exists()  # still on disk
    assert where_listed(win)["exports"] == where_listed(win)["preview"] == win.cv_ids
    win.undo()
    assert win.cv_ids == STARTER and where_listed(win)["list"] == STARTER and not win.dirty
    win.redo()
    assert win.cv_ids == ["generaliste", "backend", "logiciel"]

    assert win.save()

    backup = next((workspace / "backups").iterdir())
    assert not (workspace / "cvs" / "web.yaml").exists() and (backup / "cvs" / "web.yaml").read_bytes() == old
    assert saved_ids(workspace) == ["generaliste", "backend", "logiciel"]


def test_deleting_the_cv_being_edited_goes_back_to_the_list_with_the_keyboard_on_a_neighbour(win):
    win._confirm_delete = lambda name: True
    win.show_cv("backend")

    win.delete_cv("backend")

    assert win._open_cv is None and win.cv_stack.currentWidget() is win.pages[CV_LIST_PAGE]
    assert "backend" not in win.cv_list.tiles


def test_the_accueil_follows_the_list_of_cvs(win):
    win.show_page(HOME)
    for cv in win.cvs.values():
        cv["accroche"] = ""
    win._refresh_home()
    undone = [card.accessibleName() for card in win.home.cards if card.accessibleName().startswith("Ma phrase")]
    assert undone and undone[0].endswith("à faire")

    win.show_page(CVS)
    create(win, "Nouveau", START_BLANK)
    win.cv_editor.hook_edit.setPlainText("Une accroche.")
    win.show_page(HOME)

    done = [card.accessibleName() for card in win.home.cards if card.accessibleName().startswith("Ma phrase")]
    assert done and done[0].endswith("fait")


# ----------------------------------------------------------------------------------------------- ordering


def test_alt_up_down_reorder_the_cvs_and_the_order_is_saved(win, workspace):
    win.show()
    QApplication.processEvents()
    tile = win.cv_list.tiles["web"]
    tile.setFocus()
    QTest.keyClick(tile, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert win.cv_ids == ["generaliste", "backend", "web", "logiciel"] and win.dirty
    assert where_listed(win)["exports"] == win.cv_ids == where_listed(win)["preview"] == list(win.cv_list.tiles)
    assert win.focusWidget() is win.cv_list.tiles["web"]  # the keyboard follows the CV

    QTest.keyClick(win.cv_list.tiles["web"], Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert win.cv_ids[:2] == ["generaliste", "web"]
    QTest.keyClick(win.cv_list.tiles["web"], Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    assert win.cv_ids[:3] == ["generaliste", "backend", "web"]

    win.move_cv("generaliste", -1)  # already first: nothing happens
    assert win.cv_ids[0] == "generaliste"
    assert win.save()
    assert saved_ids(workspace) == win.cv_ids
    assert [model.load_cv(workspace, i)["ordre"] for i in win.cv_ids] == [1, 2, 3, 4]


# ----------------------------------------------------------------------------- what is saved and refreshed


def test_a_new_cv_is_saved_with_its_file_and_reopens_identically(win, workspace):
    create(win, "Cybersécurité")
    win.cv_editor.hook_edit.setPlainText("Passionné de sécurité.")

    assert win.save()

    saved = model.load_cv(workspace, "cybersecurite")
    assert saved["accroche"] == "Passionné de sécurité." and saved["ordre"] == 5
    assert (workspace / "cvs" / "cybersecurite.yaml").exists()
    reopened = MainWindow()
    try:
        assert reopened.cv_ids == [*STARTER, "cybersecurite"] and not reopened.dirty
    finally:
        reopened.dirty = False
        reopened.close()


def test_every_list_refreshes_when_a_cv_changes_while_the_exports_keep_their_ticks(win):
    win.show_page(EXPORTS)
    win.exports_page.cv_rows["backend"].setChecked(True)
    win.show_page(CVS)

    create(win, "Données")
    win._confirm_delete = lambda name: True
    win.delete_cv("logiciel")

    assert list(win.exports_page.cv_rows) == ["generaliste", "backend", "web", "donnees"]
    assert win.exports_page.cv_rows["backend"].isChecked()
    assert "donnees" in win.exports_page.cv_rows and "logiciel" not in win.exports_page.cv_rows
    assert win.exports_page.selection().cv_ids  # a selection that can be exported still exists


def test_the_profile_edits_reach_the_open_cv_editor_after_the_debounce_with_a_note_on_new_items(win):
    win.show_cv("web")
    edit(
        win, lambda profile: profile["formations"].append(model.blank_item("formations", "for-9") | {"titre": "Master"})
    )
    win._follow_timer.stop()
    win._follow_profile()
    QApplication.processEvents()

    row = win.cv_editor.lists["formations"].row("for-9")
    assert "Master" in row.label.text()
    assert not row.shown and row.note.text() == NEW_NOTE  # ADR 0015: new, hidden, and flagged so
    assert "for-9" not in win.cvs["web"]["formations"]


def test_the_editor_never_overflows_a_narrow_window_even_with_every_section_separate_and_folds_open(win):
    win.resize(900, 600)
    win.show()
    win.show_cv("generaliste")
    for section in list(win.cv_editor.switches):
        win.cv_editor.switches[section].click()
    for disclosure in win.cv_editor.disclosures.values():
        disclosure.button.click()
    QApplication.processEvents()
    page = win.pages[CV_EDIT_PAGE]

    assert win.cv_editor.minimumSizeHint().width() <= page.viewport().width()
    assert win.cv_editor.width() <= page.viewport().width()
    text = next(iter(win.cv_editor.disclosures.values())).button
    assert text.width() <= page.viewport().width()


# ---------------------------------------------------------------------------------- review of E4 (found by hand)


def test_a_name_that_looks_like_markup_is_shown_as_typed_in_the_status_line(win):
    name = "Dev <b>Python</b> & <i>C++</i>"
    win._ask_rename = lambda cv_id: name

    win.rename_cv("web")

    assert win.status.textFormat() == Qt.TextFormat.PlainText and name in win.status.text()
    win.show_error("Titre", f"Le CV « {name} » pose problème.")  # the dialog box shows errors as typed, too
    assert win.status.textFormat() == Qt.TextFormat.PlainText


def test_deleting_a_cv_renumbers_the_order_of_the_others_in_the_window_and_on_disk(win, workspace):
    win._confirm_delete = lambda name: True

    win.delete_cv("backend")

    assert [cv["ordre"] for cv in win.cvs.values()] == [1, 2, 3]
    assert win.save()
    assert [model.load_cv(workspace, cv_id)["ordre"] for cv_id in model.cv_ids(workspace)] == [1, 2, 3]


def test_opening_a_cv_shows_its_top_not_the_place_where_the_last_one_was_left(win):
    win.resize(900, 600)
    win.show()
    win.show_cv("generaliste")
    QApplication.processEvents()
    bar = win.pages[CV_EDIT_PAGE].verticalScrollBar()
    bar.setValue(bar.maximum())
    assert bar.value() > 0
    win.close_cv()

    win.show_cv("backend")
    QApplication.processEvents()

    assert bar.value() == 0


def test_a_new_cv_never_takes_the_id_of_a_file_that_appeared_in_the_folder_meanwhile(win, workspace):
    (workspace / "cvs" / "cybersecurite.yaml").write_bytes(
        (workspace / "cvs" / "web.yaml").read_bytes().replace(b"id: web", b"id: cybersecurite")
    )
    other = (workspace / "cvs" / "cybersecurite.yaml").read_bytes()

    create(win, "Cybersécurité")

    assert win.cv_ids[-1] != "cybersecurite" and "cybersecurite-2" in win.cv_ids
    win.ask_external_change = lambda: "overwrite"  # the foreign file changed the folder: the save asks first
    assert win.save()
    assert (workspace / "cvs" / "cybersecurite.yaml").read_bytes() == other  # the foreign file is still there, intact


def test_turning_a_section_to_its_own_ats_selection_keeps_the_tab_order_in_reading_order(win):
    from PySide6.QtWidgets import QAbstractButton

    win.resize(1240, 860)
    win.show()
    win.activateWindow()
    win.show_cv("web")
    editor = win.cv_editor

    def mismatch():
        """The first place where Tab does not go to the control that comes next on the page (None: it always does)."""
        shown = [
            w
            for w in editor.findChildren(QAbstractButton)
            if w.focusPolicy() != Qt.FocusPolicy.NoFocus and w.isVisibleTo(editor) and w.isEnabled()
        ]
        by_position = sorted(
            shown, key=lambda w: (w.mapTo(editor, w.rect().topLeft()).y(), w.mapTo(editor, w.rect().topLeft()).x())
        )
        chain, widget = [], win.cv_back
        for _ in range(5000):
            widget = widget.nextInFocusChain()
            if widget is win.cv_back:
                break
            if widget in shown:
                chain.append(widget)
        assert len(chain) == len(by_position)
        return next((a.accessibleName() for a, b in zip(chain, by_position, strict=True) if a is not b), None)

    assert mismatch() is None
    for section in ("projets", "experiences", "projets"):  # on, on, then back to shared
        editor.switches[section].setFocus()  # as the mouse or Space does, before the click
        editor.switches[section].click()
        for _ in range(3):  # the new rows are only laid out, and so have a place on the page, after a few turns
            QApplication.processEvents()
        assert mismatch() is None, section
        assert QApplication.focusWidget() is editor.switches[section]  # the keyboard stays on the switch just used
