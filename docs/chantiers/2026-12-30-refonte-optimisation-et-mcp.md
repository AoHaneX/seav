# Refonte de l'optimisation et autonomie des agents MCP — 2026-12-30

Chantier SeaV 0.2.0 (version inchangée, rien commité, rien publié, catalogue public intact). Décision : [ADR 0025](../decisions/0025-echelle-typographique-diagnostic-et-autonomie-des-assistants.md).

## Fait

- **Fenêtre « Optimiser mon CV »** refondue : analyse lancée à l'ouverture (barre, mesure en cours, « Arrêter l'analyse »),
  état actuel (phrase « Votre CV est rempli à N % », jauge, problèmes), quatre cartes d'objectif, tableau avant/après sur
  mesures réelles (remplissage, taille du texte, pages, contenu supprimé), « Compléter mon CV », paramètres avancés repliés
  (objectif précis, remplissage visé, priorité, formats), Annuler / Voir l'aperçu / Appliquer les améliorations, message
  « déjà bien équilibré ». Un nouveau choix annule la recherche inutile ; un résultat trouvé n'est pas recalculé.
- **Aperçu avant/après** avec le moteur réel : par format, côte à côte ou l'un après l'autre, zoom partagé.
- **Échelle typographique** par défaut (le texte d'abord, espaces plafonnés) ; ancienne échelle gardée (`priority: espaces`).
- **Remplissage** par colonne, par page et pondéré ; **diagnostic local** (`diagnose.py`) commun à la fenêtre, à l'API et au MCP.
- **API / MCP** : `document.diagnose`, `suggest`, `improve` (3 niveaux, itérations bornées, détection d'absence de progrès et
  de régression, sauvegarde, conflit, confirmation), `restore`, `verify` (PDF réel), `render` (PNG), `compare` étendu ;
  réponses compactes (`detail`, `compact`). Connecteur ReefKit Tools : mêmes actions dans `seav_document`.
- **Tests** : tests de diagnostic, d'API (dont 2 sur PDF réels), de recherche, de fenêtre (17), du connecteur (168) et un
  essai de bout en bout par session MCP réelle ; 10 scénarios MCP rejoués sur une copie isolée du TestSpace.
- Documentation : `docs/api-assistants.md`, `docs/connectors.md` et `docs/mcp.md` (ReefKit Tools), ADR 0025.
- **En-tête graphique** : exclu de l'échelle de texte de la densité et de son interligne (`engine.scale_font_sizes(header_scale)`, `_spacing_css`).

## Pas fait / limites

- **Plafond du texte graphique levé en fin de chantier** : l'en-tête (bande de 50 mm) coupait ses liens dès +6 % de texte et
  bloquait le texte du corps vers 8,9 pt ; il ne grossit plus avec la densité et garde son interligne (ADR 0025, décision 10).
  Résultat : 89–91 % de remplissage atteint sur 10 CV sur 12 (texte jusqu'à 10,3 pt, espaces ≤ 146 % ; ancienne échelle : jusqu'à
  240 %). Un CV graphique très court (test-02-minimal) s'arrête à 27 % : plus rien à agrandir (11 pt, espaces 160 %), il faut du contenu.
- Réglages avancés non faits comme commandes : taille minimale/maximale du texte, marges, interligne, espacement des
  rubriques, équilibre des colonnes. Défilement synchronisé des deux aperçus : seul le zoom l'est.
- `verify` ne voit pas les chevauchements, les titres orphelins ni l'écart aperçu/PDF (même moteur) : dit dans `not_checked`.
- Non essayé : la fenêtre sur un vrai bureau Windows HiDPI et avec la souris (essais hors écran seulement) ; un vrai assistant
  branché sur le connecteur.
- Pas de nouvel exécutable installateur : seul l'exécutable portable est reconstruit.

## Mesures (copie isolée du TestSpace, jamais Documents\SeaV)

| CV (graphique / ATS) | Avant | Ancienne échelle (`priority: espaces`) | Nouvelle échelle, en-tête plafonné | **Nouvelle échelle, en-tête libéré** | Durée |
|---|---|---|---|---|---|
| test-01-vide | 0 / 8 % · 8.4 / 8.8 pt · 100 / 100 % | 0 / 8 % · 8.4 / 8.8 pt · 100 / 100 % | 0 / 8 % · 8.4 / 8.8 pt · 100 / 100 % | **0 / 8 % · 8.4 / 8.8 pt · 100 / 100 %** | 2 s / 2 s |
| test-02-minimal | 15 / 22 % · 8.4 / 8.8 pt · 100 / 100 % | 24 / 36 % · 9.82 / 10.99 pt · 240 / 240 % | 16 / 34 % · 8.89 / 10.96 pt · 103 / 151 % | **27 / 34 % · 11.0 / 10.96 pt · 160 / 151 %** | 12 s / 11 s |
| test-03-intermediaire | 66 / 67 % · 8.4 / 8.8 pt · 100 / 100 % | 91 / 91 % · 9.14 / 9.46 pt · 240 / 240 % | 68 / 91 % · 8.89 / 10.23 pt · 103 / 130 % | **91 / 91 % · 10.32 / 10.23 pt · 146 / 130 %** | 13 s / 12 s |
| developpeur-java | 81 / 84 % · 8.4 / 8.8 pt · 100 / 100 % | 91 / 90 % · 8.4 / 8.8 pt · 205 / 170 % | 88 / 90 % · 8.89 / 9.21 pt · 103 / 100 % | **90 / 90 % · 9.04 / 9.21 pt · 108 / 100 %** | 13 s / 13 s |
| test-04-java-lisible | 89 / 91 % · 8.75 / 8.8 pt · 100 / 100 % | 91 / 91 % · 8.75 / 8.8 pt · 118 / 100 % | 91 / 91 % · 8.86 / 8.8 pt · 100 / 100 % | **91 / 91 % · 8.86 / 8.8 pt · 100 / 100 %** | 13 s / 11 s |
| test-05-integral | 69 / 92 % · 8.4 / 8.8 pt · 100 / 100 % | 79 / 88 % · 8.4 / 8.8 pt · 192 / 95 % | 76 / 88 % · 8.89 / 8.8 pt · 103 / 95 % | **79 / 88 % · 8.99 / 8.8 pt · 106 / 95 %** | 14 s / 14 s |
| cv-complet-reference | 36 / 36 % · 8.4 / 8.8 pt · 100 / 100 % | 90 / 90 % · 9.32 / 9.74 pt · 240 / 240 % | 60 / 90 % · 8.89 / 10.45 pt · 103 / 136 % | **91 / 90 % · 10.16 / 10.45 pt · 142 / 136 %** | 16 s / 14 s |
| mon-cv | 91 / 97 % · 8.4 / 8.8 pt · 100 / 100 % | 91 / 91 % · 8.4 / 8.8 pt · 104 / 60 % | 91 / 91 % · 8.4 / 8.8 pt · 100 / 60 % | **91 / 91 % · 8.4 / 8.8 pt · 100 / 60 %** | 15 s / 13 s |
| backend-python | 80 / 90 % · 8.4 / 8.8 pt · 100 / 100 % | 91 / 91 % · 8.4 / 8.8 pt · 188 / 109 % | 89 / 91 % · 8.89 / 8.85 pt · 103 / 100 % | **89 / 91 % · 8.89 / 8.85 pt · 103 / 100 %** | 12 s / 12 s |
| backend-en | 70 / 83 % · 8.4 / 8.8 pt · 100 / 100 % | 90 / 90 % · 8.58 / 8.8 pt · 227 / 170 % | 79 / 91 % · 8.89 / 9.31 pt · 103 / 103 % | **90 / 91 % · 9.63 / 9.31 pt · 126 / 103 %** | 13 s / 11 s |
| logiciel | 82 / 90 % · 8.4 / 8.8 pt · 100 / 100 % | 91 / 91 % · 8.4 / 8.8 pt · 174 / 113 % | 91 / 90 % · 8.84 / 8.85 pt · 102 / 100 % | **91 / 90 % · 8.84 / 8.85 pt · 102 / 100 %** | 14 s / 12 s |
| web | 78 / 82 % · 8.4 / 8.8 pt · 100 / 100 % | 91 / 91 % · 8.5 / 8.8 pt · 218 / 174 % | 84 / 91 % · 8.89 / 9.36 pt · 103 / 104 % | **91 / 91 % · 9.28 / 9.36 pt · 115 / 104 %** | 13 s / 12 s |
| telus-qa | 66 / 77 % · 8.4 / 8.8 pt · 100 / 100 % | 91 / 90 % · 8.75 / 8.87 pt · 240 / 214 % | 73 / 90 % · 8.89 / 9.62 pt · 103 / 112 % | **91 / 90 % · 9.87 / 9.62 pt · 133 / 112 %** | 13 s / 12 s |

Chaque case : remplissage · taille du texte · espaces (100 % = feuille d'origine). Durée moyenne par CV : 13.6 s (ancienne) / 12.5 s (nouvelle libérée).

## Scénarios MCP (session réelle, copie isolée)

Les dix scénarios passent en 4 min 08 (24 appels d’outils au total, 0 erreur) : CV Java vide enrichi, enrichissement automatique,
CV surchargé pour un poste Python, offre sous thème Bubble sur une page, retouche sans toucher à la bannière, audit des 22 CV,
correction autonome de « Généraliste », comparaison Python / Généraliste, version anglaise, création complète avec les deux PDF
vérifiés (`validated: true`).

Taille des réponses (≈ 3,5 signes par jeton) : audit des 22 CV 3 700 jetons en `ids` compact, 8 200 en `summary`,
19 700 en `full` (−81 %) ; un seul CV : 190 jetons en `ids` compact contre 930 en `full`.
