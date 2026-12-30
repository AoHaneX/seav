"""« Nettoyer les exemples » : choose, among what looks exactly like the shipped examples, what to remove (ADR 0012).

Everything that may be an example is listed and nothing is hidden; each row has a check box, the preview says exactly
what would be removed and what each CV would stop showing, and « Ce sont mes données » sets a row aside for good. The
dialog changes nothing itself: `plan` is the result the window applies as one undoable edit, after a backup.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import example_cleanup, model, theme
from .widgets import muted

REF = Qt.ItemDataRole.UserRole  # the `ref` of a candidate, stored in its row; a group has none
GROUP_REFS = Qt.ItemDataRole.UserRole + 1  # the refs of the rows of a group, stored in the group
EXPLANATION = (
    "Ces éléments sont identiques, mot pour mot, aux exemples fournis avec SeaV. Ce sont peut-être des exemples : "
    "à vous de décider. Rien n’est retiré tant que vous ne confirmez pas, et une copie de vos fichiers est faite avant."
)
TREE_STYLE = (
    f"QTreeWidget {{ background: {theme.ABYSS}; border: 1px solid {theme.LINE}; border-radius: 8px; padding: 4px; "
    f"color: {theme.TEXT}; outline: 0; }} "
    "QTreeWidget::item { padding: 3px 2px; } "
    "QTreeWidget::item:selected { background: #126184; color: #ffffff; } "
    f"QTreeWidget:focus {{ border: 1px solid {theme.CYAN}; }} "
    f"QTreeWidget::indicator {{ width: 16px; height: 16px; border: 2px solid #5da7c9; border-radius: 4px; "
    f"background: {theme.ABYSS}; }} "
    f"QTreeWidget::indicator:checked {{ background: {theme.CYAN}; border-color: {theme.CYAN}; "
    f'image: url("{(theme.ASSETS / "icons" / "check.png").as_posix()}"); }}'
)


class CleanupDialog(QDialog):
    def __init__(
        self,
        profile: Mapping[str, Any],
        cvs: Mapping[str, Mapping[str, Any]],
        root: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.profile = model.normalise_profile(dict(profile))
        self.cvs = {cv_id: model.normalise_cv(dict(cv)) for cv_id, cv in cvs.items()}
        self.root = Path(root)
        self.dismissed = example_cleanup.load_dismissed(self.root)
        self.findings = example_cleanup.detect(self.profile, self.cvs, self.dismissed)
        self.plan: example_cleanup.Plan | None = None  # what the window applies, set by « Retirer »
        self._building = False
        self._row_items: list[QTreeWidgetItem] = []
        self.setWindowTitle("Nettoyer les exemples")
        self.setModal(True)
        self.setMinimumSize(740, 480)
        self.resize(1000, 660)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(9)
        heading = QLabel("Nettoyer les exemples")
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        layout.addWidget(muted(EXPLANATION))

        columns = QHBoxLayout()
        columns.setSpacing(12)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(4)
        right.setSpacing(4)
        found_label = QLabel("Ce qui ressemble à un exemple")
        found_label.setObjectName("field")
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setAccessibleName("Éléments qui sont peut-être des exemples")
        self.tree.setStyleSheet(TREE_STYLE)
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setMinimumWidth(300)
        found_label.setBuddy(self.tree)
        self.tree.itemChanged.connect(self._item_changed)
        self.tree.currentItemChanged.connect(lambda *_: self._sync_buttons())
        left.addWidget(found_label)
        left.addWidget(self.tree, 1)
        tools = QHBoxLayout()
        tools.setSpacing(8)
        self.all_button = QPushButton("Tout cocher")
        self.all_button.clicked.connect(lambda: self._check_all(True))
        self.none_button = QPushButton("Tout décocher")
        self.none_button.clicked.connect(lambda: self._check_all(False))
        self.mine_button = QPushButton("Ce sont mes données")
        self.mine_button.setToolTip(
            "L’élément choisi (ou tout le groupe) est à vous : il ne vous sera plus jamais proposé ici."
        )
        self.mine_button.clicked.connect(self.keep_current)
        for button in (self.all_button, self.none_button, self.mine_button):
            tools.addWidget(button)
        tools.addStretch(1)
        left.addLayout(tools)
        preview_label = QLabel("Ce qui sera fait")
        preview_label.setObjectName("field")
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setAccessibleName("Aperçu du nettoyage")
        preview_label.setBuddy(self.preview)
        right.addWidget(preview_label)
        right.addWidget(self.preview, 1)
        columns.addLayout(left, 5)
        columns.addLayout(right, 4)
        layout.addLayout(columns, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        self.safety = muted(
            "Une copie de vos fichiers est d’abord gardée dans backups/ (Fichier > Restaurer une sauvegarde…). "
            "Rien n’est enregistré tant que vous n’enregistrez pas ; Ctrl+Z annule le nettoyage."
        )
        self.close_button = QPushButton("Annuler")
        self.close_button.clicked.connect(self.reject)
        self.confirm_button = QPushButton("Retirer")
        self.confirm_button.setObjectName("primary")
        self.confirm_button.setDefault(True)
        self.confirm_button.clicked.connect(self.accept_cleanup)
        bottom.addWidget(self.safety, 1)
        bottom.addWidget(self.close_button)
        bottom.addWidget(self.confirm_button)
        layout.addLayout(bottom)
        self.setTabOrder(self.tree, self.all_button)
        self._build()

    # -- the list
    def _build(self) -> None:
        """Fill the tree from `findings`; what is pre-checked: every profile item, and the CVs that hold nothing else."""
        self._building = True
        self.tree.clear()
        self._row_items = []
        for kind, rows in self.findings.by_kind():
            group = QTreeWidgetItem([f"{example_cleanup.GROUPS[kind]} ({len(rows)})"])
            group.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            group.setData(0, GROUP_REFS, [c.ref for c in rows])
            self.tree.addTopLevelItem(group)
            for candidate in rows:
                text = candidate.label
                if candidate.extras:
                    text += f" — contient aussi {len(candidate.extras)} élément(s) à vous"
                row = QTreeWidgetItem([text])
                row.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
                row.setCheckState(0, Qt.CheckState.Unchecked if candidate.extras else Qt.CheckState.Checked)
                row.setData(0, REF, candidate.ref)
                row.setToolTip(0, "\n".join([candidate.label, *candidate.lines]))
                group.addChild(row)
                self._row_items.append(row)
            group.setExpanded(True)
        self._building = False
        if self._row_items:
            self.tree.setCurrentItem(self._row_items[0])
        self._refresh()

    def _rows(self) -> list[QTreeWidgetItem]:
        return self._row_items

    def selected_refs(self) -> set[str]:
        return {row.data(0, REF) for row in self._rows() if row.checkState(0) == Qt.CheckState.Checked}

    def _item_changed(self, _item: QTreeWidgetItem, _column: int) -> None:
        if not self._building:
            self._refresh()

    def _check_all(self, checked: bool) -> None:
        self._building = True
        for row in self._rows():
            row.setCheckState(0, Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self._building = False
        self._refresh()

    def _sync_buttons(self) -> None:
        self.mine_button.setEnabled(self.tree.currentItem() is not None)

    # -- keeping what is the user's
    def keep_current(self) -> None:
        """« Ce sont mes données » for the chosen row, or every row of the chosen group: never proposed again."""
        current = self.tree.currentItem()
        if current is None:
            return
        refs = set(current.data(0, GROUP_REFS) or ()) or {current.data(0, REF)}
        digests = {c.digest for c in self.findings.candidates if c.ref in refs}
        if not digests:
            return
        self.dismissed = self.dismissed | digests
        example_cleanup.save_dismissed(self.root, self.dismissed)  # atomic; written now, not at the end
        checked = self.selected_refs() - refs
        self.findings = example_cleanup.detect(self.profile, self.cvs, self.dismissed)
        self._build()
        self._building = True
        for row in self._rows():  # the rows that stay keep the state the user gave them
            row.setCheckState(0, Qt.CheckState.Checked if row.data(0, REF) in checked else Qt.CheckState.Unchecked)
        self._building = False
        self._refresh()

    # -- the preview
    def _plan(self) -> example_cleanup.Plan | None:
        try:
            return example_cleanup.plan(self.profile, self.cvs, self.findings, self.selected_refs())
        except model.ModelError:
            return None

    def _refresh(self) -> None:
        plan = self._plan()
        count = len(self.selected_refs())
        if not self.findings:
            self.preview.setPlainText("Rien ne ressemble à un exemple : il n’y a rien à nettoyer.")
        elif plan is None:
            self.preview.setPlainText("Ce nettoyage donnerait un profil invalide : rien n’est retiré.")
        elif not plan.count:
            self.preview.setPlainText("Rien n’est coché : rien ne sera retiré.")
        else:
            self.preview.setPlainText("\n".join(describe(plan)))
        self.confirm_button.setText(f"Retirer {count} élément{'s' if count > 1 else ''}" if count else "Rien à retirer")
        self.confirm_button.setEnabled(bool(count) and plan is not None)
        self.confirm_button.setAccessibleName(self.confirm_button.text())
        self.all_button.setEnabled(bool(self.findings))
        self.none_button.setEnabled(bool(self.findings))
        self._sync_buttons()

    def accept_cleanup(self) -> None:
        plan = self._plan()
        if plan is None or not plan.count:
            return
        self.plan = plan
        self.accept()


def describe(plan: example_cleanup.Plan) -> list[str]:
    """The preview text: exactly what leaves the profile, which CVs go, and what each other CV stops showing."""
    lines = [f"Seront retirés du profil ({len(plan.removed)}) :"] if plan.removed else []
    group = ""
    for title, label in plan.removed:
        if title != group:
            group = title
            lines.append(f"  {title}")
        lines.append(f"    - {label}")
    if plan.removed_cvs:
        lines += ["", f"CV supprimés ({len(plan.removed_cvs)}) :", *(f"  - {name}" for name in plan.removed_cvs)]
        for name, extras in plan.lost_with_cv.items():
            if extras:
                lines.append(f"    « {name} » montrait aussi des éléments à vous : {', '.join(extras)}")
    if plan.blank_cv:
        lines += ["", f"Aucun CV ne resterait : un CV vide « {plan.blank_cv} » est créé."]
    if plan.lost:
        lines += ["", "Ce que chaque CV ne montrera plus :"]
        for name, labels in plan.lost.items():
            lines += [f"  {name} :", *(f"    - {label}" for label in labels)]
    return lines
