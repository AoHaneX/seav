"""The « Génération avec une IA » dialog: it shows the preferences, gives back a valid set, and refuses an invalid one."""

from __future__ import annotations

from seav import generation_prefs
from seav.generation_dialog import GenerationDialog


def test_the_dialog_gives_back_the_preferences_it_was_given(qt_app):
    dialog = GenerationDialog(generation_prefs.DEFAULTS)
    assert generation_prefs.preview_patch(dialog.patch()) == generation_prefs.DEFAULTS


def test_what_the_person_changes_is_what_the_assistant_reads(qt_app):
    dialog = GenerationDialog(generation_prefs.DEFAULTS)
    dialog.fill.setValue(85)
    dialog.strategy.setCurrentIndex(dialog.strategy.findData("career"))
    dialog.validation.setCurrentIndex(dialog.validation.findData("strict"))
    dialog.autonomy["layout"].setChecked(False)
    dialog.instruction.setPlainText("Toujours une accroche en première personne.")
    kept = generation_prefs.preview_patch(dialog.patch())
    assert kept["target_fill"] == 85 and kept["strategy"] == "career"
    assert kept["autonomy"]["validation"] == "strict" and kept["autonomy"]["layout"] is False
    assert kept["instruction"].startswith("Toujours")
    dialog._reset()
    assert generation_prefs.preview_patch(dialog.patch()) == generation_prefs.DEFAULTS


def test_a_value_that_cannot_be_kept_leaves_the_dialog_open_with_the_reason(qt_app):
    dialog = GenerationDialog(generation_prefs.DEFAULTS)
    for box in dialog.formats.values():
        box.setChecked(False)
    dialog.accept()
    assert dialog.result() == 0 and "formats" in dialog.error.text()
