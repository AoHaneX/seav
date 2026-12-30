# Chantier — Refonte ergonomique et correspondances entre langues (2026-12-28)

Décisions : [ADR 0018](../decisions/0018-refonte-ergonomique-et-correspondances.md). Données : format 3, rien à migrer.

## Fait

- **Mise en page adaptative** : `ResponsiveGrid` (1 à 3 colonnes selon la largeur, pas de trou), cartes repliables
  (`Card(fold=True)`, `ItemCard`), `FitStack`. Appliqué à Accueil, Mon profil, Apparence (six cartes repliables, deux
  colonnes), Exports.
- **Navigation** : barre latérale réductible aux icônes (infobulles, Ctrl+B, mémorisée), en-têtes fins, barre du bas
  avec Enregistrer et Aperçu, menu Affichage.
- **Mon profil** : dix catégories en navigation verticale (liste en dessous de 860 px), bandeau des espaces
  « Informations communes / Français / English / Langues… », cartes d'éléments.
- **Langues** : nouvel espace = `fr` (principale, modifiable) + `en` vide, sans faux contenu ; langue d'écriture,
  langue d'interface et langues parlées distinguées dans les textes. Les espaces existants ne bougent pas.
- **Correspondances** (`ref` = clé de groupe) : pastilles par langue sur chaque carte, comparaison côte à côte,
  créer / lier / dissocier, carte de synthèse, « Créer les versions manquantes ». Copier une bibliothèque relie et
  marque « à traduire ». Jamais de traduction automatique ni de synchronisation.
- **MCP / API** : `translations.list|add|link|unlink` ; ReefKit Tools : `seav_search translations`,
  `seav_items add_translation|link|unlink`.
- **Autres pages** : Accueil (CV récents, « À vérifier » : à confirmer / à traduire, versions manquantes, contrôles
  bloquants), Exports en colonnes, Aperçu avec zoom (largeur, 50 à 200 %), aperçu à côté de la page (édition d'un CV et
  Apparence : redimensionnable, masquable, mémorisé).
- **Tests ajoutés** : `test_translations.py`, `test_translation_ui.py`, `test_side_preview.py`,
  `test_adaptive_layout.py`, `test_exports_layout.py`, nouveaux cas dans `test_api.py`, `test_home.py`,
  `test_preview.py`, `test_cv_library.py`, `test_blank_profile.py` ; 9 cas dans ReefKit-Tools (`test_seav.py`).

## Pas fait / à savoir

- L'éditeur d'un CV reste en une colonne (l'aperçu à côté est le second panneau) : pas de grille dans `CVEditor`.
- Les copies de bibliothèque faites **avant** cette version ne sont pas reliées rétroactivement (on ne devine pas) : lier
  à la main depuis la pastille « manquante ».
- Pas de correspondance par ressemblance de texte, ni de fusion de langues.
- La langue de l'interface reste le français (la seule disponible).
- Les « exemples » ont toujours leur propre bandeau sur l'Accueil (pas répétés dans « À vérifier »).
- Essais sur un vrai bureau (écrans HiDPI réels, plusieurs échelles Windows) non faits : captures hors écran à 900×600,
  1920×1080, 2560×1600 et échelle 1,5 seulement.
- Pas de commit, pas de publication, pas de tag.

## Vérifications (2026-12-28)

- SeaV : **1696 tests réussis** (suite complète), `ruff` et `mypy src` propres, `bandit` propre.
- ReefKit Tools : 264 tests réussis (hors e2e, qui demandent un SeaV réel).
- Exe reconstruit (`release/SeaV-v0.2.0-win64.zip`), auto-test « All checks passed ».
- Captures hors écran : 900×600, 1920×1080, 2560×1600, échelle 1,5.
- `pypdf` passé de 6.21.4 à 7.4.2 (contrainte `>=7.2,<8` dans `pyproject.toml`, CVE-2026-150312) : 208 tests qui lisent des PDF
  réussis, exe reconstruit, auto-test OK. La partie « paquet distribué » de `scripts/security.ps1` passe.
- Reste signalé par `pip-audit` sur l'environnement de développement : **Pillow 13.0.0** (CVE-2026-137940, aucun correctif
  publié ; Pillow ne sert qu'à fabriquer l'icône pendant la construction, il n'est pas dans l'application).
