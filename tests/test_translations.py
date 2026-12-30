"""ADR 0018: correspondences between the versions of an element in several libraries (pure, no Qt)."""

from __future__ import annotations

import copy

import pytest

from seav import itemkinds, libraries, model, suivi, translations


@pytest.fixture
def libs(workspace):
    """fr (the demo library) and an empty en: the two documents `translations` works on (copies, never the files)."""
    ws = libraries.create_empty(model.load_workspace(workspace), "en", "English")
    return copy.deepcopy(ws.libraries)


def first(libs, kind, code="fr"):
    return next(found for found in itemkinds.iter_items(libs[code]) if found.kind.name == kind)


def test_nothing_is_linked_in_an_existing_workspace(libs):
    rows = translations.overview(libs, "fr")

    assert rows and all(row.versions == {"en": None} for row in rows)
    assert not any(
        "ref" in str(found.holder) for found in itemkinds.iter_items(libs["fr"]) if found.kind.parent is None
    )


def test_a_version_is_created_as_a_copy_marked_to_translate_and_linked(libs):
    source = first(libs, "experience")
    before = copy.deepcopy(source.holder)

    created = translations.create_version(libs, ("fr", source.id), "en")

    assert created.holder["poste"] == source.holder["poste"]
    assert created.holder["missions"] and list(created.holder["missions"]) != list(source.holder["missions"])
    assert list(created.holder["missions"].values()) == list(source.holder["missions"].values())
    assert created.holder["ref"] == source.holder["ref"] == "tr-1"
    assert {key: value for key, value in source.holder.items() if key != "ref"} == before  # only the link is added
    assert suivi.status_of(libs["en"], created.id) == suivi.TO_TRANSLATE
    version = translations.versions_of(libs, "fr", source.id)["en"]
    assert (version.id, version.state) == (created.id, translations.TO_TRANSLATE)
    assert translations.versions_of(libs, "en", created.id)["fr"].id == source.id  # the link works both ways


def test_a_version_written_by_an_assistant_waits_for_the_user(libs):
    source = first(libs, "formation")

    created = translations.create_version(
        libs,
        ("fr", source.id),
        "en",
        fields={"titre": "Master in computer science", "organisme": "University"},
        origin="assistant",
        pending=True,
    )

    assert created.holder["titre"] == "Master in computer science"
    assert suivi.entry(libs["en"], created.id)["statut"] == suivi.PENDING
    assert translations.versions_of(libs, "fr", source.id)["en"].state == translations.TO_CONFIRM


def test_a_second_version_in_the_same_language_is_refused(libs):
    source = first(libs, "projet")
    translations.create_version(libs, ("fr", source.id), "en")

    with pytest.raises(translations.TranslationError) as error:
        translations.create_version(libs, ("fr", source.id), "en")

    assert error.value.code == "conflict" and "déjà une version" in str(error.value)


def test_two_existing_items_are_linked_and_unlinked_without_touching_their_texts(libs):
    french = itemkinds.add(libs["fr"], "certification", {"titre": "Praticien du cloud", "organisme": "Éditeur"})
    english = itemkinds.add(libs["en"], "certification", {"titre": "Cloud practitioner", "organisme": "Provider"})
    before = copy.deepcopy((french.holder, english.holder))

    ref = translations.link(libs, ("fr", french.id), ("en", english.id))

    assert french.holder["ref"] == english.holder["ref"] == ref
    assert {k: v for k, v in english.holder.items() if k != "ref"} == before[1]
    assert translations.unlink(libs, "en", english.id) is True
    assert "ref" not in english.holder and french.holder["ref"] == ref
    assert translations.versions_of(libs, "fr", french.id) == {}
    assert translations.unlink(libs, "en", english.id) is False


def test_a_link_between_two_kinds_or_two_items_of_one_library_is_refused(libs):
    experience, formation = first(libs, "experience"), first(libs, "formation")
    other = itemkinds.add(libs["en"], "formation", {"titre": "Master"})

    with pytest.raises(translations.TranslationError, match="même genre"):
        translations.link(libs, ("fr", experience.id), ("en", other.id))
    with pytest.raises(translations.TranslationError, match="deux bibliothèques différentes"):
        translations.link(libs, ("fr", formation.id), ("fr", experience.id))
    with pytest.raises(translations.TranslationError, match="n’a pas de version"):
        translations.link(libs, ("fr", next(iter(first(libs, "experience").holder["missions"]))), ("en", other.id))


def test_linking_an_item_that_already_has_other_versions_needs_replace(libs):
    source = first(libs, "formation")
    existing = translations.create_version(libs, ("fr", source.id), "en")
    lonely = itemkinds.add(libs["en"], "formation", {"titre": "Another"})

    with pytest.raises(translations.TranslationError) as error:
        translations.link(libs, ("fr", source.id), ("en", lonely.id))
    assert error.value.code == "conflict" and "déjà une version" in str(error.value)
    assert existing.holder["ref"] == source.holder["ref"] and "ref" not in lonely.holder  # nothing changed

    translations.link(libs, ("fr", source.id), ("en", lonely.id), replace=True)
    assert translations.versions_of(libs, "fr", source.id)["en"].id == lonely.id
    assert "ref" not in existing.holder  # the former version is still there, its text untouched, but unlinked


def test_an_item_cannot_be_linked_to_a_third_one_with_another_ref(libs):
    one, two = first(libs, "projet"), itemkinds.add(libs["fr"], "projet", {"nom": "Second"})
    for item in (one, two):
        translations.create_version(libs, ("fr", item.id), "en")

    with pytest.raises(translations.TranslationError) as error:
        translations.link(libs, ("fr", one.id), ("en", translations.versions_of(libs, "fr", two.id)["en"].id))

    assert error.value.code == "conflict"


def test_new_refs_never_reuse_one_of_the_workspace(libs):
    one, two = first(libs, "experience"), first(libs, "formation")

    translations.create_version(libs, ("fr", one.id), "en")
    translations.create_version(libs, ("fr", two.id), "en")

    assert {one.holder["ref"], two.holder["ref"]} == {"tr-1", "tr-2"}
    assert translations.new_ref(libs) == "tr-3"


def test_a_doubtful_link_is_ignored_rather_than_guessed(libs):
    source = first(libs, "formation")
    created = translations.create_version(libs, ("fr", source.id), "en")
    twin = itemkinds.add(libs["en"], "formation", {"titre": "Second copy"})
    twin.holder["ref"] = source.holder["ref"]  # a hand-edited file: two English versions of one element

    assert translations.versions_of(libs, "fr", source.id) == {}
    assert translations.overview(libs, "fr", ["en"], {"formation"})[0].versions == {"en": None}
    assert created.holder["ref"] == twin.holder["ref"]  # and nothing was repaired


def test_the_summary_counts_what_is_missing_and_what_is_left_to_do(libs):
    rows = translations.overview(libs, "fr", ["en"])
    total = len(rows)
    one, two = first(libs, "experience"), first(libs, "formation")
    translations.create_version(libs, ("fr", one.id), "en")
    made = translations.create_version(libs, ("fr", two.id), "en")
    suivi.put(libs["en"], made.id, statut=suivi.PENDING, origine="assistant")

    counts = translations.summary(libs, "fr", ["en"])["en"]

    assert counts == {"missing": total - 2, "to_translate": 1, "to_confirm": 1}


def test_confirming_the_text_keeps_the_link(libs):
    source = first(libs, "competence")
    created = translations.create_version(libs, ("fr", source.id), "en")
    suivi.confirm(libs["en"], [created.id])

    version = translations.versions_of(libs, "fr", source.id)["en"]

    assert version.state == translations.OK
    assert [chip["texte"] for chip in created.holder["elements"]] == [
        chip["texte"] for chip in source.holder["elements"]
    ]


def test_a_copied_library_is_linked_item_by_item_and_marked(workspace):
    ws = libraries.duplicate(model.load_workspace(workspace), "fr", "en", "English")
    docs = copy.deepcopy(ws.libraries)

    linked = translations.link_copy(docs, "fr", "en")
    marked = translations.tag_for_translation(docs["en"], "fr")

    kinds = {found.kind.name for found in itemkinds.iter_items(docs["fr"]) if found.kind.name in translations.KINDS}
    assert linked == sum(1 for found in itemkinds.iter_items(docs["fr"]) if found.kind.name in translations.KINDS)
    assert marked and kinds
    assert all(row.versions["en"] is not None for row in translations.overview(docs, "fr", ["en"]))
    assert {row.versions["en"].state for row in translations.overview(docs, "fr", ["en"])} == {
        translations.TO_TRANSLATE
    }


def test_the_two_versions_can_be_read_side_by_side(libs):
    source = first(libs, "experience")
    created = translations.create_version(libs, ("fr", source.id), "en")
    created.holder["poste"] = "Developer"

    rows = {
        label: (left, right)
        for label, left, right in translations.comparison(libs, ("fr", source.id), ("en", created.id))
    }

    assert rows["Poste"] == (source.holder["poste"], "Developer")
    assert rows["Entreprise"][0] == rows["Entreprise"][1]
    assert rows["Missions"][0].startswith("• ")


def test_the_linked_libraries_stay_valid_and_the_link_survives_a_round_trip(workspace):
    ws = libraries.create_empty(model.load_workspace(workspace), "en", "English")
    docs = copy.deepcopy(ws.libraries)
    source = first(docs, "experience")
    translations.create_version(docs, ("fr", source.id), "en")
    profile = model.normalise_profile(model.compose(ws.common, docs["fr"]))

    assert profile["experiences"][0].get("ref") == source.holder["ref"] or source.holder["ref"] in str(profile)
    model.validate(profile, {})
    again = model.normalise_library(docs["en"], "en")
    assert (
        next(found for found in itemkinds.iter_items(again) if found.kind.name == "experience").holder["ref"] == "tr-1"
    )
