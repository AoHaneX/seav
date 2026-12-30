# 0022 — Cible de remplissage, optimisation dans les deux sens et typographie par défaut

Date : 2026-12-30. Statut : adoptée. Format des données : **3** (inchangé, aucune migration : `apparence.densite.cible` et
`densite.colonne` sont facultatives, `densite.niveau` accepte les huitièmes d'échelon et l'échelle du texte monte à 160 % ; un CV
d'avant se charge sans changement). Rendu : les feuilles de style grossissent un peu les titres, les postes et les lignes de
détail, donc les empreintes de `test_render_golden` ont changé exprès.

## Contexte

L'optimiseur de l'ADR 0021 cherchait « la mise en page la plus aérée qui tient » : il serrait quand le CV débordait, mais ne
visait aucun remplissage. Mesuré sur de vrais PDF, les CV graphiques de TestSpace restaient à 58–77 % (Développeur Java
71 %, Backend Python 73 %, Généraliste 78 %), le CV complet avait une deuxième page à 18–24 %, et le texte courant ne
dépassait pas 7,7 pt. L'échelle de texte s'arrêtait à 125 %.

## Décisions

1. **Une cible de remplissage** (`densite.cible`, 60 à 98 %, défaut 90) : Aéré 80, Équilibré 90, Dense 95, ou un curseur.
   Elle se règle dans Apparence › Densité de la page et dans la fenêtre d'optimisation, et par `target_fill` dans l'API.
   Le CV est « bien rempli » quand sa dernière page (la colonne la plus pleine) est entre la cible et la cible + 1 point.
2. **L'échelon est fin** : −6 à +24 **par huitièmes** (`density.FINE`). Un échelon vaut 8 à 24 points de remplissage, trop
   pour viser 90 ± 2 ; un huitième en vaut 1 à 3, et la recherche garde le rang le plus proche de la cible
   (jusqu'à 3 points au-dessus, jamais au-delà de la feuille). Jusqu'à +6, les espaces, l'interligne et les marges grandissent ;
   au-delà, le texte seul grossit, jusqu'à 160 %. `optimize.readable_ceiling` borne le texte courant à 11 pt (taille du thème
   comprise) : au-delà, on dit au lieu d'agrandir (« ajoutez des éléments de la bibliothèque »).
3. **Dans les deux sens, sans toucher au contenu.** Trop vide : le texte et les espaces grossissent ; si les deux colonnes
   diffèrent d'au moins 6 points sur une page (graphique, densité d'origine), la colonne principale est rééquilibrée
   (`densite.colonne`, gardée seulement si la colonne la plus pleine baisse d'au moins 2 points). Trop plein : l'échelon descend
   jusqu'au plancher de lisibilité (`readable_floor`) ; si même lui ne rejoint pas la cible mais que le CV tient sur sa
   feuille (≤ 97 %), il reste **tel quel** et le message le dit (rien n'est dégradé pour quelques points) ; sinon `ok` est
   faux et des pistes sont données.
4. **`goal: auto`** : le plus petit nombre de pages qui se lit bien (une, puis deux, au plus `max_pages`), puis la dernière
   page est remplie à la cible. Les autres objectifs sont inchangés.
5. **Dire ce qui limite.** Quand le résultat reste sous la cible : le plafond de 11 pt, l'en-tête (la feuille refuse un
   en-tête coupé), ou un bloc entier qui passerait à la page suivante au huitième d'échelon suivant. Une recherche sur de vrais PDF
   n'est pas monotone à cause des sauts de page : on garde le plus haut échelon qui tient.
6. **Suggestions, jamais d'ajout silencieux.** `coverage.suggest` classe ce que la bibliothèque pourrait ajouter (missions des
   expériences imprimées, expériences, projets, pastilles, compétences, formations, certifications, puis le reste), estime la
   place en lignes et dit `fits` ; `coverage.select_args` donne les arguments de `document select` (`mode: add`). L'interface
   les liste décochées (« Ajouter la sélection et mesurer à nouveau ») ; l'API les rend dans `advice`. Rien n'est ajouté sans
   le oui de la personne.
7. **Retour en arrière** : après « Optimiser automatiquement », « Revenir aux réglages précédents » remet la densité et la
   limite de pages d'avant (`density.restore`), annulable avec Ctrl+Z ; côté API, `undo` liste les appels qui le font.
8. **Typographie par défaut** : titres de rubrique 9,4 pt (ATS 10,8), postes 13 pt, lignes de détail 6,9–7 pt ; les
   espaces de travail **neufs** démarrent à `--text-scale-visuel: 1.20` (texte courant 8,4 pt) ; un espace existant garde son
   `theme.css` (donnée de la personne), l'échelle de chaque CV reste la sienne. Plafond de l'échelle : 160 %.
9. **Bac à sable sans bureau.** Qt WebEngine s'arrête avec le code 2147483651 (0x80000003) quand le processus tourne dans un
   objet de tâche Windows qui interdit de créer un bureau (limite d'interface « DESKTOP ») : Chromium ne peut pas créer ses
   bureaux. Reproduit exactement ainsi ; ni l'environnement (TEMP, USERPROFILE…), ni l'absence de fenêtre, ni les exports en
   parallèle de CV différents ne le provoquent. `pdf_engine.environment_blocker` essaie de créer un bureau avant d'imprimer
   et, s'il est refusé, `EngineBlocked` / `MESSAGE_SANDBOX` disent la cause (erreur `internal`) au lieu de laisser le
   processus mourir. **Les protections de Chromium restent entières** (pas de `--no-sandbox`) ; la suite de tests saute alors
   les tests qui impriment.

10. **Un seul réglage de densité pour les deux formats** *(remplacé le même jour par l'[ADR 0023](0023-densite-propre-au-cv-ats.md) :
    l'ATS a désormais son propre échelon)*. `document.optimize` mesure donc **les deux formats par défaut** (le
   plus contraignant décide) : optimiser le seul CV graphique avait fait passer le CV ATS à deux pages, et l'export
   l'avait refusé (« dépasse 1 page »). Un format seul reste possible, la réponse dit alors (`warning`) que l'autre n'a pas été
   mesuré ; la fenêtre d'optimisation coche les deux.

## Conséquences

- Les CV déjà optimisés gardent leur `niveau` entier ; une optimisation refaite écrit des huitièmes.
- Les CV de TestSpace, cible 90 % (vrais PDF, mesures dans la note de chantier) : **le CV ATS** atteint 88–91 % sur 7 CV
  sur 9 ; **le CV graphique mesuré seul** atteint 90–91 % sur 6 sur 9 ; **les deux formats ensemble** (le défaut), le
  graphique n'atteint la cible que sur 1 CV sur 9 (Java lisible, 89 %) et finit à 71–85 % sur 5 autres, parce que le texte
  du CV ATS est plus gros et que son dernier cran qui tient arrive plus tôt (chiffres d'avant l'ADR 0023). Les CV presque vides sont limités par l'en-tête
  avant d'atteindre 11 pt et le disent ; le CV Intégral (2 pages) s'arrête à 77 % : un bloc passerait à la page suivante.
- **Limite principale, levée par l'ADR 0023** : une seule densité pour deux formats empêchait de remplir le graphique
  jusqu'à la cible quand l'ATS se serrait avant lui. Avec `densite.niveau_ats` (ADR 0023), les deux formats atteignent
  chacun leur cible (6 CV sur 9 à 90 % pour le graphique comme pour l'ATS, mesures dans la note de chantier).
- Autres limites : la recherche part de la mise en page actuelle et ne réorganise pas le contenu ; un CV dont un bloc long
  passe à la page suivante s'arrête sous la cible ; un espace de travail existant garde son `theme.css` (la nouvelle échelle
  de texte par défaut ne s'applique qu'aux espaces neufs).

## Suite

L’échelle par défaut de l’optimisation, le diagnostic local, `document.improve` et la fenêtre « Optimiser mon CV » sont repris par l’[ADR 0025](0025-echelle-typographique-diagnostic-et-autonomie-des-assistants.md).
