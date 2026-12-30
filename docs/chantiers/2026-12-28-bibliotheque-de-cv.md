# Chantier — Mes CV devient une bibliothèque de CV (2026-12-28)

Décisions : [ADR 0017](../decisions/0017-bibliotheque-de-cv.md). Mode d'emploi assistants : [api-assistants.md](../api-assistants.md).

## Fait

- **Page Mes CV refaite** : barre d'outils (Nouveau CV, recherche accents/casse/ordre des mots, tri, bascule liste / grille),
  filtres (type, provenance, langue si plusieurs, format, qualité), compteur « n sur N CV » et bouton « Effacer les filtres » ;
  **liste** compacte (qualité, nom, intitulé en colonne, étiquettes) et **grille** de cartes A4 avec vraie miniature, marque
  de qualité dans le coin (infobulle : les problèmes, bloquants d'abord) et étiquettes sous le nom.
- **Sélection** : clic, Ctrl, Maj, double-clic, flèches, Maj+flèches, Home/End, Ctrl+A, Espace, Échap, F2, Entrée, Suppr ;
  contour cyan, barre d'actions qui apparaît à la sélection (renvoie à la ligne dans une fenêtre étroite), menu contextuel
  avec les mêmes actions. **Glisser-déposer** d'un CV ou d'un groupe (trait de dépôt, défilement aux bords), Alt+Haut /
  Alt+Bas pour un groupe ; seulement quand ce qu'on voit est l'ordre manuel (sinon l'indication le dit).
- **Types et provenance** : `type` (référence / unique), `provenance` (assistant), `cree` ; étiquettes « Unique » (cuivre) et
  « IA » (violet), harmonisées avec « Graphique », « ATS » et la langue (même hauteur 20 px, même forme). Les CV d'avant :
  référence, sans provenance, fichiers inchangés (test : un enregistrement n'ajoute aucune clé).
- **Persistance** : vue, tri et ordre manuel (`reglages.json`, `bibliotheque_cv`) ; `set_autosave` écrasait tout le fichier
  de réglages : corrigé (réglages fusionnés).
- **Miniatures** : `thumbnails.py`, une page web cachée, une image à la fois, cache disque hors de l'espace de travail,
  en pause hors écran et pendant un export, jamais redessinées (empreinte), l'ancienne vignette reste jusqu'à la nouvelle.
- **Suppression groupée** : une confirmation qui liste les CV et prévient pour les CV de référence, réelle à
  l'enregistrement après sauvegarde, Ctrl+Z ramène exactement ces CV (l'étape d'historique est validée avant), le dernier CV
  de l'espace n'est jamais supprimé ; duplication groupée (garde le type, pas la provenance) ; changement de type groupé.
- **API / MCP** : `document.create` (`type`, marque `assistant` + date), `document.list` (filtres `type`, `provenance` ;
  `created`), `document.set` (`type`), **`document.delete_unique`** (aperçu puis `confirm`, uniques seulement, jamais le
  dernier CV, jamais le profil). Connecteur ReefKit Tools mis à jour (action `delete_unique`, champs `type`, `provenance`,
  `cvs`), docs `connectors.md`, `cli.md`, `security.md`, `CHANGELOG.md`.
- **Tests** : `test_cv_library.py`, `test_cv_library_ui.py` (20), `test_thumbnails.py` (dont une vraie miniature), ajouts à
  `test_api.py` (+5, dont les opérations `list`, `rename`, `delete`, `set` qui n'avaient pas de test), `test_cv_manager.py`,
  `test_model.py`, `test_data_safety.py` ; anciens tests de la liste réécrits pour les tuiles. Côté Tools : `test_seav.py`
  (+9), 255 réussis.

## Pas fait / à savoir

- **Exécutable pas reconstruit pour cette version** : un `SeaV.exe` ouvert dans `dist\SeaV` bloquait la construction
  (fermer SeaV puis relancer `scripts\build_windows.ps1 -SkipInstaller`). Le ZIP de `release\` date d'avant ce chantier.
- **Rien commité, rien publié.** Pas d'essai avec un assistant réel ; `tests/e2e/test_seav_real.py` (Tools) non relancé.
- L'état de qualité de la bibliothèque vient des contrôles **sans impression** (la mesure de la mise en page n'existe que
  pour les CV déjà passés dans l'aperçu).
- Le glisser-déposer réel à la souris n'est pas testé automatiquement (le dépôt, lui, l'est) ; l'aperçu visuel de la grille
  à très grand nombre de CV (centaines) n'a pas été mesuré.
- Fenêtre 900×600 avec une sélection : la barre d'outils et la barre d'actions (sur plusieurs lignes) prennent presque
  toute la hauteur, c'est donc la page entière qui défile ; les CV n'apparaissent qu'en bas. Pas de version « icônes seules ».
- `document.create` marque toute création par l'API comme « assistant » (l'enveloppe n'identifie pas le client).
- Le champ `max_pages` du connecteur accepte 1 à 10, SeaV 1 à 5 (écart d'avant ce chantier, non corrigé).
