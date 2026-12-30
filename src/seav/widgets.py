"""Small reusable widgets of the editor: sea-floor window, cards, flow layout, fields."""

from __future__ import annotations

import html
import re

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSlider,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from . import theme


def repolish(widget: QWidget) -> None:
    """Re-apply the stylesheet after a dynamic property changed."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


class OceanWindow(QWidget):
    """Top-level widget with the usual system frame (title bar, minimise, maximise, close) painting the sea floor
    under a night-blue veil (scaled once per size and DPI)."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("window")
        self._background = theme.background()
        self._scaled: tuple[tuple[int, int, float], QPixmap] | None = None

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        rect = QRectF(self.rect())
        painter.fillRect(rect, QColor("#00192d"))
        if not self._background.isNull():
            ratio = self.devicePixelRatioF()
            key = (self.width(), self.height(), ratio)
            if self._scaled is None or self._scaled[0] != key:
                pixmap = self._background.scaled(
                    round(self.width() * ratio),
                    round(self.height() * ratio),
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                pixmap.setDevicePixelRatio(ratio)
                self._scaled = (key, pixmap)
            pixmap = self._scaled[1]
            size = pixmap.deviceIndependentSize()
            painter.drawPixmap(QPointF((self.width() - size.width()) / 2, (self.height() - size.height()) / 2), pixmap)
        veil = QLinearGradient(0, 0, 0, self.height())
        veil.setColorAt(0, QColor(0, 25, 45, 60))
        veil.setColorAt(0.6, QColor(0, 25, 45, 100))
        veil.setColorAt(1, QColor(0, 25, 45, 175))
        painter.fillRect(rect, veil)


class FlowLayout(QLayout):
    """Left-to-right layout that wraps onto new lines, so the export bar never forces a wide window."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 14) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            if item.isEmpty():  # a hidden widget takes no room
                continue
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _arrange(self, rect: QRect, apply: bool) -> int:
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x, y, line_height = area.x(), area.y(), 0
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint()
            if x > area.x() and x + hint.width() > area.right() + 1:
                x, y, line_height = area.x(), y + line_height + self._spacing // 2, 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._spacing
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


class CheckBox(QCheckBox):
    """Check box painted in the Reef style (rounded box, cyan when checked, visible focus ring)."""

    BOX = 20

    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:
        self.ensurePolished()
        metrics = QFontMetrics(self.font())
        return QSize(
            self.BOX + 10 + metrics.horizontalAdvance(self.text()) + 6, max(self.BOX + 8, metrics.height() + 8)
        )

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(2, (self.height() - self.BOX) / 2, self.BOX, self.BOX)
        enabled = self.isEnabled()
        partial = self.checkState() == Qt.CheckState.PartiallyChecked  # a tristate box: some of its group is ticked
        checked = self.isChecked() or partial
        if self.hasFocus():
            painter.setPen(QPen(QColor(theme.CYAN), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box.adjusted(-2, -2, 2, 2), 8, 8)
        border = "#27e0ff" if checked and enabled else (theme.INPUT_HOVER if self.underMouse() else theme.INPUT_LINE)
        painter.setPen(QPen(QColor(border), 1.5))
        painter.setBrush(QColor("#0676b0" if checked else theme.ABYSS) if enabled else QColor("#14354d"))
        painter.drawRoundedRect(box.adjusted(0.75, 0.75, -0.75, -0.75), 6, 6)
        if partial:
            painter.setPen(
                QPen(QColor("#ffffff" if enabled else "#7b92ad"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            )
            painter.drawLine(QPointF(box.left() + 5.5, box.center().y()), QPointF(box.right() - 5.5, box.center().y()))
        elif checked:
            path = QPainterPath(QPointF(box.left() + 5.5, box.center().y() + 0.5))
            path.lineTo(box.left() + 9, box.bottom() - 6)
            path.lineTo(box.right() - 4.5, box.top() + 6)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(
                QPen(
                    QColor("#ffffff" if enabled else "#7b92ad"),
                    2.4,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.drawPath(path)
        painter.setPen(QColor(theme.TEXT if enabled else "#7b92ad"))
        painter.drawText(
            QRectF(box.right() + 10, 0, self.width() - box.right() - 10, self.height()),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            self.text(),
        )

    def hitButton(self, pos: QPoint) -> bool:
        return self.rect().contains(pos)


class Combo(QComboBox):
    """Combo box with a painted chevron; the mouse wheel never changes it unless it has the focus."""

    def __init__(self) -> None:
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(
            QPen(QColor("#9fe3f5"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
        x, y = self.width() - 20, self.height() / 2
        painter.drawPolyline([QPointF(x - 5, y - 2.5), QPointF(x, y + 2.5), QPointF(x + 5, y - 2.5)])

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class Slider(QSlider):
    """Horizontal slider that lets the page scroll when the wheel is over it without focus."""

    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(28)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class GrowingText(QPlainTextEdit):
    """Multi-line field whose height follows its content (3 to 8 lines); the wheel scrolls the page."""

    def __init__(self, text: str = "", min_lines: int = 3, max_lines: int = 8) -> None:
        super().__init__()
        self._min, self._max = min_lines, max_lines
        self.setTabChangesFocus(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setPlainText(text)
        self.document().setModified(False)
        self.textChanged.connect(self._fit)
        self._fit()

    def resizeEvent(self, event) -> None:  # noqa: ANN001
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        # Wrapped height measured on a copy laid out at the viewport width: the edit's own layout is lazy.
        probe = self.document().clone()
        probe.setDefaultFont(self.font())
        probe.setTextWidth(max(self.viewport().width(), 200))
        margin = 2 * probe.documentMargin()
        line = QFontMetrics(self.font()).lineSpacing()
        text_height = min(self._max * line + margin, max(self._min * line + margin, probe.size().height()))
        height = round(text_height + 2 * self.frameWidth())  # the frame width includes the stylesheet padding
        if height != self.height() or height != self.minimumHeight():
            self.setFixedHeight(height)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.verticalScrollBar().maximum() > 0:
            super().wheelEvent(event)
        else:
            event.ignore()


class ElidedLabel(QLabel):
    """A plain label that never makes its parent wider: a text too long for the room wraps over at most `lines` lines
    and ends with "…" (the tooltip then holds it whole). One line by default."""

    def __init__(self, text: str = "", lines: int = 1) -> None:
        super().__init__()
        self._full = ""
        self._lines = max(1, lines)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def text(self) -> str:
        return self._full

    def setText(self, text: str) -> None:
        self._full = text
        self._elide()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        width, metrics = max(self.width(), 24), self.fontMetrics()
        shown = metrics.elidedText(self._full, Qt.TextElideMode.ElideRight, width)
        if self._lines > 1 and shown != self._full:  # does not fit on one line: wrap, and elide the last line
            rest, lines = " ".join(self._full.split()), list[str]()
            while rest and len(lines) < self._lines - 1:
                line, rest = _break_line(metrics.horizontalAdvance, rest, width)
                lines.append(line)
            if rest:
                lines.append(metrics.elidedText(rest, Qt.TextElideMode.ElideRight, width))
            shown = "\n".join(lines)
        if shown != super().text():
            super().setText(shown)
            self.updateGeometry()
        self.setToolTip(wrapped_tip(self._full) if shown.replace("\n", " ") != self._full else "")


def _break_line(advance, text: str, width: int) -> tuple[str, str]:
    """(the longest head of `text` that fits `width`, cut at a space when it can be, and the rest)."""
    if advance(text) <= width:
        return text, ""
    cut = 0
    for match in re.finditer(r"\s", text):
        if advance(text[: match.start()]) > width:
            break
        cut = match.start()
    if not cut:  # one word wider than the room: cut it where it stops fitting
        cut = max(1, next((n for n in range(1, len(text) + 1) if advance(text[:n]) > width), len(text)) - 1)
    return text[:cut].rstrip(), text[cut:].lstrip()


def wrapped_tip(text: str, width: int = 360) -> str:
    """`text` as a tooltip that wraps (Qt shows a plain-text tooltip on one line, however long it is)."""
    return f'<table width="{width}"><tr><td>{html.escape(text)}</td></tr></table>' if len(text) > 70 else text


def help_button(text: str) -> QToolButton:
    """A small « ? » that holds the secondary instructions of a card: they show on hover, on focus and on click."""
    button = QToolButton()
    button.setObjectName("help")
    button.setText("?")
    button.setFixedSize(26, 26)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip(wrapped_tip(text))
    button.setAccessibleName("Aide")
    button.setAccessibleDescription(text)
    button.clicked.connect(lambda _=False: QToolTip.showText(QCursor.pos(), wrapped_tip(text), button))
    return button


class _TopBox(QVBoxLayout):
    """A column whose spare height stays under its content: a trailing stretch that `addWidget` and `addLayout` keep
    last. (Not `setAlignment(AlignTop)`: Qt then caps the column at its size hint, which clips a wrapped text that is
    taller than the hint at a narrow width.)"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        super().addStretch(1)

    def addWidget(self, arg__1: QWidget, stretch: int | None = 0, alignment: Qt.AlignmentFlag | None = None) -> None:  # noqa: N803 - Qt names
        self.insertWidget(self.count() - 1, arg__1, stretch or 0, alignment or Qt.AlignmentFlag(0))  # noqa: B008

    def addLayout(self, arg__1: QLayout, stretch: int | None = 0) -> None:  # noqa: N803 - Qt names
        self.insertLayout(self.count() - 1, arg__1, stretch or 0)


class Card(QFrame):
    """Translucent rounded panel with an optional title (and coloured marker) and a hint line.

    `help` is a longer text for the secondary instructions: a « ? » beside the title shows it (so the hint stays short).

    `fold` makes it foldable: the title becomes a button (`self.toggle`) that shows or hides the rest, open when `fold`
    is True. `self.body` is then the layout of the part that folds.
    """

    folded = Signal(bool)  # True when the card has just been opened

    def __init__(
        self,
        title: str = "",
        *,
        hint: str = "",
        accent: str | None = None,
        nested: bool = False,
        fold: bool | None = None,
        help: str = "",
    ) -> None:
        super().__init__()
        self.setObjectName("subcard" if nested else "card")
        pad_x, pad_y = (14, 12) if nested else (20, 18)
        self.toggle: QPushButton | None = None
        if fold is not None and title:
            shell = QVBoxLayout(self)
            shell.setContentsMargins(pad_x, pad_y - 4, pad_x, pad_y)
            shell.setSpacing(8)
            self.toggle = QPushButton(title)
            self.toggle.setObjectName("cardFold")
            self.toggle.setCheckable(True)
            self.toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            self.toggle.setAccessibleName(title)
            self.toggle.setToolTip("Cliquer pour déplier ou replier")
            self.toggle.setStyleSheet(f"border-left: 4px solid {accent};" if accent else "")
            shell.addWidget(self.toggle)
            self._inner = QWidget()
            self._inner.setObjectName("pageBody")
            shell.addWidget(self._inner)
            shell.addStretch(1)  # in a taller row, the spare height goes under the content
            self.body = QVBoxLayout(self._inner)
            self.body.setContentsMargins(0, 0, 0, 0)
            self.toggle.toggled.connect(self._fold)
            self.toggle.setChecked(fold)
            self._fold(fold)
            if hint:
                self.body.addWidget(muted(hint))
            return
        self.body = _TopBox(self)  # a card made taller by its row does not spread its fields
        self.body.setContentsMargins(pad_x, pad_y, pad_x, pad_y)
        self.body.setSpacing(12)
        if title:
            self.title = QLabel(title)
            self.title.setTextFormat(Qt.TextFormat.PlainText)
            self.title.setObjectName("subTitle" if nested else "cardTitle")
            self.title.setWordWrap(True)
            if accent:
                self.title.setStyleSheet(f"border-left: 4px solid {accent}; padding-left: 10px;")
            if help:
                header = QHBoxLayout()
                header.setSpacing(8)
                header.addWidget(self.title, 1)
                header.addWidget(help_button(help), 0, Qt.AlignmentFlag.AlignTop)
                self.body.addLayout(header)
            else:
                self.body.addWidget(self.title)
        if hint:
            self.body.addWidget(muted(hint))

    def _fold(self, opened: bool) -> None:
        self._inner.setVisible(opened)
        if self.toggle is not None:
            self.toggle.setIcon(theme.arrow_icon("down" if opened else "right", 16))
        self.folded.emit(opened)


class FitStack(QWidget):
    """Pages of which only one shows, and the stack is only as big as that one (a QStackedWidget takes the room of its
    biggest page). The few methods of QStackedWidget that the pages need: `addWidget`, `setCurrentIndex`..."""

    currentChanged = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        self._pages: list[QWidget] = []
        self._current = -1
        self._box = QVBoxLayout(self)
        self._box.setContentsMargins(0, 0, 0, 0)
        self._box.setSpacing(0)

    def addWidget(self, page: QWidget) -> int:
        self._pages.append(page)
        self._box.addWidget(page)
        page.setVisible(len(self._pages) == 1)
        if len(self._pages) == 1:
            self._current = 0
        return len(self._pages) - 1

    def count(self) -> int:
        return len(self._pages)

    def widget(self, index: int) -> QWidget | None:
        return self._pages[index] if 0 <= index < len(self._pages) else None

    def currentIndex(self) -> int:
        return self._current

    def currentWidget(self) -> QWidget | None:
        return self.widget(self._current)

    def setCurrentIndex(self, index: int) -> None:
        if index == self._current or not 0 <= index < len(self._pages):
            return
        for position, page in enumerate(self._pages):
            page.setVisible(position == index)
        self._current = index
        self.updateGeometry()
        self.currentChanged.emit(index)


class _Band(QWidget):
    """One row of columns of a `ResponsiveGrid`: the cards go under the shortest column."""

    def __init__(self, gap: int, max_columns: int) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(gap)
        self.columns: list[tuple[QWidget, QVBoxLayout]] = []
        for _ in range(max_columns):
            host = QWidget()
            host.setObjectName("pageBody")
            column = QVBoxLayout(host)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(gap)
            column.addStretch(1)  # the cards stay at the top of their column
            row.addWidget(host, 1)
            self.columns.append((host, column))
        self.items: list[QWidget] = []

    def place(self, count: int) -> None:
        for _, column in self.columns:
            for widget in self.items:
                column.removeWidget(widget)
        heights = [0] * count
        for widget in self.items:
            index = heights.index(min(heights))
            column = self.columns[index][1]
            column.insertWidget(column.count() - 1, widget)
            heights[index] += widget.sizeHint().height() if not widget.isHidden() else 0
        for index, (host, _) in enumerate(self.columns):
            host.setVisible(index < count)


class _Rows(QWidget):
    """One run of cards of an aligned `ResponsiveGrid`: rows of `count` equal columns, the cards of a row as tall as
    the tallest of them. A card that is hidden leaves no hole (`place` again after hiding or showing one)."""

    def __init__(self, gap: int) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(gap)
        self.items: list[QWidget] = []

    def place(self, count: int) -> None:
        for widget in self.items:
            self._grid.removeWidget(widget)
        for line in range(self._grid.rowCount()):
            self._grid.setRowStretch(line, 0)
        for column in range(self._grid.columnCount()):
            self._grid.setColumnStretch(column, 0)
        # (a card that was never shown reads as hidden too: only one that was hidden on purpose is left out)
        shown = [
            widget
            for widget in self.items
            if not (widget.isHidden() and widget.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide))
        ]
        for index, widget in enumerate(shown):
            self._grid.addWidget(widget, index // count, index % count)
        for column in range(count):
            self._grid.setColumnStretch(column, 1)  # equal columns, even for a last row that is not full


class ResponsiveGrid(QWidget):
    """Cards in as many columns as the width allows: each column is at least `min_column` px wide, at most
    `max_columns` of them, and a narrow window gets one. `addWidget(card, full=True)` takes the whole width. Only the
    number of columns changes with the width, so resizing never rebuilds a card.

    Cards of unequal heights (the cards of a page): a tall card does not leave a hole beside it, the next card goes
    under the shortest column. With `aligned` (the cards of a list, which look alike) they sit in rows instead, and the
    cards of a row are as tall as the tallest: `refresh()` after hiding or showing one."""

    def __init__(self, min_column: int = 440, max_columns: int = 3, gap: int = 14, aligned: bool = False) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self.min_column, self.max_columns, self.gap, self.aligned = min_column, max_columns, gap, aligned
        self.columns = 1  # the number of columns shown now
        self._bands: list[_Band | _Rows] = []
        self._tail_is_band = False
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(0, 0, 0, 0)
        self._root.setSpacing(gap)

    def columns_for(self, width: int) -> int:
        return max(1, min(self.max_columns, (width + self.gap) // (self.min_column + self.gap)))

    def addWidget(self, widget: QWidget, full: bool = False) -> None:
        if full:
            self._root.addWidget(widget)
            self._tail_is_band = False
            return
        if not self._tail_is_band:
            band = _Rows(self.gap) if self.aligned else _Band(self.gap, self.max_columns)
            self._bands.append(band)
            self._root.addWidget(band)
            self._tail_is_band = True
        band = self._bands[-1]
        band.items.append(widget)
        band.place(self.columns)

    def refresh(self) -> None:
        """Place the cards again (one was hidden or shown)."""
        for band in self._bands:
            band.place(self.columns)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        count = self.columns_for(event.size().width())
        if count != self.columns:
            self.columns = count
            for band in self._bands:
                band.place(count)


def muted(text: str, object_name: str = "hint") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)  # texts typed by the user (names, errors) must show as written
    label.setObjectName(object_name)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
    return label


def labeled(text: str, widget: QWidget, hint: str = "") -> QWidget:
    """Label above its field (and the label is the field's accessible name through the buddy link)."""
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(5)
    label = QLabel(text)
    label.setObjectName("field")
    label.setWordWrap(True)
    label.setBuddy(widget)
    layout.addWidget(label)
    layout.addWidget(widget)
    if hint:
        layout.addWidget(muted(hint))
    return holder


def row(*widgets: QWidget, spacing: int = 10) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    for widget in widgets:
        layout.addWidget(widget)
    return layout
