"""« Optimiser mon CV » (ADR 0021, redesigned in ADR 0025): the analysis starts by itself, the person picks what the page is
for, reads what would change, looks at it, then applies it or not.

Only the layout moves (`density`): no selection, no text. The search (`optimize.LayoutSearch`) prints the CV in the
background and the dialog stays usable: a new choice cancels the search that is no longer wanted, and a result already
found is not computed again. « Appliquer » is the only thing that changes the CV, and Ctrl+Z in the window undoes it.
When the content cannot fit, the dialog says so and gives the ways out; it never cuts anything.
"""

from __future__ import annotations

import copy
import tempfile
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import __version__, checks, coverage, density, diagnose, engine, fill, model, theme
from .exports_page import Choice
from .fill_meter import FillMeter
from .optimize import FLOW_PAGES, LAYOUT_OF, LayoutSearch, theme_text
from .pdf_engine import PdfRenderer, failure_reason
from .preview import FIT_PAGE, FIT_WIDTH, ZOOM_MAX, ZOOM_MIN, Pane
from .widgets import Card, CheckBox, Slider, muted

CUSTOM = "perso"  # the entry of the fill choice that opens the number
GOAL_NOTES = {
    "auto": "Choisit le nombre de pages le plus court qui se lit bien (une ou deux), puis remplit la dernière page "
    "jusqu’au remplissage visé : agrandit le texte et les espaces si la page est vide, les resserre si elle est pleine.",
    "une_page": "Cherche la mise en page la plus aérée qui tient sur une page, sans rien retirer.",
    "deux_pages": "Pareil pour deux pages : n’ajoute pas de page si le CV n’en demande pas.",
    "libre": "Garde le nombre de pages actuel et le remplit au mieux.",
    "lisibilite": "Ne resserre jamais : agrandit le texte et l’interligne tant que les pages actuelles suffisent.",
    "espace": "Ne resserre jamais : élargit les espaces et les marges pour occuper la place qui reste.",
}
CARDS = {  # the four goals shown as cards: key (a goal of `density.GOALS`) -> (title, short line)
    "auto": ("Optimisation automatique", "Recommandé : choisit les pages et remplit au mieux."),
    "une_page": ("Tenir sur une page", "La mise en page la plus aérée qui tient sur une page."),
    "lisibilite": ("Améliorer la lisibilité", "Agrandit le texte et l’interligne sans ajouter de page."),
    "espace": ("Réduire les espaces vides", "Élargit les espaces et les marges pour occuper la place."),
}
PRIORITIES = {  # the ladder of the search: the text first (ADR 0025) or the spaces first (the ladder of before)
    "texte": "Le texte d’abord",
    "espaces": "Les espaces d’abord",
}
STARTING = "Je mesure le CV, quelques secondes…"
ALREADY_GOOD = (
    "Votre CV est déjà bien équilibré : la mise en page actuelle est celle que je choisirais. "
    "Aucune amélioration utile n’a été trouvée."
)
UNAVAILABLE = (
    "L’aperçu PDF est temporairement indisponible dans cet environnement. "
    "Vous pouvez toujours modifier votre CV et analyser son contenu."
)
MEASURE_OFF = "Mesure indisponible pour le moment : la mise en page n’a pas pu être mesurée."
FORMAT_LABELS = {checks.GRAPHIQUE: "CV graphique", checks.ATS: "CV ATS"}
DEBOUNCE_MS = 250  # a click on another card waits this long: a second click right after replaces it
WIDE = 1100  # the width from which before and after sit side by side
# Sizes in logical pixels (what the screen offers after the scale of Windows): never more than the screen gives.
MIN_SIZE = (560, 380)
FIRST_SIZE = (700, 780)
CONTROLS_MIN = 520  # the column of choices, its scroll bar included
PREVIEW_MIN = 340  # the panel shows its two choices one above the other under ~ 600
NARROW = 700  # under this width the actions stack and the intro line goes
SCREEN_MARGIN = 40
CARD_STYLE = (  # a stylesheet of its own: the app's has no « goal card »
    f"QPushButton#goal {{ border: 1px solid {theme.INPUT_LINE}; border-radius: 10px; background: {theme.ABYSS}; "
    f"text-align: left; padding: 0; min-height: 82px; }} QPushButton#goal:hover {{ border-color: {theme.INPUT_HOVER}; }} "
    f"QPushButton#goal:checked {{ border: 2px solid {theme.CYAN}; background: {theme.SURFACE}; }} "
    f"QPushButton#goal:focus {{ border: 2px solid {theme.CYAN}; }} "
    "QPushButton#goal QLabel { background: transparent; }"
)


class Pick(QComboBox):
    """The one-of-a-few choice of the advanced settings, as compact as a list: same calls as `Choice` (`value`,
    `set_value`, `changed`), a few buttons side by side would ask for more width than a small window has."""

    changed = Signal()

    def __init__(self, options: Sequence[tuple[str, str]], name: str) -> None:
        super().__init__()
        self.setAccessibleName(name)
        for key, text in options:
            self.addItem(text, key)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(16)
        self.currentIndexChanged.connect(lambda _i: self.changed.emit())

    def value(self) -> str:
        return str(self.currentData())

    def set_value(self, key: str) -> None:
        self.setCurrentIndex(max(0, self.findData(key)))


def wrapped(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    return label


def fit_size(width: int, height: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """(smallest size, first size) for a screen area of `width` × `height`: each at most what the area gives, so the
    buttons under the choices stay on screen at 1280 × 720 with a 175 % scale as well as on a 4K screen."""
    low = (min(MIN_SIZE[0], width), min(MIN_SIZE[1], height))
    first = tuple(max(low[i], min(FIRST_SIZE[i], (width, height)[i] - SCREEN_MARGIN)) for i in (0, 1))
    return low, (first[0], first[1])


def columns_text(row: Mapping[str, Any]) -> str:
    """« colonne principale 90 %, colonne latérale 83 % · espace restant 14 mm » for a `fill.Fill.as_dict()` (what it has)."""
    names = {"main": "colonne principale", "aside": "colonne latérale"}
    parts = [", ".join(f"{names[c]} {pct} %" for c, pct in row.get("columns_pct", {}).items())]
    if "remaining_mm" in row:
        parts.append(f"espace restant {row['remaining_mm']} mm")
    return " · ".join(part for part in parts if part)


def describe(outcome: density.Outcome) -> str:
    """The result as text: the sentence, then what each format shows before and after."""
    lines = [outcome.message]
    for fmt in outcome.after:
        before, after = outcome.before.get(fmt), outcome.after[fmt]
        if before:
            lines.append(
                f"{FORMAT_LABELS.get(fmt, fmt)} : {before['pages']} page(s), {before['fill_pct']} % occupés avant ; "
                f"{after['pages']} page(s), {after['fill_pct']} % occupés après."
            )
            if detail := columns_text(after):
                lines.append(f"    Après : {detail}.")
    if outcome.suggestions:
        lines.append("")
        lines.append("Pour aller plus loin :")
        lines.extend(f"• {text}" for text in outcome.suggestions)
    return "\n".join(lines)


def nothing_to_improve(outcome: density.Outcome) -> bool:
    """The search found that the page as drawn is the answer: no density to write, no column to move."""
    return outcome.ok and not (outcome.rung or outcome.rung_ats or outcome.column)


def state_sentence(reads: Mapping[str, fill.Fill]) -> str:
    """« Votre CV est rempli à 71 % » (the graphic format when measured, the other one told after it)."""
    if not reads:
        return ""
    first = checks.GRAPHIQUE if checks.GRAPHIQUE in reads else next(iter(reads))
    text = f"Votre CV est rempli à {reads[first].percent} %"
    others = [f"{FORMAT_LABELS[f]} : {r.percent} %" for f, r in reads.items() if f != first]
    return f"{text} ({'; '.join([FORMAT_LABELS[first], *others])})." if others else f"{text}."


def _pt(before: float, after: float) -> tuple[str, str]:
    """The two sizes in points, with a second decimal when one would hide that the text moved."""
    digits = 2 if before != after and f"{before:.1f}" == f"{after:.1f}" else 1
    return (f"{before:.{digits}f} pt".replace(".", ","), f"{after:.{digits}f} pt".replace(".", ","))


def _pages(count: int) -> str:
    return f"{count} page" + ("s" if count > 1 else "")


def comparison(
    outcome: density.Outcome, cv: Mapping[str, Any], theme_css: str = ""
) -> list[tuple[str, list[tuple[str, str, str]]]]:
    """What the optimisation changes, per format: (format, [(what, now, after)]) from the real measures of the search
    (fill, pages) and the text size the density gives. Nothing is ever removed: the last row says so."""
    after_cv = copy.deepcopy(dict(cv))
    density.apply(after_cv, outcome)
    blocks = []
    for fmt, after in outcome.after.items():
        before = outcome.before.get(fmt) or after
        blocks.append(
            (
                FORMAT_LABELS.get(fmt, fmt),
                [
                    ("Remplissage", f"{before['fill_pct']} %", f"{after['fill_pct']} %"),
                    (
                        "Taille du texte",
                        *_pt(
                            checks.effective_text_size(cv, fmt, theme_css),
                            checks.effective_text_size(after_cv, fmt, theme_css),
                        ),
                    ),
                    ("Nombre de pages", _pages(before["pages"]), _pages(after["pages"])),
                    ("Contenu supprimé", "Aucun", "Aucun"),
                ],
            )
        )
    return blocks


class GoalCard(QPushButton):
    """A goal as a card: its title, one line, and the checked look of a choice (an exclusive button)."""

    def __init__(self, key: str, title: str, note: str) -> None:
        super().__init__()
        self.key = key
        self.setObjectName("goal")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(GOAL_NOTES[key])
        self.setAccessibleName(title)
        self.setAccessibleDescription(f"{note} {GOAL_NOTES[key]}")
        column = QVBoxLayout(self)
        column.setContentsMargins(12, 8, 12, 8)
        column.setSpacing(2)
        head = QLabel(title)
        head.setObjectName("subTitle")
        text = muted(note)
        text.setWordWrap(True)
        for label in (head, text):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            column.addWidget(label)


class PreviewPanel(QWidget):
    """The CV before and after, printed by the real engine (the same one as the preview and the export): one format at
    a time, the two sheets side by side or one at a time, the zoom shared. Printed when asked for, never before."""

    def __init__(self, cv_id: str, profile: Mapping[str, Any]) -> None:
        super().__init__()
        self._cv_id, self.profile = cv_id, profile
        self._versions: tuple[Mapping[str, Any], Mapping[str, Any], int] | None = None  # (before, after, page limit)
        self._shown: tuple[Any, ...] = ()
        self._token = 0
        self._jobs: deque[tuple[Pane, Path, Path, int]] = deque()
        self._folder = tempfile.TemporaryDirectory(prefix="seav-avant-apres-", ignore_cleanup_errors=True)
        self.printer = PdfRenderer(self)
        self.printer.finished.connect(self._printed)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        self._bar = QGridLayout()  # the two choices side by side, one above the other in a narrow panel
        self._bar.setHorizontalSpacing(10)
        self._bar.setVerticalSpacing(6)
        self._bar.setColumnStretch(2, 1)
        self._stacked: bool | None = None
        self.format_choice = Choice(tuple(FORMAT_LABELS.items()), "Format de l’aperçu")
        self.format_choice.changed.connect(self.refresh)
        self.mode_choice = Choice(
            (("avant", "Actuel"), ("apres", "Optimisé"), ("cote", "Côte à côte")), "Affichage de l’aperçu"
        )
        self.mode_choice.changed.connect(self._layout_panes)
        column.addLayout(self._bar)
        zoom = QHBoxLayout()  # a second row: the two choices and the zoom do not fit side by side in a narrow panel
        zoom.setSpacing(8)
        zoom.addStretch(1)
        for text, tip, percent in (
            ("Page entière", "Voir la feuille entière", FIT_PAGE),
            ("Largeur", "Ajuster à la largeur", FIT_WIDTH),
        ):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.clicked.connect(lambda _c=False, p=percent: self.set_zoom(p))
            zoom.addWidget(button)
        for text, step in (("−", -1), ("+", 1)):
            button = QPushButton(text)
            button.setAccessibleName("Zoom arrière" if step < 0 else "Zoom avant")
            button.setFixedWidth(40)
            button.clicked.connect(lambda _c=False, s=step: self.zoom_by(s))
            zoom.addWidget(button)
        column.addLayout(zoom)
        panes = QHBoxLayout()
        panes.setSpacing(8)
        self.before = Pane("avant", "visuel", "Actuel", "Actuel")
        self.after = Pane("apres", "visuel", "Optimisé", "Optimisé")
        for pane in (self.before, self.after):
            pane.wheel_zoom.connect(self.zoom_by)
            panes.addWidget(pane, 1)
        column.addLayout(panes, 1)
        self.set_zoom(FIT_PAGE)  # two sheets side by side: the whole sheet, not its width
        self._layout_panes()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        stacked = self.width() < self.format_choice.sizeHint().width() + self.mode_choice.sizeHint().width() + 10
        if stacked == self._stacked:
            return
        self._stacked = stacked
        for choice in (self.format_choice, self.mode_choice):
            self._bar.removeWidget(choice)
        self._bar.addWidget(self.format_choice, 0, 0, Qt.AlignmentFlag.AlignLeft)
        self._bar.addWidget(self.mode_choice, 1 if stacked else 0, 0 if stacked else 1, Qt.AlignmentFlag.AlignLeft)

    @property
    def panes(self) -> tuple[Pane, Pane]:
        return self.before, self.after

    def mode(self) -> str:
        return str(self.mode_choice.value())

    def _layout_panes(self) -> None:
        mode = self.mode()
        self.before.setVisible(mode in ("avant", "cote"))
        self.after.setVisible(mode in ("apres", "cote"))

    def set_versions(
        self, before: Mapping[str, Any], after: Mapping[str, Any], formats: Sequence[str], limit: int
    ) -> None:
        """The two CVs to compare (a new pair is printed at the next `refresh`, an identical one is not printed again)."""
        self._versions = (before, after, limit)
        for fmt, button in self.format_choice.buttons.items():
            button.setVisible(fmt in formats)
        self.format_choice.setVisible(len(formats) > 1)
        if self.format_choice.value() not in formats and formats:
            self.format_choice.set_value(formats[0])

    def refresh(self) -> None:
        if self._versions is None or not self.isVisibleTo(self.window()):
            return
        before, after, limit = self._versions
        fmt = str(self.format_choice.value())
        stamp = (id(before), id(after), fmt)
        if stamp == self._shown:
            return
        self._shown = stamp
        self._token += 1
        for pane, cv in ((self.before, before), (self.after, after)):
            pane.maximum = limit
            pane.reset_to("Impression de l’aperçu…")
            self._print(pane, cv, fmt)

    def _print(self, pane: Pane, cv: Mapping[str, Any], fmt: str) -> None:
        printed = copy.deepcopy(dict(cv))
        printed["max_pages"] = max(int(printed.get("max_pages") or 1), FLOW_PAGES)  # a CV that overflows runs on
        try:
            documents = {"profil": self.profile, "cv": model.normalise_cv(printed)}
            html = Path(self._folder.name) / f"{pane.key}-{self._token}.html"
            html.write_text(engine.render_html(self._cv_id, documents, layout=LAYOUT_OF[fmt]), encoding="utf-8")
        except (ValueError, model.ModelError, OSError) as error:
            pane.fail(str(error), repair=False)
            return
        pdf = html.with_suffix(".pdf")
        self._jobs.append((pane, html, pdf, self._token))
        self.printer.render(html, pdf)

    def _printed(self, success: bool, payload: Any) -> None:
        if not self._jobs:
            return
        pane, html, pdf, token = self._jobs.popleft()
        html.unlink(missing_ok=True)
        if token != self._token:  # another version was asked for meanwhile: this one is not shown
            pdf.unlink(missing_ok=True)
            return
        if not success:
            pane.fail(str(payload), repair=False)
            return
        try:
            pane.show_pdf(pdf, engine.count_pdf_pages(pdf), self._cv_id)
        except Exception as error:  # noqa: BLE001 - a damaged PDF is told in the pane
            pane.fail(f"Le PDF de l’aperçu est illisible : {error}", repair=False)

    def set_zoom(self, percent: int) -> None:
        for pane in self.panes:
            pane.zoom = percent
            pane.apply_zoom()  # the PDF is opened again at the new size: nothing is printed again

    def zoom_by(self, step: int) -> None:
        now = self.before.zoom
        self.set_zoom(min(ZOOM_MAX, max(ZOOM_MIN, (now if now > 0 else 100) + 10 * step)))

    def release(self) -> None:
        """Stop printing and free the viewers and the files (a viewer on a file keeps it open on Windows)."""
        self._token += 1
        self._jobs.clear()
        self.printer.close()
        for pane in self.panes:
            pane.release()
        self._folder.cleanup()


class OptimizeDialog(QDialog):
    def __init__(
        self,
        cv_id: str,
        cv_name: str,
        profile: Mapping[str, Any],
        cv: Mapping[str, Any],
        shown: Sequence[str],
        parent: QWidget | None = None,
        add: Callable[[list[dict[str, Any]]], tuple[Mapping[str, Any], Mapping[str, Any]]] | None = None,
    ) -> None:
        """`add(picks)` puts library items into the CV (the window's job) and returns the new (profile, cv) to measure
        again; without it no suggestion is offered. `shown`: the formats the person looks at (the first one opens the
        preview); both are optimised, each on its own."""
        super().__init__(parent)
        self._cv_id, self._cv_name, self._profile, self._cv = cv_id, cv_name, profile, cv
        self._add = add
        self._picks: list[dict[str, Any]] = []
        self.outcome: density.Outcome | None = None  # what the window applies: set when there is something to apply
        self._shown_outcome: density.Outcome | None = None  # what is on screen (it may have nothing to apply)
        self._search: LayoutSearch | None = None
        self._results: dict[tuple[Any, ...], density.Outcome] = {}  # a result found is never computed again
        self._current: dict[str, fill.Fill] = {}  # the CV as it is, per format
        self._failed: density.Outcome | None = None  # the search that the print engine could not make
        self._started = False
        self._narrow: bool | None = None
        self._theme = theme_text()
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(DEBOUNCE_MS)
        self._debounce.timeout.connect(self._analyse)
        self.setWindowTitle("Optimiser mon CV")
        self.setModal(True)
        self.setStyleSheet(CARD_STYLE)
        self._first_size = FIRST_SIZE
        self._fit(*self._available())
        outer = QVBoxLayout(self)  # the choices scroll beside the preview; the actions stay in view under both
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QHBoxLayout()
        body.setSpacing(0)
        self.choices = QScrollArea()
        self.choices.setWidgetResizable(True)
        self.choices.setFrameShape(QScrollArea.Shape.NoFrame)
        self.choices.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.choices.setMinimumWidth(CONTROLS_MIN)
        self.controls = QWidget()
        self.choices.setWidget(self.controls)
        body.addWidget(self.choices, 1)
        outer.addLayout(body, 1)
        layout = QVBoxLayout(self.controls)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(10)
        heading = QLabel("Optimiser mon CV")
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        self.subtitle = muted("")
        layout.addWidget(self.subtitle)
        self.intro = muted(
            "Seuls les espaces, l’interligne, les marges et la taille du texte changent. Aucun élément n’est retiré, "
            "aucun texte n’est raccourci ni modifié."
        )
        heading.setToolTip(self.intro.text())  # still there when a small window hides the line
        layout.addWidget(self.intro)
        # the progress of the analysis: a bar that moves, what is being measured, and a way to stop
        self.progress_row = QWidget()
        row = QGridLayout(self.progress_row)  # the bar and the stop button, what is measured under them
        row.setContentsMargins(0, 0, 0, 0)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        self.bar.setAccessibleName("Analyse en cours")
        self.progress_label = QLabel(STARTING)
        self.progress_label.setObjectName("fillText")
        self.progress_label.setWordWrap(True)
        self.stop_button = QPushButton("Arrêter l’analyse")
        self.stop_button.clicked.connect(self.stop)
        row.addWidget(self.bar, 0, 0)
        row.addWidget(self.stop_button, 0, 1)
        row.addWidget(self.progress_label, 1, 0, 1, 2)
        row.setColumnStretch(0, 1)
        self.progress_row.hide()
        layout.addWidget(self.progress_row)
        # 1 — the state of the CV now
        state = Card("État actuel")
        self.state_text = QLabel("Mesure de votre CV…")
        self.state_text.setObjectName("subTitle")
        self.state_text.setWordWrap(True)
        self.meter = FillMeter()
        self.problems = muted("")
        self.problems.setWordWrap(True)
        for widget in (self.state_text, self.meter, self.problems):
            state.body.addWidget(widget)
        layout.addWidget(state)
        # the print engine cannot measure: never a blank wait, a message and what can still be done
        self.failure = Card("Aperçu indisponible")
        self.failure_text = QLabel(UNAVAILABLE)
        self.failure_text.setWordWrap(True)
        self.failure_details = QLabel()
        self.failure_details.setWordWrap(True)
        self.failure_details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.failure_details.hide()
        self.failure.body.addWidget(self.failure_text)
        self.failure.body.addWidget(self.failure_details)
        actions = QGridLayout()
        for index, (text, handler) in enumerate(
            (
                ("Réessayer", self.retry),
                ("Continuer sans aperçu", self.continue_without_preview),
                ("Analyser le contenu seulement", self.analyse_content_only),
                ("Afficher les détails techniques", self.toggle_details),
                ("Copier le diagnostic", self.copy_diagnostic),
            )
        ):
            button = QPushButton(text)
            button.clicked.connect(handler)
            actions.addWidget(button, index, 0)
        self.failure.body.addLayout(actions)
        self.failure.hide()
        layout.addWidget(self.failure)
        # 2 — what the page is for
        goals = Card("Objectif")
        self.cards: dict[str, GoalCard] = {}
        grid = QGridLayout()
        grid.setSpacing(8)
        for index, (key, (title, note)) in enumerate(CARDS.items()):
            card = GoalCard(key, title, note)
            card.clicked.connect(lambda _c=False, k=key: self._card_clicked(k))
            self.cards[key] = card
            grid.addWidget(card, index // 2, index % 2)
        goals.body.addLayout(grid)
        layout.addWidget(goals)
        # 3 — what would change
        self.compare_card = Card("Avant / après")
        self.compare_grid = QGridLayout()
        self.compare_grid.setHorizontalSpacing(18)
        self.compare_grid.setVerticalSpacing(4)
        self.compare_card.body.addLayout(self.compare_grid)
        self.verdict = QLabel()
        self.verdict.setWordWrap(True)
        self.verdict.setTextFormat(Qt.TextFormat.PlainText)
        self.compare_card.body.addWidget(self.verdict)
        self.compare_card.hide()
        layout.addWidget(self.compare_card)
        # the library items that would fill what is left
        self.offer = Card("Compléter mon CV")
        self.offer.body.addWidget(
            muted("Éléments de votre bibliothèque que vous pourriez ajouter (rien n’est ajouté sans votre accord) :")
        )
        self.suggestions = QListWidget()
        self.suggestions.setAccessibleName("Éléments que vous pourriez ajouter")
        self.suggestions.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.suggestions.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.suggestions.setMinimumHeight(90)
        self.suggestions.setMaximumHeight(130)
        self.suggestions.setStyleSheet(
            f"QListWidget {{ background: {theme.ABYSS}; border: 1px solid {theme.INPUT_LINE}; border-radius: 8px; "
            f"padding: 4px; }} QListWidget::item {{ color: {theme.TEXT}; padding: 3px 2px; }}"
        )
        self.offer.body.addWidget(self.suggestions)
        self.add_button = QPushButton("Ajouter et mesurer à nouveau")
        self.add_button.clicked.connect(self.add_selected)
        self.offer.body.addWidget(self.add_button)
        self.offer.hide()
        layout.addWidget(self.offer)
        # 4 — the advanced settings, closed until asked
        self.advanced = Card("Paramètres avancés", fold=False)
        self.legacy_goal = QComboBox()
        self.legacy_goal.setAccessibleName("Objectif précis")
        self.legacy_goal.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.legacy_goal.setMinimumContentsLength(16)
        for key, text in density.GOALS.items():
            self.legacy_goal.addItem(text, key)
            self.legacy_goal.setItemData(self.legacy_goal.count() - 1, GOAL_NOTES[key], Qt.ItemDataRole.ToolTipRole)
        self.legacy_goal.currentIndexChanged.connect(self._legacy_changed)
        self.advanced.body.addWidget(wrapped("Objectif précis"))
        self.advanced.body.addWidget(self.legacy_goal)
        self.advanced.body.addWidget(wrapped("Remplissage visé de la dernière page"))
        self.target_choice = Pick(
            (
                *((key, f"{name} · {value} %") for key, (name, value) in density.TARGETS.items()),
                (CUSTOM, "Personnalisé"),
            ),
            "Remplissage visé de la dernière page",
        )
        self.target_choice.changed.connect(self._target_chosen)
        self.advanced.body.addWidget(self.target_choice)
        self.target_custom = QWidget()
        custom = QHBoxLayout(self.target_custom)
        custom.setContentsMargins(0, 0, 0, 0)
        self.target_slider = Slider()
        self.target_slider.setRange(density.TARGET_MIN, density.TARGET_MAX)
        self.target_slider.setAccessibleName("Remplissage visé, en pourcentage")
        self.target_label = QLabel()
        self.target_slider.valueChanged.connect(lambda number: self.target_label.setText(f"{number} %"))
        self.target_slider.valueChanged.connect(
            lambda _n: self._changed() if self.target_choice.value() == CUSTOM else None
        )
        custom.addWidget(self.target_slider, 1)
        custom.addWidget(self.target_label)
        self.advanced.body.addWidget(self.target_custom)
        self.advanced.body.addWidget(wrapped("Priorité"))
        self.priority_choice = Pick(tuple(PRIORITIES.items()), "Priorité de l’optimisation")
        self.priority_choice.changed.connect(self._changed)
        self.advanced.body.addWidget(self.priority_choice)
        self.advanced.body.addWidget(wrapped("Taille du texte courant : minimum et maximum"))
        limits = QGridLayout()
        self.min_pt, self.max_pt = self._pt_spin("minimum"), self._pt_spin("maximum")
        reset = QPushButton("Rétablir")
        reset.setToolTip("Revient aux limites automatiques.")
        reset.clicked.connect(self.reset_limits)
        for column, part in enumerate((QLabel("Min."), self.min_pt, QLabel("Max."), self.max_pt)):
            limits.addWidget(part, 0, column)
        limits.addWidget(reset, 1, 0, 1, 4, Qt.AlignmentFlag.AlignLeft)
        limits.setColumnStretch(4, 1)
        self.advanced.body.addLayout(limits)
        self.limits_note = muted("")
        self.limits_note.setWordWrap(True)
        self.advanced.body.addWidget(self.limits_note)
        self.advanced.body.addWidget(wrapped("Formats optimisés, chacun pour lui-même"))
        formats = QHBoxLayout()
        self.format_boxes: dict[str, CheckBox] = {}
        for fmt, text in FORMAT_LABELS.items():
            box = CheckBox(text)
            box.setChecked(True)
            box.toggled.connect(self._formats_changed)
            self.format_boxes[fmt] = box
            formats.addWidget(box)
        formats.addStretch(1)
        self.advanced.body.addLayout(formats)
        self._show_target(density.target_of((cv.get("apparence") or {}).get("densite")))
        layout.addWidget(self.advanced)
        layout.addStretch(1)
        # 5 — the actions
        footer = QVBoxLayout()
        footer.setContentsMargins(20, 8, 20, 14)
        footer.setSpacing(8)
        self.replace_note = muted("")
        self.replace_note.setWordWrap(True)
        footer.addWidget(self.replace_note)
        self.buttons = QGridLayout()  # one row when it fits, the main action alone above the others when it does not
        self.buttons.setHorizontalSpacing(8)
        self.buttons.setVerticalSpacing(6)
        self.cancel_button = QPushButton("Annuler")
        self.cancel_button.clicked.connect(self.reject)
        self.preview_button = QPushButton("Voir l’aperçu")
        self.preview_button.setCheckable(True)
        self.preview_button.setEnabled(False)
        self.preview_button.toggled.connect(self._preview_toggled)
        self.apply_button = QPushButton("Appliquer les améliorations")
        self.apply_button.setObjectName("primary")
        self.apply_button.setDefault(True)
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self.accept)
        footer.addLayout(self.buttons)
        outer.addLayout(footer)
        self.preview = PreviewPanel(cv_id, profile)
        self.preview.hide()
        self.preview.setMinimumWidth(PREVIEW_MIN)
        body.addWidget(self.preview, 1)
        self._reflow()
        self.preview.format_choice.set_value(shown[0] if shown and shown[0] in FORMAT_LABELS else checks.GRAPHIQUE)
        self.cards["auto"].setChecked(True)
        self._formats_changed()

    # -- the size
    def _available(self) -> tuple[int, int]:
        """What the screen of the dialog offers (logical pixels, without the taskbar)."""
        screen = self.screen() or QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen else None
        return (area.width(), area.height()) if area else (1280, 720)

    def _fit(self, width: int, height: int) -> None:
        """Smallest and first size for a screen area (a new screen or scale: called again)."""
        low, self._first_size = fit_size(width, height)
        self.setMinimumSize(*low)
        self.resize(*self._first_size)

    def _reflow(self) -> None:
        """Short or narrow: the intro line goes and the actions stack, so that the buttons never leave the screen."""
        narrow = self.width() < NARROW
        self.intro.setVisible(self.height() >= 560 and not narrow)
        if narrow == self._narrow:
            return
        self._narrow = narrow
        for button in (self.cancel_button, self.preview_button, self.apply_button):
            self.buttons.removeWidget(button)
        if narrow:
            self.buttons.addWidget(self.apply_button, 0, 0, 1, 2)
            self.buttons.addWidget(self.cancel_button, 1, 0)
            self.buttons.addWidget(self.preview_button, 1, 1)
        else:
            self.buttons.addWidget(self.cancel_button, 0, 0)
            self.buttons.addWidget(self.preview_button, 0, 2)
            self.buttons.addWidget(self.apply_button, 0, 3)
        for column, stretch in enumerate((1, 1, 0, 0) if narrow else (0, 1, 0, 0)):
            self.buttons.setColumnStretch(column, stretch)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._reflow()

    # -- what is chosen
    def goal(self) -> str:
        return str(self.legacy_goal.currentData())

    def classic(self) -> bool:
        return self.priority_choice.value() == "espaces"

    def target(self) -> int:
        return self.target_slider.value()

    def formats(self) -> list[str]:
        return [fmt for fmt, box in self.format_boxes.items() if box.isChecked()] or [checks.GRAPHIQUE]

    def _pt_spin(self, which: str) -> QDoubleSpinBox:
        """A text size limit in points; 0 is « automatique » (the limits the search computes by itself)."""
        spin = QDoubleSpinBox()
        spin.setRange(0, 16)
        spin.setSingleStep(0.5)
        spin.setDecimals(1)
        spin.setSuffix(" pt")
        spin.setSpecialValueText("Auto")
        spin.setAccessibleName(f"Taille du texte {which}, en points")
        spin.valueChanged.connect(lambda _v: self._limits_changed())
        return spin

    def _limits_changed(self) -> None:
        low, high = self.limits()
        base = checks.effective_sizes(self._cv, self.formats()[0], self._theme)["texte"]
        self.limits_note.setText(
            f"Le texte du CV mesure {base:g} pt avant optimisation (réglages du modèle, du thème et de la densité "
            "du CV) ; « Auto » garde les limites calculées par la recherche."
            + (" Le minimum doit rester inférieur au maximum." if low and high and low >= high else "")
        )
        self._changed()

    def reset_limits(self) -> None:
        self.min_pt.setValue(0)
        self.max_pt.setValue(0)

    def limits(self) -> tuple[float | None, float | None]:
        return (self.min_pt.value() or None, self.max_pt.value() or None)

    def key(self) -> tuple[Any, ...]:
        return (self.goal(), self.target(), tuple(self.formats()), self.classic(), self.limits())

    def _show_target(self, value: int) -> None:
        """Put the fill of the CV (or a preset) in the choice: a preset when it is one, else the number."""
        self.target_slider.setValue(value)
        self.target_choice.set_value(
            next((key for key, (_name, number) in density.TARGETS.items() if number == value), CUSTOM)
        )
        self._target_chosen()

    def _target_chosen(self) -> None:
        key = self.target_choice.value()
        if key in density.TARGETS:
            self.target_slider.setValue(density.TARGETS[key][1])
        self.target_custom.setVisible(key == CUSTOM)
        self._changed()

    def _card_clicked(self, key: str) -> None:
        self.legacy_goal.setCurrentIndex(self.legacy_goal.findData(key))  # one goal at a time: the combo is the truth
        self._sync_cards()
        self._changed()  # even the same card again: it starts a search that was stopped

    def _legacy_changed(self) -> None:
        self._sync_cards()
        self._changed()

    def _sync_cards(self) -> None:
        for key, card in self.cards.items():
            card.setChecked(key == self.goal())

    def _formats_changed(self) -> None:
        names = " et ".join(FORMAT_LABELS[f].removeprefix("CV ") for f in self.formats())
        self.subtitle.setText(f"{self._cv_name} · CV {names}")
        self._changed()

    def _changed(self) -> None:
        """Something that decides the search changed: measure again after a short pause (and never before the dialog is
        open, or while the choices are being set up)."""
        if self._started:
            self._debounce.start()

    # -- the analysis
    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 - Qt name
        super().showEvent(event)
        if not self._started:
            self.start()

    def start(self) -> None:
        """Begin the analysis of what is chosen (the dialog does it by itself when it opens)."""
        self._started = True
        self._analyse()

    def _stop_search(self) -> None:
        search, self._search = self._search, None
        if search is not None:
            search.cancel()  # its `done` comes back here, and is ignored: it is no longer the wanted one
            search.deleteLater()

    def stop(self) -> None:
        """« Arrêter l’analyse »: nothing is measured until another choice (or the same card) is made."""
        self._debounce.stop()
        self._stop_search()
        self._busy(False)
        self._clear()
        self.progress_label.setText("Analyse arrêtée. Choisissez un objectif pour la relancer.")
        self.progress_row.show()
        self.bar.hide()
        self.stop_button.hide()

    def _busy(self, on: bool, text: str = STARTING) -> None:
        self.progress_row.setVisible(on)
        self.bar.setVisible(True)
        self.stop_button.setVisible(True)
        self.progress_label.setText(text)

    def _clear(self) -> None:
        """Nothing to apply while a result is being searched (the figures of the CV as it is stay)."""
        self.outcome = self._shown_outcome = None
        self.apply_button.setEnabled(False)
        self.preview_button.setEnabled(False)
        self.compare_card.hide()
        self.offer.hide()
        self.replace_note.clear()

    def _analyse(self) -> None:
        key = self.key()
        self._stop_search()
        if key in self._results:
            self._busy(False)
            self._show(self._results[key])
            return
        self._clear()
        self.failure.hide()
        self._failed = None
        self.meter.show()
        low, high = self.limits()
        try:
            search = LayoutSearch(
                self._cv_id,
                self._profile,
                self._cv,
                self.goal(),
                self.formats(),
                self,
                target=self.target(),
                classic=self.classic(),
                min_pt=low,
                max_pt=high,
            )
        except ValueError as error:
            self._busy(False)
            self._say(str(error))
            return
        self._search = search
        search.progress.connect(lambda text, s=search: self._progress(text, s))
        search.baseline.connect(lambda reads, s=search: self._baseline(reads, s))
        search.done.connect(lambda outcome, s=search, k=key: self._done(outcome, s, k))
        self._busy(True)
        search.start()

    def _progress(self, text: str, search: LayoutSearch) -> None:
        if search is self._search:
            self.progress_label.setText(text)

    def _baseline(self, reads: Mapping[str, fill.Fill], search: LayoutSearch) -> None:
        if search is not self._search:
            return
        self._current.update(reads)
        self._show_state()

    def _done(self, outcome: density.Outcome, search: LayoutSearch, key: tuple[Any, ...]) -> None:
        if search is not self._search:  # an old search that was cancelled
            return
        self._search = None
        search.deleteLater()
        self._busy(False)
        if not outcome.ok and not outcome.after and failure_reason(outcome.message):
            self._fail(outcome)  # the engine, not the CV: told apart, and never kept as a result
            return
        if outcome.ok or outcome.after:  # a clean answer, even « does not fit »; an engine failure is asked again
            self._results[key] = outcome
        self._show(outcome)

    # -- when the print engine cannot measure
    def _fail(self, outcome: density.Outcome) -> None:
        self._failed = outcome
        self._clear()
        self.meter.hide()
        self.state_text.setText(MEASURE_OFF)
        self.failure.show()
        self.failure_details.setText(self._diagnostic(outcome))
        self.analyse_content_only()

    def _diagnostic(self, outcome: density.Outcome) -> str:
        return (
            f"SeaV {__version__} — {failure_reason(outcome.message) or 'render_failed'}\n"
            f"Formats : {', '.join(self.formats())}\n{outcome.message}"
        )

    def retry(self) -> None:
        self._debounce.stop()
        self._analyse()

    def continue_without_preview(self) -> None:
        """Keep editing: no measure, no preview; the content analysis stays."""
        self.failure.hide()
        self.preview_button.setEnabled(False)
        self.preview.hide()
        self.state_text.setText("Sans aperçu : la mise en page n’est pas mesurée, le contenu reste analysable.")

    def toggle_details(self) -> None:
        self.failure_details.setVisible(not self.failure_details.isVisible())

    def copy_diagnostic(self) -> None:
        if self._failed is not None:
            QGuiApplication.clipboard().setText(self._diagnostic(self._failed))

    def analyse_content_only(self) -> None:
        """What can be said without a print: the content and the settings (no word about a full or an empty page)."""
        found: list[str] = []
        for fmt in self.formats():
            issues = [
                *diagnose.of_format(self._cv, fmt, None, self._theme, self.target()),
                *diagnose.content(self._profile, self._cv, fmt, room=None),
            ]
            suffix = f" ({FORMAT_LABELS[fmt]})" if len(self.formats()) > 1 else ""
            found += [f"{i.title}{suffix}" for i in diagnose.ordered(issues) if i.severity != diagnose.SUGGESTION]
        if diagnose.is_empty(self._profile, self._cv, self.formats()[0]):
            found.insert(0, diagnose.EMPTY_MESSAGE)
        self.problems.setText(
            "Points à améliorer (sans mesure de la page) :\n" + "\n".join(f"• {t}" for t in dict.fromkeys(found))
            if found
            else "Aucun problème de contenu détecté (la mise en page n’a pas pu être mesurée)."
        )

    # -- what is on screen
    def _show_state(self) -> None:
        reads = {fmt: self._current[fmt] for fmt in self.formats() if fmt in self._current}
        self.state_text.setText(state_sentence(reads) or "Mesure de votre CV…")
        self.meter.show_fills([(FORMAT_LABELS[fmt], read) for fmt, read in reads.items()] or [("", None)])
        found: list[str] = []
        for fmt, read in reads.items():
            issues = diagnose.of_format(self._cv, fmt, read, self._theme, self.target())
            suffix = f" ({FORMAT_LABELS[fmt]})" if len(reads) > 1 else ""
            found += [
                f"{issue.title}{suffix}" for issue in diagnose.ordered(issues) if issue.severity != diagnose.SUGGESTION
            ]
        self.problems.setText(
            "Points à améliorer :\n" + "\n".join(f"• {text}" for text in dict.fromkeys(found))
            if found
            else "Aucun problème de mise en page détecté."
        )

    def _say(self, text: str) -> None:
        self.verdict.setText(text)
        self.compare_card.show()
        self._clear_grid()

    def _clear_grid(self) -> None:
        while item := self.compare_grid.takeAt(0):
            if widget := item.widget():
                widget.deleteLater()

    def _show(self, outcome: density.Outcome) -> None:
        self._shown_outcome = outcome
        self._show_state()
        self._clear_grid()
        self.compare_card.show()
        self.compare_card.setToolTip(describe(outcome))
        if not outcome.ok:
            self.verdict.setText(describe(outcome))
            self.outcome = None
            self.apply_button.setEnabled(False)
            self.preview_button.setEnabled(False)
            self.offer.hide()
            self.replace_note.clear()
            return
        row = 0
        for column, head_text in enumerate(("", "Actuel", "Optimisé")):
            head = QLabel(head_text)
            head.setObjectName("fillText")
            self.compare_grid.addWidget(head, row, column)
        for name, rows in comparison(outcome, self._cv, self._theme):
            row += 1
            title = QLabel(name)
            title.setObjectName("subTitle")
            self.compare_grid.addWidget(title, row, 0, 1, 3)
            for what, before, after in rows:
                row += 1
                for column, text in enumerate((what, before, after)):
                    label = QLabel(text)
                    label.setTextFormat(Qt.TextFormat.PlainText)
                    if column == 2 and after != before:
                        label.setStyleSheet(f"color: {theme.SUCCESS}; font-weight: 600;")
                    self.compare_grid.addWidget(label, row, column)
        better = not nothing_to_improve(outcome)
        self.verdict.setText(outcome.message if better else ALREADY_GOOD)
        self.outcome = outcome if better else None
        self.apply_button.setEnabled(better)
        self.preview_button.setEnabled(True)
        found = density.replaced(self._cv, outcome.goal) if better else []
        self.replace_note.setText(
            f"« Appliquer les améliorations » remplace {' et '.join(found)} (Ctrl+Z pour revenir)." if found else ""
        )
        self._offer(outcome)
        if self.preview_button.isChecked():
            self._prepare_preview()

    def _offer(self, outcome: density.Outcome) -> None:
        """List what the library could add when the CV stays emptier than aimed at; each item is ticked by the person."""
        self.suggestions.clear()
        rooms = [row.get("remaining_mm", 0) for row in outcome.after.values()]
        if self._add is None or not outcome.ok or not rooms or min(rooms) < coverage.ROOM_HINT_MM:
            self.offer.hide()
            return
        fmt = next(iter(outcome.after))
        found = coverage.suggest(self._profile, self._cv, fmt, min(rooms))
        self._picks = found["items"]
        for row in self._picks:
            where = f"{row['parent_label']} : " if row.get("parent_label") else ""
            text = f"{coverage.RUBRICS[row['rubric']]} — {where}{row['label']}"
            if row.get("impact_pct"):
                text += f" (+{row['impact_pct']} %)"
            item = QListWidgetItem(text if row.get("fits", True) else f"{text} (risque de déborder)")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.suggestions.addItem(item)
        self.offer.setVisible(bool(self._picks))

    def add_selected(self) -> None:
        """Add the ticked items to the CV (never any other), then measure again: the new items change the fill."""
        ticked = [
            row
            for index, row in enumerate(self._picks)
            if self.suggestions.item(index).checkState() == Qt.CheckState.Checked
        ]
        if not ticked or self._add is None or self._search is not None:
            return
        self._profile, self._cv = self._add(ticked)
        self.preview.profile = self._profile
        self._results.clear()  # the CV is not the one these results were found for
        self._current.clear()
        self.offer.hide()
        self.start()

    # -- the preview
    def _preview_toggled(self, on: bool) -> None:
        self.preview_button.setText("Masquer l’aperçu" if on else "Voir l’aperçu")
        self.preview.setVisible(on)
        room = self._available()[0] - SCREEN_MARGIN
        both = room >= CONTROLS_MIN + PREVIEW_MIN
        self.choices.setVisible(not on or both)  # when only one fits, the button brings the choices back
        if on:
            if both:
                self.resize(max(self.width(), min(1280, room)), self.height())
            self.preview.mode_choice.set_value("cote" if self.width() >= WIDE else "apres")
            self._prepare_preview()
        else:
            self.resize(self._first_size[0], self.height())

    def _prepare_preview(self) -> None:
        outcome = self._shown_outcome
        if outcome is None or not outcome.ok:
            return
        after = copy.deepcopy(dict(self._cv))
        density.apply(after, outcome)
        self.preview.set_versions(self._cv, after, self.formats(), int(after.get("max_pages") or 1))
        self.preview.refresh()

    def done(self, result: int) -> None:
        """Whatever closes the dialog (Appliquer, Annuler, Échap): the search stops and the viewers are freed."""
        self._debounce.stop()
        self._stop_search()
        self.preview.release()
        super().done(result)
