"""Items by id, tracking of what is unconfirmed, and per-CV rewordings: the model under the local API (no Qt)."""

from __future__ import annotations

import copy

import pytest

from seav import engine, itemkinds, model, overrides, suivi


@pytest.fixture
def loaded(workspace):
    ws = model.load_workspace(workspace)
    profile = model.compose(ws.common, ws.libraries["fr"])
    return ws, profile


def _mission(profile):
    return next(item for item in itemkinds.iter_items(profile) if item.kind.name == "mission")


def test_a_cv_without_rewording_is_printed_from_the_very_same_profile(loaded):
    ws, profile = loaded
    assert model.effective_profile(profile, ws.cvs["backend"]) is profile


def test_a_rewording_changes_one_cv_and_never_the_library(loaded):
    ws, profile = loaded
    before = copy.deepcopy(profile)
    backend, general = copy.deepcopy(ws.cvs["backend"]), ws.cvs["generaliste"]
    mission = _mission(profile)
    original = overrides.put(backend, profile, mission.id, "texte", "  Pilotage   de la qualité du service. ")

    assert original == mission.texts()["texte"]
    assert profile == before  # the library is untouched
    printed = [m for e in model.resolve_composed(profile, backend, "ats")["experiences"] for m in e["missions"]]
    assert "Pilotage de la qualité du service." in printed
    other = [m for e in model.resolve_composed(profile, general, "ats")["experiences"] for m in e["missions"]]
    assert "Pilotage de la qualité du service." not in other
    assert model.check(model.normalise_profile(profile), {"backend": model.normalise_cv(backend)}) == []


def test_a_rewording_goes_stale_when_the_library_text_changes_and_clear_goes_back(loaded):
    ws, profile = loaded
    cv = copy.deepcopy(ws.cvs["backend"])
    mission = _mission(profile)
    overrides.put(cv, profile, mission.id, "texte", "Version pour ce CV.")
    assert overrides.listing(profile, cv)[0]["stale"] is False

    itemkinds.update(profile, mission.id, {"texte": "Le texte de la bibliothèque a changé."})
    row = overrides.listing(profile, cv)[0]
    assert row["stale"] is True
    assert row["text"] == "Version pour ce CV."  # the CV keeps printing its own text: nothing changes by itself

    assert overrides.clear(cv, mission.id) == ["texte"]
    assert "surcharges" not in cv


def test_only_text_fields_can_be_reworded_and_never_to_nothing(loaded):
    ws, profile = loaded
    cv = copy.deepcopy(ws.cvs["backend"])
    mission = _mission(profile)
    with pytest.raises(overrides.OverrideError):
        overrides.put(cv, profile, mission.id, "texte", "   ")
    link = next(item for item in itemkinds.iter_items(profile) if item.kind.name == "lien")
    with pytest.raises(overrides.OverrideError):
        overrides.put(cv, profile, link.id, "label", "Autre nom")
    assert "surcharges" not in cv


def test_propagate_drops_the_rewording_of_an_item_that_left_the_library(loaded):
    ws, profile = loaded
    cv = copy.deepcopy(ws.cvs["backend"])
    mission = _mission(profile)
    overrides.put(cv, profile, mission.id, "texte", "Version pour ce CV.")

    itemkinds.remove(profile, mission.id)
    after = model.propagate(model.normalise_profile(profile), {"backend": cv})
    assert "surcharges" not in after["backend"]


def test_items_added_updated_moved_and_removed_keep_the_workspace_valid(loaded):
    ws, profile = loaded
    job = itemkinds.add(
        profile,
        "experience",
        {
            "poste": "Développeuse",
            "entreprise": "Atelier Test",
            "periode": "2020 – 2022",
            "missions": ["Ceci.", "Cela."],
        },
    )
    assert [text for text in job.holder["missions"].values()] == ["Ceci.", "Cela."]
    extra = itemkinds.add(profile, "mission", {"texte": "Encore."}, parent=job.id, position=0)
    assert list(job.holder["missions"])[0] == extra.id
    group = itemkinds.add(profile, "competence", {"titre": "Outils", "pastilles": ["Git", "Docker"]})
    itemkinds.add(profile, "pastille", {"texte": "Make"}, parent=group.id)
    assert [chip["texte"] for chip in group.holder["elements"]] == ["Git", "Docker", "Make"]

    changes = itemkinds.update(profile, job.id, {"poste": "Développeuse senior", "entreprise": "Atelier Test"})
    assert changes == {"poste": ("Développeuse", "Développeuse senior")}  # an unchanged field is not a change
    assert itemkinds.move(profile, job.id, 0) == 0
    assert profile["experiences"][0]["id"] == job.id

    common, library = model.decompose(profile, ws.common, ws.libraries["fr"])
    ws.common, ws.libraries["fr"] = common, library
    model.validate_workspace(ws)

    itemkinds.remove(profile, job.id)
    assert itemkinds.find(profile, extra.id) is None  # its missions left with it


def test_adding_an_item_checks_its_fields_and_its_parent(loaded):
    _, profile = loaded
    with pytest.raises(itemkinds.ItemError, match="champ"):
        itemkinds.add(profile, "experience", {"poste": "X", "salaire": "beaucoup"})
    with pytest.raises(itemkinds.ItemError):
        itemkinds.add(profile, "mission", {"texte": "Sans expérience."})
    with pytest.raises(itemkinds.ItemError, match="adresse|lien|http"):
        itemkinds.add(profile, "certification", {"titre": "Cert", "url": "javascript:alert(1)"})
    with pytest.raises(itemkinds.ItemError) as error:
        itemkinds.get(profile, "inconnu")
    assert error.value.code == "not_found"


def test_a_duplicated_id_is_refused_instead_of_guessing(loaded):
    _, profile = loaded
    first, second = profile["experiences"][0], profile["experiences"][1]
    shared = next(iter(first["missions"]))
    second["missions"][shared] = "Même identifiant par erreur."
    assert itemkinds.duplicates(profile) == [shared]
    with pytest.raises(itemkinds.ItemError) as error:
        itemkinds.get(profile, shared)
    assert error.value.code == "ambiguous"


def test_unconfirmed_items_block_only_the_cvs_that_print_them(loaded):
    ws, profile = loaded
    mission = _mission(profile)
    suivi.put(profile, mission.id, statut="a_confirmer", origine="assistant", source="cv-2024.pdf", date="2026-12-27")
    shown = next(cv for cv in ws.cvs.values() if mission.id in suivi.visible_ids(profile, cv))
    hidden = next((cv for cv in ws.cvs.values() if mission.id not in suivi.visible_ids(profile, cv)), None)

    assert [row["id"] for row in suivi.pending_for_cv(profile, shown)] == [mission.id]
    assert any("Confirmer 1 élément" in text for text in engine.final_blockers(profile, shown))
    if hidden is not None:
        assert suivi.pending_for_cv(profile, hidden) == []
    assert not any("Confirmer" in text for text in engine.final_blockers(profile))  # profile-wide list unchanged

    assert suivi.confirm(profile, [mission.id]) == [mission.id]
    assert suivi.entry(profile, mission.id)["origine"] == "assistant"  # confirmed, but where it came from is kept
    assert suivi.pending_for_cv(profile, shown) == []


def test_tracking_is_validated_and_survives_a_save_and_a_reload(loaded, workspace):
    ws, profile = loaded
    mission = _mission(profile)
    with pytest.raises(suivi.SuiviError):
        suivi.put(profile, mission.id, statut="peut-etre")
    with pytest.raises(suivi.SuiviError):
        suivi.put(profile, mission.id, date="hier")
    with pytest.raises(suivi.SuiviError):
        suivi.put(profile, mission.id, couleur="rouge")

    suivi.put(profile, mission.id, statut="a_confirmer", origine="import", note="À relire")
    ws.common, ws.libraries["fr"] = model.decompose(profile, ws.common, ws.libraries["fr"])
    model.save_workspace(workspace, ws)
    again = model.compose((back := model.load_workspace(workspace)).common, back.libraries["fr"])
    assert suivi.entry(again, mission.id) == {"statut": "a_confirmer", "origine": "import", "note": "À relire"}
    assert suivi.problems(again) == []

    suivi.put(again, "disparu", statut="a_confirmer")
    assert suivi.prune(again) == ["disparu"]
