"""The workspace is seeded from the starter files and never overwritten."""

from __future__ import annotations

from pathlib import Path

from seav import engine, model
from seav import workspace as workspace_module
from seav.workspace import (
    BLANK,
    DEMO,
    FOLDER_NAME,
    HOME_VARIABLE,
    default_root,
    documents_folder,
    ensure_workspace,
)


def starter_files() -> list[Path]:
    return sorted(path.relative_to(DEMO) for path in DEMO.rglob("*") if path.is_file())


def test_starter_covers_every_file_the_editor_opens():
    names = {path.as_posix() for path in starter_files()}

    assert {"profil.yaml", "styles/theme.css", *(f"cvs/{name}.yaml" for name in model.cv_ids(DEMO))} <= names
    assert not any(name.startswith(("data/", "versions/")) for name in names)  # v1 folders are gone


def test_first_launch_seeds_every_starter_file_and_work_folders(tmp_path):
    root = ensure_workspace(tmp_path / "SeaV", DEMO)

    for relative in starter_files():
        assert (root / relative).read_bytes() == (DEMO / relative).read_bytes()
    assert (root / "backups").is_dir()
    assert (root / "output").is_dir()


def test_existing_files_are_never_overwritten(tmp_path):
    root = ensure_workspace(tmp_path / "SeaV", DEMO)
    edited = root / "profil.yaml"
    edited.write_text("nom: Alex MARTIN\n", encoding="utf-8")
    theme = root / "styles" / "theme.css"
    theme.write_text(":root { --navy: #000000; }\n", encoding="utf-8")

    ensure_workspace(root)

    assert edited.read_text(encoding="utf-8") == "nom: Alex MARTIN\n"
    assert theme.read_text(encoding="utf-8") == ":root { --navy: #000000; }\n"


def test_only_missing_files_are_restored(tmp_path):
    root = ensure_workspace(tmp_path / "SeaV", DEMO)
    kept = root / "profil.yaml"
    kept.write_text("format_version: 3\n", encoding="utf-8")
    (root / "styles" / "theme.css").unlink()

    ensure_workspace(root)

    assert kept.read_text(encoding="utf-8") == "format_version: 3\n"
    assert (root / "styles" / "theme.css").read_bytes() == (BLANK / "styles" / "theme.css").read_bytes()


def test_a_deleted_cv_does_not_come_back_but_a_fresh_folder_gets_all_of_them(tmp_path):
    root = ensure_workspace(tmp_path / "SeaV", DEMO)
    (root / "cvs" / "web.yaml").unlink()

    ensure_workspace(root)

    assert not (root / "cvs" / "web.yaml").exists()
    assert sorted(path.stem for path in (ensure_workspace(tmp_path / "Autre", DEMO) / "cvs").glob("*.yaml")) == [
        "backend",
        "generaliste",
        "logiciel",
        "web",
    ]


def test_seeding_works_in_a_folder_that_does_not_exist_yet(tmp_path):
    root = ensure_workspace(tmp_path / "a" / "b" / "SeaV", DEMO)

    assert (root / "profil.yaml").is_file() and (root / "cvs" / "web.yaml").is_file()


def test_environment_variable_overrides_the_default_root(tmp_path, monkeypatch):
    monkeypatch.setenv(HOME_VARIABLE, str(tmp_path / "portable"))

    assert default_root() == (tmp_path / "portable").resolve()


def test_default_root_is_documents_seav(monkeypatch):
    monkeypatch.delenv(HOME_VARIABLE, raising=False)

    assert default_root() == documents_folder() / FOLDER_NAME
    assert documents_folder().name  # the Documents folder Windows shows, wherever it was moved


def test_set_root_rebinds_the_engine_and_seeds_it(tmp_path):
    previous = engine.ROOT
    try:
        root = engine.set_root(tmp_path / "other")

        assert engine.ROOT == root == tmp_path / "other"
        assert (root / "cvs" / "mon-cv.yaml").is_file() and not (root / "cvs" / "generaliste.yaml").exists()
        assert (root / "output").is_dir()
    finally:
        engine.ROOT = previous


def test_rendering_writes_only_into_the_workspace(workspace):
    before = {path: (DEMO / path).read_bytes() for path in starter_files()}

    html_path = engine.render_profile("generaliste")

    assert html_path.parent == workspace / "output"
    assert {path: (DEMO / path).read_bytes() for path in starter_files()} == before


def test_templates_and_print_styles_stay_in_the_package(workspace):
    assert not (workspace / "templates").exists()
    assert not (workspace / "styles" / "ats.css").exists()
    assert not (workspace / "styles" / "visuel.css").exists()
    for path in (
        workspace_module.TEMPLATES / "base.html",
        workspace_module.STYLES / "ats.css",
        workspace_module.STYLES / "visuel.css",
        workspace_module.FONT,
    ):
        assert path.is_file()


def test_a_new_workspace_is_seeded_from_blank_and_the_demo_only_on_request(tmp_path):
    blank = ensure_workspace(tmp_path / "new")
    demo = ensure_workspace(tmp_path / "demo", DEMO)

    assert model.cv_ids(blank) == ["mon-cv"] and model.cv_ids(demo) == ["generaliste", "backend", "logiciel", "web"]
    assert model.load_profile(blank)["nom"] == "" and model.load_profile(demo)["nom"] == "Prénom NOM"
    assert (blank / "profil.yaml").read_bytes() == (workspace_module.BLANK / "profil.yaml").read_bytes()


def test_a_second_launch_never_brings_the_blank_cv_back_nor_adds_the_demo(tmp_path):
    root = ensure_workspace(tmp_path / "new")
    (root / "cvs" / "mon-cv.yaml").unlink()
    ensure_workspace(root)

    assert model.cv_ids(root) == []  # a deleted CV stays deleted; no demo CV appears either
