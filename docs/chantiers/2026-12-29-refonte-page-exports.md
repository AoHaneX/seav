# Refonte de la page Exports (2026-12-29)

Aucun changement de format de fichier ni d'API : `docs/api-assistants.md` est inchangé (l'export Word par l'API,
`export.docx`, garde son chemin).

**Maquette.** Elle n'était pas jointe au premier message : la page a d'abord été faite d'après le texte, puis recalée sur
l'image reçue ensuite (section « Alignement sur la maquette »).

## Fait

| Demande | Réalisation |
|---|---|
| Deux onglets « Nouvel export » / « Historique » | `ExportsPage` : `Choice` + `FitStack` ; « Ouvrir le dossier » et l'état d'enregistrement en haut des deux onglets |
| Deux panneaux alignés 60 / 40 | `TwoColumns` (poids 6 : 4, même hauteur) ; l'un sous l'autre sous 860 px de page (`WIDE_FROM`), la largeur décide, jamais de défilement latéral |
| Liste de CV compacte, ligne cliquable | `exports_picker.CvRow` : case, icône document, nom entier (raccourci + info-bulle s'il est trop long), pastille de langue, marque de qualité ; un clic n'importe où coche, la ligne passe en bleu |
| Recherche, filtre de langue, « Tout sélectionner » (état partiel), compteur | `CvPicker` : recherche sans accents ni casse, « Toutes les langues », case à trois états (peinte par `CheckBox`), « N sélectionnés » (« dont K hors de la liste affichée » si un filtre en cache) ; un filtre ne décoche jamais ce qu'il cache |
| Langue non répétée | Les noms sont ceux de `cv_manager.names` sans suffixe ; la langue n'est que la pastille |
| Pas de notes « Qualité A/B » de la maquette | Les vraies marques et leurs info-bulles (`cv_library.quality_state` / `problems_text`) sont calculées pour **tous** les CV de la liste, cochés ou non (`MainWindow._quality_marks`, partagé avec Mes CV) |
| Formats cochables (PDF graphique, PDF ATS, Word) | `ExportRequest(cv_ids, formats, final)` ; `count` = CV × formats ; un seul chemin d'export |
| Rendu Brouillon / Rendu final, contrôles, avertissements ≠ erreurs | `Choice` gardé ; carte « Contrôles avant l'export » gardée (`QualityPanel`, icônes et couleurs par gravité, ouverte d'elle-même sur un bloquant) ; motifs du rendu final refusé inchangés |
| Résumé dynamique + bouton unique « Exporter N fichiers » | « N fichiers PDF • X CV » (le détail « X CV × Y formats » en info-bulle) ; bouton éteint sans CV, sans format, avec un contrôle bloquant ou un rendu final refusé, avec la raison écrite dessous |
| Plus de barre Aperçu / Enregistrer | `MainWindow.dock` caché dans cet espace ; un pied de page montre « Toutes les modifications sont enregistrées » / « Modifications non enregistrées », « Enregistrer » (le même `save`, mêmes protections) et, s'il y a du non enregistré, la phrase « l'export contient vos modifications, pas les fichiers du CV » avec « Enregistrer d'abord ». Messages et barre de progression de la fenêtre repris dans la page |
| Historique | `exports_history.HistoryPanel` : nom, format, date de création, taille, « Ouvrir », menu « ⋯ » et clic droit (Ouvrir, Ouvrir l'emplacement, Copier le chemin), double-clic, recherche, filtre de format, compteur |
| Pas de logique d'export dupliquée | `MainWindow.export` → `pdf(request)` (file d'`ExportController`, inchangée) ; le Word est écrit par `docx_export.write_cv` **après** les PDF vérifiés (un PDF refusé n'écrit aucun Word) ; Word seul → `word(request)` |

Compatibilité : MCP / API / CV existants non touchés ; `Choice` reste importable depuis `exports_page` ;
`list_exports`, `list_pdfs`, `ExportedFile` vivent maintenant dans `exports_history`.

## Alignement sur la maquette

- En-tête : titre « Exports » seul, « Ouvrir le dossier » à droite dans la carte (`MainWindow._build_exports_space`).
- Onglets en bande sombre avec icônes (télécharger, horloge), l'actif cerclé de cyan, trait cyan sur toute la largeur.
- « CV à exporter » avec le compteur cyan à droite du titre ; recherche et langue avec leurs icônes ; une liste à lignes
  plates (fond bleu clair pour les lignes cochées, filets fins) avec l'en-tête « Tout sélectionner » ; le nom sur trois
  lignes au plus, la langue et la qualité en pastilles.
- « Options d'export » : formats en cartes cochables sur une rangée (notes en info-bulle), « Rendu » Brouillon | Final,
  carte « Contrôles avant l'export » avec une bannière (verte « N CV prêts à être exportés », orange, rouge), résumé, grand
  bouton « Exporter N fichiers ».
- Pied de page à gauche de la fenêtre, à la place de la barre Aperçu / Enregistrer, avec « Enregistrer » et la phrase
  d'avertissement seulement quand il y a du non enregistré.

Écarts voulus avec l'image : la pastille de qualité dit l'état **réel** du CV (« Sans problème », « À vérifier »,
« Bloquant »), pas « Qualité A / B » (demande du cahier des charges) ; le sous-titre de l'en-tête Exports est retiré ;
sous 860 px de page, les panneaux passent l'un sous l'autre et les cartes de format se replient sur deux lignes.

## Vérifié

- Tests : `test_exports_page.py` (nouveau, 16 : nombre de fichiers, multi-sélection, ligne cliquable, case partielle,
  recherche + langue, ticks gardés, onglets, état d'enregistrement, bouton éteint, historique recherche / format / menu),
  `test_exports_layout.py` (60/40, hauteurs égales, empilé, 480 px), `test_editor.py` (PDF + Word par un seul bouton, Word
  après les PDF, aucun Word si un PDF échoue, sans CV, sans format), `test_shell.py` (barre cachée, état d'enregistrement),
  `test_quality_panel.py` (marque par CV, bouton éteint par le rendu final refusé). Suite complète : 1 870 réussis ;
  ruff, ruff format, mypy, bandit propres.
- Captures hors écran à 880, 1 000, 1 250 px (démo, noms très longs, 12 CV, deux langues, historique de 7 fichiers).
- **Exe Windows réel** (`SeaV.exe` reconstruit, `--self-test` OK, espace fictif, piloté par UI Automation + captures) à
  1 000, 1 250, 1 450 px et plein écran : clic sur la ligne d'un CV (coche / décoche, 4 clics de suite), « Tout
  sélectionner » (12 fichiers pour 4 CV × 3 formats, puis « Exporter » seul), export Word réel d'un CV (message dans la
  page, fichier dans l'onglet Historique), bouton éteint en « Rendu final » avec la raison, panneaux 60 / 40 de même
  hauteur, un seul panneau sous 860 px de page.

## Pas fait / limites

- La recherche de l'onglet Historique n'a pas l'icône de loupe (celle de « CV à exporter » l'a).
- L'export PDF réel n'a pas été cliqué dans l'exe (il ouvrirait le lecteur PDF de l'utilisateur) : il est couvert par
  `test_story` (lent, vraie impression WebEngine, par `MainWindow.export`) et par les tests à moteur simulé de `test_editor`.
- Les constats d'un export Word sont ceux du format ATS (le Word reprend son contenu) : pas de contrôle propre au Word.
- Un contrôle bloquant n'éteint le bouton que lorsque le contrôle a rendu son verdict (pas pendant les ~0,4 s de
  recalcul) ; le moteur refuse de toute façon à l'export.
- « Ouvrir l'emplacement » ouvre le dossier `output`, sans sélectionner le fichier (pas de sous-processus).
