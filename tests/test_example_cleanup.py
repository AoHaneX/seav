"""ADR 0012: detect what may still be shipped example data (exact whole-item hashes), clean it on request, safely."""

from __future__ import annotations

import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from PySide6.QtCore import Qt

from seav import backups, cv_manager, example_cleanup, model, workspace
from seav import profile_import as pi
from seav import profile_markdown as pm
from seav.cleanup_dialog import REF, CleanupDialog
from seav.import_dialog import ImportDialog
from seav.window import MainWindow

# A fictional person whose wording is close to the examples (same kind of titles, same technologies) but never equal.
PERSONAL = """\
```markdown
## Identité et contacts
Nom : Camille Test
Localisation : Ville Test
## Liens
### Portfolio
Adresse : https://example.org/camille
## Formations
### BUT Informatique parcours test
Organisme : IUT de Ville Test
Période : 2029
## Projets
### Suivi de budget familial
Type : Projet personnel
Adresse : https://example.org/budget
## Compétences
### Python pour le test
- Python
- Rust
## Expériences
### Assistant développeur Python
Entreprise : Société Test
Période : 2030
- Écriture de petits scripts Python pour un service de test.
- Participation aux réunions d’équipe.
## Langues
- Italien : A2
```
"""


def demo_items():
    profile, cvs = example_cleanup.demo_data()
    return copy.deepcopy(profile), copy.deepcopy(cvs)


def refs(findings, kind=None):
    return {c.ref for c in findings.candidates if kind in (None, c.kind)}


# ------------------------------------------------------------------------------------------------ detection


def test_the_whole_demo_is_found_item_by_item_and_the_blank_profile_has_nothing():
    profile, cvs = demo_items()
    found = example_cleanup.detect(profile, cvs)

    assert {kind: len(rows) for kind, rows in found.by_kind()} == {
        "champ": 6,
        "liens": 2,
        "experiences": 3,
        "formations": 3,
        "competences": 8,
        "langues": 3,
        "projets": 5,
        "recommandations": 2,
        "a_confirmer": 1,
        "cv": 4,
    }
    blank, blank_cvs = model.load_model(workspace.BLANK)
    assert not example_cleanup.detect(blank, blank_cvs)


def test_a_similar_item_is_never_a_candidate_only_an_identical_one_is():
    profile, cvs = demo_items()
    experience = profile["experiences"][0]
    experience["missions"]["scripts"] += " Et un mot de plus."  # one added sentence
    profile["formations"][0]["titre"] = "BUT Informatique parcours test"
    profile["competences"]["#1"]["elements"].append({"id": "ele-99", "texte": "Rust"})
    profile["projets"]["budget"]["stack"] += " · Qt"
    profile["langues"][1]["niveau"] = "C1"
    found = example_cleanup.detect(profile, cvs)

    assert not refs(found, "experiences") & {f"experiences/{experience['id']}"}
    assert f"formations/{profile['formations'][0]['id']}" not in refs(found)
    assert "competences/#1" not in refs(found) and "projets/budget" not in refs(found)
    assert f"langues/{profile['langues'][1]['id']}" not in refs(found)
    assert f"formations/{profile['formations'][1]['id']}" in refs(found)  # an untouched sibling still is


def test_case_spaces_and_typography_are_ignored_but_nothing_else():
    profile, cvs = demo_items()
    profile["formations"][1]["titre"] = "  INITIATION  à la programmation   Python "
    profile["formations"][2]["organisme"] = profile["formations"][2]["organisme"].replace("’", "'")
    profile["experiences"][1]["description"] = profile["experiences"][1]["description"].replace("–", "-")
    found = example_cleanup.detect(profile, cvs)

    assert {"formations/for-2", "formations/for-3", "experiences/exp-2"} <= refs(found)


def test_ids_and_keys_do_not_matter_but_the_missions_text_and_order_do():
    profile, cvs = demo_items()
    profile["experiences"][0]["id"] = "exp-42"
    profile["experiences"][0]["missions"] = {
        f"m{n}": text for n, text in enumerate(profile["experiences"][0]["missions"].values())
    }
    assert "experiences/exp-42" in refs(example_cleanup.detect(profile, cvs))
    texts = list(profile["experiences"][0]["missions"].items())
    profile["experiences"][0]["missions"] = dict(reversed(texts))
    assert "experiences/exp-42" not in refs(example_cleanup.detect(profile, cvs))


def test_the_identity_fields_are_found_only_when_equal_to_a_demo_text():
    profile, cvs = demo_items()
    profile["nom"], profile["email"] = "Camille Test", "camille@example.org"
    found = example_cleanup.detect(profile, cvs)

    assert "champ/nom" not in refs(found) and "champ/email" not in refs(found)
    assert {"champ/localisation", "champ/telephone", "champ/disponibilite", "champ/methode"} <= refs(found)


def test_a_language_alone_is_a_candidate_but_not_worth_a_notice():
    blank, cvs = model.load_model(workspace.BLANK)
    blank["langues"] = [{"id": "lan-1", "nom": "Français", "niveau": "langue maternelle"}]
    found = example_cleanup.detect(blank, cvs)

    assert refs(found) == {"langues/lan-1"} and not found.significant


def test_a_cv_is_an_example_only_when_whole_and_unrenamed():
    profile, cvs = demo_items()
    cvs["web"]["accroche"] += " "  # whitespace only: still the example
    cvs["backend"]["accroche"] += " Je cherche un poste à Ville Test."
    cvs["logiciel"]["nom"] = "Mon logiciel"
    found = example_cleanup.detect(profile, cvs)

    assert refs(found, "cv") == {"cv/web", "cv/generaliste"}


def test_dismissed_hashes_are_never_proposed_again_and_the_file_is_tolerant(tmp_path):
    profile, cvs = demo_items()
    first = example_cleanup.detect(profile, cvs).candidates[0]
    example_cleanup.save_dismissed(tmp_path, {first.digest})

    assert example_cleanup.load_dismissed(tmp_path) == {first.digest}
    assert first.ref not in refs(example_cleanup.detect(profile, cvs, example_cleanup.load_dismissed(tmp_path)))
    (tmp_path / example_cleanup.PREFERENCES_FILE).write_text("ecartes: [1, 'x', {a: b}]\n", encoding="utf-8")
    assert example_cleanup.load_dismissed(tmp_path) == frozenset()
    (tmp_path / example_cleanup.PREFERENCES_FILE).write_bytes(b"\xff\x00: [")
    assert example_cleanup.load_dismissed(tmp_path) == frozenset()
    assert example_cleanup.load_dismissed(tmp_path / "absent") == frozenset()


def test_the_preferences_file_is_not_part_of_the_data_package(tmp_path):
    from seav import data_package

    root = workspace.ensure_workspace(tmp_path / "ws")
    example_cleanup.save_dismissed(root, {"liens:" + "0" * 32})

    assert example_cleanup.PREFERENCES_FILE not in data_package.data_files(root)


# ------------------------------------------------------------------------------------------------ the plan


def test_the_plan_removes_exactly_the_checked_items_and_the_cvs_follow():
    profile, cvs = demo_items()
    found = example_cleanup.detect(profile, cvs)
    chosen = {"experiences/exp-2", "experiences/exp-3", "champ/nom", "projets/quiz"}
    plan = example_cleanup.plan(profile, cvs, found, chosen)

    assert [e["id"] for e in plan.profile["experiences"]] == ["exp-1"] and plan.profile["nom"] == ""
    assert "quiz" not in plan.profile["projets"] and plan.count == 4
    assert list(plan.cvs) == list(cvs) and plan.cvs["generaliste"]["projets"] == [
        "budget",
        "bibliotheque",
        "meteo",
        "portfolio",
    ]
    assert [e["id"] for e in plan.cvs["web"]["experiences"]] == ["exp-1"]
    assert sorted(label.split(" · ")[0] for label in plan.lost["Généraliste"]) == [
        "Quiz de culture générale",
        "Stage d’observation",
        "Stagiaire développeur web",
    ]
    assert profile == example_cleanup.demo_data()[0]  # the arguments are untouched


def test_removing_every_cv_creates_the_blank_one_like_a_new_workspace():
    profile, cvs = demo_items()
    found = example_cleanup.detect(profile, cvs)
    plan = example_cleanup.plan(profile, cvs, found, refs(found))

    assert list(plan.cvs) == ["mon-cv"] and plan.blank_cv == "Mon CV" and plan.cvs["mon-cv"]["nom"] == "Mon CV"
    assert plan.profile == model.normalise_profile({}) | {"format_version": model.FORMAT_VERSION}
    model.validate(plan.profile, plan.cvs)


def test_the_last_cv_is_never_removed_without_a_replacement_and_nothing_checked_changes_nothing():
    profile, cvs = demo_items()
    found = example_cleanup.detect(profile, cvs)
    none = example_cleanup.plan(profile, cvs, found, set())

    assert none.count == 0 and none.profile == model.normalise_profile(profile)
    assert none.cvs == {k: model.normalise_cv(v) for k, v in cvs.items()}
    only = example_cleanup.plan(profile, cvs, found, {"cv/web", "cv/backend", "cv/logiciel"})
    assert list(only.cvs) == ["generaliste"] and not only.blank_cv


# ------------------------------------------------------------------------------------------------ the incident


@pytest.fixture
def win(qt_app, workspace):
    window = MainWindow()
    window.shown, window.errors = [], []
    window.show_info = lambda title, text: window.shown.append((title, text))
    window.show_error = lambda title, text, status=None: window.errors.append((title, text))
    window._box = lambda icon, title, text: SimpleNamespace(
        addButton=lambda *a: None, exec=lambda: window.shown.append((title, text)), clickedButton=lambda: None
    )
    window._autosave_timer.stop()
    yield window
    window.dirty = False
    window.close()


def import_personal(win) -> None:
    parsed = pm.parse(PERSONAL)
    outcome = pi.build(win.profile, parsed.draft, parsed.flags, pi.ADD, False, win.profile_editor.reserved_ids())
    before = {key: {item["id"] for item in win.profile[key]} for key in ("experiences", "formations", "langues")}
    assert win.apply_import(outcome)
    win._follow_profile()
    for cv in win.cvs.values():  # the user's own items are chosen in each CV (a CV never gains one by itself, ADR 0015)
        for item in win.profile["experiences"]:
            if item["id"] not in before["experiences"]:
                cv["experiences"].append({"id": item["id"], "missions": list(item["missions"])})
        for key in ("formations", "langues"):
            cv[key] += [item["id"] for item in win.profile[key] if item["id"] not in before[key]]


def personal_only(tmp_path: Path):
    """What the personal profile alone gives: the reference of "exactly the personal data"."""
    root = workspace.ensure_workspace(tmp_path / "reference")
    profile, _ = model.load_model(root)
    parsed = pm.parse(PERSONAL)
    return pi.build(profile, parsed.draft, parsed.flags, pi.ADD, False, {}).profile


def digests(profile) -> set[str]:
    return set(example_cleanup._item_digests(model.normalise_profile(profile)).values())


def test_the_incident_demo_plus_an_import_is_found_and_cleaned_to_exactly_the_personal_data(win, workspace, tmp_path):
    import_personal(win)
    profile, cvs = win._current_model()
    personal = {item["id"] for item in profile["experiences"] if item["entreprise"] == "Société Test"}

    found = example_cleanup.detect(profile, cvs)

    items = [c for c in found.candidates if c.kind not in ("cv", "champ")]
    assert not {c.key for c in items} & personal  # the personal experience, close to an example, is not one
    assert {c.label for c in found.candidates if c.kind == "formations"} == {
        "BUT Informatique · IUT de Votre ville",
        "Initiation à la programmation Python · Formation en ligne",
        "Baccalauréat général · Lycée Exemple, Votre ville",
    }
    assert {c.key for c in found.candidates if c.kind == "experiences"} == {"exp-1", "exp-2", "exp-3"}
    assert {c.key for c in found.candidates if c.kind == "competences"} == {f"#{n}" for n in range(1, 9)}
    assert {c.key for c in found.candidates if c.kind == "champ"} == {"telephone", "email", "disponibilite", "methode"}
    assert {c.key for c in found.candidates if c.kind == "cv"} == {"generaliste", "backend", "logiciel", "web"}
    assert all(c.extras for c in found.candidates if c.kind == "cv")  # the import added items to them: said, not hidden

    plan = example_cleanup.plan(profile, cvs, found, {c.ref for c in found.candidates if c.kind != "cv"})
    reference = personal_only(tmp_path)
    assert digests(plan.profile) <= digests(reference)  # nothing the cleaned profile holds is outside the personal data
    assert not digests(plan.profile) & example_cleanup._demo_digests()
    assert [e["entreprise"] for e in plan.profile["experiences"]] == ["Société Test"]
    assert plan.profile["nom"] == "Camille Test" and plan.profile["email"] == "" and plan.profile["telephone"] == ""
    assert {c["nom"] for c in plan.cvs.values()} == {c["nom"] for c in cvs.values()}  # the CVs stay, minus examples
    for cv in plan.cvs.values():
        assert [e["id"] for e in cv["experiences"]] == [e["id"] for e in plan.profile["experiences"]]


def test_applying_is_one_undoable_edit_after_a_restorable_backup_and_saves_nothing(win, workspace):
    import_personal(win)
    assert win.save()  # the incident: the mixed state was saved
    saved = {name: (workspace / name).read_bytes() for name in ("profil.yaml",)}
    cvs_saved = {p.name: p.read_bytes() for p in (workspace / "cvs").glob("*.yaml")}
    before_profile, before_cvs = copy.deepcopy(win.profile), copy.deepcopy(win.cvs)
    profile, cvs = win._current_model()
    found = example_cleanup.detect(profile, cvs)
    plan = example_cleanup.plan(profile, cvs, found, refs(found))
    win._ask_cleanup = lambda p, c, parent: plan

    assert win.clean_examples()

    assert win.dirty and [e["entreprise"] for e in win.profile["experiences"]] == ["Société Test"]
    assert list(win.cvs) == ["mon-cv"] and win.cv_ids == ["mon-cv"]
    assert (workspace / "profil.yaml").read_bytes() == saved["profil.yaml"]  # nothing is written before the save
    assert {p.name: p.read_bytes() for p in (workspace / "cvs").glob("*.yaml")} == cvs_saved
    entries = [b for b in backups.list_backups(workspace) if b.kind == backups.KIND_CLEANUP]
    assert len(entries) == 1 and entries[0].restorable and entries[0].name.startswith("avant-nettoyage-")
    assert entries[0].name in win.status.text() and "Ctrl+Z" in win.status.text()
    assert (entries[0].path / "profil.yaml").read_bytes() == saved["profil.yaml"]  # the backup is the saved state

    win.undo()
    assert win.profile == before_profile and win.cvs == before_cvs and not win.dirty
    win.redo()
    assert list(win.cvs) == ["mon-cv"] and win.dirty

    assert win.save()  # the normal save writes the cleaned state ...
    assert [e["entreprise"] for e in model.load_profile(workspace)["experiences"]] == ["Société Test"]
    win._unsaved_ok = lambda action: True
    win._confirm = lambda *a: True
    win._ask_backup = lambda: entries[0]
    win._reload = lambda message: None
    assert win.restore_backup()  # ... and the backup brings the mixed state back
    assert (workspace / "profil.yaml").read_bytes() == saved["profil.yaml"]
    assert {p.name: p.read_bytes() for p in (workspace / "cvs").glob("*.yaml")} == cvs_saved


def test_a_failed_backup_changes_nothing(win, workspace, monkeypatch):
    import_personal(win)
    profile, cvs = win._current_model()
    found = example_cleanup.detect(profile, cvs)
    plan = example_cleanup.plan(profile, cvs, found, refs(found))
    before = copy.deepcopy(win.profile)
    from seav import data_package

    monkeypatch.setattr(data_package, "backup_current", lambda *a: (_ for _ in ()).throw(OSError("disque plein")))

    assert (
        not win.apply_cleanup(plan)
        and win.errors
        and win.profile == before
        and "Rien n’a été modifié" in win.errors[0][1]
    )


def test_a_demo_group_that_the_import_merged_into_is_no_longer_an_exact_match(win):
    parsed = pm.parse("## Compétences\n### Python et programmation\n- Python\n- Rust\n")
    outcome = pi.build(win.profile, parsed.draft, parsed.flags, pi.ADD, False, win.profile_editor.reserved_ids())
    assert win.apply_import(outcome)
    profile, cvs = win._current_model()
    found = example_cleanup.detect(profile, cvs)

    assert "competences/#1" not in refs(found) and "competences/#2" in refs(found)  # mixed: left to the user
    assert refs(found, "cv") == set()  # a CV that selects a modified example is not the example any more


# ------------------------------------------------------------------------------------------------ the UI


def test_the_accueil_notice_appears_only_for_examples_and_can_be_dismissed(win, blank_workspace):
    win._refresh_home()
    assert win.home.cleanup_notice.isVisibleTo(win.home)
    assert "peut-être des exemples de démonstration" in win.home.cleanup_notice.title.text()
    win.home.cleanup_later.click()
    assert not win.home.cleanup_notice.isVisibleTo(win.home)
    win._refresh_home()
    assert not win.home.cleanup_notice.isVisibleTo(win.home)  # dismissed for this session
    asked = []
    win.clean_examples = lambda parent=None: asked.append(1)
    win.home.cleanup_button.click()
    assert asked == [1]


def test_the_menu_entry_exists_with_its_exact_words(win):
    assert "Nettoyer les exemples…" in [action.text() for action in win.menu_actions]


def make_dialog(win) -> CleanupDialog:
    from seav import engine

    profile, cvs = win._current_model()
    return CleanupDialog(profile, cvs, engine.ROOT, win)


def test_the_dialog_lists_everything_names_the_count_and_previews_exactly(win):
    import_personal(win)
    dialog = make_dialog(win)

    groups = [dialog.tree.topLevelItem(i).text(0) for i in range(dialog.tree.topLevelItemCount())]
    assert groups[0].startswith("Coordonnées et textes") and any(g.startswith("CV d’exemple") for g in groups)
    rows = dialog._rows()
    total = dialog.findings.count()
    assert len(rows) == total  # nothing hidden
    checked = dialog.selected_refs()
    assert not any(
        ref.startswith("cv/") for ref in checked
    )  # a CV that holds the user's own selection is not pre-checked
    assert dialog.confirm_button.text() == f"Retirer {len(checked)} éléments" and dialog.confirm_button.isEnabled()
    text = dialog.preview.toPlainText()
    assert "Seront retirés du profil" in text and "Initiation à la programmation Python" in text
    assert "Ce que chaque CV ne montrera plus" in text and "Généraliste" in text

    dialog._check_all(False)
    assert dialog.confirm_button.text() == "Rien à retirer" and not dialog.confirm_button.isEnabled()
    assert "Rien n’est coché" in dialog.preview.toPlainText()
    dialog._check_all(True)
    assert (
        "CV supprimés (4)" in dialog.preview.toPlainText()
        and "montrait aussi des éléments à vous" in dialog.preview.toPlainText()
    )


def test_the_dialog_keyboard_and_accessible_names(win):
    dialog = make_dialog(win)

    assert dialog.tree.accessibleName() and dialog.preview.accessibleName() and dialog.confirm_button.accessibleName()
    row = dialog._rows()[0]
    dialog.tree.setCurrentItem(row)
    state = row.checkState(0)
    dialog.tree.setFocus()
    from PySide6.QtTest import QTest

    QTest.keyClick(dialog.tree, Qt.Key.Key_Space)
    assert row.checkState(0) != state  # Space toggles the row, no mouse needed
    assert dialog.focusPolicy() is not None and dialog.confirm_button.isDefault()


def test_these_are_my_data_sets_a_row_aside_for_good_and_keeps_the_other_checks(win):
    from seav import engine

    dialog = make_dialog(win)
    before = dialog.findings.count()
    first = dialog._rows()[0]
    dialog._rows()[1].setCheckState(0, Qt.CheckState.Unchecked)
    other = dialog._rows()[1].data(0, REF)
    dialog.tree.setCurrentItem(first)
    dialog.keep_current()

    assert dialog.findings.count() == before - 1
    assert len(example_cleanup.load_dismissed(engine.ROOT)) == 1
    assert other not in dialog.selected_refs()  # the row left unchecked stays unchecked
    again = make_dialog(win)
    assert again.findings.count() == before - 1  # never proposed again
    group = again.tree.topLevelItem(0)
    again.tree.setCurrentItem(group)
    again.keep_current()
    assert again.findings.count() < before - 1 and all(
        not r.startswith("champ/") for r in {c.ref for c in again.findings.candidates}
    )


def test_confirming_the_dialog_hands_the_plan_to_the_window(win):
    dialog = make_dialog(win)
    dialog.confirm_button.click()

    assert dialog.plan is not None and dialog.plan.count == len(dialog.selected_refs())
    assert dialog.result() == dialog.DialogCode.Accepted


def test_the_import_dialog_warns_before_importing_without_blocking(win):
    dialog = ImportDialog(
        lambda: win.profile_editor.profile(strict=False),
        win.profile_editor.reserved_ids,
        None,
        win,
        win.example_candidates,
    )
    assert (
        dialog.examples_box.isVisibleTo(dialog)
        and "Votre profil contient encore des exemples" in dialog.examples_text.text()
    )
    dialog.source.set_value("paste")
    dialog.paste.setPlainText(PERSONAL)
    dialog.analyse_button.click()
    assert dialog.import_button.isEnabled()  # a warning, not a blocker
    asked = []
    dialog.cleanup_requested.connect(lambda: asked.append(1))
    dialog.cleanup_button.click()
    assert asked == [1]


def test_the_import_dialog_stays_quiet_on_a_clean_profile(win, blank_workspace):
    clean = MainWindow()
    try:
        dialog = ImportDialog(
            lambda: clean.profile_editor.profile(strict=False),
            clean.profile_editor.reserved_ids,
            None,
            clean,
            clean.example_candidates,
        )
        assert not dialog.examples_box.isVisibleTo(dialog)
    finally:
        clean.dirty = False
        clean.close()


def test_cleaning_from_the_import_dialog_refreshes_its_warning(win):
    profile, cvs = win._current_model()
    found = example_cleanup.detect(profile, cvs)
    win._ask_cleanup = lambda p, c, parent: example_cleanup.plan(p, c, found, refs(found))
    dialog = ImportDialog(
        lambda: win.profile_editor.profile(strict=False),
        win.profile_editor.reserved_ids,
        None,
        win,
        win.example_candidates,
    )
    assert dialog.examples_box.isVisibleTo(dialog)

    win._clean_from_import(dialog)

    assert not dialog.examples_box.isVisibleTo(dialog) and win.cv_ids == ["mon-cv"]


def test_import_into_a_blank_profile_just_works_with_add(qt_app, blank_workspace):
    window = MainWindow()
    try:
        parsed = pm.parse(PERSONAL)
        outcome = pi.build(
            window.profile, parsed.draft, parsed.flags, pi.ADD, False, window.profile_editor.reserved_ids()
        )
        assert window.apply_import(outcome)
        assert [e["entreprise"] for e in window.profile["experiences"]] == ["Société Test"]
        assert window.profile["nom"] == "Camille Test" and len(window.profile["formations"]) == 1
        assert not example_cleanup.detect(*window._current_model()).significant
        window.dirty = False
    finally:
        window.close()


# ------------------------------------------------------------------------------------------------ demo isolation


def test_a_demo_session_never_changes_the_real_workspace_and_cleans_only_its_own_folder(qt_app, tmp_path, monkeypatch):
    from seav import engine

    real = workspace.ensure_workspace(tmp_path / "real")
    monkeypatch.setenv("SEAV_HOME", str(real))
    before = {p.relative_to(real): p.read_bytes() for p in real.rglob("*") if p.is_file()}
    demo = workspace.prepare_demo(real)
    previous = engine.ROOT
    engine.set_root(demo)
    try:
        window = MainWindow()
        window._box = lambda *a: SimpleNamespace(exec=lambda: None)
        window.show_info = lambda *a: None
        assert window.demo and window.example_candidates() == 0  # nothing to warn about in the demonstration
        window._refresh_home()
        assert not window.home.cleanup_notice.isVisibleTo(window.home)
        profile, cvs = window._current_model()
        found = example_cleanup.detect(profile, cvs)
        assert found.count() == 37
        assert window.apply_cleanup(example_cleanup.plan(profile, cvs, found, refs(found)))
        assert window.save()
        example_cleanup.save_dismissed(demo, {"liens:" + "1" * 32})
        window.dirty = False
        window.close()
    finally:
        engine.ROOT = previous
    assert {p.relative_to(real): p.read_bytes() for p in real.rglob("*") if p.is_file()} == before
    assert model.load_profile(demo)["nom"] == "" and any(
        b.kind == backups.KIND_CLEANUP for b in backups.list_backups(demo)
    )


def test_demo_data_never_appears_in_a_blank_real_workspace(tmp_path, monkeypatch):
    real = tmp_path / "real"
    monkeypatch.setenv("SEAV_HOME", str(real))
    workspace.ensure_workspace(real)
    demo = workspace.prepare_demo(real)
    workspace.ensure_workspace(real)  # again, as every launch does

    assert not example_cleanup.detect(*model.load_model(real))
    assert example_cleanup.detect(*model.load_model(demo)).count() == 37
    assert model.cv_ids(real) == ["mon-cv"] and "Prénom" not in (real / "profil.yaml").read_text(encoding="utf-8")
    assert yaml.safe_load((demo / "profil.yaml").read_text(encoding="utf-8"))["nom"] == "Prénom NOM"
    assert cv_manager.display_name(model.load_cv(real, "mon-cv")) == "Mon CV"
