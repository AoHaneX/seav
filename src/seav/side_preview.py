"""The preview beside a page (ADR 0018): the page on the left, an optional panel on the right that holds the preview.

The preview itself is one widget of the window (`PreviewPage`): this module only gives it a place beside the editor of a
CV or the appearance settings, that the user shows, hides and resizes. Nothing is drawn here: the preview redraws itself
a second after the last edit, and only while it is on screen, so hiding the panel costs nothing and typing is not slowed.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSplitter, QVBoxLayout, QWidget

DOCK_MIN = 380  # px: narrower, a PDF page is unreadable
DOCK_DEFAULT = 560
PAGE_MIN = 560  # px that the page keeps: below, the panel gives way (hidden, the choice is remembered)


class PreviewSplit(QSplitter):
    """`page` and, beside it, a dock for the preview. `set_wanted` is the choice of the user; the dock only shows when
    that choice is on AND the window is wide enough for both."""

    hide_requested = Signal()
    width_changed = Signal(int)  # the user dragged the handle: the new width of the dock

    def __init__(self, page: QWidget) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self.setChildrenCollapsible(False)
        self.setHandleWidth(10)
        self.addWidget(page)
        self.dock = QFrame()
        self.dock.setObjectName("sideDock")
        self.dock.setMinimumWidth(DOCK_MIN)
        column = QVBoxLayout(self.dock)
        column.setContentsMargins(8, 8, 8, 8)
        column.setSpacing(8)
        head = QHBoxLayout()
        self.title = QLabel("Aperçu")
        self.title.setObjectName("subTitle")
        self.close_button = QPushButton("Masquer")
        self.close_button.setAccessibleName("Masquer l’aperçu à côté de la page")
        self.close_button.clicked.connect(lambda _=False: self.hide_requested.emit())
        head.addWidget(self.title, 1)
        head.addWidget(self.close_button)
        column.addLayout(head)
        self.host = QVBoxLayout()  # where the preview goes
        self.host.setContentsMargins(0, 0, 0, 0)
        column.addLayout(self.host, 1)
        self.addWidget(self.dock)
        self.setStretchFactor(0, 1)
        self.setStretchFactor(1, 0)
        self.dock.hide()
        self._wanted = False
        self._width = DOCK_DEFAULT
        self.splitterMoved.connect(self._moved)

    def set_wanted(self, wanted: bool, width: int | None = None) -> None:
        self._wanted = wanted
        if width:
            self._width = max(DOCK_MIN, width)
        self._apply()

    def is_open(self) -> bool:
        return self.dock.isVisibleTo(self)

    def room(self) -> bool:
        return self.width() >= PAGE_MIN + DOCK_MIN + self.handleWidth()

    def _apply(self) -> None:
        show = self._wanted and self.room()
        if show == self.dock.isVisibleTo(self):
            return
        self.dock.setVisible(show)
        if show:
            total = self.width()
            dock = min(self._width, total - PAGE_MIN - self.handleWidth())
            self.setSizes([total - dock, dock])

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._apply()

    def _moved(self, _position: int, _index: int) -> None:
        if self.dock.isVisibleTo(self):
            self._width = self.dock.width()
            self.width_changed.emit(self._width)
