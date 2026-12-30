"""An assistant writes the files while the window is open: the window follows, and never loses what its user typed."""

from __future__ import annotations

import pytest
from editor_helpers import edit
from test_api import ok

from seav import concurrency
from seav.window import MainWindow

ADD = {"entries": [{"kind": "interet", "fields": {"texte": "Escalade"}}]}


@pytest.fixture
def win(qt_app, workspace):
    window = MainWindow()
    window._autosave_timer.stop()
    window._external_timer.stop()  # the tests call the check themselves
    yield window
    window.dirty = False
    window.close()


def test_a_window_with_nothing_unsaved_follows_the_assistant(win, workspace):
    win._check_external()
    assert win.switch_request != "reload"  # nothing changed yet
    ok(workspace, "items.add", ADD)
    win._check_external()
    assert win.switch_request == "reload" and "assistant" in win.next_notice


def test_unsaved_edits_are_kept_and_the_save_asks_first(win, workspace):
    edit(win, lambda p: p.__setitem__("nom", "Saisie à garder"))
    ok(workspace, "items.add", ADD)
    win._check_external()
    assert win.dirty and win.switch_request != "reload"  # said in the status bar, nothing thrown away
    win.ask_external_change = lambda: "cancel"
    assert not win.save() and "Saisie à garder" not in (workspace / "profil.yaml").read_text(encoding="utf-8")
    assert "Escalade" in ok(workspace, "items.list", {"kinds": ["interet"]})["items"][0]["texte"]
    win.ask_external_change = lambda: "overwrite"
    backups = ok(workspace, "export.backups")["total"]
    assert win.save()
    assert "Saisie à garder" in (workspace / "profil.yaml").read_text(encoding="utf-8")
    assert ok(workspace, "export.backups")["total"] > backups  # what the assistant had written is still in backups/
    assert concurrency.revision(workspace) == win._disk_revision


def test_a_save_from_the_window_keeps_what_only_the_assistant_writes(qt_app, workspace):
    """Tracking (suivi) and per-CV rewordings (surcharges) are not edited on screen: a save must carry them over."""
    mission = ok(workspace, "items.list", {"kinds": ["experience"]})["items"][0]["missions"][0]["id"]
    ok(workspace, "items.add", ADD)
    ok(
        workspace,
        "document.select",
        {"cv": "generaliste", "experiences": [{"id": "exp-1", "missions": [mission]}], "mode": "add"},
    )
    ok(
        workspace,
        "document.reword",
        {"cv": "generaliste", "entries": [{"id": mission, "text": "Version propre à ce CV."}]},
    )
    before = ok(workspace, "document.get", {"cv": "generaliste"})
    window = MainWindow()
    window._autosave_timer.stop()
    window._external_timer.stop()
    try:
        edit(window, lambda p: p.__setitem__("nom", "Nom modifié à l'écran"))
        assert window.save()
    finally:
        window.dirty = False
        window.close()
    after = ok(workspace, "document.get", {"cv": "generaliste"})
    assert after["rewordings"] == before["rewordings"] and before["rewordings"]
    assert ok(workspace, "items.list", {"status": "a_confirmer"})["total"] == 1
