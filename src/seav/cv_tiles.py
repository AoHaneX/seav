"""The pieces of the library of CVs (Mes CV): a compact row for the list view, a card with the thumbnail of the sheet
for the grid view, and the mark that says whether a CV has problems. They only draw and report what the user does
(click, double click, drag, key, menu): the page decides what it means."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QHelpEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from . import cv_library, cv_manager, theme
from .widgets import ElidedLabel, FlowLayout, repolish

MIME = "application/x-seav-cv"  # the CVs being dragged: a JSON list of ids
THUMB_WIDTH = 192  # the sheet of a card, px: A4 (210 × 297 mm)
THUMB_HEIGHT = round(THUMB_WIDTH * 297 / 210)
CARD_WIDTH = THUMB_WIDTH + 16
CARD_HEIGHT = THUMB_HEIGHT + 100
ROW_HEIGHT = 46
NAME_COLUMN = 240
MARK_SIZE = 26  # the quality mark on a thumbnail
TAGS_HEIGHT = 46  # room for two lines of tags under a card's name

STATE_TEXT = dict(cv_library.QUALITY_STATES)


@dataclass(frozen=True)
class TileInfo:
    """What a tile shows of a CV (the page works it out once, from the CV and the library names)."""

    cv_id: str
    name: str
    title: str
    language: str  # name of the library, "" when the CV has none
    layout: str  # "graphique" | "ats"
    kind: str  # cv_manager.TYPE_REFERENCE | TYPE_UNIQUE
    assistant: bool
    model: str  # "Sobre · 1 colonne"

    @classmethod
    def of(cls, cv_id: str, cv: Mapping[str, Any], labels: Mapping[str, str]) -> TileInfo:
        code = str(cv.get("langue") or "")
        return cls(
            cv_id,
            cv_manager.display_name(cv),
            str(cv.get("titre", "")).strip(),
            labels.get(code, code),
            cv_library.layout_of(cv),
            cv_manager.cv_type(cv),
            cv_manager.is_assistant(cv),
            cv_manager.look_summary(cv),
        )

    @property
    def layout_name(self) -> str:
        return dict(cv_library.LAYOUTS)[self.layout]

    def description(self) -> str:
        parts = [self.layout_name, cv_manager.TYPE_NAMES[self.kind]]
        if self.assistant:
            parts.append("créé par une IA")
        if self.language:
            parts.append(f"langue {self.language}")
        return ", ".join(parts)


def tag(text: str, scope: str, tip: str = "") -> QLabel:
    """A small badge; every badge of the library has the same height, shape and type."""
    label = QLabel(text)
    label.setObjectName("scopeTag")
    label.setProperty("scope", scope)
    label.setAccessibleName(tip or text)
    if tip:
        label.setToolTip(tip)
    repolish(label)
    return label


def tags_for(info: TileInfo) -> list[QLabel]:
    """Format, language, then « Unique » and « IA » when they apply."""
    tags = [
        tag(
            "ATS" if info.layout == "ats" else "Graphique",
            f"format-{info.layout}",
            f"Format par défaut : {info.layout_name}",
        )
    ]
    if info.language:
        tags.append(tag(info.language, "language", f"Langue : {info.language}"))
    if info.kind == cv_manager.TYPE_UNIQUE:
        tags.append(tag(cv_manager.BADGE_UNIQUE, "unique", "CV de candidature unique : fait pour une seule offre"))
    if info.assistant:
        tags.append(tag(cv_manager.BADGE_ASSISTANT, "ai", "Créé par un assistant (IA)"))
    return tags


class QualityMark(QLabel):
    """The shape that says whether a CV has problems (tick, warning, error) and, as a tooltip, which ones."""

    def __init__(self, size: int = 18) -> None:
        super().__init__()
        self._size = size
        self.setFixedSize(size + 2, size + 2)
        self.state = ""
        self.set_state("", "")

    def set_state(self, state: str, problems: str) -> None:
        self.state = state
        icon = theme.severity_icon(state, self._size) if state else None
        self.setPixmap(icon.pixmap(QSize(self._size, self._size)) if icon else QPixmap())
        self.setToolTip(problems if state else "Contrôles en cours…")
        self.setAccessibleName(f"Qualité : {STATE_TEXT[state]}" if state else "Qualité : contrôles en cours")


class Thumb(QWidget):
    """The A4 sheet of a card: the thumbnail of the CV (a blank sheet while it is being drawn) with the quality mark
    in its corner. Over the mark the tooltip lists the problems; elsewhere it says what the CV is."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(THUMB_WIDTH, THUMB_HEIGHT)
        self._pixmap: QPixmap | None = None
        self._scaled: QPixmap | None = None
        self.state = ""
        self.problems = ""
        self.about = ""
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        self._pixmap = pixmap
        self._scaled = None
        self.update()

    def set_state(self, state: str, problems: str) -> None:
        self.state, self.problems = state, problems
        self.update()

    @property
    def has_picture(self) -> bool:
        return self._pixmap is not None and not self._pixmap.isNull()

    def _mark_rect(self) -> QRect:
        return QRect(self.width() - MARK_SIZE - 6, 6, MARK_SIZE, MARK_SIZE)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        sheet = QPainterPath()
        sheet.addRoundedRect(box, 6, 6)
        painter.setClipPath(sheet)
        painter.fillRect(box, QColor("#ffffff"))
        if self.has_picture and self._pixmap is not None:
            ratio = self.devicePixelRatioF()
            if self._scaled is None or self._scaled.deviceIndependentSize().toSize() != self.size():
                self._scaled = self._pixmap.scaled(
                    round(self.width() * ratio),
                    round(self.height() * ratio),
                    Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self._scaled.setDevicePixelRatio(ratio)
            painter.drawPixmap(QPointF(0, 0), self._scaled)
        else:  # a blank sheet with a few grey lines: the CV is being drawn
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#dfe8ee"))
            painter.drawRoundedRect(QRectF(16, 18, 90, 9), 4, 4)
            painter.setBrush(QColor("#eaf0f4"))
            for line in range(9):
                painter.drawRoundedRect(QRectF(16, 48 + line * 18, 160 - (line % 3) * 22, 6), 3, 3)
        painter.setClipping(False)
        painter.setPen(QPen(QColor("#2a6285"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(sheet)
        if self.state:
            chip = self._mark_rect()
            painter.setPen(QPen(QColor("#2a6285"), 1))
            painter.setBrush(QColor(2, 20, 38, 225))
            painter.drawEllipse(chip)
            inner = chip.adjusted(4, 4, -4, -4)
            theme.severity_icon(self.state, inner.width()).paint(painter, inner)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            over_mark = self.state and self._mark_rect().contains(event.pos())
            text = self.problems if over_mark else self.about
            if text:
                QToolTip.showText(event.globalPos(), text, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)


class CvTile(QFrame):
    """What both kinds of tile do with the mouse and the keyboard; the page reacts to the signals."""

    pressed = Signal(str, object)  # (cv id, keyboard modifiers): the selection changes
    activated = Signal(str)  # double click: open the CV
    menu_requested = Signal(str, QPoint)  # right click, global position
    drag_requested = Signal(str)
    key_requested = Signal(str, object)  # (cv id, QKeyEvent)

    def __init__(self, info: TileInfo) -> None:
        super().__init__()
        self.cv_id = info.cv_id
        self.info = info
        self.setObjectName("cvTile")
        self.setProperty("selected", False)
        self.setProperty("dragging", False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._press: QPoint | None = None
        self._deferred = False  # a click on a selected tile: the group stays selected until the button is released
        self.mark: QualityMark | None = None
        self.refresh_name()

    # -- state
    def refresh_name(self) -> None:
        selected = ", sélectionné" if self.property("selected") else ""
        self.setAccessibleName(f"CV {self.info.name}{selected}")
        self.setAccessibleDescription(f"{self.info.title}. {self.info.description()}".strip(". "))

    def set_selected(self, selected: bool) -> None:
        if bool(self.property("selected")) != selected:
            self.setProperty("selected", selected)
            repolish(self)
            self.refresh_name()

    def set_dragging(self, dragging: bool) -> None:
        self.setProperty("dragging", dragging)
        repolish(self)

    def set_quality(self, state: str, problems: str) -> None:
        raise NotImplementedError

    def set_thumbnail(self, pixmap: QPixmap | None) -> None:
        """Only the cards have a sheet."""

    # -- mouse and keys
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        self._press = event.position().toPoint()
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        mods = event.modifiers()
        if self.property("selected") and not mods & (
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        ):
            self._deferred = True
        else:
            self._deferred = False
            self.pressed.emit(self.cv_id, mods)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            if (event.position().toPoint() - self._press).manhattanLength() >= QApplication.startDragDistance():
                self._press, self._deferred = None, False
                self.drag_requested.emit(self.cv_id)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._deferred and event.button() == Qt.MouseButton.LeftButton:
            self.pressed.emit(self.cv_id, Qt.KeyboardModifier.NoModifier)
        self._press, self._deferred = None, False
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit(self.cv_id)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.menu_requested.emit(self.cv_id, event.globalPos())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        self.key_requested.emit(self.cv_id, event)
        if not event.isAccepted():
            super().keyPressEvent(event)


class RowTile(CvTile):
    """One line: quality, name, job title, then the badges (format, language, Unique, IA)."""

    def __init__(self, info: TileInfo) -> None:
        super().__init__(info)
        self.setMinimumHeight(ROW_HEIGHT)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 4, 12, 4)
        row.setSpacing(10)
        self.mark = QualityMark(18)
        self.name = ElidedLabel(info.name)
        self.name.setObjectName("tileName")
        self.title = ElidedLabel(info.title)
        self.title.setObjectName("tileTitle")
        row.addWidget(self.mark)
        # the job titles start at the same place on every line (a Fixed policy: the layout ignores the width of an
        # Ignored one, which ElidedLabel is)
        self.name.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.name.setFixedWidth(NAME_COLUMN)
        row.addWidget(self.name)
        row.addWidget(self.title, 1)
        for badge in tags_for(info):
            row.addWidget(badge)
        for label in (self.name, self.title):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setToolTip(f"{info.name}\n{info.title}\n{info.description()}\nModèle : {info.model}".replace("\n\n", "\n"))

    def set_quality(self, state: str, problems: str) -> None:
        if self.mark is not None:
            self.mark.set_state(state, problems)


class CardTile(CvTile):
    """A document of the library: the sheet (thumbnail, quality mark in the corner), its name, then its badges."""

    def __init__(self, info: TileInfo) -> None:
        super().__init__(info)
        self.setFixedSize(CARD_WIDTH, CARD_HEIGHT)
        column = QVBoxLayout(self)
        column.setContentsMargins(8, 8, 8, 8)
        column.setSpacing(6)
        self.thumb = Thumb()
        self.thumb.about = f"{info.name}\n{info.title}\n{info.description()}\nModèle : {info.model}".replace(
            "\n\n", "\n"
        )
        self.name = ElidedLabel(info.name)
        self.name.setObjectName("tileName")
        holder = QWidget()
        holder.setFixedHeight(TAGS_HEIGHT)
        flow = FlowLayout(holder, spacing=4)
        for badge in tags_for(info):
            flow.addWidget(badge)
        column.addWidget(self.thumb)
        column.addWidget(self.name)
        column.addWidget(holder)
        column.addStretch(1)
        self.name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_quality(self, state: str, problems: str) -> None:
        self.thumb.set_state(state, problems)

    def set_thumbnail(self, pixmap: QPixmap | None) -> None:
        self.thumb.set_pixmap(pixmap)
