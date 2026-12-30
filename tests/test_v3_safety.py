"""E2, data safety in the v3 layout: package, backups, drafts, the language question, the window on a migrated folder.

Everything works in throw-away folders on fictional data (`conftest` points SEAV_HOME at a temporary one).
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json
import shutil
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from seav import backups, data_package, document, engine, migration, model, recovery
from seav import workspace as workspace_mod
from seav.language_dialog import LanguageDialog
from seav.window import APPEARANCE, CVS, EXPORTS, HOME, PREVIEW, PROFILE, MainWindow

FIXTURE = Path(__file__).parent / "fixtures" / "v1_workspace"


def test_the_export_holds_the_libraries(workspace, tmp_path):
    target = data_package.export_all(workspace, tmp_path / "out", "0.1.0")

    with zipfile.ZipFile(target) as archive:
        names = set(archive.namelist())
        manifest = json.loads(archive.read("manifest.json"))
    assert "bibliotheques/fr.yaml" in names and manifest["format_version"] == data_package.PACKAGE_FORMAT == 2


def test_a_package_of_the_previous_format_is_refused_clearly(workspace, tmp_path):
    target = data_package.export_all(workspace, tmp_path / "out", "0.1.0")
    old = tmp_path / "old.zip"
    with zipfile.ZipFile(target) as source, zipfile.ZipFile(old, "w") as out:
        for name in source.namelist():
            data = source.read(name)
            if name == "manifest.json":
                data = json.dumps({**json.loads(data), "format_version": 1}).encode()
            out.writestr(name, data)

    with pytest.raises(data_package.PackageError, match="version précédente"):
        data_package.inspect_package(old, workspace)


@pytest.mark.parametrize("name", ["bibliotheques/../x.yaml", "bibliotheques/CON.yaml", "bibliotheques/a b.yaml"])
def test_a_hostile_library_name_in_a_package_is_never_extracted(workspace, tmp_path, name):
    target = data_package.export_all(workspace, tmp_path / "out", "0.1.0")
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(target) as source, zipfile.ZipFile(bad, "w") as out:
        for item in source.namelist():
            out.writestr(item, source.read(item))
        out.writestr(name, b"format_version: 3\ncode: x\n")
    before = {p.relative_to(workspace).as_posix() for p in workspace.rglob("*")}

    with pytest.raises((data_package.PackageError, model.ModelError)):
        data_package.inspect_package(bad, workspace)

    assert {p.relative_to(workspace).as_posix() for p in workspace.rglob("*")} == before


def test_a_migration_backup_is_listed_with_its_type_and_cannot_be_restored(tmp_path):
    root = tmp_path / "ws"
    shutil.copytree(FIXTURE, root)
    migration.migrate_if_needed(root, "fr")

    listed = {b.name.split("-20")[0]: b for b in backups.list_backups(root)}

    assert {"migration-v1", "migration-v2"} <= set(listed)
    assert listed["migration-v2"].kind == backups.KIND_MIGRATION
    assert not listed["migration-v2"].restorable and listed["migration-v2"].note


def test_a_v3_save_backup_restores_the_libraries(workspace):
    backup = workspace / "backups" / "enregistrement-20261219-100000"
    shutil.copytree(workspace, backup, ignore=shutil.ignore_patterns("backups"))
    before = (workspace / "bibliotheques" / "fr.yaml").read_bytes()
    (workspace / "bibliotheques" / "fr.yaml").write_text("format_version: 3\ncode: fr\n", encoding="utf-8")

    entry = next(b for b in backups.list_backups(workspace) if b.name == backup.name)
    assert entry.restorable
    backups.restore(workspace, entry)

    assert (workspace / "bibliotheques" / "fr.yaml").read_bytes() == before


def test_a_draft_round_trips_in_the_new_layout(workspace):
    profile, cvs = model.load_model(workspace)
    base = document.load_base(workspace)

    assert recovery.write_draft(workspace, profile, cvs, "", {}, {}, base)
    draft = recovery.read_draft(workspace)

    assert draft.code == "fr" and draft.profile["nom"] == profile["nom"] and set(draft.cvs) == set(cvs)


def test_an_old_format_draft_is_refused_and_kept(workspace):
    folder = recovery._folder(workspace)
    folder.mkdir(parents=True)
    (folder / "profil.yaml").write_text("format_version: 2\nnom: Ancien\n", encoding="utf-8")
    (folder / "meta.json").write_text(json.dumps({"format_version": 2}), encoding="utf-8")

    with pytest.raises(recovery.DraftError):
        recovery.read_draft(workspace)

    moved = recovery.quarantine(workspace)
    assert (moved / "profil.yaml").read_text(encoding="utf-8").endswith("Ancien\n")


def test_the_language_dialog_preselects_french_and_returns_the_choice(qt_app):
    dialog = LanguageDialog()

    assert dialog.code == "fr"
    assert dialog.windowTitle()


def test_cancelling_the_language_question_changes_nothing(tmp_path):
    root = tmp_path / "ws"
    shutil.copytree(FIXTURE, root)
    before = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    assert workspace_mod.convert_if_needed(root, lambda: None) is False

    assert {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()} == before


def test_the_window_opens_a_migrated_folder_and_walks_every_space(qt_app, tmp_path):
    root = tmp_path / "ws"
    shutil.copytree(FIXTURE, root)
    assert workspace_mod.convert_if_needed(root, lambda: "fr") is True
    previous = engine.ROOT
    engine.set_root(root)
    window = MainWindow()
    window._box = lambda icon, title, text: SimpleNamespace(exec=lambda: None)
    try:
        for space in (HOME, PROFILE, CVS, APPEARANCE, EXPORTS, PREVIEW):
            window.goto(space)
        assert window.library_code == "fr" and workspace_mod.last_migration is None
    finally:
        window.dirty = False
        window.close()
        engine.ROOT = previous
