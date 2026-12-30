"""What the layout work puts on screen (ADR 0021): the fill meter, the density card of Apparence and the words of the
optimiser's report (offscreen)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QWidget

from seav import density, engine, fill, optimize_dialog
from seav.fill_meter import FillMeter
from seav.optimize_dialog import OptimizeDialog, PreviewPanel, comparison, describe, state_sentence
from seav.window import APPEARANCE, MainWindow


class FakeSearch(QObject):
    """What `optimize.LayoutSearch` shows the dialog (its signals), without printing anything."""

    progress, baseline, done = Signal(str), Signal(object), Signal(object)
    made: list[FakeSearch] = []

    def __init__(
        self, cv_id, profile, cv, goal, formats, parent=None, target=None, classic=False, min_pt=None, max_pt=None
    ):
        super().__init__(parent)
        self.goal, self.formats, self.target, self.classic = goal, list(formats), target, classic
        self.min_pt, self.max_pt = min_pt, max_pt
        self.started = self.cancelled = False
        FakeSearch.made.append(self)

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True
        self.done.emit(density.Outcome(self.goal, False, None, 1, {}, {}, "Optimisation annulée."))


@pytest.fixture
def fake_search(monkeypatch):
    FakeSearch.made = []
    monkeypatch.setattr(optimize_dialog, "LayoutSearch", FakeSearch)
    return FakeSearch.made


def answer(dialog, outcome):
    """Give the dialog the answer of a search it did not start: the one it is waiting for, or a stand-in."""
    search = dialog._search or SimpleNamespace(deleteLater=lambda: None)
    dialog._search = search
    dialog._done(outcome, search, dialog.key())


def found(rung=1.5, goal="auto", before=70, after=90):
    return density.Outcome(
        goal,
        True,
        rung,
        1,
        {"graphique": {"pages": 1, "fill_pct": before}},
        {"graphique": {"pages": 1, "fill_pct": after}},
        "Le CV tient sur une page.",
        ladder=density.TYPO,
    )


@pytest.fixture
def win(qt_app, workspace):
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    window.show_page(APPEARANCE)
    yield window
    window.dirty = False
    window.close()


def test_the_meter_writes_the_level_in_words_and_colours_the_bar(qt_app):
    meter = FillMeter()
    assert meter.isHidden() and not meter.rows  # nothing printed: nothing shown
    page = fill.Fill("graphique", 1, 2, 684, (0.87,), 0.87, 32.0, (("main", 0.87), ("aside", 0.74)), fill.BALANCED)
    over = fill.Fill(
        "ats", 3, 2, 900, (1.0, 1.0, 0.2), 0.2, 200.0, (), fill.OVER, notes=("3 pages alors que 2 sont permises.",)
    )
    meter.show_fills([("Web", page), ("Web", over)])
    first, second = meter.rows
    assert first.headline.text() == "Web : 1 page · 684 mots · 87 % occupés"
    assert "Colonnes : principale 87 % · latérale 74 %" in first.room.text()  # each column on its own
    assert "32 mm" in first.room.text() and first.bar.value() == 87 and first.bar.property("level") == fill.BALANCED
    assert second.bar.value() == 100 and second.bar.property("level") == fill.OVER  # over the limit: a full red bar
    assert "3 pages alors que 2" in second.room.text()
    meter.show_fills([("Web", None)])
    assert meter.isHidden()


def test_the_density_card_writes_the_mode_and_only_the_custom_one_shows_the_sliders(win):
    panel, cv_id = win.look_panel, win.cv_ids[0]
    win.look_space.select(cv_id)
    assert panel.density_choice.value() == density.DEFAULT_MODE and panel.density_custom.isHidden()
    panel.density_choice.set_value("compact")
    panel._density_mode_changed()
    assert win.cvs[cv_id]["apparence"]["densite"]["mode"] == "compact" and panel.density_custom.isHidden()
    margin, label, _ = panel.density_sliders["marge_h"]
    assert margin.value() < 0  # the compact page has tighter margins: the slider shows it
    panel.density_reset.click()
    panel.density_choice.set_value("personnalise")
    panel._density_mode_changed()
    assert not panel.density_custom.isHidden()
    assert margin.value() == 0 and label.text() == "0 mm"  # 0 mm is the middle of its range, not its lowest stop
    column, label, _ = panel.density_sliders["col_principale"]
    assert column.value() == column.minimum() and label.text() == "selon la disposition"
    slider, _, _ = panel.density_sliders["interligne"]
    slider.setValue(110)
    assert win.cvs[cv_id]["apparence"]["densite"]["perso"] == {"interligne": 110}  # only what differs is written
    panel.density_reset.click()
    assert "densite" not in win.cvs[cv_id].get("apparence", {}) and panel.density_choice.value() == density.DEFAULT_MODE


def test_the_report_says_what_changed_and_what_to_do_when_nothing_fits():
    row = {"pages": 2, "fill_pct": 18}
    fits = density.Outcome("libre", True, 3, 2, {"ats": row}, {"ats": {"pages": 2, "fill_pct": 70}}, "Le CV tient.")
    assert "2 page(s), 18 % occupés avant ; 2 page(s), 70 % occupés après." in describe(fits)
    nothing = density.Outcome("une_page", False, None, 1, {}, {}, "Ne tient pas.", ("Autoriser 2 pages.",))
    assert describe(nothing).endswith("Pour aller plus loin :\n• Autoriser 2 pages.")


def test_the_dialog_says_what_apply_replaces_before_it_is_pressed(qt_app):
    cv = {"max_pages": 2, "apparence": {"densite": {"mode": "compact"}}}
    dialog = OptimizeDialog("cv", "CV", {}, cv, ["ats"])
    row = {"pages": 1, "fill_pct": 80}
    answer(dialog, density.Outcome("une_page", True, 1, 1, {"ats": row}, {"ats": row}, "Le CV tient."))
    text = dialog.replace_note.text()
    assert "« Appliquer les améliorations » remplace la densité « Compact »" in text
    assert "la limite de 2 pages (ramenée à 1)" in text
    assert dialog.apply_button.isEnabled()


def test_the_fill_aimed_at_is_chosen_in_apparence_and_a_preset_is_named(win):
    panel, cv_id = win.look_panel, win.cv_ids[0]
    win.look_space.select(cv_id)
    assert panel.target_choice.value() == "equilibre" and panel.target_custom.isHidden()  # 90 % unless said
    panel.target_choice.set_value("dense")
    assert win.cvs[cv_id]["apparence"]["densite"] == {"cible": 95}  # only the aim: the page itself does not move
    panel.target_choice.set_value("perso")
    assert not panel.target_custom.isHidden()
    panel.target_slider.setValue(87)
    assert win.cvs[cv_id]["apparence"]["densite"]["cible"] == 87 and panel.target_label.text() == "87 %"
    panel.density_choice.set_value("compact")
    panel._density_mode_changed()
    panel.density_choice.set_value(density.DEFAULT_MODE)
    panel._density_mode_changed()
    assert win.cvs[cv_id]["apparence"]["densite"] == {"cible": 87}  # going back to « Équilibré » keeps the aim
    win.look_space.select(win.cv_ids[1])
    win.look_space.select(cv_id)
    assert panel.target_choice.value() == "perso" and panel.target_slider.value() == 87  # shown again as stored
    panel.target_choice.set_value("equilibre")
    assert "densite" not in win.cvs[cv_id].get("apparence", {})  # the default 90 % is not stored


def test_the_previous_layout_can_be_restored_after_an_optimisation(win):
    panel, cv_id = win.look_panel, win.cv_ids[0]
    win.look_space.select(cv_id)
    assert not panel.restore_button.isEnabled()
    win.cvs[cv_id]["max_pages"] = 2
    win._layout_before[cv_id] = density.apply(win.cvs[cv_id], density.Outcome("une_page", True, 2, 1, {}, {}, "ok"))
    panel.restorable = set(win._layout_before)
    win.look_space.refresh()
    assert win.cvs[cv_id]["max_pages"] == 1 and panel.restore_button.isEnabled()
    panel.restore_button.click()
    assert win.cvs[cv_id]["max_pages"] == 2 and "densite" not in win.cvs[cv_id].get("apparence", {})
    assert not panel.restore_button.isEnabled() and cv_id not in win._layout_before


def test_the_dialog_offers_what_could_be_added_and_adds_only_what_is_ticked(qt_app):
    profile = {"experiences": [], "competences": [], "projets": []}
    added = []
    cv = {"max_pages": 1, "apparence": {"densite": {"cible": 95}}}
    dialog = OptimizeDialog(
        "cv", "CV", profile, cv, ["graphique"], add=lambda picks: added.append(picks) or (profile, cv)
    )
    assert dialog.goal() == "auto" and dialog.target() == 95 and dialog.target_choice.value() == "dense"
    assert dialog.target_custom.isHidden()
    dialog.target_choice.set_value("perso")
    dialog.target_slider.setValue(88)
    assert dialog.target() == 88 and not dialog.target_custom.isHidden()
    rows = [
        {"rubric": "projets", "label": "Shrimp’It", "part": "item", "id": "pro-1", "lines": 3, "fits": True},
        {"rubric": "projets", "label": "SeaV", "part": "item", "id": "pro-2", "lines": 3, "fits": False},
    ]
    dialog._picks = rows
    for row in rows:
        dialog.suggestions.addItem(row["label"])
        dialog.suggestions.item(dialog.suggestions.count() - 1).setFlags(Qt.ItemFlag.ItemIsUserCheckable)
        dialog.suggestions.item(dialog.suggestions.count() - 1).setCheckState(Qt.CheckState.Unchecked)
    dialog._search = None
    dialog.start = lambda: added.append("measured")  # the print itself is not under test
    dialog.add_selected()
    assert added == []  # nothing ticked: nothing added
    dialog.suggestions.item(1).setCheckState(Qt.CheckState.Checked)
    dialog.add_selected()
    assert added == [[rows[1]], "measured"]  # only what was ticked, then a new measure


def test_the_report_gives_the_columns_and_the_room_left():
    after = {"pages": 1, "fill_pct": 90, "columns_pct": {"main": 90, "aside": 83}, "remaining_mm": 14}
    outcome = density.Outcome(
        "auto", True, 3, 1, {"graphique": {"pages": 1, "fill_pct": 70}}, {"graphique": after}, "ok"
    )
    assert "colonne principale 90 %, colonne latérale 83 % · espace restant 14 mm" in describe(outcome)


def test_the_density_card_says_the_ats_format_has_its_own_level_and_drops_it_with_the_automatic_mode(win):
    panel, cv_id = win.look_panel, win.cv_ids[0]
    win.look_space.select(cv_id)
    win.cvs[cv_id]["apparence"] = {"densite": density.automatic("auto", 3.5, None, None, ats_rung=1.25)}
    win.look_space.refresh()
    assert "CV ATS a son propre niveau (+1.25)" in panel.density_note.text()
    panel.density_choice.set_value("compact")
    panel._density_mode_changed()
    assert "niveau_ats" not in win.cvs[cv_id]["apparence"]["densite"]  # only the automatic mode reads it


def test_the_density_sliders_write_what_they_show_and_the_main_column_is_in_whole_millimetres(win):
    panel, cv_id = win.look_panel, win.cv_ids[0]
    win.look_space.select(cv_id)
    panel.density_choice.set_value("personnalise")
    panel._density_mode_changed()
    column, label, _ = panel.density_sliders["col_principale"]
    column.setValue(120)  # it used to be written halved (60 mm), which the validation refuses
    stored = win.cvs[cv_id]["apparence"]["densite"]
    assert stored["perso"] == {"col_principale": 120} and label.text() == "120 mm"
    assert not density.problems(stored, "CV")
    margin, margin_label, _ = panel.density_sliders["marge_h"]
    margin.setValue(7)  # the other lengths go by half millimetres
    assert win.cvs[cv_id]["apparence"]["densite"]["perso"]["marge_h"] == 3.5 and margin_label.text() == "3.5 mm"
    win.look_space.select(win.cv_ids[1])
    win.look_space.select(cv_id)
    assert column.value() == 120 and margin.value() == 7  # shown again as stored


def test_the_dialog_measures_by_itself_once_it_opens_and_shows_the_progress(qt_app, fake_search):
    dialog = OptimizeDialog("cv", "Généraliste", {}, {"max_pages": 1}, ["graphique"])
    assert (
        fake_search == [] and dialog.subtitle.text() == "Généraliste · CV graphique et ATS"
    )  # nothing before it opens
    dialog.showEvent(QShowEvent())
    dialog.showEvent(QShowEvent())  # shown again (a restored window): not measured twice
    (search,) = fake_search
    assert search.started and (search.goal, search.classic, search.formats) == ("auto", False, ["graphique", "ats"])
    assert not dialog.progress_row.isHidden() and not dialog.apply_button.isEnabled()
    search.progress.emit("Mesure 2 : densité +1…")
    assert dialog.progress_label.text() == "Mesure 2 : densité +1…"
    page = fill.Fill("graphique", 1, 1, 684, (0.71,), 0.71, 60.0, (("main", 0.71),), fill.BALANCED)
    search.baseline.emit({"graphique": page})  # the state of the CV is told before the search ends
    assert dialog.state_text.text() == "Votre CV est rempli à 71 %."
    search.done.emit(found())
    assert dialog.progress_row.isHidden() and dialog.apply_button.isEnabled() and dialog.preview_button.isEnabled()
    assert dialog.outcome is not None and dialog.outcome.rung == 1.5


def test_a_new_choice_cancels_the_search_nobody_waits_for_and_a_result_found_is_not_computed_again(qt_app, fake_search):
    dialog = OptimizeDialog("cv", "CV", {}, {"max_pages": 1}, ["graphique"])
    dialog.start()
    dialog.cards["une_page"].click()
    assert dialog._debounce.isActive()  # a second click right after replaces the first measure
    dialog._analyse()
    first, second = fake_search
    assert first.cancelled and second.goal == "une_page" and second.started
    assert dialog.cards["une_page"].isChecked() and not dialog.cards["auto"].isChecked()
    first.done.emit(found(9))  # a late answer of the cancelled search is ignored
    assert dialog.outcome is None and not dialog.apply_button.isEnabled()
    second.done.emit(found(2, "une_page"))
    assert dialog.outcome is not None and dialog.outcome.rung == 2
    dialog.cards["auto"].click()
    dialog._analyse()
    assert len(fake_search) == 3  # « auto » had not been measured yet
    fake_search[2].done.emit(found(1.5))
    dialog.cards["une_page"].click()
    dialog._analyse()
    assert len(fake_search) == 3 and dialog.outcome is not None and dialog.outcome.rung == 2  # kept, not measured again


def test_a_print_engine_that_cannot_measure_is_told_and_never_leaves_the_dialog_waiting(qt_app, fake_search):
    from seav import model, pdf_engine

    profile = model.normalise_profile({})
    cv = model.normalise_cv({"id": "cv", "nom": "CV"})
    dialog = OptimizeDialog("cv", "CV", profile, cv, ["graphique"])
    dialog.start()
    answer(dialog, density.Outcome("auto", False, None, 1, {}, {}, pdf_engine.MESSAGE_SANDBOX))
    assert not dialog.failure.isHidden() and "temporairement indisponible" in dialog.failure_text.text()
    assert dialog.state_text.text() != "Mesure de votre CV…" and "indisponible" in dialog.state_text.text()
    assert dialog.progress_row.isHidden() and not dialog.apply_button.isEnabled() and dialog.meter.isHidden()
    assert "sans mesure de la page" in dialog.problems.text() or "contenu" in dialog.problems.text()
    assert "pleine" not in dialog.problems.text()  # nothing is said about a full page that was never measured
    assert "0x80000003" in dialog.failure_details.text() and dialog.failure_details.isHidden()
    dialog.toggle_details()
    assert not dialog.failure_details.isHidden()
    dialog.retry()  # not kept as a result: measured again
    assert len(fake_search) == 2 and dialog.failure.isHidden() and not dialog.meter.isHidden()
    answer(dialog, density.Outcome("auto", False, None, 1, {}, {}, pdf_engine.MESSAGE_TIMEOUT))
    dialog.continue_without_preview()
    assert dialog.failure.isHidden() and not dialog.preview_button.isEnabled()
    assert "Sans aperçu" in dialog.state_text.text()


def test_the_text_size_limits_go_to_the_search_and_can_be_reset(qt_app, fake_search):
    dialog = OptimizeDialog("cv", "CV", {}, {"max_pages": 1}, ["graphique"])
    dialog.start()
    assert (fake_search[0].min_pt, fake_search[0].max_pt) == (None, None)  # automatic: nothing is forced
    before = dialog.key()
    dialog.min_pt.setValue(7.5)
    dialog.max_pt.setValue(10)
    assert dialog.key() != before and dialog.limits() == (7.5, 10.0)
    dialog._analyse()
    assert (fake_search[-1].min_pt, fake_search[-1].max_pt) == (7.5, 10.0)
    dialog.reset_limits()
    assert dialog.limits() == (None, None) and dialog.key() == before


def test_the_analysis_can_be_stopped_and_starts_again_with_a_card(qt_app, fake_search):
    dialog = OptimizeDialog("cv", "CV", {}, {"max_pages": 1}, ["graphique"])
    dialog.start()
    dialog.stop()
    (search,) = fake_search
    assert search.cancelled and dialog._search is None and not dialog.apply_button.isEnabled()
    assert "Analyse arrêtée" in dialog.progress_label.text() and dialog.stop_button.isHidden()
    dialog.cards["auto"].click()  # the same card again measures again
    dialog._analyse()
    assert len(fake_search) == 2 and not dialog.stop_button.isHidden()


def test_the_dialog_says_when_the_cv_is_already_balanced_and_offers_nothing_to_apply(qt_app, fake_search):
    dialog = OptimizeDialog("cv", "CV", {}, {"max_pages": 1}, ["graphique"])
    dialog.start()
    answer(dialog, found(rung=0, before=88, after=88))
    assert dialog.verdict.text().startswith("Votre CV est déjà bien équilibré")
    assert not dialog.apply_button.isEnabled() and dialog.outcome is None
    assert dialog.preview_button.isEnabled()  # it can still be looked at
    answer(
        dialog,
        density.Outcome("une_page", False, None, 1, {}, {"graphique": {"pages": 2, "fill_pct": 100}}, "Ne tient pas."),
    )
    assert dialog.verdict.text().startswith("Ne tient pas.") and not dialog.preview_button.isEnabled()


def test_the_advanced_settings_choose_the_ladder_the_aim_and_the_formats_and_start_closed(qt_app, fake_search):
    dialog = OptimizeDialog("cv", "CV", {}, {"max_pages": 1}, ["graphique"])
    assert dialog.advanced.toggle is not None and not dialog.advanced.toggle.isChecked()  # closed until asked
    dialog.start()
    dialog.priority_choice.set_value("espaces")
    dialog.target_choice.set_value("perso")
    dialog.target_slider.setValue(84)
    dialog.format_boxes["ats"].setChecked(False)
    dialog.legacy_goal.setCurrentIndex(dialog.legacy_goal.findData("deux_pages"))
    assert dialog.key() == ("deux_pages", 84, ("graphique",), True, (None, None))
    assert not any(card.isChecked() for card in dialog.cards.values())  # a goal without a card: none looks chosen
    dialog._analyse()
    assert (fake_search[-1].goal, fake_search[-1].target, fake_search[-1].classic) == ("deux_pages", 84, True)
    assert dialog.subtitle.text() == "CV · CV graphique"


def test_the_comparison_is_made_of_the_real_measures_and_never_removes_anything(qt_app):
    outcome = found(rung=3, before=61, after=88)
    outcome.before["graphique"]["pages"] = 1
    ((name, rows),) = comparison(outcome, {"max_pages": 1})
    assert name == "CV graphique" and [row[0] for row in rows] == [
        "Remplissage",
        "Taille du texte",
        "Nombre de pages",
        "Contenu supprimé",
    ]
    assert rows[0][1:] == ("61 %", "88 %") and rows[2][1:] == ("1 page", "1 page") and rows[3][1:] == ("Aucun", "Aucun")
    before_pt, after_pt = (float(text.split()[0].replace(",", ".")) for text in rows[1][1:])
    assert after_pt > before_pt  # the text grew with the rung
    page = fill.Fill("graphique", 1, 1, 684, (0.71,), 0.71, 60.0, (("main", 0.71),), fill.BALANCED)
    assert state_sentence({"graphique": page}) == "Votre CV est rempli à 71 %."
    assert state_sentence({}) == ""


def test_the_preview_prints_both_sheets_once_and_ignores_an_answer_that_is_no_longer_wanted(qt_app, workspace):
    documents = engine.load_documents("web")
    cv, profile = documents["cv"], documents["profil"]
    after = {**cv, "max_pages": 2}
    window = QWidget()  # the panel is shown inside a window (never a parentless widget made visible)
    panel = PreviewPanel("web", profile)
    panel.setParent(window)
    panel.show()
    queued = []
    panel.printer.render = lambda html, pdf: queued.append((html.name, pdf.name))
    panel.set_versions(cv, after, ["graphique", "ats"], 1)
    panel.refresh()
    assert len(queued) == 2 and {name.split("-")[0] for name, _ in queued} == {"avant", "apres"}
    panel.refresh()
    assert len(queued) == 2  # the same pair, the same format: not printed again
    panel.format_choice.set_value("ats")  # the choice calls refresh
    assert len(queued) == 4
    panel.mode_choice.set_value("apres")
    assert panel.before.isHidden() and not panel.after.isHidden()
    panel.mode_choice.set_value("cote")
    assert not panel.before.isHidden() and not panel.after.isHidden()
    panel._printed(False, "Le moteur PDF n’a pas répondu.")  # the answer of a print that is no longer wanted
    assert panel.before.error == "" and len(panel._jobs) == 3
    panel.release()
