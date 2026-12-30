"""Offscreen tests of the editor window, on a throw-away workspace (never the user's real files).

The window runs the real profile editor (`editor_helpers.edit` changes the profile through it); the editor's own
widgets are tested in `test_profile_editors.py`. Here: CV pages, save, undo, preview, export, v2 model, launch, refusals.
"""

import os
import re
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from editor_helpers import edit, name_box  # noqa: E402
from PySide6.QtCore import QObject, Qt, QTimer, Signal  # noqa: E402
from PySide6.QtGui import QAction, QCloseEvent  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QLabel,
    QLineEdit,
    QMenuBar,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QToolButton,
)

from seav import engine, model, pdf_verify, theme, workspace  # noqa: E402
from seav.selection_list import NEW_NOTE  # noqa: E402
from seav.window import APPEARANCE, CV_EDIT_PAGE, CV_LIST_PAGE, CVS, EXPORTS, HOME, PREVIEW, PROFILE, MainWindow  # noqa: E402

CV_IDS = ("generaliste", "backend", "logiciel", "web")
MISSIONS = "missions:exp-1"  # the key of the list of the missions of exp-1 in the CV editor

THEME = """:root {
  --text-scale-visuel: 1.10;
  --text-scale-ats: 1.00;
  --navy: #00192d;
  --turquoise: #1bc5eb;
}
"""
PROFILE_DATA = {
    "nom": "Camille Martin",
    "localisation": "Lyon",
    "email": "camille@example.org",
    "telephone": "0600000000",
    "disponibilite": "Dès septembre",
    "github": "https://github.com/camille",
    "liens": [
        {"id": "lie-1", "label": "Portfolio", "url": "https://example.org", "masquer_ats": True},
    ],
    "langues": [
        {"id": "lan-1", "nom": "Français", "niveau": "langue maternelle"},
        {"id": "lan-2", "nom": "Anglais", "niveau": "B2"},
    ],
    "formations": [
        {"id": "for-1", "titre": "BTS", "organisme": "Lycée", "periode": "2021-2023", "detail": "Détail"},
    ],
    "experiences": [
        {
            "id": "exp-1",
            "poste": "Stagiaire",
            "entreprise": "Atelier",
            "contrat": "Stage",
            "periode": "2025",
            "affichage": "missions",
            "missions": {"accueil": "Accueillir les clients.", "caisse": "Tenir la caisse."},
        },
        {
            "id": "exp-2",
            "poste": "Aide",
            "entreprise": "Mairie",
            "contrat": "Stage",
            "periode": "2022",
            "affichage": "description",
            "description": "Aide au public.",
        },
    ],
    "competences": {
        "#1": {
            "titre": "Bureautique",
            "elements": [{"id": "ele-1", "texte": "Tableur"}, {"id": "ele-2", "texte": "Traitement de texte"}],
        }
    },
    "projets": {
        "alpha": {
            "nom": "Alpha",
            "type": "Projet",
            "description": "Un projet.",
            "stack": "Python",
            "url": "",
            "masquer_ats": False,
        },
    },
    "a_confirmer": [],
}


def cv_document(name, order=1):
    return {
        "id": name,
        "nom": "Généraliste" if name == "generaliste" else name.capitalize(),
        "ordre": order,
        "titre": f"Titre {name}",
        "template": "visuel.html",
        "accroche": f"Accroche {name}",
        "max_pages": 1,
        "experiences": [{"id": "exp-1", "missions": ["accueil"]}, {"id": "exp-2", "missions": []}],
        "competences": ["#1"],
        "projets": ["alpha"],
        "formations": ["for-1"],
        "langues": ["lan-1", "lan-2"],
    }


def make_workspace(root: Path, cv_ids=CV_IDS) -> Path:
    """A v2 workspace (the migration has its own tests)."""
    model.save_model(root, PROFILE_DATA, {name: cv_document(name, order) for order, name in enumerate(cv_ids, 1)})
    (root / "styles").mkdir(exist_ok=True)
    (root / "styles/theme.css").write_text(THEME, encoding="utf-8")
    return root


@pytest.fixture(scope="session")
def app():
    application = QApplication.instance() or QApplication([])
    application.setStyleSheet(theme.stylesheet(theme.title_font()))
    return application


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    root = make_workspace(tmp_path / "workspace")
    monkeypatch.setattr(engine, "ROOT", engine.ROOT)  # restored after the test
    engine.set_root(root)
    win = MainWindow()
    win.errors = []
    # The real show_error runs (status line included); only the modal dialog is replaced.
    win._box = lambda icon, title, text: SimpleNamespace(
        exec=lambda: win.errors.append((title, text)) if icon == QMessageBox.Icon.Critical else None
    )
    win.opened = []
    win.open_path = lambda path: win.opened.append(Path(path))
    win.browsed = []
    win.open_in_browser = lambda html: win.browsed.append(Path(html))
    yield win
    win.dirty = False
    win.close()


def wait_until(condition, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QApplication.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    return False


def editor(window, cv_id):
    """The CV editor, opened on this CV the way a click on "Modifier" does."""
    if window.cv_editor.cv_id != cv_id or window.cv_stack.currentWidget() is not window.cv_edit_page:
        window.show_cv(cv_id)
    return window.cv_editor


def shown(window, cv_id, key):
    box = editor(window, cv_id).lists.get(key)  # an empty list has no list, only a message
    return box.shown_identifiers() if box else []


def rows(window, cv_id, key):
    box = editor(window, cv_id).lists.get(key)
    return box.rows if box else []


def test_collect_without_edit_is_identity(window):
    editor(window, "web")
    assert window._current_model() == (window.base["profile"], window.base["cvs"])
    assert list(window.cvs) == list(window.base["cvs"]) and not window.dirty


def test_cv_editor_widgets_follow_the_kind_of_each_field(window):
    ed = editor(window, "web")
    assert isinstance(ed.title_edit, QLineEdit)
    assert isinstance(ed.hook_edit, QPlainTextEdit)
    assert isinstance(ed.pages_combo, QComboBox) and isinstance(ed.format_combo, QComboBox)
    assert set(ed.lists) >= {MISSIONS, "competences", "projets", "rubriques:graphique", "rubriques:ats"}


def test_each_cv_edits_its_own_hook_sentence(window):
    for name in CV_IDS:
        assert editor(window, name).hook_edit.toPlainText() == f"Accroche {name}"
    editor(window, "backend").hook_edit.setPlainText("Nouvelle accroche")
    assert window.dirty
    assert window.cvs["backend"]["accroche"] == "Nouvelle accroche"
    assert window.cvs["web"]["accroche"] == "Accroche web"
    assert window.save() is True
    assert model.load_cv(engine.ROOT, "backend")["accroche"] == "Nouvelle accroche"
    assert model.load_cv(engine.ROOT, "web")["accroche"] == "Accroche web"


def test_the_page_limit_and_the_default_format_are_chosen_in_lists_that_cannot_be_wrong(window):
    ed = editor(window, "web")
    assert [ed.pages_combo.itemData(i) for i in range(ed.pages_combo.count())] == [1, 2, 3, 4, 5]
    ed.pages_combo.setCurrentIndex(1)
    ed.format_combo.setCurrentIndex(ed.format_combo.findData("ats.html"))
    assert window.cvs["web"]["max_pages"] == 2 and window.cvs["web"]["template"] == "ats.html"
    assert window.save() is True
    saved = model.load_cv(engine.ROOT, "web")
    assert (saved["max_pages"], saved["template"]) == (2, "ats.html")


def test_save_writes_files_backup_and_clears_dirty(window):
    name_box(window).setText("Camille Durand")
    assert window.dirty and window.isWindowModified()
    assert window.save() is True
    assert not window.dirty and not window.isWindowModified()
    assert model.load_profile(engine.ROOT)["nom"] == "Camille Durand"
    backups = list((engine.ROOT / "backups").iterdir())
    assert len(backups) == 1
    assert model.load_profile(backups[0])["nom"] == "Camille Martin"
    assert "Enregistré" in window.status.text()


def test_save_validation_error_keeps_files_and_shows_a_dialog(window):
    before = (engine.ROOT / "cvs/web.yaml").read_text(encoding="utf-8")
    window.cvs["web"]["max_pages"] = 0  # no widget can say this: a damaged state is still refused whole
    window.mark_dirty()
    assert window.save() is False
    assert "nombre de pages maximum" in window.errors[-1][1]
    assert (engine.ROOT / "cvs/web.yaml").read_text(encoding="utf-8") == before
    assert window.dirty


def test_a_profile_that_the_profile_editor_refuses_is_shown_where_the_problem_is(window):
    edit(
        window,
        lambda profile: profile.update(
            certifications=[model.blank_item("certifications", "cer-1") | {"titre": "PIX", "url": "ftp://pix.fr"}]
        ),
    )
    window.show_page(HOME)
    assert window.save() is False
    assert "l’adresse doit commencer par https://" in window.errors[-1][1]
    assert window.stack.currentWidget() is window.spaces[PROFILE]
    assert window.profile_editor.current_section() == "certifications"
    assert window.focusWidget() is not None and window.focusWidget().property("invalid")
    assert window.dirty


def test_colors_and_text_scale_are_saved_in_theme_css(window):
    page = window.appearance
    assert set(page.colors) == {"--navy", "--turquoise"}
    assert page.sliders["visuel"].value() == 110 and page.sliders["ats"].value() == 100
    page.colors["--navy"].setText("#123ABC")
    page.sliders["ats"].setValue(80)
    assert window.dirty
    assert window.save() is True
    css = (engine.ROOT / "styles/theme.css").read_text(encoding="utf-8")
    assert "--navy: #123ABC;" in css and "--turquoise: #1bc5eb;" in css
    assert "--text-scale-ats: 0.80;" in css and "--text-scale-visuel: 1.10;" in css
    page.reset_text_scales()
    assert (page.sliders["visuel"].value(), page.sliders["ats"].value()) == (100, 100)


def test_invalid_color_blocks_the_save(window):
    before = (engine.ROOT / "styles/theme.css").read_text(encoding="utf-8")
    window.appearance.colors["--navy"].setText("#12")
    assert window.appearance.colors["--navy"].property("invalid") is True
    assert window.save() is False
    assert "format attendu #123ABC" in window.errors[-1][1]
    assert (engine.ROOT / "styles/theme.css").read_text(encoding="utf-8") == before


def test_open_in_browser_renders_what_is_typed_without_saving_and_opens(window, monkeypatch):
    calls = []

    def render(name, final=False, **kwargs):
        calls.append((name, final, kwargs))
        path = engine.ROOT / "output" / f"CV_{name}.html"
        path.write_text("<html></html>", encoding="utf-8")
        return path

    monkeypatch.setattr(engine, "render_profile", render)
    name_box(window).setText("Camille P")
    window.version_combo.setCurrentIndex(window.version_combo.findData("web"))
    window.final_box.setChecked(True)
    window.preview_in_browser()  # the former Aperçu: Fichier > Ouvrir dans le navigateur
    assert model.load_profile(engine.ROOT)["nom"] == "Camille Martin" and window.dirty  # nothing was saved
    assert [call[:2] for call in calls] == [("web", True)]
    assert calls[0][2]["documents"]["profil"]["nom"] == "Camille P"  # the page shows what is typed
    assert window.browsed == [engine.ROOT / "output" / "CV_web.html"]
    assert "navigateur" in window.status.text()


# -- PDF export (the choices are on the Exports page)
class FakeRenderer(QObject):
    """Stands in for the web page: prints nothing, answers later like the real one (never inside `render`)."""

    finished = Signal(bool, object)

    def __init__(self, parent, outcome):
        super().__init__(parent)
        self.outcome = outcome
        self.seen = []
        self.closed = 0

    def render(self, html, pdf):
        self.seen.append((Path(html).name, Path(pdf).name))
        QTimer.singleShot(50, lambda: self.outcome(self, Path(pdf)))

    def close(self):
        self.closed += 1


FORMATS = {"both": ["graphique", "ats"], "all": ["graphique", "ats", "word"]}


def run_export(window, monkeypatch, outcome, format="graphique", cvs=("generaliste",), check=None, final=False):
    def render(name, final=False, layout=None, output_suffix=None, **kwargs):
        path = engine.ROOT / "output" / f"CV_{name}{output_suffix or ''}.html"
        path.write_text("<html></html>", encoding="utf-8")
        return path

    monkeypatch.setattr(engine, "render_profile", render)
    monkeypatch.setattr(engine, "check_pdf", check or (lambda *args, **kwargs: 1))
    # the fake "PDF" has no text to read back: the read-back of a real printout is tested in test_pdf_verify.py
    monkeypatch.setattr(
        pdf_verify, "verify_pdf", lambda *args, **kwargs: pdf_verify.Verification(("texte extractible",), ())
    )
    window.pdf_renderer = FakeRenderer(window, outcome)
    for cv_id, box in window.exports_page.cv_rows.items():
        box.setChecked(cv_id in cvs)
    window.exports_page.set_formats(FORMATS.get(format, [format]))
    window.exports_page.draft.set_value("final" if final else "brouillon")
    window.exports_page.export_button.click()


def good(renderer, pdf):
    pdf.write_bytes(b"%PDF")
    renderer.finished.emit(True, pdf)


def test_pdf_export_runs_asynchronously_and_opens_results(window, monkeypatch):
    checked = []
    (engine.ROOT / "output").mkdir(exist_ok=True)
    (engine.ROOT / "output/CV_generaliste_graphique.pdf").write_bytes(b"old")
    run_export(
        window,
        monkeypatch,
        good,
        format="both",
        check=lambda pdf, label, max_pages=1, required_sections=(), titles=None: checked.append(
            (label, max_pages, tuple(required_sections))
        ),
    )
    assert window.busy and not any(button.isEnabled() for button in window.action_buttons)
    assert not window.exports_page.export_button.isEnabled()
    assert wait_until(lambda: not window.busy)
    assert all(button.isEnabled() for button in window.action_buttons)
    assert window.exports_page.export_button.isEnabled()
    seen = window.pdf_renderer.seen
    assert [item[0] for item in seen] == ["CV_generaliste_graphique.html", "CV_generaliste_ATS.html"]
    assert all(item[1].endswith(".pending.pdf") for item in seen)
    assert [item[0] for item in checked] == ["CV_generaliste_graphique", "CV_generaliste_ATS"]
    assert checked[0][1] == 1 and checked[0][2][0] == "profil"
    names = sorted(path.name for path in window.opened)
    assert names == ["CV_generaliste_ATS.pdf", "CV_generaliste_graphique_1.pdf"]  # the old PDF is never replaced
    assert (engine.ROOT / "output/CV_generaliste_graphique.pdf").read_bytes() == b"old"
    assert not list((engine.ROOT / "output").glob("*.pending.pdf"))
    assert "prêt" in window.status.text() and not window.errors
    assert window.pdf_renderer.closed == 1
    listed = [button.accessibleName() for button in window.exports_page.open_buttons]
    assert "Ouvrir CV_generaliste_ATS.pdf" in listed  # the list of the page shows what was just made


def test_the_format_chooses_what_is_printed(window, monkeypatch):
    for format, expected in (
        ("graphique", ["CV_web_graphique.html"]),
        ("ats", ["CV_web_ATS.html"]),
        ("both", ["CV_web_graphique.html", "CV_web_ATS.html"]),
    ):
        run_export(window, monkeypatch, good, format=format, cvs=("web",))
        assert wait_until(lambda: not window.busy)
        assert [item[0] for item in window.pdf_renderer.seen] == expected


def test_several_cvs_are_printed_one_after_the_other_and_the_folder_opens_for_many_files(window, monkeypatch):
    run_export(window, monkeypatch, good, format="both", cvs=("generaliste", "web"))
    assert wait_until(lambda: not window.busy)
    assert [item[0] for item in window.pdf_renderer.seen] == [
        "CV_generaliste_graphique.html",
        "CV_generaliste_ATS.html",
        "CV_web_graphique.html",
        "CV_web_ATS.html",
    ]
    assert window.opened == [engine.ROOT / "output"]  # four files: the folder, not four windows
    assert "4 PDF vérifiés" in window.status.text() and window.pdf_renderer.closed == 1
    assert len(list((engine.ROOT / "output").glob("*.pdf"))) == 4


def test_pdf_and_word_are_made_by_the_one_button_the_word_files_after_the_verified_pdf(window, monkeypatch):
    run_export(window, monkeypatch, good, format="all", cvs=("generaliste", "web"))
    assert window.exports_page.selection().count == 6
    assert wait_until(lambda: not window.busy)
    assert [item[0] for item in window.pdf_renderer.seen] == [
        "CV_generaliste_graphique.html",
        "CV_generaliste_ATS.html",
        "CV_web_graphique.html",
        "CV_web_ATS.html",
    ]
    output = engine.ROOT / "output"
    assert sorted(path.name for path in output.glob("*.docx")) == [
        "CV_Camille_generaliste_Word.docx",
        "CV_Camille_web_Word.docx",
    ]
    assert len(list(output.glob("*.pdf"))) == 4 and not window.errors
    assert "4 PDF vérifiés" in window.status.text() and "Word créé" in window.status.text()
    assert len(window.exports_page.history.rows) == 6  # the history shows all six files


def test_a_failing_pdf_writes_no_word_file(window, monkeypatch):
    def bad(renderer, pdf):
        renderer.finished.emit(False, "Impression impossible")

    run_export(window, monkeypatch, bad, format="all")
    assert wait_until(lambda: not window.busy)
    assert window.errors and not list((engine.ROOT / "output").glob("*.docx"))  # Word only follows verified PDF


def test_each_cv_is_checked_with_its_own_settings(window, monkeypatch):
    seen = []
    editor(window, "web").pages_combo.setCurrentIndex(1)
    run_export(
        window,
        monkeypatch,
        good,
        cvs=("generaliste", "web"),
        check=lambda pdf, label, max_pages=1, required_sections=(), titles=None: seen.append((label, max_pages)),
    )
    assert wait_until(lambda: not window.busy)
    assert seen == [("CV_generaliste_graphique", 1), ("CV_web_graphique", 2)]


def test_a_failure_on_a_later_cv_names_it_and_keeps_the_pdfs_of_the_first(window, monkeypatch):
    def check(pdf, label, max_pages=1, required_sections=(), titles=None):
        if "web" in label:
            raise ValueError(f"{label} dépasse 1 page(s) A4")

    run_export(window, monkeypatch, good, cvs=("generaliste", "web"), check=check)
    assert wait_until(lambda: not window.busy)
    assert window.errors[-1][0] == "Export impossible" and window.errors[-1][1].startswith("Web : ")
    assert (engine.ROOT / "output/CV_generaliste_graphique.pdf").is_file()
    assert not (engine.ROOT / "output/CV_web_graphique.pdf").exists() and not window.opened
    assert not list((engine.ROOT / "output").glob("*.pending*"))


def test_pdf_export_failure_keeps_previous_pdf(window, monkeypatch):
    def outcome(renderer, pdf):
        pdf.write_bytes(b"partial")
        renderer.finished.emit(True, pdf)

    def check(pdf, label, max_pages=1, required_sections=(), titles=None):
        raise ValueError(f"{label} dépasse 1 page(s) A4")

    (engine.ROOT / "output").mkdir(exist_ok=True)
    (engine.ROOT / "output/CV_generaliste_graphique.pdf").write_bytes(b"old")
    run_export(window, monkeypatch, outcome, check=check)
    assert wait_until(lambda: not window.busy)
    assert window.errors[-1][0] == "Export impossible" and "dépasse" in window.errors[-1][1]
    assert not window.errors[-1][1].startswith("Généraliste :")  # one CV: the message as it always was
    assert "précédent est conservé" in window.status.text()
    assert (engine.ROOT / "output/CV_generaliste_graphique.pdf").read_bytes() == b"old"
    assert not list((engine.ROOT / "output").glob("*.pending*"))
    assert all(button.isEnabled() for button in window.action_buttons) and not window.opened


def test_the_final_render_error_is_shown_without_starting_an_export(window):
    edit(window, lambda profile: profile.update(a_confirmer=["Vérifier le numéro"]))
    window.exports_page.draft.set_value("final")
    window.export()
    assert not window.busy and window._export is None
    assert window.errors[-1][0] == "Export impossible" and "Export final bloqué" in window.errors[-1][1]
    assert (
        model.load_profile(engine.ROOT)["a_confirmer"] == [] and window.dirty
    )  # nothing saved: the export is not a save


def test_no_export_without_a_ticked_cv(window):
    for box in window.exports_page.cv_rows.values():
        box.setChecked(False)
    assert not window.exports_page.export_button.isEnabled()
    assert "Cochez au moins un CV" in window.exports_page.reason.text()
    assert window.exports_page.export_button.text() == "Exporter"
    window.export()  # the menu or a shortcut could still ask
    assert not window.busy and window._export is None and "Cochez au moins un CV" in window.status.text()


def test_no_export_without_a_format(window):
    page = window.exports_page
    page.set_formats([])
    assert not page.export_button.isEnabled() and "Choisissez au moins un format" in page.reason.text()
    assert page.selection().count == 0
    window.export()
    assert not window.busy and window._export is None and "au moins un format" in window.status.text()
    page.set_formats(["word"])
    assert page.export_button.isEnabled() and page.reason.isHidden()


def test_closing_rules(window):
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()  # nothing to save

    window.mark_dirty()
    answers = iter(["cancel", "save", "discard"])
    window.ask_unsaved = lambda: next(answers)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted()
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted() and not window.dirty  # saved

    window.mark_dirty()
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()  # ignored

    window.busy = True
    infos = []
    window.show_info = lambda title, text: infos.append(title)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted() and infos == ["Export en cours"]
    window.busy = False


def visible_scroll_page(window):
    current = window.stack.currentWidget()
    if current is window.spaces[CVS]:
        return window.pages[CV_EDIT_PAGE if window.cv_stack.currentWidget() is window.cv_edit_page else CV_LIST_PAGE]
    return next((page for page in window.pages.values() if page is current), None)


def test_layout_fits_the_minimum_size_and_every_control_is_named(window):
    assert (window.minimumWidth(), window.minimumHeight()) == (900, 600)
    assert window.minimumSizeHint().width() <= 900 and window.minimumSizeHint().height() <= 600
    window.resize(900, 600)
    window.show()
    for key in (HOME, PROFILE, CVS, APPEARANCE, EXPORTS, PREVIEW):
        window.show_page(key)
        for view in (CV_LIST_PAGE, CV_EDIT_PAGE) if key == CVS else (None,):
            if view == CV_EDIT_PAGE:
                window.show_cv(window.cv_ids[0])
            elif view == CV_LIST_PAGE:
                window.close_cv()
            QApplication.processEvents()
            page = visible_scroll_page(window)
            if page is not None:
                assert page.widget().minimumSizeHint().width() <= page.viewport().width(), key
                assert not page.grab().isNull()
            else:
                assert window.spaces[key].minimumSizeHint().width() <= window.stack.width(), key
    for widget_type in (QLineEdit, QPlainTextEdit, QComboBox, QCheckBox):
        for widget in window.findChildren(widget_type):
            if widget.objectName() == "qt_spinbox_lineedit" or widget.parent() is None:
                continue
            name = widget.accessibleName() or (widget.text() if isinstance(widget, QCheckBox) else "")
            assert name, f"{widget_type.__name__} without accessible name"
    for button in window.findChildren(QToolButton):
        if not (button.objectName().startswith("qt_") or isinstance(button.parent(), QLineEdit)):
            # (Qt's own: the overflow button of the menu bar, the clear button of a search box)
            assert button.toolTip() and button.accessibleName()


def test_identity_is_defined_in_the_theme_only(window):
    assert theme.APP_NAME in window.windowTitle()
    assert not theme.mascot(64).isNull() and not theme.app_icon().isNull() and not theme.background().isNull()
    assert theme.title_font() != "Consolas"
    assert os.fspath(engine.ROOT) != os.fspath(Path.home() / "Documents" / "SeaV")


def test_keyboard_shortcuts_save_and_preview(window, monkeypatch):
    from PySide6.QtGui import QShortcut

    shortcuts = {shortcut.key().toString(): shortcut for shortcut in window.findChildren(QShortcut)}
    assert {"Ctrl+S", "Ctrl+P"} <= set(shortcuts)
    name_box(window).setText("Au clavier")
    shortcuts["Ctrl+S"].activated.emit()
    assert not window.dirty and model.load_profile(engine.ROOT)["nom"] == "Au clavier"

    previews = []
    monkeypatch.setattr(window, "preview", lambda: previews.append(True))
    shortcuts["Ctrl+P"].activated.emit()
    window.busy = True  # no action while an export runs
    shortcuts["Ctrl+P"].activated.emit()
    window.busy = False
    assert previews == [True]


# -- eye, arrows, undo and redo, menus
def test_cv_lists_are_eyes_not_text_and_keep_the_saved_format(window):
    ed = editor(window, "web")
    assert set(ed.lists) >= {MISSIONS, "competences", "projets", "rubriques:graphique", "rubriques:ats"}
    assert shown(window, "web", MISSIONS) == ["accueil"]  # "caisse" exists but this CV hides it
    assert shown(window, "web", "rubriques:ats") == list(model.DEFAULT_ATS_SECTIONS)
    assert window._current_model()[1] == {key: model.normalise_cv(cv) for key, cv in window.base["cvs"].items()}


def test_eye_hides_without_erasing_and_arrows_reorder(window):
    by_id = {row.identifier: row for row in rows(window, "web", MISSIONS)}
    by_id["caisse"].eye.click()  # was hidden: now shown, after "accueil"
    assert shown(window, "web", MISSIONS) == ["accueil", "caisse"]
    by_id["caisse"].up.click()
    assert shown(window, "web", MISSIONS) == ["caisse", "accueil"]
    by_id["caisse"].eye.click()
    by_id["accueil"].eye.click()
    assert shown(window, "web", MISSIONS) == []
    assert window.dirty and window.cvs["web"]["experiences"][0]["missions"] == []
    assert window.save() is True
    assert model.load_cv(engine.ROOT, "web")["experiences"][0]["missions"] == []
    assert model.load_profile(engine.ROOT)["experiences"][0]["missions"].keys() == {"accueil", "caisse"}  # data kept
    sections = rows(window, "web", "rubriques:graphique")
    assert not sections[0].up.isEnabled() and not sections[-1].down.isEnabled()
    assert all(row.eye.toolTip() and row.eye.accessibleName() for row in sections)


def test_the_rows_say_what_they_are_in_words_and_never_show_an_identifier(window):
    texts = [row.label.text() for row in rows(window, "web", MISSIONS)]
    assert texts == ["Accueillir les clients.", "Tenir la caisse."]
    assert [row.label.text() for row in rows(window, "web", "projets")] == ["Alpha"]
    assert [row.label.text() for row in rows(window, "web", "competences")] == ["Bureautique"]
    cards = [label.text() for label in window.cv_editor.findChildren(QLabel, "cardTitle")]
    assert "Expériences professionnelles" in cards and not any("exp-" in text for text in cards)
    assert window.cv_editor.disclosures[MISSIONS].button.text() == "Missions · 1/2"


def test_a_new_project_group_and_mission_arrive_hidden_in_every_cv_and_say_so(window):
    def add(profile):
        profile["projets"]["beta"] = model.PROJECT_SPEC | {"nom": "Beta"}
        profile["competences"]["#2"] = {"titre": "Web", "elements": []}
        profile["experiences"][0]["missions"]["nouvelle"] = "Une mission de plus."

    edit(window, add)
    window.show_page(CVS)  # the CVs follow the profile
    for name in CV_IDS:
        assert shown(window, name, "projets") == ["alpha"] and shown(window, name, "competences") == ["#1"]
        assert "beta" in [row.identifier for row in rows(window, name, "projets")]
        assert "#2" in [row.identifier for row in rows(window, name, "competences")]
        assert shown(window, name, MISSIONS) == ["accueil"]
        assert "nouvelle" in [row.identifier for row in rows(window, name, MISSIONS)]
    beta = next(row for row in rows(window, "web", "projets") if row.identifier == "beta")
    assert beta.note.text() == "Nouveau : masqué dans ce CV" and not beta.note.isHidden()
    beta.eye.click()
    assert window.cvs["web"]["projets"] == ["alpha", "beta"]


def test_what_was_removed_from_the_profile_leaves_the_cvs_and_the_saved_cvs(window):
    edit(window, lambda profile: (profile["projets"].pop("alpha"), profile["competences"].pop("#1")))
    edit(window, lambda profile: profile["experiences"][0]["missions"].pop("accueil"))
    window.show_page(CVS)
    for name in CV_IDS:
        assert [row.identifier for row in rows(window, name, "projets")] == []
        assert shown(window, name, "competences") == [] and shown(window, name, MISSIONS) == []
    assert window.save() is True
    for name in CV_IDS:
        cv = model.load_cv(engine.ROOT, name)
        assert cv["projets"] == [] and cv["competences"] == [] and cv["experiences"][0]["missions"] == []
        engine.render_profile(name)  # every CV still builds


def test_a_new_experience_with_missions_gets_its_own_list_with_everything_shown(window):
    edit(
        window,
        lambda profile: profile["experiences"].append(
            model.blank_item("experiences", "exp-9")
            | {"poste": "Vendeur", "entreprise": "Marché", "missions": {"v": "Vendre"}}
        ),
    )
    window.show_page(CVS)
    for name in CV_IDS:  # ADR 0015: a new experience is hidden in every CV and flagged as new
        assert "exp-9" not in shown(window, name, "experiences")
        assert window.cv_editor.lists["experiences"].row("exp-9").note.text() == NEW_NOTE
    assert window.cv_editor.disclosures["missions:exp-9"].button.text().startswith("Missions · ")
    assert window.save() is True
    assert all(e["id"] != "exp-9" for e in model.load_cv(engine.ROOT, "web")["experiences"])
    box = editor(window, "web").lists["experiences"]  # the user shows it: it arrives with all its missions
    box.row("exp-9").eye.setChecked(True)
    assert shown(window, "web", "missions:exp-9") == ["v"]
    assert window.save() is True
    assert model.load_cv(engine.ROOT, "web")["experiences"][-1] == {"id": "exp-9", "missions": ["v"]}


def test_typed_values_survive_the_rebuild_of_the_cv_editor(window):
    ed = editor(window, "web")
    ed.title_edit.setText("Mon titre")
    ed.hook_edit.setPlainText("Mon accroche")
    edit(window, lambda profile: profile["projets"].update(beta=model.PROJECT_SPEC | {"nom": "Beta"}))
    window.show_page(CVS)
    assert (
        window.cv_editor.title_edit.text() == "Mon titre" and window.cv_editor.hook_edit.toPlainText() == "Mon accroche"
    )
    assert window.cvs["web"]["titre"] == "Mon titre" and not window.errors


def test_the_cv_editor_is_rebuilt_only_after_the_profile_changed(window):
    ed = editor(window, "web")
    first = ed.title_edit
    window.show_page(CVS)
    assert window.cv_editor.title_edit is first  # nothing changed: the same widgets
    edit(window, lambda profile: profile.update(localisation="Paris"))
    window.show_page(CVS)
    assert window.cv_editor.title_edit is not first and not window._editor_stale


def test_undo_and_redo_walk_through_the_edits(window):
    assert not window.undo_action.isEnabled() and not window.redo_action.isEnabled()
    name_box(window).setText("Première")
    window._commit_history()
    name_box(window).setText("Seconde")
    rows(window, "web", "projets")[0].eye.click()
    window.appearance.colors["--navy"].setText("#123ABC")
    window.undo()  # the three changes since the first step are one step: commit them, then go back over them
    assert name_box(window).text() == "Première"
    assert shown(window, "web", "projets") == ["alpha"]
    assert window.appearance.colors["--navy"].text() == "#00192d"
    window.undo()
    assert name_box(window).text() == "Camille Martin"
    assert not window.dirty and not window.undo_action.isEnabled()  # back on the saved state
    window.redo()
    window.redo()
    assert name_box(window).text() == "Seconde"
    assert shown(window, "web", "projets") == []
    assert window.appearance.colors["--navy"].text() == "#123ABC"
    assert window.dirty and not window.redo_action.isEnabled()
    name_box(window).setText("Autre")  # a new edit drops what could have been redone
    window.undo()
    window.undo()
    assert name_box(window).text() == "Première"
    window.redo()
    window.redo()
    assert name_box(window).text() == "Autre"


def test_undo_after_adding_content_and_after_saving(window):
    edit(
        window,
        lambda profile: profile["formations"].append(model.blank_item("formations", "for-2") | {"titre": "Licence"}),
    )
    window.undo()
    assert len(window.profile["formations"]) == 1
    window.redo()
    assert len(window.profile["formations"]) == 2
    assert window.save() is True and not window.dirty
    window.undo()  # the saved state is not the oldest one: undoing leaves the file behind
    assert window.dirty and len(window.profile["formations"]) == 1
    window.redo()
    assert not window.dirty


def test_undo_brings_back_what_a_profile_edit_took_out_of_the_cv_pages(window):
    window.show_page(CVS)
    edit(window, lambda profile: profile["projets"].pop("alpha"))
    window._commit_history()
    window.show_page(CVS)
    assert shown(window, "web", "projets") == []
    window.undo()
    assert "alpha" in window.profile["projets"] and shown(window, "web", "projets") == ["alpha"]
    assert window.save() is True and model.load_cv(engine.ROOT, "web")["projets"] == ["alpha"]


def test_the_history_of_a_profile_edit_made_while_a_cv_page_is_not_synced_is_canonical(window):
    """Syncing the pages is not an edit: it adds no step to the history."""
    edit(window, lambda profile: profile["projets"].pop("alpha"))
    window._commit_history()
    assert window._history.can_undo
    steps = len(window._history._states)
    window.show_page(CVS)  # rebuilds the pages
    window._commit_history()
    assert len(window._history._states) == steps


def test_a_change_in_the_cv_editor_is_an_undo_step_and_undo_rebuilds_the_open_editor(window):
    ed = editor(window, "web")
    ed.title_edit.setText("Autre titre")
    window._commit_history()
    assert window.undo_action.isEnabled()
    window.undo()
    assert window.cv_editor.title_edit.text() == "Titre web" and window.cvs["web"]["titre"] == "Titre web"
    assert not window.dirty
    window.redo()
    assert window.cv_editor.title_edit.text() == "Autre titre" and window.dirty


def test_menus_arrows_and_shortcuts(window):
    keys = [action.shortcut().toString() for action in (window.undo_action, window.redo_action)]
    assert keys[0] == "Ctrl+Z" and "Ctrl+Y" in [s.toString() for s in window.redo_action.shortcuts()]
    name_box(window).setText("Par la flèche")
    window._commit_history()
    window.undo_action.trigger()
    assert name_box(window).text() == "Camille Martin"
    window.redo_action.trigger()
    assert name_box(window).text() == "Par la flèche"
    titles = [
        action.text() for action in window.findChildren(QAction) if action.text().startswith(("Enreg", "Aperçu\t"))
    ]
    assert len(titles) == 2
    window._set_busy(True)
    assert not any(action.isEnabled() for action in window.menu_actions)
    window._set_busy(False)
    assert all(action.isEnabled() for action in window.menu_actions)


def test_the_window_keeps_the_system_frame_and_can_be_maximised_and_shown_full_screen(window):
    assert not window.windowFlags() & Qt.WindowType.FramelessWindowHint
    window.showMaximized()
    assert window.isMaximized()
    window.showFullScreen()
    assert window.isFullScreen()
    window.showNormal()
    assert not window.isMaximized() and not window.isFullScreen()


def test_the_menu_bar_holds_the_four_menus_and_go_to_changes_the_page(window):
    bar = window.findChild(QMenuBar)
    menus = {action.text().replace("&", ""): action.menu() for action in bar.actions()}
    assert list(menus) == ["Fichier", "Édition", "Affichage", "Aller à"]
    assert "Enregistrer" in [action.text().split("\t")[0] for action in menus["Fichier"].actions()]
    window.space_actions[EXPORTS].trigger()
    assert window.stack.currentWidget() is window.spaces[EXPORTS]


def test_the_cv_editor_speaks_plainly(window):
    ed = editor(window, "web")
    assert [ed.format_combo.itemText(i) for i in range(2)] == ["CV graphique", "CV ATS"]
    assert ed.title_edit.accessibleName() == "Titre du CV Web"
    assert ed.pages_combo.accessibleName() == "Nombre de pages maximum du CV Web"
    assert window.base["cvs"]["web"]["nom"] == "Web"  # the name is not edited here (Renommer): it stays in the model
    assert "nom" in window.cvs["web"]


def test_starter_editors_show_no_raw_key_or_identifier(app, workspace):
    win = MainWindow()
    try:
        for cv_id in win.cv_ids:
            win.show_cv(cv_id)
            for label in win.cv_editor.findChildren(QLabel):
                text = label.text()
                assert not re.search(r"\b(?:exp|for|lan|ele|mis|com|pro)-\d|#\d", text), text
            for label in win.cv_editor.findChildren(QLabel, "cardTitle"):
                assert not label.text()[0].islower(), label.text()
        assert win.cvs["generaliste"]["max_pages"] == 1
    finally:
        win.dirty = False
        win.close()


def test_interrupted_exports_are_cleaned_at_start(app, tmp_path):
    root = make_workspace(tmp_path / "workspace")
    engine.set_root(root)
    (root / "output").mkdir(exist_ok=True)
    (root / "output" / "CV_x.pending.pdf").write_bytes(b"half")
    (root / "output" / "CV_x.pdf").write_bytes(b"kept")
    win = MainWindow()
    win.dirty = False
    win.close()
    assert [path.name for path in (root / "output").iterdir()] == ["CV_x.pdf"]


def test_invalid_colour_is_explained_in_words_and_a_leading_space_is_accepted(window):
    page = window.appearance
    field_ = page.colors["--navy"]
    field_.setText("#12")
    assert not page.problems["--navy"].isHidden() and "#123ABC" in page.problems["--navy"].text()
    assert field_.accessibleDescription()
    field_.setText(" #123ABC")  # no length cap: a pasted space is stripped on save
    assert page.problems["--navy"].isHidden()
    assert window.save() is True
    assert "--navy: #123ABC;" in (engine.ROOT / "styles/theme.css").read_text(encoding="utf-8")


def test_the_page_header_is_a_panel_and_no_scroll_area_takes_the_keyboard(window):
    assert all(page.focusPolicy() == Qt.FocusPolicy.NoFocus for page in window.pages.values())
    for key in (APPEARANCE, EXPORTS):
        assert window.pages[key].widget().findChild(QFrame, "pageHeader")
    for space in (PROFILE, CVS):
        assert window.spaces[space].findChild(QFrame, "pageHeader")
    assert CV_LIST_PAGE in window.pages and CV_EDIT_PAGE in window.pages
    assert all(isinstance(page, QScrollArea) for page in window.pages.values())


# -- the v2 model behind the editor: ids, migration notice, dynamic CV list, refusals
def test_the_profile_the_editor_returns_is_saved_with_its_ids_and_nothing_else_changes(window):
    edit(window, lambda profile: profile["formations"][0].update(titre="Licence"))
    edit(window, lambda profile: profile["experiences"][1].update(poste="Aide municipale"))
    assert window.save() is True
    profile = model.load_profile(engine.ROOT)
    assert profile["formations"][0]["id"] == "for-1" and profile["experiences"][1]["id"] == "exp-2"
    assert profile["formations"][0]["titre"] == "Licence" and profile["experiences"][1]["poste"] == "Aide municipale"
    assert [chip["id"] for chip in profile["competences"]["#1"]["elements"]] == ["ele-1", "ele-2"]


def test_a_new_formation_reaches_every_cv_and_keeps_its_id_across_saves(window):
    edit(
        window,
        lambda profile: profile["formations"].append(model.blank_item("formations", "for-77") | {"titre": "Master"}),
    )
    assert window.save() is True
    assert window.save() is True
    assert [item["id"] for item in model.load_profile(engine.ROOT)["formations"]] == ["for-1", "for-77"]
    assert window.base["profile"]["formations"][1]["id"] == "for-77"
    assert all(model.load_cv(engine.ROOT, name)["formations"] == ["for-1"] for name in CV_IDS)  # new: hidden (ADR 0015)


def test_the_graphic_format_can_hide_a_link_and_a_project(window):
    def hide(profile):
        profile["liens"][0]["masquer_graphique"] = True
        profile["projets"]["alpha"]["masquer_graphique"] = True

    edit(window, hide)
    assert window.save() is True
    html = engine.render_profile("web", layout="visuel").read_text(encoding="utf-8")
    assert 'href="https://example.org"' not in html and "Alpha" not in html
    ats = engine.render_profile("web", layout="ats").read_text(encoding="utf-8")
    assert "Alpha" in ats and 'href="https://example.org"' not in ats  # the link is still hidden in the ATS format


def test_the_cv_list_follows_the_files_of_the_workspace(app, tmp_path):
    root = make_workspace(tmp_path / "workspace", ("mobile", "api"))
    model.save_cv(root, cv_document("zeta", 0) | {"nom": "Premier de la liste"})
    engine.set_root(root)
    win = MainWindow()
    try:
        assert win.cv_ids == ["zeta", "mobile", "api"]  # sorted by (ordre, id): the CV file says the order
        assert [win.version_combo.itemData(i) for i in range(3)] == ["zeta", "mobile", "api"]
        assert [win.version_combo.itemText(i) for i in range(3)] == ["Premier de la liste", "Mobile", "Api"]
        assert list(win.exports_page.cv_rows) == ["zeta", "mobile", "api"]
        assert list(win.cv_list.tiles) == ["zeta", "mobile", "api"]
        win.show_cv("api")
        assert win.cv_stack.currentWidget() is win.cv_edit_page and win.cv_editor.cv_id == "api"
        win.version_combo.setCurrentIndex(2)
        assert win._preview_input().name == "api" and win._preview_input().documents["cv"]["id"] == "api"
    finally:
        win.dirty = False
        win.close()


def test_a_v1_workspace_is_migrated_at_launch_and_the_notice_is_shown_once(app, tmp_path, monkeypatch):
    import shutil

    root = tmp_path / "ancien"
    shutil.copytree(Path(__file__).parent / "fixtures" / "v1_workspace", root)
    monkeypatch.setattr(workspace, "last_migration", None)
    monkeypatch.setattr(engine, "ROOT", engine.ROOT)
    engine.set_root(root, library_code="fr")  # (the launcher asks the language first; see test_migration_v3)
    assert (root / "profil.yaml").is_file() and not (root / "data").exists() and not (root / "versions").exists()
    win = MainWindow()
    try:
        assert win.status.text().startswith("Vos données ont été mises à jour vers le nouveau format")
        assert "bibliothèque « Français »" in win.status.text()
        assert (
            "backups\\migration-v2-" in win.status.text()
            and "backups\\migration-v1-" in win.status.text()
            and win.status.property("level") == "success"
        )
        assert win.cv_ids == ["generaliste", "backend", "logiciel", "web"]
        assert win.profile["formations"][0]["id"] == "for-1" and not win.dirty
        assert workspace.last_migration is None
    finally:
        win.dirty = False
        win.close()
    again = MainWindow()
    try:
        assert again.status.text().startswith("Bienvenue")  # the notice is not shown a second time
    finally:
        again.dirty = False
        again.close()


def make_unshowable(root):
    """A valid workspace without any CV: the window needs at least one."""
    for path in (root / "cvs").glob("*.yaml"):
        path.unlink()


def test_the_window_refuses_a_workspace_without_cv_and_writes_nothing(app, tmp_path):
    root = make_workspace(tmp_path / "workspace")
    make_unshowable(root)
    engine.set_root(root)
    before = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}

    with pytest.raises(model.ModelError, match="au moins un CV"):
        MainWindow()

    assert {path: path.read_bytes() for path in root.rglob("*") if path.is_file()} == before


def test_the_window_opens_a_cv_that_hides_formations_and_has_its_own_ats_lists(app, tmp_path):
    root = make_workspace(tmp_path / "workspace")
    cv = model.load_cv(root, "web")
    cv["formations"] = []
    cv["formats"]["ats"]["langues"] = ["lan-2"]
    model.save_cv(root, cv)
    engine.set_root(root)
    win = MainWindow()
    try:
        win.show_cv("web")
        assert win.cv_editor.lists["formations"].shown_identifiers() == []
        assert win.cv_editor.lists["langues:ats"].shown_identifiers() == ["lan-2"]
        assert win.cv_editor.switches["langues"].text() == "Même sélection pour le CV ATS"
        assert not win.dirty and win.save() is True
        assert model.load_cv(root, "web") == model.normalise_cv(cv)  # opened and saved without any loss
    finally:
        win.dirty = False
        win.close()


def test_the_window_refuses_a_newer_format_and_writes_nothing(app, tmp_path):
    root = make_workspace(tmp_path / "workspace")
    path = root / "profil.yaml"
    path.write_bytes(path.read_bytes().replace(b"format_version: 3", b"format_version: 9"))
    engine.set_root(root)
    before = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}

    with pytest.raises(model.FormatVersionError, match="version plus récente"):
        MainWindow()

    assert {path: path.read_bytes() for path in root.rglob("*") if path.is_file()} == before


def test_the_launcher_shows_a_french_dialog_for_a_newer_format_and_for_a_workspace_the_editor_cannot_show(tmp_path):
    """A real launch in its own process (a second QApplication cannot live here); the dialog is replaced by print."""
    import subprocess
    import sys

    script = (
        "from PySide6.QtWidgets import QMessageBox\n"
        "QMessageBox.critical = staticmethod(lambda parent, title, text: print('DIALOG<<' + text + '>>'))\n"
        "from seav.__main__ import main\n"
        "raise SystemExit(main([]))\n"
    )

    def launch(root):
        env = {**os.environ, "SEAV_HOME": str(root), "PYTHONPATH": str(Path(__file__).parents[1] / "src")}
        done = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", script], env=env, capture_output=True, text=True, encoding="utf-8"
        )
        return done.returncode, done.stdout

    newer = make_workspace(tmp_path / "newer")
    path = newer / "profil.yaml"
    path.write_bytes(path.read_bytes().replace(b"format_version: 3", b"format_version: 9"))
    code, output = launch(newer)
    assert code == 1 and "DIALOG<<" in output and "Mettez l’application à jour" in output

    limited = make_workspace(tmp_path / "limited")
    make_unshowable(limited)
    code, output = launch(limited)
    assert code == 1 and "Impossible d’ouvrir vos fichiers" in output and "au moins un CV" in output

    broken = tmp_path / "broken"
    (broken / "data").mkdir(parents=True)
    (broken / "data" / "profil.yaml").write_text("nom: [pas fermé\n", encoding="utf-8")
    code, output = launch(broken)
    assert code == 1 and "DIALOG<<" in output and "profil.yaml" in output
    assert (broken / "data" / "profil.yaml").read_text(encoding="utf-8") == "nom: [pas fermé\n"  # v1 untouched


def test_the_preview_ignores_blank_and_duplicate_language_rows_like_a_saved_cv(window):
    def messy(profile):
        profile["langues"] += [
            {"id": "lan-8", "nom": "", "niveau": ""},
            {"id": "lan-9", "nom": "anglais", "niveau": "C2"},
        ]

    edit(window, messy)

    shown_languages = window._preview_input().documents["profil"]["langues"]

    assert [(row["nom"], row["niveau"]) for row in shown_languages] == [
        ("Français", "langue maternelle"),
        ("Anglais", "B2"),
    ]
    assert window.save() is False  # a draft is previewed anyway; the save refuses what the model refuses
    assert "angue" in window.errors[-1][1]


def test_moving_a_skill_to_another_category_keeps_it_in_the_cv_that_chose_it(window):
    competences = window.profile_editor._data["competences"]
    competences["#2"] = {"titre": "Web", "elements": [{"id": "ele-10", "texte": "HTML"}]}
    cv = window.cvs["web"]
    cv["pastilles"] = {"#1": ["ele-1", "ele-2"], "#2": ["ele-10"]}  # a CV that chose its chips one by one
    group = competences["#1"]
    chip = group["elements"][1]

    window.profile_editor._move_chip(group, 1, "#2")

    assert competences["#2"]["elements"][-1] == chip
    assert cv["pastilles"] == {"#1": ["ele-1"], "#2": ["ele-10", "ele-2"]}
