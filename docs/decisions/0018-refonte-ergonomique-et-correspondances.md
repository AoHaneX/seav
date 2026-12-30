# 0018 — Refonte ergonomique et correspondances entre langues

Date : 2026-12-28. Statut : adoptée. Format des données : **3** (inchangé ; aucune clé nouvelle, `ref` existait déjà).

## Contexte

SeaV tient maintenant des profils multilingues (ADR 0013/0014), des dizaines de CV (ADR 0017) et un assistant qui écrit
dans les mêmes fichiers (ADR 0016). L'interface, elle, était pensée pour un écran moyen et une langue : une colonne
pleine largeur partout, des cartes toujours dépliées, un profil en pages très longues, et aucun moyen de savoir qu'une
expérience écrite en français existe aussi en anglais. Il fallait la rendre adaptative et rendre les langues lisibles,
**sans toucher aux données existantes ni traduire quoi que ce soit tout seul**.

## Décisions

### Mise en page adaptative

1. **`ResponsiveGrid`** (`widgets.py`) : des cartes en autant de colonnes que la largeur le permet (largeur minimale
   par colonne, nombre maximal de colonnes), une seule colonne dans une fenêtre étroite, chaque carte sous la colonne la
   plus courte (pas de trou), `full=True` pour un bandeau pleine largeur. Seul le *nombre* de colonnes change avec la
   largeur : aucune carte n'est reconstruite en redimensionnant. Une carte masquée ne compte pour rien au placement.
2. **Sections repliables** : `Card(fold=True)` (titre = bouton, ouverte par défaut) et `ItemCard` repliable avec une
   bande de résumé (`set_strip`). `FlowLayout` ignore les éléments masqués. `FitStack` remplace `QStackedWidget` là où
   la pile ne doit avoir que la taille de la page visible (un `QStackedWidget` prend celle de la plus grande page, ce
   qui laissait un grand vide dans Apparence).
3. **Navigation** : barre latérale réductible aux icônes (infobulles et noms accessibles conservés, Ctrl+B, menu
   Affichage), en-têtes de page fins, barre du bas qui porte Enregistrer et Aperçu. Les préférences d'affichage
   (`barre_laterale_reduite`, `apercu_lateral`, `apercu_lateral_largeur`, dernière catégorie…) sont écrites dans
   `reglages.json` par `recovery.ui_pref` / `set_ui_pref` : jamais dans les données du CV.
4. **Aperçu à côté de la page** (`side_preview.PreviewSplit`) : sur l'édition d'un CV et sur Apparence, l'aperçu peut se
   poser à droite (redimensionnable, masquable, mémorisé ; refusé tant que la fenêtre n'a pas la place). Il y a **un seul**
   `PreviewPage` : il est déplacé entre l'espace Aperçu et ce volet, jamais copié. Il ne s'imprime que visible, avec le
   délai habituel : taper n'est pas ralenti. Par défaut le volet est fermé.
5. **Mon profil comme un gestionnaire** : dix catégories en navigation verticale (liste déroulante en dessous de
   860 px), cartes d'éléments (ajouter, modifier, réordonner, supprimer), bandeau des espaces (« Informations communes /
   langues »).
6. **Autres pages** : Accueil (actions utiles, CV récents, « À vérifier » : éléments à confirmer ou à traduire, versions
   manquantes, contrôles bloquants), Exports (cartes en colonnes), Apparence (six cartes repliables en deux colonnes),
   Aperçu (zoom : largeur de la page, 50 à 200 %, qui réimprime ; les contrôles de qualité restent à un clic).

### Une langue d'écriture, une langue d'interface, des langues parlées

7. Trois notions distinctes, dites comme telles dans « Informations personnelles » et « Langues parlées » : la **langue
   d'écriture** (une bibliothèque par langue, le CV porte `langue`), la **langue de l'interface** (le français pour
   l'instant, dans `profil.yaml`), les **langues parlées** (les lignes `langues` du profil).
8. **Un nouvel espace de travail** contient les bibliothèques `fr` (principale par défaut, modifiable) et `en`
   **vide** : aucun contenu ni aucune traduction inventés. **Les espaces existants ne sont ni migrés ni reclassés** : on
   ne change jamais la langue principale d'un utilisateur à sa place.
9. Les informations communes (nom, contacts, photo…) se modifient sans choisir de langue.

### Correspondances entre langues (`ref`)

10. **`ref` est une clé de groupe partagée.** Deux éléments de bibliothèques différentes, du même type, qui portent la
    même valeur de `ref` (`tr-<n>`, `translations.new_ref`) sont **deux versions d'un même élément**. Valable pour les
    éléments de liste, les groupes de compétences et les projets ; validée par `model` (motif), conservée par la
    normalisation, intacte à la composition/décomposition du profil. Un `ref` partagé par plusieurs éléments **de la
    même** bibliothèque, ou par plus d'un candidat dans une autre, est **ambigu et ignoré** : la correspondance n'est
    jamais devinée.
11. **Le suivi (`suivi`) reste l'état du texte** : `a_traduire` (copie pas encore traduite), `a_confirmer` (ajouté par un
    assistant ou un import). Il est indépendant du lien : un élément peut être lié et à traduire.
12. **Jamais de traduction automatique, jamais de synchronisation destructrice.** Rien ne modifie une autre langue sans un
    geste explicite. Créer une version = **copie** du texte source, marquée « à traduire » (source « copie de X »),
    ou, via l'API, texte fourni par l'assistant, marqué « à confirmer » (source « traduction de X ») ; une langue qui a déjà
    une version n'en reçoit pas une seconde. Lier à un élément déjà lié demande une confirmation (remplacer détache les
    anciennes versions, sans rien supprimer). Dissocier ne supprime jamais un texte.
13. **`translations.py` est pur (sans Qt)** : `Index`, `Info`, `overview`, `summary`, `link`, `unlink`, `create_version`,
    `after_copy`, `comparison`. L'interface (`translation_widgets`, `translation_controller`) n'en est qu'une peau : une
    pastille par autre langue sur chaque carte (présente / à traduire / à confirmer / manquante) avec son menu (ouvrir,
    comparer côte à côte, créer, lier, dissocier), une carte de synthèse « Versions dans les autres langues »
    (« Créer les versions manquantes en X… »). Chaque action est **une** étape d'annulation (`LibraryController._apply`).
14. **Copier une bibliothèque** (interface et API) relie désormais chaque élément copié à son original (`after_copy`) et
    le marque « à traduire » : une langue copiée est un chantier de traduction visible, plus un doublon muet.

### API et connecteur

15. Quatre opérations (`api/ops_translations.py`, tests dans `tests/test_api.py`, doc dans `docs/api-assistants.md`) :
    `translations.list` (lecture : versions de chaque élément, manquantes, `missing_only`, pagination),
    `translations.add` (écriture : `target`, `entries`, `user_confirmed`, refuse une langue déjà traduite et un doublon
    probable via `search.similar`), `translations.link` (confirmation en cas de conflit), `translations.unlink`.
    ReefKit Tools : `seav_search translations`, `seav_items add_translation | link | unlink`.

## Conséquences

- Aucune migration : un profil d'avant s'ouvre tel quel (sans `ref`, il n'a simplement aucune correspondance).
- Les copies de bibliothèque faites avant cette version ne sont pas rétro-liées (on ne devine pas) : l'utilisateur peut
  lier à la main, une pastille « manquante » propose de créer ou de lier.
- `PreviewPage` a une seule instance : tout code qui la suppose dans `spaces[PREVIEW]` doit passer par
  `window._place_preview`.
- Pas fait volontairement : traduction automatique, fusion de deux langues, synchronisation des modifications d'une
  langue vers l'autre, correspondance entre éléments sans `ref` par ressemblance de texte (seul l'API propose des
  ressemblances, jamais pour lier).
