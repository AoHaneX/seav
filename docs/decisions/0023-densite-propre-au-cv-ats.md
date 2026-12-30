# 0023 — Une densité propre au CV ATS

Date : 2026-12-30. Statut : adoptée. Format des données : **3** (inchangé, aucune migration : `apparence.densite.niveau_ats`
est facultatif ; un CV d'avant se charge et s'imprime sans changement). Suite de l'ADR 0022 (point 10 et « limite
principale »).

## Contexte

Le CV graphique et le CV ATS partageaient un seul échelon de densité. Le texte de l'ATS est plus gros (8,8 pt contre 7,7 pt
sur TestSpace) : à échelon égal sa page est plus pleine, il atteint donc sa limite avant le graphique. Mesurées ensemble,
« le plus contraignant décide » laissait le CV graphique à 71–85 % sur 5 CV sur 9 (cible 90 %) ; mesuré seul il montait à
90 %, mais l'ATS débordait alors de sa page et l'export était refusé.

## Décisions

1. **`densite.niveau_ats`** : l'échelon du seul CV ATS, sur la même échelle (−6…+24, par huitièmes). Absent, l'ATS suit
   `niveau` (rien ne change pour un CV existant). Un `0` écrit est gardé : il veut dire « tel que dessiné », pas « partagé ».
   Il n'est lu que par le mode `automatique` (celui que l'optimiseur écrit) ; quitter ce mode le retire.
2. **Lecture** : `density.effective(bloc, "ats")`, relayé par `appearance_model.effective(bloc, fmt)` ; `appearance_model.plan`
   le demande quand la mise en page est « ats », `checks._scale` pour la taille du texte. Le graphique ne le lit jamais.
   L'aperçu, l'export, `document.fill` et l'optimiseur passent par ces mêmes fonctions : les chiffres restent les mêmes.
3. **Recherche en deux temps** (`optimize.LayoutSearch`) quand les deux formats sont demandés (le défaut) : d'abord le
   graphique (avec le rééquilibrage des colonnes), puis l'ATS sur son propre échelon, avec le graphique figé. Chaque format
   cherche **ses** pages (`auto` : le CV ATS peut en demander deux quand le graphique tient sur une) ; la limite de pages du CV
   prend la plus grande. Même cible, même plafond de texte (11 pt), même plancher de lisibilité, par format.
4. **Résultat** : `Outcome.rung` (graphique) et `Outcome.rung_ats` ; `after`/`before` donnent les deux formats ; le message
   dit chaque format (« Le CV graphique tient… », « Le CV ATS tient… ») ; `density.apply` écrit les deux, `undo` les retire
   ensemble. Si l'ATS ne tient pas, rien n'est écrit et le message nomme le CV ATS.
5. **Un seul format demandé** : seul l'échelon du format mesuré change ; l'autre garde le sien, relu par
   `density.rung_of` (niveau partagé figé dans `niveau_ats` pour l'ATS, `niveau` conservé pour le graphique) et reste
   signalé comme non mesuré (`warning`). Pas de passe supplémentaire. Une densité personnalisée, ou une autre famille
   d'échelons (lisibilité), ne permet pas de relire l'échelon : l'autre format suit alors l'échelon écrit.
   *Correction du contre-audit (F1, 2026-12-30) : avant, optimiser un seul format réécrivait le niveau partagé et
   déplaçait l'autre format sans le dire.*
6. **Interface** : la carte « Densité de la page » dit que le CV ATS a son propre niveau et lequel ; le curseur de niveau
   règle le graphique, « Revenir à la densité d'origine » retire les deux.

## Conséquences

- Mesures sur de vrais PDF (cible 90 %, `goal: auto`, les deux formats, copie jetable de TestSpace) : le graphique atteint
  90–91 % sur 6 CV sur 9 (Intermédiaire, Java, Java lisible, CV complet, Généraliste, Backend), comme lorsqu'il est mesuré
  seul, et l'ATS 88–91 % sur 7 sur 9, dans la même passe. Avant l'ADR : graphique 71–85 % sur cinq d'entre eux (Généraliste
  71 %, Java 78 %). Exemple, Développeur Java : graphique +3,625, ATS +2 ; scénario « une page, 92 % » : graphique 93 %,
  ATS 92 %, export relu identique, `undo` rend 71 % / 84 %.
- Deux recherches se suivent : 17 à 20 impressions au lieu de 8 à 10, environ 13 s par CV sur cette machine ; aucune
  impression en parallèle.
- Un CV dont l'ATS a un niveau propre et que l'on repasse en `compact`/`aere`/`personnalise` à la main perd ce niveau :
  ces modes n'ont pas d'échelon.
- Limite : deux niveaux, pas deux jeux complets de réglages (colonnes, marges, interligne personnalisés restent partagés).

*Voir aussi l'[ADR 0024](0024-bibliotheque-de-themes.md) : un thème enregistre la cible de remplissage mais jamais l'échelon (`niveau`, `niveau_ats`) mesuré sur un CV.*

## Suite

L’échelle par défaut de l’optimisation, le diagnostic local, `document.improve` et la fenêtre « Optimiser mon CV » sont repris par l’[ADR 0025](0025-echelle-typographique-diagnostic-et-autonomie-des-assistants.md).
