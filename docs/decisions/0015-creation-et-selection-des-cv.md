# 0015 — Création et sélection des contenus par CV, titres de rubrique

Date : 2026-12-19 (V3, étape E4). Statut : adoptée. Format des données : **3** (inchangé, ajouts facultatifs).

## Contexte

Après E3, la fenêtre sait éditer plusieurs bibliothèques (une par langue), mais un nouveau CV se faisait « sur le profil »
(tout y était affiché), la langue d'un CV n'était jamais choisie, et chaque nouvel élément ajouté à une bibliothèque
entrait tout seul dans tous les CV. Or la bibliothèque est un réservoir : un CV doit montrer ce que l'on a choisi, pas tout.

## Décisions

### 1. Créer un CV

La boîte « Nouveau CV » (`cv_list.NewCvDialog`, résultat `NewCv`) demande :

- le **nom** interne (mêmes règles que l'ADR 0006 : unique sans tenir compte de la casse, 60 caractères, identifiant de
  fichier calculé à partir du nom, jamais montré) ;
- la **langue**, parmi les bibliothèques non archivées ; **définitive** (la boîte et l'éditeur le disent, voir 4) ;
- le **modèle visuel** : Moderne / Sobre / Professionnel et 1 ou 2 colonnes (modèles de l'ADR 0007). Le choix par défaut,
  Moderne en 2 colonnes, est l'aspect actuel : il n'écrit **aucun** bloc `apparence` (`cv_manager.look_block` est
  clairsemé) ;
- le **départ** : *vide* (défaut) ou *copie d'un CV existant*. Seuls les CV **de la même langue** sont proposés (la liste
  suit la langue choisie ; sans CV dans cette langue, la copie est grisée). La copie vers une autre langue est
  **reportée** (E6 : il faut traduire) et la boîte le dit. Une copie reprend langue, apparence, réglages, ordre et
  sélections (`duplicate_cv`, copie profonde : la source n'est jamais modifiée, testé octet pour octet).

Un CV dans une autre langue que la bibliothèque modifiée est créé parmi les CV « des autres langues », puis la fenêtre
bascule sur cette bibliothèque (`library_ctl.switch`, sans perte) et l'ouvre : l'aperçu, les exports et la liste restent
cohérents (ils couvrent les CV de la bibliothèque modifiée).

### 2. Un CV neuf est vide ; l'assistant

`cv_manager.blank_cv` n'affiche **rien** de la bibliothèque : toutes les listes sont écrites vides, y compris les quatre
rubriques facultatives (une liste absente y signifie « tout » : elle est donc écrite `[]`). Au sommet de l'éditeur d'un CV
qui n'affiche rien d'une bibliothèque qui contient quelque chose (`cv_manager.is_empty`), une carte « Par où
commencer ? » donne, rubrique par rubrique, le nombre d'éléments de la bibliothèque, un bouton **Tout afficher**
(`select_everything`, une étape annulable) et un bouton **Choisir** par rubrique (ouvre sa liste « Ajouter depuis ma
bibliothèque »). Rien n'est jamais choisi automatiquement ; la carte disparaît dès que le CV montre quelque chose.

### 3. Règle de propagation (CHANGEMENT)

`model.propagate` **retire** ce qui n'existe plus dans la bibliothèque (partout : expériences, missions, groupes,
pastilles, projets, formations, langues, listes facultatives) mais **n'ajoute plus jamais rien** à un CV, pour aucun type
d'élément (avant : les nouvelles formations, langues et expériences étaient ajoutées à tous les CV). Un nouvel élément
reste masqué dans les CV qui existent et porte la note « Nouveau : masqué dans ce CV » (jusqu'à la fermeture de la
fenêtre, comme pour les missions : notion de session, rien n'est écrit) ; il s'ajoute par l'œil ou par « Ajouter depuis ma
bibliothèque ». L'ordre d'un CV est le sien : un nouvel ordre de la bibliothèque ne le change plus.

Cas « liste absente = tout » : avec `previous`, la liste (rubrique facultative d'un CV, pastilles d'un groupe sans entrée)
est d'abord écrite avec ce que le CV montrait, puis le nouvel élément n'y entre pas. Sans `previous` ce cas ne peut pas être
distingué et n'est pas traité (la fenêtre le fournit toujours). Les CV existants **gardent leurs sélections** : aucune
donnée n'est modifiée à l'ouverture. Conséquences : l'import Markdown, la copie ou le remplacement d'une bibliothèque, et
la fenêtre d'ajout n'ajoutent plus rien aux CV ; l'Accueil compte ce que contient la **bibliothèque** (ses étapes ne
disent rien de ce qu'un CV montre) et l'étape finale « Prêt pour l'export » n'est pas atteinte tant que **tous** les CV
sont vides (message : « Vos CV n'affichent encore rien… », qui mène à Mes CV).

Limite assumée : la note « Nouveau » ne dure qu'une session ; un élément ajouté lors d'une session précédente est masqué sans
note, mais reste dans « Ajouter depuis ma bibliothèque » avec sa recherche.

### 4. Langue d'un CV

`langue` est écrite à la création et **jamais modifiable** : les identifiants d'une bibliothèque n'existent pas dans une
autre (ADR 0013), changer de langue demanderait de refaire la sélection (E6). L'éditeur l'affiche en lecture seule avec
la raison ; Mes CV l'affiche, avec le modèle (« Modèle : Sobre · 1 colonne »), sur chaque ligne. Un CV ne peut référencer que sa
bibliothèque (`model.check_workspace`, message nommant le fichier et l'identifiant ; testé avec deux bibliothèques aux
identifiants différents).

### 5. Sélection fine

Aucun nouveau modèle : l'éditeur de la V2 (œil, glisser-déposer, Alt+Haut / Alt+Bas, flèches, sélection propre au CV ATS,
missions individuelles, pastilles par groupe) est vérifié sur toutes les rubriques et sur des bibliothèques aux identifiants
différents. Ajouts : « **Ajouter depuis ma bibliothèque** » (`cv_editor.LibraryPicker`) sous chaque liste (et pour chaque
format quand la rubrique est séparée) : les éléments non choisis avec un bouton Ajouter qui les montre juste après les
éléments déjà montrés, et une **recherche** quand ils sont 7 ou plus.

### 6. Titres de rubrique

`titres_rubriques: {id de rubrique: texte}` (clé réservée par l'ADR 0013) est maintenant **lue**. Un champ par rubrique
dans l'éditeur (titre standard en indication, 60 caractères au plus, « Rétablir ») ; vide = standard ; la clé disparaît du
fichier quand rien n'est personnalisé (octets identiques à avant). Le titre est du texte : Jinja l'échappe
(`<b>` s'imprime tel quel) ; `model.check` refuse une rubrique inconnue, un texte trop long, un caractère de contrôle ou
de sens de lecture. `resolve` ajoute `titres` (seulement ce que le CV a changé) et les modèles disent
`titres.get('x') or '<titre standard>'` : sans titre personnalisé le HTML est identique (empreintes de
`test_render_golden.py` inchangées). Le titre vaut pour les **deux** formats ; le titre standard de « Compétences »
reste « Compétences techniques » dans le CV graphique.

Tout ce qui dépend d'un titre suit le titre **effectif** (`model.section_title`) : `engine.missing_sections` /
`check_pdf` (comparaison insensible aux sauts de ligne d'un long titre), `pdf_verify.verify_pdf(titles=)` et les refus
d'export, l'aperçu (`pane.titles`), `checks.py` (rubrique vide, rubriques ATS attendues, titre introuvable). Un conseil
(« Le titre de la rubrique … est inhabituel pour un CV ATS », jamais bloquant) signale pour le CV ATS un titre vide
(le standard est imprimé), de plus de 40 caractères ou sans aucune lettre ; il mène au bloc des titres.

### 7. Données

Rien ne change dans le format : `langue`, `apparence`, `titres_rubriques` sont des clés existantes du fichier de CV. Elles
passent par l'enregistrement, le brouillon (`recovery`, espace de travail complet), le paquet de données (fichiers de CV
tels quels) et l'annulation (instantanés complets). La suppression d'un CV reste réelle à l'enregistrement, après copie.

## Écarts et limites

- Pas de copie d'un CV vers une autre langue, pas de changement de langue d'un CV (E6).
- La note « Nouveau : masqué » ne couvre que la session (voir 3).
- Les titres sont communs aux deux formats (pas de titre propre à un format).
- Vérifié hors écran seulement ; le glisser-déposer à la souris n'a jamais été lancé hors écran (inchangé).
