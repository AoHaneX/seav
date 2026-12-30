"""The library of themes in the window: the gallery, « Personnalisé », saving, favourites and the default theme, files,
the banner's fine settings and the surtitre field (offscreen, the dialogs are replaced)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from seav import appearance_model, engine, themes
from seav.cv_list import START_BLANK, NewCv
from seav.theme_gallery import STATE_CUSTOM, STATE_NONE, STATE_THEME
from seav.window import APPEARANCE, MainWindow

CV = "generaliste"
OTHER = "backend"


@pytest.fixture
def win(qt_app, workspace):
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    window.show_error = lambda title, text: None
    window.show_page(APPEARANCE)
    window.look_space.select(CV)
    ctl = window.themes_ctl
    ctl._confirm = lambda title, text, yes: True
    ctl.said = []
    yield window
    window.dirty = False
    window.close()


def block(win, cv_id: str = CV) -> dict:
    return win.cvs[cv_id].get("apparence", {})


def tile(win, key: str):
    return win.look_space.gallery.tiles[key]


def state_text(win) -> str:
    return win.look_space.gallery.state.text()


# ------------------------------------------------------------------------------------------------ the gallery


def test_the_gallery_shows_the_eight_themes_by_section_with_a_picture_and_a_short_text(win):
    gallery = win.look_space.gallery
    for key in ("bubble", "abyss", "coral", "lagoon", "minimal", "corporate", "developer", "paper"):
        assert gallery.tiles[key].picture.pixmap() is not None and not gallery.tiles[key].picture.pixmap().isNull()
    assert gallery.sections["integres"].isVisibleTo(gallery) and gallery.sections["miens"].isVisibleTo(gallery)
    assert not gallery.sections["favoris"].isVisibleTo(gallery) and not gallery.sections["defaut"].isVisibleTo(gallery)
    assert {"preview", "edit", "duplicate", "favorite", "default", "export"} <= set(tile(win, "bubble").actions_by_name)
    assert not {"rename", "delete"} & set(tile(win, "bubble").actions_by_name)  # a built-in theme is read only
    assert state_text(win).startswith("Ce CV suit le style de base")
    assert not gallery.state_buttons["save_as"].isEnabled()  # nothing to keep


def test_a_theme_is_given_to_the_cv_then_the_cv_is_personalised_restored_and_undone(win):
    gallery = win.look_space.gallery
    tile(win, "bubble").apply_button.click()
    assert block(win)["theme"] == {"id": "bubble"} and block(win)["banniere"]["type"] == "degrade"
    assert state_text(win) == "Thème : Bubble." and not gallery.state_buttons["restore"].isVisibleTo(gallery)
    assert "apparence" not in win.cvs[OTHER]
    win._commit_history()
    win.look_panel.setting_choices[("decor", "competences")].buttons["pastilles"].click()
    assert "Personnalisé" in state_text(win) and "décor" in state_text(win)
    assert gallery.state_buttons["restore"].isVisibleTo(gallery) and gallery.state_buttons["undo"].isVisibleTo(gallery)
    assert not gallery.state_buttons["update"].isVisibleTo(gallery)  # a built-in theme is never rewritten
    gallery.state_buttons["undo"].click()
    assert state_text(win) == "Thème : Bubble."
    win.look_panel.setting_choices[("decor", "competences")].buttons["pastilles"].click()
    gallery.state_buttons["restore"].click()
    assert state_text(win) == "Thème : Bubble." and not themes.differences(
        block(win), themes.find(engine.ROOT, "bubble")
    )


def test_saving_the_look_as_a_theme_keeps_the_style_and_nothing_personal(win):
    ctl, gallery = win.themes_ctl, win.look_space.gallery
    win.look_panel.setting_choices[("decor", "competences")].buttons["pastilles"].click()
    win.look_panel.photo_box.setChecked(True)
    assert gallery.state_buttons["save_as"].isEnabled()
    ctl._ask_text = lambda *_a, **_k: "Mon style"
    gallery.state_buttons["save_as"].click()
    mine = themes.find(engine.ROOT, "Mon style")
    assert not mine.builtin and mine.block["decor"] == {"competences": "pastilles"}
    assert "afficher" not in mine.block.get("photo", {})  # whether the photo shows belongs to the CV
    assert block(win)["theme"] == {"id": mine.id} and state_text(win) == "Thème : Mon style."
    assert mine.id in gallery.tiles and gallery.sections["miens"].isVisibleTo(gallery)
    # a change of the CV, then « Enregistrer les modifications du thème »: only the theme changes
    win.look_space.select(OTHER)
    tile(win, mine.id).apply_button.click()
    other_before = dict(block(win, OTHER))
    win.look_space.select(CV)
    win.look_panel.setting_choices[("espacement", "interligne")].buttons["serre"].click()
    assert "Personnalisé" in state_text(win) and gallery.state_buttons["update"].isVisibleTo(gallery)
    gallery.state_buttons["update"].click()
    assert themes.find(engine.ROOT, mine.id).block["espacement"] == {"interligne": "serre"}
    assert state_text(win) == "Thème : Mon style." and block(win, OTHER) == other_before
    win.look_space.select(OTHER)
    assert "Personnalisé" in state_text(win)  # the other CV keeps the earlier copy: it now differs from the theme


def test_favourites_the_default_theme_and_a_new_cv(win):
    ctl, gallery = win.themes_ctl, win.look_space.gallery
    tile(win, "paper").actions_by_name["favorite"].trigger()
    assert themes.favourites(engine.ROOT) == ["paper"] and gallery.sections["favoris"].isVisibleTo(gallery)
    tile(win, "bubble").actions_by_name["default"].trigger()
    assert themes.default_id(engine.ROOT) == "bubble" and gallery.sections["defaut"].isVisibleTo(gallery)
    win._ask_new_cv = lambda: NewCv("Java", "fr", START_BLANK, "", "moderne", 2)
    win.new_cv()
    cv_id = next(key for key, cv in win.cvs.items() if cv["nom"] == "Java")
    assert block(win, cv_id)["theme"] == {"id": "bubble"} and "« Bubble »" in win.status.text()
    win._ask_new_cv = lambda: NewCv("Sobre", "fr", START_BLANK, "", "sobre", 1)  # a model chosen wins over the default
    win.new_cv()
    chosen = next(key for key, cv in win.cvs.items() if cv["nom"] == "Sobre")
    assert "theme" not in block(win, chosen)
    tile(win, "bubble").actions_by_name["default"].trigger()  # again: no default any more
    assert themes.default_id(engine.ROOT) == "" and ctl.give_default({}) == ""


def test_duplicate_rename_and_delete_a_theme_of_the_user_never_change_the_cvs_that_have_it(win):
    ctl = win.themes_ctl
    tile(win, "bubble").actions_by_name["duplicate"].trigger()
    copy_id = next(item.id for item in themes.user_themes(engine.ROOT))
    assert themes.find(engine.ROOT, copy_id).name == "Bubble (copie)"
    tile(win, copy_id).apply_button.click()
    before = dict(block(win))
    ctl._ask_text = lambda *_a, **_k: "Bulles"
    tile(win, copy_id).actions_by_name["rename"].trigger()
    assert themes.find(engine.ROOT, copy_id).name == "Bulles"
    tile(win, copy_id).actions_by_name["delete"].trigger()
    assert not themes.user_themes(engine.ROOT) and block(win) == before
    assert "n’existe plus" in state_text(win)  # the CV keeps its settings; the state says the theme is gone


def test_editing_a_built_in_theme_works_on_a_copy(win):
    tile(win, "bubble").actions_by_name["edit"].trigger()
    mine = themes.user_themes(engine.ROOT)
    assert (
        len(mine) == 1 and block(win)["theme"] == {"id": mine[0].id} and state_text(win) == f"Thème : {mine[0].name}."
    )
    assert themes.find(engine.ROOT, "bubble").builtin


def test_a_theme_goes_through_a_file_and_comes_back(win, tmp_path):
    ctl = win.themes_ctl
    target = tmp_path / "bubble.seavtheme"
    ctl._ask_save_path = lambda _suggestion: str(target)
    tile(win, "bubble").actions_by_name["export"].trigger()
    assert target.is_file()
    ctl._ask_open_path = lambda: str(target)
    ctl._ask_text = lambda *_a, **_k: "Bubble importé"  # « Bubble » is taken: the name is asked
    win.look_space.gallery.state_buttons["import"].click()
    assert themes.find(engine.ROOT, "Bubble importé").block["banniere"]["type"] == "degrade"
    ctl._ask_open_path = lambda: str(tmp_path / "missing.seavtheme")
    win.look_space.gallery.state_buttons["import"].click()
    assert "introuvable" in win.status.text()


def test_a_theme_is_given_to_several_cvs_at_once(win):
    ctl = win.themes_ctl
    ctl._ask_many = lambda preselect, rows: ("paper", [CV, OTHER])
    win.look_space.gallery.state_buttons["apply_many"].click()
    assert block(win)["theme"] == block(win, OTHER)["theme"] == {"id": "paper"}
    ctl._ask_many = lambda preselect, rows: None
    win.look_space.gallery.state_buttons["apply_many"].click()  # cancelled: nothing more happens


def test_a_preview_changes_nothing_until_it_is_accepted(win):
    ctl = win.themes_ctl
    ctl._ask_preview = lambda item: False
    tile(win, "coral").actions_by_name["preview"].trigger()
    assert "theme" not in block(win)
    ctl._ask_preview = lambda item: True
    tile(win, "coral").actions_by_name["preview"].trigger()
    assert block(win)["theme"] == {"id": "coral"}


# ------------------------------------------------------------------------------------------------ the banner


def test_the_gradient_banner_keeps_its_fine_settings_when_the_kind_changes(win):
    panel = win.look_panel
    panel.banner_choice.buttons["degrade"].click()
    assert block(win)["banniere"] == {"type": "degrade", "couleur": "#00192d", "couleur2": "#021426"}
    panel.gradient_first.edit.setText("#112233")
    panel.gradient_angle.setValue(90)
    assert block(win)["banniere"] == {"type": "degrade", "couleur": "#112233", "couleur2": "#021426", "angle": 90}
    panel.rule_box.setChecked(True)
    panel.rule_slider.setValue(8)
    panel.deco_box.setChecked(True)
    panel.deco_size.buttons["grande"].click()
    panel.text_colours["nom"].box.setChecked(True)
    panel.banner_choice.buttons["unie"].click()  # the kind changes, the rule, ornaments and colours stay
    banner = block(win)["banniere"]
    assert banner["type"] == "unie" and banner["filet"] == {"actif": True, "epaisseur": 4.0}
    assert banner["decorations"] == {"actif": True, "taille": "grande"} and "nom" in banner["textes"]
    assert "angle" not in banner and "couleur2" not in banner
    assert not appearance_model.problems(block(win), "apparence")


def test_the_top_rule_and_the_decorations_follow_what_the_banner_has_by_default(win):
    panel = win.look_panel
    panel.banner_choice.buttons["modele"].click()
    panel._preset_chosen(appearance_model.DEFAULT_PRESET)
    assert panel.rule_box.isChecked() and panel.deco_box.isChecked()  # the original band has both
    panel.rule_box.setChecked(False)
    assert block(win)["banniere"]["filet"] == {"actif": False}
    panel.rule_box.setChecked(True)
    assert "filet" not in block(win)["banniere"]  # back to the default: nothing is kept
    panel.banner_choice.buttons["unie"].click()
    assert not panel.rule_box.isChecked() and not panel.deco_box.isChecked()
    panel.deco_box.setChecked(True)
    assert block(win)["banniere"]["decorations"] == {"actif": True}


def test_a_colour_of_the_header_that_does_not_read_is_warned_about(win):
    panel = win.look_panel
    panel.banner_choice.buttons["unie"].click()
    panel.solid_row.edit.setText("#101010")
    panel.text_colours["nom"].box.setChecked(True)
    panel.text_colours["nom"].row.edit.setText("#151515")
    assert panel.banner_warning.isVisibleTo(panel) and "peu lisible" in panel.banner_warning.text()
    panel.text_colours["nom"].box.setChecked(False)
    assert "nom" not in block(win).get("banniere", {}).get("textes", {})


def test_the_contrast_fix_button_mends_the_colours_and_one_click_puts_them_back(win):
    panel = win.look_panel
    panel.color_rows["ink"].edit.setText("#c0c0c0")
    assert block(win)["couleurs"]["ink"] == "#c0c0c0" and panel.contrast_fix.isVisibleTo(panel)
    assert "#c0c0c0" in panel.contrast_fix.toolTip()  # the preview: what it will change
    panel.contrast_fix.click()
    assert block(win)["couleurs"]["ink"] != "#c0c0c0" and not panel.colors_warning.text()
    assert not panel.contrast_fix.isVisibleTo(panel) and panel.contrast_undo.isVisibleTo(panel)
    panel.contrast_undo.click()
    assert block(win)["couleurs"]["ink"] == "#c0c0c0" and not panel.contrast_undo.isVisibleTo(panel)
    panel.contrast_fix.click()
    panel.color_rows["muted"].edit.setText("#101010")  # another edit: the undo would erase it, so it goes away
    assert not panel.contrast_undo.isVisibleTo(panel)


def test_the_surtitre_is_written_in_the_cv_and_removed_when_empty(win):
    win.show_cv(CV)
    editor = win.cv_editor
    editor.surtitre_edit.setText("  PYTHON   ·  BACKEND ")
    assert win.cvs[CV]["surtitre"] == "PYTHON · BACKEND"
    editor.surtitre_edit.setText("")
    assert "surtitre" not in win.cvs[CV]
    assert STATE_NONE != STATE_THEME != STATE_CUSTOM
