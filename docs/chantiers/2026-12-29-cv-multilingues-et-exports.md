# CV multilingues, exports fiables et contrôles (2026-12-29)

Constats d'un audit de SeaV 0.2.0 sur un espace fictif (bibliothèque française vide + 5 CV anglais). Aucun changement de
format de fichier ni d'API : `docs/api-assistants.md` est inchangé.

## Corrigé

| Constat | Correction (à la source) |
|---|---|
| Accueil / Exports : « Aucun CV », Aperçu en échec dès que la bibliothèque ouverte n'avait pas de CV | Accueil, Exports, Aperçu et contrôles listent les CV de **toutes** les langues (`all_cv_names`, suffixe « · English » dès qu'une langue diffère) ; note « Langue active : Français. CV dans les autres langues : English (5). » |
| Pas d'accès direct aux variantes | Mes CV : chaque autre langue a « Ouvrir ce CV », « Aperçu », « Exporter » (en plus de « Modifier la bibliothèque X ») ; `show_cv` bascule la bibliothèque sans salir l'espace |
| Un lot multilingue prenait le profil de la bibliothèque ouverte | `MainWindow._models(cv_ids)` : chaque CV est résolu avec **son** profil (`model.compose`) ; utilisé par l'aperçu, les contrôles, les PDF et le Word |
| Export PDF / Word obligeait à enregistrer | `pdf()` / `word()` ne sauvegardent plus : ils partent de l'état courant de l'éditeur (`_print_documents`, comme l'aperçu) ; « Non enregistré » conservé, rappelé dans le message de fin |
| Un export en échec pouvait écraser | `next_available_path` (suffixes `_1`, `_2`) + `.pending.pdf` écarté : les fichiers déjà exportés ne sont jamais touchés ; test dédié |
| Titres de rubrique toujours en français, `lang` fixe | `model.DEFAULT_TITLES` (en / de / es / it), `default_title`, `section_title`, `heading_titles` ; `<html lang>` = langue du CV (aperçu, 2 PDF, Word, contrôles) ; titres personnalisés et textes saisis jamais touchés (SeaV ne traduit pas le contenu) |
| Texte d'exemple signalé sans dire où | `exemple:cv` nomme le ou les champs (« Titre », « Accroche ») |
| Contrôles : « tout va bien » sans CV, ou pendant la mesure | `QualityPanel.set_pending` : « Choisissez un CV pour lancer les contrôles », « vérification en cours… », profil à moitié saisi ; état positif seulement si les contrôles applicables ont tourné ; sans mesure de mise en page : « contenu : aucun problème repéré ; mise en page : pas encore mesurée » |
| Rendu final refusé sans explication près du bouton | `ExportsPage.set_blockers` affiche, en rouge sous le résumé, « Le rendu final sera refusé : • « CV » : motif » ; mêmes règles que le moteur (`engine.final_blockers`, source unique) |
| Rubrique activée mais sans élément visible : titre seul imprimé | `resolve_composed` calcule `vides` ; le gabarit n'imprime ni la rubrique ni son titre, le réglage reste dans l'éditeur, `rubrique-vide` et `ats-rubrique-absente` s'adaptent, `printed_sections` pilote les contrôles PDF |
| Exports : boutons coupés à ~1 240 px | Boutons dans un `FlowLayout` (passent à la ligne), nom de CV long raccourci à 48 caractères (infobulle = nom entier) |
| Missions / pastilles cachées au fond de l'éditeur | « Missions · 4/8 » sous **chaque** expérience, « Pastilles · 3/4 » sous chaque catégorie (`SelectionList.attach`), libellés plus complets (`DETAIL_LENGTH` 140), sélections et ordre par CV et format inchangés |
| « Mes PDF » | « Fichiers exportés » : PDF **et** `.docx`, avec format (CV graphique / CV ATS / Word), date, taille et « Ouvrir » ; anciens PDF toujours listés |
| Mes CV : barre d'actions qui apparaît au premier clic | Barre toujours visible (« Aucun CV sélectionné » par défaut) |

Régression trouvée et corrigée au passage (introduite par l'audit visuel du 2026-12-28) : `Card` alignait son contenu avec
`QLayout.setAlignment(AlignTop)`, ce qui plafonne la colonne à sa taille idéale et **coupait les textes qui passent à la
ligne** dans les cartes étroites (32 libellés coupés à 1 240 px sur Exports avec des données longues, 0 maintenant).
Remplacé par un `stretch` final (`widgets._TopBox`).

## Scénarios vérifiés (données fictives, tests automatiques)

`tests/test_multilingual_exports.py` (8) : liste multilingue y compris au-delà de `MAX_RECENT`, profil propre à chaque CV,
bascule de bibliothèque, Word sans enregistrement, lot PDF multilingue, échec qui garde « Non enregistré » et les anciens
PDF, suffixage, message sans CV. `tests/test_titles_by_language.py` (9) : titres et `lang` en / de / fr, titres
personnalisés et textes saisis conservés, Word et contrôles de titres, rubrique vide sans titre ni faux « manquante »,
mission masquée **seulement** dans le format concerné, tableaux complets. `tests/test_quality_panel.py` (+4),
`tests/test_exports_layout.py` (+3), `tests/test_checks.py`, `tests/test_library_ui.py`, `tests/test_editor.py`,
`tests/test_rubriques.py`, `tests/test_cv_editor.py` mis à jour. Captures hors écran à 1 240 et 960 px : boutons qui
passent à la ligne, motifs de refus lisibles, « Fichiers exportés » avec `.docx`.

## Pas fait / non vérifié

- Aucun export réel dans Qt WebEngine depuis la fenêtre pendant ce chantier : les nouveaux tests utilisent un moteur
  factice et des contrôles PDF simulés (les tests `slow` d'impression réelle de la suite complète passent, mais ne
  couvrent pas ces parcours).
- Pas d'essai sur un vrai bureau Windows (HiDPI mélangés), ni maximisé / largeur minimale réelle (captures à 960 et
  1 240 px seulement).
- Le correctif `_TopBox` n'a pas de test unitaire : un test de la carte isolée ne se comportait pas comme la vraie
  fenêtre ; il est couvert par la mesure sur fenêtre réelle seulement.
- SeaV ne traduit toujours rien : une rubrique sans titre personnalisé prend le titre par défaut de la langue du CV
  (en / de / es / it) ; les autres langues retombent sur le français.
- `SeaV.exe` non reconstruit ; rien commité ni publié.
