"""A workspace whose French library is empty and whose CVs are all English: the CVs are found, previewed and exported
(from what is typed, without saving), each with its own library. Fictional data only."""

from __future__ import annotations

import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QLabel, QPushButton

from seav import cv_manager, engine, libraries, model, pdf_verify, progress
from seav.home import MAX_RECENT
from seav.profile_editors import SPACE_COMMON, SPACE_LIBRARY
from seav.window import EXPORTS, PROFILE, MainWindow

EN_IDS = ("en-web", "en-data", "en-lead", "en-mobile", "en-cloud")


class FakeRenderer(QObject):
    """Prints nothing and answers later, as the real one does (never inside `render`)."""

    finished = Signal(bool, object)

    def __init__(self, parent, succeed=True):
        super().__init__(parent)
        self.succeed = succeed
        self.pages: list[str] = []

    def render(self, html, pdf):
        self.pages.append(Path(html).read_text(encoding="utf-8"))
        if self.succeed:
            Path(pdf).write_bytes(b"%PDF")
        QTimer.singleShot(20, lambda: self.finished.emit(self.succeed, Path(pdf) if self.succeed else "Panne simulée"))

    def close(self):
        pass


def build(root: Path) -> None:
    """French library empty, five CVs in English (the English library is the demo's copy, with its own place)."""
    ws = model.load_workspace(root)
    ws = libraries.duplicate(ws, "fr", "en", "English")
    ws.libraries["fr"] = model.normalise_library({}, "fr")
    ws.libraries["en"]["localisation"] = "London"
    ws.cvs = {}
    for path in (root / model.CVS_DIR).glob("*.yaml"):  # a save never deletes: the demo's French CVs go by hand
        path.unlink()
    profile = model.compose(ws.common, ws.libraries["en"])
    for order, (cv_id, name) in enumerate(zip(EN_IDS, ("Web", "Data", "Lead", "Mobile", "Cloud"), strict=True), 1):
        cv = cv_manager.blank_cv(profile, cv_id, name, order=order, langue="en")
        cv_manager.select_everything(profile, cv)
        ws.cvs[cv_id] = cv
    model.save_workspace(root, ws)


@pytest.fixture
def window(qt_app, workspace):
    build(workspace)
    win = MainWindow()
    win.errors = []
    win._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    win.show_error = lambda title, text, status=None: win.errors.append((title, text))
    win.opened = []
    win.open_path = lambda path: win.opened.append(Path(path))
    win.browsed = []
    win.open_in_browser = lambda html: win.browsed.append(Path(html))
    yield win
    win.dirty = False
    win.close()


def disk(root: Path) -> dict[str, bytes]:
    """Everything a save would touch (the output folder is where exports go)."""
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in root.rglob("*")
        if p.is_file() and p.relative_to(root).parts[0] not in ("backups", "recovery", "output", ".seav-write.lock")
    }


def test_the_cvs_of_the_other_languages_are_listed_everywhere(window):
    assert window.library_code == "fr" and not window.cvs and set(window.other_cvs) == set(EN_IDS)
    assert list(window.exports_page.cv_rows) == list(EN_IDS)
    # the language is a badge of the row, not a suffix of the name
    assert all(
        row.language == "English" and "English" not in row.text() for row in window.exports_page.cv_rows.values()
    )
    assert window.version_combo.count() == 5
    window._refresh_home()
    assert len(window.home.recent_rows) == MAX_RECENT and window.home.recent_empty.isHidden()  # the 4 latest
    note = window.home.recent_note.text()
    assert "Langue active : Français" in note and "English (5)" in note
    assert "English (5)" in window.exports_page.picker.note.text()


def test_each_cv_is_resolved_with_its_own_library(window):
    window.libs["en"]["localisation"] = "Dublin"  # typed since the last switch: only the memory knows it
    documents = window._print_documents(["en-web"])["en-web"]
    assert documents["profil"]["localisation"] == "Dublin" and documents["cv"]["id"] == "en-web"
    window.version_combo.setCurrentIndex(window.version_combo.findData("en-data"))
    assert window._preview_input().name == "en-data"


def test_opening_a_cv_of_another_language_brings_its_library_on_screen(window):
    window.show_cv("en-lead")
    assert window.library_code == "en" and window._open_cv == "en-lead" and not window.dirty


def test_word_export_of_an_english_cv_prints_what_is_typed_and_saves_nothing(window, workspace):
    window.other_cvs["en-web"]["titre"] = "Unsaved headline"
    window.mark_dirty()
    before = disk(workspace)
    window.exports_page.select_cvs(["en-web"])
    window.exports_page.set_formats(["word"])
    window.export()
    files = list((workspace / "output").glob("*.docx"))
    assert len(files) == 1 and not window.errors
    with zipfile.ZipFile(files[0]) as package:
        assert "Unsaved headline" in package.read("word/document.xml").decode("utf-8")
    assert window.dirty and window.dirty_label.isVisible() is not None and not window.dirty_label.isHidden()
    assert disk(workspace) == before  # no save, no backup of the user's files
    assert "ne sont pas enregistrées" in window.status.text()


def test_a_multilingual_batch_prints_each_cv_with_its_own_profile(window, workspace, monkeypatch, pump):
    monkeypatch.setattr(engine, "check_pdf", lambda *args, **kwargs: 1)
    seen = []

    def verify(pdf, **kwargs):
        seen.append(kwargs["expected_text"])
        return pdf_verify.Verification(("texte extractible",), ())

    monkeypatch.setattr(pdf_verify, "verify_pdf", verify)
    window.pdf_renderer = FakeRenderer(window)
    window.other_cvs["en-data"]["titre"] = "Unsaved data headline"
    window.mark_dirty()
    before = disk(workspace)
    window.exports_page.select_cvs(["en-web", "en-data"])
    window.exports_page.set_formats(["graphique"])
    window.exports_page.export_button.click()
    assert pump(lambda: not window.busy and bool(window.pdf_renderer.pages), 30)
    assert len(window.pdf_renderer.pages) == 2 and not window.errors
    assert "Unsaved data headline" in window.pdf_renderer.pages[1] and "London" in window.pdf_renderer.pages[1]
    assert "Unsaved data headline" not in window.pdf_renderer.pages[0]
    assert len(seen) == 2 and window.dirty and disk(workspace) == before
    assert len(list((workspace / "output").glob("*.pdf"))) == 2


def test_a_failed_export_keeps_the_unsaved_state_and_the_old_pdfs(window, workspace, monkeypatch, pump):
    old = workspace / "output" / "old.pdf"
    old.parent.mkdir(exist_ok=True)
    old.write_bytes(b"old")
    window.other_cvs["en-web"]["titre"] = "Unsaved headline"
    window.mark_dirty()
    window.pdf_renderer = FakeRenderer(window, succeed=False)
    window.exports_page.select_cvs(["en-web"])
    window.exports_page.export_button.click()
    assert pump(lambda: not window.busy and bool(window.errors), 30)
    assert window.dirty and old.read_bytes() == b"old"
    assert not list((workspace / "output").glob("*.pending*"))


def test_the_second_export_of_the_same_cv_is_suffixed_never_overwritten(window, workspace, monkeypatch, pump):
    monkeypatch.setattr(engine, "check_pdf", lambda *args, **kwargs: 1)
    monkeypatch.setattr(pdf_verify, "verify_pdf", lambda *a, **k: pdf_verify.Verification(("texte extractible",), ()))
    window.exports_page.select_cvs(["en-web"])
    window.exports_page.set_formats(["graphique"])
    for _ in range(2):
        window.pdf_renderer = FakeRenderer(window)
        window.exports_page.export_button.click()
        assert pump(lambda: not window.busy and bool(window.pdf_renderer.pages), 30)
    names = sorted(path.name for path in (workspace / "output").glob("*.pdf"))
    assert len(names) == 2 and names[0].endswith("_graphique.pdf") and names[1].endswith("_graphique_1.pdf")


def test_the_exports_page_says_what_to_do_without_a_cv_and_never_certifies_nothing(window):
    window.show_page(EXPORTS)
    for box in window.exports_page.cv_rows.values():
        box.setChecked(False)
    window._refresh_quality()
    summary = window.exports_page.quality.summary.text()
    assert "Choisissez un CV pour lancer les contrôles" in summary and "Aucun problème" not in summary


# -- the language tab of Mon profil follows the library that is loaded
def checked_tab(window) -> str:
    """The code of the language whose tab is checked (or the shared space), as the person sees it."""
    selector = window.selector
    if selector.common_button.isChecked():
        return selector.COMMON
    return next(code for code, button in selector.languages.items() if button.isChecked())


def test_an_english_cv_opened_from_home_shows_the_english_tab_in_mon_profil(window):
    assert window.library_code == "fr" and checked_tab(window) == "fr"
    window.home.cv_open_requested.emit("en-lead")  # a recent CV of the home page
    window.show_page(PROFILE)
    assert window.library_code == "en" and checked_tab(window) == "en"
    assert window.profile_editor.profile()["localisation"] == "London"  # the fields are the English library's


def test_the_tab_follows_every_way_of_changing_the_library(window):
    window.cv_list.library_requested.emit("en")  # « Modifier la bibliothèque English » of Mes CV
    assert checked_tab(window) == "en"
    window.library_ctl.switch("fr")
    assert checked_tab(window) == "fr"
    window.selector.selected.emit("en")  # the language button itself
    assert checked_tab(window) == "en" and window.profile_editor.space() == SPACE_LIBRARY
    window.library_ctl.edit("fr")  # « Modifier » of the libraries dialog
    assert checked_tab(window) == "fr" and window.library_code == "fr"


def test_the_shared_space_stays_shown_when_a_cv_changes_the_library(window):
    window.show_page(PROFILE)
    window.profile_editor.set_space(SPACE_COMMON)
    assert checked_tab(window) == window.selector.COMMON
    window.show_cv("en-web")  # the library changes, the person was reading the shared data
    assert window.library_code == "en" and window.profile_editor.space() == SPACE_COMMON
    assert checked_tab(window) == window.selector.COMMON
    window.selector.selected.emit("en")  # back to the texts: the checked tab is the loaded library
    assert checked_tab(window) == "en"


def test_previewing_or_exporting_an_english_cv_from_french_keeps_the_french_library(window):
    window.library_ctl.switch("fr")
    window._print_documents(["en-web"])
    window.version_combo.setCurrentIndex(window.version_combo.findData("en-data"))
    window._preview_input()
    window.exports_page.selection_changed.emit()
    assert window.library_code == "fr" and checked_tab(window) == "fr" and not window.dirty


# -- the count and the help of Mes CV say which library they are about
def texts(widget) -> str:
    return " ".join(label.text() for label in widget.findChildren(QLabel))


def test_the_count_says_which_library_it_counts(window):
    page = window.cv_list
    assert window.library_code == "fr" and not window.cvs
    assert page.count.text() == "Aucun CV en Français · 5 en English"
    window.library_ctl.switch("en")
    assert page.count.text() == "5 CV"  # no other library holds a CV: nothing to tell apart
    window.library_ctl.switch("fr")
    page.set_others([])  # one library only: the plain count is enough
    assert page.count.text() == "Aucun CV"


def test_the_empty_list_points_to_the_cvs_of_the_other_languages(window):
    text = texts(window.cv_list.host)
    assert "Aucun CV dans cette langue" in text and "autres langues" in text


def test_the_help_of_the_other_languages_matches_the_open_button(window):
    page = window.cv_list
    help_text = texts(page.others_card)
    assert "Pour les ouvrir, modifiez" not in help_text and "Ouvrir ce CV" in help_text
    buttons = [button.text() for button in page.other_rows[0].findChildren(QPushButton)]
    assert buttons[:3] == ["Ouvrir ce CV", "Aperçu", "Exporter"]


# -- Accueil: the steps say which language they are about and lead to the CVs that exist
def test_the_steps_name_their_language(window):
    window._refresh_home()
    assert not window.home.steps_scope.isHidden()
    scope = window.home.steps_scope.text()
    assert "bibliothèque Français" in scope and "autres langues" in scope
    window.library_ctl.switch("en")
    window._refresh_home()
    assert "bibliothèque English" in window.home.steps_scope.text()


def test_a_library_without_cv_leads_to_the_cvs_of_the_other_language(window):
    elsewhere = window._elsewhere()
    assert elsewhere is not None and "Aucun CV en Français" in elsewhere[0] and "English (5)" in elsewhere[0]
    assert elsewhere[1] in EN_IDS
    from test_progress import completed  # a real person's profile: nothing else blocks the last step

    profile, _ = completed()
    last = progress.steps(profile, {}, progress.starter_example(), (), elsewhere)[-1]
    assert last.key == "export" and last.hint == elsewhere[0] and (last.space, last.section) == ("cvs", elsewhere[1])
    plain = progress.steps(profile, {}, progress.starter_example())[-1]
    assert plain.hint == "Créez un CV d’abord." and plain.space == "exports"
    window.home.go.emit(last.space, last.section)  # the card opens a CV that exists, in its own language
    assert window.library_code == "en" and window._open_cv == elsewhere[1]


def test_a_library_with_cvs_keeps_its_plain_steps(window):
    window.library_ctl.switch("en")
    assert window._elsewhere() is None
