# 0026 — Stabilisation : diagnostics sans mesure, une seule typographie, pertinence expliquée

Date : 2026-12-30. Statut : adoptée. Format des données : **3** (inchangé, aucune migration). Suite de l'ADR 0025.

## Contexte

Une campagne de tests indépendante a trouvé que SeaV pouvait décider sur de faux diagnostics : sans mesure (moteur PDF
indisponible, code `0x80000003` dans un bac à sable sans bureau), un CV sortait « page pleine » ; le diagnostic donnait un
texte à 8,40 pt quand la feuille de style en imprimait 8,82 ; `document.improve` répondait `not_fitting` quand c'était
l'impression qui avait échoué ; les suggestions étaient presque identiques d'une offre à l'autre, toutes « à confirmer ».

## Décisions

1. **Une mesure absente n'est jamais une mesure.** Chaque réponse porte `measurement_status` (`measured`,
   `not_requested`, `unavailable`, `timeout`, `failed`, `refused`, `partial`) et, par format, la raison
   (`render_engine_unavailable`, `timeout`, `render_failed`, via `pdf_engine.failure_reason`). `pages` et `fill` valent `null`
   sans mesure. Le diagnostic juge alors les réglages et le contenu, dit « place non mesurée » (jamais « page pleine ») et
   ajoute `measure.unavailable` ; un CV sans rien d'imprimable répond `content.empty` et n'est pas mis en page.
2. **Un refus du moteur est un verdict de contenu, un échec technique n'en est pas un.** `refused` (le moteur refuse le CV
   lui-même : débordement, colonne coupée) reste `layout.unprintable` ; impression impossible, trop longue ou ratée donne
   `render_unavailable`, `timeout`, `measurement_failed`. `not_fitting` ne sort que d'une mesure réussie. La réponse porte
   `retryable`, `content_modified`, `layout_modified`, `available_actions` ; rien n'est retiré ni remplacé.
3. **`capabilities` dans `status.get`** (`html_render`, `pdf_render`, `docx_export`, `content_diagnosis`,
   `layout_measurement`, `layout_estimation`=faux) ; moteur connu indisponible : aucune impression n'est lancée.
   **Aucune protection de Chromium n'est désactivée** (ni `--no-sandbox`, ni stratégie Windows) : on dit la limite.
4. **Une seule source typographique** (`typography.py`, sans Qt) : le tableau `ELEMENTS` (sélecteur, héritage) lit les
   feuilles de style ; `base`, `scaled` (réglages) et `rendered` (HTML calculé) en dérivent ; `MEASURE_SCRIPT` lit les
   tailles réellement dessinées avec les mêmes sélecteurs. Réponses : `font_pt` (configuré), `font_measured_pt`,
   `font_source`. Corrige l'écart 7,0 / 7,35 pt (le diagnostic annonçait 8,40 pt, la page imprimait 8,82 pt).
5. **Pertinence locale, déterministe et expliquée** (`offer_match.py`, sans Qt) : lexique d'alias et de graphies
   (`Vue.js` = `Vue` ≠ `Java` ≠ `JavaScript`), graphe de voisinages (transférable, jamais « sait faire »), pondération par
   répétition, poids du parent, pénalité de redondance, valeur de place. Chaque suggestion donne `relevance`,
   `matched_keywords`, `related_keywords`, `reason`, `confidence`, `score_parts`. Une offre à laquelle rien ne répond
   reçoit une liste vide, pas « les habituels ».
6. **Éléments à confirmer** : `confirmed_only` (défaut), `include_pending`, `draft_mode` ; contradiction refusée ; rien n'est
   jamais confirmé automatiquement ; `pending_relevant` dit ce qui est retenu (« 8 informations pertinentes sont
   disponibles dans votre profil, mais elles nécessitent encore une confirmation. »).
7. **Fenêtre « Optimiser mon CV »** : en cas d'échec du moteur, un état dédié (message, Réessayer, Continuer sans aperçu,
   Analyser le contenu seulement, Afficher les détails techniques, Copier le diagnostic) ; bornes de taille du texte
   (`min_font_pt`, `max_font_pt`, réinitialisables), prises en compte par la recherche.
8. **Correction du contraste** (`appearance_model.contrast_fix`, `appearance.fix_contrast`, bouton « Corriger
   automatiquement le contraste ») : on pousse chaque couleur fautive vers le noir ou le blanc par le plus petit pas qui lit
   (la teinte reste), on relève le voile d'une image, on assombrit les couleurs d'une bannière quand aucun texte n'y lit. Rien
   de ce qui lit déjà ne bouge. Aperçu par défaut, sauvegarde et `undo` à l'application, annulable d'un clic dans la fenêtre.
9. **`document.verify` : une `checklist`** par format (`passed`, `failed`, `not_applicable`, `not_performed`, `unavailable`) :
   recouvrement des éléments d'une colonne, débordement, en-tête coupé ou trop haut, dernière page presque vide, rubriques vides,
   contraste, en plus des contrôles du PDF. Un contrôle sans mesure n'est jamais `passed`. Seuls le recouvrement et les
   refus du moteur bloquent `validated`.

## Pas fait, et pourquoi

- **Défilement synchronisé de la comparaison avant/après** : l'aperçu est le lecteur PDF de Chromium dans Qt WebEngine, qui
  n'expose aucune API de défilement stable. Restent : modes avant / après / côte à côte, zoom conservé, tableau des changements.
- **Réglages avancés de l'optimiseur autres que la taille du texte** (marges, interlignes, espacements, équilibre et largeur
  des colonnes) : l'échelle stocke un échelon, pas des valeurs ; ils se règlent dans Apparence, page Densité.
- **Titre isolé, ligne isolée, pied de page, aperçu/PDF** : le moteur ne donne pas les coupures de page ; `not_performed`.
- **Tailles de fenêtre 1280×720 à 3840×2160 à 100–200 %** : non vérifiées automatiquement.

## Conséquences

Un assistant ne peut plus lire un « 0 % » ou une « page pleine » qui n'a pas été mesuré, ni conclure qu'un CV ne tient
pas à cause d'une impression ratée. L'API gagne des champs et un argument (`apply`) ; rien n'est retiré (compatibilité
conservée). Tests : `test_typography`, `test_offer_match`, `test_diagnose`, `test_api_improve`, `test_appearance_model`,
`test_theme_ui`, `test_layout_ui` ; côté connecteur, `tests/test_seav.py` et trois scénarios e2e (sans PDF, avec PDF, moteur bloqué).
