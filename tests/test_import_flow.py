"""ADR 0011: « Remplir avec une IA » in the window: template out, answer in, one undoable edit, nothing saved."""

from __future__ import annotations

import copy
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from seav import profile_import as pi
from seav import profile_markdown as pm
from seav import theme
from seav.import_dialog import PRIVACY, SAFETY, ImportDialog
from seav.window import HOME, PROFILE, MainWindow

ANSWER = """\
```markdown
## Identité et contacts
Nom : Camille Test
Localisation : Ville Test
## Formations
### Licence Test
Organisme : Université Test
Période : 2029
## Projets
### Projet Test
Type : Personnel
Adresse : https://example.com/test
## Compétences
### Outils Test
- Outil A
- Outil B
## Expériences
### Poste Test — Entreprise Test
Période : 2030
- Mission test un
- Mission test deux
## Langues
- Italien : A2
```
"""
MESSY_ANSWER = """\
Voici le fichier :
## Expériences
### Dev
Salaire : 40 000
Entreprise : Acme
- Écrire du code
## Liens
### Portfolio
Adresse : javascript:alert(1)
## Langues
- Italien
## Formations
### Licence
Période : 2022 (à confirmer)
"""


@pytest.fixture
def win(qt_app, workspace):
    window = MainWindow()
    window.shown, window.errors, window.opened = [], [], []
    window.show_info = lambda title, text: window.shown.append((title, text))
    window.show_error = lambda title, text, status=None: window.errors.append((title, text))
    window._box = lambda icon, title, text: SimpleNamespace(
        addButton=lambda *a: None, exec=lambda: window.shown.append((title, text)), clickedButton=lambda: None
    )
    window.open_path = lambda path: window.opened.append(Path(path))
    window._autosave_timer.stop()
    yield window
    window.dirty = False
    window.close()


def dialog_for(win) -> ImportDialog:
    dialog = ImportDialog(lambda: win.profile_editor.profile(strict=False), win.profile_editor.reserved_ids, parent=win)
    dialog.confirm_replace = lambda outcome: True  # type: ignore[method-assign]
    return dialog


def paste(dialog: ImportDialog, text: str) -> None:
    dialog.source.set_value("paste")
    dialog.paste.setPlainText(text)
    dialog.analyse_button.click()


def imported(win, text: str = ANSWER, **options) -> pi.Outcome:
    dialog = dialog_for(win)
    paste(dialog, text)
    if options.get("replace"):
        dialog.mode.set_value(pi.REPLACE)
    assert dialog.import_button.isEnabled()
    dialog.import_button.click()
    assert dialog.outcome is not None and dialog.result() == dialog.DialogCode.Accepted
    return dialog.outcome


# ------------------------------------------------------------------------------------------ entry points


def test_the_entry_points_exist_with_their_exact_words(win):
    menu_texts = [action.text() for action in win.menu_actions]
    assert "Importer mon profil depuis un fichier…" in menu_texts
    assert "Obtenir le modèle à remplir avec une IA…" in menu_texts
    assert win.home.ai_button.text() == "Remplir avec une IA" and win.profile_ai_button.text() == "Remplir avec une IA"
    asked = []
    win._ask_import = lambda: asked.append(1)
    win.home.ai_button.click()
    win.profile_ai_button.click()
    assert asked == [1, 1]


def test_the_dialog_explains_the_three_steps_the_privacy_and_the_safety(win):
    dialog = dialog_for(win)
    texts = " ".join(label.text() for label in dialog.findChildren(type(dialog.file_label)))
    assert "1. Obtenez le modèle" in texts and "2. Donnez-le à votre IA" in texts and "3. Importez ici" in texts
    assert (
        PRIVACY in texts and "SeaV n’envoie rien sur Internet : c’est vous qui donnez le fichier à votre IA." == PRIVACY
    )
    assert (
        SAFETY == "Rien n’est enregistré tant que vous n’enregistrez pas ; Ctrl+Z annule l’import." and SAFETY in texts
    )
    assert not dialog.import_button.isEnabled()  # nothing to import yet


def test_the_dialog_is_reachable_and_complete_with_the_keyboard(win):
    dialog = dialog_for(win)
    dialog.show()
    dialog.activateWindow()
    QTest.qWaitForWindowActive(dialog)
    dialog.template_button.setFocus()
    seen = []
    for _ in range(14):
        widget = QApplication.focusWidget()
        seen.append(widget.accessibleName() or widget.text() if widget else "")
        QTest.keyClick(dialog, Qt.Key.Key_Tab)
    joined = " | ".join(seen)
    for name in (
        "Obtenir le modèle",
        "Source : Un fichier",
        "Choisir un fichier",
        "Mode d’import : Ajouter à mon profil",
        "Fermer",
    ):
        assert name in joined, joined
    # every control has a name for a screen reader
    for widget in dialog.findChildren(type(dialog.paste)) + [dialog.import_button, dialog.skip_box]:
        assert widget.accessibleName() or getattr(widget, "text", lambda: "")()
    dialog.source.set_value("paste")
    dialog.paste.setFocus()
    dialog.paste.setPlainText(ANSWER)
    QTest.keyClick(dialog.paste, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    assert dialog.import_button.isEnabled() and "Licence Test" in dialog.preview_box[1].toPlainText()
    dialog.close()


# ------------------------------------------------------------------------------------- the template out


def test_get_template_writes_a_new_file_each_time_in_the_chosen_place(win, tmp_path):
    win.profile_editor.load({**win.profile_editor.profile(strict=False), "nom": "Zoë Fictive"})
    target = tmp_path / "choisi" / "mon-modele.md"
    win._ask_template_path = lambda: str(target)
    win._ask_template_mode = lambda: "filled"
    first = win.get_template()
    win._ask_template_mode = lambda: "empty"
    second = win.get_template()
    assert first == target and second == target.with_name("mon-modele (2).md")
    assert "Zoë Fictive" in first.read_text(encoding="utf-8") and "Zoë Fictive" not in second.read_text(
        encoding="utf-8"
    )
    assert "Modèle enregistré" in win.status.text() and not win.dirty
    win._ask_template_mode = lambda: ""
    assert win.get_template() is None and not (target.with_name("mon-modele (3).md")).exists()


def test_the_default_name_and_place_of_the_template(win, workspace, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    seen = {}

    def fake(parent, title, directory, filter_, **kwargs):  # the Qt save dialog
        seen.update(directory=directory, options=kwargs.get("options"))
        return "", ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(fake))
    assert win._ask_template_path() == ""
    assert Path(seen["directory"]) == workspace.parent / pm.DEFAULT_NAME
    assert seen["options"] == QFileDialog.Option.DontConfirmOverwrite


def test_an_unwritable_template_place_is_a_french_error(win, tmp_path):
    blocker = tmp_path / "fichier"
    blocker.write_text("x")
    win._ask_template_mode = lambda: "empty"
    win._ask_template_path = lambda: str(blocker / "sous" / "m.md")
    assert win.get_template() is None and win.errors and win.errors[0][0] == "Modèle impossible"


# -------------------------------------------------------------------------------------- the answer in


def test_importing_is_one_undoable_edit_that_saves_nothing(win, workspace):
    saved = {name: (workspace / name).read_bytes() for name in ("profil.yaml",)}
    before = copy.deepcopy(win.profile)
    cvs_before = copy.deepcopy(win.cvs)
    assert not win.dirty
    outcome = imported(win)
    assert win.apply_import(outcome)
    profile = win.profile
    assert win.dirty and "Profil importé" in win.status.text() and "Ctrl+Z annule l’import" in win.status.text()
    assert win.stack.currentWidget() is win.spaces[PROFILE]
    assert [f["titre"] for f in profile["formations"]][-1] == "Licence Test"
    assert profile["nom"] == "Camille Test"  # the starter's « Prénom NOM » is not the user's text: the file replaces it
    assert (workspace / "profil.yaml").read_bytes() == saved["profil.yaml"]  # nothing written
    win.undo()
    assert win.profile == before and not win.dirty and win.cvs == cvs_before
    win.redo()
    assert [f["titre"] for f in win.profile["formations"]][-1] == "Licence Test" and win.dirty


def test_the_cvs_follow_the_import_as_they_always_do(win):
    assert win.apply_import(imported(win))
    win._follow_profile()
    profile = win.profile
    formation = profile["formations"][-1]["id"]
    language = profile["langues"][-1]["id"]
    experience = profile["experiences"][-1]
    project = next(i for i, p in profile["projets"].items() if p["nom"] == "Projet Test")
    group = next(i for i, g in profile["competences"].items() if g["titre"] == "Outils Test")
    for cv in win.cvs.values():  # ADR 0015: an import never adds anything to a CV, whatever the kind
        assert formation not in cv["formations"] and language not in cv["langues"]
        assert all(e["id"] != experience["id"] for e in cv["experiences"])
        assert project not in cv["projets"] and group not in cv["competences"]


def test_the_import_goes_through_the_real_dialog_and_menu_action(win):
    win._ask_import = lambda: imported(win)
    assert win.import_profile() and win.dirty
    assert any(p["nom"] == "Projet Test" for p in win.profile["projets"].values())


def test_replace_asks_first_and_names_what_goes(win):
    dialog = dialog_for(win)
    asked = []
    dialog.confirm_replace = lambda outcome: asked.append(outcome.replace_warning()) or False  # type: ignore[method-assign]
    paste(dialog, ANSWER)
    dialog.mode.set_value(pi.REPLACE)
    assert "Mode « Remplacer »" in dialog.preview_box[1].toPlainText()
    dialog.import_button.click()
    assert dialog.result() != dialog.DialogCode.Accepted and dialog.outcome is not None
    assert "Formations : 3 actuel(s) remplacé(s) par 1" in asked[0] and "Langues" in asked[0]
    outcome = imported(win, replace=True)  # confirmed
    before_ids = [f["id"] for f in win.profile["formations"]]
    assert win.apply_import(outcome)
    assert [f["titre"] for f in win.profile["formations"]] == ["Licence Test"] and before_ids != []
    win.undo()
    assert [f["id"] for f in win.profile["formations"]] == before_ids


def test_a_messy_answer_is_reported_and_only_the_good_part_comes_in(win):
    dialog = dialog_for(win)
    paste(dialog, MESSY_ANSWER)
    report = dialog.report_box[1].toPlainText()
    assert "Ligne 4 : champ inconnu « Salaire »" in report and "Ligne 9 :" in report and "adresse refusée" in report
    assert "n’a pas de niveau" in report and "à confirmer par vous" in report.lower()
    preview = dialog.preview_box[1].toPlainText()
    assert "Nouveau : Dev — Acme" in preview and "Portfolio" not in preview
    dialog.skip_box.setChecked(True)
    assert "Non importé (à confirmer) : Licence" in dialog.preview_box[1].toPlainText()
    dialog.skip_box.setChecked(False)
    assert "Nouveau : Licence" in dialog.preview_box[1].toPlainText()


def test_nothing_to_import_keeps_the_button_off(win):
    dialog = dialog_for(win)
    paste(dialog, "Bonjour")
    assert not dialog.import_button.isEnabled() and "Rien d’exploitable" in dialog.preview_box[1].toPlainText()
    paste(dialog, pm.template(win.profile))  # the same profile: nothing new
    assert not dialog.import_button.isEnabled() and "Déjà dans votre profil" in dialog.preview_box[1].toPlainText()


def test_an_invalid_result_changes_nothing_and_says_why(win):
    before, dirty = copy.deepcopy(win.profile), win.dirty
    bad = copy.deepcopy(win.profile)
    bad["certifications"] = [
        {"id": "cer-x", "titre": "Piège", "organisme": "", "date": "", "url": "javascript:alert(1)"}
    ]
    outcome = pi.Outcome(bad, [], True, pi.ADD)
    assert not win.apply_import(outcome)
    assert win.errors[0][0] == "Import impossible" and "Rien n’a été modifié" in win.errors[0][1]
    assert win.profile == before and win.dirty == dirty and not win._history.can_undo


def test_the_dialog_reads_a_file_and_says_when_it_cannot(win, tmp_path):
    dialog = dialog_for(win)
    good = tmp_path / "reponse.md"
    good.write_text(ANSWER, encoding="utf-8")
    dialog._ask_file = lambda: str(good)  # type: ignore[method-assign]
    assert dialog.choose_file() and dialog.import_button.isEnabled() and dialog.file_label.text() == "reponse.md"
    assert not dialog.load_file(tmp_path / "absent.md")
    assert "Impossible de lire" in dialog.report_box[1].toPlainText() and not dialog.import_button.isEnabled()
    big = tmp_path / "gros.md"
    big.write_bytes(b"a" * (pm.MAX_BYTES + 10))
    assert (
        dialog.load_file(big)
        and "dépasse" in dialog.report_box[1].toPlainText()
        and not dialog.import_button.isEnabled()
    )
    dialog._ask_file = lambda: ""  # type: ignore[method-assign]
    assert not dialog.choose_file()


def test_the_dialog_asks_for_the_template_through_the_window(win):
    dialog = dialog_for(win)
    asked = []
    dialog.template_requested.connect(lambda: asked.append(1))
    dialog.template_button.click()
    assert asked == [1]


def test_the_progress_of_the_home_page_stays_coherent_after_an_import(win):
    win.apply_import(imported(win, MESSY_ANSWER))
    win.show_page(HOME)
    assert win.home.cards  # the steps are rebuilt from the imported profile, « à confirmer » lines included
    assert any("à confirmer" in line for line in win.profile["a_confirmer"])


# ------------------------------------------------------------------------------------------ screenshots


@pytest.fixture
def styled(qt_app):
    previous = qt_app.styleSheet()
    qt_app.setStyleSheet(theme.stylesheet(theme.title_font()))
    yield
    qt_app.setStyleSheet(previous)


@pytest.mark.parametrize("size", [(1240, 860), (900, 600)], ids=["1240x860", "900x600"])
def test_the_dialog_is_readable_at_both_sizes(win, styled, tmp_path, size):
    folder = Path(os.environ.get("ATELIER_SHOTS", tmp_path))
    folder.mkdir(parents=True, exist_ok=True)
    dialog = dialog_for(win)
    dialog.resize(*size)
    dialog.show()
    QApplication.processEvents()
    shots = {}
    shots["vide"] = dialog.grab()
    paste(dialog, MESSY_ANSWER)
    QApplication.processEvents()
    shots["rapport"] = dialog.grab()
    paste(dialog, ANSWER)
    dialog.mode.set_value(pi.REPLACE)
    QApplication.processEvents()
    shots["apercu"] = dialog.grab()
    for name, pixmap in shots.items():
        assert not pixmap.isNull() and pixmap.width() == size[0] and pixmap.height() == size[1]
        assert pixmap.save(str(folder / f"import-{name}-{size[0]}x{size[1]}.png"))
    for widget in (dialog.import_button, dialog.close_button, dialog.mode, dialog.skip_box, dialog.safety):
        assert dialog.rect().contains(widget.mapTo(dialog, widget.rect().bottomRight()))  # nothing cut off
    dialog.close()
