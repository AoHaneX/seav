# 0006 — Mes CV (étape E4) : gestion des CV et sélections propres à chaque format

Date : 2026-12-18. Statut : adoptée. Elle **précise** [`0004`](0004-modele-v2.md) et [`0005`](0005-profil-e3.md) avant la
première ouverture d'un dossier V2 chez l'utilisateur : le format reste `format_version: 2`, sans migration v2 → v2.1
(aucun dossier V2 réel n'existe encore). Les ajouts sont **additifs** : un fichier `cvs/<id>.yaml` écrit avant E4 reste
valide et s'imprime à l'identique.

## Décisions

### Gérer un nombre quelconque de CV

- **Identifiant** : le nom du fichier, un « slug » ASCII (`Développeur web` → `developpeur-web`), sans collision
  (`-2`, `-3`…) avec les CV de la liste **et** avec ceux dont le fichier est encore sur le disque parce que leur
  suppression n'est pas enregistrée. Il n'est jamais montré ni modifié : renommer un CV ne change que `nom`, donc ni le
  fichier ni les noms de sortie (`CV_<prénom>_<id>`).
- **Nom** : unique (sans tenir compte de la casse, des accents composés ni des espaces en trop), 60 caractères au plus,
  sans caractère de contrôle ; le message français est affiché sous le champ, le bouton reste grisé tant que le nom est
  refusé.
- **Ordre** : `ordre` (1, 2, 3…) renuméroté à chaque création, déplacement ou suppression ; tous les endroits qui
  listent les CV (Mes CV, Exports, choix de l'aperçu, Accueil, panneau d'export) lisent l'ordre de la fenêtre.
- **Créer** : depuis un CV existant (copie complète : sélections, réglages de format, accroche) ou **vide, basé sur le
  profil** (tout ce que contient le profil est affiché, le titre reprend le nom, accroche vide, format graphique, une
  page). « Dupliquer » dans la liste copie tout de suite (« X (copie) », « X (copie 2) »…, jamais « X (copie) (copie) »).
- **Supprimer** : jamais le dernier CV ; confirmation explicite (« Garder ce CV » est le bouton par défaut et celui
  d'Échap). La suppression est un **changement d'état de la fenêtre** : le CV quitte les listes, Ctrl+Z le ramène, et le
  fichier n'est retiré qu'à l'enregistrement, dans le même lot tout ou rien que le reste, **après** une copie dans
  `backups/<horodatage>/cvs/`. Un échec remet le fichier supprimé en place.
- `model.save_model(..., removed=[ids])` est le seul chemin qui efface un fichier `cvs/` ; sans `removed`, aucun fichier
  n'est jamais supprimé (décision de l'ADR 0004). Il refuse un identifiant à la fois enregistré et supprimé, un
  identifiant invalide et un fichier d'un format plus récent.

### Sélections propres à un format

Une sélection (expériences et missions, compétences et pastilles, projets, formations, langues, certifications, centres
d'intérêt, compétences transversales, compléments) est **partagée** par défaut : une seule liste, dans le CV. Un CV peut
donner à un format sa propre liste sous `formats.<graphique|ats>.<clé>` (`model.FORMAT_SELECTIONS`) :

```yaml
formats:
  ats:
    rubriques: [profil, competences, experiences]
    projets: [bibliotheque]          # le CV ATS ne montre que ce projet
```

- `model.selection(cv, format, clé, défaut)` rend la liste du format si elle existe, sinon la liste partagée ;
  `resolve` n'utilise que cela, donc un élément masqué dans un format est **absent** du HTML et du PDF de ce format
  (testé sur le texte et les liens `/URI` du PDF imprimé, dans les deux sens).
- `make_separate(profil, cv, rubrique, format)` copie la liste partagée dans le format (clé facultative absente : tous
  les identifiants du profil, dans l'ordre du profil) ; `make_shared(cv, rubrique)` retire les listes des deux formats
  (retour au partagé, sans question, annulable). Les clés d'une rubrique sont dans `model.SECTION_SELECTIONS`
  (la rubrique « Compétences » regroupe `competences` et `pastilles`).
- **Pastilles** : `pastilles` est un dictionnaire `{groupe: [ids de pastilles]}` dans le CV ou dans un format ; un
  groupe absent montre toutes ses pastilles, une liste égale à toutes les pastilles dans l'ordre du profil est retirée
  (les pastilles ajoutées plus tard apparaissent alors).
- **Validation** : mêmes règles que pour le CV (identifiants connus, pas de doublon, types), avec des messages français qui
  nomment le fichier et le format (`cvs/web.yaml / format ats : le projet « x » n’existe pas dans le profil.`).
- `normalise_cv` fixe l'ordre des clés (clés du CV, puis `pastilles` et les listes facultatives, puis le reste ; dans un
  format : `rubriques`, les sélections, le reste) et lit une clé nue (`pastilles:`) comme vide : ouvrir puis enregistrer
  un fichier existant le laisse identique octet pour octet.

### Propagation

> **Remplacé en partie par l'[ADR 0015](0015-creation-et-selection-des-cv.md)** : `propagate` n'ajoute plus rien à un CV (les nouveaux éléments restent masqués) ; le reste, dont le rôle de `previous` pour les listes « tout afficher », est précisé là.

`model.propagate(profil, cvs, previous)` garde ses règles (éléments disparus retirés, nouvelles formations, langues et
expériences ajoutées, nouvelles missions, catégories, pastilles et projets masqués) et les applique aussi à chaque liste
propre à un format et aux listes de pastilles. Comme un CV peut maintenant masquer une formation, une langue ou une
expérience, **`previous` (le profil auquel les CV ont été accordés la dernière fois) est indispensable** pour distinguer
« nouveau » de « masqué exprès » : sans lui, tout ce qui manque serait réaffiché. `document.save_state` ne propage donc
pas lui-même ; la fenêtre le fait avec `_synced` (voir `architecture.md`).

### Fenêtre

- La couche transitoire (`forms.py`, `visibility.py`, `document.build_pages` / `sync_pages` / `to_model`,
  `EditorLimitError`) disparaît : l'éditeur de CV travaille directement sur le dictionnaire V2 du CV
  (`self.cvs`, dictionnaire ordonné modifié sur place) ; l'enregistrement est natif (`document.save_state`).
- Les instantanés d'annulation couvrent profil + tous les CV + apparence : créer, renommer, déplacer, supprimer, réglages
  et sélections s'annulent et se rétablissent.
- « Nouveau : masqué dans ce CV » : une ligne absente du profil à l'ouverture de la fenêtre et masquée dans le CV porte
  cette note jusqu'à ce qu'on l'affiche (notion de **session**, rien n'est écrit dans les fichiers).
- Glisser-déposer : `QDrag` avec un type MIME propre (`application/x-ateliercv-row`) ; le dépôt ne fonctionne qu'à
  l'intérieur de la même liste ; trait d'insertion visible, défilement automatique près des bords. Alt+Haut / Alt+Bas et
  les flèches font la même chose au clavier ; chaque déplacement est annoncé dans la barre d'état.

## Écarts et limites

- **Liens par CV** : la consigne parlait de « liens ? » ; non faits. Les liens gardent leurs réglages `masquer_graphique` /
  `masquer_ats` du profil (ADR 0005).
- **Interface** : seul l'interrupteur « Choisir autrement pour le CV ATS » existe ; le modèle accepte des listes propres à
  chacun des deux formats (le CV graphique modifie sa liste propre si elle existe, sinon la liste partagée) et l'interrupteur
  de retour les retire toutes les deux.
- Les missions d'une expérience masquée sont gardées **pour la session** ; après une réouverture, une expérience
  réaffichée reprend toutes ses missions.
- Une nouvelle pastille d'une catégorie qui a déjà une liste explicite reste masquée ; une catégorie sans liste les
  montre toutes.
- Un seul éditeur de CV, reconstruit pour chaque CV ouvert (pas d'onglet par CV).
- `document.validate_max_pages` est retiré (code mort : le nombre de pages se choisit dans une liste de 1 à 5).
- `QDrag.exec` n'a jamais été lancé hors écran : les gestionnaires de dépôt sont testés avec des événements synthétiques ;
  la souris réelle reste à recetter sur un vrai bureau.
