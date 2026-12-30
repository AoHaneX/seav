"""E3: the operations on libraries and the library file (pure, no Qt), on fictional data (the demo workspace)."""

from __future__ import annotations

import copy
import json
from datetime import datetime

import pytest

from seav import (
    backups,
    cv_manager,
    data_package,
    document,
    libraries,
    model,
    profile_markdown,
    recovery,
)

NOW = datetime(2026, 12, 19, 10, 0, 0)


@pytest.fixture
def ws(workspace):
    return model.load_workspace(workspace)


@pytest.fixture
def three(ws):
    """fr (default, 4 CVs), en (a copy, one CV), de (empty, archived)."""
    result = libraries.duplicate(ws, "fr", "en", "English")
    profile = model.compose(result.common, result.libraries["en"])
    cv = cv_manager.blank_cv(profile, "english-cv", "English CV", order=9, langue="en")
    cv_manager.select_everything(profile, cv)  # a new CV is empty: this one shows the whole library
    result.cvs["english-cv"] = model.normalise_cv(cv)
    result = libraries.create_empty(result, "de", "Deutsch")
    return libraries.archive(result, "de")


def dumped(ws, code):
    return model.dumps(ws.libraries[code])


# ----------------------------------------------------------------------------------------------- listing


def test_entries_list_the_registry_with_their_cvs(three):
    by_code = {item.code: item for item in libraries.entries(three)}

    assert list(by_code) == ["fr", "en", "de"]
    assert by_code["fr"].default and not by_code["fr"].archived and len(by_code["fr"].cv_ids) == 4
    assert by_code["en"].cv_ids == ("english-cv",) and by_code["en"].title == "English (en)"
    assert by_code["de"].archived and by_code["de"].cv_ids == ()


def test_an_archived_library_is_not_offered_but_keeps_its_file_and_cvs(three):
    assert [item.code for item in libraries.active(three)] == ["fr", "en"]
    again = libraries.archive(three, "en")
    assert "en" in again.libraries and "english-cv" in again.cvs and [i.code for i in libraries.active(again)] == ["fr"]
    assert libraries.entry(again, "en").archived
    restored = libraries.restore(again, "en")
    assert [item.code for item in libraries.active(restored)] == ["fr", "en"]
    assert model.validate_workspace(again) is None  # the CV of an archived library is still a valid model


def test_the_default_library_cannot_be_archived(three):
    with pytest.raises(libraries.LibraryError, match="par défaut"):
        libraries.archive(three, "fr")


def test_set_default_moves_the_mark_and_refuses_an_archived_library(three):
    changed = libraries.set_default(three, "en")
    assert [item.code for item in libraries.entries(changed) if item.default] == ["en"]
    assert model.default_library(changed.common) == "en"
    with pytest.raises(libraries.LibraryError, match="archivée"):
        libraries.set_default(three, "de")


def test_rename_changes_the_label_only_and_checks_the_name(three):
    renamed = libraries.rename(three, "en", "Anglais")
    assert libraries.entry(renamed, "en").label == "Anglais" and dumped(renamed, "en") == dumped(three, "en")
    for bad, why in (
        ("", "Donnez un nom"),
        ("x" * 60, "trop long"),
        ("Français", "déjà ce nom"),
        ("a\u202eb", "caractère"),
    ):
        with pytest.raises(libraries.LibraryError, match=why):
            libraries.rename(three, "en", bad)
    assert libraries.rename(three, "en", "English") is not None  # its own name is fine


# --------------------------------------------------------------------------------------------- creating


def test_create_empty_adds_an_empty_library_and_changes_nothing_else(ws):
    new = libraries.create_empty(ws, "it", "Italiano")

    assert [item.code for item in libraries.entries(new)] == ["fr", "it"]
    assert new.libraries["it"] == model.normalise_library({}, "it")
    assert (
        dumped(new, "fr") == dumped(ws, "fr")
        and new.cvs == ws.cvs
        and model.dumps(ws.common) != model.dumps(new.common)
    )
    assert model.validate_workspace(new) is None


@pytest.mark.parametrize("code", ["fr", "FR", "../x", "con", "a b", "", "x" * 30, "fr/en"])
def test_a_bad_or_taken_code_is_refused(ws, code):
    with pytest.raises(libraries.LibraryError):
        libraries.create_empty(ws, code, "Autre")


def test_duplicate_copies_the_content_under_a_new_code_and_leaves_ref_alone(ws):
    source = copy.deepcopy(ws)
    first = source.libraries["fr"]["experiences"][0]
    first["ref"] = "exp-ref-1"
    new = libraries.duplicate(source, "fr", "en", "English")

    copied = new.libraries["en"]
    assert copied["code"] == "en" and copied["experiences"][0]["ref"] == "exp-ref-1"
    assert [i["id"] for i in copied["experiences"]] == [i["id"] for i in source.libraries["fr"]["experiences"]]
    copied["experiences"][0]["poste"] = "Changed"  # independent copies
    assert new.libraries["fr"]["experiences"][0]["poste"] != "Changed"
    other = libraries.duplicate(ws, "fr", "de", "Deutsch")
    assert "ref" not in other.libraries["de"]["experiences"][0]  # never created
    assert model.validate_workspace(new) is None


def test_the_operations_never_change_their_argument(three):
    before = copy.deepcopy(three)
    libraries.create_empty(three, "es", "Español")
    libraries.rename(three, "en", "EN")
    libraries.set_default(three, "en")
    libraries.archive(three, "en")
    libraries.restore(three, "de")
    libraries.duplicate(three, "en", "it", "Italiano")
    assert (three.common, three.libraries, three.cvs) == (before.common, before.libraries, before.cvs)


# --------------------------------------------------------------------------------------------- deleting


def test_a_library_used_by_a_cv_cannot_be_deleted_and_the_cvs_are_named(three):
    problem = libraries.delete_problem(three, "en")
    assert problem and "English CV" in problem and "archivez" in problem
    with pytest.raises(libraries.LibraryError, match="English CV"):
        libraries.delete(three, "en")


def test_the_default_and_the_last_library_are_never_deleted(ws, three):
    with pytest.raises(libraries.LibraryError, match="par défaut"):
        libraries.delete(three, "fr")
    with pytest.raises(libraries.LibraryError, match="par défaut"):
        libraries.delete(ws, "fr")  # the only library is also the default one
    hand_made = copy.deepcopy(ws)
    hand_made.common["bibliotheques"][0]["defaut"] = False  # (a state the model refuses, the rule still holds)
    assert "seule bibliothèque" in str(libraries.delete_problem(hand_made, "fr"))


def test_an_unused_library_is_deleted_and_its_file_is_reported_as_removed(three, ws):
    gone = libraries.delete(three, "de")
    assert "de" not in gone.libraries and [i.code for i in libraries.entries(gone)] == ["fr", "en"]
    assert libraries.removed_codes(three, gone) == ["de"]
    assert dumped(gone, "fr") == dumped(three, "fr") and gone.cvs == three.cvs


def test_deleting_is_possible_once_the_cvs_are_gone(three):
    without = copy.deepcopy(three)
    del without.cvs["english-cv"]
    assert libraries.delete_problem(without, "en") is None
    assert "en" not in libraries.delete(without, "en").libraries


# ------------------------------------------------------------------- isolation and scoped propagation


def test_editing_one_library_never_changes_the_bytes_of_another(three):
    fr_before, de_before = dumped(three, "fr"), dumped(three, "de")
    edited = copy.deepcopy(three)
    edited.libraries["en"]["experiences"] = []
    edited.libraries["en"]["localisation"] = "Paris"
    after = libraries.rename(libraries.set_default(edited, "en"), "fr", "Français 2")
    assert dumped(after, "fr") == fr_before and dumped(after, "de") == de_before


def test_a_change_of_a_library_only_propagates_to_the_cvs_of_that_language(three):
    english = model.compose(three.common, three.libraries["en"])
    emptied = copy.deepcopy(english)
    emptied["experiences"] = []
    followed = model.propagate(emptied, three.cvs, english, "en")

    assert followed["english-cv"]["experiences"] == []
    for cv_id, cv in three.cvs.items():
        if cv["langue"] == "fr":
            assert followed[cv_id] == cv  # the French CVs are returned as they were
    english_before = three.cvs["english-cv"]["experiences"]
    assert english_before  # the test is not vacuous


# ------------------------------------------------------------------------------------------ the file


def make_file(ws, code="en", body=None, header=None, drop=()):
    """The text of a library file, with a body and header the test chose (the hash follows the body)."""
    library = copy.deepcopy(ws.libraries[code])
    if body:
        body(library)
    document_ = {
        "format_bibliotheque": 1,
        "code": code,
        "libelle": "English",
        "version_application": "0.0.0",
        "date": "2026-12-19T10:00:00",
        "empreinte": libraries.content_hash(model.normalise_library(library, code)),
        "bibliotheque": library,
    }
    document_.update(header or {})
    for key in drop:
        document_.pop(key, None)
    return model.dumps(document_).encode("utf-8")


def test_the_file_has_a_small_header_and_a_stable_name(three):
    text = libraries.file_text(three, "en", "9.9.9", NOW)
    data = json.loads(json.dumps(__import__("yaml").safe_load(text)))

    assert libraries.file_name("en") == "bibliotheque-en.yaml"
    assert list(data)[:6] == ["format_bibliotheque", "code", "libelle", "version_application", "date", "empreinte"]
    assert data["format_bibliotheque"] == 1 and data["code"] == "en" and data["libelle"] == "English"
    assert data["version_application"] == "9.9.9" and data["date"] == "2026-12-19T10:00:00"
    assert data["empreinte"] == libraries.content_hash(three.libraries["en"]) and len(data["empreinte"]) == 64


def test_export_never_overwrites_an_existing_file(three, tmp_path):
    first = libraries.export_file(three, "en", tmp_path / "out", "1.0")
    first_bytes = first.read_bytes()
    second = libraries.export_file(three, "en", tmp_path / "out", "1.0")
    third = libraries.export_file(three, "en", tmp_path / "out", "1.0")

    assert first.name == "bibliotheque-en.yaml" and second.name == "bibliotheque-en (2).yaml"
    assert third.name == "bibliotheque-en (3).yaml" and first.read_bytes() == first_bytes


def test_a_library_survives_export_and_import_byte_for_byte(three, tmp_path):
    path = libraries.export_file(three, "en", tmp_path, "1.0")
    loaded = libraries.read_file(path)
    assert (loaded.code, loaded.label) == ("en", "English")
    assert model.dumps(loaded.library) == dumped(three, "en")

    imported = libraries.import_as_new(three, loaded, "en-gb", "English (UK)")
    assert model.dumps({**imported.libraries["en-gb"], "code": "en"}) == dumped(three, "en")
    # and out again: the same content under another code has the same hash
    again = libraries.read_file(libraries.export_file(imported, "en-gb", tmp_path, "1.0"))
    assert libraries.content_hash(again.library) == libraries.content_hash(loaded.library)
    assert model.validate_workspace(imported) is None


def test_importing_as_new_never_touches_the_existing_libraries(three):
    loaded = libraries.parse_file(make_file(three))
    new = libraries.import_as_new(three, loaded, "en-us", "English (US)")
    assert dumped(new, "fr") == dumped(three, "fr") and dumped(new, "en") == dumped(three, "en")
    assert new.cvs == three.cvs and "en-us" in new.libraries
    with pytest.raises(libraries.LibraryError, match="déjà"):
        libraries.import_as_new(three, loaded, "en", "Other")


def test_replacing_a_library_follows_the_cvs_and_lists_what_changes(three):
    smaller = libraries.parse_file(make_file(three, body=lambda lib: lib.update(experiences=lib["experiences"][:1])))
    lines = libraries.replacement_lines(three.libraries["en"], smaller.library)
    new = libraries.import_replace(three, smaller, "en")

    assert any(line.startswith("Expériences :") and "→ 1" in line for line in lines)
    assert len(new.libraries["en"]["experiences"]) == 1
    assert [e["id"] for e in new.cvs["english-cv"]["experiences"]] == [new.libraries["en"]["experiences"][0]["id"]]
    assert dumped(new, "fr") == dumped(three, "fr")
    assert libraries.entry(new, "en").label == "English" and [i.code for i in libraries.entries(new)] == [
        "fr",
        "en",
        "de",
    ]
    assert model.validate_workspace(new) is None


def test_a_valid_file_with_an_unknown_target_cannot_replace_a_missing_library(three):
    loaded = libraries.parse_file(make_file(three))
    with pytest.raises(libraries.LibraryError, match="n’existe pas"):
        libraries.import_replace(three, loaded, "zz")


@pytest.mark.parametrize(
    ("why", "data"),
    [
        ("trop gros", b"x" * (libraries.MAX_FILE_BYTES + 1)),
        ("UTF-8", b"\xff\xfe\x00bad"),
        ("YAML valide", b"a: [1, 2\nb: {"),
        ("en-tête", b"hello: world\n"),
        ("en-tête", b"- 1\n- 2\n"),
        ("ancres", b"format_bibliotheque: 1\nx: &a [1]\ny: *a\n"),
    ],
)
def test_garbage_is_refused_with_a_french_message(why, data):
    with pytest.raises(libraries.LibraryError, match=why):
        libraries.parse_file(data)


def test_hostile_headers_are_refused(three):
    cases = {
        "plus récente": dict(header={"format_bibliotheque": 2}),
        "pas valide": dict(header={"format_bibliotheque": "1"}),
        "inconnue": dict(header={"extra": 1}),
        "manque": dict(drop=("date",)),
        "code de langue": dict(header={"code": "../x"}),
        "code de langue ": dict(header={"code": "CON"}),
        "nom de la bibliothèque": dict(header={"libelle": ""}),
        "abîmé": dict(header={"empreinte": "0" * 64}),
        "abîmé ": dict(header={"empreinte": "zz"}),
        "pas valide : ": dict(header={"version_application": 3}),
    }
    for why, kwargs in cases.items():
        with pytest.raises(libraries.LibraryError, match=why.strip(" :")):
            libraries.parse_file(make_file(three, **kwargs))


def test_a_modified_body_is_caught_by_the_hash(three):
    good = make_file(three).decode()
    tampered = good.replace("Remplacer les informations", "Remplacez les informations", 1)
    assert tampered != good
    with pytest.raises(libraries.LibraryError, match="empreinte"):
        libraries.parse_file(tampered.encode())


def test_hostile_content_is_refused_even_with_a_matching_hash(three):
    def duplicate_id(lib):
        lib["experiences"].append(copy.deepcopy(lib["experiences"][0]))

    def bad_url(lib):
        lib["projets"][next(iter(lib["projets"]))]["url"] = "javascript:alert(1)"

    def control(lib):
        lib["methode"] = "texte\x07caché"

    def bidi(lib):
        lib["localisation"] = "Paris\u202e"

    def common_key(lib):
        lib["nom"] = "Intrus"

    def huge(lib):
        lib["methode"] = "x" * (libraries.MAX_TEXT + 1)

    def deep(lib):
        node = lib["extra"] = {}
        for _ in range(libraries.MAX_DEPTH + 2):
            node["n"] = {}
            node = node["n"]

    def many(lib):
        lib["extra"] = list(range(libraries.MAX_NODES + 5))

    def wrong_type(lib):
        lib["experiences"] = "pas une liste"

    def foreign_code(lib):
        lib["code"] = "de"

    for name, mutate in {
        "duplicate id": duplicate_id,
        "bad url": bad_url,
        "control": control,
        "bidi": bidi,
        "common key": common_key,
        "huge": huge,
        "deep": deep,
        "many": many,
        "wrong type": wrong_type,
        "foreign code": foreign_code,
    }.items():
        with pytest.raises(libraries.LibraryError):
            libraries.parse_file(make_file(three, body=mutate))
        assert name


def test_a_library_file_never_reads_outside_its_size_limit(three, tmp_path):
    path = tmp_path / "big.yaml"
    path.write_bytes(b"x" * (libraries.MAX_FILE_BYTES + 10))
    with pytest.raises(libraries.LibraryError, match="trop gros"):
        libraries.read_file(path)
    with pytest.raises(libraries.LibraryError, match="Impossible de lire"):
        libraries.read_file(tmp_path / "absent.yaml")


# --------------------------------------------------------------------------- files: save, backup, draft


def saved_everything(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_save_all_writes_a_new_library_and_leaves_the_other_files_identical(workspace, three):
    saved = model.load_workspace(workspace)
    before = {k: v for k, v in saved_everything(workspace).items() if not k.startswith("backups")}
    backup, result = document.save_all(workspace, three, saved, (workspace / "styles/theme.css").read_text("utf-8"))

    after = {k: v for k, v in saved_everything(workspace).items() if not k.startswith("backups")}
    assert after["bibliotheques/fr.yaml"] == before["bibliotheques/fr.yaml"]
    assert {"bibliotheques/en.yaml", "bibliotheques/de.yaml", "cvs/english-cv.yaml"} <= set(after) - set(before)
    assert all(after[name] == data for name, data in before.items() if name not in ("profil.yaml",))
    assert model.load_workspace(workspace).common["bibliotheques"] == result.common["bibliotheques"]
    assert (backup / "profil.yaml").exists()


def test_save_all_copies_a_deleted_library_into_the_backup_then_removes_it(workspace, three):
    theme = (workspace / "styles/theme.css").read_text("utf-8")
    _, saved = document.save_all(workspace, three, model.load_workspace(workspace), theme)
    gone = libraries.delete(three, "de")

    backup, _ = document.save_all(workspace, gone, saved, theme)

    assert not (workspace / "bibliotheques" / "de.yaml").exists() and (workspace / "bibliotheques" / "en.yaml").exists()
    assert (backup / "bibliotheques" / "de.yaml").read_bytes() == model.dumps(three.libraries["de"]).encode()


def test_save_all_is_all_or_nothing(workspace, three, monkeypatch):
    saved = model.load_workspace(workspace)
    before = saved_everything(workspace)
    broken = copy.deepcopy(three)
    broken.libraries["en"]["projets"][next(iter(broken.libraries["en"]["projets"]))]["url"] = "javascript:x"
    with pytest.raises(model.ModelError):
        document.save_all(workspace, broken, saved, "x")
    assert saved_everything(workspace) == before  # nothing written, no backup clutter

    real = model.os.replace
    calls = []

    def failing(source, target):
        calls.append(target)
        if len(calls) == 3:
            raise OSError("disque plein")
        return real(source, target)

    monkeypatch.setattr(model.os, "replace", failing)
    with pytest.raises(OSError):
        document.save_all(workspace, three, saved, (workspace / "styles/theme.css").read_text("utf-8"))
    monkeypatch.undo()
    after = {k: v for k, v in saved_everything(workspace).items() if not k.startswith("backups")}
    assert after == {k: v for k, v in before.items() if not k.startswith("backups")}


def test_the_draft_carries_every_library_and_every_cv(workspace, three):
    assert recovery.write_workspace_draft(workspace, three, "body{}", {}, {}, "en")
    draft = recovery.read_draft(workspace)

    assert draft.code == "en" and draft.workspace is not None
    assert set(draft.workspace.libraries) == {"fr", "en", "de"} and set(draft.workspace.cvs) == set(three.cvs)
    assert [e["archivee"] for e in model.registry(draft.workspace.common)] == [False, False, True]
    assert set(draft.cvs) == {"english-cv"}
    assert dumped(draft.workspace, "en") == dumped(three, "en")


def test_the_data_package_carries_every_library(workspace, three, tmp_path):
    document.save_all(workspace, three, model.load_workspace(workspace), "body{}")
    package = data_package.export_all(workspace, tmp_path / "out", "1.0")
    info = data_package.inspect_package(package, workspace)
    try:
        assert len(info.library_names) == 3 and (info.staging / "bibliotheques" / "de.yaml").exists()
        assert (info.staging / "bibliotheques" / "en.yaml").read_bytes() == dumped(three, "en").encode()
    finally:
        info.cleanup()


def test_the_backup_before_a_library_import_has_its_own_kind(workspace):
    made = data_package.backup_current(workspace, "avant-import-de-bibliotheque")
    listed = next(entry for entry in backups.list_backups(workspace) if entry.path == made)
    assert listed.kind == "avant import de bibliothèque" and listed.restorable


# ------------------------------------------------------------------------------ the translation template


def test_a_translation_template_names_its_target_and_is_read_back(ws):
    source = model.compose(ws.common, ws.libraries["fr"])
    text = profile_markdown.translation_template(source, ("en", "English"), ("fr", "Français"))

    assert "Langue cible : English (en). Langue source : Français (fr)." in text
    assert "N’invente rien" in text and "ne change ni les titres" in text
    parsed = profile_markdown.parse(text)
    assert (parsed.declared_target, parsed.declared_source) == ("en", "fr")
    assert parsed.importable and not parsed.report.errors  # the instructions are not taken for content
    plain = profile_markdown.parse(profile_markdown.template(source))
    assert parsed.draft == plain.draft  # same content as the ordinary template of that library
    assert plain.declared_target == ""


@pytest.mark.parametrize(
    "mark",
    [
        "<!-- seav:traduction version=2 cible=en source=fr -->",
        "<!-- seav:traduction version=1 cible=../x source=fr -->",
        "<!-- seav:traduction cible=en -->",
    ],
)
def test_a_damaged_header_is_ignored_with_a_warning(mark):
    parsed = profile_markdown.parse(f"{mark}\n## Langues\n- Anglais : B2\n")
    assert parsed.declared_target == "" and any("en-tête de traduction" in str(n) for n in parsed.report.warnings)
    assert parsed.importable


def test_two_headers_that_disagree_are_ignored():
    text = (
        "<!-- seav:traduction version=1 cible=en source=fr -->\n"
        "<!-- seav:traduction version=1 cible=de source=fr -->\n## Langues\n- Anglais : B2\n"
    )
    parsed = profile_markdown.parse(text)
    assert parsed.declared_target == "" and parsed.report.warnings
