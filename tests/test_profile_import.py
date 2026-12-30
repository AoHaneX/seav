"""ADR 0011: merging a parsed template into the profile: add, replace, duplicates, ids, validation (pure, no Qt)."""

from __future__ import annotations

import copy

import pytest
from test_profile_markdown import notes, rich_profile, starter_profile

from seav import model
from seav import profile_import as pi
from seav import profile_markdown as pm

NEW_FILE = """\
## Identité et contacts
Nom : Autre Personne
Localisation : Lyon
## Formations
### BUT INFORMATIQUE
Organisme : iut de votre ville
Période : Septembre 2025 – juin 2028 · en cours
### Licence Exemple
Organisme : Université Exemple
Période : 2029
## Compétences
### Web et API
- HTML
- Svelte
### Cloud
- Kubernetes
## Langues
- anglais : C1
- Italien : A2
## Centres d’intérêt
- Randonnée
## Projets
### Nouveau projet
Adresse : https://example.com/p
"""


def run(profile, text, **kwargs):
    parsed = pm.parse(text)
    return pi.build(profile, parsed.draft, parsed.flags, **kwargs)


def test_add_appends_new_items_and_skips_duplicates_by_normalised_key():
    profile = starter_profile()
    before = copy.deepcopy(profile)
    outcome = run(profile, NEW_FILE)
    result = outcome.profile
    assert profile == before  # the given profile is never touched
    assert [f["titre"] for f in result["formations"]][-1] == "Licence Exemple" and len(result["formations"]) == 4
    assert result["formations"][:3] == before["formations"]  # existing text untouched, in place
    assert "BUT INFORMATIQUE" in outcome.sections[3].duplicates  # accents, case and spaces do not matter
    assert [langue["nom"] for langue in result["langues"]] == ["Français", "Anglais", "Espagnol", "Italien"]
    assert result["langues"][1]["niveau"] == "B2"  # « anglais : C1 » never overwrites
    web = next(g for g in result["competences"].values() if g["titre"] == "Web et API")
    assert [c["texte"] for c in web["elements"]][-1] == "Svelte" and "Svelte" in str(outcome.lines())
    assert any(g["titre"] == "Cloud" for g in result["competences"].values())
    assert len(result["projets"]) == len(before["projets"]) + 1
    assert "Randonnée" in [i["texte"] for i in result["centres_interet"]]
    assert outcome.changed and outcome.added >= 6


def test_add_never_overwrites_an_existing_identity_text():
    profile = starter_profile()
    profile["nom"] = "Marie Dupont"  # the user's own text
    profile["localisation"] = ""
    outcome = run(profile, NEW_FILE)
    assert outcome.profile["nom"] == "Marie Dupont"  # kept, and said
    assert outcome.profile["localisation"] == "Lyon"  # an empty one is filled
    assert any("Autre Personne" in note for note in outcome.sections[0].notes)


def test_add_replaces_identity_texts_left_over_from_the_starter_example():
    profile = starter_profile()  # still holds « Prénom NOM », « Votre ville »...
    outcome = run(profile, NEW_FILE)
    assert outcome.profile["nom"] == "Autre Personne"
    assert outcome.profile["localisation"] == "Lyon"
    assert not outcome.sections[0].notes


def test_add_twice_changes_nothing_the_second_time():
    once = run(starter_profile(), NEW_FILE)
    twice = run(once.profile, NEW_FILE)
    assert not twice.changed and twice.profile == once.profile
    assert twice.added == 0


def test_the_same_template_adds_nothing():
    profile = starter_profile()
    parsed = pm.parse(pm.template(profile))
    outcome = pi.build(profile, parsed.draft, parsed.flags)
    assert not outcome.changed and outcome.lines()[0] != "" and outcome.added == 0
    assert pi.build(model.normalise_profile({}), {}, {}).lines() == [
        "Rien à ajouter : tout ce que contient le fichier est déjà dans votre profil."
    ]


def test_replace_keeps_the_ids_of_what_stays_and_lists_what_goes():
    profile = starter_profile()
    link_ids = [link["id"] for link in profile["liens"]]
    outcome = run(
        profile,
        "## Liens\n### Portfolio\nAdresse : https://example.com/mon-portfolio\n### Nouveau\nAdresse : https://example.com/n\n"
        "## Langues\n- Français : langue maternelle\n",
        mode=pi.REPLACE,
    )
    result = outcome.profile
    assert [link["label"] for link in result["liens"]] == ["Portfolio", "Nouveau"]
    assert result["liens"][0]["id"] == link_ids[0]  # same item: same id, so the CVs still show it
    assert result["liens"][0]["masquer_ats"] is True  # its settings stay
    assert result["liens"][1]["id"] not in link_ids
    assert [langue["nom"] for langue in result["langues"]] == ["Français"]
    links = outcome.sections[1]
    assert links.removed == ["LinkedIn"] and links.replaced and (links.before, links.after) == (2, 2)
    assert "Anglais (B2)" in outcome.sections[5].removed
    assert result["formations"] == profile["formations"]  # a section the file does not fill is kept
    warning = outcome.replace_warning()
    assert "Liens : 2 actuel(s) remplacé(s) par 2" in warning and "Langues" in warning and "Formations" not in warning


def test_replace_with_the_same_content_is_a_no_op_with_the_same_ids():
    profile = rich_profile()
    parsed = pm.parse(pm.template(profile))
    outcome = pi.build(profile, parsed.draft, parsed.flags, pi.REPLACE)
    assert outcome.profile == model.normalise_profile(profile) and not outcome.changed


def test_replace_keeps_the_ids_of_missions_and_chips_that_stay():
    profile = rich_profile()
    text = pm.template(profile).replace("- Relire", "- Relire")  # same file
    first_mission = next(iter(profile["experiences"][0]["missions"]))
    parsed = pm.parse(text)
    parsed.draft["experiences"][0]["missions"].append("Une mission de plus")
    parsed.draft["competences"][0]["elements"].remove("Rust")
    result = pi.build(profile, parsed.draft, parsed.flags, pi.REPLACE).profile
    assert next(iter(result["experiences"][0]["missions"])) == first_mission
    assert list(result["experiences"][0]["missions"].values())[-1] == "Une mission de plus"
    assert [c["id"] for c in result["competences"]["g1"]["elements"]] == ["e1", "e2"]


def test_a_field_left_empty_in_the_file_never_erases_an_existing_one():
    profile = starter_profile()
    outcome = run(profile, "## Identité et contacts\nNom : \nLocalisation : Lyon\n", mode=pi.REPLACE)
    assert outcome.profile["nom"] == profile["nom"] and outcome.profile["localisation"] == "Lyon"


def test_an_empty_section_in_replace_mode_removes_nothing():
    outcome = run(
        starter_profile(), "## Expériences\n### [Poste]\nEntreprise :\n## Langues\n- [à compléter]\n", mode=pi.REPLACE
    )
    assert not outcome.changed


def test_new_ids_are_unique_and_never_a_reserved_one(monkeypatch):
    profile = starter_profile()
    draws = iter(["deadbeef", "deadbeef", "cafebabe", *(f"{n:08x}" for n in range(1000, 1100))])
    monkeypatch.setattr(model.secrets, "token_hex", lambda size: next(draws))
    outcome = run(profile, NEW_FILE, reserved={"formation": {"for-deadbeef"}, "element": {"ele-cafebabe"}})
    ids = [f["id"] for f in outcome.profile["formations"]]
    assert "for-deadbeef" not in ids and len(set(ids)) == len(ids)
    used = model.used_ids(outcome.profile)
    assert "ele-cafebabe" not in used["element"]
    all_chips = [c["id"] for g in outcome.profile["competences"].values() for c in g["elements"]]
    assert len(set(all_chips)) == len(all_chips)


def test_items_to_confirm_can_be_left_out_and_are_listed_for_the_user():
    text = "## Formations\n### BUT\nOrganisme : à confirmer\n### Licence\nOrganisme : Fac\n## Langues\n- Anglais : B2\n"
    kept = run(starter_profile(), text)
    assert [f["titre"] for f in kept.profile["formations"]][-2:] == ["BUT", "Licence"]
    assert "Formations : BUT (Organisme) : à confirmer (import du modèle)" in kept.profile["a_confirmer"]
    assert run(kept.profile, text).profile["a_confirmer"].count(kept.profile["a_confirmer"][-1]) == 1  # not twice
    left_out = run(starter_profile(), text, skip_confirm=True)
    assert [f["titre"] for f in left_out.profile["formations"]][-1] == "Licence" and len(
        left_out.profile["formations"]
    ) == 4
    assert left_out.sections[3].skipped == ["BUT"] and "  Non importé (à confirmer) : BUT" in left_out.lines()
    assert left_out.profile["a_confirmer"] == starter_profile()["a_confirmer"]


def test_an_invalid_result_is_refused_and_nothing_is_touched():
    profile = starter_profile()
    before = copy.deepcopy(profile)
    draft = pm.empty_draft()
    draft["certifications"] = [
        {"titre": "Piégé", "organisme": "", "date": "", "url": "javascript:alert(1)"}
    ]  # what no parse yields
    with pytest.raises(pi.ImportRefused, match="ne serait pas valide"):
        pi.build(profile, draft, {})
    assert profile == before


def test_a_text_without_any_known_section_is_an_error_not_a_silence():
    result = pm.parse("## Salaire\nx : y\n")
    assert "aucune section reconnue" in notes(result, "errors")[0] and not result.importable
