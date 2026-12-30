"""Migration of a v2 workspace (and, chained, a v1 one) to the v3 model: lossless, backed up, resumable.

Everything happens on copies in a temporary folder, never on a real workspace; the fixtures are fictional.
"""

from __future__ import annotations

import copy
import hashlib
import os
import shutil
from pathlib import Path

import pytest
import yaml

from seav import engine, migration, model
from seav import workspace as workspace_module

FIXTURE = Path(__file__).parent / "fixtures" / "v1_workspace"


class Crash(BaseException):
    """A hard stop (power cut, kill): not an Exception, so the migration's own clean-up never runs."""


def snapshot(root: Path, skip=("backups",)) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if relative.parts[0] in skip:
            continue
        found[relative.as_posix()] = path.read_bytes() if path.is_file() else b"<dossier>"
    return found


def backups(root: Path, prefix: str = "migration-v2-") -> list[Path]:
    folder = root / "backups"
    return sorted(folder.glob(f"{prefix}*")) if folder.is_dir() else []


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def v2(tmp_path: Path) -> Path:
    """A real v2 workspace: the v1 fixture taken through the first step only."""
    root = tmp_path / "ws"
    shutil.copytree(FIXTURE, root)
    migration.migrate_v1_to_v2(root)
    shutil.rmtree(root / "backups")  # (the v1 backup is not what these tests are about)
    (root / "images").mkdir()
    (root / "images" / "img-0000000a.jpg").write_bytes(b"\xff\xd8\xff\xe0fake-jpeg")
    return root


def written_v2(root: Path, profile: dict, cvs: dict) -> Path:
    """A v2 workspace made of these (composed) documents."""
    shutil.rmtree(root, ignore_errors=True)
    migration._write_v2(root, model.normalise_profile(profile), {k: model.normalise_cv(v) for k, v in cvs.items()})
    (root / "styles").mkdir()
    (root / "styles" / "theme.css").write_text(":root{--a:1}\n", encoding="utf-8")
    return root


def expected_bytes(tmp_path: Path, v2_root: Path, code: str = "fr") -> dict[str, bytes]:
    """What a clean run produces on a copy of `v2_root` (the reference of the resume tests)."""
    clean = tmp_path / f"clean-{code}-{len(list(tmp_path.glob('clean-*')))}"
    shutil.copytree(v2_root, clean)
    migration.migrate_if_needed(clean, code)
    return snapshot(clean)


# ----------------------------------------------------------------------------- the language question


def test_without_a_language_a_v2_workspace_is_not_touched(v2):
    before = snapshot(v2, skip=())
    answer = migration.migrate_if_needed(v2)
    assert answer == migration.NeedsLanguage("v2")
    assert snapshot(v2, skip=()) == before
    assert not (v2 / "backups").exists() and not (v2 / "bibliotheques").exists()


def test_without_a_language_a_v1_workspace_is_not_touched_either(tmp_path):
    root = tmp_path / "v1"
    shutil.copytree(FIXTURE, root)
    before = snapshot(root, skip=())
    assert migration.migrate_if_needed(root) == migration.NeedsLanguage("v1")
    assert snapshot(root, skip=()) == before


def test_ensure_workspace_without_a_language_raises_and_changes_nothing(v2):
    before = snapshot(v2, skip=())
    with pytest.raises(migration.NeedsLanguageError, match="dans quelle langue"):
        workspace_module.ensure_workspace(v2)
    assert snapshot(v2, skip=()) == before
    workspace_module.ensure_workspace(v2, library_code="fr")
    assert model.load_workspace(v2).libraries["fr"]


def test_a_fresh_folder_and_a_v3_folder_never_ask(tmp_path):
    root = tmp_path / "fresh"
    root.mkdir()
    assert migration.migrate_if_needed(root) is None
    workspace_module.ensure_workspace(root)
    assert migration.migrate_if_needed(root) is None


def test_convert_if_needed_asks_once_and_cancel_changes_nothing(v2):
    before = snapshot(v2, skip=())
    asked = []
    assert workspace_module.convert_if_needed(v2, lambda: asked.append(1)) is False  # cancelled: the answer is None
    assert asked == [1] and snapshot(v2, skip=()) == before
    assert workspace_module.convert_if_needed(v2, lambda: "en") is True
    assert workspace_module.last_migration is not None and workspace_module.last_migration.library == "en"
    assert workspace_module.convert_if_needed(v2, lambda: pytest.fail("asked twice")) is True


# --------------------------------------------------------------------------------------- the conversion


def test_the_conversion_keeps_everything_and_splits_the_common_data(v2):
    profile, cvs, converted = migration.read_v2(v2)
    assert converted == 0
    report = migration.migrate_if_needed(v2, "fr")
    assert isinstance(report, migration.MigrationReport) and report.library == "fr"
    ws = model.load_workspace(v2)
    assert model.compose(ws.common, ws.libraries["fr"]) == profile  # every field, every id, every unknown key
    assert {k: {**cv, "langue": ""} for k, cv in ws.cvs.items()} == cvs
    assert list(ws.cvs) == list(cvs)  # the order of the list
    assert all(cv["langue"] == "fr" for cv in ws.cvs.values())
    assert ws.common["bibliotheques"] == [{"code": "fr", "libelle": "Français", "defaut": True, "archivee": False}]
    assert not {"experiences", "formations", "competences"} & set(ws.common)
    assert (v2 / "images" / "img-0000000a.jpg").read_bytes() == b"\xff\xd8\xff\xe0fake-jpeg"


def test_the_code_is_the_callers_choice(v2):
    migration.migrate_if_needed(v2, "en")
    ws = model.load_workspace(v2)
    assert list(ws.libraries) == ["en"] and (v2 / "bibliotheques" / "en.yaml").is_file()
    assert ws.common["bibliotheques"][0] == {"code": "en", "libelle": "English", "defaut": True, "archivee": False}
    assert {cv["langue"] for cv in ws.cvs.values()} == {"en"}


def test_a_code_without_a_name_in_the_table_is_still_accepted(v2):
    migration.migrate_if_needed(v2, "pt-br")
    assert model.load_workspace(v2).common["bibliotheques"][0]["libelle"] == "pt-br"


@pytest.mark.parametrize("code", ["", "../x", "con", "FR", "fr/en", "fr.yaml", "x" * 50, "f", "fr\x00", "a b"])
def test_a_hostile_code_is_refused_before_anything_is_written(v2, code):
    before = snapshot(v2, skip=())
    with pytest.raises(migration.MigrationError, match="code de langue"):
        migration.migrate_if_needed(v2, code)
    assert snapshot(v2, skip=()) == before


def test_the_backup_is_a_verified_full_copy_made_first(v2):
    before = snapshot(v2)
    report = migration.migrate_if_needed(v2, "fr")
    backup = report.backup
    assert backup.parent == v2 / "backups" and backup.name.startswith("migration-v2-")
    for name, data in before.items():
        if data == b"<dossier>":
            continue
        assert (backup / name).read_bytes() == data, name  # profil.yaml, every CV, the picture, the theme
    assert not (backup / "bibliotheques").exists()
    assert report.message.startswith("Vos données ont été mises à jour vers le nouveau format")
    assert "bibliothèque « Français »" in report.message and backup.name in report.message


def test_a_corrupted_copy_is_detected_by_hash_and_nothing_moves(v2, monkeypatch):
    before = snapshot(v2, skip=())
    real = shutil.copy2

    def corrupting(source, destination, **kwargs):
        result = real(source, destination, **kwargs)
        if str(source).endswith("web.yaml"):
            with open(destination, "ab") as stream:
                stream.write(b"#")
        return result

    monkeypatch.setattr(migration.shutil, "copy2", corrupting)
    with pytest.raises(migration.MigrationError, match=r"web\.yaml diffère de l’original"):
        migration.migrate_if_needed(v2, "fr")
    assert {k: v for k, v in snapshot(v2, skip=("backups",)).items()} == {
        k: v for k, v in before.items() if not k.startswith("backups")
    }


def test_idempotent_and_deterministic(v2, tmp_path):
    other = tmp_path / "other"
    shutil.copytree(v2, other)
    migration.migrate_if_needed(v2, "fr")
    first = snapshot(v2)
    assert migration.migrate_if_needed(v2, "fr") is None and migration.migrate_if_needed(v2) is None
    assert snapshot(v2) == first and len(backups(v2)) == 1
    migration.migrate_if_needed(other, "fr")
    assert snapshot(other) == first  # same input, same bytes


def test_the_golden_renders_do_not_change_through_the_whole_chain(tmp_path):
    """A v1 folder -> v2 -> v3 prints the same HTML bytes as the demo data always did (the golden hashes)."""
    from test_render_golden import GOLDEN

    root = tmp_path / "chain"
    shutil.copytree(FIXTURE, root)
    report = migration.migrate_if_needed(root, "fr")
    assert report.earlier_backup is not None and report.earlier_backup.name.startswith("migration-v1-")
    assert report.backup.name.startswith("migration-v2-")
    assert "backups\\migration-v1-" in report.message
    previous = engine.ROOT
    engine.set_root(root)
    try:
        for (name, layout), expected in GOLDEN.items():
            html = engine.render_html(name, layout=layout)
            assert hashlib.sha256(html.encode("utf-8")).hexdigest() == expected, (name, layout)
    finally:
        engine.ROOT = previous


def test_a_v1_folder_goes_through_both_steps_with_both_backups(tmp_path):
    chain, stepwise = tmp_path / "chain", tmp_path / "stepwise"
    shutil.copytree(FIXTURE, chain)
    shutil.copytree(FIXTURE, stepwise)
    migration.migrate_v1_to_v2(stepwise)
    migration.migrate_v2_to_v3(stepwise, "fr")
    report = migration.migrate_if_needed(chain, "fr")
    assert len(backups(chain, "migration-v1-")) == 1 and len(backups(chain, "migration-v2-")) == 1
    assert not (chain / "data").exists() and not (chain / "versions").exists()
    assert snapshot(chain) == snapshot(stepwise)
    assert report.moved["profil.yaml"] and "bibliotheques/fr.yaml" in report.moved
    # the v2 backup of the chain holds the v2 files that the first step wrote
    assert (report.backup / "profil.yaml").read_text(encoding="utf-8").startswith("format_version: 2")


def test_a_failure_of_the_second_step_leaves_a_valid_v2_workspace_and_the_next_run_finishes(tmp_path, monkeypatch):
    root = tmp_path / "chain"
    shutil.copytree(FIXTURE, root)
    monkeypatch.setattr(
        migration, "convert_v2", lambda *a, **k: (_ for _ in ()).throw(migration.MigrationError("boum"))
    )
    with pytest.raises(migration.MigrationError, match="(?s)première fois.*dernière étape a échoué.*boum"):
        migration.migrate_if_needed(root, "fr")
    monkeypatch.undo()
    assert migration.read_v2(root)[0]["nom"]  # a v2 workspace, readable
    assert migration.migrate_if_needed(root) == migration.NeedsLanguage("v2")
    assert migration.migrate_if_needed(root, "fr") is not None
    assert model.load_workspace(root).libraries["fr"]


# --------------------------------------------------------------------------------------- weird inputs


def demo_v2(tmp_path: Path) -> tuple[dict, dict]:
    profile, cvs, _ = migration.read_v2(_demo_as_v2(tmp_path))
    return profile, cvs


def _demo_as_v2(tmp_path: Path) -> Path:
    ws = model.load_workspace(workspace_module.DEMO)
    return written_v2(
        tmp_path / "demo-v2",
        model.compose(ws.common, ws.libraries["fr"]),
        ws.cvs,
    )


def test_a_cv_selecting_a_missing_id_is_refused_naming_the_file_and_nothing_moves(tmp_path):
    profile, cvs = demo_v2(tmp_path)
    cvs["web"]["formations"] = [*cvs["web"]["formations"], "for-fantome"]
    root = written_v2(tmp_path / "bad", profile, cvs)
    before = snapshot(root, skip=())
    with pytest.raises(
        migration.MigrationError,
        match=r"(?s)cvs/web\.yaml : la formation « for-fantome » n’existe pas.*n’ont pas été modifiés",
    ):
        migration.migrate_if_needed(root, "fr")
    assert snapshot(root, skip=()) == before and not (root / "backups").exists()


def test_an_empty_profile_and_no_cv_at_all(tmp_path):
    root = written_v2(tmp_path / "empty", {}, {})
    migration.migrate_if_needed(root, "fr")
    ws = model.load_workspace(root)
    assert ws.cvs == {} and ws.libraries["fr"]["experiences"] == [] and ws.common["nom"] == ""
    assert (root / "cvs").is_dir()


def test_several_cvs_with_overrides_images_and_hidden_items_are_carried_untouched(tmp_path):
    profile, cvs = demo_v2(tmp_path)
    profile["photo"] = "img-0000000a"
    profile["tel_pro"] = "inconnu"
    cvs["web"]["apparence"] = {"photo": {"afficher": True, "forme": "rond"}}
    cvs["web"]["formats"]["ats"]["formations"] = cvs["web"]["formations"][:1]
    cvs["web"]["formats"]["ats"]["rubriques"] = ["profil", "experiences"]
    cvs["backend"]["certifications"] = []
    cvs["backend"]["experiences"][0]["missions"] = []
    cvs["generaliste"]["ordre"] = 7
    root = written_v2(tmp_path / "rich", profile, cvs)
    (root / "images").mkdir()
    (root / "images" / "img-0000000a.jpg").write_bytes(b"\xff\xd8\xff\xe0x")
    migration.migrate_if_needed(root, "fr")
    ws = model.load_workspace(root)
    assert ws.common["photo"] == "img-0000000a" and ws.libraries["fr"]["tel_pro"] == "inconnu"
    for cv_id, cv in cvs.items():
        assert {**ws.cvs[cv_id], "langue": ""} == model.normalise_cv(cv), cv_id
    assert list(ws.cvs) == [cv_id for cv_id, _ in sorted(cvs.items(), key=lambda item: (item[1]["ordre"], item[0]))]


def test_a_v2_key_the_model_reserves_is_kept_under_another_name(tmp_path):
    profile, cvs = demo_v2(tmp_path)
    profile.update(bibliotheques="x", interface_langue="y", code="z")
    root = written_v2(tmp_path / "reserved", profile, cvs)
    report = migration.migrate_if_needed(root, "fr")
    ws = model.load_workspace(root)
    assert ws.libraries["fr"]["bibliotheques_v2"] == "x" and ws.libraries["fr"]["code_v2"] == "z"
    assert ws.libraries["fr"]["interface_langue_v2"] == "y"
    assert len(report.notes) == 3


def test_a_profile_that_is_not_yaml_is_never_converted_nor_replaced(v2):
    (v2 / "profil.yaml").write_text("a: [", encoding="utf-8")
    before = snapshot(v2, skip=())
    assert migration.migrate_if_needed(v2, "fr") is None  # nothing to convert: opening it says what is wrong
    assert snapshot(v2, skip=()) == before
    with pytest.raises(model.ModelError, match="profil.yaml n’est pas un YAML valide"):
        model.load_workspace(v2)


def test_a_profile_of_a_newer_format_is_refused_and_a_cv_with_a_bad_name_is_named(v2):
    shutil.copy2(v2 / "cvs" / "web.yaml", v2 / "cvs" / "web - Copie.yaml")
    with pytest.raises(migration.MigrationError, match=r"web - Copie\.yaml|web - Copie"):
        migration.migrate_if_needed(v2, "fr")
    (v2 / "cvs" / "web - Copie.yaml").unlink()
    (v2 / "profil.yaml").write_text("format_version: 9\nnom: x\n", encoding="utf-8")
    before = snapshot(v2, skip=())
    assert migration.migrate_if_needed(v2, "fr") is None  # a newer file is never converted nor replaced
    assert snapshot(v2, skip=()) == before
    with pytest.raises(model.FormatVersionError, match="version plus récente"):
        model.load_workspace(v2)


def test_a_cvs_folder_that_is_a_link_is_refused(v2, tmp_path):
    outside = tmp_path / "outside"
    shutil.move(str(v2 / "cvs"), str(outside))
    try:
        os.symlink(outside, v2 / "cvs", target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are not allowed here")
    with pytest.raises(migration.MigrationError, match="raccourci"):
        migration.migrate_if_needed(v2, "fr")


# ------------------------------------------------------------------------------------ fault injection


def assert_v2_intact(root: Path, before: dict[str, bytes]) -> None:
    now = snapshot(root)
    assert now == {k: v for k, v in before.items() if not k.startswith("backups")}
    assert not (root / "bibliotheques").exists() and not list(root.glob(".migration*"))


def count_replaces(root: Path, tmp_path: Path) -> int:
    """How many `os.replace` calls a clean run makes (the fault tests fail each one in turn)."""
    probe = tmp_path / "probe"
    shutil.copytree(root, probe)
    calls = []
    real = os.replace

    def counting(source, destination, *a, **k):
        calls.append(destination)
        return real(source, destination, *a, **k)

    os.replace = counting  # type: ignore[assignment]
    try:
        migration.migrate_if_needed(probe, "fr")
    finally:
        os.replace = real
    return len(calls)


def test_a_failure_at_every_replace_leaves_v2_intact_and_a_rerun_succeeds(v2, tmp_path, monkeypatch):
    expected = expected_bytes(tmp_path, v2)
    total = count_replaces(v2, tmp_path)
    assert total >= 8  # staging writes (3 files per library, CV...) + the moves into place
    real = os.replace
    for failing in range(1, total + 1):
        root = tmp_path / f"fault-{failing}"
        shutil.copytree(v2, root)
        before = snapshot(root, skip=())
        seen = []

        def flaky(source, destination, *a, _seen=seen, _failing=failing, **k):
            _seen.append(1)
            if len(_seen) == _failing:
                raise OSError("remplacement refusé")
            return real(source, destination, *a, **k)

        monkeypatch.setattr(os, "replace", flaky)
        with pytest.raises(migration.MigrationError, match=r"vos fichiers n’ont pas été modifiés.*backups"):
            migration.migrate_if_needed(root, "fr")
        monkeypatch.undo()
        assert_v2_intact(root, before)
        assert len(backups(root)) == 1
        assert migration.migrate_if_needed(root, "fr") is not None, failing
        assert snapshot(root) == expected, failing
        assert len(backups(root)) == 2  # the first backup is never deleted


def test_a_hard_crash_at_every_replace_is_recovered_by_the_next_run(v2, tmp_path, monkeypatch):
    expected = expected_bytes(tmp_path, v2)
    total = count_replaces(v2, tmp_path)
    real = os.replace
    for crashing in range(1, total + 1):
        root = tmp_path / f"crash-{crashing}"
        shutil.copytree(v2, root)
        seen = []

        def dying(source, destination, *a, _seen=seen, _crashing=crashing, **k):
            _seen.append(1)
            if len(_seen) == _crashing:
                raise Crash()
            return real(source, destination, *a, **k)

        monkeypatch.setattr(os, "replace", dying)
        with pytest.raises(Crash):
            migration.migrate_if_needed(root, "fr")
        monkeypatch.undo()
        # whatever state the crash left, the folder is either v2 (maybe with half the new files) or already v3
        answer = migration.migrate_if_needed(root, "fr")
        assert snapshot(root) == expected, crashing
        assert not list(root.glob(".migration*")), crashing
        model.load_workspace(root)
        if answer is not None:
            assert backups(root)  # the verified copy was made again
        assert len(backups(root)) >= 1


def test_a_crash_with_a_library_written_for_another_language_is_cleaned_by_the_rerun(v2, tmp_path, monkeypatch):
    """The user answers `en`, the run dies half way, the next launch the user answers `fr`: no `en.yaml` is left."""
    real = os.replace

    def dying(source, destination, *a, **k):
        if Path(destination) == v2 / "profil.yaml":  # the commit point: the move out of the staging folder
            raise Crash()
        return real(source, destination, *a, **k)

    monkeypatch.setattr(os, "replace", dying)
    with pytest.raises(Crash):
        migration.migrate_if_needed(v2, "en")
    monkeypatch.undo()
    assert (v2 / "bibliotheques" / "en.yaml").is_file()  # the leftover of the interrupted run
    report = migration.migrate_if_needed(v2, "fr")
    assert [p.name for p in (v2 / "bibliotheques").iterdir()] == ["fr.yaml"]
    assert {cv["langue"] for cv in model.load_workspace(v2).cvs.values()} == {"fr"}
    assert (report.backup / "v3-ecarte" / "bibliotheques" / "en.yaml").is_file()  # set aside, never deleted
    assert any("interrompue" in note for note in report.notes)


@pytest.mark.parametrize("stage", ["convert_again", "staging_write", "staging_reload", "installed_reload", "swap"])
def test_a_failure_at_each_named_step_leaves_v2_intact(v2, tmp_path, monkeypatch, stage):
    expected = expected_bytes(tmp_path, v2)
    before = snapshot(v2, skip=())
    if stage == "convert_again":
        real_convert = migration.convert_v2
        calls = []

        def convert(*a, **k):
            calls.append(1)
            if len(calls) == 2:
                raise RuntimeError("conversion cassée")
            return real_convert(*a, **k)

        monkeypatch.setattr(migration, "convert_v2", convert)
    elif stage == "staging_write":
        monkeypatch.setattr(model, "save_workspace", lambda *a, **k: (_ for _ in ()).throw(OSError("écriture refusée")))
    elif stage in ("staging_reload", "installed_reload"):
        real_load = model.load_workspace
        seen = []

        def load(root, *a, **k):
            seen.append(1)
            if len(seen) == (1 if stage == "staging_reload" else 2):
                raise model.ModelError("fichier illisible")
            return real_load(root, *a, **k)

        monkeypatch.setattr(model, "load_workspace", load)
    else:
        monkeypatch.setattr(migration, "_swap_in_v3", lambda *a, **k: (_ for _ in ()).throw(OSError("bascule refusée")))
    with pytest.raises(migration.MigrationError, match="vos fichiers n’ont pas été modifiés"):
        migration.migrate_if_needed(v2, "fr")
    assert_v2_intact(v2, before)
    monkeypatch.undo()
    assert migration.migrate_if_needed(v2, "fr") is not None
    assert snapshot(v2) == expected


def test_a_mismatch_after_the_swap_puts_the_v2_files_back_from_the_copy(v2, monkeypatch):
    before = snapshot(v2)
    real_load = model.load_workspace
    seen = []

    def load(root, *a, **k):
        seen.append(1)
        loaded = real_load(root, *a, **k)
        if len(seen) == 2:  # the installed files: pretend they differ from what was built
            loaded.common["nom"] = "autre"
        return loaded

    monkeypatch.setattr(model, "load_workspace", load)
    with pytest.raises(migration.MigrationError, match="installés ne correspondent pas"):
        migration.migrate_if_needed(v2, "fr")
    assert snapshot(v2) == before  # profil.yaml and every CV are back, bibliotheques/ is set aside
    assert (backups(v2)[0] / "v3-ecarte" / "bibliotheques" / "fr.yaml").is_file()


def test_a_crash_during_the_clean_up_after_the_commit_is_harmless(v2, monkeypatch):
    real = shutil.rmtree
    calls = []

    def rmtree(path, *a, **k):
        if str(path).endswith(migration.STAGING_V3):
            calls.append(1)
            if len(calls) == 2:  # the clean-up after the commit
                raise Crash()
        return real(path, *a, **k)

    monkeypatch.setattr(migration.shutil, "rmtree", rmtree)
    with pytest.raises(Crash):
        migration.migrate_if_needed(v2, "fr")
    monkeypatch.undo()
    model.load_workspace(v2)  # already a valid v3 workspace
    assert migration.migrate_if_needed(v2, "fr") is None and len(backups(v2)) == 1


def test_a_missing_staging_moves_nothing_aside(v2, tmp_path):
    backup = tmp_path / "backup"
    backup.mkdir()
    with pytest.raises(migration.MigrationError, match="ont disparu"):
        migration._swap_in_v3(v2, tmp_path / "nowhere", backup)
    assert not (backup / "v3-ecarte").exists() and (v2 / "cvs" / "web.yaml").is_file()


def test_backups_and_output_are_never_touched(v2):
    (v2 / "backups" / "20250101-000000").mkdir(parents=True)
    (v2 / "backups" / "20250101-000000" / "profil.yaml").write_text("x", encoding="utf-8")
    (v2 / "output").mkdir()
    (v2 / "output" / "CV.pdf").write_bytes(b"%PDF")
    migration.migrate_if_needed(v2, "fr")
    assert (v2 / "backups" / "20250101-000000" / "profil.yaml").read_text(encoding="utf-8") == "x"
    assert (v2 / "output" / "CV.pdf").read_bytes() == b"%PDF"


def test_files_the_migration_does_not_own_stay_in_place(v2):
    (v2 / "reglages.json").write_text("{}", encoding="utf-8")
    (v2 / "exemples-ecartes.yaml").write_text("format_version: 1\necartes: []\n", encoding="utf-8")
    (v2 / "recovery" / "draft").mkdir(parents=True)
    (v2 / "recovery" / "draft" / "meta.json").write_text("{}", encoding="utf-8")
    keep = {
        k: v for k, v in snapshot(v2).items() if k.startswith(("reglages", "exemples", "recovery", "styles", "images"))
    }
    migration.migrate_if_needed(v2, "fr")
    assert {k: v for k, v in snapshot(v2).items() if k in keep} == keep


def test_v1_leftovers_next_to_a_v2_profile_are_cleaned_after_the_step(tmp_path):
    root = tmp_path / "both"
    shutil.copytree(FIXTURE, root)
    migration.migrate_v1_to_v2(root)
    shutil.copytree(FIXTURE / "data", root / "data")  # the user brought v1 files back: they match the v1 backup
    report = migration.migrate_if_needed(root, "fr")
    assert report is not None and not (root / "data" / "profil.yaml").exists()


def test_the_conversion_is_pure_and_checked():
    profile = model.normalise_profile({"nom": "Test", "experiences": [{"id": "exp-1", "poste": "X"}]})
    cv = model.normalise_cv({"id": "un", "nom": "Un", "experiences": [{"id": "exp-1", "missions": []}]})
    before = copy.deepcopy((profile, cv))
    ws, notes = migration.convert_v2(profile, {"un": cv}, "de")
    assert (profile, cv) == before and notes == []
    assert ws.cvs["un"]["langue"] == "de" and ws.common["bibliotheques"][0]["libelle"] == "Deutsch"
    assert migration.convert_v2(profile, {"un": cv}, "de")[0] == ws
    cv["formations"] = ["nulle-part"]
    with pytest.raises(migration.MigrationError, match="nulle-part"):
        migration.convert_v2(profile, {"un": cv}, "de")


def test_the_whole_conversion_is_lossless_for_the_yaml_of_a_cv(v2):
    original = yaml.safe_load((v2 / "cvs" / "web.yaml").read_text(encoding="utf-8"))
    migration.migrate_if_needed(v2, "fr")
    converted = yaml.safe_load((v2 / "cvs" / "web.yaml").read_text(encoding="utf-8"))
    assert converted.pop("langue") == "fr" and converted.pop("format_version") == 3
    original.pop("format_version")
    assert converted == original


def test_a_v2_cv_key_the_model_reserves_is_kept_under_another_name(tmp_path):
    """Review of E2: a V2 CV with its own `langue` (or `surcharges`...) lost it, or blocked the conversion."""
    profile, cvs = demo_v2(tmp_path)
    cvs["web"].update(surcharges={"a": "b"}, libelles="mes libellés")
    root = written_v2(tmp_path / "cv-keys", profile, cvs)
    path = root / "cvs" / "web.yaml"  # (the V2 writer drops `langue`: add the user's own key by hand)
    path.write_text(path.read_text(encoding="utf-8") + "langue: Français\n", encoding="utf-8")
    report = migration.migrate_if_needed(root, "fr")
    web = model.load_workspace(root).cvs["web"]
    assert web["langue"] == "fr" and web["langue_v2"] == "Français"
    assert web["surcharges_v2"] == {"a": "b"} and web["libelles_v2"] == "mes libellés"
    assert "surcharges" not in web and "libelles" not in web and len(report.notes) == 3


def test_a_v2_ref_key_on_an_item_is_kept_under_another_name(tmp_path):
    profile, cvs = demo_v2(tmp_path)
    first_group = next(iter(profile["competences"].values()))
    profile["experiences"][0]["ref"] = "Réf. 12 à voir"  # not a valid translation key: it used to block the migration
    profile["liens"][0]["ref"] = "abc"
    first_group["ref"] = "g"
    first_group["elements"][0]["ref"] = "c"
    root = written_v2(tmp_path / "refs", profile, cvs)
    migration.migrate_if_needed(root, "fr")
    library = model.load_workspace(root).libraries["fr"]
    assert library["experiences"][0]["ref_v2"] == "Réf. 12 à voir" and "ref" not in library["experiences"][0]
    group = next(iter(library["competences"].values()))
    assert group["ref_v2"] == "g" and group["elements"][0]["ref_v2"] == "c" and "ref" not in group["elements"][0]


def test_a_staging_folder_left_by_a_run_killed_after_its_commit_is_removed_by_the_next_launch(v2):
    migration.migrate_if_needed(v2, "fr")
    (v2 / migration.STAGING_V3).mkdir()
    (v2 / migration.STAGING_V3 / "profil.yaml").write_text("x", encoding="utf-8")
    assert migration.migrate_if_needed(v2) is None
    assert not (v2 / migration.STAGING_V3).exists()
