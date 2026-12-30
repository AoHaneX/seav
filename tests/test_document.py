"""Pure document logic of the editor: opening, the model as edited, validation, backup and atomic save."""

from __future__ import annotations

import copy
import os
import re
from unittest import mock

import pytest

from seav import cv_manager, document, engine, model

CV_IDS = ["generaliste", "backend", "logiciel", "web"]


def load(root):
    """What the window holds: the profile (as the profile editor returns it), the CVs, the base and the theme."""
    base = document.load_base(root)
    return (
        copy.deepcopy(base["profile"]),
        copy.deepcopy(base["cvs"]),
        base,
        (root / "styles" / "theme.css").read_text(encoding="utf-8"),
    )


def save(root, profile, cvs, base, theme):
    """The window's save: the CVs follow the profile (as it was at the last save), then the state is saved."""
    profile, cvs = document.assemble(profile, cvs, base["profile"])
    return document.save_state(root, profile, cvs, base, theme)


def snapshot(root):
    return {path: path.read_bytes() for path in root.rglob("*") if path.is_file() and "backups" not in path.parts}


def test_load_base_gives_the_validated_model_with_the_cvs_in_the_order_of_the_list(workspace):
    base = document.load_base(workspace)
    assert list(base["cvs"]) == CV_IDS and base["profile"]["format_version"] == 3


def test_save_backs_up_the_old_files_then_writes_the_new_ones(workspace):
    profile, cvs, base, theme = load(workspace)
    before = snapshot(workspace)
    profile["nom"] = "Alex MARTIN"
    cvs["web"]["titre"] = "Développeur web"
    new_theme = theme.replace("--text-scale-visuel: 1.10", "--text-scale-visuel: 1.05")

    backup, saved = save(workspace, profile, cvs, base, new_theme)

    assert backup.parent == workspace / "backups"
    assert model.load_profile(workspace)["nom"] == "Alex MARTIN"
    assert model.load_cv(workspace, "web")["titre"] == "Développeur web"
    assert saved["profile"]["nom"] == "Alex MARTIN"
    assert "--text-scale-visuel: 1.05" in (workspace / "styles" / "theme.css").read_text(encoding="utf-8")

    relatives = [
        "profil.yaml",
        "bibliotheques/fr.yaml",
        *(f"cvs/{name}.yaml" for name in base["cvs"]),
        "styles/theme.css",
    ]
    assert sorted(path.relative_to(backup).as_posix() for path in backup.rglob("*") if path.is_file()) == sorted(
        relatives
    )
    for relative in relatives:
        assert (backup / relative).read_bytes() == before[workspace / relative]
    assert not list(workspace.rglob("*.tmp"))
    assert engine.render_profile("web", layout="ats").read_text(encoding="utf-8").count("Alex MARTIN") >= 1


def test_each_save_creates_its_own_backup_folder(workspace):
    profile, cvs, base, theme = load(workspace)

    first, base = save(workspace, profile, copy.deepcopy(cvs), base, theme)
    second = save(workspace, profile, copy.deepcopy(cvs), base, theme)[0]

    assert first != second
    assert sorted(path.name for path in (workspace / "backups").iterdir()) == sorted([first.name, second.name])


def test_files_are_replaced_atomically_through_a_temporary_file(workspace):
    profile, cvs, base, theme = load(workspace)
    profile["nom"] = "Alex MARTIN"
    cvs["web"]["titre"] = "Développeur web"
    replaced = []
    real_replace = os.replace

    def spy(source, destination):
        replaced.append((str(source), str(destination)))
        real_replace(source, destination)

    with mock.patch.object(model.os, "replace", side_effect=spy):  # the same function object as model.os.replace
        save(workspace, profile, cvs, base, theme + "\n/* retouche */\n")

    assert sorted(os.path.basename(destination) for _, destination in replaced) == [
        "profil.yaml",
        "theme.css",
        "web.yaml",
    ]
    assert all(source == destination + ".tmp" for source, destination in replaced)


def test_an_unknown_id_in_a_list_is_dropped_by_the_following_not_written(workspace):
    """The selections follow the profile (`model.propagate`): an id that no longer exists cannot be saved."""
    profile, cvs, base, theme = load(workspace)
    cvs["web"]["projets"] = [*cvs["web"]["projets"], "inconnu"]
    cvs["backend"]["competences"] = [*cvs["backend"]["competences"], "#99"]
    cvs["logiciel"]["experiences"][0]["missions"] = [*cvs["logiciel"]["experiences"][0]["missions"], "fantome"]
    cvs["web"]["formats"]["ats"]["projets"] = ["inconnu"]  # a format's own list is purged too

    save(workspace, profile, cvs, base, theme)

    assert "inconnu" not in model.load_cv(workspace, "web")["projets"]
    assert model.load_cv(workspace, "web")["formats"]["ats"]["projets"] == []
    assert "#99" not in model.load_cv(workspace, "backend")["competences"]
    assert "fantome" not in model.load_cv(workspace, "logiciel")["experiences"][0]["missions"]


def test_a_bad_template_is_rejected_by_the_model_and_nothing_is_written(workspace):
    profile, cvs, base, theme = load(workspace)
    cvs["generaliste"]["template"] = "../secret.html"
    before = snapshot(workspace)

    with pytest.raises(model.ModelError, match="template"):
        save(workspace, profile, cvs, base, theme)

    assert snapshot(workspace) == before


def test_a_page_limit_out_of_range_is_rejected_and_nothing_is_written(workspace):
    profile, cvs, base, theme = load(workspace)
    cvs["web"]["max_pages"] = 0
    before = snapshot(workspace)

    with pytest.raises(model.ModelError, match="nombre de pages maximum"):
        save(workspace, profile, cvs, base, theme)

    assert snapshot(workspace) == before


def test_invalid_section_orders_are_rejected(workspace):
    profile, cvs, base, theme = load(workspace)
    cvs["web"]["formats"]["ats"]["rubriques"] = ["profil", "profil", "langues"]

    with pytest.raises(model.ModelError, match="dupliquées"):
        save(workspace, profile, cvs, base, theme)

    cvs["web"]["formats"]["ats"]["rubriques"] = list(model.DEFAULT_ATS_SECTIONS)
    cvs["web"]["formats"]["graphique"]["rubriques"] = ["profil", "hobbies"]

    with pytest.raises(model.ModelError, match="inconnues"):
        save(workspace, profile, cvs, base, theme)


def test_invalid_languages_are_rejected(workspace):
    profile, cvs, base, theme = load(workspace)
    profile["langues"] = [{"id": "lan-9", "nom": "Espagnol", "niveau": ""}]
    before = snapshot(workspace)

    with pytest.raises(ValueError):
        save(workspace, profile, cvs, base, theme)

    assert snapshot(workspace) == before


def test_languages_are_trimmed_and_keep_their_ids(workspace):
    profile, cvs, base, theme = load(workspace)
    profile["langues"][1]["niveau"] = "  C1 "

    save(workspace, profile, cvs, base, theme)

    saved = model.load_profile(workspace)["langues"]
    assert [(row["id"], row["nom"], row["niveau"]) for row in saved] == [
        ("lan-1", "Français", "langue maternelle"),
        ("lan-2", "Anglais", "C1"),
        ("lan-3", "Espagnol", "A2"),
    ]


def test_skill_chips_are_saved_as_they_come_from_the_editor_and_a_chip_without_id_gets_one(workspace):
    profile, cvs, base, theme = load(workspace)
    profile["competences"]["#9"] = {
        "titre": "Nouveau",
        "elements": [{"id": "ele-aaaaaaaa", "texte": "Rust"}, {"id": "", "texte": "Go"}],
    }

    save(workspace, profile, cvs, base, theme)

    group = model.load_profile(workspace)["competences"]["#9"]
    assert [chip["texte"] for chip in group["elements"]] == ["Rust", "Go"]
    assert group["elements"][0]["id"] == "ele-aaaaaaaa" and re.fullmatch(r"ele-[0-9a-f]{8}", group["elements"][1]["id"])


def test_project_visibility_flags_are_saved_for_both_formats(workspace):
    profile, cvs, base, theme = load(workspace)
    profile["projets"]["quiz"]["masquer_graphique"] = True
    profile["liens"][1]["masquer_graphique"] = True

    save(workspace, profile, cvs, base, theme)

    saved = model.load_profile(workspace)
    assert saved["projets"]["quiz"]["masquer_graphique"] is True and saved["projets"]["quiz"]["masquer_ats"] is False
    assert saved["liens"][1]["masquer_graphique"] is True


def test_accents_survive_a_save_and_reload(workspace):
    profile, cvs, base, theme = load(workspace)
    profile["nom"] = "Zoé Ünal"

    save(workspace, profile, cvs, base, theme)

    text = (workspace / "profil.yaml").read_text(encoding="utf-8")
    assert "nom: Zoé Ünal\n" in text and "nom: Prénom NOM" not in text
    assert "\\u" not in text and "\\x" not in text


def test_an_unmodified_state_leaves_every_file_byte_identical_and_keeps_every_id(workspace):
    profile, cvs, base, theme = load(workspace)
    before = snapshot(workspace)

    backup, saved = save(workspace, profile, cvs, base, theme)

    assert snapshot(workspace) == before
    assert saved == base
    assert backup.is_dir() and (backup / "profil.yaml").read_bytes() == before[workspace / "profil.yaml"]
    assert document.assemble(profile, cvs, base["profile"]) == (base["profile"], base["cvs"])


def test_a_hand_edited_file_that_the_user_did_not_touch_keeps_its_own_bytes(workspace):
    path = workspace / "cvs" / "web.yaml"
    path.write_bytes(b"# mes notes\n" + path.read_bytes().replace(b"max_pages: 1", b"max_pages: '1'"))
    profile, cvs, base, theme = load(workspace)
    profile["nom"] = "Alex MARTIN"
    before = path.read_bytes()

    save(workspace, profile, cvs, base, theme)

    assert path.read_bytes() == before
    assert model.load_profile(workspace)["nom"] == "Alex MARTIN"


def test_assemble_never_modifies_its_arguments(workspace):
    profile, cvs, base, _ = load(workspace)
    profile["formations"].append(model.blank_item("formations", ""))
    cvs["web"]["projets"] = []
    before = copy.deepcopy((profile, cvs, base))

    document.assemble(profile, cvs, base["profile"])

    assert (profile, cvs, base) == before


def test_what_the_editor_does_not_own_is_kept_in_the_cv_file(workspace):
    profile = model.load_profile(workspace)
    cvs = {name: model.load_cv(workspace, name) for name in model.cv_ids(workspace)}
    cvs["web"]["ordre"] = 7
    cvs["web"]["nom"] = "Web & co"
    cvs["web"]["reglage"] = {"x": 1}
    cvs["web"]["experiences"][1]["note"] = "à garder"
    cvs["web"]["centres_interet"] = []  # an explicit (empty) list of the optional kinds
    model.save_model(workspace, profile, cvs)
    profile, cvs, base, theme = load(workspace)
    cvs["web"]["titre"] = "Titre"

    _, saved = save(workspace, profile, cvs, base, theme)

    web = saved["cvs"]["web"]
    assert (web["ordre"], web["nom"], web["reglage"]) == (7, "Web & co", {"x": 1})
    assert web["experiences"][1]["note"] == "à garder" and web["centres_interet"] == [] and web["titre"] == "Titre"
    assert list(saved["cvs"]) == CV_IDS
    assert model.load_model(workspace) == (saved["profile"], saved["cvs"])


def test_the_selections_of_every_cv_follow_what_the_profile_lost_but_gain_nothing(workspace):
    profile, cvs, base, theme = load(workspace)
    del profile["projets"]["bibliotheque"]
    del profile["competences"]["#2"]
    del profile["experiences"][0]["missions"]["tests"]
    profile["projets"]["beta"] = model.PROJECT_SPEC | {"nom": "Beta"}
    profile["experiences"][0]["missions"]["nouvelle"] = "Une mission de plus."
    profile["formations"].append(model.blank_item("formations", "for-9"))
    profile["langues"].append(model.blank_item("langues", "lan-9") | {"nom": "Allemand", "niveau": "A1"})
    profile["experiences"].append(model.blank_item("experiences", "exp-9") | {"missions": {"a": "Texte", "b": "Autre"}})

    _, saved = save(workspace, profile, cvs, base, theme)

    for cv_id, cv in saved["cvs"].items():
        assert "bibliotheque" not in cv["projets"] and "beta" not in cv["projets"], cv_id  # gone / new and hidden
        assert "#2" not in cv["competences"]
        assert "tests" not in cv["experiences"][0]["missions"] and "nouvelle" not in cv["experiences"][0]["missions"]
        assert "for-9" not in cv["formations"] and "lan-9" not in cv["langues"]  # ADR 0015: nothing new is added
        assert all(entry["id"] != "exp-9" for entry in cv["experiences"])
    assert saved["cvs"]["web"]["experiences"][0]["missions"] == ["scripts", "correction", "equipe"]
    assert document.load_base(workspace) == saved  # and the editor can open what was written


def test_a_cv_that_hides_a_formation_does_not_get_it_back_at_the_next_save(workspace):
    profile, cvs, base, theme = load(workspace)
    cvs["web"]["formations"] = ["for-1"]  # for-2 and for-3 are hidden on purpose
    cvs["web"]["formats"]["ats"]["langues"] = ["lan-1"]
    _, base = save(workspace, profile, cvs, base, theme)

    profile["nom"] = "Autre"  # any edit of the profile: the hidden ones are not "new"
    saved = save(workspace, profile, copy.deepcopy(base["cvs"]), base, theme)[1]["cvs"]["web"]

    assert saved["formations"] == ["for-1"] and saved["formats"]["ats"]["langues"] == ["lan-1"]


def test_a_cv_keeps_its_own_order_when_the_profile_is_reordered(workspace):
    profile, cvs, base, theme = load(workspace)
    for key in ("experiences", "formations", "langues"):
        profile[key].reverse()

    _, saved = save(workspace, profile, cvs, base, theme)

    for cv in saved["cvs"].values():
        assert [entry["id"] for entry in cv["experiences"]] == ["exp-1", "exp-2", "exp-3"]
        assert cv["formations"] == ["for-1", "for-2", "for-3"] and cv["langues"] == ["lan-1", "lan-2", "lan-3"]
    assert saved["cvs"]["web"]["experiences"][0]["missions"] == ["scripts", "correction", "tests", "equipe"]


def test_two_experiences_with_missions_are_saved_and_each_cv_chooses_its_own(workspace):
    profile, cvs, base, theme = load(workspace)
    profile["experiences"][1].update(affichage="missions", missions={"m1": "Aider", "m2": "Orienter"})
    cvs = model.propagate(profile, cvs, base["profile"])
    cvs["web"]["experiences"][1]["missions"] = ["m2"]

    _, saved = save(workspace, profile, cvs, base, theme)

    assert [entry["missions"] for entry in saved["cvs"]["web"]["experiences"]] == [
        ["scripts", "correction", "tests", "equipe"],
        ["m2"],
        [],
    ]
    assert saved["cvs"]["backend"]["experiences"][1]["missions"] == []  # new missions stay hidden elsewhere
    assert "Orienter" in engine.render_profile("web", layout="ats").read_text(encoding="utf-8")


def test_missions_hidden_in_a_cv_stay_hidden_after_a_trip_through_the_free_description(workspace):
    profile, cvs, base, theme = load(workspace)
    kept = cvs["web"]["experiences"][0]["missions"][:2]
    cvs["web"]["experiences"][0]["missions"] = list(kept)  # the others are hidden in this CV, not saved yet
    profile["experiences"][0]["affichage"] = "description"
    cvs = model.propagate(profile, cvs, base["profile"])
    profile["experiences"][0]["affichage"] = "missions"
    cvs = model.propagate(profile, cvs, copy.deepcopy(profile))

    assert cvs["web"]["experiences"][0]["missions"] == kept


# ----------------------------------------------------------------- opening, refusing, failing


def test_a_workspace_without_cv_is_refused(workspace):
    for path in (workspace / "cvs").glob("*.yaml"):
        path.unlink()

    with pytest.raises(model.ModelError, match="au moins un CV"):
        document.load_base(workspace)


def test_a_save_without_any_cv_is_refused_and_writes_nothing(workspace):
    profile, cvs, base, theme = load(workspace)
    before = snapshot(workspace)

    with pytest.raises(model.ModelError, match="au moins un CV"):
        document.save_state(workspace, profile, {}, base, theme)

    assert snapshot(workspace) == before and not list((workspace / "backups").iterdir())


def test_a_cv_with_hidden_items_and_its_own_ats_lists_opens_without_loss(workspace):
    cv = model.load_cv(workspace, "web")
    cv["formations"] = []
    cv["formats"]["ats"]["formations"] = ["for-1"]
    cv["formats"]["ats"]["experiences"] = [{"id": "exp-1", "missions": ["scripts"]}]
    model.save_cv(workspace, cv)

    base = document.load_base(workspace)

    assert base["cvs"]["web"] == model.normalise_cv(cv)


def test_a_newer_format_is_refused_on_opening_and_on_saving_and_nothing_is_written(workspace):
    profile, cvs, base, theme = load(workspace)
    newer = workspace / "cvs" / "backend.yaml"
    newer.write_bytes(newer.read_bytes().replace(b"format_version: 3", b"format_version: 4"))
    profile["nom"] = "Alex MARTIN"
    before = snapshot(workspace)

    with pytest.raises(model.FormatVersionError, match="plus récente"):
        save(workspace, profile, cvs, base, theme)  # the file turned newer after it was opened

    assert snapshot(workspace) == before
    assert not list((workspace / "backups").iterdir())
    with pytest.raises(model.FormatVersionError, match="cvs/backend.yaml"):
        document.load_base(workspace)
    assert snapshot(workspace) == before


def test_a_failed_multi_file_save_leaves_a_workspace_that_still_opens(workspace, monkeypatch):
    profile, cvs, base, theme = load(workspace)
    del profile["competences"]["#2"]
    before = snapshot(workspace)
    real_replace, calls = os.replace, []

    def replace(source, destination, *args, **kwargs):
        calls.append(destination)
        if len(calls) == 3:
            raise OSError("disque plein")
        return real_replace(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace)

    with pytest.raises(OSError, match="disque plein"):
        save(workspace, profile, cvs, base, theme)

    monkeypatch.undo()
    assert snapshot(workspace) == before
    document.load_base(workspace)


def test_the_preview_profile_drops_blank_rows_and_merges_duplicates_without_touching_its_input():
    profile = {
        "langues": [
            {"id": "lan-1", "nom": "Anglais", "niveau": ""},
            {"id": "lan-2", "nom": " ", "niveau": "B2"},
            {"id": "lan-3", "nom": "english", "niveau": "C1"},
            {"id": "lan-4", "nom": "Allemand", "niveau": "A2"},
        ]
    }
    before = copy.deepcopy(profile)

    shown = document.preview_profile(profile)["langues"]

    assert [(row["id"], row["nom"], row["niveau"]) for row in shown] == [
        ("lan-1", "Anglais", "C1"),
        ("lan-4", "Allemand", "A2"),
    ]
    assert profile == before


def test_a_save_that_fails_on_the_theme_leaves_the_profile_the_cvs_and_the_backups_untouched(workspace, monkeypatch):
    profile, cvs, base, theme = load(workspace)
    profile["nom"] = "Alex MARTIN"
    before = snapshot(workspace)
    real_replace = os.replace

    def replace(source, destination, *args, **kwargs):
        if str(destination).endswith("theme.css"):
            raise PermissionError(13, "Accès refusé", str(source), None, str(destination))
        return real_replace(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", replace)

    with pytest.raises(PermissionError):
        save(workspace, profile, cvs, base, theme.replace("--navy: #00192d", "--navy: #123abc"))

    monkeypatch.undo()
    assert snapshot(workspace) == before  # profil.yaml was written first, then put back
    assert not list((workspace / "backups").iterdir())  # the failed save leaves no backup folder behind
    document.load_base(workspace)


def test_a_file_that_cannot_be_written_is_explained_in_french_without_the_system_text():
    error = PermissionError(13, "Accès refusé", "C:\\x\\cvs\\web.yaml.tmp", None, "C:\\x\\cvs\\web.yaml")

    text = document.describe_write_error(error)

    assert "« web.yaml »" in text and "lecture seule" in text and "n’ont pas été modifiés" in text
    assert "WinError" not in text and ".tmp" not in text and "Accès refusé" not in text
    assert "Un fichier" in document.describe_write_error(OSError("disque plein"))


def test_the_preview_ignores_a_repeated_language_in_the_profile_and_in_the_cv_together(workspace):
    profile, cvs, base, _ = load(workspace)
    profile["langues"].append({"id": "lan-9", "nom": "english", "niveau": "C1"})  # "Anglais" is already there
    cvs["web"]["formats"]["ats"]["langues"] = ["lan-1", "lan-2", "lan-3"]
    shown_profile, followed = document.assemble(profile, cvs, base["profile"])
    followed["web"]["formats"]["ats"]["langues"].append("lan-9")
    followed["web"]["langues"].append("lan-9")  # (the profile does not add it by itself any more: the user picked it)

    documents = document.preview_documents(shown_profile, followed["web"])
    html = engine.render_html("web", documents, layout="ats")

    assert "lan-9" not in documents["cv"]["langues"] and "lan-9" in followed["web"]["langues"]
    assert "lan-9" not in documents["cv"]["formats"]["ats"]["langues"]  # nor in the format's own list
    assert html.count("Anglais") == 1 and "english" not in html


# ------------------------------------------------------------------------------- removing a CV


def test_a_removed_cv_is_copied_into_the_backup_then_its_file_is_deleted_in_the_same_save(workspace):
    profile, cvs, base, theme = load(workspace)
    old = (workspace / "cvs" / "web.yaml").read_bytes()
    del cvs["web"]

    backup, saved = save(workspace, profile, cvs, base, theme)

    assert not (workspace / "cvs" / "web.yaml").exists()
    assert (backup / "cvs" / "web.yaml").read_bytes() == old  # never lost: it is in the backup folder
    assert list(saved["cvs"]) == ["generaliste", "backend", "logiciel"]
    assert model.cv_ids(workspace) == ["generaliste", "backend", "logiciel"]
    assert document.load_base(workspace) == saved


def test_a_cv_that_is_only_removed_in_the_window_is_never_deleted_before_the_save(workspace):
    profile, cvs, base, theme = load(workspace)
    del cvs["web"]

    assert (workspace / "cvs" / "web.yaml").exists()  # nothing happens on disk until `save_state`
    assert "web" in document.load_base(workspace)["cvs"]


def test_a_failed_save_puts_a_removed_cv_back(workspace, monkeypatch):
    profile, cvs, base, theme = load(workspace)
    profile["nom"] = "Alex MARTIN"
    del cvs["backend"]
    before = snapshot(workspace)
    real_unlink = type(workspace).unlink

    def unlink(self, *args, **kwargs):
        if self.name == "web.yaml":
            raise PermissionError(13, "Accès refusé", str(self))
        return real_unlink(self, *args, **kwargs)

    del cvs["web"]
    monkeypatch.setattr(type(workspace), "unlink", unlink)

    with pytest.raises(PermissionError):
        save(workspace, profile, cvs, base, theme)

    monkeypatch.undo()
    assert snapshot(workspace) == before  # backend.yaml (deleted first) and profil.yaml are back as they were
    assert not list((workspace / "backups").iterdir())


def test_a_newer_file_is_never_deleted(workspace):
    profile, cvs, base, theme = load(workspace)
    newer = workspace / "cvs" / "web.yaml"
    newer.write_bytes(newer.read_bytes().replace(b"format_version: 3", b"format_version: 4"))
    del cvs["web"]
    before = snapshot(workspace)

    with pytest.raises(model.FormatVersionError):
        save(workspace, profile, cvs, base, theme)

    assert snapshot(workspace) == before


def test_a_new_cv_is_written_and_a_renamed_one_keeps_its_file(workspace):
    profile, cvs, base, theme = load(workspace)
    cvs["web"]["nom"] = "Développeur web"
    cv_id = cv_manager.new_id("Cybersécurité", {*cvs, *base["cvs"]})
    cvs = cv_manager.inserted(cvs, cv_manager.blank_cv(profile, cv_id, "Cybersécurité"))

    _, saved = save(workspace, profile, cvs, base, theme)

    assert model.cv_ids(workspace) == ["generaliste", "backend", "logiciel", "web", "cybersecurite"]
    assert model.load_cv(workspace, "web")["nom"] == "Développeur web" and (workspace / "cvs" / "web.yaml").exists()
    assert saved["cvs"]["cybersecurite"]["nom"] == "Cybersécurité"


@pytest.mark.skipif(os.name != "nt", reason="a read-only file blocks `os.replace` on Windows only")
def test_a_failed_save_on_a_read_only_file_leaves_no_undeletable_backup_folder(workspace):
    import stat

    profile, cvs, base, theme = load(workspace)
    cvs["web"]["titre"] = "Autre titre"
    before = snapshot(workspace)
    target = workspace / "cvs" / "web.yaml"
    target.chmod(stat.S_IREAD)  # the backup copy used to keep this flag, and so could not be removed
    try:
        with pytest.raises(OSError):
            save(workspace, profile, cvs, base, theme)
    finally:
        target.chmod(stat.S_IWRITE | stat.S_IREAD)

    assert snapshot(workspace) == before
    assert not list((workspace / "backups").iterdir())


def test_a_backup_is_kept_when_a_failed_save_could_not_put_every_file_back(workspace, monkeypatch):
    profile, cvs, base, theme = load(workspace)
    cvs["web"]["titre"] = "Autre titre"
    old = (workspace / "cvs" / "web.yaml").read_bytes()

    def broken_save(root, *args, **kwargs):  # writes one file, then fails and cannot restore it
        (root / "cvs" / "web.yaml").write_bytes(b"format_version: 3\n")
        raise PermissionError(13, "Accès refusé", str(root / "cvs" / "backend.yaml"))

    monkeypatch.setattr(model, "save_composed", broken_save)

    with pytest.raises(PermissionError):
        save(workspace, profile, cvs, base, theme)

    (backup,) = (workspace / "backups").iterdir()  # the only copy of the previous web.yaml
    assert (backup / "cvs" / "web.yaml").read_bytes() == old
