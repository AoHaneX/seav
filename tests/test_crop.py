"""The crop tool: the geometry of the selection (pure), then the dialog with the keyboard and a synthetic picture."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest

from seav import appearance_model, crop_dialog, image_tools
from seav.crop import MAX_ZOOM, CropBox

BANNER = appearance_model.BANNER_ASPECT


def inside(box: CropBox) -> bool:
    x, y, width, height = box.rect
    return x >= -1e-9 and y >= -1e-9 and x + width <= box.width + 1e-9 and y + height <= box.height + 1e-9


def ratio(box: CropBox) -> float:
    return box.rect[2] / box.rect[3]


# ------------------------------------------------------------------------------------------------ geometry


@pytest.mark.parametrize("size", [(2000, 500), (500, 2000), (1000, 1000), (4200, 1000), (60, 60)])
@pytest.mark.parametrize("shape", [BANNER, 1.0])
def test_the_selection_starts_as_the_biggest_one_of_its_shape_and_centred(size, shape):
    box = CropBox(*size, shape)
    x, y, width, height = box.rect
    assert ratio(box) == pytest.approx(shape) and inside(box)
    assert width == pytest.approx(size[0]) or height == pytest.approx(size[1])  # touches two opposite edges
    assert box.centre == pytest.approx((size[0] / 2, size[1] / 2))


def test_the_ratio_is_locked_whatever_is_done_to_the_box():
    box = CropBox(3000, 2000, BANNER)
    box.zoom_by(2.5)
    box.move(500, -300)
    box.resize_from("se", 2000, 1500)
    box.resize_from("nw", 100, 50)
    box.nudge("left", big=True)
    box.set_zoom(3.3)
    assert ratio(box) == pytest.approx(BANNER) and inside(box)


def test_moving_stops_at_the_edges_of_the_picture():
    box = CropBox(1000, 1000, 1.0, zoom=4)
    box.move(-99999, -99999)
    assert box.rect[:2] == (0, 0) and inside(box)
    box.move(99999, 99999)
    assert box.rect[0] + box.rect[2] == pytest.approx(1000) and box.rect[1] + box.rect[3] == pytest.approx(1000)
    full = CropBox(1000, 1000, 1.0)  # at zoom 1 the selection is the whole picture: nothing to move
    full.move(100, 100)
    assert full.rect == (0, 0, 1000, 1000)


def test_zoom_is_between_one_and_the_maximum_and_keeps_the_centre():
    box = CropBox(1600, 1200, 1.0)
    box.move(-50, 40)
    centre = box.centre
    box.zoom_by(1.5)
    assert box.zoom == pytest.approx(1.5) and box.centre == pytest.approx(centre)
    box.set_zoom(0.2)
    assert box.zoom == 1.0
    box.set_zoom(1000)
    assert box.zoom == MAX_ZOOM
    assert box.rect[2] == pytest.approx(1200 / MAX_ZOOM)


def test_dragging_a_corner_resizes_from_the_opposite_corner():
    box = CropBox(2000, 2000, 1.0, zoom=2)  # a 1000 px square, centred: (500, 500)–(1500, 1500)
    box.resize_from("se", 1300, 1300)
    assert box.rect == pytest.approx((500, 500, 800, 800))  # the north-west corner did not move
    box.resize_from("nw", 700, 700)
    assert box.rect == pytest.approx((700, 700, 600, 600))  # the south-east corner (1300, 1300) did not move
    box.resize_from("se", 99999, 99999)  # cannot grow past the picture: bounded by its edge
    assert box.rect[0] == pytest.approx(700) and inside(box) and box.zoom >= 1
    box.resize_from("se", 701, 701)  # cannot shrink past the maximum zoom
    assert box.zoom == pytest.approx(MAX_ZOOM)


def test_a_wide_drag_follows_the_larger_gesture_and_keeps_the_ratio():
    box = CropBox(4000, 2000, BANNER, zoom=2)
    box.resize_from("se", box.rect[0] + box.rect[2] + 100, box.rect[1] + box.rect[3] + 1)
    assert ratio(box) == pytest.approx(BANNER) and inside(box)


@pytest.mark.parametrize(("key", "axis", "sign"), [("left", 0, -1), ("right", 0, 1), ("up", 1, -1), ("down", 1, 1)])
def test_arrow_keys_move_by_two_percent_and_shift_by_ten(key, axis, sign):
    box = CropBox(1000, 1000, 1.0, zoom=4)
    box.move(-100, -100)
    start = (box.x, box.y)
    box.nudge(key)
    assert (box.x, box.y)[axis] - start[axis] == pytest.approx(sign * 20)
    start = (box.x, box.y)
    box.nudge(key, big=True)
    assert (box.x, box.y)[axis] - start[axis] == pytest.approx(sign * 100)


def test_an_empty_picture_or_shape_is_refused():
    with pytest.raises(ValueError):
        CropBox(0, 10, 1.0)
    with pytest.raises(ValueError):
        CropBox(10, 10, 0)


# ---------------------------------------------------------------------------------------------- the dialog


@pytest.fixture
def picture(qt_app):
    image = QImage(1600, 1000, QImage.Format.Format_RGB32)
    image.fill(QColor(60, 120, 200))
    return image


def open_dialog(picture, kind="banner"):
    dialog = crop_dialog.CropDialog(picture, kind)
    dialog.show()
    return dialog


@pytest.mark.parametrize("kind", ["banner", "photo"])
def test_at_its_smallest_the_dialog_keeps_the_picture_zoom_and_result_apart(picture, qt_app, kind):
    dialog = open_dialog(picture, kind)
    dialog.resize(100, 100)  # clamped to the minimum size
    for _ in range(5):
        qt_app.processEvents()
    assert dialog.size().width() >= 860
    assert dialog.view.geometry().bottom() < dialog.zoom.geometry().top()
    assert dialog.zoom.geometry().bottom() < dialog.preview.geometry().top()
    assert (
        dialog.preview.geometry().bottom() < dialog.height()
        and dialog.accept_button.geometry().right() < dialog.width()
    )


def test_the_dialog_shows_the_picture_a_zoom_a_preview_and_named_controls(picture):
    dialog = open_dialog(picture)
    assert dialog.windowTitle() == "Recadrer l’image de la bannière"
    assert dialog.view.accessibleName() == "Zone de recadrage"
    assert dialog.zoom.accessibleName() and dialog.preview.accessibleName() and dialog.accept_button.isDefault()
    assert dialog.preview.pixmap() is not None and not dialog.preview.pixmap().isNull()
    assert dialog.zoom.value() == 100 and dialog.zoom_value.text() == "100 %"
    photo = open_dialog(picture, "photo")
    assert photo.windowTitle() == "Recadrer la photo" and photo.view.box.ratio == 1.0


def test_keyboard_arrows_plus_and_minus_move_and_zoom_the_selection(picture):
    dialog = open_dialog(picture)
    view = dialog.view
    view.setFocus()
    QTest.keyClick(view, Qt.Key.Key_Plus)
    QTest.keyClick(view, Qt.Key.Key_Plus)
    assert view.box.zoom == pytest.approx(1.21) and dialog.zoom.value() == 121
    x = view.box.x
    QTest.keyClick(view, Qt.Key.Key_Right)
    assert view.box.x > x
    x = view.box.x
    QTest.keyClick(view, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
    assert view.box.x < x
    QTest.keyClick(view, Qt.Key.Key_Minus)
    assert view.box.zoom == pytest.approx(1.1)
    assert view.box.rect[2] / view.box.rect[3] == pytest.approx(BANNER)


def test_the_zoom_slider_and_the_selection_stay_in_step(picture):
    dialog = open_dialog(picture)
    dialog.zoom.setValue(300)
    assert dialog.view.box.zoom == pytest.approx(3.0) and dialog.zoom_value.text() == "300 %"
    dialog.view.box.zoom_by(0.5)
    dialog.view._update()
    assert dialog.zoom.value() == 150


def test_enter_accepts_with_the_cropped_result_and_escape_cancels(picture):
    dialog = open_dialog(picture)
    QTest.keyClick(dialog.view, Qt.Key.Key_Return)
    assert dialog.result() == 1 and dialog.outcome is not None
    data, average = dialog.outcome
    result = image_tools.decode(data)
    assert (result.width(), result.height()) == (1260, 300) and average == "#3c78c8"
    cancelled = open_dialog(picture)
    QTest.keyClick(cancelled.view, Qt.Key.Key_Escape)
    assert cancelled.result() == 0 and cancelled.outcome is None


def test_the_accept_button_gives_the_same_result_and_the_cancel_button_gives_none(picture):
    dialog = open_dialog(picture, "photo")
    dialog.accept_button.click()
    assert dialog.outcome is not None and image_tools.decode(dialog.outcome[0]).width() == 400
    other = open_dialog(picture, "photo")
    other.cancel_button.click()
    assert other.outcome is None


def test_the_mouse_moves_resizes_and_recentres_the_selection(picture):
    dialog = open_dialog(picture)
    view = dialog.view
    view.resize(800, 500)
    dialog.zoom.setValue(200)
    start = view.box.rect
    centre = view.selection().center()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=centre.toPoint())
    QTest.mouseMove(view, centre.toPoint() + view.rect().topLeft() * 0 + QPointF(-40, 0).toPoint())
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton)
    assert view.box.rect[0] < start[0] and view.box.rect[2] == pytest.approx(start[2])
    corner = view.selection().bottomRight()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=corner.toPoint())
    QTest.mouseMove(view, (corner + QPointF(60, 20)).toPoint())
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton)
    assert view.box.zoom < 2.0 and view.box.rect[2] / view.box.rect[3] == pytest.approx(BANNER)


def test_the_wheel_zooms(picture):
    dialog = open_dialog(picture)
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QWheelEvent

    center = QPointF(dialog.view.width() / 2, dialog.view.height() / 2)
    event = QWheelEvent(
        center,
        center,
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    dialog.view.wheelEvent(event)
    assert dialog.view.box.zoom == pytest.approx(1.1)
