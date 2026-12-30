"""Mes CV as a library of CVs: selection, group actions, views, filters, sorts, drag and drop (offscreen).

The dialogs are replaced (`_confirm_delete_many`, `_ask_rename`); the thumbnails are never drawn here (the grid is shown
with a blank sheet: `tests/test_thumbnails.py` draws real ones).
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QMimeData, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from seav import cv_library, cv_manager, engine, recovery
from seav.cv_list import START_BLANK, NewCv
from seav.cv_tiles import MIME, CardTile, RowTile
from seav.window import CVS, EXPORTS, PREVIEW, MainWindow

STARTER = ["generaliste", "backend", "logiciel", "web"]
NONE, CTRL, SHIFT = (
    Qt.KeyboardModifier.NoModifier,
    Qt.KeyboardModifier.ControlModifier,
    Qt.KeyboardModifier.ShiftModifier,
)


@pytest.fixture
def win(qt_app, workspace):
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    window.thumbnails.want = lambda ids: None  # no web page is started by these tests
    window.resize(1100, 800)
    window.show()
    window.show_page(CVS)
    QApplication.processEvents()
    yield window
    window.dirty = False
    window.close()


def click(page, cv_id, modifiers=NONE):
    tile = page.tiles[cv_id]
    QTest.mouseClick(tile, Qt.MouseButton.LeftButton, modifiers, tile.rect().center())


def tags_of(tile):
    return [label.text() for label in tile.findChildren(QLabel, "scopeTag")]


def new_cv(win, name, kind=None):
    win._ask_new_cv = lambda: NewCv(name, "fr", START_BLANK, "", "moderne", 2)
    win.new_cv()
    win.close_cv()
    if kind:
        win.set_cvs_type([win.cv_ids[-1]], kind)


# ------------------------------------------------------------------------------------------------ selection


def test_a_click_selects_one_cv_ctrl_adds_or_removes_and_shift_takes_the_range(win):
    page = win.cv_list
    assert page.selection() == [] and not page.bar.isHidden() and not page.act_open.isEnabled()  # there from the start
    click(page, "backend")
    assert page.selection() == ["backend"] and page.act_open.isEnabled()
    assert (
        page.tiles["backend"].property("selected") is True and "sélectionné" in page.tiles["backend"].accessibleName()
    )
    click(page, "web", CTRL)
    assert page.selection() == ["backend", "web"] and page.selection_label.text() == "2 CV sélectionnés"
    click(page, "backend", CTRL)
    assert page.selection() == ["web"]
    click(page, "generaliste")
    click(page, "logiciel", SHIFT)
    assert page.selection() == ["generaliste", "backend", "logiciel"]
    click(page, "web", SHIFT | CTRL)
    assert page.selection() == STARTER
    click(page, "backend")  # a plain click on a CV of the group selects that one only
    assert page.selection() == ["backend"]
    QTest.keyClick(page.tiles["backend"], Qt.Key.Key_Escape)
    assert page.selection() == [] and not page.act_open.isEnabled() and not page.clear_button.isEnabled()


@pytest.mark.parametrize("view", [cv_library.VIEW_LIST, cv_library.VIEW_GRID])
def test_the_first_click_does_not_move_the_rows_so_a_double_click_lands_on_the_cv_under_the_cursor(win, view):
    page = win.cv_list
    page.restore_view(view, page.sort)
    QApplication.processEvents()
    before = {cv_id: tile.mapTo(page, QPoint(0, 0)) for cv_id, tile in page.tiles.items()}
    click(page, "logiciel")
    QApplication.processEvents()
    assert {cv_id: tile.mapTo(page, QPoint(0, 0)) for cv_id, tile in page.tiles.items()} == before


def test_a_double_click_opens_the_editor_and_enter_does_too(win):
    QTest.mouseDClick(win.cv_list.tiles["logiciel"], Qt.MouseButton.LeftButton, NONE, QPoint(20, 20))
    assert win._open_cv == "logiciel" and win.cv_stack.currentWidget() is win.cv_edit_page
    win.close_cv()
    tile = win.cv_list.tiles["web"]
    tile.setFocus()
    QTest.keyClick(tile, Qt.Key.Key_Return)
    assert win._open_cv == "web"


def test_the_arrows_move_the_selection_and_shift_arrows_extend_it(win):
    page = win.cv_list
    click(page, "generaliste")
    QTest.keyClick(page.tiles["generaliste"], Qt.Key.Key_Down)
    assert page.selection() == ["backend"] and win.focusWidget() is page.tiles["backend"]
    QTest.keyClick(page.tiles["backend"], Qt.Key.Key_Down, SHIFT)
    assert page.selection() == ["backend", "logiciel"]
    QTest.keyClick(page.tiles["logiciel"], Qt.Key.Key_End)
    assert page.selection() == ["web"]
    QTest.keyClick(page.tiles["web"], Qt.Key.Key_A, CTRL)
    assert page.selection() == STARTER
    assert [w for w in page.focus_widgets() if w in page.tiles.values()] == [page.tiles[page._current]]  # one Tab stop


def test_the_bar_offers_what_the_selection_allows(win):
    page = win.cv_list
    click(page, "web")
    single = (page.act_open, page.act_rename, page.act_preview, page.act_duplicate, page.act_export, page.act_delete)
    assert all(action.isEnabled() for action in single)
    click(page, "backend", CTRL)
    assert not any(a.isEnabled() for a in (page.act_open, page.act_rename, page.act_preview))
    assert all(a.isEnabled() for a in (page.act_duplicate, page.act_export, page.act_delete, page.type_button))
    for button in page.bar_buttons:
        assert button.accessibleName()


# ------------------------------------------------------------------------------------------------ group actions


def test_several_cvs_are_deleted_after_one_confirmation_that_lists_them_and_undo_brings_them_back(win, workspace):
    asked = []
    win._confirm_delete_many = lambda names, references: asked.append((names, references)) or True
    new_cv(win, "Offre Acme", "unique")
    new_cv(win, "Offre Beta", "unique")
    page = win.cv_list
    click(page, "offre-acme")
    click(page, "offre-beta", CTRL)
    page.act_delete.trigger()
    assert asked == [(["Offre Acme", "Offre Beta"], [])]  # only unique CVs: nothing to warn about
    assert win.cv_ids == STARTER and win.dirty
    assert "2 CV supprimés" in win.status.text() and "Ctrl+Z" in win.status.text()
    win.undo()
    assert "offre-acme" in win.cv_ids and "offre-beta" in win.cv_ids and list(page.tiles) == win.cv_ids
    click(page, "web")
    click(page, "backend", CTRL)
    page.act_delete.trigger()
    assert asked[-1] == (["Backend", "Web"], ["Backend", "Web"])  # reference CVs are named as such
    assert "backend" not in win.cv_ids and (workspace / "cvs" / "backend.yaml").exists()  # still there until the save
    assert win.save() and not (workspace / "cvs" / "backend.yaml").exists()
    assert list((workspace / "backups").rglob("backend.yaml"))


def test_cancelling_the_group_deletion_changes_nothing_and_the_last_cvs_stay(win):
    win._confirm_delete_many = lambda names, references: False
    win._confirm_delete = lambda name: pytest.fail("a single confirmation for a single CV only")
    page = win.cv_list
    click(page, "web")
    click(page, "backend", CTRL)
    page.act_delete.trigger()
    assert win.cv_ids == STARTER and not win.dirty
    win._confirm_delete_many = lambda names, references: True
    page.select(STARTER)
    assert not page.act_delete.isEnabled()  # every CV of the workspace selected: one must stay
    QTest.keyClick(page.tiles["web"], Qt.Key.Key_Delete)
    win.delete_cvs(STARTER)  # even asked directly
    assert win.cv_ids == STARTER and "au moins un CV" in win.status.text()
    page.select(STARTER[:3])
    QTest.keyClick(page.tiles["logiciel"], Qt.Key.Key_Delete)  # the key acts on the whole selection
    assert win.cv_ids == ["web"]


def test_duplicating_a_selection_copies_each_cv_after_its_original_with_its_kind_and_selects_the_copies(win):
    win.set_cvs_type(["web"], "unique")
    win.cvs["web"]["provenance"] = "assistant"
    page = win.cv_list
    click(page, "backend")
    click(page, "web", CTRL)
    page.act_duplicate.trigger()
    assert win.cv_ids == ["generaliste", "backend", "backend-copie", "logiciel", "web", "web-copie"]
    assert page.selection() == ["backend-copie", "web-copie"]
    copy_of = win.cvs["web-copie"]
    assert cv_manager.is_unique(copy_of) and "provenance" not in copy_of and copy_of["cree"]  # born now, not an AI's
    assert win.cvs["backend-copie"]["cree"] and "type" not in win.cvs["backend-copie"]


def test_the_type_of_the_selected_cvs_changes_from_the_bar_and_shows_its_badge_and_undo_reverts(win):
    page = win.cv_list
    click(page, "backend")
    click(page, "web", CTRL)
    assert page.act_reference.isChecked() and not page.act_unique.isChecked()
    page.act_unique.trigger()
    assert all(cv_manager.is_unique(win.cvs[i]) for i in ("backend", "web")) and win.dirty
    assert "Unique" in tags_of(page.tiles["web"]) and "Unique" not in tags_of(page.tiles["logiciel"])
    assert page.selection() == ["backend", "web"] and page.act_unique.isChecked()
    assert "IA" not in tags_of(page.tiles["web"])  # the type and the provenance are two different things
    win.undo()
    assert not any(cv_manager.is_unique(cv) for cv in win.cvs.values()) and "Unique" not in tags_of(page.tiles["web"])


def test_export_and_preview_go_to_their_page_with_the_selected_cvs(win):
    page = win.cv_list
    click(page, "logiciel")
    click(page, "web", CTRL)
    page.act_export.trigger()
    assert win.stack.currentWidget() is win.spaces[EXPORTS]
    assert [i for i, box in win.exports_page.cv_rows.items() if box.isChecked()] == ["logiciel", "web"]
    win.show_page(CVS)
    shown = []
    win.preview = lambda: shown.append(win.version_combo.currentData())
    click(page, "backend")
    page.act_preview.trigger()
    assert shown == ["backend"]
    assert PREVIEW  # (the real preview is tested in test_preview.py)


def test_the_menu_of_a_cv_lists_the_actions_and_selects_the_cv_under_the_mouse(win):
    page = win.cv_list
    click(page, "web")
    menu = page._build_menu("backend")
    assert page.selection() == ["backend"]
    assert [a.text().split("\t")[0] for a in menu.actions() if not a.isSeparator()] == [
        "Modifier",
        "Renommer",
        "Dupliquer",
        "Prévisualiser",
        "Exporter",
        "Changer le type de CV",
        "Supprimer",
    ]
    assert [a.text() for a in menu.actions() if a.menu() is not None] == ["Changer le type de CV"]
    click(page, "web")
    click(page, "logiciel", CTRL)
    menu = page._build_menu("logiciel")
    assert page.selection() == ["logiciel", "web"]  # a right click inside the selection keeps the group
    assert not menu.actions()[0].isEnabled() and menu.actions()[2].isEnabled()  # Modifier: one CV; Dupliquer: any


# ------------------------------------------------------------------------------------------------ order


def test_a_dropped_group_goes_before_the_cv_under_the_line_or_at_the_end(win):
    page = win.cv_list
    row = {i: page.tiles[i].geometry() for i in STARTER}
    page._dropped(QPoint(5, row["backend"].top() + 2), ["web"])  # above the middle of Backend
    assert win.cv_ids == ["generaliste", "web", "backend", "logiciel"] and win.dirty
    QApplication.processEvents()
    click(page, "generaliste")
    click(page, "backend", CTRL)
    page._dropped(QPoint(5, page.tiles["logiciel"].geometry().bottom() + 40), ["generaliste", "backend"])
    assert win.cv_ids == ["web", "logiciel", "generaliste", "backend"] and page.selection() == [
        "generaliste",
        "backend",
    ]
    assert [cv["ordre"] for cv in win.cvs.values()] == [1, 2, 3, 4]
    QApplication.processEvents()
    before = list(win.cv_ids)
    page._dropped(QPoint(5, page.tiles["generaliste"].geometry().top() + 2), ["generaliste", "backend"])
    assert win.cv_ids == before  # dropped on itself: nothing moves


def test_dragging_is_only_accepted_when_what_is_shown_is_the_manual_order(win):
    page = win.cv_list
    mime = QMimeData()
    mime.setData(MIME, json.dumps({"page": id(page), "ids": ["web", "ghost"]}).encode())
    assert page.dragged(mime) is None  # an id the page does not know
    mime.setData(MIME, json.dumps({"page": id(page), "ids": ["web"]}).encode())
    assert page.dragged(mime) == ["web"]
    mime.setData(MIME, json.dumps({"page": 0, "ids": ["web"]}).encode())
    assert page.dragged(mime) is None  # from another window
    mime.setData(MIME, b"not json")
    assert page.dragged(mime) is None
    mime.setData(MIME, json.dumps({"page": id(page), "ids": ["web"]}).encode())
    page.search.setText("web")
    page._filters_changed()
    assert page.dragged(mime) is None
    assert "ordre" in page.reorder_hint.text().lower() or "tri" in page.reorder_hint.text().lower()
    seen = []
    page.shift_requested.connect(lambda ids, step: seen.append((ids, step)))
    click(page, "web")
    QTest.keyClick(page.tiles["web"], Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert seen == [] and win.cv_ids == STARTER  # Alt+Up does not change the general order behind a filter


def test_a_group_moves_with_alt_arrows_and_stays_selected(win):
    page = win.cv_list
    click(page, "logiciel")
    click(page, "web", CTRL)
    QTest.keyClick(page.tiles["web"], Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert win.cv_ids == ["generaliste", "logiciel", "web", "backend"] and page.selection() == ["logiciel", "web"]
    QTest.keyClick(page.tiles["web"], Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    assert win.cv_ids == STARTER[:1] + ["backend", "logiciel", "web"]


# ------------------------------------------------------------------------------------------------ filters and sorts


def test_the_search_and_the_filters_narrow_the_list_without_touching_the_order_of_the_cvs(win):
    new_cv(win, "Offre Acme", "unique")
    win.cvs["offre-acme"]["provenance"] = "assistant"
    win._cvs_changed()
    page = win.cv_list
    page.type_filter.setCurrentIndex(page.type_filter.findData("unique"))
    assert page.shown == ["offre-acme"] and page.count.text() == "1 sur 5 CV" and not page.reset_button.isHidden()
    page.origin_filter.setCurrentIndex(page.origin_filter.findData(cv_library.ORIGIN_MANUAL))
    assert page.shown == [] and "Aucun CV ne correspond" in " ".join(
        label.text() for label in page.findChildren(QLabel)
    )
    page.clear_filters()
    assert page.shown == win.cv_ids and page.reset_button.isHidden() and page.search.text() == ""
    page.layout_filter.setCurrentIndex(page.layout_filter.findData("ats"))
    assert {"backend", "logiciel", "web"} <= set(page.shown) and "generaliste" not in page.shown
    page.layout_filter.setCurrentIndex(page.layout_filter.findData("graphique"))
    assert "generaliste" in page.shown and "web" not in page.shown
    page.clear_filters()
    page.search.setText("BACKEND")
    page._search_timer.stop()
    page._filters_changed()
    assert page.shown == ["backend"]
    assert win.cv_ids[:4] == STARTER  # the order of the CVs is what it was


def test_the_quality_filter_and_sort_follow_the_checks(win):
    page = win.cv_list
    page.set_quality(
        {"generaliste": {"bloquant": 0, "a_verifier": 0, "conseil": 1}, "backend": {"bloquant": 2, "a_verifier": 1}},
        {"backend": ["Un titre manque", "Un lien est cassé"]},
    )
    states = {i: tile.mark.state for i, tile in page.tiles.items()}
    assert (
        states == {"generaliste": "ok", "backend": "bloquant", "logiciel": "ok", "web": "ok"}
        or states["backend"] == "bloquant"
    )
    assert page.tiles["backend"].mark.toolTip() == "• Un titre manque\n• Un lien est cassé"
    page.sort_box.setCurrentIndex(page.sort_box.findData(cv_library.SORT_QUALITY))
    assert page.shown[0] == "backend" and win.cv_ids == STARTER
    page.quality_filter.setCurrentIndex(page.quality_filter.findData("bloquant"))
    assert page.shown == ["backend"]


def test_sorting_by_name_or_by_date_shows_another_order_and_never_rewrites_the_manual_one(win, workspace):
    page = win.cv_list
    win.cvs["logiciel"]["accroche"] = "Modifié maintenant."  # unsaved: modified now, after every file on the disk
    page.sort_box.setCurrentIndex(page.sort_box.findData(cv_library.SORT_MODIFIED))
    assert page.shown[0] == "logiciel" and win.cv_ids == STARTER
    page.sort_box.setCurrentIndex(page.sort_box.findData(cv_library.SORT_NAME))
    assert page.shown == ["backend", "generaliste", "logiciel", "web"] and win.cv_ids == STARTER
    win.cvs["web"]["cree"] = "2030-01-01T00:00:00"
    win.cvs["generaliste"]["cree"] = "2020-01-01T00:00:00"
    page.sort_box.setCurrentIndex(page.sort_box.findData(cv_library.SORT_CREATED))
    assert page.shown[0] == "web" and page.shown[-1] == "generaliste"  # (the others have their file's date)
    assert win.cv_ids == STARTER and [cv["ordre"] for cv in win.cvs.values()] == [1, 2, 3, 4]


# ------------------------------------------------------------------------------------------------ views


def test_the_grid_shows_a_card_per_cv_and_the_choice_is_kept_for_the_next_session(win):
    page = win.cv_list
    assert page.view == "liste" and all(isinstance(t, RowTile) for t in page.tiles.values())
    assert page.view_buttons["liste"].isChecked()
    page.view_buttons["grille"].click()
    assert page.view == "grille" and all(isinstance(t, CardTile) for t in page.tiles.values())
    assert page.view_buttons["grille"].isChecked() and not page.view_buttons["liste"].isChecked()
    page.sort_box.setCurrentIndex(page.sort_box.findData(cv_library.SORT_NAME))
    assert recovery.library_view(engine.ROOT, cv_library.VIEWS, [k for k, _ in cv_library.SORTS]) == ("grille", "nom")
    assert page.tiles["web"].width() == page.tiles["backend"].width()  # the cards are all the same size
    reopened = MainWindow()
    try:
        assert (reopened.cv_list.view, reopened.cv_list.sort) == ("grille", "nom")
        assert reopened.cv_list.view_buttons["grille"].isChecked()
        assert reopened.cv_list.sort_box.currentData() == "nom"
        assert reopened.cv_ids == win.cv_ids  # the sort is a view: the order of the CVs is the manual one
    finally:
        reopened.dirty = False
        reopened.close()


def test_a_card_says_the_quality_of_its_cv_and_its_tags_and_every_control_has_a_name(win):
    win.set_cvs_type(["web"], "unique")
    win.cvs["web"]["provenance"] = "assistant"
    win._cvs_changed()
    page = win.cv_list
    page.set_view("grille")
    page.set_quality({"web": {"a_verifier": 1}}, {"web": ["Une accroche manque"]})
    card = page.tiles["web"]
    assert tags_of(card) == ["ATS", "Français", "Unique", "IA"]
    assert card.thumb.state == "a_verifier" and card.thumb.problems == "• Une accroche manque"
    assert card.accessibleName().startswith("CV Web") and "créé par une IA" in card.accessibleDescription()
    for widget in (page.search, page.sort_box, *page.view_buttons.values(), page.type_filter, page.quality_filter):
        assert widget.accessibleName()


def test_the_cvs_of_before_are_reference_and_manual_and_saving_adds_no_new_key(win, workspace):
    assert all(cv_manager.cv_type(cv) == "reference" and not cv_manager.is_assistant(cv) for cv in win.cvs.values())
    win.cvs["web"]["accroche"] = "Une phrase."
    assert win.save()
    for cv_id in STARTER:
        text = (workspace / "cvs" / f"{cv_id}.yaml").read_text(encoding="utf-8")
        assert not any(f"\n{key}:" in f"\n{text}" for key in ("type", "provenance", "cree")), cv_id


def test_a_new_cv_is_dated_and_by_hand_and_the_type_is_kept_after_the_save(win, workspace):
    new_cv(win, "Offre Acme", "unique")
    cv = win.cvs["offre-acme"]
    assert cv["cree"] and "provenance" not in cv and cv["type"] == "unique"
    assert win.save()
    reopened = MainWindow()
    try:
        assert cv_manager.is_unique(reopened.cvs["offre-acme"]) and "Unique" in tags_of(
            reopened.cv_list.tiles["offre-acme"]
        )
    finally:
        reopened.dirty = False
        reopened.close()
