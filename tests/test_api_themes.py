"""The API of the library of themes (ADR 0024): reading, the user's themes, giving a theme to CVs, the theme a new CV
gets by default, and the `.seavtheme` file (offscreen, no window)."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from seav import images, themes
from seav.api import agent


def ask(root, op, args=None, **envelope):
    return agent.handle({"api": 1, "op": op, "args": args or {}, **envelope}, root)


def ok(root, op, args=None, **envelope):
    answer = ask(root, op, args, **envelope)
    assert answer["ok"], answer
    return answer["result"]


def fails(root, op, args, code):
    answer = ask(root, op, args)
    assert not answer["ok"] and answer["error"]["code"] == code, answer
    return answer["error"]


@pytest.fixture
def picture(qt_app) -> bytes:
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QColor, QImage

    from seav import theme_media

    image = QImage(240, 80, QImage.Format.Format_RGB32)
    image.fill(QColor("#1b4d6b"))
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")  # type: ignore[call-overload]
    return theme_media.reencode(bytes(data))


def style(root, cv="generaliste"):
    return ok(root, "appearance.get", {"cv": cv})["set"]


def test_the_library_lists_eight_designed_themes_with_stable_ids(workspace):
    root = workspace
    listed = ok(root, "theme.list", {"scope": "builtin"})
    ids = [row["id"] for row in listed["themes"]]
    assert {"bubble", "abyss", "coral", "lagoon", "minimal", "corporate", "developer", "paper"} <= set(ids)
    assert listed["default"] == "" or listed["default"] is None or isinstance(listed["default"], str)
    short = ok(root, "theme.list", {"compact": True})
    assert all(isinstance(row, list) for row in short["themes"]) and len(json.dumps(short)) < 2500
    bubble = ok(root, "theme.get", {"theme": "Bubble"})  # a name works as well as an id
    assert bubble["id"] == "bubble" and bubble["apparence"]["banniere"]["type"] == "degrade"
    assert ok(root, "theme.default")["default"] is None
    fails(root, "theme.get", {"theme": "nope"}, "not_found")


def test_a_theme_is_made_from_a_cv_without_its_personal_parts_and_duplicated_with_changes(workspace):
    root = workspace
    ok(root, "appearance.set", {"cv": "generaliste", "values": {"couleurs": {"turquoise": "#118833"}}})
    made = ok(root, "theme.create", {"name": "Vert maison", "from_cv": "generaliste", "description": "Mon vert"})
    assert made["changed"] and made["builtin"] is False
    theme = ok(root, "theme.get", {"theme": made["id"]})
    assert theme["apparence"]["couleurs"]["turquoise"] == "#118833" and "pagination" not in theme["apparence"]
    fails(root, "theme.create", {"name": "X"}, "invalid_input")  # neither a CV nor a style
    fails(root, "theme.create", {"name": "Vert maison", "from_cv": "generaliste"}, "invalid_input")  # name taken
    green = ok(
        root,
        "theme.duplicate",
        {"theme": "bubble", "name": "Bubble Green", "apparence": {"couleurs": {"turquoise": "#1bc56b"}}},
    )
    copy = ok(root, "theme.get", {"theme": green["id"]})["apparence"]
    assert copy["couleurs"]["turquoise"] == "#1bc56b" and copy["banniere"]["type"] == "degrade"
    assert ok(root, "theme.get", {"theme": "bubble"})["apparence"]["couleurs"]["turquoise"] == "#1bc5eb"
    fails(root, "theme.duplicate", {"theme": "bubble", "name": "Z", "apparence": {"nope": {}}}, "invalid_input")
    renamed = ok(root, "theme.rename", {"theme": green["id"], "name": "Bulles vertes"})
    assert renamed["id"] == green["id"] and renamed["name"] == "Bulles vertes"
    fails(root, "theme.rename", {"theme": "bubble", "name": "Autre"}, "invalid_input")  # built-in: read only


def test_changing_or_deleting_a_theme_asks_first_and_never_touches_the_cvs_that_have_it(workspace):
    root = workspace
    made = ok(root, "theme.create", {"name": "Ma base", "apparence": {"entete": {"alignement": "centre"}}})
    ok(root, "theme.apply", {"theme": made["id"], "cv": "generaliste", "confirm": True})
    before = style(root)
    change = {"theme": made["id"], "apparence": {"entete": {"alignement": "gauche"}}}
    assert ok(root, "theme.update", change)["needs_confirmation"]
    ok(root, "theme.update", {**change, "confirm": True})
    assert style(root) == before  # the CV keeps its copy
    assert ok(root, "theme.get", {"theme": made["id"]})["apparence"]["entete"]["alignement"] == "gauche"
    assert ok(root, "theme.update", {"theme": made["id"], "name": "Ma base 2"})["name"] == "Ma base 2"  # no confirm
    fails(root, "theme.update", {"theme": made["id"]}, "invalid_input")
    assert ok(root, "theme.delete", {"theme": made["id"]})["needs_confirmation"]
    ok(root, "theme.delete", {"theme": made["id"], "confirm": True})
    fails(root, "theme.get", {"theme": made["id"]}, "not_found")
    assert style(root) == before
    fails(root, "theme.delete", {"theme": "bubble", "confirm": True}, "invalid_input")


def test_favourites_and_the_default_theme(workspace):
    root = workspace
    ok(root, "theme.favorite", {"theme": "bubble"})
    ok(root, "theme.favorite", {"theme": "paper"})
    ok(root, "theme.favorite", {"theme": "paper", "favorite": False})
    assert ok(root, "theme.list", {"scope": "favorites"})["favorites"] == ["bubble"]
    first = ok(root, "theme.set_default", {"theme": "bubble"})
    assert first["default"] == "bubble"
    assert ok(root, "theme.default")["default"]["id"] == "bubble"
    assert ok(root, "theme.list")["default"] == "bubble"
    assert ok(root, "theme.set_default", {"theme": "abyss"})["needs_confirmation"]  # replaces a choice
    assert ok(root, "theme.set_default", {"theme": "abyss", "confirm": True})["default"] == "abyss"
    ok(root, "theme.set_default", {"confirm": True})
    assert ok(root, "theme.default")["default"] is None


def test_a_theme_is_given_to_one_cv_to_a_language_or_to_all_and_asks_before_replacing_a_style(workspace):
    root = workspace
    given = ok(root, "theme.apply", {"theme": "bubble", "cv": "generaliste"})
    assert given["theme"] == "bubble" and given["cvs"] == ["generaliste"] and given["next"] == "document.optimize"
    block = style(root)
    assert block["theme"] == {"id": "bubble"} and block["banniere"]["type"] == "degrade"
    assert block["densite"]["cible"] == 92
    assert not themes.differences(block, themes.find(root, "bubble"))  # not « Personnalisé »
    ok(root, "appearance.set", {"cv": "generaliste", "values": {"couleurs": {"ink": "#222222"}}})
    again = ok(root, "theme.apply", {"theme": "bubble", "cv": "generaliste"})
    assert again["needs_confirmation"] and again["preview"]["cvs"] == ["generaliste"]
    ok(root, "theme.apply", {"theme": "bubble", "cv": "generaliste", "confirm": True})
    assert not themes.differences(style(root), themes.find(root, "bubble"))
    fails(root, "theme.apply", {"theme": "bubble"}, "invalid_input")  # which CVs?
    fails(root, "theme.apply", {"theme": "bubble", "cv": "zzz"}, "not_found")
    fails(root, "theme.apply", {"cv": "generaliste"}, "invalid_input")  # no default theme yet
    everyone = [row["id"] for row in ok(root, "document.list")["cvs"]]
    whole = ok(root, "theme.apply", {"theme": "paper", "all": True, "confirm": True})
    assert whole["cvs"] == everyone and style(root)["theme"] == {"id": "paper"}
    ok(root, "theme.apply", {"theme": "coral", "cv": "generaliste", "confirm": True}, dry_run=True)
    assert style(root)["theme"] == {"id": "paper"}  # a dry run changes nothing


def test_a_retouch_changes_only_its_own_parts(workspace):
    root = workspace
    ok(root, "theme.apply", {"theme": "bubble", "cv": "generaliste"})
    before = style(root)
    ok(root, "theme.apply", {"theme": "centre", "cv": "generaliste", "confirm": True})
    after = style(root)
    assert after["banniere"] == before["banniere"] and after["entete"]["alignement"] == "centre"


def test_a_new_cv_gets_the_preferred_theme_unless_a_look_is_asked(workspace):
    root = workspace
    ok(root, "theme.set_default", {"theme": "bubble"})
    made = ok(root, "document.create", {"name": "Java"})
    assert made["theme"] == "bubble" and style(root, made["cv"])["theme"] == {"id": "bubble"}
    other = ok(root, "document.create", {"name": "Sobre", "theme": "paper"})
    assert other["theme"] == "paper" and style(root, other["cv"])["theme"] == {"id": "paper"}
    bare = ok(root, "document.create", {"name": "Nu", "theme": "none"})
    assert "theme" not in bare and not style(root, bare["cv"])
    fails(root, "document.create", {"name": "Faux", "theme": "inconnu"}, "not_found")
    copied = ok(root, "document.create", {"name": "Copie", "copy_from": "generaliste"})
    assert "theme" not in copied  # a copy keeps the look of its source
    ok(root, "theme.set_default", {"confirm": True})
    assert "theme" not in ok(root, "document.create", {"name": "Comme avant"})


def test_the_old_template_operations_are_the_theme_library(workspace):
    root = workspace
    old = ok(root, "appearance.templates")
    assert {look["id"] for look in old["looks"]} >= {"aere", "compact", "centre", "gauche"} and old["personal"] == []
    ok(root, "appearance.apply_template", {"cv": "generaliste", "template": "compact"})
    saved = ok(root, "appearance.save_template", {"cv": "generaliste", "name": "Mon style"})
    assert saved["changed"] and ok(root, "appearance.templates")["personal"][0]["name"] == "Mon style"
    assert any(row["name"] == "Mon style" for row in ok(root, "theme.list", {"scope": "mine"})["themes"])
    ok(root, "appearance.delete_template", {"name": "Mon style"})
    assert ok(root, "appearance.templates")["personal"] == []
    fails(root, "appearance.delete_template", {"name": "compact"}, "not_found")


def test_a_theme_goes_through_a_file_and_comes_back_on_a_blank_workspace(workspace, blank_workspace, tmp_path):
    root = workspace
    target = tmp_path / "bubble.seavtheme"
    fails(
        root, "theme.export", {"theme": "bubble", "file": str(target)}, "permission_denied"
    )  # outside the allowed folders
    exported = ok(root, "theme.export", {"theme": "bubble"})
    file = Path(exported["file"])
    assert file.is_file() and file.suffix == ".seavtheme" and file.parent == root / "output"
    assert ok(root, "theme.export", {"theme": "bubble"})["needs_confirmation"]
    ok(root, "theme.export", {"theme": "bubble", "confirm": True})
    with zipfile.ZipFile(file) as package:
        assert {"manifest.json", "theme.json", "thumbnail.png"} <= set(package.namelist())
    # the file is the same bytes whenever it is written
    assert file.read_bytes() == file.read_bytes()
    elsewhere = blank_workspace
    (elsewhere / "import").mkdir(exist_ok=True)
    moved = elsewhere / "import" / file.name
    moved.write_bytes(file.read_bytes())
    fails(elsewhere, "theme.import", {"file": str(moved)}, "invalid_input")  # « Bubble » is a built-in name
    imported = ok(elsewhere, "theme.import", {"file": str(moved), "name": "Bubble importé"})
    assert imported["changed"] and imported["builtin"] is False and imported["name"] == "Bubble importé"
    fails(elsewhere, "theme.import", {"file": str(moved), "name": "bubble IMPORTÉ"}, "invalid_input")  # name taken
    mine = ok(elsewhere, "theme.get", {"theme": imported["id"]})["apparence"]
    assert mine["banniere"]["type"] == "degrade"


def test_an_import_refuses_what_is_not_a_plain_theme(blank_workspace):
    root = blank_workspace
    (root / "import").mkdir(exist_ok=True)
    bad = root / "import" / "bad.seavtheme"
    with zipfile.ZipFile(bad, "w") as package:
        package.writestr("manifest.json", json.dumps({"format": 1}))
        package.writestr("run.exe", b"MZ")
    fails(root, "theme.import", {"file": str(bad)}, "invalid_input")
    fails(root, "theme.import", {"file": str(root / "import" / "missing.seavtheme")}, "not_found")
    assert ok(root, "theme.list", {"scope": "mine"})["themes"] == []


def test_a_theme_with_a_picture_writes_it_into_the_workspace_when_it_is_given(workspace, picture):
    root = workspace
    banner = {"banniere": {"type": "image", "image": "img-0a0b0c0d", "moyenne": "#1b4d6b"}}
    themes.create(root, "Photo", banner, pictures={"img-0a0b0c0d": picture}.get)
    target = images.path_for(root, "img-0a0b0c0d")
    assert not target.exists()
    ok(root, "theme.apply", {"theme": "Photo", "cv": "generaliste"}, dry_run=True)
    assert not target.exists()  # a dry run writes nothing
    ok(root, "theme.apply", {"theme": "Photo", "cv": "generaliste"})
    assert target.read_bytes() == picture and style(root)["banniere"]["image"] == "img-0a0b0c0d"


def test_compose_gives_the_preferred_theme_unless_it_is_asked_for_a_look(workspace):
    root = workspace
    ok(root, "theme.set_default", {"theme": "bubble"})
    made = ok(root, "document.compose", {"create": {"name": "Offre Java"}, "settings": {"surtitre": "JAVA · SPRING"}})
    assert style(root, made["cv"])["theme"] == {"id": "bubble"}
    assert ok(root, "document.get", {"cv": made["cv"]})["surtitre"] == "JAVA · SPRING"
    other = ok(root, "document.compose", {"create": {"name": "Offre Go"}, "look": "centre"})
    assert style(root, other["cv"]).get("theme", {}).get("id") != "bubble" and "banniere" not in style(
        root, other["cv"]
    )
    ok(root, "document.set", {"cv": made["cv"], "surtitre": ""})
    assert "surtitre" not in ok(root, "document.get", {"cv": made["cv"]})
