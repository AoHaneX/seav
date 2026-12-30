# V3 E3 — Gestion des bibliothèques (2026-12-19)

Voir l'ADR 0014.

## Fait

- Sélecteur « Vous modifiez : … » dans Mon profil (clavier, noms accessibles), cartes « Commun » / « Propre à la bibliothèque X ».
- Toutes les bibliothèques en mémoire : changer de langue ne perd rien ; modifié, annuler / rétablir, brouillon, enregistrement et export couvrent tout.
- Fenêtre Bibliothèques (menu Fichier, bouton « Gérer les langues ») : créer (vide, copie, import Markdown, modèle de traduction), défaut, renommer, dupliquer, archiver / restaurer, supprimer avec contrôle (jamais le défaut ni la dernière, refus tant qu'un CV l'utilise, archivage proposé), exporter, importer.
- Fichier `bibliotheque-<code>.yaml` avec en-tête et empreinte, jamais écrasé, lecture défensive ; import en nouvelle bibliothèque ou remplacement (confirmation détaillée, une étape annulable, sauvegarde « avant import de bibliothèque »).
- En-tête du modèle de traduction lu par l'import (avertissement si la cible diffère) ; « Bibliothèque cible » toujours affichée.
- Pastille de langue sur les CV, CV des autres langues listés à part, avis pour une bibliothèque archivée.
- Fichiers supprimés copiés dans `backups/` à l'enregistrement.
- Tests : `tests/test_libraries.py` (purs) et `tests/test_library_ui.py` (fenêtre, hors écran).

## Pas fait

- Réaffectation d'un CV à une autre bibliothèque (supprimer les CV ou archiver) ; `ref` et correspondances (E6) ; choix de la langue au nouveau CV plus riche (E4) ; format de traduction avancé (E7).
- Aperçu et exports : seulement les CV de la bibliothèque modifiée.
- Un import Markdown annulé après création défait la création et laisse une entrée « rétablir ».
- Paquet Windows non reconstruit.

## Vérifié hors écran seulement

Tout : captures hors écran (police Segoe UI chargée à la main) à 1240x860 et 900x600, tests Qt hors écran. Aucun essai sur un vrai écran ni sur le vrai dossier de travail.

## Ce que l'utilisateur verra

Une ligne de sélection sous l'en-tête de Mon profil, un bouton « Gérer les langues… », une pastille de langue par CV, une carte « CV rédigés dans d'autres langues », et la fenêtre Bibliothèques avec ses actions. Les tailles réelles des textes peuvent différer légèrement des captures.
