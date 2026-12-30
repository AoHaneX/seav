# Chantier — Sélection modulaire, apparence personnalisable, PDF et Word (2026-12-28)

Décisions : [ADR 0019](../decisions/0019-personnalisation-modulaire-et-exports.md). Données : format 3, rien à migrer.

## Déjà là avant ce chantier (conservé)

Œil par élément, glisser-déposer et Alt+↑/↓, interrupteur « sélection propre au CV ATS » par rubrique, « Ajouter depuis ma
bibliothèque », missions et pastilles avec « N sur M », reformulations par CV, API `document.select|reword`, catégories de
compétences (ordre, renommage, recherche, pastilles) dans Mon profil, apparence par CV (modèle, bannière, photo, couleurs,
police, taille, marges).

## Amélioré

- **Listes de sélection** : compteur « N/M affichés », Tout afficher / Tout masquer (un pas d'historique), recherche dès
  7 éléments, déplacement bloqué pendant une recherche. Valable pour toutes les rubriques.
- **Pastilles** : toujours une liste explicite (une pastille ajoutée plus tard au profil n'entre jamais d'elle-même).
- **Compétences** : renommer, déplacer une pastille vers une autre catégorie en gardant son identifiant (les CV suivent),
  doublons entre catégories signalés.
- **API** : `document.select layout=both` nomme les listes propres écrasées (`dropped_own`) ; `appearance.copy` accepte `cv`
  (le connecteur l'envoyait déjà ainsi, l'API attendait `from_cv`) ; tests d'`appearance.*` (il n'y en avait aucun).
- **PDF** : `/Lang`, `/Author`, `/Subject` en plus du titre ; tests sur de vrais PDF imprimés.

## Nouveau

- **Apparence** : espacement, tailles de titres, décor (trait, puces, compétences en pastilles / liste, fond et bordure de
  la colonne latérale), disposition (largeur, côté, rubriques de la colonne latérale), en-tête (hauteur, alignement), photo
  (taille, place). Chaque réglage a son aperçu (aperçu à côté) et son retour au défaut ; rien n'est écrit au défaut.
- **Modèles d'apparence** : quatre fournis, et les siens (enregistrer / appliquer / supprimer), dans Apparence.
- **Word** : `docx_export.py`, bouton « Créer un fichier Word » (Exports), `export.docx` (API), `seav_export docx` (MCP).
- **MCP** : `seav_appearance templates|apply_template|save_template|delete_template`, `seav_export docx`, nouvelles
  parties d'apparence dans `values`.
- **Tests** : `test_appearance_choices.py` (65 cas), `test_pdf_editability.py` (vrais PDF), `test_docx_export.py`, cas
  ajoutés dans `test_api.py`, `test_look.py`, `test_cv_editor.py`, `test_cv_manager.py`, `test_profile_editors.py`,
  `test_selection_list.py`, `test_editor.py`, `test_engine_pure.py` ; ReefKit-Tools `test_seav.py`.

## Pas fait / à savoir

- **Sélection de liens par CV** : faite ensuite (ADR 0019 point 5) ; voir la note « Liens par CV » ci-dessous.
- **Compétence dans plusieurs catégories** : non, volontairement (voir l'ADR) ; doublons signalés, pastilles déplaçables.
- **Ordre des éléments masqués** : perdu au masquage (ils reviennent en fin de liste dans l'ordre du profil).
- **PDF** : le texte est écrit glyphe par glyphe par Chromium, sans balisage ; les polices sont des sous-ensembles. Un PDF
  n'est donc pas « parfaitement modifiable partout » ; le Word est l'option pour retoucher ailleurs.
- **Word** : contenu ATS en une colonne, pas de photo, pas de reproduction du CV graphique ; **non essayé dans Word**
  (validé en XML et converti avec LibreOffice).
- **Modèles personnels** : dans `reglages.json`, donc hors paquet de données et hors sauvegardes.
- **Estimation des pages** (`checks.py`) : tient compte de la largeur de la colonne latérale mais pas de la place des
  rubriques ni des tailles de titres ; `validate cv measure: true` imprime pour mesurer le vrai.
- **Non vérifié** : essai à la main sur un vrai bureau HiDPI ; essai de ces outils avec un assistant réel.

## Liens par CV (ajout du 2026-12-28)

**Fait** : clé `liens` d'un CV (et de chaque format), absente = tous les liens ; carte « Liens » dans l'éditeur du CV
(œil, ordre, choix propre au CV ATS) ; `document.select` accepte `liens` (et `all: true` la remet à « tous ») ;
`document.get` / `document.preview` la reflètent ; connecteur `seav_document select` avec `liens` ; le suivi et les
contrôles de fuite (liens non choisis = éléments masqués) en tiennent compte. Tests : `test_selections.py`,
`test_cv_editor.py`, `test_cv_manager.py`, `test_cv_creation.py`, `test_api.py` ; ReefKit-Tools `test_seav.py`.

**Pas fait / à savoir** : un identifiant de lien disparu d'un autre CV n'est pas nettoyé tant que cette langue n'est pas
éditée (il est ignoré à l'impression) ; un nouveau lien apparaît dans les CV sans liste de toutes les langues ; pas de
pastille « nouveau » sur les liens ; le lien GitHub du profil reste affiché à part, hors de ce choix.
