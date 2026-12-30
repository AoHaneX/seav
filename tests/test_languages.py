"""Tests for structured CV languages and legacy migration."""

import copy
import unittest

import yaml

from seav.languages import migrate_profile_languages, normalize_languages, validate_languages


class LanguageTests(unittest.TestCase):
    def test_migrates_legacy_string_and_keeps_existing_language(self):
        languages = normalize_languages("Anglais C1 · Allemand A2")

        self.assertEqual(
            languages,
            [
                {"nom": "Français", "niveau": "langue maternelle"},
                {"nom": "Anglais", "niveau": "C1"},
                {"nom": "Allemand", "niveau": "A2"},
            ],
        )

    def test_migrates_concatenated_legacy_text_without_duplicate_english(self):
        languages = normalize_languages("Français- langue maternelle Anglais - B2 · English C1 · Italien A2")

        self.assertEqual(
            languages,
            [
                {"nom": "Français", "niveau": "langue maternelle"},
                {"nom": "Anglais", "niveau": "C1"},
                {"nom": "Italien", "niveau": "A2"},
            ],
        )

    def test_structured_languages_survive_yaml_reload(self):
        original = [
            {"nom": "Français", "niveau": "langue maternelle"},
            {"nom": "Anglais", "niveau": "C1"},
            {"nom": "Allemand", "niveau": "A2"},
        ]

        reloaded = yaml.safe_load(yaml.safe_dump({"langues": original}, allow_unicode=True))

        self.assertEqual(validate_languages(reloaded["langues"]), original)

    def test_structured_languages_remain_fully_editable(self):
        structured = [
            {"nom": "Français", "niveau": "langue maternelle"},
            {"nom": "Anglais", "niveau": "B2"},
        ]

        self.assertEqual(normalize_languages(structured), structured)

    def test_profile_migration_removes_only_stale_english_confirmation(self):
        profile = {
            "langues": "Anglais B2 · Allemand A2",
            "a_confirmer": [
                "Niveau d’anglais avant de l’ajouter",
                "Disponibilité en avril 2027",
            ],
        }

        migrate_profile_languages(profile)

        self.assertEqual(profile["langues"][1], {"nom": "Anglais", "niveau": "C1"})
        self.assertEqual(profile["a_confirmer"], ["Disponibilité en avril 2027"])

    def test_validation_rejects_duplicate_or_incomplete_rows(self):
        duplicate = [
            {"nom": "Anglais", "niveau": "C1"},
            {"nom": "English", "niveau": "B2"},
        ]
        incomplete = [{"nom": "Espagnol", "niveau": ""}]

        for value in (duplicate, incomplete):
            with self.assertRaises(ValueError):
                validate_languages(copy.deepcopy(value))


if __name__ == "__main__":
    unittest.main()
