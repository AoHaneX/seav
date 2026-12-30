"""The library of themes: built-in themes, saving, applying, the portable file (ADR 0024)."""

from __future__ import annotations

import json
import zipfile

import pytest
from PySide6.QtGui import QColor, QImage

from seav import appearance_model as look
from seav import image_tools, images, recovery, theme_media, theme_package, themes, themes_builtin


@pytest.fixture
def picture(qt_app) -> bytes:
    image = QImage(60, 14, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    return image_tools.encode(image)


CV_LOOK = {
    "banniere": {"type": "unie", "couleur": "#0b6e99", "textes": {"nom": "#ffffff"}},
    "couleurs": {"navy": "#123456"},
    "police": {"titres": "georgia"},
    "decor": {"puces": "tiret"},
    "photo": {"afficher": True, "forme": "carre"},
    "pagination": {"sauts": ["projets"]},
    "densite": {"mode": "automatique", "objectif": "auto", "niveau": 3.5, "niveau_ats": 2, "colonne": 120, "cible": 92},
}


# ------------------------------------------------------------------------------------------------ the themes that ship


def test_the_built_in_themes_are_valid_distinct_readable_and_hold_no_personal_data():
    found = themes.builtin_themes()
    designed = [theme for theme in found if theme.scope == themes.FULL]
    assert [theme.id for theme in designed] == list(themes_builtin.THEMES)
    assert {t.id for t in designed} >= {
        "bubble",
        "abyss",
        "coral",
        "lagoon",
        "minimal",
        "corporate",
        "developer",
        "paper",
    }
    assert len({theme.name.casefold() for theme in found}) == len(found)
    for theme in found:
        assert theme.builtin and appearance_model_ok(theme.block), theme.id
        assert themes.style_of(theme.block) == theme.block, theme.id  # nothing of a CV in it
        assert look.warnings(theme.block) == [], theme.id  # every colour pair reads
    skeletons = {tuple(sorted(json.dumps(t.block[part], sort_keys=True) for part in t.block)) for t in designed}
    assert len(skeletons) == len(designed)
    assert len({t.block.get("police", {}).get("titres") for t in designed}) >= 5  # not only other colours


def appearance_model_ok(block) -> bool:
    return look.problems(block, "x") == [] and look.normalise(block) == block


def test_bubble_has_the_look_of_the_generalist_cv_with_no_top_rule():
    bubble = themes.find("/nowhere", "bubble").block
    banner = bubble["banniere"]
    assert (banner["type"], banner["couleur"], banner["couleur2"]) == ("degrade", "#00192d", "#021426")
    assert banner["filet"] == {"actif": False}  # the parameter the hand-made CSS rule stood for
    assert banner["decorations"]["actif"] and banner["decorations"]["couleur"] == "#27e0ff"
    assert banner["textes"]["nom"] == "#ffffff" and banner["textes"]["poste"] == "#1bc5eb"
    assert (
        "police" not in bubble and bubble["densite"]["cible"] == 92
    )  # Chakra Petch is the graphic default; ATS: Arial
    assert bubble["couleurs"]["ice"] == "#eef7fb" and bubble["couleurs"]["copper"] == "#a33f0e"
    css = look.plan(bubble, "visuel").css
    assert "border-top: 0; padding-top: 8.5mm" in css and "linear-gradient(135deg, #00192d, #021426)" in css


# ------------------------------------------------------------------------------------------------ the user's themes


def test_saving_a_look_keeps_the_style_and_never_what_belongs_to_the_cv(tmp_path):
    kept = themes.style_of(CV_LOOK)
    assert "pagination" not in kept and "afficher" not in kept["photo"] and kept["photo"] == {"forme": "carre"}
    assert kept["densite"] == {"mode": "automatique", "objectif": "auto", "cible": 92}  # no rung measured on one CV
    theme = themes.create(tmp_path, "  Mon  thème ", CV_LOOK, description="essai")
    assert (theme.id, theme.name, theme.builtin, theme.scope) == ("mon-theme", "Mon thème", False, "complet")
    assert [t.name for t in themes.user_themes(tmp_path)] == ["Mon thème"]
    assert themes.find(tmp_path, "mon thème").id == "mon-theme"  # by id or by name
    with pytest.raises(themes.ThemeError, match="s’appelle déjà"):
        themes.create(tmp_path, "mon THÈME", CV_LOOK)
    with pytest.raises(themes.ThemeError, match="thème fourni|s’appelle déjà"):
        themes.create(tmp_path, "Bubble", CV_LOOK)
    with pytest.raises(themes.ThemeError, match="aucun réglage"):
        themes.create(tmp_path, "Vide", {"pagination": {"sauts": ["projets"]}})
    with pytest.raises(themes.ThemeError, match="1 à 40"):
        themes.create(tmp_path, "x" * 41, CV_LOOK)


def test_a_built_in_theme_is_read_only_but_can_be_duplicated_with_changes(tmp_path):
    with pytest.raises(themes.ThemeError, match="dupliquez-le"):
        themes.update(tmp_path, "bubble", name="Autre")
    with pytest.raises(themes.ThemeError, match="dupliquez-le"):
        themes.delete(tmp_path, "bubble")
    green = themes.duplicate(
        tmp_path, "bubble", "Bubble Green", {"couleurs": {"navy": "#0b3d2e"}, "banniere": {"couleur": "#0b3d2e"}}
    )
    assert green.block["couleurs"]["navy"] == "#0b3d2e" and green.block["banniere"]["couleur"] == "#0b3d2e"
    assert green.block["banniere"]["couleur2"] == "#021426"  # what was not changed stays
    assert themes.find(tmp_path, "bubble").block["couleurs"]["navy"] == "#00192d"  # the original is untouched
    with pytest.raises(themes.ThemeError, match="#123ABC"):
        themes.duplicate(tmp_path, "bubble", "Mauvais", {"couleurs": {"navy": "vert"}})


def test_renaming_updating_and_deleting_keep_the_id_and_clean_the_settings(tmp_path):
    theme = themes.create(tmp_path, "Un", CV_LOOK)
    themes.set_favourite(tmp_path, theme.id, True)
    themes.set_default(tmp_path, theme.id)
    renamed = themes.rename(tmp_path, theme.id, "Deux")
    assert (renamed.id, renamed.name) == (theme.id, "Deux")
    changed = themes.update(tmp_path, "Deux", block={**CV_LOOK, "police": {"titres": "arial"}}, description="neuf")
    assert changed.block["police"] == {"titres": "arial"} and changed.description == "neuf"
    assert themes.favourites(tmp_path) == [theme.id] and themes.default_theme(tmp_path).id == theme.id
    themes.delete(tmp_path, theme.id)
    assert themes.user_themes(tmp_path) == [] and themes.favourites(tmp_path) == []
    assert themes.default_theme(tmp_path) is None


def test_favourites_and_the_default_theme_can_be_any_theme_and_forgotten(tmp_path):
    assert themes.default_theme(tmp_path) is None
    themes.set_favourite(tmp_path, "abyss", True)
    themes.set_favourite(tmp_path, "paper", True)
    themes.set_favourite(tmp_path, "abyss", False)
    assert themes.favourites(tmp_path) == ["paper"]
    assert themes.set_default(tmp_path, "Bubble").id == "bubble" and themes.default_theme(tmp_path).name == "Bubble"
    assert themes.set_default(tmp_path, None) is None and themes.default_theme(tmp_path) is None
    recovery.write_setting(tmp_path, themes.SETTING, {"favoris": ["disparu", "coral"], "defaut": "disparu"})
    assert themes.favourites(tmp_path) == ["coral"] and themes.default_theme(tmp_path) is None


def test_the_looks_saved_before_themes_become_themes_once_and_the_old_setting_stays(tmp_path):
    recovery.save_look_template(tmp_path, "Mon ancien", {"couleurs": {"navy": "#123456"}, "decor": {"puces": "tiret"}})
    assert [t.name for t in themes.user_themes(tmp_path)] == ["Mon ancien"]
    themes.delete(tmp_path, "mon-ancien")
    assert themes.user_themes(tmp_path) == []  # it does not come back
    assert "Mon ancien" in recovery.look_templates(tmp_path)  # nothing of the user's was removed


# ------------------------------------------------------------------------------------------------ giving a theme to a CV


def test_a_full_theme_replaces_the_style_and_keeps_what_belongs_to_the_cv():
    theme = themes.find("/nowhere", "minimal")
    block, pictures = themes.apply_to_block(CV_LOOK, theme)
    assert pictures == {} and block["banniere"] == {"type": "aucune"} and "textes" not in block["banniere"]
    assert block["pagination"] == {"sauts": ["projets"]} and block["photo"]["afficher"] is True
    assert block["theme"] == {"id": "minimal"} and "niveau" not in block.get("densite", {})
    assert themes.differences(block, theme) == []
    assert look.problems(block, "x") == []


def test_a_retouch_only_sets_its_parts_and_leaves_the_rest():
    retouch = themes.find("/nowhere", "compact")
    block, _ = themes.apply_to_block(CV_LOOK, retouch)
    assert block["couleurs"] == {"navy": "#123456"} and block["entete"] == {"hauteur": "compacte"}
    assert themes.differences(block, retouch) == []
    assert "theme" not in block


def test_a_cv_that_was_changed_by_hand_is_personalised_and_one_put_back_is_not():
    theme = themes.find("/nowhere", "coral")
    block, _ = themes.apply_to_block({}, theme)
    assert themes.origin(block) == "coral"
    block["decor"]["puces"] = "carre"
    assert themes.differences(block, theme) == ["decor"]
    block["decor"].pop("puces")
    assert themes.differences(block, theme) == []
    block["modele"] = {"style": "moderne"}  # a default written out is not a change
    assert themes.differences(block, theme) == []


def test_changing_a_theme_never_changes_the_cv_that_got_it(tmp_path):
    theme = themes.create(tmp_path, "Mien", {"couleurs": {"navy": "#123456"}})
    block, _ = themes.apply_to_block({}, theme)
    themes.update(tmp_path, theme.id, block={"couleurs": {"navy": "#654321"}})
    assert block["couleurs"]["navy"] == "#123456"
    assert themes.differences(block, themes.find(tmp_path, theme.id)) == ["couleurs"]  # and it is said


def test_the_picture_of_a_theme_is_its_own_copy_and_survives_the_source(tmp_path, picture):
    source = {
        "banniere": {"type": "image", "image": "img-0a0b0c0d", "moyenne": "#336699"},
        "couleurs": {"navy": "#123456"},
    }
    with pytest.raises(themes.ThemeError, match="image de la bannière"):
        themes.create(tmp_path, "Sans image", source)
    store = {"img-0a0b0c0d": picture}
    theme = themes.create(tmp_path, "Avec image", source, pictures=store.get)
    store.clear()  # the file the picture came from is gone
    found = themes.find(tmp_path, "avec-image")
    assert found.pictures == {"img-0a0b0c0d": picture}
    block, put = themes.apply_to_block({}, found)
    assert block["banniere"]["image"] == "img-0a0b0c0d" and put == {"img-0a0b0c0d": picture}
    taken = {"img-0a0b0c0d": b"someone else's bytes"}
    other, put = themes.apply_to_block({}, found, picture=taken.get)
    assert other["banniere"]["image"] != "img-0a0b0c0d" and list(put.values()) == [picture]  # no clash
    (tmp_path / "themes" / theme.id / "img-0a0b0c0d.jpg").unlink()
    assert "banniere" not in themes.find(tmp_path, theme.id).block  # a lost picture never breaks the theme


# ------------------------------------------------------------------------------------------------ the portable file


def test_a_theme_file_round_trips_on_a_blank_workspace_with_its_picture(tmp_path, picture):
    source = tmp_path / "source"
    store = {"img-0a0b0c0d": picture}
    block = {
        "banniere": {"type": "image", "image": "img-0a0b0c0d", "moyenne": "#336699"},
        "police": {"titres": "arial"},
    }
    theme = themes.create(source, "Voyage", block, description="d", pictures=store.get)
    thumbnail = theme_media.png(theme.block)
    assert thumbnail.startswith(images.FORMATS["png"])
    file = theme_package.write(theme, tmp_path / "voyage", thumbnail)
    assert file.suffix == ".seavtheme"
    names = sorted(zipfile.ZipFile(file).namelist())
    assert names == ["assets/img-0a0b0c0d.jpg", "manifest.json", "theme.json", "thumbnail.png"]
    again = theme_package.write(theme, tmp_path / "voyage2", thumbnail)
    assert file.read_bytes() == again.read_bytes()  # the same theme gives the same bytes
    fresh = tmp_path / "blank"
    imported = theme_package.import_theme(fresh, file)
    assert (imported.name, imported.description) == ("Voyage", "d")
    assert imported.block == theme.block and list(imported.pictures) == ["img-0a0b0c0d"]
    with pytest.raises(themes.ThemeError, match="s’appelle déjà"):
        theme_package.import_theme(fresh, file)
    assert theme_package.import_theme(fresh, file, "Voyage 2").id == "voyage-2"


def _zip(path, entries: dict[str, bytes | str], *, mode: int | None = None):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            info = zipfile.ZipInfo(name)
            if mode is not None:
                info.external_attr = mode << 16
            archive.writestr(info, data)
    return path


MANIFEST = {"format": "seav-theme", "version": 1, "nom": "Etranger"}
BODY = {"portee": "complet", "apparence": {"couleurs": {"navy": "#123456"}}}


def good(**changes):
    entries = {
        "manifest.json": json.dumps({**MANIFEST, **changes.pop("manifest", {})}),
        "theme.json": json.dumps(changes.pop("body", BODY)),
    }
    return {**entries, **changes}


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        (good(**{"style.css": "body { background: url(http://evil.example/x) }"}), "n’a pas sa place"),
        (good(**{"../evil.json": "{}"}), "n’a pas sa place"),
        (good(**{"assets/script.js": "alert(1)"}), "n’a pas sa place"),
        (good(**{"theme.json": "{not json"}), "abîmé"),
        (good(manifest={"format": "autre"}), "pas un thème SeaV"),
        (good(manifest={"version": 2}), "version plus récente"),
        (good(manifest={"nom": ""}), "1 à 40"),
        (good(body={"apparence": {"couleurs": {"navy": "bleu"}}}), "réglages impossibles"),
        (good(body={"apparence": {"banniere": {"type": "image", "image": "img-0a0b0c0d"}}}), "images du thème"),
        (good(**{"assets/img-0a0b0c0d.jpg": b"not an image"}), "images du thème"),
        (good(**{"thumbnail.png": b"<svg onload=alert(1)>"}), "miniature"),
        ({"theme.json": "{}"}, "descriptif"),
    ],
)
def test_a_theme_file_that_is_not_a_good_one_is_refused(tmp_path, entries, message):
    with pytest.raises(theme_package.PackageError, match=message):
        theme_package.read(_zip(tmp_path / "x.seavtheme", entries))
    assert themes.user_themes(tmp_path / "ws") == []


def test_what_is_unknown_in_a_theme_file_never_reaches_the_style_and_the_rest_is_kept(tmp_path):
    body = {"apparence": {"couleurs": {"navy": "#123456", "evil": "#000000"}, "inconnu": {"x": 1}, "script": "<b>"}}
    theme = theme_package.read(_zip(tmp_path / "x.seavtheme", good(body=body)))
    assert theme.block == {"couleurs": {"navy": "#123456"}}


def test_a_theme_file_that_lies_about_its_size_or_is_a_link_or_a_bomb_is_refused(tmp_path):
    huge = good(
        **{"theme.json": json.dumps({"apparence": {"couleurs": {}}, "pad": "a" * (themes.MAX_JSON_BYTES + 10)})}
    )
    with pytest.raises(theme_package.PackageError, match="trop gros"):
        theme_package.read(_zip(tmp_path / "big.seavtheme", huge))
    with pytest.raises(theme_package.PackageError, match="lien"):
        theme_package.read(_zip(tmp_path / "link.seavtheme", good(), mode=0o120777))
    (tmp_path / "empty.seavtheme").write_bytes(b"")
    with pytest.raises(theme_package.PackageError, match="lisible"):
        theme_package.read(tmp_path / "empty.seavtheme")
    (tmp_path / "garbage.seavtheme").write_bytes(b"PK\x03\x04 not really")
    with pytest.raises(theme_package.PackageError, match="lisible"):
        theme_package.read(tmp_path / "garbage.seavtheme")
    crowd = {f"assets/img-0000000{i}.jpg": b"x" for i in range(9)}
    with pytest.raises(theme_package.PackageError, match="trop d’éléments"):
        theme_package.read(_zip(tmp_path / "crowd.seavtheme", crowd))


def test_the_thumbnail_is_drawn_from_the_style_and_differs_from_theme_to_theme(qt_app):
    pictures = [theme_media.render(theme.block) for theme in themes.builtin_themes() if theme.scope == themes.FULL]
    assert all(p.width() == 210 and p.height() == 297 for p in pictures)
    assert len({bytes(p.constBits()) for p in pictures}) == len(pictures)
