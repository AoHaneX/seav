"""The manual side of what an assistant brings: confirming items, and wording texts for one CV."""

from __future__ import annotations

from PySide6.QtCore import Qt
from test_api import ok

from seav import model, overrides
from seav.assistant_dialogs import ConfirmDialog, RewordDialog
from seav.window import MainWindow


def test_the_user_confirms_what_an_assistant_added_and_saves(qt_app, workspace):
    ok(workspace, "items.add", {"entries": [{"kind": "interet", "fields": {"texte": "Voile"}}], "source": "CV de test"})
    window = MainWindow()
    window._autosave_timer.stop()
    window._external_timer.stop()
    try:
        dialog = ConfirmDialog(window.profile_editor.profile(strict=False))
        assert dialog.list.count() == 1 and "CV de test" in dialog.details.text()
        dialog.list.item(0).setCheckState(Qt.CheckState.Checked)
        dialog.confirm_checked.click()
        assert len(dialog.confirmed) == 1
        window.profile_editor.confirm_tracking(dialog.confirmed)
        assert window.dirty  # the confirmation is an edit like any other: saved on request
        assert window.save()
    finally:
        window.dirty = False
        window.close()
    assert ok(workspace, "items.list", {"status": "a_confirmer"})["total"] == 0
    assert ok(workspace, "items.list", {"kinds": ["interet"]})["items"][0]["tracking"]["source"] == "CV de test"


def test_rewording_a_text_for_one_cv_never_touches_the_library(qt_app, workspace):
    ws = model.load_workspace(workspace)
    cv = ws.cvs["generaliste"]
    profile = model.compose(ws.common, ws.libraries[cv["langue"]])
    dialog = RewordDialog(cv, profile, "Généraliste")
    assert dialog._boxes, "the CV prints texts that can be reworded"
    identifier, field, library, box = next(row for row in dialog._boxes if row[1] == "texte")
    box.setPlainText("Une autre formulation, pour ce CV.")
    assert dialog.apply(profile) == 1
    assert overrides.table(cv)[identifier][field]["texte"] == "Une autre formulation, pour ce CV."
    assert model.compose(ws.common, ws.libraries[cv["langue"]]) == profile  # the library was not changed
    again = RewordDialog(cv, profile, "Généraliste")  # reopened: shows the CV's own wording
    assert any(row[3].toPlainText() == "Une autre formulation, pour ce CV." for row in again._boxes)
    reopened = next(row for row in again._boxes if row[0] == identifier and row[1] == field)
    reopened[3].setPlainText(library)  # back to the library text: the rewording goes away
    assert again.apply(profile) == 1 and not overrides.table(cv)
