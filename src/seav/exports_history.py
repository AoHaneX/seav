"""The history of the exports: the files of `output/` (PDF and Word), newest first, with a search, a format filter, and
for each file what can be done with it (open it, open its folder, copy its path). It lists; the window opens.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QContextMenuEvent, QGuiApplication, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .cv_library import plain
from .cv_tiles import tag
from .widgets import Combo, ElidedLabel, muted

MAX_LISTED = 200  # rows drawn at once: beyond, a line says how many are left (the folder has them all)
MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
EMPTY_FILES = "Aucun fichier pour l’instant : choisissez vos CV dans « Nouvel export », puis lancez l’export."
NO_MATCH = "Aucun fichier ne correspond à cette recherche."
FORMAT_MARKS = (("graphique", "PDF graphique"), ("ATS", "PDF ATS"))  # the end of the name of a PDF -> its format
FORMAT_FILTERS = (
    ("", "Tous les formats"),
    ("PDF graphique", "PDF graphique"),
    ("PDF ATS", "PDF ATS"),
    ("Word", "Word (.docx)"),
    ("PDF", "Autres PDF"),
)


@dataclass(frozen=True)
class ExportedFile:
    path: Path
    size: int
    modified: float

    @property
    def format(self) -> str:
        """« PDF graphique », « PDF ATS » or « Word », read from the name the export gave (« PDF » for an older file)."""
        if self.path.suffix.lower() == ".docx":
            return "Word"
        for mark, text in FORMAT_MARKS:
            if re.search(rf"_{mark}(_\d+)?$", self.path.stem):
                return text
        return "PDF"

    @property
    def when(self) -> str:
        moment = datetime.fromtimestamp(self.modified)
        return f"{moment.day} {MONTHS[moment.month - 1]} {moment.year} à {moment:%H:%M}"

    @property
    def weight(self) -> str:
        size = f"{max(1, round(self.size / 1024))} Ko" if self.size < 1024 * 1024 else f"{self.size / 1048576:.1f} Mo"
        return size.replace(".", ",")

    @property
    def detail(self) -> str:
        return f"{self.format} · {self.when} · {self.weight}"


def list_exports(folder: Path, patterns: Sequence[str] = ("*.pdf", "*.docx")) -> list[ExportedFile]:
    """The exported files of `folder` (PDF and Word), newest first; the half-written ones are not files of the user."""
    found = []
    try:
        for pattern in patterns:
            for path in folder.glob(pattern):
                if not path.name.endswith(".pending.pdf") and path.is_file():
                    info = path.stat()
                    found.append(ExportedFile(path, info.st_size, info.st_mtime))
    except OSError:
        return []
    return sorted(found, key=lambda file: (file.modified, file.path.name), reverse=True)


def list_pdfs(folder: Path) -> list[ExportedFile]:
    """The PDFs of `folder`, newest first."""
    return list_exports(folder, ("*.pdf",))


def filtered(files: Sequence[ExportedFile], text: str = "", format: str = "") -> list[ExportedFile]:
    """The files whose name has every word of `text` (accents and case ignored) and that are of `format` ("" = all)."""
    words = plain(text).split()
    return [
        file
        for file in files
        if (not format or file.format == format) and all(word in plain(file.path.name) for word in words)
    ]


class HistoryRow(QFrame):
    """One exported file: its name, then when it was made and how big it is, its format, « Ouvrir », and a menu."""

    open_requested = Signal(object)
    reveal_requested = Signal(object)

    def __init__(self, file: ExportedFile) -> None:
        super().__init__()
        self.file = file
        self.setObjectName("exportRow")
        self.setProperty("selected", False)
        self.setToolTip(str(file.path))
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 10, 8)
        row.setSpacing(10)
        icon = QLabel()
        icon.setPixmap(theme.line_icon("document", theme.CYAN, 20).pixmap(QSize(20, 20)))
        icon.setFixedSize(22, 22)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        self.name = ElidedLabel(file.path.name)
        self.name.setObjectName("exportName")
        self.name.setToolTip(file.path.name)
        info = ElidedLabel(f"Créé le {file.when} · {file.weight}")
        info.setObjectName("hint")
        texts.addWidget(self.name)
        texts.addWidget(info)
        self.badge = tag(
            file.format, "format-ats" if file.format == "PDF ATS" else "format-other", f"Format : {file.format}"
        )
        self.open_button = QPushButton("Ouvrir")
        self.open_button.setAccessibleName(f"Ouvrir {file.path.name}")
        self.open_button.setToolTip(f"Ouvre {file.path.name} avec le programme de votre ordinateur")
        self.open_button.clicked.connect(lambda _=False: self.open_requested.emit(file.path))
        self.more = QToolButton()
        self.more.setObjectName("moreButton")
        self.more.setText("⋯")
        self.more.setAccessibleName(f"Autres actions pour {file.path.name}")
        self.more.setToolTip("Ouvrir l’emplacement, copier le chemin")
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more.setFixedSize(34, 30)
        self.more.setMenu(self._menu())
        row.addWidget(icon)
        row.addLayout(texts, 1)
        row.addWidget(self.badge)
        row.addWidget(self.open_button)
        row.addWidget(self.more)
        for label in (icon, info):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def _menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction("Ouvrir", lambda: self.open_requested.emit(self.file.path))
        menu.addAction("Ouvrir l’emplacement", lambda: self.reveal_requested.emit(self.file.path))
        menu.addSeparator()
        menu.addAction("Copier le chemin", lambda: QGuiApplication.clipboard().setText(str(self.file.path)))
        return menu

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802 - Qt name
        self.more.menu().exec(event.globalPos())

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt name
        self.open_requested.emit(self.file.path)


class HistoryPanel(QWidget):
    """The list of the exported files, with a search and a format filter."""

    open_requested = Signal(object)  # the Path of a file
    reveal_requested = Signal(object)  # the folder of a file is wanted

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self._files: list[ExportedFile] = []
        self.open_buttons: list[QPushButton] = []
        self.rows: list[HistoryRow] = []
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher un fichier")
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Rechercher un fichier exporté")
        self.search.setMinimumWidth(110)
        self.format_filter = Combo()
        for key, text in FORMAT_FILTERS:
            self.format_filter.addItem(text, key)
        self.format_filter.setAccessibleName("Filtrer par format")
        self.format_filter.setToolTip("Filtrer par format")
        self.count = QLabel()
        self.count.setObjectName("libraryCount")
        bar.addWidget(self.search, 1)
        bar.addWidget(self.format_filter)
        column.addLayout(bar)
        column.addWidget(self.count)
        self.empty = muted("")  # says why there is nothing to list
        column.addWidget(self.empty)
        self._rows_host = QVBoxLayout()
        self._rows_host.setSpacing(6)
        column.addLayout(self._rows_host)
        column.addStretch(1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.redraw)
        self.search.textChanged.connect(lambda _text: self._timer.start())
        self.format_filter.currentIndexChanged.connect(lambda _index: self.redraw())
        self.redraw()

    def set_files(self, files: Sequence[ExportedFile]) -> None:
        self._files = list(files)
        self.redraw()

    def shown(self) -> list[ExportedFile]:
        return filtered(self._files, self.search.text(), str(self.format_filter.currentData() or ""))

    def redraw(self) -> None:
        """Draw the files that the search and the format keep (at once: typing waits a moment first)."""
        self._timer.stop()
        while self._rows_host.count():
            item = self._rows_host.takeAt(0)
            if item is not None and (old := item.widget()) is not None:
                old.hide()
                old.deleteLater()
        self.rows, self.open_buttons = [], []
        found = self.shown()
        total = len(self._files)
        self.empty.setVisible(not found)
        self.empty.setText(EMPTY_FILES if not total else NO_MATCH)
        if not total:
            self.count.setText("")
            return
        self.count.setText(
            f"{total} fichier{'s' if total > 1 else ''}"
            if len(found) == total
            else f"{len(found)} sur {total} fichiers"
        )
        for file in found[:MAX_LISTED]:
            row = HistoryRow(file)
            row.open_requested.connect(self.open_requested)
            row.reveal_requested.connect(self.reveal_requested)
            self._rows_host.addWidget(row)
            self.rows.append(row)
            self.open_buttons.append(row.open_button)
        if len(found) > MAX_LISTED:
            self._rows_host.addWidget(
                muted(f"… et {len(found) - MAX_LISTED} autres fichiers plus anciens : ouvrez le dossier pour les voir.")
            )

    def clear_filters(self) -> None:
        self.search.clear()
        self.format_filter.setCurrentIndex(0)
