# 0027 — Architecture AI-first : confiance, validation, génération autonome d'un CV

Date : 2026-12-31. Statut : adoptée. Format des données : **3** (inchangé : les nouveaux champs de `suivi` sont facultatifs,
un ancien fichier se lit tel quel). Suite des ADR 0025 et 0026.

## Contexte

SeaV doit se laisser piloter de bout en bout par un assistant : la personne nourrit sa bibliothèque une fois, puis donne
une offre d'emploi à son IA et obtient un CV complet, honnête et bien mis en page. Les essais montraient trois freins :
tout ce qu'un assistant importait restait « à confirmer » (même le CV que la personne venait de fournir), une offre sur un
CV vierge ne trouvait rien tant que les groupes de compétences n'étaient pas sélectionnés, et l'intitulé du CV (« Développeur
Java ») pesait dans le classement d'une offre FastAPI.

## Décisions

1. **Niveaux de confiance et provenance.** Chaque élément de la bibliothèque garde, dans `suivi`, un `confiance`
   (`utilisateur`, `cv_fourni`, `document`, `dit_a_l_ia`, `reformulation`, `deduit`, `incertain`), son `origine`, sa
   `source`, sa date, un `lot` (import ou ajout, `lot-AAAAMMJJ-xxxxxx`), `valide_par` (`automatique`, `utilisateur`,
   `reevaluation`) et, le cas échéant, un `lot_validation` et des `conflit` (au plus cinq). Rien de ceci n'est requis.
2. **Trois modes de validation** (réglage « Génération avec une IA », `autonomy.validation`, défaut `automatic`) : `automatic`
   rend utilisables tout de suite `utilisateur`, `cv_fourni`, `document`, `dit_a_l_ia` et `reformulation` ; `assisted`
   seulement `utilisateur`, `cv_fourni`, `dit_a_l_ia` ; `strict` rien. **Quel que soit le mode, ce que le moteur juge douteux
   (expérience sans période) et ce que l'assistant déclare incertain (`uncertain`) attend** ; une déduction (`deduit`,
   `incertain`) n'est jamais un fait. `items.add` sans `trust` reste `deduit` (comportement d'avant). La personne qui
   importe son propre CV n'a pas de deuxième validation à faire ; elle lit « N informations importées, M utilisables
   immédiatement, K à vérifier ».
3. **Rien ne se perd, tout se défait.** `import.apply` garde une valeur qui en contredit une autre à côté de l'ancienne
   (avec sa source) au lieu de l'écraser ; `items.resolve` tranche (`keep` existing | imported, `confirm` pour imported).
   `items.undo` reprend un import ou un ajout (ses éléments sont supprimés, une copie reste dans les sauvegardes,
   `confirm`) ou une confirmation groupée (ses éléments attendent de nouveau). `items.confirm` accepte un groupe
   (`source`, `lot`, `origin`, `kinds`, `trust`) : sans `confirm` il montre le groupe. `items.reassess` relit ce qui attend
   contre les documents d'origine fournis (`sources`) : seul ce qu'ils disent mot pour mot devient utilisable ; **sans
   documents rien n'est déclaré vérifié** (`verified: false`). `items.review` résume ce qui attend, par source.
4. **Recherche dans toute la bibliothèque, pertinence de l'offre séparée du titre.** `coverage.suggest` évalue aussi les
   missions, pastilles et sous-éléments dont le parent n'est pas sélectionné (le parent est alors ajouté avec le choix) ;
   avec une offre, seuls les concepts de l'offre pèsent dans le score (le titre du CV est dit à part, jamais compté) ;
   `offer_relevance`, `transferable_relevance` et `complementarity` (0–100) expliquent chaque ligne.
5. **Génération autonome.** `document.plan` (lecture) et `document.generate` (écriture) : cinq niveaux (correspondances
   directes, compétences transférables nommées comme telles, expériences structurantes avec leurs quatre premières
   missions, projets, compléments) ; six stratégies (équilibrée par défaut, très ciblée, valorisation du parcours,
   technique, généraliste, personnalisée) ; remplissage visé 92 % (85–97 %, seuil d'enrichissement 80 %), une page
   préférée, deux possibles. Un CV **unique** est toujours créé : ni le profil ni les CV de référence ne sont touchés.
   L'optimisation réutilise la boucle d'ADR 0025 (limite d'itérations, détection de stagnation et de régression, garde le
   meilleur état). **Sans moteur PDF** le CV est fabriqué et jugé sur son contenu, la mise en page vaut `unavailable`, une
   estimation est donnée à titre indicatif (`composition_estimate`, jamais `layout_estimation`) et rien n'est retiré faute
   de mesure. La réponse dit `status` (`ready`, `ready_unmeasured`, `needs_attention`), `missing_skills`, les éléments à
   confirmer affichés et les recommandations.
6. **Réglages persistants « Génération avec une IA »** (`reglages.json`, clé `generation`, seules les différences avec les
   défauts sont stockées) : langue, thème, formats, pages, remplissage, stratégie, priorité, niveau de détail, ce qu'il faut
   inclure, ton éditorial (reformulation permise, texte préservé), autonomie (validation, CV de candidature, enrichissement,
   mise en page, vérification avant export, thème préféré, deux formats) et une consigne libre de 1 000 caractères au plus
   **qui ne passe jamais avant une permission, une règle de sécurité ou une restriction de dossier**. `prefs.get` / `prefs.set`
   (`dry_run` pour prévisualiser, `reset`), fenêtre « Génération avec une IA… » du menu Fichier.
7. **Économie d'appels.** `library.index` : toute la bibliothèque en lignes `[id, étiquette, drapeaux]` (`?` attend, `!`
   contradiction, `a` archivé), `depth: 1` ajoute les enfants, `since_revision` ne rend que `added | removed | changed` (ou
   `unchanged`) ; un seul `document.generate` remplace les allers-retours de sélection.
8. **Instructions métier côté assistant, appliquées aussi côté moteur.** `status.get` donne les règles (`rules`) ; le
   connecteur ReefKit Tools ajoute au démarrage du serveur MCP des instructions, trois guides (`seav://guide/generate-cv`,
   `confidence`, `saving-calls`) et trois prompts, **seulement quand les outils SeaV sont exposés**. Un client qui les
   ignore reste tenu par SeaV (confirmations, niveaux de confiance, refus de la sécurité).
9. **Fenêtre « Optimiser mon CV » adaptative.** Taille de départ et minimum calculés sur la zone disponible de l'écran
   (jamais plus grande), colonne de choix défilante, actions sous les deux colonnes toujours visibles (empilées sous
   700 px), paramètres avancés repliés, listes déroulantes à la place des rangées de boutons, bandeau d'aperçu sur deux
   lignes en panneau étroit ; quand l'écran ne tient pas choix (520 px) et aperçu (340 px), l'aperçu prend la place des
   choix et le bouton « Masquer l'aperçu » les ramène.

## Ce qui n'est pas fait (et pourquoi)

- **Défilement synchronisé des deux aperçus** : la visionneuse PDF de Chromium n'offre aucune API de défilement.
- **Titre de rubrique seul en bas de page, ligne isolée, position du pied de page** : le moteur d'impression ne donne pas
  les coupures de page de façon fiable ; ces contrôles restent `not_performed` avec leur raison, jamais `passed`.
  **Comparaison aperçu/PDF final** : même moteur, donc le PDF est lu directement.
- **Aucune protection de Qt WebEngine n'est désactivée** pour contourner l'absence de moteur PDF.
- Le connecteur n'est ni fusionné, ni publié, et le catalogue public n'est pas touché.

## Conséquences

Un assistant qui connaît l'offre et la bibliothèque fait le travail en quatre appels (état, génération, validation finale,
export). Contrepartie : le classement reste un compte de concepts d'un lexique (il ne comprend pas le sens) ; l'estimation de
remplissage sans moteur est approchée (une page ≈ 62 lignes) et sert d'indication, pas de verdict.
