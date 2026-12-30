"""The meter of the preview: how much of its sheets the CV on show takes (`fill.Fill`), informative only.

One row per CV on show: « 1 page · 684 mots · 87 % occupés », a bar coloured by level (blue: plenty of room, green:
well filled, orange: nearly full, red: more pages than allowed) and « Espace restant estimé : 32 mm », with the fill of
each column when the CV has two. The level is
also written in words, so that the colour is never the only cue; the tooltip holds the whole detail.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtWidgets import QLabel, QProgressBar, QSizePolicy, QVBoxLayout, QWidget

from . import fill
from .widgets import repolish


class _Row(QWidget):
    def __init__(self) -> None:
        super().__init__()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        self.headline = QLabel()
        self.headline.setObjectName("fillText")
        self.bar = QProgressBar()
        self.bar.setObjectName("fillBar")
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.room = QLabel()
        self.room.setObjectName("fillRoom")
        self.room.setWordWrap(True)
        for widget in (self.headline, self.bar, self.room):
            column.addWidget(widget)

    def show_fill(self, prefix: str, read: fill.Fill) -> None:
        self.headline.setText(prefix + read.headline())
        self.bar.setValue(min(100, read.percent) if read.level != fill.OVER else 100)
        self.bar.setProperty("level", read.level)
        room = f"Espace restant estimé : {read.remaining_mm:.0f} mm — {fill.LEVEL_NAMES[read.level]}"
        if len(read.columns) > 1:  # each column on its own: the fuller one is what decides when the page is full
            names = {"main": "principale", "aside": "latérale"}
            room += ". Colonnes : " + " · ".join(
                f"{names[column]} {round(share * 100)} %" for column, share in read.columns
            )
        if read.notes:
            room += f". {read.notes[0]}"
        self.room.setText(room)
        detail = read.detail()
        for widget in (self, self.headline, self.bar, self.room):
            widget.setToolTip(detail)
        self.bar.setAccessibleName("Remplissage du CV")
        self.bar.setAccessibleDescription(detail.replace("\n", ". "))
        repolish(self.bar)


class FillMeter(QWidget):
    """The rows for the CVs on show (none while nothing is printed)."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("fillMeter")
        self.setMinimumWidth(260)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(6)
        self._rows = [_Row(), _Row()]
        for row in self._rows:
            self._column.addWidget(row)
            row.hide()
        self.hide()

    def show_fills(self, reads: Sequence[tuple[str, fill.Fill | None]]) -> None:
        """`reads`: (name of the CV on show, its fill or None) in order; the name is written only for several CVs."""
        shown = [(name, read) for name, read in reads if read is not None]
        for index, row in enumerate(self._rows):
            if index < len(shown):
                name, read = shown[index]
                row.show_fill(f"{name} : " if len(reads) > 1 else "", read)
            row.setVisible(index < len(shown))
        self.setVisible(bool(shown))

    @property
    def rows(self) -> list[_Row]:
        return [row for row in self._rows if not row.isHidden()]
