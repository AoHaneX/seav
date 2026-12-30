"""The crop tool: a picture, a selection of a fixed shape to move and resize, a zoom, and the result as it will print.

Mouse: drag the selection to move it, drag a corner to resize it, click elsewhere to move it there, wheel to zoom.
Keyboard (focus on the picture): arrows move (Maj: faster), + and - zoom, Enter accepts, Échap cancels.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import appearance_model, image_tools, theme
from .crop import MAX_ZOOM, ZOOM_STEP, CropBox
from .widgets import Slider, muted

HANDLE = 11  # px, a corner handle
GRAB = 14  # px around a corner that grabs it
KINDS = {  # kind -> (window title, what it is, selection ratio, preview size)
    "banner": ("Recadrer l’image de la bannière", "la bannière", appearance_model.BANNER_ASPECT, QSize(420, 100)),
    "photo": ("Recadrer la photo", "la photo", appearance_model.PHOTO_ASPECT, QSize(150, 150)),
}
ARROWS = {
    Qt.Key.Key_Left.value: "left",
    Qt.Key.Key_Right.value: "right",
    Qt.Key.Key_Up.value: "up",
    Qt.Key.Key_Down.value: "down",
}


class CropView(QWidget):
    """The picture with its selection; `box` is in the pixels of the picture it was given."""

    changed = Signal()
    accept_requested = Signal()

    def __init__(self, image: QImage, ratio: float, shape: str = "carre") -> None:
        super().__init__()
        self.image = image
        self.box = CropBox(image.width(), image.height(), ratio)
        self.shape = shape
        self._drag: tuple[str, str] | None = None  # ("move", "") or ("resize", corner)
        self._grab = QPointF()
        self.setMinimumSize(420, 240)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAccessibleName("Zone de recadrage")
        self.setAccessibleDescription(
            "Flèches : déplacer le cadre. Plus et moins : zoomer. Entrée : valider. Échap : annuler."
        )

    # -- geometry between the picture and the widget
    def _scale_and_origin(self) -> tuple[float, QPointF]:
        scale = min(self.width() / self.image.width(), self.height() / self.image.height())
        return scale, QPointF(
            (self.width() - self.image.width() * scale) / 2, (self.height() - self.image.height() * scale) / 2
        )

    def _to_widget(self, x: float, y: float) -> QPointF:
        scale, origin = self._scale_and_origin()
        return QPointF(origin.x() + x * scale, origin.y() + y * scale)

    def _to_image(self, point: QPointF) -> tuple[float, float]:
        scale, origin = self._scale_and_origin()
        return (point.x() - origin.x()) / scale, (point.y() - origin.y()) / scale

    def selection(self) -> QRectF:
        x, y, width, height = self.box.rect
        top_left = self._to_widget(x, y)
        bottom_right = self._to_widget(x + width, y + height)
        return QRectF(top_left, bottom_right)

    def _corners(self) -> dict[str, QPointF]:
        rect = self.selection()
        return {
            "nw": rect.topLeft(),
            "ne": rect.topRight(),
            "sw": rect.bottomLeft(),
            "se": rect.bottomRight(),
        }

    def _corner_at(self, point: QPointF) -> str | None:
        for name, corner in self._corners().items():
            if abs(point.x() - corner.x()) <= GRAB and abs(point.y() - corner.y()) <= GRAB:
                return name
        return None

    # -- painting
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#061d30"))
        scale, origin = self._scale_and_origin()
        target = QRectF(origin.x(), origin.y(), self.image.width() * scale, self.image.height() * scale)
        painter.drawImage(target, self.image)
        selection = self.selection()
        veil = QPainterPath()
        veil.addRect(target)
        hole = QPainterPath()
        if self.shape == "rond":
            hole.addEllipse(selection)
        else:
            hole.addRect(selection)
        painter.fillPath(veil.subtracted(hole), QColor(2, 12, 24, 165))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme.CYAN), 2))
        painter.drawRect(selection)
        painter.setPen(QPen(QColor(255, 255, 255, 70), 1))
        for third in (1, 2):
            x = selection.left() + selection.width() * third / 3
            y = selection.top() + selection.height() * third / 3
            painter.drawLine(QPointF(x, selection.top()), QPointF(x, selection.bottom()))
            painter.drawLine(QPointF(selection.left(), y), QPointF(selection.right(), y))
        painter.setPen(QPen(QColor("#04182a"), 1))
        painter.setBrush(QColor(theme.CYAN))
        for corner in self._corners().values():
            painter.drawRect(QRectF(corner.x() - HANDLE / 2, corner.y() - HANDLE / 2, HANDLE, HANDLE))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.drawRect(self.rect().adjusted(1, 1, -1, -1))

    # -- mouse
    def mousePressEvent(self, event: QMouseEvent) -> None:
        point = event.position()
        self.setFocus()
        corner = self._corner_at(point)
        if corner:
            self._drag = ("resize", corner)
        elif self.selection().contains(point):
            self._drag = ("move", "")
            self._grab = point
        else:  # a click elsewhere puts the selection there, then it can be dragged on
            self.box.centre_on(*self._to_image(point))
            self._drag = ("move", "")
            self._grab = point
            self._update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        point = event.position()
        if self._drag is None:
            corner = self._corner_at(point)
            if corner:
                self.setCursor(
                    Qt.CursorShape.SizeFDiagCursor if corner in ("nw", "se") else Qt.CursorShape.SizeBDiagCursor
                )
            elif self.selection().contains(point):
                self.setCursor(Qt.CursorShape.SizeAllCursor)
            else:
                self.setCursor(Qt.CursorShape.ArrowCursor)
            return
        kind, corner = self._drag
        if kind == "resize":
            self.box.resize_from(corner, *self._to_image(point))
        else:
            scale, _ = self._scale_and_origin()
            self.box.move((point.x() - self._grab.x()) / scale, (point.y() - self._grab.y()) / scale)
            self._grab = point
        self._update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag = None

    def wheelEvent(self, event: QWheelEvent) -> None:
        steps = event.angleDelta().y() / 120
        if steps:
            self.box.zoom_by(ZOOM_STEP**steps)
            self._update()
        event.accept()

    # -- keyboard
    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in ARROWS:
            self.box.nudge(ARROWS[key], bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.box.zoom_by(ZOOM_STEP)
        elif key in (Qt.Key.Key_Minus, Qt.Key.Key_Underscore):
            self.box.zoom_by(1 / ZOOM_STEP)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.accept_requested.emit()
            return
        else:
            super().keyPressEvent(event)  # Échap reaches the dialog
            return
        self._update()

    def _update(self) -> None:
        self.update()
        self.changed.emit()

    def set_zoom(self, zoom: float) -> None:
        self.box.set_zoom(zoom)
        self._update()


class CropDialog(QDialog):
    """Crop a picture for the banner ("banner") or the photo ("photo"); `outcome` is (JPEG bytes, mean colour) or None."""

    def __init__(self, image: QImage, kind: str = "banner", shape: str = "rond", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        title, what, ratio, preview_size = KINDS[kind]
        self.kind = kind
        self.full = image
        self.work, self.work_scale = image_tools.working_copy(image)
        self.outcome: tuple[bytes, str] | None = None
        self.setWindowTitle(title)
        self.setMinimumSize(
            860, 600
        )  # below this the explanation wraps onto more lines and the picture overlaps the zoom row
        self.resize(880, 660)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        heading = QLabel(title)
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        layout.addWidget(
            muted(
                f"Choisissez la partie de l’image qui servira pour {what}. Le cadre garde toujours la bonne forme. "
                "Glissez-le, tirez un coin, ou utilisez les flèches ; + et − zooment ; Entrée valide, Échap annule."
            )
        )
        self.view = CropView(self.work, ratio, shape if kind == "photo" else "carre")
        layout.addWidget(self.view, 1)
        zoom_line = QHBoxLayout()
        zoom_line.setSpacing(12)
        zoom_label = QLabel("Zoom")
        zoom_label.setObjectName("subTitle")
        self.zoom = Slider()
        self.zoom.setRange(100, round(MAX_ZOOM * 100))
        self.zoom.setSingleStep(10)
        self.zoom.setPageStep(50)
        self.zoom.setAccessibleName("Zoom du recadrage, en pourcentage")
        zoom_label.setBuddy(self.zoom)
        self.zoom_value = QLabel("100 %")
        self.zoom_value.setObjectName("subTitle")
        self.zoom_value.setMinimumWidth(56)
        zoom_line.addWidget(zoom_label)
        zoom_line.addWidget(self.zoom, 1)
        zoom_line.addWidget(self.zoom_value)
        layout.addLayout(zoom_line)
        preview_line = QHBoxLayout()
        preview_line.setSpacing(12)
        preview_title = QLabel("Résultat")
        preview_title.setObjectName("subTitle")
        self.preview = QLabel()
        self.preview.setFixedSize(preview_size)
        self.preview.setAccessibleName("Aperçu du résultat du recadrage")
        self.preview.setStyleSheet(f"border: 1px solid {theme.LINE}; border-radius: 6px;")
        self._preview_size = preview_size
        self._round = kind == "photo" and shape == "rond"
        preview_line.addWidget(preview_title, 0, Qt.AlignmentFlag.AlignTop)
        preview_line.addWidget(self.preview)
        preview_line.addStretch(1)
        buttons = QVBoxLayout()
        buttons.addStretch(1)
        self.accept_button = QPushButton("Utiliser ce recadrage")
        self.accept_button.setObjectName("primary")
        self.accept_button.setDefault(True)
        self.cancel_button = QPushButton("Annuler")
        buttons.addWidget(self.accept_button)
        buttons.addWidget(self.cancel_button)
        preview_line.addLayout(buttons)
        layout.addLayout(preview_line)
        self.zoom.valueChanged.connect(lambda value: self.view.set_zoom(value / 100))
        self.view.changed.connect(self._sync)
        self.view.accept_requested.connect(self.accept)
        self.accept_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        self._sync()
        self.view.setFocus()

    def _sync(self) -> None:
        percent = round(self.view.box.zoom * 100)
        self.zoom.blockSignals(True)
        self.zoom.setValue(percent)
        self.zoom.blockSignals(False)
        self.zoom_value.setText(f"{percent} %")
        x, y, width, height = self.view.box.rect
        part = self.work.copy(QRectF(x, y, width, height).toAlignedRect().intersected(self.work.rect()))
        scaled = part.scaled(
            self._preview_size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        pixmap = QPixmap(self._preview_size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._round:
            clip = QPainterPath()
            clip.addEllipse(QRectF(pixmap.rect()))
            painter.setClipPath(clip)
        painter.drawImage(0, 0, scaled)
        painter.end()
        self.preview.setPixmap(pixmap)

    def source_rect(self) -> tuple[float, float, float, float]:
        """The selection in the pixels of the full-size picture."""
        return tuple(value / self.work_scale for value in self.view.box.rect)  # type: ignore[return-value]

    def accept(self) -> None:
        try:
            self.outcome = image_tools.prepare(self.full, self.source_rect(), self.kind)
        except image_tools.ImageError:
            self.outcome = None
        super().accept()


def ask(
    image: QImage, kind: str = "banner", shape: str = "rond", parent: QWidget | None = None
) -> tuple[bytes, str] | None:
    """Show the crop tool; (JPEG bytes, mean colour) of the chosen part, or None when cancelled."""
    dialog = CropDialog(image, kind, shape, parent)
    return dialog.outcome if dialog.exec() else None
