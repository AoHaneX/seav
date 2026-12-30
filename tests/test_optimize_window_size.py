"""The « Optimiser mon CV » window on small and large screens (offscreen): its size comes from what the screen offers
after the scale of Windows, the choices scroll, and the actions stay in view (ADR 0027)."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, QSize
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QApplication

from seav import optimize_dialog
from seav.optimize_dialog import CONTROLS_MIN, PREVIEW_MIN, OptimizeDialog

SCREENS = [(1280, 720), (1366, 768), (1600, 900), (1920, 1080), (2560, 1440), (3840, 2160)]
SCALES = [1, 1.25, 1.5, 1.75, 2]
TASKBAR = 48  # physical pixels the taskbar takes from the height


def area(width, height, scale):
    return int(width / scale), int((height - TASKBAR) / scale)


def resized(dialog, width, height):
    """What a person dragging the window does: the size changes and the resize event reaches the dialog."""
    old = dialog.size()
    dialog.resize(width, height)
    QApplication.sendEvent(dialog, QResizeEvent(dialog.size(), old))


def inside(dialog, widget):
    top_left = widget.mapTo(dialog, QPoint(0, 0))
    return (
        top_left.x() >= 0
        and top_left.y() >= 0
        and (top_left.x() + widget.width() <= dialog.width() and top_left.y() + widget.height() <= dialog.height())
    )


def same_row(first, second):
    """Side by side, whatever their heights (the style gives the primary button more): their vertical spans overlap."""
    return first.y() < second.y() + second.height() and second.y() < first.y() + first.height()


@pytest.fixture
def dialog(qt_app):
    window = OptimizeDialog("cv", "CV", {}, {"max_pages": 1}, ["graphique"])
    window.failure.show()  # the widest card, and the advanced settings open: the worst case for the width
    window.advanced.toggle.setChecked(True)
    return window


@pytest.mark.parametrize("scale", SCALES)
@pytest.mark.parametrize(("width", "height"), SCREENS)
def test_the_window_fits_every_screen_and_scale_with_its_actions_in_view(dialog, width, height, scale):
    room = area(width, height, scale)
    dialog._fit(*room)
    for size in (dialog._first_size, (dialog.minimumWidth(), dialog.minimumHeight())):
        assert size[0] <= room[0] and size[1] <= room[1]  # never larger than the screen gives
        resized(dialog, *size)
        dialog.layout().activate()
        assert dialog.layout().minimumSize().width() <= size[0]  # no part is cut on the right
        assert dialog.layout().minimumSize().height() <= size[1]
        assert all(
            inside(dialog, button) for button in (dialog.apply_button, dialog.cancel_button, dialog.preview_button)
        )
        assert dialog.choices.height() > 0  # the choices keep a scrolling part


def test_a_short_or_narrow_window_drops_the_intro_line_and_stacks_the_actions(dialog):
    resized(dialog, 900, 800)
    assert not dialog.intro.isHidden() and same_row(dialog.cancel_button, dialog.apply_button)
    resized(dialog, 600, 800)
    dialog.layout().activate()
    assert dialog.intro.isHidden() and not same_row(dialog.cancel_button, dialog.apply_button)
    assert dialog.apply_button.y() < dialog.cancel_button.y()  # the main action on top
    assert "Aucun élément n’est retiré" in dialog.controls.layout().itemAt(0).widget().toolTip()  # kept in the title
    resized(dialog, 900, 450)
    assert dialog.intro.isHidden()


def test_the_choices_of_the_advanced_settings_keep_the_calls_of_the_old_buttons(dialog):
    dialog.target_choice.set_value("dense")
    assert dialog.target_choice.value() == "dense" and dialog.target() == 95
    dialog.target_choice.set_value("perso")
    assert dialog.target_choice.value() == "perso" and not dialog.target_custom.isHidden()
    dialog.priority_choice.set_value("espaces")
    assert dialog.classic()


def test_the_preview_shares_the_window_when_the_screen_holds_both_and_replaces_the_choices_when_it_does_not(
    dialog, monkeypatch
):
    assert CONTROLS_MIN + PREVIEW_MIN < 1280  # the wide screen has room for the two columns
    monkeypatch.setattr(dialog, "_available", lambda: (1600, 852))
    dialog.preview_button.setEnabled(True)
    dialog.preview_button.setChecked(True)
    assert not dialog.preview.isHidden() and not dialog.choices.isHidden() and dialog.width() >= 1000
    dialog.preview_button.setChecked(False)
    assert dialog.preview.isHidden() and not dialog.choices.isHidden() and dialog.width() == dialog._first_size[0]
    monkeypatch.setattr(dialog, "_available", lambda: (731, 384))  # 1280 × 720 at 175 %
    dialog.preview_button.setChecked(True)
    assert not dialog.preview.isHidden() and dialog.choices.isHidden()  # one column, the buttons stay under it
    assert dialog.preview_button.text() == "Masquer l’aperçu"
    dialog.preview_button.setChecked(False)
    assert not dialog.choices.isHidden() and dialog.preview.isHidden()


def test_the_preview_bar_stacks_its_two_choices_in_a_narrow_panel(qt_app):
    panel = optimize_dialog.PreviewPanel("cv", {})
    panel.setMinimumWidth(PREVIEW_MIN)  # as the dialog does: the panel may be narrower than the wide bar
    panel.resize(QSize(1000, 600))
    QApplication.sendEvent(panel, QResizeEvent(QSize(1000, 600), QSize(0, 0)))
    panel.layout().activate()
    wide = panel.mode_choice.x() > panel.format_choice.x()
    panel.resize(QSize(340, 600))
    QApplication.sendEvent(panel, QResizeEvent(QSize(340, 600), QSize(1000, 600)))
    panel.layout().activate()
    assert wide and panel.mode_choice.y() > panel.format_choice.y()
    panel.release()
