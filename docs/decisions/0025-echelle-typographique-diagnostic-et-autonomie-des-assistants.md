# 0025 — Échelle typographique, diagnostic local et autonomie des assistants

Date : 2026-12-30. Statut : adoptée. Format des données : **3** (inchangé, aucune migration : `densite.objectif` accepte
une valeur de plus, `typo` ; un CV d'avant se charge et s'imprime comme avant). Suite des ADR 0021 (restitution et
remplissage), 0022 (cible et typographie) et 0023 (densité propre au CV ATS).

## Contexte

L'optimisation d'avant cherchait la mise en page la plus aérée en élargissant d'abord les espaces, puis le texte. Sur un
CV peu rempli, elle laissait un texte petit (8,4 pt) au milieu de grands vides ; sa fenêtre demandait de choisir parmi six
objectifs et d'appuyer sur « Mesurer ». Côté assistants, seul `document.optimize` existait : un assistant ne savait ni
dire ce qui allait mal, ni enrichir un CV avec la bibliothèque, ni vérifier le PDF obtenu, ni revenir en arrière.

## Décisions

1. **L'échelle typographique est l'échelle par défaut** (`density.TYPO`, `objectif: "typo"`). Le texte grossit d'abord
   (jusqu'à `IDEAL_TEXT_PT` = 11 pt, 160 % au plus), les espaces et l'interligne ensuite, plafonnés à 150–160 %. L'ancienne
   échelle reste disponible (`priority: "espaces"` côté API, « Les espaces d'abord » dans la fenêtre) et un CV garde le
   sens de l'échelle qu'il a stockée (`objectif`) : rien ne change tant qu'on n'optimise pas à nouveau.
2. **Le remplissage se lit par colonne, par page et pondéré par la largeur** (`fill.Fill` : `page_columns`, `weighted`,
   `max_gap_mm`, `line_pitch_mm`, `gap_ratio`). Un grand vide au milieu d'une colonne n'est plus caché par l'autre.
3. **Un diagnostic local, déterministe, sans Qt** (`diagnose.py`). Chaque problème a un identifiant stable
   (`layout.underfilled`, `layout.text_below_comfort`, `content.unused_projects`…), une gravité (`error`,
   `recommendation`, `suggestion`), le format concerné, une action proposée et un drapeau `auto` (une optimisation peut le
   corriger seule). La fenêtre, l'API et l'assistant lisent la même liste.
4. **Trois niveaux d'intervention pour un assistant** (`document.improve`) : `layout` (seule la mise en page bouge),
   `enrich` (ajoute des éléments de la bibliothèque, « à confirmer », triés par pertinence pour l'offre) et `full`
   (retire aussi des éléments du CV pour tenir la limite de pages, après `confirm`). La bibliothèque n'est jamais modifiée.
   L'opération travaille sur une copie, par tours (au plus 6, 3 par défaut), mesure après chaque tour, s'arrête sans
   progrès (`no_progress`), annule ce qui n'a rien apporté, signale toute régression (`regressions`) et ne change jamais le
   thème, les couleurs, les polices, la bannière (`preserve_theme` doit rester vrai) ; le contenu n'est jamais touché en
   `layout` (`preserve_content`). `apply` vaut faux par défaut ; appliquer passe par `Session.commit` (sauvegarde
   `<horodatage>-api`), refuse si le CV a changé depuis la mesure (`conflict`) et rend l'ordre de retour.
5. **Revenir en arrière** : `document.restore` (liste les sauvegardes, aperçu, puis `confirm`) rend un CV depuis une
   sauvegarde, après une sauvegarde de sécurité de l'état courant ; la sauvegarde doit figurer dans
   `backups.list_backups`. `document.compare` gagne `with_backup`, `layout_diff` et `measure` pour comparer avant/après.
6. **Vérifier ce qui est exporté** : `document.verify` ouvre le PDF réel (pages, feuille A4, texte sélectionnable, fidélité
   au contenu attendu, liens cliquables, photo absente du CV ATS, ordre de lecture ATS) et n'écrit `validated: true`
   que si tout passe et qu'aucune limite n'a empêché une vérification. Ce qu'il ne sait pas voir est dit dans
   `not_checked` (chevauchements, titre orphelin en bas de page, comparaison indépendante aperçu/PDF : même moteur).
   `document.render` écrit des PNG des pages (au plus 4, 300–1 200 px) dans un dossier autorisé.
7. **Rendu des pages en PNG sans fenêtre** : un lecteur PDF Chromium local, sans accès réseau ni autre fichier que le PDF
   demandé, dessiné hors écran. Le compositeur GPU donne des images blanches hors écran : l'API sans fenêtre
   (`api/rendering._application`) ajoute donc `--disable-gpu` (dessin logiciel). **Aucune protection n'est retirée** (bac à
   sable et sécurité de Qt WebEngine inchangés) ; l'application avec fenêtre n'est pas touchée.
8. **La fenêtre « Optimiser mon CV »** démarre l'analyse à l'ouverture (plus de bouton « Mesurer »), avec une barre, la
   mesure en cours et « Arrêter l'analyse ». Un nouveau choix attend 250 ms, annule la recherche devenue inutile et ne
   recalcule jamais un résultat déjà trouvé (clé : objectif, cible, formats, priorité). Blocs : état actuel (phrase,
   jauge, problèmes), quatre cartes d'objectif (les six d'avant restent dans les paramètres avancés), tableau avant/après
   issu des mesures réelles, « Compléter mon CV » (suggestions à cocher), paramètres avancés repliés, actions. L'aperçu
   avant/après imprime avec le moteur réel, par format, côte à côte ou l'un après l'autre, zoom partagé. Seul
   « Appliquer les améliorations » modifie le CV (Ctrl+Z pour revenir) ; un CV déjà équilibré le dit et n'offre rien à
   appliquer.
9. **Économie de jetons** : `detail: "ids"` (identifiants seuls), `summary`, `full` ; `compact: true` retire `backup`,
   `note`, `how` ; `diagnose` ne liste que les CV à traiter et compte les autres (`clean`).
10. **L'en-tête du CV graphique ne grossit plus avec le texte de la page** (ajouté après la première mesure). Sa bande a
   une hauteur fixe : tout le texte étant agrandi ensemble, elle coupait ses liens dès +6 % et plafonnait le texte du
   corps vers 8,9 pt. Désormais l'échelle de texte de la densité ne s'applique pas aux règles qui ne dessinent que
   l'en-tête (`engine.HEADER_SELECTOR` : `header`, `h1`, `nav`, `.job`, `.contacts`), qui se réduisent avec le texte mais ne
   grossissent pas ; et l'interligne agrandi par la densité ne s'applique pas à la bande (`header { line-height }`,
   `appearance_model._spacing_css`). Le format ATS n'est pas concerné. Effet de bord assumé : un CV déjà optimisé à un
   texte supérieur à 100 % s'imprime avec un en-tête un peu plus petit qu'avant (jamais coupé).

## Conséquences et limites

- Le connecteur ReefKit Tools expose les nouvelles actions du même outil `seav_document` (description ≤ 3 000 signes) ;
  aucune publication, aucune release, aucun changement du catalogue.
- Non réalisé : réglages avancés « taille minimale/maximale du texte », marges, interligne, espacement des rubriques et
  équilibre des colonnes comme commandes explicites de la recherche (la cible, la priorité, les formats et les objectifs
  d'avant restent) ; position de défilement synchronisée entre les deux aperçus (seul le zoom l'est).
- `document.improve` en `enrich` ajoute ce que la bibliothèque propose de plus pertinent, jamais du texte inventé ; un
  élément trop long pour la place restante est réessayé avec une part plus petite, puis abandonné.
- Les essais destructifs et de restauration se font sur une copie isolée du TestSpace (données réelles : jamais publiées,
  jamais envoyées à un service externe, jamais dans les jeux d'essai publics).
