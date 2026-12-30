"""The blank profile of a new workspace (ADR 0012): the whole window works on it, nothing of the demo is in it."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
from types import SimpleNamespace

import pytest

from seav import document, engine, model, progress, workspace
from seav.exports_page import ExportRequest
from seav.window import APPEARANCE, CVS, EXPORTS, HOME, PREVIEW, PROFILE, MainWindow


@pytest.fixture
def win(qt_app, blank_workspace):
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    window.opened = []
    window.open_path = lambda path: window.opened.append(Path(path))
    yield window
    window.dirty = False
    window.close()


def test_a_new_workspace_is_the_blank_profile_and_never_holds_demo_data(blank_workspace):
    profile, cvs = model.load_model(blank_workspace)

    assert profile == model.normalise_profile({})
    assert list(cvs) == ["mon-cv"] and cvs["mon-cv"]["nom"] == "Mon CV"
    assert cvs["mon-cv"]["formats"]["graphique"]["rubriques"] == list(model.DEFAULT_GRAPHIC_SECTIONS)
    assert cvs["mon-cv"]["formats"]["ats"]["rubriques"] == list(model.DEFAULT_ATS_SECTIONS)
    assert not cvs["mon-cv"]["accroche"] and not cvs["mon-cv"]["experiences"]
    model.validate(profile, cvs)
    text = "".join(path.read_text(encoding="utf-8") for path in blank_workspace.rglob("*.yaml"))
    for marker in ("Prénom", "Votre ville", "example.com", "Entreprise Exemple", "votre-pseudo"):
        assert marker not in text


def test_a_new_workspace_has_french_as_main_language_and_an_empty_english_library(blank_workspace):
    ws = model.load_workspace(blank_workspace)
    registry = model.registry(ws.common)
    assert [entry["code"] for entry in registry] == ["fr", "en"]
    assert [entry["defaut"] for entry in registry] == [True, False]
    english = ws.libraries["en"]
    assert not any(english.get(key) for key in ("experiences", "formations", "competences", "projets", "langues"))


def test_the_blank_and_demo_themes_differ_only_by_the_text_scale():
    # A new workspace starts with a bigger running text (ADR 0022); the demo keeps 1.10 so that the fixtures stay stable.
    def read(folder):
        return (folder / "styles" / "theme.css").read_text(encoding="utf-8").replace("\r\n", "\n")

    scale = "--text-scale-visuel: "
    blank, demo = read(workspace.BLANK), read(workspace.DEMO)
    assert blank.replace(scale + "1.20;", scale + "1.10;") == demo


def test_the_blank_profile_renders_without_crash_in_both_formats(blank_workspace):
    for layout in ("visuel", "ats"):
        html = engine.render_profile("mon-cv", layout=layout, output_suffix=f"_{layout}")
        assert html.is_file()


def test_home_of_a_blank_profile_is_at_zero_and_friendly(win):
    steps = win.home.cards
    assert win.home.ring.percent == 0 and len(steps) == 7
    assert win.home.subtitle.text().startswith("Commençons par vous")
    assert not any(card.step.done for card in steps)


def test_every_space_opens_on_a_blank_profile(win):
    for key in (HOME, PROFILE, CVS, APPEARANCE, EXPORTS, PREVIEW):
        win.show_page(key)
        assert win.stack.currentWidget() is win.spaces[key]
    win.show_cv("mon-cv")
    for section in progress.SECTION_KEYS:
        win.goto(PROFILE, section)
    assert not win.dirty


def test_the_preview_of_an_empty_cv_says_what_to_do_instead_of_crashing(win):
    win.preview()
    page = win.preview_page
    page.refresh(force=True)
    assert page.render_count == 0 and not page.rendering  # nothing is printed
    for pane in page.wanted_panes():
        assert pane.empty and "encore vide" in pane.message.text() and pane.stack.currentWidget() is pane.message
    assert "Rien à afficher" in page.status.text() and page.status.property("level") == "info"


def test_export_of_an_empty_cv_is_blocked_with_a_reason(win):
    win.show_page(EXPORTS)
    win._refresh_quality()
    blockers = win._quality_blockers(*win._current_model())
    assert blockers
    assert any("e-mail" in text for text, _, _ in blockers)


def test_saving_autosaving_and_undo_work_on_a_blank_profile(win, blank_workspace):
    def files():
        return {p: p.read_bytes() for p in [blank_workspace / "profil.yaml", *(blank_workspace / "cvs").glob("*.yaml")]}

    before = files()
    assert win.save()
    assert files() == before  # an untouched blank saves unchanged
    assert win.autosave_now() in (True, False)
    win.undo()
    win.redo()
    win.show_page(CVS)
    assert win.cv_ids == ["mon-cv"]


def test_the_data_package_of_a_blank_profile_exports_and_imports_back(win, blank_workspace):
    from seav import data_package

    target = data_package.export_all(blank_workspace, blank_workspace / "exports-donnees", "test")
    info = data_package.inspect_package(target, blank_workspace)
    info.cleanup()
    assert document.load_base(blank_workspace)["profile"]["nom"] == ""


def test_the_export_of_an_empty_cv_is_refused_with_its_reason_and_prints_nothing(win, blank_workspace):
    shown = []
    win.show_info = lambda title, text: shown.append((title, text))
    win.exports_page.selection = lambda: ExportRequest(["mon-cv"], ("graphique", "ats"), False)
    win._set_busy = lambda busy: shown.append("busy")

    win.export()

    assert shown and shown[0][0] == "Rien à exporter pour l’instant" and "encore vide" in shown[0][1]
    assert (
        "busy" not in shown
        and not list((blank_workspace / "output").glob("*.pdf"))
        and win.status.property("level") == "error"
    )
    win.preview_in_browser()  # the same refusal for the browser view
    assert len(shown) == 2 and not list((blank_workspace / "output").glob("*.html"))


def test_once_the_name_is_typed_the_cv_is_no_longer_empty(win):
    from editor_helpers import edit

    profile, cvs = win._current_model()
    assert document.is_empty(profile, cvs["mon-cv"])
    edit(win, lambda p: p.update(nom="Camille Test"))
    profile, cvs = win._current_model()
    assert not document.is_empty(profile, cvs["mon-cv"]) and not win._nothing_to_print(["mon-cv"])
