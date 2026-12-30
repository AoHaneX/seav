"""The "Exports" space, in two tabs.

« Nouvel export »: the CVs to export (60 % of the width) and the options of the export (40 %): formats (PDF graphique,
PDF ATS, Word, any combination), draft or final, the checks of what is chosen, how many files will be made, and the one
button that makes them. « Historique »: the files already made. At the foot of the window, whether the work is saved.

The page only gathers the choices (`selection`) and lists the files of `output/`; the window runs the export
(`ExportController`, the same checks and messages as before). The window also puts `folder_button` in its header and
`footer` under the page.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import checks, theme
from .exports_history import ExportedFile, HistoryPanel
from .exports_picker import CvPicker, ToggleFrame
from .preview import Segment
from .quality_panel import PanelSection, QualityPanel
from .widgets import Card, FitStack, FlowLayout, muted, repolish

FORMATS = (("graphique", "PDF graphique"), ("ats", "PDF ATS"), ("word", "Word (.docx)"))
FORMAT_NOTES = {
    "graphique": "Le CV en couleurs, pour une personne qui le lit à l’écran ou sur papier.",
    "ats": "Le CV sobre, pour les logiciels de tri des candidatures (ATS).",
    "word": "Une colonne, sans image ni décor, à retoucher dans Word ou LibreOffice. Il ne remplace pas le PDF.",
}
FINALS = (("brouillon", "Brouillon"), ("final", "Final"))
FINAL_TIPS = {
    "brouillon": "Le CV tel qu’il est, même s’il reste des mentions « à confirmer ».",
    "final": "Le rendu final vérifie que le CV est complet : l’export est bloqué tant qu’il reste des mentions "
    "« à confirmer ».",
}
# (layout of the engine, suffix of the file name) of each PDF format; Word is written by `docx_export`
JOBS = {
    "graphique": ("visuel", "_graphique"),
    "ats": ("ats", "_ATS"),
}
WIDE_FROM = 860  # px: the two panels side by side from this width of the page, one over the other under it
SAVED = "Toutes les modifications sont enregistrées"
UNSAVED = "Modifications non enregistrées"
TAB_ICONS = {"new": "download", "history": "clock"}
ACTIVE_TAB = "#27dcff"  # the colour of the checked tab (as in the style sheet)


@dataclass(frozen=True)
class ExportRequest:
    cv_ids: list[str]
    formats: tuple[str, ...]  # keys of FORMATS, in the order of FORMATS
    final: bool

    @property
    def count(self) -> int:
        """The files that will be made: one per CV and per format."""
        return len(self.cv_ids) * len(self.formats)

    @property
    def pdf_jobs(self) -> tuple[tuple[str, str], ...]:
        """(layout, suffix) of each PDF to print for every CV."""
        return tuple(JOBS[key] for key in self.formats if key in JOBS)

    @property
    def word(self) -> bool:
        return "word" in self.formats


class Choice(QWidget):
    """Exclusive buttons side by side (like radio buttons): arrow keys move, Tab stops once on the checked one.
    `tabs` draws them as the tabs of a page, `icons` ({key: icon name}) puts a line icon before a text."""

    changed = Signal()

    def __init__(
        self,
        options: tuple[tuple[str, str], ...],
        name: str,
        tips: dict[str, str] | None = None,
        *,
        icons: Mapping[str, str] | None = None,
        tabs: bool = False,
    ) -> None:
        super().__init__()
        self.setAccessibleName(name)
        self._icons = dict(icons or {})
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6 if tabs else 0)
        self.buttons: dict[str, QPushButton] = {}
        for index, (key, text) in enumerate(options):
            button = Segment(text)
            button.setObjectName("tab" if tabs else "segment")
            if not tabs:
                button.setProperty(
                    "position", "first" if index == 0 else "last" if index == len(options) - 1 else "middle"
                )
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setAccessibleName(f"{name} : {text}")
            button.setToolTip((tips or {}).get(key, ""))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            if key in self._icons:
                button.setIconSize(QSize(20, 20))
                button.setIcon(theme.line_icon(self._icons[key], theme.TEXT, 20))
            button.stepped.connect(self._step)
            button.toggled.connect(lambda checked, current=button, name=key: self._toggled(current, name, checked))
            self.buttons[key] = button
            row.addWidget(button)
        row.addStretch(1)
        self.set_value(options[0][0])

    def value(self) -> str:
        return next(key for key, button in self.buttons.items() if button.isChecked())

    def set_value(self, key: str) -> None:
        self.buttons[key].setChecked(True)

    def _step(self, button: QPushButton, step: int) -> None:
        buttons = list(self.buttons.values())
        index = buttons.index(button) + step
        if 0 <= index < len(buttons):
            buttons[index].setChecked(True)
            buttons[index].setFocus()

    def _toggled(self, button: QPushButton, key: str, checked: bool) -> None:
        if key in self._icons:
            button.setIcon(theme.line_icon(self._icons[key], ACTIVE_TAB if checked else theme.TEXT, 20))
        if not checked:
            return
        for other in self.buttons.values():  # one Tab stop for the whole choice: the checked button
            other.setFocusPolicy(Qt.FocusPolicy.StrongFocus if other is button else Qt.FocusPolicy.ClickFocus)
        self.changed.emit()


class _Controls(QualityPanel):
    """The checks panel of this page; it also says when a report was drawn, so the card around it can follow. Its own
    heading is hidden: the banner of the card says it."""

    reported = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.pending = True
        self.partial = False
        self.cvs = 0
        head = self.icon.parentWidget()
        if head is not None:
            head.hide()
        self.set_pending("en attente")

    def set_report(
        self,
        sections: Sequence[PanelSection],
        checked: Sequence[str] = (),
        note: str = "",
        names: Mapping[str, str] | None = None,
        partial: bool = False,
    ) -> None:
        super().set_report(sections, checked, note, names, partial)
        self.pending, self.partial, self.cvs = False, partial, len(sections)
        self.reported.emit()

    def set_pending(self, text: str) -> None:
        super().set_pending(text)
        self.pending, self.partial = True, False
        self.reported.emit()


class Banner(QFrame):
    """One line that says how the checks went: an icon and a text on a green, amber or red band."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("banner")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(10)
        self.icon = QLabel()
        self.icon.setFixedSize(24, 24)
        self.label = QLabel()
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.icon)
        row.addWidget(self.label, 1)
        self.level = ""

    def text(self) -> str:
        return self.label.text()

    def set_state(self, level: str, text: str) -> None:
        self.level = level
        self.icon.setPixmap(theme.severity_icon(level, 24).pixmap(QSize(24, 24)))
        self.label.setText(text)
        self.setProperty("level", level)
        repolish(self)
        self.setAccessibleName(text)


class FormatCard(ToggleFrame):
    """A format to make, as a card of its own: a click anywhere on it ticks it."""

    def __init__(self, text: str, tip: str) -> None:
        super().__init__("formatCard", text)
        self.setMinimumHeight(46)
        self.setToolTip(tip)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 6, 10, 6)
        row.addWidget(self.box)
        self.box.setAccessibleName(f"Format : {text}")


class TwoColumns(QWidget):
    """Two widgets side by side (in the proportions `weights`, as tall as each other), and one over the other when the
    width is under `threshold`. The width decides; the minimum width of the two never keeps a narrowed window wide (so
    the page does not scroll sideways)."""

    def __init__(self, left: QWidget, right: QWidget, weights: tuple[int, int], threshold: int, gap: int = 14) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.left, self.right, self.weights, self.threshold = left, right, weights, threshold
        self.wide: bool | None = None
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(gap)
        self._place(True)

    def _place(self, wide: bool) -> None:
        if wide == self.wide:
            return
        self.wide = wide
        for widget in (self.left, self.right):
            self._grid.removeWidget(widget)
        self._grid.setColumnStretch(0, self.weights[0] if wide else 1)
        self._grid.setColumnStretch(1, self.weights[1] if wide else 0)
        self._grid.addWidget(self.left, 0, 0)
        if wide:
            self._grid.addWidget(self.right, 0, 1)
        else:
            self._grid.addWidget(self.right, 1, 0)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self._place(self.width() >= self.threshold)


def _title(text: str, accent: str, trailing: QWidget | None = None) -> QHBoxLayout:
    """The title of a card (with its coloured marker), and a widget at the other end of the line."""
    label = QLabel(text)
    label.setObjectName("cardTitle")
    label.setStyleSheet(f"border-left: 4px solid {accent}; padding-left: 10px;")
    row = QHBoxLayout()
    row.setSpacing(10)
    row.addWidget(label, 1)
    if trailing is not None:
        row.addWidget(trailing, 0, Qt.AlignmentFlag.AlignVCenter)
    return row


def _section(text: str, content: QWidget) -> QWidget:
    """A small heading over a part of a card."""
    holder = QWidget()
    holder.setObjectName("pageBody")
    column = QVBoxLayout(holder)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(8)
    heading = QLabel(text)
    heading.setObjectName("subTitle")
    column.addWidget(heading)
    column.addWidget(content)
    return holder


def _rule() -> QFrame:
    line = QFrame()
    line.setObjectName("hairline")
    return line


class ExportsPage(QWidget):
    export_requested = Signal()
    folder_requested = Signal()
    open_requested = Signal(object)  # the Path of a file of the history
    reveal_requested = Signal(object)  # the Path of a file whose folder is wanted
    save_requested = Signal()
    selection_changed = Signal()  # the CVs, the formats or the draft / final choice changed: the checks are redone

    def __init__(self, cv_names: dict[str, str], note: str = "", languages: Mapping[str, str] | None = None) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self._busy = False
        self._quality_blocked = False  # the last report had a blocking point
        self._final_blocked = False  # a final render would be refused
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        # -- for the window to place: « Ouvrir le dossier » in its header, the saved state at the foot of the window
        self.folder_button = QPushButton("Ouvrir le dossier")
        self.folder_button.setIcon(theme.line_icon("folder"))
        self.folder_button.setToolTip("Ouvre le dossier output, où sont rangés vos PDF et vos fichiers Word")
        self.folder_button.clicked.connect(self.folder_requested)
        self.footer = QFrame()
        self.footer.setObjectName("exportsFooter")
        foot = QHBoxLayout(self.footer)
        foot.setContentsMargins(12, 5, 8, 5)
        foot.setSpacing(8)
        self.save_icon = QLabel()
        self.save_icon.setFixedSize(20, 20)
        self.save_state = QLabel()
        self.save_state.setObjectName("saveState")
        self.save_state.setAccessibleName("État de l’enregistrement")
        self.save_button = QPushButton("Enregistrer")
        self.save_button.setObjectName("quiet")
        self.save_button.setIcon(theme.line_icon("save", theme.CYAN))
        self.save_button.setToolTip("Enregistrer toutes les modifications (Ctrl+S)")
        self.save_button.clicked.connect(self.save_requested)
        foot.addWidget(self.save_icon)
        foot.addWidget(self.save_state)
        foot.addWidget(self.save_button)

        # -- the two tabs, on a line that runs under the whole page
        self.tabs = Choice((("new", "Nouvel export"), ("history", "Historique")), "Exports", icons=TAB_ICONS, tabs=True)
        self.tabs.changed.connect(self._tab_changed)
        tab_row = QFrame()
        tab_row.setObjectName("tabRow")
        tab_line = QHBoxLayout(tab_row)
        tab_line.setContentsMargins(0, 0, 0, 0)
        strip = QFrame()
        strip.setObjectName("tabStrip")
        strip_row = QHBoxLayout(strip)
        strip_row.setContentsMargins(6, 6, 6, 6)
        strip_row.addWidget(self.tabs)
        tab_line.addWidget(strip)
        tab_line.addStretch(1)
        layout.addWidget(tab_row)

        # -- « Nouvel export »: the CVs, then the options
        self.cvs_card = Card()
        self.picker = CvPicker()
        self.picker.changed.connect(self._update)
        self.cvs_card.body.addLayout(_title("CV à exporter", theme.ACCENT_CV, self.picker.count))
        self.cvs_card.body.addWidget(self.picker, 100)

        self.config_card = Card()
        self.config_card.body.addLayout(_title("Options d’export", theme.ACCENT_LOOK))
        cards = QWidget()
        cards.setObjectName("pageBody")
        flow = FlowLayout(cards, spacing=8)
        self.format_boxes: dict[str, FormatCard] = {}
        for key, text in FORMATS:
            card = FormatCard(text, FORMAT_NOTES[key])
            card.setChecked(key == "graphique")  # the CV graphique is the one to make until told otherwise
            card.toggled.connect(self._update)
            flow.addWidget(card)
            self.format_boxes[key] = card
        self.config_card.body.addWidget(_section("Format", cards))
        self.draft = Choice(FINALS, "Type de rendu", FINAL_TIPS)
        self.draft.changed.connect(self._update)
        self.config_card.body.addWidget(_section("Rendu", self.draft))

        # Foldable: the long part. Folded, the banner still says how the checks went; it opens itself on a blocker.
        self.controls_card = Card(
            "Contrôles avant l’export",
            accent=theme.ACCENT_OUT,
            hint="Pour chaque CV choisi : ce qui est faux ou fragile. Seuls les points « bloquants » empêchent "
            "l’export ; le reste est un conseil.",
            nested=True,
            fold=False,
        )
        self.quality = _Controls()
        self.controls_card.body.addWidget(self.quality)
        self._controls_toggle = cast(QPushButton, self.controls_card.toggle)  # a foldable card has one
        self.banner = Banner()
        shell = cast(QVBoxLayout, self.controls_card.layout())
        shell.insertWidget(1, self.banner)  # between the title and the folding part
        self.quality.reported.connect(self._on_report)
        self._sync_banner()
        self.config_card.body.addWidget(self.controls_card)
        self.blockers = QLabel()  # why a final export would be refused, said before the click
        self.blockers.setObjectName("error")
        self.blockers.setWordWrap(True)
        self.blockers.setTextFormat(Qt.TextFormat.PlainText)
        self.blockers.setAccessibleName("Pourquoi l’export final est bloqué")
        self.blockers.hide()
        self.config_card.body.addWidget(self.blockers)

        self.config_card.body.addWidget(_rule())
        self.summary = QLabel()
        self.summary.setObjectName("subTitle")
        self.summary.setWordWrap(True)
        self.summary.setAccessibleName("Ce qui va être créé")
        self.config_card.body.addWidget(self.summary)
        self.unsaved = QWidget()  # shown while there is something unsaved: the export holds it, the files do not
        self.unsaved.setObjectName("pageBody")
        warning = FlowLayout(self.unsaved, spacing=8)
        self.unsaved_text = muted(
            "Vos modifications ne sont pas enregistrées : l’export les contient, les fichiers du CV non."
        )
        self.unsaved_text.setObjectName("rowNote")
        self.unsaved_button = QPushButton("Enregistrer d’abord")
        self.unsaved_button.setObjectName("quiet")
        self.unsaved_button.clicked.connect(self.save_requested)
        warning.addWidget(self.unsaved_text)
        warning.addWidget(self.unsaved_button)
        self.unsaved.hide()
        self.config_card.body.addWidget(self.unsaved)
        self.export_button = QPushButton("Exporter")
        self.export_button.setObjectName("primary")
        self.export_button.setIcon(theme.line_icon("download", "#ffffff"))
        self.export_button.setMinimumHeight(44)
        self.export_button.setToolTip("Créer les fichiers choisis dans le dossier output (les PDF sont vérifiés)")
        self.export_button.clicked.connect(self.export_requested)
        self.config_card.body.addWidget(self.export_button)
        self.reason = QLabel()  # why the button is off
        self.reason.setObjectName("rowNote")
        self.reason.setWordWrap(True)
        self.reason.setAccessibleName("Pourquoi l’export est impossible")
        self.reason.hide()
        self.config_card.body.addWidget(self.reason)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.hide()
        self.config_card.body.addWidget(self.progress)
        self.status = QLabel()  # the last message of the window (« C’est prêt ! … »), here where the click was
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setAccessibleName("État de l’export")
        self.status.hide()
        self.config_card.body.addWidget(self.status)

        self.panels = TwoColumns(self.cvs_card, self.config_card, (6, 4), WIDE_FROM)
        new_tab = QWidget()
        new_tab.setObjectName("pageBody")
        QVBoxLayout(new_tab).addWidget(self.panels)
        new_tab.layout().setContentsMargins(0, 0, 0, 0)  # type: ignore[union-attr]

        # -- « Historique »
        self.files_card = Card()
        self.files_card.body.addLayout(_title("Fichiers exportés", theme.ACCENT_OUT))
        self.history = HistoryPanel()
        self.history.open_requested.connect(self.open_requested)
        self.history.reveal_requested.connect(self.reveal_requested)
        self.files_card.body.addWidget(self.history, 100)
        history_tab = QWidget()
        history_tab.setObjectName("pageBody")
        QVBoxLayout(history_tab).addWidget(self.files_card)
        history_tab.layout().setContentsMargins(0, 0, 0, 0)  # type: ignore[union-attr]

        self.stack = FitStack()
        self.stack.addWidget(new_tab)
        self.stack.addWidget(history_tab)
        layout.addWidget(self.stack)

        self.set_saved(True)
        self.set_cvs(cv_names, note, languages)
        if self.picker.rows:
            first = next(iter(self.picker.rows.values()))
            first.setChecked(True)  # the first CV is the one to export until told otherwise
        self._update()

    # -- tabs
    def _tab_changed(self) -> None:
        self.stack.setCurrentIndex(0 if self.tabs.value() == "new" else 1)

    def show_tab(self, key: str) -> None:
        self.tabs.set_value(key)

    # -- the controls card
    def _on_report(self) -> None:
        blocked = bool(self.quality.found[checks.BLOQUANT])
        if blocked and not self._quality_blocked:
            self._controls_toggle.setChecked(True)  # an export that cannot start is the first thing to show
        self._quality_blocked = blocked
        self._sync_banner()
        self._refresh_button()

    def _sync_banner(self) -> None:
        quality = self.quality
        worst = next((severity for severity in checks.SEVERITIES if quality.found[severity]), "")
        if quality.pending or worst or quality.partial:
            self.banner.set_state(worst or "conseil", quality.summary.text())
        else:
            count = quality.cvs
            self.banner.set_state(
                "ok", f"{count} CV prêt{'s' if count > 1 else ''} à être exporté{'s' if count > 1 else ''}"
            )

    # -- the CVs
    @property
    def cv_rows(self) -> dict:  # a row works like a check box: `isChecked`, `setChecked`, `text`
        return self.picker.rows

    def set_cvs(self, cv_names: Mapping[str, str], note: str = "", languages: Mapping[str, str] | None = None) -> None:
        """List these CVs (a CV was added, renamed, moved or removed): the ticks of the CVs that remain are kept.
        `languages` is the language of each (its badge); `note` says the language on screen and the CVs of the others
        ("" hides it)."""
        self.picker.set_cvs(cv_names, languages, note)

    def select_cvs(self, cv_ids: list[str]) -> None:
        """Tick exactly these CVs (from the library: « Exporter » on a selection)."""
        self.show_tab("new")
        self.picker.select(cv_ids)

    def set_quality(self, states: Mapping[str, str], problems: Mapping[str, str]) -> None:
        """The quality of each CV of the list (`cv_library.quality_state`, and its tooltip)."""
        self.picker.set_quality(states, problems)

    # -- what the user chose
    def selection(self) -> ExportRequest:
        return ExportRequest(
            self.picker.selected(),
            tuple(key for key, _ in FORMATS if self.format_boxes[key].isChecked()),
            self.draft.value() == "final",
        )

    def set_formats(self, keys: Sequence[str]) -> None:
        for key, box in self.format_boxes.items():
            box.setChecked(key in keys)

    def set_final(self, final: bool) -> None:
        self.draft.set_value("final" if final else "brouillon")

    def set_blockers(self, blocked: Sequence[tuple[str, Sequence[str]]]) -> None:
        """[(CV name, reasons)] of the CVs whose final export would be refused (nothing when it is a draft)."""
        lines = [f"« {name} » : {reason}" for name, reasons in blocked for reason in reasons]
        self.blockers.setText("Le rendu final sera refusé :\n• " + "\n• ".join(lines) if lines else "")
        self.blockers.setVisible(bool(lines))
        self._final_blocked = bool(lines)
        self._refresh_button()

    # -- the state of the window, shown here since this page has no bar of its own
    def set_saved(self, saved: bool) -> None:
        self.save_state.setText(SAVED if saved else UNSAVED)
        self.save_state.setProperty("level", "ok" if saved else "warning")
        self.save_icon.setPixmap(theme.severity_icon("ok" if saved else "a_verifier", 20).pixmap(QSize(20, 20)))
        self.save_state.setToolTip(
            "Toutes vos modifications sont dans les fichiers."
            if saved
            else "Vous avez des modifications non enregistrées (Ctrl+S pour les enregistrer)."
        )
        repolish(self.save_state)
        self.save_button.setVisible(not saved)
        self.unsaved.setVisible(not saved)

    def set_status(self, text: str, level: str = "info") -> None:
        self.status.setText(text.strip())
        self.status.setProperty("level", level)
        repolish(self.status)
        self.status.setVisible(bool(text.strip()))

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.progress.setVisible(busy)
        self.save_button.setEnabled(not busy)
        self.unsaved_button.setEnabled(not busy)
        self._refresh_button()

    def _update(self) -> None:
        request = self.selection()
        if not request.cv_ids or not request.formats:
            self.summary.setText("Rien à créer pour l’instant.")
            self.summary.setToolTip("")
        else:
            cvs, formats = len(request.cv_ids), len(request.formats)
            kinds = " et ".join(
                kind for kind, used in (("PDF", bool(request.pdf_jobs)), ("Word", request.word)) if used
            )
            self.summary.setText(f"{request.count} fichier{'s' if request.count > 1 else ''} {kinds} • {cvs} CV")
            self.summary.setToolTip(f"{cvs} CV × {formats} format{'s' if formats > 1 else ''}")
        self._refresh_button()
        self.selection_changed.emit()

    def _refresh_button(self) -> None:
        request = self.selection()
        if self._busy:
            self.export_button.setText("Export en cours…")
            reason = ""
        else:
            self.export_button.setText(
                f"Exporter {request.count} fichier{'s' if request.count > 1 else ''}" if request.count else "Exporter"
            )
            reason = (
                "Cochez au moins un CV pour créer des fichiers."
                if not request.cv_ids
                else "Choisissez au moins un format."
                if not request.formats
                else "Un contrôle bloque cet export : corrigez-le (voir les contrôles ci-dessus)."
                if self._quality_blocked or (request.final and self._final_blocked)
                else ""
            )
        self.export_button.setEnabled(not self._busy and not reason)
        self.reason.setText(reason)
        self.reason.setVisible(bool(reason))

    # -- the files already made
    def set_files(self, files: list[ExportedFile]) -> None:
        self.history.set_files(files)

    @property
    def open_buttons(self) -> list[QPushButton]:
        return self.history.open_buttons
