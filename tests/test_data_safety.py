"""E7, Données: the draft (autosave), the full export and import, the restore from backups/, the demonstration mode.

Everything works in throw-away folders (`conftest` points SEAV_HOME at a temporary one). The window tests use the
real window and the real profile editor, with the dialogs replaced by answers.
"""

from __future__ import annotations

import io
import json
import os
import stat
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from editor_helpers import edit, name_box

from seav import (
    backups,
    data_package,
    document,
    engine,
    model,
    recovery,
)
from seav import workspace as workspace_mod
from seav.data_dialogs import RestoreDialog
from seav.window import MainWindow

HOSTILE_PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def tree(root: Path) -> dict[str, bytes]:
    """Every file under `root` (relative POSIX name -> bytes): to prove that nothing changed."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def data_tree(root: Path) -> dict[str, bytes]:
    return {name: (root / name).read_bytes() for name in data_package.data_files(root)}


def make_zip(path: Path, entries: dict[str, bytes], manifest: dict | None = None, extra=()) -> Path:
    """A package built by hand: `entries` and a manifest that matches them unless `manifest` overrides keys."""
    document_ = {
        "format_version": data_package.PACKAGE_FORMAT,
        "app_version": "0.1.0",
        "created": "2026-12-18T10:00:00",
        "files": {name: data_package.sha256(data) for name, data in entries.items()},
    }
    document_.update(manifest or {})
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        if document_ is not None:
            archive.writestr("manifest.json", json.dumps(document_))
        for name, data in entries.items():
            archive.writestr(name, data)
        for info, data in extra:
            archive.writestr(info, data)
    return path


@pytest.fixture
def good(workspace, tmp_path) -> tuple[Path, dict[str, bytes]]:
    """(a valid exported package, its files by name)."""
    target = data_package.export_all(workspace, tmp_path / "out", "0.1.0")
    with zipfile.ZipFile(target) as archive:
        return target, {n: archive.read(n) for n in archive.namelist() if n != "manifest.json"}


# --------------------------------------------------------------------------------------------- draft


def draft_state(workspace: Path):
    profile, cvs = model.load_model(workspace)
    theme = (workspace / "styles" / "theme.css").read_text(encoding="utf-8")
    return profile, cvs, theme


def test_a_draft_round_trips_and_never_touches_the_files(workspace):
    before = tree(workspace)
    profile, cvs, theme = draft_state(workspace)
    profile["nom"] = "Brouillon Test"
    assert recovery.write_draft(workspace, profile, cvs, theme, {}, {"colors": {}, "scales": {}})
    assert recovery.has_draft(workspace)
    draft = recovery.read_draft(workspace)
    assert draft.profile["nom"] == "Brouillon Test"
    assert set(draft.cvs) == set(cvs) and draft.theme == theme
    changed = {k: v for k, v in tree(workspace).items() if not k.startswith("recovery/")}
    assert changed == before  # profil.yaml, cvs/ and the rest are byte-identical
    recovery.clear_draft(workspace)
    assert not recovery.has_draft(workspace) and tree(workspace) == before


def test_an_invalid_state_keeps_the_previous_draft(workspace):
    profile, cvs, theme = draft_state(workspace)
    assert recovery.write_draft(workspace, profile, cvs, theme, {}, {"colors": {}, "scales": {}})
    first = tree(workspace / "recovery")
    cv_id = next(iter(cvs))
    cvs[cv_id]["experiences"] = ["exp-inconnue"]
    assert not recovery.write_draft(workspace, profile, cvs, theme, {}, {"colors": {}, "scales": {}})
    assert tree(workspace / "recovery") == first


def test_a_draft_left_between_the_two_renames_is_still_read(workspace):
    profile, cvs, theme = draft_state(workspace)
    recovery.write_draft(workspace, profile, cvs, theme, {}, {"colors": {}, "scales": {}})
    (workspace / "recovery" / "draft").rename(workspace / "recovery" / "draft.old")  # a crash in the swap
    assert recovery.has_draft(workspace) and recovery.read_draft(workspace).cvs


def test_a_damaged_draft_is_reported_then_set_aside(workspace):
    profile, cvs, theme = draft_state(workspace)
    recovery.write_draft(workspace, profile, cvs, theme, {}, {"colors": {}, "scales": {}})
    (workspace / "recovery" / "draft" / "profil.yaml").write_bytes(b"[ pas du yaml")
    with pytest.raises(recovery.DraftError, match="abîmé"):
        recovery.read_draft(workspace)
    kept = recovery.quarantine(workspace)
    assert kept.is_dir() and not recovery.has_draft(workspace)


def test_the_autosave_setting_is_on_by_default_and_persists(workspace):
    assert recovery.autosave_enabled(workspace)
    recovery.set_autosave(workspace, False)
    assert not recovery.autosave_enabled(workspace)
    (workspace / recovery.SETTINGS).write_bytes(b"\xff pas du json")
    assert recovery.autosave_enabled(workspace)  # an unreadable setting never switches the safety net off


# ---------------------------------------------------------------------------------- export and import


def test_export_then_import_is_byte_equal(workspace, tmp_path):
    original = data_tree(workspace)
    (workspace / "output").mkdir(exist_ok=True)
    (workspace / "output" / "cv.pdf").write_bytes(b"%PDF")
    target = data_package.export_all(workspace, tmp_path / "out", "0.1.0")
    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
        manifest = json.loads(archive.read("manifest.json"))
    assert "manifest.json" in names and not any(n.startswith(("output", "backups")) for n in names)
    assert (
        manifest["format_version"] == data_package.PACKAGE_FORMAT
        and manifest["app_version"] == "0.1.0"
        and manifest["created"]
    )
    assert set(manifest["files"]) == set(original)
    # the workspace changes, then the import brings the exported data back
    (workspace / "profil.yaml").write_bytes(b"format_version: 3\n")
    for path in (workspace / "cvs").glob("*.yaml"):
        path.unlink()
    info = data_package.inspect_package(target, workspace)
    assert "CV" in info.summary() and info.file_count == len(original)
    backup = data_package.replace_workspace(workspace, info.staging, "import")
    assert data_tree(workspace) == original
    assert backup.name.startswith("import-") and (backup / "profil.yaml").read_bytes() == b"format_version: 3\n"
    assert (workspace / "output" / "cv.pdf").read_bytes() == b"%PDF"  # PDFs untouched
    assert not [p for p in workspace.iterdir() if p.name.startswith((".import-", ".remplace-"))]


def test_export_never_overwrites_a_file(workspace, tmp_path):
    first = data_package.export_all(workspace, tmp_path / "out", "0.1.0")
    first_bytes = first.read_bytes()
    second = data_package.export_all(workspace, tmp_path / "out", "0.1.0")
    third = data_package.export_all(workspace, tmp_path / "out", "0.1.0")
    assert len({first, second, third}) == 3 and first.read_bytes() == first_bytes
    assert not list((tmp_path / "out").glob("*.tmp"))


def link_info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    return info


def hostile_cases(files: dict[str, bytes]):
    profile = files["profil.yaml"]
    return {
        "zip-slip": ({**files, "../evil.txt": b"x"}, None, "chemin dangereux"),
        "zip-slip profond": ({**files, "cvs/../../evil.yaml": b"x"}, None, "chemin dangereux"),
        "chemin absolu": ({**files, "/evil.txt": b"x"}, None, "chemin dangereux"),
        "lecteur": ({**files, "C:/evil.txt": b"x"}, None, "chemin dangereux"),
        "bombe": ({**files, "profil.yaml": b"0" * (60 * 1024 * 1024)}, None, "beaucoup trop gros"),
        "empreinte fausse": (
            files,
            {"files": {**{n: data_package.sha256(d) for n, d in files.items()}, "profil.yaml": "0" * 64}},
            "abîmé",
        ),
        "format futur": (files, {"format_version": 99}, "plus récente"),
        "format absent": (files, {"format_version": "1"}, "format"),
        "fichier en trop": ({**files, "notes.txt": b"x"}, None, "inattendu"),
        "image mal nommée": ({**files, "images/photo.jpg": HOSTILE_PNG}, None, "inattendu"),
        "image truquée": ({**files, "images/img-0000abcd.jpg": b"pas une image"}, None, "n’est pas une image"),
        "profil invalide": ({**files, "profil.yaml": b"format_version: 3\nprofil: 3\n"}, None, "pas utilisable"),
        "profil absent": ({n: d for n, d in files.items() if n != "profil.yaml"}, None, "profil"),
        "non déclaré": (files, {"files": {"profil.yaml": data_package.sha256(profile)}}, "manifeste"),
    }


@pytest.mark.parametrize("case", list(hostile_cases({"profil.yaml": b""})))
def test_a_hostile_package_is_refused_and_nothing_is_written(workspace, tmp_path, good, case):
    _, files = good
    entries, manifest, message = hostile_cases(files)[case]
    archive = make_zip(tmp_path / "hostile.zip", entries, manifest)
    before = tree(workspace)
    with pytest.raises(data_package.PackageError, match=message):
        data_package.inspect_package(archive, workspace)
    assert tree(workspace) == before
    assert not [p for p in workspace.iterdir() if p.name.startswith(".import-")]


def test_other_hostile_shapes(workspace, tmp_path, good):
    _, files = good
    before = tree(workspace)
    link = make_zip(tmp_path / "link.zip", files, extra=[(link_info("cvs/lien.yaml"), "profil.yaml")])
    no_manifest = tmp_path / "no-manifest.zip"
    with zipfile.ZipFile(no_manifest, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    corrupt = tmp_path / "corrupt.zip"
    corrupt.write_bytes(b"PK\x03\x04 pas une archive du tout " * 8)
    garbage = tmp_path / "text.zip"
    garbage.write_text("bonjour")
    duplicate = tmp_path / "duplicate.zip"
    with zipfile.ZipFile(duplicate, "w") as archive:
        archive.writestr("manifest.json", "{}")
        with pytest.warns(UserWarning):
            archive.writestr("profil.yaml", b"a")
            archive.writestr("profil.yaml", b"b")
    expected = {
        link: "lien symbolique",
        no_manifest: "manifest.json",
        corrupt: "archive",
        garbage: "archive",
        duplicate: "deux fois",
    }
    for archive_path, message in expected.items():
        with pytest.raises(data_package.PackageError, match=message):
            data_package.inspect_package(archive_path, workspace)
    with pytest.raises(data_package.PackageError, match="lire"):
        data_package.inspect_package(tmp_path / "absent.zip", workspace)
    assert tree(workspace) == before


def test_a_package_with_a_missing_picture_or_bad_json_is_refused(workspace, tmp_path, good):
    _, files = good
    with_banner = {n: d for n, d in files.items()}
    # a CV that points to a picture the archive does not have
    cv_name = next(n for n in files if n.startswith("cvs/"))
    text = files[cv_name].decode("utf-8")
    cv = model.load_cv(workspace, Path(cv_name).stem)
    cv["apparence"] = {"banniere": {"type": "image", "image": "img-0badf00d"}}
    with_banner[cv_name] = model.dumps(cv).encode("utf-8")
    assert text
    with pytest.raises(data_package.PackageError):
        data_package.inspect_package(make_zip(tmp_path / "a.zip", with_banner), workspace)
    broken = tmp_path / "b.zip"
    with zipfile.ZipFile(broken, "w") as archive:
        archive.writestr("manifest.json", "{pas du json")
    with pytest.raises(data_package.PackageError, match="manifeste"):
        data_package.inspect_package(broken, workspace)


def test_an_import_that_fails_part_way_puts_everything_back(workspace, tmp_path, good, monkeypatch):
    archive, files = good
    (workspace / "profil.yaml").write_bytes(files["profil.yaml"] + b"# modifie\n")
    before_data = data_tree(workspace)
    for failing_call in range(1, 8):  # one injected failure at each step of the replacement
        info = data_package.inspect_package(archive, workspace)
        real, calls = os.replace, []

        def flaky(source, target, real=real, calls=calls, failing_call=failing_call):
            calls.append(source)
            if len(calls) == failing_call:
                raise PermissionError("verrou simulé")
            return real(source, target)

        monkeypatch.setattr(data_package.os, "replace", flaky)
        with pytest.raises(PermissionError):
            data_package.replace_workspace(workspace, info.staging, "import")
        monkeypatch.undo()
        assert data_tree(workspace) == before_data, failing_call
        info.cleanup()
        assert not [p for p in workspace.iterdir() if p.name.startswith(".remplace-")]
    assert model.load_model(workspace)  # still a whole, valid workspace


# ------------------------------------------------------------------------------------------ restore


def make_save(workspace: Path, nom: str) -> tuple[Path, dict[str, bytes]]:
    """A real save (so a real backup of the previous files) that renames the first CV; (backup, the files before)."""
    before = data_tree(workspace)
    base = document.load_base(workspace)
    profile, cvs = document.assemble(base["profile"], base["cvs"], base["profile"])
    first = next(iter(cvs))
    cvs[first]["nom"] = nom
    theme = (workspace / "styles" / "theme.css").read_text(encoding="utf-8")
    backup, _ = document.save_state(workspace, profile, cvs, base, theme)
    return backup, before


def test_restore_round_trip_and_the_current_state_is_backed_up_first(workspace):
    backup, before = make_save(workspace, "Nom après")
    after = data_tree(workspace)
    assert after != before
    entries = backups.list_backups(workspace)
    entry = next(e for e in entries if e.path == backup)
    assert entry.restorable and entry.kind == backups.KIND_SAVE and entry.cv_names
    count = len(entries)
    safety = backups.restore(workspace, entry)
    assert data_tree(workspace) == before
    assert safety.name.startswith("avant-restauration-")
    assert {n: (safety / n).read_bytes() for n in data_package.data_files(safety)} == after  # the state it replaced
    assert len(backups.list_backups(workspace)) == count + 1 and backup.is_dir()  # nothing was deleted


def test_odd_backup_folders_are_listed_and_explained_never_fatal(workspace):
    folder = workspace / "backups"
    (folder / "vide").mkdir()
    (folder / "20200101-000000-000000").mkdir()
    (folder / "20200101-000000-000000" / "cvs").mkdir()
    (folder / "20200101-000000-000000" / "cvs" / "web.yaml").write_bytes(b"format_version: 3\n")
    (folder / "migration-v1-20200102-000000" / "data").mkdir(parents=True)
    (folder / "migration-v1-20200102-000000" / "data" / "cv.yaml").write_bytes(b"x")
    (folder / "bruit.txt").write_text("pas un dossier")
    (folder / "20200103-000000-000000").mkdir()
    (folder / "20200103-000000-000000" / "profil.yaml").write_bytes(b"\xff\xfe pas du yaml")
    by_name = {e.name: e for e in backups.list_backups(workspace)}
    assert "bruit.txt" not in by_name
    assert not by_name["vide"].restorable and "vide" in by_name["vide"].note
    assert not by_name["20200101-000000-000000"].restorable and "incomplète" in by_name["20200101-000000-000000"].note
    assert by_name["migration-v1-20200102-000000"].kind == "migration"
    assert "version 1" in by_name["migration-v1-20200102-000000"].note
    before = tree(workspace)
    with pytest.raises(data_package.PackageError):
        backups.restore(workspace, by_name["vide"])
    assert tree(workspace) == before


def test_a_backup_that_does_not_validate_changes_nothing(workspace):
    folder = workspace / "backups" / "20200103-000000-000000"
    folder.mkdir()
    (folder / "profil.yaml").write_bytes(b"[ pas du yaml")
    (folder / "cvs").mkdir()
    (folder / "cvs" / "web.yaml").write_bytes(b"format_version: 3\n")
    entry = next(e for e in backups.list_backups(workspace) if e.path == folder)
    before = data_tree(workspace)
    with pytest.raises(data_package.PackageError):
        backups.restore(workspace, entry)
    assert data_tree(workspace) == before


def test_usage_and_manual_purge_keep_recent_and_migration_backups(workspace):
    folder = workspace / "backups"
    old = datetime.now() - timedelta(days=200)
    names = [old.strftime("%Y%m%d-%H%M%S-000000"), "import-" + old.strftime("%Y%m%d-%H%M%S-000000")]
    names.append("migration-v1-" + old.strftime("%Y%m%d-%H%M%S"))
    for name in names:
        (folder / name).mkdir()
        (folder / name / "profil.yaml").write_bytes(b"x" * 2048)
    recent = datetime.now().strftime("%Y%m%d-%H%M%S-000000")
    (folder / recent).mkdir()
    assert backups.usage(workspace) >= 3 * 2048
    candidates = backups.purge_candidates(workspace, 90)
    assert {c.name for c in candidates} == set(names[:2])  # not the migration one, not the recent one
    assert backups.purge(candidates) == 2
    assert (folder / names[2]).is_dir() and (folder / recent).is_dir() and not (folder / names[0]).exists()


# -------------------------------------------------------------------------------------------- demo


def test_demo_workspace_is_reset_each_time_and_only_deletes_its_own_folder(workspace, tmp_path):
    demo = workspace_mod.demo_root()
    assert demo.parent == Path(os.environ["SEAV_HOME"]).parent and demo != workspace
    root = workspace_mod.prepare_demo(workspace)
    (root / "profil.yaml").write_bytes(b"change")
    (root / "extra.txt").write_text("x")
    assert workspace_mod.prepare_demo(workspace) == root
    assert not (root / "extra.txt").exists() and workspace_mod.is_demo(root)
    assert model.load_model(root)  # fictional starter data
    # a folder that is not ours is never emptied
    stranger = tmp_path / "ailleurs-x-demo"
    stranger.mkdir()
    (stranger / "precieux.txt").write_text("à moi")
    os.environ["SEAV_HOME"] = str(tmp_path / "ailleurs-x")
    with pytest.raises(OSError, match="pas le nôtre"):
        workspace_mod.prepare_demo(workspace)
    assert (stranger / "precieux.txt").read_text() == "à moi"


def test_the_demo_never_overlaps_the_real_workspace(workspace, monkeypatch, tmp_path):
    monkeypatch.setenv("SEAV_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(workspace_mod, "demo_root", lambda: tmp_path / "home" / "sous-dossier")
    with pytest.raises(OSError, match="chevauche"):
        workspace_mod.prepare_demo(tmp_path / "home")


# ---------------------------------------------------------------------------------------- window


def stub(window):
    window.shown, window.errors, window.opened = [], [], []
    window.show_info = lambda title, text: window.shown.append((title, text))
    window.show_error = lambda title, text, status=None: window.errors.append((title, text))
    window._box = lambda icon, title, text: SimpleNamespace(
        addButton=lambda *a: None, exec=lambda: None, clickedButton=lambda: None
    )
    window.open_path = lambda path: window.opened.append(Path(path))
    window._autosave_timer.stop()
    return window


@pytest.fixture
def win(qt_app, workspace):
    window = stub(MainWindow())
    yield window
    window.dirty = False
    window.close()


def test_autosave_writes_a_draft_not_the_files(win, workspace):
    before = data_tree(workspace)
    assert not win.autosave_now()  # clean: nothing to protect
    edit(win, lambda p: p.__setitem__("nom", "Brouillon Fenêtre"))
    assert win.dirty and win.autosave_now()
    assert "Brouillon enregistré à" in win.status.text()
    assert data_tree(workspace) == before  # never the user's files
    assert recovery.read_draft(workspace).profile["nom"] == "Brouillon Fenêtre"
    assert not win.autosave_now()  # nothing new since
    assert win.save()
    assert not recovery.has_draft(workspace)  # a normal save clears it


def test_autosave_can_be_switched_off(win, workspace):
    win.autosave_action.setChecked(False)
    edit(win, lambda p: p.__setitem__("nom", "Sans filet"))
    assert not win.autosave_now() and not recovery.has_draft(workspace)
    assert not recovery.autosave_enabled(workspace)
    win.autosave_action.setChecked(True)
    assert win.autosave_now() and recovery.has_draft(workspace)


def test_the_timers_are_the_fixed_ones(win):
    assert recovery.INTERVAL_MS == 30_000 and win._autosave_timer.interval() == 30_000
    assert win._idle_timer.isSingleShot()


def crashed_session(workspace) -> MainWindow:
    """A window that edited, autosaved, and was killed: it is never closed, so nothing clears the draft."""
    first = stub(MainWindow())
    edit(first, lambda p: p.__setitem__("nom", "Travail perdu"))
    assert first.autosave_now()
    first._idle_timer.stop()
    first.hide()
    return first


def test_recover_after_a_crash(qt_app, workspace):
    crashed = crashed_session(workspace)
    before = data_tree(workspace)
    assert "Travail perdu" not in b"".join(before.values()).decode("utf-8")
    second = stub(MainWindow())
    second._ask_recovery = lambda draft: "restore"
    assert second.offer_recovery()
    assert name_box(second).text() == "Travail perdu" and second.dirty
    assert data_tree(workspace) == before  # restored in the editor, not in the files
    assert "récupéré" in second.status.text()
    assert second.save()
    assert "Travail perdu" in (workspace / "profil.yaml").read_text(encoding="utf-8")
    assert not recovery.has_draft(workspace)
    second.dirty = False
    second.close()
    crashed.dirty = False
    crashed.close()


def test_discard_the_draft_after_a_crash(qt_app, workspace):
    crashed = crashed_session(workspace)
    before = data_tree(workspace)
    second = stub(MainWindow())
    asked = []
    second._ask_recovery = lambda draft: asked.append(draft.when()) or "discard"
    assert not second.offer_recovery()
    assert asked and not recovery.has_draft(workspace) and not second.dirty
    assert data_tree(workspace) == before
    assert not second.offer_recovery()  # nothing left to offer
    second.close()
    crashed.dirty = False
    crashed.close()


def test_a_damaged_draft_is_set_aside_at_launch(win, workspace):
    (workspace / "recovery" / "draft").mkdir(parents=True)
    (workspace / "recovery" / "draft" / "meta.json").write_text("pas du json")
    assert not win.offer_recovery()
    assert win.shown and "abîmé" in win.shown[-1][1]
    assert list((workspace / "recovery").glob("abime-*"))


def test_closing_discarding_clears_the_draft(qt_app, workspace):
    window = stub(MainWindow())
    edit(window, lambda p: p.__setitem__("nom", "Je jette"))
    assert window.autosave_now()
    window.ask_unsaved = lambda text="": "discard"
    window.close()
    assert not recovery.has_draft(workspace)


def test_export_from_the_menu_includes_unsaved_choice_and_writes_one_zip(win, workspace):
    win.ask_unsaved = lambda text="": "discard"
    target = win.export_data()
    assert target and target.parent == workspace / "exports-donnees" and target.suffix == ".zip"
    assert target.parent.is_relative_to(workspace)
    other = win.export_data()
    assert other != target and target.is_file()
    assert [a.text() for a in win.menu_actions][-4:-1] == [
        "Exporter toutes mes données…",
        "Importer des données…",
        "Restaurer une sauvegarde…",
    ]


def test_import_from_the_window_backs_up_and_reloads(win, workspace, tmp_path):
    archive = data_package.export_all(workspace, tmp_path / "out", "0.1.0")
    exported = data_tree(workspace)
    (workspace / "profil.yaml").write_bytes((workspace / "profil.yaml").read_bytes() + b"# autre\n")
    win._ask_package = lambda: str(archive)
    win._confirm = lambda title, text, yes: "Importer" in yes and "CV" in text
    assert win.import_data()
    assert data_tree(workspace) == exported
    assert win.switch_request == "reload" and win._leaving
    backup = next(p for p in (workspace / "backups").iterdir() if p.name.startswith("import-"))
    assert "backups/" + backup.name in win.shown[-1][1]  # the message says where the safety copy is
    assert (backup / "profil.yaml").read_bytes().endswith(b"# autre\n")


def test_import_refused_or_declined_changes_nothing(win, workspace, tmp_path):
    before = tree(workspace)
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"pas une archive")
    win._ask_package = lambda: str(bad)
    assert not win.import_data()
    assert win.errors and "n’ont pas été modifiés" in win.errors[-1][1]
    good_archive = data_package.export_all(workspace, tmp_path / "out", "0.1.0")
    before = tree(workspace)
    win._ask_package = lambda: str(good_archive)
    win._confirm = lambda *a: False
    assert not win.import_data()
    assert tree(workspace) == before and win.switch_request is None


def test_import_failure_in_the_window_leaves_the_files(win, workspace, tmp_path, monkeypatch):
    archive = data_package.export_all(workspace, tmp_path / "out", "0.1.0")
    before = data_tree(workspace)
    win._ask_package = lambda: str(archive)
    win._confirm = lambda *a: True
    real = os.replace
    count = []

    def flaky(a, b):
        count.append(a)
        if len(count) == 3:
            raise PermissionError("simulé")
        return real(a, b)

    monkeypatch.setattr(data_package.os, "replace", flaky)
    assert not win.import_data()
    monkeypatch.undo()
    assert win.errors and "restés comme avant" in win.errors[-1][1]
    assert data_tree(workspace) == before and win.switch_request is None


def test_restore_from_the_window(win, workspace):
    backup, before = make_save(workspace, "Autre nom")
    entry = next(e for e in backups.list_backups(workspace) if e.path == backup)
    win._ask_backup = lambda: entry
    win._confirm = lambda *a: True
    assert win.restore_backup()
    assert data_tree(workspace) == before and win.switch_request == "reload"
    assert "avant-restauration-" in win.shown[-1][1]


def test_demo_requests_and_banner(qt_app, workspace):
    window = stub(MainWindow())
    assert not window.demo and window.demo_action.text() == "Mode démonstration"
    window.start_demo()
    assert window.switch_request == "demo"
    demo = workspace_mod.prepare_demo(workspace)
    engine.set_root(demo)
    try:
        in_demo = stub(MainWindow())
        assert (
            in_demo.demo
            and "vos données ne sont pas touchées"
            in in_demo.demo_banner.findChild(type(in_demo.status), "demoText").text()
        )
        assert in_demo.demo_action.text() == "Quitter la démonstration"
        in_demo.leave_demo()
        assert in_demo.switch_request == "real"
    finally:
        engine.set_root(workspace)


def test_a_demo_session_leaves_the_real_workspace_byte_identical(qt_app, workspace):
    window = stub(MainWindow())
    window.dirty = False
    window.close()
    real = tree(workspace)
    demo = workspace_mod.prepare_demo(workspace)
    engine.set_root(demo)
    try:
        session = stub(MainWindow())
        session.ask_unsaved = lambda text="": "discard"
        edit(session, lambda p: p.__setitem__("nom", "Démo seulement"))
        assert session.autosave_now() and session.save()
        edit(session, lambda p: p.__setitem__("nom", "Démo encore"))
        assert session.autosave_now()
        exported = session.export_data()
        assert exported and exported.is_relative_to(demo)
        session.close()
    finally:
        engine.set_root(workspace)
    assert tree(workspace) == real  # not one byte, not one new file
    assert "Démo seulement" in (demo / "profil.yaml").read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------ dialogs


def test_restore_dialog_lists_previews_and_is_keyboard_operable(qt_app, workspace, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    make_save(workspace, "Un nom")
    (workspace / "backups" / "vide").mkdir()
    dialog = RestoreDialog(workspace)
    assert dialog.list.count() == len(backups.list_backups(workspace)) >= 2
    assert dialog.list.accessibleName() and dialog.preview.accessibleName() and dialog.usage.accessibleName()
    assert "sauvegarde(s)" in dialog.usage.text()
    dialog.show()
    dialog.list.setFocus()
    QTest.keyClick(dialog.list, Qt.Key.Key_Down)
    entries = backups.list_backups(workspace)
    odd = next(i for i, e in enumerate(entries) if e.name == "vide")
    dialog.list.setCurrentRow(odd)
    assert not dialog.restore_button.isEnabled() and "vide" in dialog.preview.text()
    dialog.list.setCurrentRow(next(i for i, e in enumerate(entries) if e.restorable))
    assert dialog.restore_button.isEnabled() and "CV :" in dialog.preview.text()
    dialog.restore_button.click()
    assert dialog.chosen is not None and dialog.chosen.restorable
    emitted = []
    dialog.folder_requested.connect(lambda: emitted.append(True))
    dialog.folder_button.click()
    assert emitted
    dialog.close()


def test_restore_dialog_purge_is_confirmed_and_listed(qt_app, workspace):
    old = (datetime.now() - timedelta(days=300)).strftime("%Y%m%d-%H%M%S-000000")
    (workspace / "backups" / old).mkdir()
    (workspace / "backups" / old / "profil.yaml").write_bytes(b"x")
    dialog = RestoreDialog(workspace)
    shown = []
    dialog._ask_days = lambda: 30
    dialog._confirm_purge = lambda entries, days: shown.append([e.name for e in entries]) or False
    assert dialog.purge_old() == 0 and shown == [[old]] and (workspace / "backups" / old).is_dir()
    dialog._confirm_purge = lambda entries, days: True
    assert dialog.purge_old() == 1 and not (workspace / "backups" / old).exists()
    dialog.close()


def test_the_workspace_files_are_never_in_a_zip_by_name_alone(workspace, tmp_path):
    (workspace / "cvs" / "Copie de web.yaml").write_bytes(b"x")  # a name the app does not use is not packaged
    (workspace / "images").mkdir(exist_ok=True)
    (workspace / "images" / "notes.txt").write_text("x")
    target = data_package.export_all(workspace, tmp_path, "0.1.0")
    with zipfile.ZipFile(io.BytesIO(target.read_bytes())) as archive:
        assert not any("Copie" in n or "notes" in n for n in archive.namelist())


def test_the_view_of_the_library_persists_and_never_costs_another_setting(workspace):
    views, sorts = ("liste", "grille"), ("manuel", "nom", "creation")
    assert recovery.library_view(workspace, views, sorts) == ("liste", "manuel")  # the first of each by default
    recovery.set_autosave(workspace, False)
    recovery.set_library_view(workspace, "grille", "nom")
    assert recovery.library_view(workspace, views, sorts) == ("grille", "nom")
    assert not recovery.autosave_enabled(workspace)  # each setting is merged, not overwritten
    recovery.set_autosave(workspace, True)
    assert recovery.library_view(workspace, views, sorts) == ("grille", "nom")
    recovery.set_library_view(workspace, "mosaïque", "au hasard")  # not understood: the defaults
    assert recovery.library_view(workspace, views, sorts) == ("liste", "manuel")
    (workspace / recovery.SETTINGS).write_bytes(b"\xff pas du json")
    assert recovery.library_view(workspace, views, sorts) == ("liste", "manuel")
