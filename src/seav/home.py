"""The "Accueil" space: useful actions, recent CVs, what to check, and how far the CV is, one button per step."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .progress import Step, percentage
from .widgets import Card, ElidedLabel, FlowLayout, ResponsiveGrid, muted, repolish

STEP_MIN_WIDTH = 330  # px: the narrowest step card; the steps take as many columns as fit, up to STEP_MAX_COLUMNS
STEP_MAX_COLUMNS = 4
STEP_GAP = 10
MAX_RECENT = 4  # CVs listed in "CV récents"
RING = 104
FIRST_VISIT = (
    "Commençons par vous : "
    "on construit votre CV pas à pas, tranquillement. Tout reste sur votre ordinateur, rien n’est envoyé nulle part."
)


CLEANUP_TEXT = (
    "Certains éléments sont identiques, mot pour mot, aux exemples fournis avec SeaV. Rien n’est retiré tout seul : "
    "vous voyez la liste, vous choisissez, et une copie de vos fichiers est faite avant."
)
UNDER_WAY = "Votre CV prend forme : voyez ci-dessous ce qu’il reste à faire."
COMPLETE = "Votre profil est complet : vous pouvez créer votre PDF."
NO_CV = "Aucun CV pour l’instant."
ALL_GOOD = "Rien ne demande votre attention."

HOME_QSS = f"""
QPushButton#recentRow {{ background: rgba(8, 45, 77, 205); border: 1px solid #2a6285; border-radius: 12px;
    padding: 0; min-height: 52px; text-align: left; }}
QPushButton#recentRow:hover {{ background: #0e3a5c; border-color: #2f7396; }}
QPushButton#recentRow:focus {{ border: 2px solid {theme.CYAN}; }}
QPushButton#recentRow QLabel#recentName {{ font-size: 15px; font-weight: 700; color: {theme.TEXT}; }}
QLabel#badge {{ background: rgba(6, 63, 102, 235); border: 1px solid #13caed; border-radius: 9px;
    padding: 1px 8px; font-size: 12px; font-weight: 700; color: #27dcff; }}
QFrame#attentionRow {{ background: rgba(8, 45, 77, 205); border: 1px solid #2a6285; border-radius: 12px; }}
"""


@dataclass(frozen=True)
class RecentCv:
    """One line of "CV récents": the window writes `detail` (e.g. "Français · modifié il y a 2 jours")."""

    cv_id: str
    name: str
    detail: str
    badge: str = ""  # a short word on the right ("IA", "Unique"), or nothing


@dataclass(frozen=True)
class Attention:
    """One line of "À vérifier": `text` says what, `target` is where "Voir" leads (the window routes it)."""

    text: str  # e.g. "3 éléments à confirmer"
    target: str  # "confirmations", "translations", "quality" or "examples"
    count: int  # how many there are; an entry with nothing to check (0 or less) is not shown


def greeting(name: str) -> str:
    """ "Bonjour Camille !" from a full name, or the welcome of the application when there is no usable name."""
    first = name.split()[0] if name.split() else ""
    return f"Bonjour {first} !" if first else f"Bienvenue dans {theme.APP_NAME} !"


def summary(steps: list[Step]) -> str:
    done = sum(step.done for step in steps)
    left = len(steps) - done
    if not left:
        return COMPLETE
    return f"{done} étape{'s' if done > 1 else ''} sur {len(steps)} : il en reste {left}."


def _clear(box: QVBoxLayout) -> None:
    while box.count():
        item = box.takeAt(0)
        if item is not None and (widget := item.widget()):
            widget.hide()
            widget.deleteLater()


class ProgressRing(QWidget):
    """A ring that fills up with the percentage, the number in its middle."""

    def __init__(self) -> None:
        super().__init__()
        self.percent = 0
        self.setFixedSize(RING, RING)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.value = QLabel("0 %")
        self.value.setObjectName("ringValue")
        self.value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.value)

    def set_percent(self, percent: int) -> None:
        self.percent = percent
        self.value.setText(f"{percent} %")
        self.setAccessibleName(f"Progression du profil : {percent} %")
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = 11
        box = QRectF(self.rect()).adjusted(width, width, -width, -width)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#12405c"), width))
        painter.drawEllipse(box)
        if self.percent:
            color = QColor(theme.SUCCESS if self.percent >= 100 else theme.CYAN)
            painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(box, 90 * 16, -round(360 * 16 * self.percent / 100))


class _RowButton(QPushButton):
    """A button that holds a row of labels: measured from what it holds, and its labels never take the click."""

    def finish(self) -> None:
        self.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred
        )  # the buttons of a row are as tall as the tallest
        for label in self.findChildren(QLabel):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        repolish(self)

    # a button measures itself from its text: this one is measured from what it holds
    def sizeHint(self) -> QSize:
        layout = self.layout()
        return layout.totalSizeHint() if layout is not None else super().sizeHint()

    def minimumSizeHint(self) -> QSize:
        layout = self.layout()
        return layout.totalMinimumSize() if layout is not None else super().minimumSizeHint()


class StepCard(_RowButton):
    """A step as a button: a tick or an empty ring, its title, what is missing, and an arrow."""

    def __init__(self, step: Step) -> None:
        super().__init__()
        self.step = step
        self.setObjectName("step")
        self.setProperty("done", step.done)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{step.title} : {'fait' if step.done else 'à faire'}")
        self.setAccessibleDescription(step.hint)
        self.setToolTip("Aller à l’endroit où compléter cette étape" if not step.done else "Revoir cette étape")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(12)
        icon = QLabel()
        icon.setPixmap(theme.check_icon(step.done, 26).pixmap(QSize(26, 26)))
        texts = QVBoxLayout()
        texts.setSpacing(1)
        title = QLabel(step.title)
        title.setObjectName("stepTitle")
        title.setWordWrap(True)
        texts.addWidget(title)
        texts.addWidget(muted(step.hint))
        arrow = QLabel("›")
        arrow.setObjectName("subTitle")
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(texts, 1)
        row.addWidget(arrow, 0, Qt.AlignmentFlag.AlignVCenter)
        self.finish()


class RecentRow(_RowButton):
    """A recent CV as a button: its name, what the window says about it, a badge if there is one, and an arrow."""

    def __init__(self, entry: RecentCv) -> None:
        super().__init__()
        self.entry = entry
        self.setObjectName("recentRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"Ouvrir le CV {entry.name}")
        self.setAccessibleDescription(" · ".join(part for part in (entry.detail, entry.badge) if part))
        self.setToolTip(f"{entry.name}\n{entry.detail}" if entry.detail else entry.name)  # a long name is cut with "…"
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 14, 8)
        row.setSpacing(10)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        name = ElidedLabel(entry.name)
        name.setObjectName("recentName")
        detail = ElidedLabel(entry.detail)
        detail.setObjectName("hint")
        texts.addWidget(name)
        texts.addWidget(detail)
        row.addLayout(texts, 1)
        if entry.badge:
            badge = QLabel(entry.badge)
            badge.setObjectName("badge")
            badge.setTextFormat(Qt.TextFormat.PlainText)
            row.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        arrow = QLabel("›")
        arrow.setObjectName("subTitle")
        row.addWidget(arrow, 0, Qt.AlignmentFlag.AlignVCenter)
        self.finish()


class _StepsHost(QWidget):
    """Holds the step cards; tells when its width changed, so the cards can take more or fewer columns."""

    resized = Signal()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.resized.emit()


class HomePage(QWidget):
    """Welcome and useful actions, recent CVs, what to check, then the steps towards a usable CV.

    The cards sit in as many columns as the width allows (`ResponsiveGrid`, one column in a narrow window); the steps
    card is as wide as the page and spreads its step cards over several columns. Every card folds.

    What the window feeds it:

    * `set_state(name, steps, has_pdf)`: greeting, progress ring and step cards;
    * `set_recent(entries: list[RecentCv])`: the first `MAX_RECENT` (4) CVs, one button each. `RecentCv(cv_id, name,
      detail, badge="")`: the window writes `detail` ("Français · modifié il y a 2 jours") and `badge` ("IA", "Unique").
      No CV: a calm text and a "Créer un CV" button;
    * `set_attention(items: list[Attention])`: one line per entry with a "Voir" button. `Attention(text, target,
      count)` where `target` is a key the window routes ("confirmations", "translations", "quality", "examples");
      an entry whose `count` is 0 or less is left out. Nothing to check: the card folds and says it is all good (it
      opens by itself when something shows up; a fold made by the user is kept);
    * `show_cleanup_notice(visible)`: the notice about example items.

    Signals: `go(space, section)` (a step), `preview_requested`, `export_requested`, `ai_requested`,
    `cleanup_requested`, `cleanup_dismissed`, `cv_open_requested(cv_id)`, `new_cv_requested()`,
    `attention_requested(target)`.

    `focus_widgets()` lists the buttons in reading order: the window can use it for the tab order, after each call to
    `set_state`, `set_recent` or `set_attention` (the rows they build are new buttons).
    """

    go = Signal(str, str)  # (space, section) of the step that was chosen; section is "" when there is none
    preview_requested = Signal()
    export_requested = Signal()
    ai_requested = Signal()
    cleanup_requested = Signal()
    cleanup_dismissed = Signal()
    cv_open_requested = Signal(str)  # the id of the CV
    new_cv_requested = Signal()
    attention_requested = Signal(str)  # the `target` of the entry

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("pageBody")
        self.setStyleSheet(HOME_QSS)
        self.cards: list[StepCard] = []
        self.recent_rows: list[RecentRow] = []
        self.attention_buttons: list[QPushButton] = []
        self._columns = 0
        self._has_attention = False
        self._build_hero()
        self._build_notice()
        self._build_recent()
        self._build_attention()
        self._build_steps()
        self.board = ResponsiveGrid(min_column=440, max_columns=3, gap=14)
        for card in (self.hero, self.cleanup_notice, self.recent_card, self.attention_card):
            self.board.addWidget(card)
        self.board.addWidget(self.steps_card, full=True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)  # the window's scrolling page already has its margins
        layout.addWidget(self.board)
        layout.addStretch(1)

    def _build_hero(self) -> None:
        self.hero = Card()
        self.hero.setObjectName("hero")
        row = QHBoxLayout()
        row.setSpacing(16)
        texts = QVBoxLayout()
        texts.setSpacing(8)
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setObjectName("heroTitle")
        self.title.setWordWrap(True)
        self.subtitle = muted(FIRST_VISIT, "subtitle")
        buttons = FlowLayout(spacing=10)  # three buttons: they wrap in a narrow card
        self.preview_button = QPushButton("Voir mon CV")
        self.preview_button.setToolTip("L’aperçu de mon CV, tel qu’il sera exporté (Ctrl+P)")
        self.preview_button.clicked.connect(self.preview_requested)
        self.export_button = QPushButton("Créer mon premier PDF")
        self.export_button.setObjectName("primary")
        self.export_button.setToolTip("Aller à l’espace Exports (Ctrl+5)")
        self.export_button.clicked.connect(self.export_requested)
        self.ai_button = QPushButton("Remplir avec une IA")
        self.ai_button.setToolTip("Obtenir un modèle à donner à votre IA, puis importer sa réponse dans votre profil")
        self.ai_button.clicked.connect(self.ai_requested)
        buttons.addWidget(self.preview_button)
        buttons.addWidget(self.ai_button)
        buttons.addWidget(self.export_button)
        texts.addWidget(self.title)
        texts.addWidget(self.subtitle)
        picture = QLabel()
        picture.setPixmap(theme.mascot(72))
        picture.setAccessibleName("Mascotte")
        row.addLayout(texts, 1)
        row.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop)
        self.hero.body.addLayout(row)
        self.hero.body.addLayout(buttons)  # under the mascot too: the three buttons get the whole width

    def _build_notice(self) -> None:
        self.cleanup_notice = Card(
            "Votre profil contient peut-être des exemples de démonstration", accent=theme.WARNING
        )
        self.cleanup_notice.setObjectName("card")
        self.cleanup_text = muted(CLEANUP_TEXT)
        self.cleanup_text.setAccessibleName("À propos des exemples")
        notice_row = FlowLayout(spacing=10)
        self.cleanup_button = QPushButton("Nettoyer les exemples…")
        self.cleanup_button.setToolTip("Voir ce qui ressemble à un exemple, et choisir ce qu’il faut retirer")
        self.cleanup_button.clicked.connect(self.cleanup_requested)
        self.cleanup_later = QPushButton("Plus tard")
        self.cleanup_later.setToolTip(
            "Masquer ce message jusqu’au prochain lancement (Fichier > Nettoyer les exemples…)"
        )
        self.cleanup_later.clicked.connect(self.cleanup_dismissed)
        notice_row.addWidget(self.cleanup_button)
        notice_row.addWidget(self.cleanup_later)
        self.cleanup_notice.body.addWidget(self.cleanup_text)
        self.cleanup_notice.body.addLayout(notice_row)
        self.cleanup_notice.hide()

    def _build_recent(self) -> None:
        self.recent_card = Card("CV récents", accent=theme.ACCENT_CV, fold=True)
        self.recent_card.body.setSpacing(8)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(8)
        self.recent_empty = QWidget()
        self.recent_empty.setObjectName("pageBody")
        empty = QVBoxLayout(self.recent_empty)
        empty.setContentsMargins(0, 0, 0, 0)
        empty.setSpacing(10)
        empty.addWidget(muted(NO_CV))
        self.new_cv_button = QPushButton("Créer un CV")
        self.new_cv_button.clicked.connect(self.new_cv_requested)
        empty.addWidget(self.new_cv_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.recent_note = muted("")  # the language on screen and the CVs of the other languages
        self.recent_note.hide()
        self.recent_card.body.addWidget(self.recent_note)
        self.recent_card.body.addLayout(self.recent_box)
        self.recent_card.body.addWidget(self.recent_empty)

    def _build_attention(self) -> None:
        self.attention_card = Card("À vérifier", accent=theme.WARNING, fold=False)  # folded until something shows up
        self.attention_card.body.setSpacing(8)
        self.attention_box = QVBoxLayout()
        self.attention_box.setSpacing(8)
        self.attention_card.body.addLayout(self.attention_box)
        self.attention_calm = muted(ALL_GOOD)  # outside the fold: it is read while the card is folded
        shell = cast(QVBoxLayout, self.attention_card.layout())
        shell.insertWidget(shell.count() - 1, self.attention_calm)  # before the stretch that keeps the card on top

    def _build_steps(self) -> None:
        self.steps_card = Card("Mon CV pas à pas", accent=theme.ACCENT_INFO, fold=True)
        top = QHBoxLayout()
        top.setSpacing(18)
        self.ring = ProgressRing()
        self.progress_text = QLabel()
        self.progress_text.setObjectName("subTitle")
        self.progress_text.setWordWrap(True)
        self.progress_text.setAccessibleName("Progression")
        self.steps_scope = muted("")  # which language the steps are about, once there are several
        self.steps_scope.hide()
        self.steps_card.body.addWidget(self.steps_scope)
        top.addWidget(self.ring)
        top.addWidget(self.progress_text, 1)
        self.steps_card.body.addLayout(top)
        self.grid_host = _StepsHost()
        self.grid_host.setObjectName("pageBody")
        self.grid_host.resized.connect(self._arrange)
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(STEP_GAP)
        self.steps_card.body.addWidget(self.grid_host)

    def set_state(self, name: str, steps: list[Step], has_pdf: bool, scope: str = "") -> None:
        self.steps_scope.setText(scope)
        self.steps_scope.setVisible(bool(scope))
        percent = percentage(steps)
        self.title.setText(greeting(name))
        self.subtitle.setText(FIRST_VISIT if percent == 0 else COMPLETE if percent == 100 else UNDER_WAY)
        self.progress_text.setText(summary(steps))
        self.ring.set_percent(percent)
        self.export_button.setText("Exporter mes PDF" if has_pdf else "Créer mon premier PDF")
        for card in self.cards:
            card.hide()
            card.deleteLater()
        self.cards = []
        for step in steps:
            card = StepCard(step)
            card.clicked.connect(lambda _=False, chosen=step: self.go.emit(chosen.space, chosen.section or ""))
            self.cards.append(card)
        self._columns = 0
        self._arrange()

    def set_recent(self, entries: list[RecentCv], note: str = "") -> None:
        self.recent_note.setText(note)
        self.recent_note.setVisible(bool(note))
        _clear(self.recent_box)
        self.recent_rows = []
        for entry in entries[:MAX_RECENT]:
            row = RecentRow(entry)
            row.clicked.connect(lambda _=False, cv_id=entry.cv_id: self.cv_open_requested.emit(cv_id))
            self.recent_rows.append(row)
            self.recent_box.addWidget(row)
        self.recent_empty.setVisible(not self.recent_rows)

    def set_attention(self, items: list[Attention]) -> None:
        shown = [item for item in items if item.count > 0]
        _clear(self.attention_box)
        self.attention_buttons = []
        for item in shown:
            self.attention_box.addWidget(self._attention_row(item))
        self.attention_calm.setVisible(not shown)
        if bool(shown) != self._has_attention:  # opens when something shows up, folds when all is well again
            self._has_attention = bool(shown)
            cast(QPushButton, self.attention_card.toggle).setChecked(bool(shown))

    def _attention_row(self, item: Attention) -> QFrame:
        row = QFrame()
        row.setObjectName("attentionRow")
        line = QHBoxLayout(row)
        line.setContentsMargins(14, 8, 8, 8)
        line.setSpacing(10)
        line.addWidget(muted(item.text, "subTitle"), 1)
        button = QPushButton("Voir")
        button.setAccessibleName(f"Voir : {item.text}")
        button.clicked.connect(lambda _=False, target=item.target: self.attention_requested.emit(target))
        line.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.attention_buttons.append(button)
        return row

    def show_cleanup_notice(self, visible: bool) -> None:
        self.cleanup_notice.setVisible(visible)

    def focus_widgets(self) -> list[QWidget]:
        """The buttons of the page, in reading order (the order of the cards, whatever their columns)."""
        cards = (self.hero, self.cleanup_notice, self.recent_card, self.attention_card, self.steps_card)
        return [
            button
            for card in cards
            for button in card.findChildren(QPushButton)
            if not button.isHidden() and button.focusPolicy() != Qt.FocusPolicy.NoFocus
        ]

    def _arrange(self) -> None:
        columns = max(1, min(STEP_MAX_COLUMNS, (self.grid_host.width() + STEP_GAP) // (STEP_MIN_WIDTH + STEP_GAP)))
        if columns == self._columns and self.grid.count() == len(self.cards):
            return
        self._columns = columns
        while self.grid.count():
            self.grid.takeAt(0)
        for index, card in enumerate(self.cards):
            self.grid.addWidget(card, index // columns, index % columns)
            card.show()
        for column in range(STEP_MAX_COLUMNS):
            self.grid.setColumnStretch(column, 1 if column < columns else 0)
