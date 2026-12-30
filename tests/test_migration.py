"""Migration of a v1 workspace (data/ + versions/) to the model: lossless, backed up, recoverable.

A v1 folder goes through the v1 -> v2 step and the v2 -> v3 step in one run (`migrate_if_needed(root, "fr")`: the
language of the texts is the caller's answer); `test_migration_v3.py` covers the second step on its own."""

from __future__ import annotations

import copy
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from seav import languages, migration, model
from seav import workspace as workspace_module
from seav.workspace import DEMO, ensure_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "v1_workspace"


class Crash(BaseException):
    """A hard stop (power cut, kill): not an Exception, so the migration's own clean-up never runs."""


@pytest.fixture
def v1(tmp_path: Path) -> Path:
    """A fresh copy of the v1 fixture workspace."""
    root = tmp_path / "ws"
    shutil.copytree(FIXTURE, root)
    return root


def snapshot(root: Path, skip=("backups",)) -> dict[str, bytes]:
    """Every file of the workspace (relative path -> bytes), plus the folders, minus `skip` top-level names."""
    found: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if relative.parts[0] in skip:
            continue
        found[relative.as_posix()] = path.read_bytes() if path.is_file() else b"<dossier>"
    return found


def v2_bytes(root: Path) -> dict[str, bytes]:
    """The data files of the migrated workspace (named for history: they are the current format's)."""
    return {
        key: value
        for key, value in snapshot(root).items()
        if key == "profil.yaml" or key.startswith(("cvs/", "bibliotheques/"))
    }


def load_docs(root: Path) -> dict:
    return migration.read_v1(root)


def write_v1(root: Path, docs: dict) -> None:
    """Write v1 documents (the shape of `read_v1`) as a v1 workspace; a None document is not written."""
    shutil.rmtree(root, ignore_errors=True)
    (root / "data").mkdir(parents=True)
    (root / "versions").mkdir()
    for key in migration.V1_DATA_KEYS:
        if docs.get(key) is not None:
            (root / "data" / f"{key}.yaml").write_text(yaml.safe_dump(docs[key], allow_unicode=True), encoding="utf-8")
    for stem, version in docs.get("versions", {}).items():
        (root / "versions" / f"{stem}.yaml").write_text(yaml.safe_dump(version, allow_unicode=True), encoding="utf-8")


def backups(root: Path) -> list[Path]:
    return sorted((root / "backups").glob("migration-v1-*")) if (root / "backups").is_dir() else []


def migrated(tmp_path: Path, docs: dict):
    root = tmp_path / "weird"
    write_v1(root, docs)
    report = migration.migrate_if_needed(root, "fr")
    return root, report, *model.load_model(root)


# ------------------------------------------------------------------------------------ fixture


def test_the_fixture_migrates_to_exactly_the_v2_starter(v1):
    report = migration.migrate_if_needed(v1, "fr")

    assert report is not None
    starter = {
        path.relative_to(DEMO).as_posix(): path.read_bytes()
        for path in sorted(DEMO.rglob("*"))
        if path.is_file() and path.relative_to(DEMO).parts[0] != "styles"
    }
    assert v2_bytes(v1) == starter
    assert (v1 / "styles" / "theme.css").read_bytes() == (FIXTURE / "styles" / "theme.css").read_bytes()
    assert (DEMO / "styles" / "theme.css").read_bytes() == (FIXTURE / "styles" / "theme.css").read_bytes()


def test_the_migrated_workspace_is_a_valid_model_with_the_old_cv_order(v1):
    migration.migrate_if_needed(v1, "fr")

    profile, cvs = model.load_model(v1)

    assert list(cvs) == ["generaliste", "backend", "logiciel", "web"]
    assert [cv["nom"] for cv in cvs.values()] == ["Généraliste", "Backend", "Logiciel", "Web"]
    assert [cv["ordre"] for cv in cvs.values()] == [1, 2, 3, 4]
    assert profile["experiences"][0]["affichage"] == "missions"
    assert [(e["affichage"], e["contrat"]) for e in profile["experiences"][1:]] == [("description", "Stage")] * 2


def test_ids_are_deterministic_and_keep_the_v1_keys(v1):
    migration.migrate_if_needed(v1, "fr")
    profile, cvs = model.load_model(v1)

    assert [item["id"] for item in profile["liens"]] == ["lie-1", "lie-2"]
    assert [item["id"] for item in profile["langues"]] == ["lan-1", "lan-2", "lan-3"]
    assert [item["id"] for item in profile["formations"]] == ["for-1", "for-2", "for-3"]
    assert [item["id"] for item in profile["experiences"]] == ["exp-1", "exp-2", "exp-3"]
    assert [item["id"] for item in profile["recommandations"]] == ["rec-1", "rec-2"]
    assert list(profile["competences"]) == [f"#{n}" for n in range(1, 9)]
    assert list(profile["projets"]) == ["budget", "portfolio", "bibliotheque", "meteo", "quiz"]
    assert list(profile["experiences"][0]["missions"])[:3] == ["scripts", "correction", "tests"]
    assert cvs["backend"]["experiences"] == [
        {"id": "exp-1", "missions": ["scripts", "correction", "tests", "outils"]},
        {"id": "exp-2", "missions": []},
        {"id": "exp-3", "missions": []},
    ]
    assert cvs["generaliste"]["formations"] == ["for-1", "for-2", "for-3"]
    assert cvs["generaliste"]["langues"] == ["lan-1", "lan-2", "lan-3"]


def test_report_tells_what_moved_and_where_the_backup_is(v1):
    report = migration.migrate_if_needed(v1, "fr")

    first = report.earlier_backup
    assert first.parent == v1 / "backups" and first.name.startswith("migration-v1-")
    assert report.backup.parent == v1 / "backups" and report.backup.name.startswith("migration-v2-")
    assert str(first.name) in report.message and str(report.backup.name) in report.message
    assert report.moved["profil.yaml"] == [f"data/{key}.yaml" for key in migration.V1_DATA_KEYS]
    assert report.moved["cvs/web.yaml"] == ["versions/web.yaml"]
    assert report.notes == []


def test_the_backup_holds_every_v1_file_identically_and_v1_leaves_the_live_place(v1):
    before = snapshot(v1)

    report = migration.migrate_if_needed(v1, "fr")

    assert snapshot(report.earlier_backup, skip=()) == before
    assert not (v1 / "data").exists() and not (v1 / "versions").exists()
    assert (v1 / "styles" / "theme.css").is_file()
    assert not list(v1.glob(".migration*"))


def test_a_second_run_does_nothing(v1):
    migration.migrate_if_needed(v1, "fr")
    after = snapshot(v1, skip=())

    assert migration.migrate_if_needed(v1, "fr") is None
    assert snapshot(v1, skip=()) == after


def test_a_v2_or_empty_root_is_left_alone(tmp_path):
    empty = tmp_path / "vide"
    empty.mkdir()
    seeded = ensure_workspace(tmp_path / "v2", DEMO)
    before = snapshot(seeded, skip=())

    assert migration.migrate_if_needed(empty, "fr") is None
    assert list(empty.iterdir()) == []
    assert migration.migrate_if_needed(tmp_path / "absent", "fr") is None
    assert migration.migrate_if_needed(seeded, "fr") is None
    assert snapshot(seeded, skip=()) == before


def test_same_input_gives_same_bytes_whatever_the_time_or_hash_seed(tmp_path, v1):
    other = tmp_path / "other"
    shutil.copytree(FIXTURE, other)
    migration.migrate_if_needed(v1, "fr")
    migration.migrate_if_needed(other, "fr")
    assert v2_bytes(v1) == v2_bytes(other)

    program = (
        "import sys, pathlib; from seav import migration, model;"
        "p, c, _ = migration.convert_v1(migration.read_v1(pathlib.Path(sys.argv[1])));"
        "print(model.dumps(p)); [print(model.dumps(c[k])) for k in c]"
    )
    outputs = []
    for seed in ("1", "12345"):
        env = os.environ | {"PYTHONHASHSEED": seed, "PYTHONPATH": str(Path(workspace_module.__file__).parent.parent)}
        outputs.append(
            subprocess.run(
                [sys.executable, "-c", program, str(FIXTURE)], env=env, capture_output=True, check=True
            ).stdout
        )
    assert outputs[0] == outputs[1]


def test_convert_v1_is_pure_and_does_not_modify_its_input():
    docs = load_docs(FIXTURE)
    snapshot_before = copy.deepcopy(docs)

    first = migration.convert_v1(docs)
    second = migration.convert_v1(docs)

    assert docs == snapshot_before
    assert first == second


def test_convert_v1_output_is_stable_when_normalised_again():
    profile, cvs, _ = migration.convert_v1(load_docs(FIXTURE))

    assert model.normalise_profile(profile) == profile
    assert {key: model.normalise_cv(cv) for key, cv in cvs.items()} == cvs
    model.validate(profile, cvs)


def leaves(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from leaves(item)
    elif isinstance(value, list):
        for item in value:
            yield from leaves(item)
    else:
        yield str(value)


def test_every_v1_value_ends_up_in_v2():
    docs = load_docs(FIXTURE)
    profile, cvs, _ = migration.convert_v1(docs)
    v2 = set(leaves(profile)) | set(leaves(cvs))
    keys = {"principale", "stages", "rubriques_visuel", "rubriques_ats", "missions"}  # v1 shapes that have a new home

    for name in ("profil", "experiences", "competences", "projets"):
        for leaf in set(leaves(docs[name])) - keys:
            assert leaf in v2, f"{name} : {leaf!r} perdu"
    for stem, version in docs["versions"].items():
        for leaf in set(leaves(version)) - keys - {"nom"}:
            assert leaf in v2, f"{stem} : {leaf!r} perdu"


# ------------------------------------------------------------------------------- weird v1 inputs


def base_docs() -> dict:
    return copy.deepcopy(load_docs(FIXTURE))


def test_legacy_forms_are_normalised_exactly_as_v1_did(tmp_path):
    docs = base_docs()
    docs["competences"]["#1"] = {"titre": "Ancien", "texte": "Python, SQL ,, Git "}
    docs["competences"]["#2"]["elements"] = "HTML\n\nCSS\n"
    docs["profil"]["langues"] = "Français langue maternelle · Anglais B2 · Espagnol"
    del docs["projets"]["budget"]["masquer_ats"]
    for version in docs["versions"].values():
        del version["rubriques_visuel"], version["rubriques_ats"]

    _, _, profile, cvs = migrated(tmp_path, docs)

    assert profile["competences"]["#1"] == {
        "titre": "Ancien",
        "elements": [
            {"id": "ele-1", "texte": "Python"},
            {"id": "ele-2", "texte": "SQL"},
            {"id": "ele-3", "texte": "Git"},
        ],
    }
    assert [chip["texte"] for chip in profile["competences"]["#2"]["elements"]] == ["HTML", "CSS"]
    legacy = "Français langue maternelle · Anglais B2 · Espagnol"
    assert [(item["nom"], item["niveau"]) for item in profile["langues"]] == [
        (item["nom"], item["niveau"]) for item in languages.normalize_languages(legacy)
    ]
    assert profile["langues"][1]["niveau"] == "C1"  # v1 forced English to C1 when it read a legacy text
    assert profile["projets"]["budget"]["masquer_ats"] is False
    assert cvs["web"]["formats"]["graphique"]["rubriques"] == list(model.DEFAULT_GRAPHIC_SECTIONS)
    assert cvs["web"]["formats"]["ats"]["rubriques"] == list(model.DEFAULT_ATS_SECTIONS)


def test_missing_optional_files_and_keys_give_a_valid_empty_model(tmp_path):
    docs = {"profil": {"nom": "Alex", "email": None, "telephone": 612345678}, "versions": {}}

    root, report, profile, cvs = migrated(tmp_path, docs)

    assert report is not None and cvs == {}
    assert profile["nom"] == "Alex" and profile["email"] == "" and profile["telephone"] == "612345678"
    assert profile["experiences"] == [] and profile["competences"] == {} and profile["projets"] == {}
    assert profile["liens"] == [] and profile["recommandations"] == [] and profile["a_confirmer"] == []


def test_empty_lists_and_a_cv_with_almost_nothing(tmp_path):
    docs = {
        "profil": {"nom": "Alex", "liens": [], "formations": [], "langues": [], "recommandations": []},
        "experiences": {"principale": None, "stages": []},
        "competences": {},
        "projets": {},
        "versions": {"generaliste": {"missions": [], "competences": [], "projets": []}},
    }

    _, _, profile, cvs = migrated(tmp_path, docs)

    assert profile["experiences"] == []
    assert cvs["generaliste"]["experiences"] == []
    assert cvs["generaliste"]["template"] == "visuel.html" and cvs["generaliste"]["max_pages"] == 1
    assert cvs["generaliste"]["formats"]["ats"]["rubriques"] == list(model.DEFAULT_ATS_SECTIONS)


def test_quoted_and_unquoted_numbers_unicode_and_odd_keys(tmp_path):
    docs = base_docs()
    docs["versions"]["web"]["max_pages"] = "2"
    docs["experiences"]["principale"]["missions"] = {1: "Un 🚀 « test » – ünïcode", "2": "Deux"}
    for version in docs["versions"].values():
        version["missions"] = [1, "2"]
    docs["profil"]["nom"] = "Zoë 山田 O’Neil"
    docs["profil"]["formations"][0]["periode"] = 2025

    root, _, profile, cvs = migrated(tmp_path, docs)

    assert cvs["web"]["max_pages"] == 2
    assert profile["experiences"][0]["missions"] == {"1": "Un 🚀 « test » – ünïcode", "2": "Deux"}
    assert cvs["web"]["experiences"][0]["missions"] == ["1", "2"]
    assert profile["nom"] == "Zoë 山田 O’Neil" and profile["formations"][0]["periode"] == "2025"
    assert "山田" in (root / "profil.yaml").read_text(encoding="utf-8")


def test_unknown_extra_keys_are_kept_under_the_same_name(tmp_path):
    docs = base_docs()
    docs["profil"]["permis"] = "B"
    docs["profil"]["liens"][0]["note"] = "à voir"
    docs["profil"]["formations"][0]["mention"] = "bien"
    docs["profil"]["recommandations"][0]["poste"] = "Tuteur"
    docs["experiences"]["principale"]["service"] = "R&D"
    docs["experiences"]["stages"][0]["tuteur"] = "M. Exemple"
    docs["experiences"]["stages"][1]["contrat"] = "Observation"
    docs["experiences"]["divers"] = {"a": [1, 2]}
    docs["competences"]["#1"]["niveau"] = 3
    docs["projets"]["quiz"]["licence"] = "MIT"
    docs["versions"]["web"]["objectif"] = "alternance"
    docs["versions"]["web"]["formations"] = ["à ne pas écraser"]
    docs["profil"]["projets"] = "clé réservée de la v2"

    _, _, profile, cvs = migrated(tmp_path, docs)

    assert profile["permis"] == "B"
    assert profile["liens"][0]["note"] == "à voir"
    assert profile["formations"][0]["mention"] == "bien"
    assert profile["recommandations"][0]["poste"] == "Tuteur"
    assert profile["experiences"][0]["service"] == "R&D"
    assert profile["experiences"][1]["tuteur"] == "M. Exemple"
    assert (profile["experiences"][2]["contrat"], profile["experiences"][2]["contrat_v1"]) == ("Stage", "Observation")
    assert profile["reste_v1"] == {"experiences": {"divers": {"a": [1, 2]}}}
    assert profile["competences"]["#1"]["niveau"] == 3
    assert profile["projets"]["quiz"]["licence"] == "MIT"
    assert cvs["web"]["objectif"] == "alternance"
    assert cvs["web"]["formations_v1"] == ["à ne pas écraser"] and len(cvs["web"]["formations"]) == 3
    assert profile["projets_v1"] == "clé réservée de la v2"
    assert set(profile["projets"]) == {"budget", "portfolio", "bibliotheque", "meteo", "quiz"}


def test_a_leftover_note_removed_by_v1_is_reported(tmp_path):
    docs = base_docs()
    docs["profil"]["a_confirmer"] += ["Confirmer le niveau d’anglais"]

    _, report, profile, _ = migrated(tmp_path, docs)

    assert profile["a_confirmer"] == ["Remplacer les informations d’exemple (nom, contacts, parcours) par les vôtres"]
    assert any("Confirmer le niveau d’anglais" in note for note in report.notes)


def test_extra_version_files_are_migrated_after_the_four_known_ones(tmp_path):
    docs = base_docs()
    docs["versions"]["Mon CV"] = copy.deepcopy(docs["versions"]["web"]) | {"nom": "Mon CV"}
    docs["versions"]["alpha"] = copy.deepcopy(docs["versions"]["web"]) | {"nom": "autre nom"}

    _, _, _, cvs = migrated(tmp_path, docs)

    assert list(cvs) == ["generaliste", "backend", "logiciel", "web", "mon-cv", "alpha"]
    assert cvs["alpha"]["nom"] == "Alpha" and cvs["alpha"]["nom_v1"] == "autre nom"
    assert [cvs[key]["ordre"] for key in cvs] == [1, 2, 3, 4, 5, 6]


@pytest.mark.parametrize(
    ("edit", "expected"),
    [
        (lambda d: d["versions"]["web"]["missions"].append("fantome"), "versions/web.yaml : la mission « fantome »"),
        (lambda d: d["versions"]["web"]["projets"].append("fantome"), "versions/web.yaml : le projet « fantome »"),
        (lambda d: d["versions"]["web"]["competences"].append("#99"), "versions/web.yaml : le groupe de compétences"),
        (lambda d: d["versions"]["web"].update(missions="tests"), "« missions » doit être une liste"),
        (
            lambda d: d["versions"]["web"]["projets"].append("quiz") or d["versions"]["web"]["projets"].append("quiz"),
            "en double",
        ),
        (lambda d: d["versions"]["web"].update(rubriques_ats=["profil", "magie"]), "rubriques inconnues"),
        (lambda d: d["versions"]["web"].update(template="x.html"), "« template » doit être"),
        (lambda d: d["versions"]["web"].update(max_pages="beaucoup"), "« max_pages » n’a pas le bon format"),
        (lambda d: d.update(profil={}), "data/profil.yaml est vide"),
        (lambda d: d["profil"].update(liens=["pas une fiche"]), "data/profil.yaml / liens"),
        (lambda d: d["competences"].update({"#9": "texte"}), "data/competences.yaml / #9"),
        (lambda d: d["projets"].update({1: {}, "1": {}}), "apparaît deux fois"),
        (lambda d: d["experiences"].update(principale=["x"]), "data/experiences.yaml / principale"),
    ],
)
def test_data_that_cannot_be_carried_over_is_refused_before_anything_is_touched(tmp_path, edit, expected):
    docs = base_docs()
    edit(docs)
    root = tmp_path / "ws"
    write_v1(root, docs)
    before = snapshot(root, skip=())

    with pytest.raises(migration.MigrationError) as error:
        migration.migrate_if_needed(root, "fr")

    assert expected in str(error.value)
    assert "n’ont pas été modifiés" in str(error.value)
    assert snapshot(root, skip=()) == before  # nothing created either: no backup, no staging


def test_a_broken_yaml_file_is_refused_and_named(v1):
    (v1 / "versions" / "web.yaml").write_text("titre: [oups\n", encoding="utf-8")
    before = snapshot(v1, skip=())

    with pytest.raises(migration.MigrationError, match=r"versions/web\.yaml est illisible"):
        migration.migrate_if_needed(v1, "fr")

    assert snapshot(v1, skip=()) == before


# ------------------------------------------------------------------------------- fault injection


def clean_result(tmp_path: Path) -> dict[str, bytes]:
    root = tmp_path / "reference"
    shutil.copytree(FIXTURE, root)
    migration.migrate_if_needed(root, "fr")
    return v2_bytes(root)


def assert_v1_intact(root: Path, before: dict[str, bytes]) -> None:
    assert snapshot(root) == before, "le dossier v1 a changé"
    assert not list(root.glob(".migration*"))


def fail_replace(monkeypatch, destination_name: str, source_part: str = "", error=None):
    real = os.replace
    error = error or OSError("remplacement refusé")

    def replace(source, destination, *args, **kwargs):
        if Path(destination).name == destination_name and source_part in str(source):
            raise error
        return real(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace)


def test_failure_while_copying_the_backup_leaves_v1_untouched_and_says_where(v1, monkeypatch):
    before = snapshot(v1)
    real = shutil.copy2
    calls = []

    def copy2(source, destination, **kwargs):
        calls.append(source)
        if len(calls) == 3:
            raise OSError("disque plein")
        return real(source, destination, **kwargs)

    monkeypatch.setattr(migration.shutil, "copy2", copy2)
    with pytest.raises(migration.MigrationError, match="copie de sécurité.*disque plein.*backups") as error:
        migration.migrate_if_needed(v1, "fr")

    assert "n’ont pas été modifiés" in str(error.value)
    assert_v1_intact(v1, before)
    monkeypatch.undo()
    assert migration.migrate_if_needed(v1, "fr") is not None
    assert not (v1 / "data").exists()


def test_a_corrupted_backup_copy_is_detected_by_hash(v1, monkeypatch):
    before = snapshot(v1)
    real = shutil.copy2

    def corrupting_copy(source, destination, **kwargs):
        result = real(source, destination, **kwargs)
        if str(source).endswith("projets.yaml"):
            with open(destination, "ab") as stream:
                stream.write(b"#")
        return result

    monkeypatch.setattr(migration.shutil, "copy2", corrupting_copy)
    with pytest.raises(migration.MigrationError, match=r"projets\.yaml diffère de l’original"):
        migration.migrate_if_needed(v1, "fr")

    assert_v1_intact(v1, before)


@pytest.mark.parametrize("stage", ["save", "reload_staging", "reload_live", "swap_cvs", "swap_profile"])
def test_any_failure_before_the_end_leaves_v1_intact_and_a_rerun_succeeds(v1, tmp_path, monkeypatch, stage):
    before = snapshot(v1)
    expected = clean_result(tmp_path)
    if stage == "save":
        monkeypatch.setattr(migration, "_write_v2", lambda *a, **k: (_ for _ in ()).throw(OSError("erreur d’écriture")))
    elif stage in ("reload_staging", "reload_live"):
        real_load = migration.read_v2
        seen = []

        def load(root):
            seen.append(root)
            if len(seen) == (1 if stage == "reload_staging" else 2):
                raise model.ModelError("fichier illisible")
            return real_load(root)

        monkeypatch.setattr(migration, "read_v2", load)
    elif stage == "swap_cvs":
        fail_replace(monkeypatch, "cvs")
    else:
        fail_replace(monkeypatch, "profil.yaml", ".migration")

    with pytest.raises(
        migration.MigrationError, match=r"vos fichiers n’ont pas été modifiés.*backups\\?/?migration-v1-"
    ):
        migration.migrate_if_needed(v1, "fr")

    assert_v1_intact(v1, before)
    assert not (v1 / "profil.yaml").exists() and not (v1 / "cvs").exists()
    assert len(backups(v1)) == 1
    monkeypatch.undo()
    assert migration.migrate_if_needed(v1, "fr") is not None
    assert v2_bytes(v1) == expected
    assert len(backups(v1)) == 2  # the first backup is never deleted


@pytest.mark.parametrize("stage", ["after_backup", "after_staging", "between_cvs_and_profile", "after_commit"])
def test_a_hard_crash_at_any_point_is_recovered_by_the_next_run(v1, tmp_path, monkeypatch, stage):
    expected = clean_result(tmp_path)
    before = snapshot(v1)
    if stage == "after_backup":
        monkeypatch.setattr(migration, "convert_v1", _crash_on_second_call(migration.convert_v1))
    elif stage == "after_staging":
        fail_replace(monkeypatch, "cvs", ".migration", Crash())
    elif stage == "between_cvs_and_profile":
        fail_replace(monkeypatch, "profil.yaml", ".migration", Crash())
    else:
        monkeypatch.setattr(migration, "_remove_v1", lambda *a, **k: (_ for _ in ()).throw(Crash()))

    with pytest.raises(Crash):
        migration.migrate_if_needed(v1, "fr")

    if stage != "after_commit":
        assert {
            k: v for k, v in snapshot(v1).items() if not k.startswith(("cvs", migration.STAGING, "profil"))
        } == before
    monkeypatch.undo()
    first_backups = backups(v1)
    migration.migrate_if_needed(v1, "fr")

    assert v2_bytes(v1) == expected
    assert not (v1 / "data").exists() and not (v1 / "versions").exists()
    assert not list(v1.glob(".migration*"))
    model.load_model(v1)
    if stage == "after_commit":
        assert backups(v1) == first_backups  # the committed v2 won: no second migration
    else:
        assert len(backups(v1)) == len(first_backups) + 1


def _crash_on_second_call(function):
    calls = []

    def wrapper(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise Crash()
        return function(*args, **kwargs)

    return wrapper


def test_v1_files_and_a_leftover_cvs_folder_without_profile_v1_wins_and_the_leftover_is_set_aside(v1):
    before = snapshot(v1)
    (v1 / "cvs").mkdir()
    (v1 / "cvs" / "orphelin.yaml").write_text("format_version: 2\nid: orphelin\n", encoding="utf-8")

    report = migration.migrate_if_needed(v1, "fr")

    profile, cvs = model.load_model(v1)
    assert list(cvs) == ["generaliste", "backend", "logiciel", "web"]
    assert profile["nom"] == "Prénom NOM"
    assert (report.earlier_backup / "v2-ecarte" / "cvs" / "orphelin.yaml").is_file()
    assert {k: v for k, v in snapshot(report.earlier_backup).items() if not k.startswith("v2-ecarte")} == before


def test_a_broken_v2_profile_is_never_replaced_by_the_v1_files_left_behind(v1):
    """A v1 file that could not be deleted must not turn a later typo in profil.yaml into a second conversion."""
    (v1 / "profil.yaml").write_text("format_version: 2\nnom: [cassé\n", encoding="utf-8")
    before = snapshot(v1, skip=())

    with pytest.raises(model.ModelError, match=r"profil\.yaml.*ligne \d+.*\n.*encore présents.*Rien n’a été modifié"):
        migration.migrate_if_needed(v1, "fr")

    assert snapshot(v1, skip=()) == before  # no backup, no staging, nothing set aside


def test_the_edits_made_after_a_migration_survive_a_locked_v1_file_and_a_typo(v1, monkeypatch):
    real_unlink = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name == "profil.yaml" and self.parent.name == "data":
            raise PermissionError("verrouillé")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    migration.migrate_if_needed(v1, "fr")
    monkeypatch.undo()
    web = v1 / "cvs" / "web.yaml"
    web.write_text(web.read_text(encoding="utf-8").replace("titre:", "titre: modifié #", 1), encoding="utf-8")
    profile = v1 / "profil.yaml"
    profile.write_text(profile.read_text(encoding="utf-8") + "\nfaute: [\n", encoding="utf-8")
    before = snapshot(v1, skip=())

    with pytest.raises(model.ModelError, match="profil.yaml"):
        migration.migrate_if_needed(v1, "fr")

    assert snapshot(v1, skip=()) == before
    assert sorted(path.name for path in (v1 / "cvs").iterdir()) == [
        "backend.yaml",
        "generaliste.yaml",
        "logiciel.yaml",
        "web.yaml",
    ]


def test_a_v2_written_by_a_newer_format_is_never_overwritten_by_leftover_v1_files(v1):
    (v1 / "profil.yaml").write_text("format_version: 4\nnom: Futur\n", encoding="utf-8")
    (v1 / "cvs").mkdir()
    (v1 / "cvs" / "x.yaml").write_text("format_version: 4\nid: x\n", encoding="utf-8")
    before = snapshot(v1, skip=())

    with pytest.raises(model.FormatVersionError, match="plus récente"):
        migration.migrate_if_needed(v1, "fr")

    assert snapshot(v1, skip=()) == before


def test_a_swap_whose_staging_has_vanished_moves_nothing_aside(v1, tmp_path):
    (v1 / "cvs").mkdir()
    (v1 / "cvs" / "mien.yaml").write_text("format_version: 2\nid: mien\n", encoding="utf-8")
    backup = tmp_path / "sauvegarde"
    backup.mkdir()

    with pytest.raises(migration.MigrationError, match="disparu"):
        migration._swap_in(v1, v1 / migration.STAGING, backup)

    assert (v1 / "cvs" / "mien.yaml").is_file() and not (backup / "v2-ecarte").exists()


def test_a_failed_swap_puts_the_leftover_cvs_folder_back(v1):
    (v1 / "cvs").mkdir()
    (v1 / "cvs" / "mien.yaml").write_text("format_version: 2\nid: mien\n", encoding="utf-8")
    real = os.replace

    def replace(source, destination, *args, **kwargs):
        if Path(destination).name == "cvs" and migration.STAGING in str(source):
            raise OSError("remplacement refusé")
        return real(source, destination, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(os, "replace", replace)
        with pytest.raises(migration.MigrationError):
            migration.migrate_if_needed(v1, "fr")

    assert (v1 / "cvs" / "mien.yaml").is_file()


def test_v1_files_and_a_valid_v2_the_v2_wins_without_a_second_backup(v1):
    migration.migrate_if_needed(v1, "fr")
    (v1 / "data").mkdir()
    (v1 / "versions").mkdir()
    for key in migration.V1_DATA_KEYS:
        shutil.copy2(FIXTURE / "data" / f"{key}.yaml", v1 / "data")
    shutil.copy2(FIXTURE / "versions" / "web.yaml", v1 / "versions")
    edited = v1 / "versions" / "backend.yaml"
    edited.write_text("titre: modifié après la sauvegarde\n", encoding="utf-8")
    v2_before = v2_bytes(v1)
    backups_before = backups(v1)

    assert migration.migrate_if_needed(v1, "fr") is None

    assert v2_bytes(v1) == v2_before and backups(v1) == backups_before
    assert not (v1 / "data").exists() and not (v1 / "versions" / "web.yaml").exists()
    assert edited.read_text(encoding="utf-8") == "titre: modifié après la sauvegarde\n"  # not in a backup: kept
    assert not migration.is_v1(v1)


def test_a_leftover_staging_folder_is_cleaned(v1, tmp_path):
    (v1 / migration.STAGING).mkdir()
    (v1 / migration.STAGING / "profil.yaml").write_text("à jeter", encoding="utf-8")

    migration.migrate_if_needed(v1, "fr")

    assert v2_bytes(v1) == clean_result(tmp_path)
    assert not (v1 / migration.STAGING).exists()


def test_existing_backups_and_the_output_folder_are_never_touched(v1):
    (v1 / "backups" / "20260101-000000" / "data").mkdir(parents=True)
    old = v1 / "backups" / "20260101-000000" / "data" / "profil.yaml"
    old.write_text("ancienne sauvegarde", encoding="utf-8")
    (v1 / "output").mkdir()
    pdf = v1 / "output" / "CV_Test.html"
    pdf.write_text("<html>", encoding="utf-8")

    migration.migrate_if_needed(v1, "fr")

    assert old.read_text(encoding="utf-8") == "ancienne sauvegarde"
    assert pdf.read_text(encoding="utf-8") == "<html>"


def test_two_migrations_in_the_same_second_get_distinct_backups(v1, tmp_path, monkeypatch):
    class FrozenDatetime(migration.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 18, 10, 0, 0)

    monkeypatch.setattr(migration, "datetime", FrozenDatetime)
    other = tmp_path / "other"
    shutil.copytree(FIXTURE, other)
    (other / "backups" / "migration-v1-20261218-100000").mkdir(parents=True)

    report = migration.migrate_if_needed(other, "fr")

    assert report.earlier_backup.name == "migration-v1-20261218-100000-2"


def test_files_the_migration_does_not_own_stay_in_place(v1):
    (v1 / "data" / "notes.txt").write_text("mes notes", encoding="utf-8")

    report = migration.migrate_if_needed(v1, "fr")

    assert (v1 / "data" / "notes.txt").read_text(encoding="utf-8") == "mes notes"
    assert (report.earlier_backup / "data" / "notes.txt").read_text(encoding="utf-8") == "mes notes"
    assert not (v1 / "data" / "profil.yaml").exists()


def test_a_file_that_cannot_be_removed_is_reported_not_fatal(v1, monkeypatch):
    real_unlink = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name == "projets.yaml":
            raise PermissionError("verrouillé")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)

    report = migration.migrate_if_needed(v1, "fr")

    assert any("projets.yaml" in note and "verrouillé" in note for note in report.notes)
    model.load_model(v1)


# -------------------------------------------------------------------------- ensure_workspace


def test_ensure_workspace_migrates_a_v1_root_and_keeps_the_report(v1):
    workspace_module.last_migration = None

    ensure_workspace(v1, library_code="fr")

    report = workspace_module.last_migration
    assert report is not None and report.backup.parent == v1 / "backups"
    assert v2_bytes(v1) == {
        path.relative_to(DEMO).as_posix(): path.read_bytes()
        for path in sorted(DEMO.rglob("*"))
        if path.is_file() and path.relative_to(DEMO).parts[0] != "styles"
    }
    assert not (v1 / "data").exists()


def test_a_failed_migration_seeds_nothing_on_top_of_the_v1_files(v1):
    (v1 / "versions" / "web.yaml").write_text("missions: [fantome]\n", encoding="utf-8")
    before = snapshot(v1, skip=())

    with pytest.raises(migration.MigrationError):
        ensure_workspace(v1, library_code="fr")

    assert snapshot(v1, skip=("backups", "output")) == {k: v for k, v in before.items()}


def test_a_fresh_root_gets_the_v2_starter_and_a_deleted_cv_does_not_come_back(tmp_path):
    root = ensure_workspace(tmp_path / "SeaV", DEMO)
    assert model.cv_ids(root) == ["generaliste", "backend", "logiciel", "web"]
    assert (root / "styles" / "theme.css").is_file() and not (root / "data").exists()

    (root / "cvs" / "web.yaml").unlink()
    ensure_workspace(root)

    assert model.cv_ids(root) == ["generaliste", "backend", "logiciel"]


def test_the_theme_is_restored_if_missing_but_the_profile_is_never_replaced(tmp_path):
    root = ensure_workspace(tmp_path / "SeaV", DEMO)
    (root / "styles" / "theme.css").unlink()
    edited = root / "profil.yaml"
    edited.write_text(edited.read_text(encoding="utf-8").replace("Prénom NOM", "Alex MARTIN"), encoding="utf-8")

    ensure_workspace(root)

    assert (root / "styles" / "theme.css").is_file()
    assert model.load_profile(root)["nom"] == "Alex MARTIN"


# ---------------------------------------------------------------------- review of the first build


def test_keys_of_a_language_item_that_v1_did_not_know_are_kept(tmp_path):
    docs = base_docs()
    docs["profil"]["langues"][0]["certificat"] = "DELF"
    docs["profil"]["langues"][1]["certificat"] = "TOEIC 900"

    _, _, profile, _ = migrated(tmp_path, docs)

    assert [item.get("certificat") for item in profile["langues"]][:2] == ["DELF", "TOEIC 900"]


def test_an_unquoted_yaml_date_is_kept_as_the_text_v1_printed(tmp_path):
    docs = base_docs()
    root = tmp_path / "ws"
    write_v1(root, docs)
    path = root / "data" / "experiences.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("periode:", "periode: 2025-09-01 #", 1), encoding="utf-8")

    migration.migrate_if_needed(root, "fr")

    assert model.load_model(root)[0]["experiences"][0]["periode"] == "2025-09-01"


def test_v1_keys_that_v2_gives_a_meaning_are_renamed_not_overwritten(tmp_path):
    docs = base_docs()
    docs["experiences"]["principale"]["affichage"] = "VALEUR-PRINCIPALE"
    docs["experiences"]["stages"][0]["affichage"] = "VALEUR-STAGE"
    docs["profil"]["liens"][0]["masquer_graphique"] = True
    docs["projets"]["quiz"]["masquer_graphique"] = True

    _, _, profile, _ = migrated(tmp_path, docs)

    assert (profile["experiences"][0]["affichage"], profile["experiences"][0]["affichage_v1"]) == (
        "missions",
        "VALEUR-PRINCIPALE",
    )
    assert (profile["experiences"][1]["affichage"], profile["experiences"][1]["affichage_v1"]) == (
        "description",
        "VALEUR-STAGE",
    )
    assert profile["liens"][0]["masquer_graphique"] is False and profile["liens"][0]["masquer_graphique_v1"] is True
    assert profile["projets"]["quiz"]["masquer_graphique"] is False


def test_the_report_follows_the_cv_ids_when_two_names_give_the_same_slug(tmp_path):
    docs = base_docs()
    docs["versions"]["my cv"] = copy.deepcopy(docs["versions"]["web"])
    docs["versions"]["my-cv"] = copy.deepcopy(docs["versions"]["web"])
    root = tmp_path / "ws"
    write_v1(root, docs)

    report = migration.migrate_if_needed(root, "fr")

    assert report.moved["cvs/my-cv.yaml"] == ["versions/my cv.yaml"]
    assert report.moved["cvs/my-cv-2.yaml"] == ["versions/my-cv.yaml"]
    assert set(report.moved) - {"profil.yaml", "bibliotheques/fr.yaml"} == {
        f"cvs/{cv_id}.yaml" for cv_id in model.load_model(root)[1]
    }


def test_version_names_that_make_a_bad_cv_id_are_made_valid(tmp_path):
    docs = base_docs()
    docs["versions"]["con"] = copy.deepcopy(docs["versions"]["web"])
    docs["versions"]["x" * 100] = copy.deepcopy(docs["versions"]["web"])

    _, _, _, cvs = migrated(tmp_path, docs)

    assert "con-cv" in cvs and "con" not in cvs
    assert all(model.valid_cv_id(cv_id) for cv_id in cvs)


def test_what_the_window_shows_includes_the_remarks(tmp_path):
    docs = base_docs()
    docs["profil"]["a_confirmer"] += ["Confirmer le niveau d’anglais"]

    _, report, _, _ = migrated(tmp_path, docs)

    assert (
        report.message.startswith("Vos données ont été mises à jour")
        and "Confirmer le niveau d’anglais" in report.message
    )


def test_a_syntax_error_is_explained_in_french_with_its_position(v1):
    (v1 / "data" / "profil.yaml").write_text("nom: [pas fermé\n", encoding="utf-8")

    with pytest.raises(migration.MigrationError) as error:
        migration.migrate_if_needed(v1, "fr")

    text = str(error.value)
    assert "data/profil.yaml est illisible" in text and "ligne" in text and "colonne" in text
    assert "<byte string>" not in text and "expected" not in text


def test_the_errors_of_the_conversion_explain_the_file_names_of_the_new_format(tmp_path):
    docs = base_docs()
    docs["versions"]["web"]["template"] = "x.html"
    root = tmp_path / "ws"
    write_v1(root, docs)

    with pytest.raises(migration.MigrationError, match=r"cvs/<nom>\.yaml est versions/<nom>\.yaml"):
        migration.migrate_if_needed(root, "fr")


def test_v1_files_without_data_profil_are_refused_not_seeded_over(v1):
    (v1 / "data" / "profil.yaml").unlink()
    before = snapshot(v1, skip=())

    with pytest.raises(migration.MigrationError, match="data/profil.yaml"):
        ensure_workspace(v1, library_code="fr")

    assert snapshot(v1, skip=("backups", "output")) == before


def _junction(link: Path, target: Path) -> None:
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, check=False)
    if result.returncode:
        pytest.skip("jonction impossible ici")


@pytest.mark.skipif(sys.platform != "win32", reason="les jonctions sont propres à Windows")
def test_a_data_folder_that_is_a_junction_is_refused_before_anything_leaves_the_workspace(v1, tmp_path):
    outside = tmp_path / "ailleurs"
    shutil.move(str(v1 / "data"), outside)
    _junction(v1 / "data", outside)
    before = {path.name: path.read_bytes() for path in outside.iterdir()}

    with pytest.raises(migration.MigrationError, match="raccourci"):
        migration.migrate_if_needed(v1, "fr")

    assert {path.name: path.read_bytes() for path in outside.iterdir()} == before
    assert not (v1 / "backups").exists() and not (v1 / "profil.yaml").exists()


# ------------------------------------------------------------------------- E3: skill chips with ids


def test_skill_chips_get_deterministic_ids_counted_over_the_whole_profile(v1):
    migration.migrate_if_needed(v1, "fr")

    profile = model.load_profile(v1)

    chips = [chip for group in profile["competences"].values() for chip in group["elements"]]
    assert [chip["id"] for chip in chips] == [f"ele-{n}" for n in range(1, len(chips) + 1)]
    first = next(iter(profile["competences"].values()))
    assert first["elements"][0] == {"id": "ele-1", "texte": "Python"}
    assert list(first) == ["titre", "elements"]


def test_chip_ids_do_not_depend_on_the_run(tmp_path):
    docs = base_docs()
    docs["competences"]["#2"]["elements"] = ["HTML", 7, None, "CSS"]  # a v1 chip is text whatever the YAML held

    first = migration.convert_v1(docs)[0]
    second = migration.convert_v1(copy.deepcopy(docs))[0]

    assert first == second
    assert [chip["texte"] for chip in first["competences"]["#2"]["elements"]] == ["HTML", "7", "CSS"]
    assert model.check(first, {}) == []
