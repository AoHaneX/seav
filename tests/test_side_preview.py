"""ADR 0018: the preview beside the editor of a CV and the appearance settings (offscreen)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from seav import engine, recovery
from seav.side_preview import DOCK_MIN, PAGE_MIN
from seav.window import APPEARANCE, CVS, PREVIEW, MainWindow


@pytest.fixture
def win(qt_app, workspace):
    window = MainWindow()
    window.resize(1500, 900)
    window.show()
    QApplication.processEvents()
    yield window
    window.dirty = False


def where(win):
    page = win.preview_page
    if win.cv_split.dock.isAncestorOf(page):
        return "cv"
    if win.look_split.dock.isAncestorOf(page):
        return "look"
    return "page" if win.spaces[PREVIEW].isAncestorOf(page) else "nowhere"


def test_the_preview_stays_on_its_page_until_the_user_asks_for_it_beside(win):
    win.show_cv(win.cv_ids[0])
    assert where(win) == "page" and not win.cv_split.is_open()
    assert not win.side_preview_action.isChecked() and not win.cv_side_button.isChecked()


def test_beside_the_cv_editor_it_follows_the_open_cv_and_goes_back_on_its_page(win):
    win.set_side_preview(True)
    cv_id = win.cv_ids[1]

    win.show_cv(cv_id)
    QApplication.processEvents()

    assert where(win) == "cv" and win.cv_split.is_open()
    assert win.version_combo.currentData() == cv_id
    assert win.cv_split.title.text() == f"Aperçu : {win.cv_names[cv_id]}"
    assert win.cv_side_button.isChecked() and win.side_preview_action.isChecked()
    win.preview()
    assert where(win) == "page" and win.stack.currentWidget() is win.spaces[PREVIEW]
    win.show_page(CVS)
    win.close_cv()
    assert where(win) == "page"


def test_beside_the_appearance_settings_it_shows_the_cv_being_styled(win):
    win.set_side_preview(True)

    win.show_page(APPEARANCE)
    win.look_space.select(win.cv_ids[2])
    QApplication.processEvents()

    assert where(win) == "look" and win.look_split.is_open()
    assert win.version_combo.currentData() == win.cv_ids[2]
    assert win.look_space.side_button.isChecked()


def test_the_choice_and_the_width_are_remembered_and_the_panel_gives_way_on_a_narrow_window(win):
    win.set_side_preview(True)
    win._remember_side_width(480)
    assert recovery.ui_pref(engine.ROOT, "apercu_lateral", False) is True
    assert recovery.ui_pref(engine.ROOT, "apercu_lateral_largeur", 0) == 480

    win.show_cv(win.cv_ids[0])
    win.resize(PAGE_MIN + DOCK_MIN - 100 + 260, 800)  # the sidebar takes its share: too narrow for both
    QApplication.processEvents()
    assert not win.cv_split.is_open() and win.side_preview_action.isChecked()  # hidden, not forgotten
    win.resize(1500, 900)
    QApplication.processEvents()
    assert win.cv_split.is_open()
    win.set_side_preview(False)
    assert not win.cv_split.is_open() and where(win) == "page"
    assert recovery.ui_pref(engine.ROOT, "apercu_lateral", True) is False
