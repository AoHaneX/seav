# V3 E4 — Création et sélection des contenus par CV (2026-12-19)

Voir l'ADR 0015.

## Fait

- Boîte « Nouveau CV » : nom validé, langue (bibliothèques non archivées, définitive), modèle Moderne / Sobre / Professionnel en 1 ou 2 colonnes (défaut = aspect actuel, aucun bloc écrit), départ vide ou copie d'un CV **de la même langue** (la copie entre langues est dite « plus tard » dans l'aide).
- Un CV dans une autre langue est créé puis ouvert dans sa bibliothèque ; la copie ne modifie jamais sa source (testé octet pour octet).
- Un CV neuf est **vide** ; carte « Par où commencer ? » en haut de l'éditeur (comptes par rubrique, « Tout afficher », « Choisir »), jamais automatique.
- **Règle de propagation changée** : un nouvel élément de bibliothèque n'est plus ajouté aux CV existants, pour aucun type (formations, langues, expériences comprises) ; il reste masqué et signalé « Nouveau : masqué dans ce CV ». Les éléments supprimés sont toujours retirés partout. Les listes « absente = tout » sont d'abord écrites avant l'ajout. Les CV existants gardent leurs sélections.
- « Ajouter depuis ma bibliothèque » sous chaque liste de chaque rubrique (et par format quand la rubrique est séparée), avec recherche à partir de 7 éléments non choisis ; vérification de toutes les rubriques, du CV ATS séparé, des missions et des pastilles sur une bibliothèque anglaise aux identifiants différents.
- Langue du CV en lecture seule dans l'éditeur (avec la raison), langue et modèle sur chaque ligne de Mes CV.
- Titres de rubrique par CV (un champ par rubrique, titre standard en indication, « Rétablir »), appliqués au HTML des deux formats (échappés), à la vérification du PDF, à l'aperçu, à `checks.py` et aux messages de refus ; conseil non bloquant pour un titre ATS inhabituel. Sans titre personnalisé, le HTML est identique (empreintes inchangées).
- Accueil : les étapes comptent la bibliothèque ; l'étape finale n'est pas atteinte tant que tous les CV sont vides.
- Tests : `tests/test_cv_creation.py` (purs), `tests/test_cv_creation_ui.py` (fenêtre à trois langues, hors écran), deux tests PDF réels (`slow`) dans `tests/test_pdf_verify.py`, `tests/test_propagate.py` réécrit. Anciennes assertions remplacées par la nouvelle règle (`test_selections`, `test_model_v3`, `test_document`, `test_editor`, `test_import_flow`, `test_story`, `test_cv_management`, `test_cv_manager`) ; fixtures qui supposaient un CV neuf plein (`test_libraries`, `test_library_ui`, `test_example_cleanup`) adaptées.

## Pas fait

- Copie ou changement de langue d'un CV vers une autre langue (E6) ; surcharges et éléments locaux (E5).
- Titre propre à un seul format ; titres générés par langue (E8).
- La note « Nouveau : masqué » ne dure que la session : un élément ajouté lors d'une session précédente n'est pas signalé (il reste dans « Ajouter depuis ma bibliothèque »).
- Paquet Windows non reconstruit.

## Vérifié hors écran seulement

Tout : tests Qt hors écran, captures `QWidget.grab` (Segoe UI chargée à la main) de la boîte Nouveau CV, de l'assistant, d'une liste « Ajouter depuis ma bibliothèque » et du bloc des titres à 1240x860 et 900x600. Aucun essai sur un vrai écran, au clavier réel ni avec le vrai dossier de travail ; deux vrais PDF imprimés (titre personnalisé relu).

## Ce que l'utilisateur verra

- **Nouveau CV** demande maintenant la langue (définitive), le modèle et le départ ; le départ par défaut est **vide**.
- Un CV vide montre une carte « Par où commencer ? » ; rien ne s'affiche tant qu'on n'a pas cliqué « Tout afficher » ou choisi des éléments.
- **Changement important** : quand vous ajoutez une formation, une langue, une expérience (ou autre) dans Mon profil, elle **n'apparaît plus** d'elle-même dans vos CV existants : elle est signalée « Nouveau : masqué dans ce CV » et se montre avec l'œil ou « Ajouter depuis ma bibliothèque ». Un import ou une copie de bibliothèque n'ajoute rien non plus aux CV.
- Chaque CV a un bloc repliable « Titres des rubriques » et une ligne « Langue » non modifiable.
- Dans Mes CV, chaque CV affiche sa langue et son modèle.
