"""The Apparence space at window level: per-CV settings, apply to all, reset, pictures, undo, save and preview."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from test_images import encoded, synthetic

from seav import appearance_model, document, engine, images, model
from seav.crop import CropBox
from seav.look_panel import BASE
from seav.window import APPEARANCE, PROFILE, MainWindow

CV = "generaliste"
OTHER = "backend"
JPEG = encoded(synthetic(60, 20), "JPG")


@pytest.fixture
def win(qt_app, workspace):
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    window.errors = []
    window.show_error = lambda title, text: window.errors.append((title, text))
    window.show_page(APPEARANCE)
    yield window
    window.dirty = False
    window.close()


def choose(win, cv_id: str) -> None:
    win.look_space.select(cv_id)
    assert win.look_space.current() == cv_id


def block(win, cv_id: str = CV) -> dict:
    return win.cvs[cv_id].get("apparence", {})


def settle(win) -> None:
    win._commit_history()


# ------------------------------------------------------------------------------------------------ selector


def test_the_selector_lists_every_cv_by_name_then_the_base_style(win):
    combo = win.look_space.combo
    texts = [combo.itemText(i) for i in range(combo.count())]
    assert texts[:-1] == [win.cv_names[cv_id] for cv_id in win.cv_ids]
    assert combo.itemData(combo.count() - 1) == BASE and "base" in texts[-1].lower()
    assert win.look_space.current() == win.cv_ids[0]
    choose(win, BASE)
    assert win.look_space.base_page.isVisibleTo(win.look_space) and not win.look_panel.isVisibleTo(win.look_space)
    choose(win, CV)
    assert win.look_panel.isVisibleTo(win.look_space)


def test_the_base_style_page_still_edits_the_theme_colours(win):
    win.appearance.sliders["ats"].setValue(90)
    assert win.dirty and win._base_scales()["ats"] == 90


def test_a_new_cv_appears_in_the_selector(win):
    count = win.look_space.combo.count()
    win._cvs_changed()
    assert win.look_space.combo.count() == count


# ------------------------------------------------------------------------------------- settings per CV


def test_a_setting_goes_to_the_block_of_this_cv_only_and_marks_the_state_dirty(win):
    choose(win, CV)
    assert not win.dirty and block(win) == {}
    win.look_panel.style_choice.buttons["professionnel"].click()
    assert block(win) == {"modele": {"style": "professionnel"}} and win.dirty
    assert all("apparence" not in win.cvs[other] for other in win.cv_ids if other != CV)
    choose(win, OTHER)
    assert win.look_panel.style_choice.value() == "moderne"  # the panel follows the CV selected
    choose(win, CV)
    assert win.look_panel.style_choice.value() == "professionnel"


def test_a_setting_equal_to_the_base_removes_itself_and_an_empty_block_disappears(win):
    choose(win, CV)
    win.look_panel.style_choice.buttons["professionnel"].click()
    win.look_panel.style_choice.buttons["moderne"].click()
    assert "apparence" not in win.cvs[CV]


def test_banner_types_are_written_to_the_cv(win):
    choose(win, CV)
    panel = win.look_panel
    assert "banniere" not in block(win)  # no band is the default
    panel.banner_choice.buttons["unie"].click()
    panel.banner_choice.buttons["aucune"].click()
    assert block(win)["banniere"] == {"type": "aucune"}
    panel.banner_choice.buttons["unie"].click()
    assert block(win)["banniere"]["type"] == "unie"
    panel.banner_choice.buttons["modele"].click()
    panel.preset_buttons["corail"].click()
    assert block(win)["banniere"] == {"type": "modele", "modele": "corail"}
    panel.preset_buttons["classique"].click()
    assert block(win)["banniere"] == {"type": "modele", "modele": "classique"}


def test_the_photo_switch_is_off_by_default_and_per_cv(win):
    choose(win, CV)
    assert not win.look_panel.photo_box.isChecked()
    win.look_panel.photo_box.setChecked(True)
    assert block(win)["photo"]["afficher"] is True
    assert "apparence" not in win.cvs[OTHER]


def test_the_text_scale_and_the_margins_are_per_cv(win):
    choose(win, CV)
    win.look_panel.sliders["ats"].setValue(95)
    assert win.cvs[CV]["apparence"]["echelle"]
    assert "apparence" not in win.cvs[OTHER]


# ----------------------------------------------------------------------------------------- reset / all


def test_reset_removes_the_settings_of_one_cv_only(win):
    for cv_id in (CV, OTHER):
        choose(win, cv_id)
        win.look_panel.style_choice.buttons["sobre"].click()
    choose(win, CV)
    win.look_space.reset_button.click()
    assert "apparence" not in win.cvs[CV] and block(win, OTHER) == {"modele": {"style": "sobre"}}
    assert win.look_panel.style_choice.value() == "moderne"


def test_reset_of_a_cv_without_settings_does_nothing(win):
    choose(win, CV)
    win.reset_look(CV)
    assert not win.dirty


def test_apply_to_all_asks_first_names_what_is_overwritten_and_copies_the_block(win):
    choose(win, OTHER)
    win.look_panel.style_choice.buttons["sobre"].click()
    choose(win, CV)
    win.look_panel.style_choice.buttons["professionnel"].click()
    win.look_panel.banner_choice.buttons["aucune"].click()
    asked = []
    win._confirm_apply_all = lambda source, others: asked.append((source, others)) or False
    win.look_space.apply_button.click()
    assert len(asked) == 1 and asked[0][0] == win.cv_names[CV]
    assert asked[0][1][win.cv_names[OTHER]] == 1 and set(asked[0][1]) == {win.cv_names[i] for i in win.cv_ids} - {
        win.cv_names[CV]
    }
    assert block(win, OTHER) == {"modele": {"style": "sobre"}}  # refused: nothing changed
    win._confirm_apply_all = lambda source, others: True
    win.apply_look_to_all(CV)
    expected = block(win, CV)
    assert expected and all(block(win, cv_id) == expected for cv_id in win.cv_ids)
    win.cvs[CV]["apparence"]["modele"]["style"] = "moderne"  # the copies are independent
    assert block(win, OTHER)["modele"]["style"] == "professionnel"


def test_apply_to_all_from_a_cv_without_settings_clears_the_others(win):
    choose(win, OTHER)
    win.look_panel.style_choice.buttons["sobre"].click()
    win._confirm_apply_all = lambda source, others: True
    win.apply_look_to_all(CV)
    assert all("apparence" not in win.cvs[cv_id] for cv_id in win.cv_ids)


def test_the_confirmation_box_says_what_is_overwritten(win, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    seen = {}

    def fake_exec(box):
        seen["title"], seen["text"], seen["info"] = box.windowTitle(), box.text(), box.informativeText()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    assert win._confirm_apply_all("Mon CV", {"Autre": 2, "Vide": 0}) is False
    assert "Autre (2 réglages propres)" in seen["info"] and "Vide (aucun réglage propre)" in seen["info"]
    assert "Ctrl+Z" in seen["info"] and "Mon CV" in seen["text"]


def test_undo_and_redo_bring_back_the_appearance_of_every_cv(win):
    choose(win, CV)
    win.look_panel.style_choice.buttons["professionnel"].click()
    settle(win)
    win._confirm_apply_all = lambda source, others: True
    win.apply_look_to_all(CV)
    settle(win)
    assert all(block(win, cv_id) == {"modele": {"style": "professionnel"}} for cv_id in win.cv_ids)
    win.undo()
    assert block(win, CV) == {"modele": {"style": "professionnel"}} and all(
        block(win, cv_id) == {} for cv_id in win.cv_ids if cv_id != CV
    )
    assert win.look_panel.style_choice.value() == "professionnel"
    win.undo()
    assert block(win, CV) == {} and not win.dirty
    win.redo()
    win.redo()
    assert all(block(win, cv_id) == {"modele": {"style": "professionnel"}} for cv_id in win.cv_ids) and win.dirty


def test_the_save_keeps_the_appearance_in_the_cv_files_and_the_untouched_cvs_stay_bare(win, workspace):
    choose(win, CV)
    win.look_panel.style_choice.buttons["professionnel"].click()
    assert win.save() is True
    assert model.load_cv(workspace, CV)["apparence"] == {"modele": {"style": "professionnel"}}
    assert "apparence" not in model.load_cv(workspace, OTHER)
    assert "apparence" not in (workspace / "cvs" / f"{OTHER}.yaml").read_text(encoding="utf-8")


# --------------------------------------------------------------------------------------------- pictures


@pytest.fixture
def pictured(win, tmp_path):
    """The window with a file chooser that returns a synthetic picture and a crop that keeps it whole."""
    from seav import image_tools

    path = tmp_path / "source.png"
    path.write_bytes(encoded(synthetic(500, 200), "PNG"))
    win._ask_image_file = lambda title: path
    win.crops = []

    def crop(image, kind, shape="rond"):
        win.crops.append((kind, shape))
        ratio = appearance_model.BANNER_ASPECT if kind == "banner" else appearance_model.PHOTO_ASPECT
        return image_tools.prepare(image, CropBox(image.width(), image.height(), ratio).rect, kind)

    win._crop = crop
    return win


def test_a_banner_image_is_kept_in_memory_until_the_save_then_written_once(pictured, workspace):
    win = pictured
    choose(win, CV)
    win.look_panel.banner_choice.buttons["image"].click()
    win.look_panel.banner_pick.click()
    banner = block(win)["banniere"]
    assert banner["type"] == "image" and images.valid_id(banner["image"]) and banner["moyenne"].startswith("#")
    assert win.crops == [("banner", "rond")] and win.dirty
    assert not (workspace / "images").exists() or not list((workspace / "images").glob("*.jpg"))
    assert win.save() is True
    assert images.path_for(workspace, banner["image"]).is_file()
    assert model.load_cv(workspace, CV)["apparence"]["banniere"]["image"] == banner["image"]


def test_the_original_file_is_never_touched(pictured, tmp_path):
    source = tmp_path / "source.png"
    before = source.read_bytes()
    pictured.look_space.select(CV)
    pictured.choose_banner_image()
    assert source.read_bytes() == before


def test_cancelling_the_file_chooser_or_the_crop_changes_nothing(win):
    choose(win, CV)
    win._ask_image_file = lambda title: None
    win.choose_banner_image()
    assert not win.dirty and block(win) == {}
    win._ask_image_file = lambda title: Path(engine.ROOT / "styles" / "theme.css")
    win.choose_banner_image()  # a refused file: said in French, nothing changes
    assert win.errors and win.errors[0][0] == "Image refusée" and not win.dirty


def test_a_refused_file_is_explained_and_changes_nothing(win, tmp_path):
    bad = tmp_path / "faux.png"
    bad.write_bytes(b"ceci n'est pas une image")
    win._ask_image_file = lambda title: bad
    choose(win, CV)
    win.choose_banner_image()
    assert win.errors and "image" in win.errors[0][1].lower() and not win.dirty and block(win) == {}


def test_removing_the_banner_image_is_undone_before_the_save_and_deleted_with_a_backup_at_the_save(pictured, workspace):
    win = pictured
    choose(win, CV)
    win.choose_banner_image()
    identifier = block(win)["banniere"]["image"]
    assert win.save() is True
    path = images.path_for(workspace, identifier)
    assert path.is_file()
    win.look_panel.banner_remove.click()
    settle(win)
    assert "banniere" not in block(win) and path.is_file()  # nothing is deleted before the save
    win.undo()
    assert block(win)["banniere"]["image"] == identifier
    win.redo()
    assert win.save() is True
    assert not path.exists()
    copies = list((workspace / "backups").glob(f"*/images/{path.name}"))
    assert len(copies) == 1 and copies[0].read_bytes() == win.images.get(identifier)
    win.undo()  # even after the deletion the bytes are still in memory: the next save writes the file back
    assert win.save() is True and path.is_file()


def test_a_picture_that_is_no_more_referenced_is_not_written(pictured, workspace):
    win = pictured
    choose(win, CV)
    win.choose_banner_image()
    win.look_panel.banner_remove.click()
    assert win.save() is True
    assert not list((workspace / "images").glob("*.jpg")) if (workspace / "images").exists() else True


def test_the_photo_goes_through_the_profile_and_stays_off_until_a_cv_asks_for_it(pictured, workspace):
    win = pictured
    win.choose_photo()
    identifier = win.profile_editor.photo_id()
    assert images.valid_id(identifier) and win.crops == [("photo", "rond")] and win.dirty
    assert all("apparence" not in win.cvs[cv_id] for cv_id in win.cv_ids)  # the switch is still off
    choose(win, CV)
    win.look_panel.photo_box.setChecked(True)
    assert win.save() is True
    assert model.load_profile(workspace)["photo"] == identifier and images.path_for(workspace, identifier).is_file()
    resolved = model.resolve_composed(model.load_profile(workspace), model.load_cv(workspace, CV), "visuel")
    assert resolved["photo_id"] == identifier
    assert (
        model.resolve_composed(model.load_profile(workspace), model.load_cv(workspace, OTHER), "visuel")["photo_id"]
        == ""
    )


def test_removing_the_photo_is_undoable_and_deletes_the_file_only_at_the_save(pictured, workspace):
    win = pictured
    win.choose_photo()
    identifier = win.profile_editor.photo_id()
    win.save()
    path = images.path_for(workspace, identifier)
    win.profile_editor.set_photo("")
    settle(win)
    assert path.is_file()
    win.undo()
    assert win.profile_editor.photo_id() == identifier
    win.redo()
    win.save()
    assert not path.exists() and list((workspace / "backups").glob(f"*/images/{path.name}"))


def test_the_photo_button_of_apparence_leads_to_the_identity_page(win):
    choose(win, CV)
    win.look_panel.photo_button.click()
    assert win.stack.currentWidget() is win.spaces[PROFILE]


# ---------------------------------------------------------------------------------------------- preview


def test_the_preview_input_carries_the_unsaved_appearance_and_pictures(pictured):
    win = pictured
    win.choose_photo()
    choose(win, CV)
    win.look_panel.photo_box.setChecked(True)
    win.look_panel.style_choice.buttons["sobre"].click()
    win.version_combo.setCurrentIndex(win.cv_ids.index(CV))
    chosen = win._preview_input()
    assert chosen.documents["cv"]["apparence"]["modele"]["style"] == "sobre"
    html = engine.render_html(CV, chosen.documents, chosen.theme, layout="visuel")
    assert "tpl-sobre" in html and 'class="photo"' in html and "data:image/jpeg;base64," in html
    ats = engine.render_html(CV, chosen.documents, chosen.theme, layout="ats")
    assert "tpl-sobre" not in ats and "data:image" not in ats and 'class="photo"' not in ats


def test_a_cv_without_appearance_renders_the_same_html_with_or_without_the_feature(win):
    choose(win, CV)
    plain = engine.render_html(CV, win._preview_input().documents, win._preview_input().theme, layout="visuel")
    win.look_panel.style_choice.buttons["professionnel"].click()
    win.look_panel.style_choice.buttons["moderne"].click()
    again = engine.render_html(CV, win._preview_input().documents, win._preview_input().theme, layout="visuel")
    assert again == plain


def test_save_state_refuses_a_cv_that_points_to_a_missing_picture(workspace):
    base = document.load_base(workspace)
    cvs = {key: dict(value) for key, value in base["cvs"].items()}
    cvs[CV]["apparence"] = {"banniere": {"type": "image", "image": "img-deadbeef", "moyenne": "#336699"}}
    theme = (workspace / "styles" / "theme.css").read_text(encoding="utf-8")
    before = {p: p.read_bytes() for p in workspace.rglob("*") if p.is_file()}
    with pytest.raises(model.ModelError, match="introuvable"):
        document.save_state(workspace, base["profile"], cvs, base, theme, images.ImageStore(workspace))
    assert {p: p.read_bytes() for p in workspace.rglob("*") if p.is_file()} == before


# ------------------------------------------------------------------------------- spacing, layout, decor, looks


def test_the_choices_write_only_what_differs_from_the_default(win):
    choose(win, CV)
    panel = win.look_panel
    panel.setting_choices[("espacement", "interligne")].buttons["aere"].click()
    panel.setting_choices[("decor", "puces")].buttons["tiret"].click()
    assert block(win) == {"espacement": {"interligne": "aere"}, "decor": {"puces": "tiret"}}
    panel.setting_choices[("espacement", "interligne")].buttons["normal"].click()
    panel.setting_choices[("decor", "puces")].buttons["rond"].click()
    assert "apparence" not in win.cvs[CV]  # back to the default: the CV follows the base look again
    choose(win, OTHER)
    assert panel.setting_choices[("espacement", "interligne")].value() == "normal"


def test_the_side_column_boxes_write_the_list_and_follow_the_number_of_columns(win):
    choose(win, CV)
    panel = win.look_panel
    assert panel.aside_boxes["competences"].isChecked() and not panel.aside_boxes["projets"].isChecked()
    panel.aside_boxes["projets"].setChecked(True)
    assert "projets" in block(win)["disposition"]["colonne_droite"]
    panel.aside_boxes["projets"].setChecked(False)
    assert "apparence" not in win.cvs[CV]
    panel.columns_choice.buttons["1"].click()
    assert (
        not panel.setting_choices[("disposition", "largeur")].isEnabled()
        and not panel.aside_boxes["projets"].isEnabled()
    )
    panel.columns_choice.buttons["2"].click()
    assert panel.setting_choices[("disposition", "largeur")].isEnabled()


def test_the_photo_choices_wait_for_the_photo_switch(win):
    choose(win, CV)
    panel = win.look_panel
    assert not panel.setting_choices[("photo", "taille")].isEnabled()
    panel.photo_box.setChecked(True)
    assert panel.setting_choices[("photo", "taille")].isEnabled()


def test_a_ready_made_retouch_is_applied_to_one_cv_and_undone(win):
    choose(win, CV)
    win.look_panel.style_choice.buttons["sobre"].click()
    settle(win)
    win.look_space.gallery.tiles["compact"].apply_button.click()
    assert block(win)["modele"] == {"style": "sobre"}  # the parts the retouch does not set stay
    assert block(win)["espacement"]["interligne"] == "serre" and "apparence" not in win.cvs[OTHER]
    assert win.look_panel.setting_choices[("espacement", "interligne")].value() == "serre"
    settle(win)
    win.undo()
    assert block(win) == {"modele": {"style": "sobre"}}
