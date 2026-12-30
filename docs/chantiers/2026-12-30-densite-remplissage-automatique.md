# 2026-12-30 — Densité et remplissage automatique

Décisions : [ADR 0022](../decisions/0022-cible-de-remplissage-et-typographie.md). Rien n'est publié ni versionné
(0.2.0 locale, pas de dépôt).

## Fait

- **Typographie par défaut** : titres de rubrique 9,4 pt (ATS 10,8), postes 13 pt, lignes de détail 6,9–7 pt ; espaces de
  travail neufs à `--text-scale-visuel: 1.20` (texte courant 8,4 pt) ; échelle maximale de 125 à **160 %**.
- **Cible de remplissage** (`apparence.densite.cible`, 60–98 %, défaut 90) : Aéré 80, Équilibré 90, Dense 95, Personnalisé
  (curseur), dans Apparence › Densité et dans la fenêtre d'optimisation ; `target_fill` dans l'API et le connecteur.
- **Optimisation dans les deux sens** : échelon par huitièmes (−6…+24), recherche sur de vrais PDF, rééquilibrage des deux
  colonnes, objectif `auto` (le moins de pages qui se lit bien, puis dernière page à la cible), plafond de 11 pt pour le texte
  courant, causes dites quand le résultat reste sous la cible (plafond, en-tête, bloc qui passerait à la page suivante).
  Jamais un mot touché.
- **Retour en arrière** : « Revenir aux réglages précédents » (Ctrl+Z aussi) ; `undo` côté API.
- **Suggestions** (`coverage.suggest`) : missions, expériences, projets, compétences, formations, certifications que la
  bibliothèque pourrait ajouter, classées, avec la place estimée ; listées décochées, ajoutées seulement sur le oui de la
  personne (« Ajouter la sélection et mesurer à nouveau », ou `document select` avec les arguments rendus dans `advice`).
- **Rapport** : colonne principale / latérale, pages, espace restant, avant et après.
- **API / connecteur** : `document.optimize` gagne `target_fill`, `priority` (`equilibre`|`lisibilite`), `advice`, le but
  `auto` ; **les deux formats sont mesurés par défaut** ; connecteur à jour (120 tests).
- **Une densité par format** ([ADR 0023](../decisions/0023-densite-propre-au-cv-ats.md)) : `densite.niveau_ats` (facultatif,
  absent = l'ATS suit `niveau`). Avec les deux formats, l'optimiseur cherche le graphique puis l'ATS, chacun sur son
  échelon et avec ses pages ; `rung` et `rung_ats` dans la réponse, `undo` retire les deux, la carte Densité le dit.
- **Diagnostic du code 2147483651 (0x80000003)** : Qt WebEngine meurt quand le processus tourne dans un objet de tâche
  Windows qui interdit les bureaux (limite d'interface `DESKTOP`) ; reproduit avec un objet de tâche (SC/crash/job2.py).
  `pdf_engine.environment_blocker` le détecte avant d'imprimer et l'erreur `internal` dit la cause ; les tests qui impriment
  sont sautés dans ce cas. **Aucune protection de Chromium n'est désactivée.**

## Avant / après (CV du TestSpace, vrais PDF, cible 90 %)

Pages · remplissage de la dernière page (colonne la plus pleine). « Avant » : ancien code. « Un échelon » : nouveau code,
les deux formats mesurés avec **un échelon partagé** (première livraison, ADR 0022). « Un échelon par format » :
`densite.niveau_ats` (ADR 0023, la livraison finale). Tout en `goal: auto`, cible 90.

| CV | Graphique avant | Graphique, un échelon | **Graphique, par format** | ATS avant | ATS, un échelon | **ATS, par format** | Échelons graphique / ATS |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 01 Vide | 1 · 0 % | 1 · 0 % | refusé (CV vide) | 1 · 8 % | 1 · 13 % | refusé (CV vide) | — |
| 02 Minimal | 1 · 14 % | 1 · 24 % | 1 · 24 % | 1 · 22 % | 1 · 36 % | 1 · 36 % | +12,375 / +11,375 |
| 03 Intermédiaire | 1 · 58 % | 1 · 85 % | **1 · 90 %** | 1 · 66 % | 1 · 91 % | 1 · 91 % | +8,5 / +5,25 |
| Développeur Java | 1 · 70 % | 1 · 78 % | **1 · 90 %** | 1 · 83 % | 1 · 90 % | 1 · 90 % | +3,625 / +2 |
| 04 Java lisible | 1 · 86 % | 1 · 89 % | **1 · 91 %** | 1 · 90 % | 1 · 91 % | 1 · 91 % | +0,5 / 0 |
| 05 Intégral | 2 · 51 % | 2 · 51 % | 2 · 77 % | 2 · 87 % | 2 · 88 % | 2 · 88 % | +3,5 / −0,375 |
| CV complet — Référence | 2 · 18 % | 2 · 84 % | **2 · 90 %** | 2 · 35 % | 2 · 90 % | 2 · 90 % | +10 / +6,25 |
| Généraliste (mon-cv) | 1 · 77 % | 1 · 71 % | **1 · 90 %** | 1 · 96 % | 1 · 91 % | 1 · 91 % | +2,75 / −2,875 |
| Backend Python | 1 · 71 % | 1 · 73 % | **1 · 90 %** | 1 · 89 % | 1 · 91 % | 1 · 91 % | +3,5 / +0,25 |

Lecture : les nouvelles feuilles de style gagnent 1–7 points à elles seules (Java lisible 86 → 89, CV complet 18 → 24). Avec
un échelon par format, **le graphique atteint 90–91 % sur 6 CV sur 9 et l'ATS 88–91 % sur 7 sur 9 dans la même passe**.
Le Généraliste, qui reculait avec un échelon partagé (78 → 71 %, l'ATS à 97 % ayant été desserré), monte à 90 % : le
graphique va à +2,75 et l'ATS reste à −2,875. Les écarts d'échelon (3,625 contre 2 pour Java) sont exactement la limite
qu'un échelon partagé imposait. Le coût : 17 à 20 impressions par CV au lieu de 8 à 10 (environ 13 s par CV ici).

Limités par autre chose : 01 Vide n'a rien à mettre en page (refusé, dit) ; 02 Minimal est borné par son en-tête
(« L'en-tête ne supporte pas un texte plus grand ») et par le plafond de 11 pt de l'ATS ; 05 Intégral graphique s'arrête à
77 % car un bloc passerait à la page suivante (66 mm restants).

### Scénario du cahier des charges (API, Développeur Java)

`document.optimize` : une page, `target_fill: 92`, `priority: lisibilite`, `advice: true`, deux formats par défaut.
Résultat : graphique à +2,125 (texte 8,2 pt au lieu de 7,7), ATS à +0,875 (9,0 pt au lieu de 8,8) ; **graphique 71 → 93 %**
(17 mm restants), **ATS 84 → 92 %** (23 mm). `document.fill` du CV enregistré = mêmes chiffres ; `export.pdf` relu :
graphique 1 page, 467 mots, 93 % ; ATS 1 page, 503 mots, 92 % (identique à l'optimiseur : même moteur d'impression pour
l'aperçu, l'export et l'optimiseur). `undo` rend les 71 / 84 %. `advice` classe les ajouts possibles (missions de
l'expérience imprimée d'abord, `fits`, arguments `select`).

## Pas fait / limites

- **Un seul format demandé** (`formats: ["graphique"]` ou ATS décoché) : seul son échelon bouge, l'autre garde le sien
  (`density.rung_of`), mais n'est pas mesuré et peut dépasser sa page (export refusé) ; la réponse porte `warning`. Avec
  une densité personnalisée ou une autre famille d'échelons, l'autre format suit l'échelon écrit. Les deux formats sont
  le défaut.
- **Deux niveaux, pas deux jeux de réglages** : colonnes, marges et réglages personnalisés restent partagés (ADR 0023).
- Un espace de travail existant garde son `theme.css` : le texte par défaut plus gros ne vaut que pour les espaces neufs
  (les feuilles de style plus grosses valent partout). TestSpace est à 1,10 : texte courant 7,7 pt graphique / 8,8 pt ATS.
- 10–11 pt seulement quand le contenu et l'en-tête le permettent.
- Deux exports du même CV lancés en parallèle peuvent encore se marcher dessus (préexistant, non corrigé).
- Non essayé : un vrai assistant branché au connecteur, un bureau HiDPI, l'installeur.

## Vérification (2026-12-30)

- `scripts/check.ps1` : ruff, format, mypy (86 fichiers) et **1 980 tests réussis** (relancé après les corrections du contre-audit ; 1 976 avant, 1 970 avant la densité par format), dont les tests lents qui impriment de
  vrais PDF. Une première passe avait 4 échecs, tous des attentes de test périmées par la typographie (feuille `blank`
  en 1.20 et en LF, tailles de police épinglées, plafond d'échelle) : corrigés, le `theme.css` du modèle vierge garde le
  CRLF du reste, la démonstration reste à 1.10.
- Corrections du contre-audit (C3 curseur de colonne en mm entiers, F1 échelon d'un seul format, F3 plancher de
  lisibilité selon la famille d'échelons) : un test chacun, suite complète relancée (1 980 réussis), exe reconstruit et `--self-test` OK. Restent consignés, non
  corrigés : F2, F4–F8, C1, C2, C4, C5, C9, C12, T1, T2 (P3).
- `scripts/security.ps1` : seul échec connu, Pillow 13.0.0 (CVE-2026-137940) ; dépendances de l'application sans faille.
- Suite entière dans un objet de tâche qui interdit les bureaux (le cas du code 0x80000003) : 1 875 réussis, 93 sautés
  avec la cause dite, 0 échec propre à SeaV (deux « échecs » d'outillage : un test d'objet de tâche imbriqué, désormais
  sauté, et `test_main` faussé par `PYTHONIOENCODING=utf-8` du pilote d'essai).
- Exe reconstruit après la densité par format (`build_windows.ps1 -SkipInstaller`) et `SeaV.exe --self-test` : OK. Rien
  n'est publié. La suite dans l'objet de tâche sans bureau n'a pas été relancée depuis (rien de ce code n'y change).
- Connecteur ReefKit Tools : `tests/test_seav.py` 120 réussis (relancé après la mise à jour des descriptions).
