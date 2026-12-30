"""The "Contrôles" panel and badge: what is wrong or fragile in a CV, one row per finding, each with "Aller à".

The same `QualityPanel` sits under the preview (collapsible), in the Exports space (before exporting) and the
`QualityBadge` in the CV list and in the header of the CV editor. They only show `checks.Finding` objects and say
``jump_requested(Target)``; the window knows how to reach the place. Severity is a word and a shape, never colour alone.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from . import checks, model, theme
from .profile_editors import SECTIONS as PROFILE_SECTIONS
from .widgets import muted, repolish

MAX_ROWS = 40  # rows drawn for one panel: beyond, a line says how many are left
EMPTY_TITLE = "Aucun problème repéré"
PARTIAL_TITLE = "contenu : aucun problème repéré ; mise en page : pas encore mesurée"
CHECKED_TITLE = "Ce qui a été vérifié :"
HONEST_LIMIT = (
    "Ces contrôles repèrent des oublis et des fragilités ; ils ne garantissent ni le résultat d’un recrutement "
    "ni le comportement d’un logiciel de tri en particulier."
)
CV_PARTS = {
    "titre": "Titre",
    "accroche": "Accroche",
    "pages": "Nombre de pages",
    "rubriques": "Rubriques et leur ordre",
    "titres": "Titres des rubriques",
}
LOOK_PARTS = {
    "modele": "Modèle",
    "banniere": "Bannière",
    "photo": "Photo",
    "couleurs": "Couleurs",
    "texte": "Texte",
    "marges": "Marges",
}


def describe_target(target: checks.Target | None, names: Mapping[str, str] | None = None) -> str:
    """Where "Aller à" leads, in words: "Mon profil, Identité", "Mes CV, Web, Accroche"."""
    if target is None:
        return ""
    cv = (names or {}).get(target.cv, "")
    if target.space == checks.SPACE_PROFILE:
        return "Mon profil, " + dict(PROFILE_SECTIONS).get(target.section, "Identité")
    if target.space == checks.SPACE_CVS:
        part = CV_PARTS.get(target.section) or model.SECTION_LABELS.get(target.section, "")
        return ", ".join(["Mes CV", *(x for x in (cv, part) if x)])
    return ", ".join(["Apparence", *(x for x in (cv, LOOK_PARTS.get(target.field, "")) if x)])


@dataclass(frozen=True)
class PanelSection:
    heading: str  # "" for a panel that is about one CV only
    findings: Sequence[checks.Finding]
    cv: str = ""  # id of the CV the findings are about


def _label(text: str, name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


class FindingRow(QFrame):
    """One finding: its severity (shape and word), the format, what is wrong, why, how to fix, and "Aller à"."""

    jump = Signal(object)

    def __init__(self, finding: checks.Finding, where: str = "") -> None:
        super().__init__()
        self.finding = finding
        self.setObjectName("findingRow")
        self.setProperty("severity", finding.severity)
        word = checks.SEVERITY_LABELS[finding.severity]
        self.setAccessibleName(f"{word} : {finding.title}")
        self.setAccessibleDescription(f"{finding.explanation} {finding.how_to_fix}")
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(12)
        icon = QLabel()
        icon.setPixmap(theme.severity_icon(finding.severity, 24).pixmap(QSize(24, 24)))
        icon.setFixedSize(26, 26)
        icon.setAccessibleName(word)
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        top = _label(f"{word} · {checks.FORMAT_LABELS[finding.format]}", "severityWord")
        top.setProperty("severity", finding.severity)
        repolish(top)
        texts.addWidget(top)
        texts.addWidget(_label(finding.title, "findingTitle"))
        texts.addWidget(_label(finding.explanation, "findingText"))
        texts.addWidget(_label("Comment corriger : " + finding.how_to_fix, "findingText"))
        row.addLayout(texts, 1)
        self.button = QPushButton("Aller à")
        self.button.setToolTip(f"Ouvre : {where}" if where else "Ouvre l’endroit où corriger")
        self.button.setAccessibleName(f"Aller à : {finding.title}")
        self.button.setAccessibleDescription(where)
        self.button.clicked.connect(lambda _=False: self.jump.emit(finding.target))
        row.addWidget(self.button, 0, Qt.AlignmentFlag.AlignTop)
        if finding.target is None:
            self.button.hide()  # (never `setVisible(True)` before the button has a parent: it would open a window)


class QualityPanel(QWidget):
    """The findings of one or several CVs. `collapsible` gives it a header button and a scrolling body (the preview)."""

    jump_requested = Signal(object)  # a `checks.Target`

    def __init__(self, *, collapsible: bool = False, body_height: int = 260) -> None:
        super().__init__()
        self.setObjectName("qualityPanel")
        self.collapsible = collapsible
        self.rows: list[FindingRow] = []
        self.found: dict[str, int] = {severity: 0 for severity in checks.SEVERITIES}
        self.names: Mapping[str, str] = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)
        head = QFrame()
        head.setObjectName("card")
        line = QHBoxLayout(head)
        line.setContentsMargins(12, 8, 12, 8)
        line.setSpacing(10)
        self.icon = QLabel()
        self.icon.setFixedSize(26, 26)
        self.summary = QLabel()
        self.summary.setObjectName("qualityHeading")
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        self.summary.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        line.addWidget(self.icon)
        line.addWidget(self.summary, 1)
        self.toggle = QPushButton("Afficher")
        self.toggle.setCheckable(True)
        self.toggle.setAccessibleName("Afficher ou masquer les contrôles du CV")
        self.toggle.toggled.connect(self._toggled)
        self.toggle.setVisible(collapsible)
        line.addWidget(self.toggle)
        outer.addWidget(head)
        self._outer = outer
        self.body = QWidget()
        self._rows = QVBoxLayout()
        if collapsible:
            self.area = QScrollArea()
            self.area.setWidgetResizable(True)
            self.area.setFrameShape(QFrame.Shape.NoFrame)
            self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.area.viewport().setAutoFillBackground(False)
            self.area.setMaximumHeight(body_height)
            self.area.setMinimumHeight(min(body_height, 120))
            self.area.setVisible(False)
            outer.addWidget(self.area)
        self._new_body()

    def _new_body(self) -> None:
        """A fresh, empty body for the rows: a scroll area keeps a stale height when its widget is refilled in place."""
        old = self.body
        self.body = QWidget()
        self.body.setObjectName("pageBody")
        self._rows = QVBoxLayout(self.body)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(8)
        if self.collapsible:
            self.area.setWidget(self.body)  # takes the old body away and deletes it
        else:
            self._outer.replaceWidget(old, self.body) if old.parent() is self else self._outer.addWidget(self.body)
            old.hide()
            old.setParent(None)
            old.deleteLater()

    # -- content
    def set_pending(self, text: str) -> None:
        """No result to show (no CV chosen, checks running or waiting): say so, never the positive state."""
        self.names = {}
        self._new_body()
        self.rows = []
        self.found = {severity: 0 for severity in checks.SEVERITIES}
        self.icon.setPixmap(theme.severity_icon("conseil", 24).pixmap(QSize(24, 24)))
        self.summary.setText(f"Contrôles : {text}")
        self.summary.setAccessibleName(self.summary.text())
        self._fit()

    def set_report(
        self,
        sections: Sequence[PanelSection],
        checked: Sequence[str] = (),
        note: str = "",
        names: Mapping[str, str] | None = None,
        partial: bool = False,
    ) -> None:
        """Show these findings (grouped by CV when the sections have headings); `checked` fills the empty state.
        `partial`: part of the checks (the layout measures) could not run yet, so nothing is certified."""
        self.names = names or {}
        self._new_body()
        self.rows = []
        everything = [finding for section in sections for finding in section.findings]
        self.found = checks.counts(everything)
        worst = next(
            (severity for severity in checks.SEVERITIES if self.found[severity]), "conseil" if partial else "ok"
        )
        self.icon.setPixmap(theme.severity_icon(worst, 24).pixmap(QSize(24, 24)))
        text = checks.summary_text(self.found)
        empty = PARTIAL_TITLE if partial else EMPTY_TITLE.lower()
        self.summary.setText(f"Contrôles : {text}" if everything else f"Contrôles : {empty}")
        self.summary.setAccessibleName(self.summary.text())
        drawn = 0
        for section in sections:
            if section.heading:
                self._rows.addWidget(_label(section.heading, "subTitle"))
            if not section.findings and section.heading:
                self._rows.addWidget(muted(EMPTY_TITLE + " dans ce CV."))
            for finding in section.findings:
                if drawn >= MAX_ROWS:
                    break
                row = FindingRow(finding, describe_target(finding.target, {**self.names, section.cv: section.heading}))
                row.jump.connect(self.jump_requested)
                self._rows.addWidget(row)
                self.rows.append(row)
                drawn += 1
        if len(everything) > drawn:
            self._rows.addWidget(muted(f"… et {len(everything) - drawn} autres points moins importants."))
        if not everything:
            if not any(section.heading for section in sections):  # with headings each CV already says it
                self._rows.addWidget(_label(EMPTY_TITLE, "findingTitle"))
            if checked:
                self._rows.addWidget(_label(CHECKED_TITLE, "findingText"))
                for line in checked:
                    self._rows.addWidget(_label("• " + line, "findingText"))
        if note:
            self._rows.addWidget(muted(note))
        self._rows.addWidget(muted(HONEST_LIMIT))
        self._fit()
        QTimer.singleShot(0, self._fit)  # the new labels only know their wrapped height once they are polished

    def _fit(self) -> None:
        """Give a scrolling body the height its wrapped texts need, so that it scrolls instead of squashing the rows."""
        if self.collapsible:
            width = self.area.viewport().width()
            self._rows.activate()
            self.body.setMinimumHeight(max(0, self._rows.heightForWidth(width)) if width > 0 else 0)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt name
        super().resizeEvent(event)
        self._fit()

    def _toggled(self, shown: bool) -> None:
        self.toggle.setText("Masquer" if shown else "Afficher")
        self.area.setVisible(shown)
        self._fit()

    def expand(self, shown: bool = True) -> None:
        self.toggle.setChecked(shown)

    @property
    def buttons(self) -> list[QPushButton]:
        """The "Aller à" buttons, in reading order."""
        return [row.button for row in self.rows if row.finding.target is not None]


class QualityBadge(QFrame):
    """A small "icon + counts" pill: the worst severity of a CV, spelled out (used in lists and headers)."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("qualityBadge")
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 2, 10, 2)
        row.setSpacing(6)
        self.icon = QLabel()
        self.icon.setFixedSize(20, 20)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.icon)
        row.addWidget(self.text)
        self.set_counts({})

    def set_counts(self, found: Mapping[str, int]) -> None:
        full = {severity: int(found.get(severity, 0)) for severity in checks.SEVERITIES}
        worst = next((severity for severity in checks.SEVERITIES if full[severity]), "ok")
        text = checks.summary_text(full)
        self.text.setText(text)
        self.icon.setPixmap(theme.severity_icon(worst, 18).pixmap(QSize(18, 18)))
        self.setProperty("level", worst)
        repolish(self)
        self.setAccessibleName(f"Contrôles : {text}")
        self.setToolTip("Contrôles de qualité de ce CV (voir l’aperçu ou la page Exports pour le détail)")
