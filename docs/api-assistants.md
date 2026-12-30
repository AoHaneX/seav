# SeaV et les assistants IA

SeaV s'utilise entièrement à la main. Il peut aussi être **piloté de bout en bout par une IA** : l'assistant appelle
une API locale de SeaV (`SeaV.exe --api`), que **ReefKit Tools** expose en MCP et en ligne de commande. Rien ne passe
par Internet, SeaV n'a ni compte ni fournisseur d'IA : c'est l'assistant que vous choisissez qui fait le travail, avec
vos accords.

## Installer

1. Installer SeaV (version avec interface assistant, `>=0.2`) et ReefKit Tools depuis ReefKit Launcher. SeaV doit avoir
   été ouvert **une fois** (il crée alors votre espace de travail).
2. Autoriser les dossiers que l'assistant peut lire ou écrire (CV à importer, PDF à produire) :
   `reefkit-tools config add-dir "C:\Users\moi\CV"`. Sans dossier, l'assistant ne lit ni n'écrit de fichier hors de
   l'espace de travail de SeaV (`import\` et `output\`).
3. Connecter votre assistant à ReefKit Tools (voir `ReefKit-Tools/docs/mcp.md`). Les outils `seav_*` apparaissent.
4. Vérifier : `reefkit-tools doctor` (SeaV `available`), puis `reefkit-tools seav status`.

`seav.read_only` (ReefKit Tools) ne laisse que la lecture : `seav_status`, `seav_search`, `seav_validate`.
`reefkit-tools connectors disable seav` coupe tout l'accès.

## Les douze outils

Chaque outil a un paramètre `action`. Les réponses sont du JSON structuré ; une écriture renvoie `changed`, la nouvelle
`revision` et le nom de la `backup`.

| Outil | Actions |
| --- | --- |
| `seav_status` | `get` (bibliothèques, CV, éléments à confirmer ou à traduire, `revision`, derniers changements, règles), `schema` (genres d'éléments et champs), `journal`, **`preferences`** (les réglages « Génération avec une IA ») |
| `seav_profile` | `get`, `update` (nom, e-mail, téléphone, GitHub, localisation, disponibilité, méthode), **`set_preferences`** (réglages de génération, à la demande de la personne) |
| `seav_library` | `list`, `create` (`copy_from` : copie marquée « à traduire »), `update`, `delete`, `export`, `import` |
| `seav_search` | `find` (`mode: ranked` : une offre d'emploi en entrée, les éléments les plus pertinents d'abord), `similar` (avant d'ajouter), `duplicates`, `list` (genre, parent, statut), `get` (`fields`), `translations` (version de chaque élément dans les autres langues), **`index`** (toute la bibliothèque en lignes compactes, différentielle avec `since_revision`), **`review`** (ce qui attend, par source, et les contradictions gardées) |
| `seav_items` | `add` (`trust`, `validation_mode`), `update`, `set_status`, `confirm` (ids, `all` ou par groupe), **`undo`**, **`resolve`**, **`reassess`**, `archive`, `delete`, `move`, `add_translation`, `link`, `unlink` |
| `seav_import` | `template`, `preview` (n'écrit rien), `apply` (JSON, Markdown ou fichier ; `validation_mode`, `trust`, `uncertain`) |
| `seav_generate` | **`generate`** (un CV complet pour une offre, en un appel), **`plan`** (les mêmes choix sans écrire) |
| `seav_document` | `list` (filtres `type`, `provenance`), `get`, `preview` (`parts`), **`compose`** (un CV entier en un appel), `create` (`type`), `rename`, `delete`, `delete_unique`, `set` (dont `type`), `select` (dont `details`), `reword`, **`fill`** (remplissage mesuré), `unused`, `compare`, **`optimize`** (mise en page seule) |
| `seav_appearance` | `get` (réglages et options), `set`, `reset`, `fix_contrast`, `copy`, `templates`, `apply_template`, `save_template`, `delete_template` (dont la densité `densite` et les sauts de page `pagination`) |
| `seav_themes` | `list` (`scope` : `builtin`, `mine`, `favorites`), `get`, `default`, `set_default`, `create` (`from_cv` ou `apparence`), `update`, `rename`, `duplicate` (avec `apparence` posée par-dessus), `delete`, `favorite`, **`apply`** (`cv`, `cvs`, `library`, `all`), `export`, `import` |
| `seav_validate` | `cv` (`final`, `measure`), `final`, `workspace` |
| `seav_export` | `pdf`, `docx` (Word), `list`, `data_package`, `backups`, `restore` |

Les paramètres sont typés (voir le schéma de chaque outil) ; les lots (`entries`, `ids`, `cvs`) font 100 éléments au plus.
Les identifiants d'éléments sont stables (ex. `exp-1`, `mis-1a2b3c4d`, `sou-1a2b3c4d`) : les lire avec `seav_search list`.

**Réponses courtes.** Toute action accepte `compact: true` : mêmes informations utiles, sans ce qui ne fait que répéter
(étiquettes à côté des champs, règles de `status get`, explication de chaque constat, sauvegarde). Les listes deviennent
`columns` + `rows`, les sélections ne gardent que les identifiants. Sans `compact`, la réponse est complète. Mesure sur les
données de démonstration : 47 025 caractères → 15 909 (−66 %) pour dix lectures courantes ; un CV composé en un appel
`compose` compact : 1 662 caractères au lieu de 8 336 en six appels (−80 %).

## Le CV modulaire : éléments et sous-éléments

Une expérience, une formation, un projet ou une certification porte ses **sous-éléments**, chacun avec son identifiant
stable et choisi un par un par chaque CV :

| Élément | Sous-éléments (genre de l'API) |
| --- | --- |
| expérience | `experience.realisations`, `experience.resultats`, `experience.technologies` (et ses missions) |
| formation | `formation.acquis`, `formation.competences`, `formation.travaux`, `formation.technologies` |
| projet | `projet.realisations`, `projet.responsabilites`, `projet.resultats`, `projet.technologies`, `projet.liens` (texte + adresse) |
| certification | `certification.competences` |

`seav_items add` accepte un sous-élément (`kind: "formation.acquis"`, `parent: <id de la formation>`) ou, à la création du
parent, des listes de textes (`fields: {"titre": …, "acquis": ["…", "…"]}`). `seav_search get` / `list` (`kinds`, `parent`) les
lisent ; `seav_items update` / `move` / `delete` / `confirm` les traitent comme n'importe quel élément (confirmer ou
supprimer un parent emporte ses sous-éléments). Les textes libres d'avant (`description`, `stack`) ne sont **jamais découpés**
automatiquement.

Un CV choisit ce qu'il imprime d'un élément avec `seav_document select` et `details: {id du parent: [ids des
sous-éléments] | "all"}` (même `mode` et `layout` que le reste : l'ordre des identifiants est l'ordre d'impression). **Rien
d'un élément n'est imprimé que ce qui est listé** : un sous-élément ajouté plus tard à la bibliothèque n'apparaît dans
aucun CV existant, supprimer un élément laisse les CV valides, et `seav_document reword` reformule un sous-élément pour un CV
sans toucher à la bibliothèque. `seav_document get` rend les choix (`details`), `preview` les textes imprimés.

## Les garanties (identiques pour tous les clients)

- **Rien d'inventé.** Les consignes des outils interdisent d'inventer expérience, diplôme, certification, compétence,
  date ou chiffre. Chaque élément a un **niveau de confiance** et une provenance (source, date, lot) : ce qui vient du CV ou
  des documents de la personne est utilisable tout de suite (mode `automatic`, par défaut) ; ce qu'un assistant déduit, ce dont
  il n'est pas sûr et ce que le moteur juge douteux (expérience sans période) reste **à confirmer** (ADR 0027).
- **Rien d'existant écrasé en silence.** Remplacer un champ rempli (`items.update`, `profile.update`), supprimer,
  remplacer une bibliothèque, restaurer une sauvegarde : la réponse est `needs_confirmation` (`done: false`), **rien n'est
  modifié** ; l'assistant montre l'aperçu à l'utilisateur et refait l'appel avec `confirm: true` seulement après son
  accord. Les opérations ordinaires (ajouter, créer un CV, sélectionner, reformuler, régler l'apparence) n'en demandent pas.
- **Les éléments à confirmer bloquent l'export final.** `seav_validate final` et `seav_export pdf final: true` refusent un
  CV qui imprime un élément non confirmé (`items_to_confirm`). Un brouillon se produit toujours. L'utilisateur confirme
  dans SeaV (menu Fichier > Éléments à confirmer) ou, sur sa demande, l'assistant appelle `seav_items confirm`.
- **La bibliothèque est la vérité ; un CV peut la reformuler.** `seav_document reword` enregistre un texte propre à un CV
  (`surcharges` dans le fichier du CV), avec l'empreinte du texte d'origine : si la bibliothèque change ensuite, la
  reformulation est signalée `stale`, jamais écrasée.
- **Chaque écriture est réversible et traçable** : validation complète avant écriture, écriture tout ou rien avec une
  copie des fichiers précédents (`backups\<date>-api`), une ligne dans `journal-api.jsonl`, nouvelle `revision`.
- **Accès simultanés.** Un verrou d'écriture court (`.seav-write.lock`) sérialise les écritures (API et fenêtre).
  `base_revision` (la `revision` lue dans `seav_status`) refuse une écriture sur des données qui ont changé : erreur
  `conflict` avec la révision actuelle. La fenêtre ouverte relit les fichiers toutes les 2 s : sans modification en
  cours elle se recharge toute seule (« mis à jour par un assistant ») ; avec des modifications non enregistrées, elle les
  garde et demande quoi faire à l'enregistrement (Recharger / Enregistrer quand même / Annuler, une copie est gardée).
- **Fichiers.** `path` et `dest_dir` doivent être dans un dossier autorisé (contrôlé par ReefKit Tools **et** par SeaV, liens
  et `..` suivis) ; un PDF existant n'est jamais remplacé (`_1`, `_2`…). Photos et bannières image ne se règlent pas par l'API.
- **Local.** Aucun appel réseau.

## Les scénarios

### Enrichir le profil
`seav_status get` → `seav_import template` (forme attendue) → l'assistant lit le CV, l'export LinkedIn ou le portfolio
→ `seav_import preview` (ce qui serait ajouté, fusionné, ignoré ; quasi-doublons signalés) → montre le rapport →
`seav_import apply` (`source` renseignée ; ce qui vient du CV ou des documents est utilisable tout de suite, le reste
attend : voir « Confiance et anciens éléments à confirmer »). Une expérience existante reçoit
de nouvelles missions, ses textes ne changent pas. Pour un ajout isolé : `seav_search similar` puis `seav_items add`.

### Un CV pour une offre d'emploi
1. `seav_search find` avec `mode: "ranked"` et l'offre (ou ses mots-clés) en `query` : les éléments qui y répondent le
   mieux, chacun avec ses meilleures missions, acquis ou pastilles dessous (`children`) ; un simple comptage local des mots
   (rien n'est envoyé, aucun modèle), **c'est l'assistant qui décide** de ce qu'il garde. `limit` / `offset` paginent,
   `kinds` filtre les éléments de premier niveau. Sans rien de pertinent, la liste est vide : ne rien inventer pour la remplir.
2. `seav_document compose` : **un seul appel, tout ou rien** (une validation, une sauvegarde, une ligne de journal).
   `create` (`name`, `type: "unique"`, `format`, `library`…) ou `cv` (un CV existant à compléter) ; `settings` (`title`,
   `hook`, `max_pages`, `sections`…) ; `select` (ce que prend `seav_document select` : `experiences`, `details`,
   `pastilles`, `formations`, `projets`… et `layout`) ; `reword` (`entries`, `clear`) ; `look` (un modèle d'apparence).
   La réponse contient `check` (les contrôles qualité du CV, comme `seav_validate cv`) sauf `check: false`. Une erreur dans
   une partie n'écrit rien.
3. `seav_validate cv` (`measure: true` imprime pour mesurer pages et mise en page) → corriger (un nouvel appel `compose` sur
   `cv`) → `seav_validate final`.
4. `seav_export pdf` (`final: true`, `dest_dir` dans un dossier autorisé) ou `docx`. Plusieurs CV du même profil : `cvs: [...]`.

Les mêmes étapes existent une à une (`create`, `set`, `select`, `reword`, `appearance apply_template`) quand on veut
confirmer à la personne entre deux.

### Un CV complet en un appel (ADR 0027)
Le cas visé : la personne a déjà alimenté SeaV une fois, puis dit à son assistant « voici une offre, fais-moi le meilleur CV
possible ». `seav_generate` fait toute la sélection d'un coup, **sans toucher au profil** :

1. `seav_status get` (`compact: true`) : bibliothèques, CV, réglages, ce qui attend.
2. `seav_generate plan` (facultatif, n'écrit rien) : les mêmes choix que `generate`, avec les raisons (`explain: true`).
3. `seav_generate generate` : `offer` (le texte de l'offre **seul**, pas la demande de la personne), `job_title` lu dans
   l'offre, `theme` (nom ou identifiant), `name`, `target_fill` (réglage : 92 % par défaut), `min_fill` (80 %), `max_pages`,
   `preferred_pages`, `strategy` (`balanced`, `targeted`, `career`, `technical`, `generalist`, `custom`), `cv_type`,
   `formats`, `hook`, `allow_content_enrichment` (ajouter des éléments déjà dans la bibliothèque tant que la page est sous
   `min_fill`), `optimize_layout`. Il cherche dans **toute** la bibliothèque, classe selon l'offre, compose un **nouveau**
   CV, mesure les formats au vrai moteur et ajuste. La réponse est courte : `status` (`ready`, `ready_unmeasured`,
   `needs_attention`), `layout` (`pages`, `fill`, `font_pt` par format, `measurement_status`), `selected` (comptes par
   rubrique), `match` (`strong|partial|weak`), `missing_skills` (ce que l'offre demande et que le profil n'a pas),
   `issues`, `recommendations`, `ready_for_final`. Le profil n'est jamais modifié (vérifié par son empreinte avant/après
   dans les essais).
4. `seav_validate final` puis `seav_export pdf final: true`. Rien n'est envoyé : l'assistant donne le chemin du fichier.

Sans `job_title`, le CV n'a pas de titre et la réponse le dit (`needs_attention`) : un `seav_document set` le règle,
SeaV ne devine jamais un titre de poste. Une offre qui ne recoupe presque rien donne un CV complet mais un `match: weak`
et la liste de ce qui manque : l'assistant le dit à la personne, il n'invente rien. Sans moteur PDF, `generate` répond
`ready_unmeasured` (`measurement_status: unavailable`, une estimation indicative à ~62 lignes par page) et ne retire rien.

Mesures (copie isolée de l'environnement de test, vrai moteur PDF, thème Bubble ; tailles = octets UTF-8 des réponses
JSON, jetons = octets ÷ 4, une estimation, pas un compteur de modèle) :

| Parcours | Appels | Réponses | Jetons (est.) | Durée |
| --- | --- | --- | --- | --- |
| Avant : `status`, `search ranked`, `compose`, `optimize`, `diagnose`, `validate final`, `export pdf` (scénario scripté, la sélection manuelle la plus simple) | 7 | 20 612 o | ~5 150 | 15,4 s |
| Maintenant : `status`, `generate`, `validate final`, `export pdf` | 4 | 5 733 o | ~1 430 | 15,6 s |

Soit −43 % d'appels et −72 % de volume ; la durée ne change pas (le temps est celui de l'impression). Six offres différentes
(Java, Python back-end, front JS/Vue/WordPress, bureau Python/PySide6, QA/automatisation, DevOps peu couvert) : **un appel
chacun**, 12,5 à 14 s, 0,8 à 1,3 ko de réponse, une page sur les deux formats, remplissage 92–93 %, profil inchangé. Le
parcours le plus court sans optimiseur n'est pas comparé : il n'existait pas.
Lire la bibliothèque : `seav_search index` (une ligne par élément, ~2,6 ko pour 43 éléments ; `since_revision` répond 68 o
quand rien n'a changé) remplace une page de `seav_items list` (~34,5 ko pour les mêmes éléments).

### Confiance et anciens éléments à confirmer
- Le réglage « Génération avec une IA » (menu Fichier ; `seav_status preferences`, `seav_profile set_preferences`) choisit le mode
  `automatic` (défaut), `assisted` ou `strict`, les cibles de remplissage, la stratégie et l'enrichissement. Un import dit
  « 20 informations importées, 19 utilisables, 1 à vérifier » ; le doute du moteur (expérience sans période) et ce que
  l'assistant déclare `uncertain` attendent toujours.
- Une valeur qui contredit une valeur existante **n'écrase rien** : l'ancienne reste, la nouvelle est gardée à côté avec sa
  source (`conflit`) ; `seav_items resolve` tranche. `seav_items undo` défait un import, un ajout ou une confirmation
  groupée (copie dans les sauvegardes, `confirm: true`).
- `seav_search review` liste ce qui attend, groupé par source, lot, origine, type ou niveau ; `seav_items confirm` valide
  par identifiants, par groupe ou tout (l'aperçu d'abord, puis `confirm: true`, un lot `val-…` qu'on peut défaire).
- Anciens « à confirmer » (avant ce chantier, par exemple un import fait sans niveau de confiance) : `seav_items reassess`
  avec `sources` (les textes d'origine) relit ces éléments et rend utilisables ceux que la source confirme (`as_trust`,
  `cv_fourni` par défaut) ; **sans source, rien n'est vérifié** (`verified: false`) et rien ne change. Essayé sur une
  copie de l'environnement de test : 138 éléments à confirmer, `reassess` sans source = rien de vérifié, `confirm all` =
  aperçu puis 138 confirmés dans un lot défaisable. Rien n'a été relu sur les données réelles.

### Un CV sur mesure sans toucher au profil
`seav_document create` (`type: "unique"`, `select: "none"`) puis `seav_document select` : le profil n'est jamais modifié, seul
le CV change. `mode: replace` (défaut) écrit la liste exacte **dans l'ordre voulu** (c'est ainsi qu'on réordonne) ; `add` /
`remove` ajoutent ou retirent sans toucher au reste. Expériences : `experiences: [{id, missions: [ids] | "all"}]` ; compétences :
`competences` (catégories) et `pastilles: {catégorie: [pastilles]}` ; les autres rubriques sont des listes d'identifiants.
`liens` choisit les liens du haut du CV (ids de `seav_search list`, genre `lien`) ; sans `liens`, tous s'affichent, et
`all: true` y revient. Un lien masqué pour un format dans le profil le reste.
`layout: graphique | ats` règle un format seul ; `both` (défaut) écrit la liste commune et **efface** la liste propre d'un
format (la réponse le dit : `dropped_own`). Les identifiants se lisent avec `seav_search list`.

Ensuite `seav_appearance` : `get` donne les réglages posés, les valeurs effectives et **toutes les options** ; `set` change des
parties (`espacement`, `tailles`, `decor`, `disposition`, `entete`, `photo`, `couleurs`, `police`, `echelle`, `marges`,
`banniere` (dont `degrade`, `couleur2`, `angle`, `voile`, `filet`, `decorations`, `textes`), `modele`) ; une valeur `null` revient au défaut. Le CV ATS ne suit que `espacement`, `police`, `echelle` et
`marges`. `templates` liste les modèles fournis et ceux de la personne ; `apply_template` (`template`: identifiant ou nom)
donne un thème ou une retouche ; `save_template` garde l'apparence d'un CV sous un nom (ces quatre actions sont les
mêmes que celles de `seav_themes`, qui est à préférer). Enfin `seav_export pdf`
(graphique et/ou ATS) ou `seav_export docx` (Word : une colonne, à retoucher, ne remplace pas le PDF).

### Les thèmes d'apparence
Un thème est le style d'un CV gardé sous un nom : palette, polices et tailles, bannière (unie, dégradé ou image, liseré,
décorations, couleurs des textes), colonnes, marges, puces, photo, densité et cible de remplissage. Jamais de donnée
personnelle, de contenu ni de choix d'éléments. Huit thèmes sont fournis (`bubble`, `abyss`, `coral`, `lagoon`, `minimal`,
`corporate`, `developer`, `paper`) avec quatre retouches (`aere`, `compact`, `centre`, `gauche` : elles ne règlent que
quelques parties) ; ceux de la personne s'y ajoutent. L'identifiant d'un thème est stable, le nom marche aussi.
- `seav_themes list` (`compact: true` : `[id, nom, fourni|perso|retouche]`) puis `get` pour lire le style (`apparence`).
- `apply` donne un thème (`theme`, ou le thème préféré si omis) à un CV (`cv`), plusieurs (`cvs`), une langue (`library`) ou
  tous (`all: true`). Il **remplace le style** (une retouche ne change que ses parties) mais garde les sauts de page du CV
  et le choix d'afficher la photo ; un CV qui a déjà un style différent oblige à répéter l'appel avec `confirm: true` (la
  réponse les liste). Un thème à densité automatique répond `next: document.optimize` : on ajuste ensuite la page.
- `set_default` choisit le thème préféré : `seav_document create` / `compose` (sans `look`) le donne au CV créé ; `theme:
  "none"` n'en donne aucun, `theme: "<id>"` en donne un autre. Une copie (`copy_from`) garde l'apparence de son CV source.
- Changer ou supprimer un thème de la personne demande `confirm: true` ; **un thème modifié ne change jamais les CV qui
  l'ont déjà reçu** (chacun garde sa copie). Les thèmes fournis ne se modifient pas : `duplicate` en fait une copie.
- `duplicate` + `apparence` : « Duplique Bubble avec une palette verte, sous le nom Bubble Green » est un seul appel
  (`theme: "bubble"`, `name: "Bubble Green"`, `apparence: {couleurs: {turquoise: "#1bc56b"}}`). Une image de bannière ne se
  donne pas par l'API : elle vient d'un CV (`create` avec `from_cv`) ou de l'application.
- `export` écrit un fichier `.seavtheme` (réglages, image, miniature ; `file` dans un dossier autorisé, sinon le dossier
  `output` de l'espace de travail ; `confirm` pour écraser) et `import` le relit : une archive qui contient autre chose
  que ses quelques fichiers déclarés (exécutable, dossier, lien, trop gros) est refusée, rien n'est chargé à distance.
  Un nom déjà pris (celui d'un thème fourni aussi) se change avec `name`.
- Le texte « surtitre » (la ligne au-dessus du nom : « PYTHON · BACKEND ») est celui du CV : `seav_document set` avec
  `surtitre` ; son apparence (couleur, affichage) est dans le thème (`entete.surtitre`, `banniere.textes.surtitre`).

### CV de référence et CV uniques
Un CV a un **type** : `reference` (à garder, par défaut) ou `unique` (fait pour une seule candidature, badge « Unique » dans
SeaV), et une **provenance** : `assistant` (créé par l'API, badge « IA ») ou `manual`. Les deux sont indépendantes ; la
provenance se constate, elle ne se règle pas. `seav_document create` marque `assistant` le CV qu'il crée (`type: "unique"`
pour une offre précise) ; `list` filtre par `type` et `provenance`.

« Supprime tous mes CV de candidature unique » : `seav_document delete_unique` **sans** `confirm` rend la liste des CV
concernés (`preview.cvs`, noms compris) : la montrer à la personne ; après son accord, rappeler avec `confirm: true`. Seuls
des CV `unique` partent (tous, ou ceux de `cvs`) ; un CV de référence cité est refusé par son nom et rien n'est supprimé ;
un lot qui ne laisserait aucun CV est refusé ; le profil et les bibliothèques ne sont jamais touchés ; chaque CV supprimé
reste dans la sauvegarde de l'appel.

### Plusieurs langues
`seav_library create` (`code: "en"`, `copy_from: "fr"`) : les textes copiés sont « à traduire » ; l'assistant les traduit
avec `seav_items update` (une traduction retire la marque) puis crée les CV de cette langue ; `seav_validate cv` signale
sans bloquer ce qui reste à traduire.

**Correspondances entre langues** (ADR 0018). Deux éléments de deux bibliothèques sont les versions l'un de l'autre quand
ils sont du même genre et portent la même clé `ref` (`tr-1`, `tr-2`…). `seav_search translations` (`translations.list`)
rend, pour chaque élément de `library`, sa version dans chaque autre langue (`null` : manquante ; sinon `id`, `label`,
`status` : `confirmed`, `a_traduire` ou `a_confirmer`) et le décompte par langue (`missing`, `to_translate`,
`to_confirm`) ; `target`, `kinds`, `missing_only` filtrent. `seav_items add_translation` (`translations.add`) stocke ce que
l'assistant a **écrit** (`entries: [{id, target?, fields}]`, `fields` dans la langue cible) : un nouvel élément lié à `id`,
« à confirmer » sauf `user_confirmed`. SeaV ne traduit rien lui-même, n'écrase jamais l'autre version (une langue qui en a
déjà une est refusée ; ce qui ressemble à un élément existant est rapporté : le relier avec `link`) et ne modifie aucune
autre langue. `link` (`id`, `with_library`, `with_id`) relie deux éléments existants sans toucher à leurs textes ; si l'un a
déjà d'autres versions, la réponse demande `confirm: true`. `unlink` détache une version (rien n'est supprimé).
Une bibliothèque créée avec `copy_from` relie chaque copie à son original.

### Remplir la page, sans rien retirer
`seav_document fill` (`cv`, `formats`) imprime pour de vrai, sans rien garder, et répond par format : `pages`, `words`,
`fill_pct` (part de la dernière page occupée par du texte), `remaining_mm` (place restante), `level` (`spacieux` <
70 %, `equilibre`, `juste` ≥ 97 %, `depasse` : plus de pages que la limite), la part de chaque colonne et des notes
(colonnes déséquilibrées, dernière page presque vide). `verify: true` vérifie que **chaque texte sélectionné est dans le
document imprimé** (`missing`) ; `advice: true` liste, quand il reste de la place, ce que la bibliothèque pourrait encore
ajouter. `seav_document unused` (`format`, `limit`) liste ce que le CV laisse de la bibliothèque (éléments, puis missions,
pastilles et sous-éléments laissés dans les éléments qu'il imprime) ; `seav_document compare` (`cv`, `with_cv`) met deux CV
d'une même bibliothèque côte à côte (ce que seul le premier imprime, seul le second, et le nombre commun).

`seav_document optimize` (`cv`, `goal`, `formats`, `target_fill`, `priority`, `advice`, `apply`) ne change **que la mise en
page** (densité, taille du texte, limite de pages) : aucun mot n'est retiré, raccourci ni reformulé. `goal` : `une_page`
(défaut), `deux_pages`, `auto` (le nombre de pages le plus court qui se lit bien, une ou deux, puis il remplit la dernière),
`libre` (garder les pages d'aujourd'hui et les remplir), `lisibilite` (jamais plus serré, texte plus grand), `espace` (jamais
plus serré, utiliser la place). `target_fill` (60 à 98, défaut : celui du CV, sinon 90 ; les préréglages de l'application
sont Aéré 80, Équilibré 90, Dense 95) est la part de la dernière page à remplir : trop vide, le texte (jusqu'à 11 pt environ),
les interlignes et les espaces grossissent, les colonnes se rééquilibrent ; trop plein, ils se resserrent sans passer sous la
limite de lisibilité. `priority` : `equilibre` (défaut) et `lisibilite` suivent l'échelle typographique (ADR 0025 : le texte et l'interligne grossissent d'abord, les espaces s'arrêtent à 150-160 %) ; `espaces` garde l'ancienne échelle, où les espaces grossissent avant le texte. `advice: true` ajoute à la réponse, quand le
CV reste plus vide que la cible (le texte ne dépasse pas 11 pt, l'en-tête ou un bloc entier limite), la liste classée de ce que
la bibliothèque pourrait encore y mettre (`candidates` : missions des expériences imprimées, expériences, projets, pastilles,
compétences, formations…, avec `fits` : tient dans la place restante ; `select` : les arguments de `document select` qui
ajoutent ceux qui tiennent). **Rien n'est ajouté tant que la personne n'a pas dit oui** : proposez, puis appelez `document
select` (`mode: add`) et `document fill` pour vérifier. Exemple : « optimise ce CV sur une page, remplissage 92 %, lisibilité
d'abord, puis dis-moi ce que je pourrais encore ajouter » = `optimize` avec `goal: une_page`, `target_fill: 92`, `priority:
lisibilite`, `advice: true`. Le niveau (`densite.niveau`) va de −6 à +24 par huitièmes ; l'échelle du texte d'un CV va de 75 à
160 %. Chaque palier est imprimé pour de vrai (17 à 20 impressions, une quinzaine de secondes avec les deux formats). Avec les deux formats (le défaut), le CV graphique puis le CV ATS sont cherchés chacun sur leur échelon : `densite.niveau` pour le graphique, `densite.niveau_ats` pour l'ATS (son texte est plus gros, il se remplit plus vite) ; la réponse donne `rung` et `rung_ats`, et `after` chaque format. Un seul format demandé : seul son échelon bouge, l'autre garde le sien (`density.rung_of`) et, non mesuré, est signalé dans `warning` ; une densité personnalisée est remplacée.
`apply: false` (ou `dry_run`) ne fait que mesurer. Si la densité a été choisie (compact, aéré, personnalisé) ou si la
limite de pages va baisser (`une_page`, `deux_pages`), la première réponse demande `confirm: true`. La réponse donne
`backup` et `undo` : la liste, dans l'ordre, des appels qui rétablissent la densité et la limite d'avant. Quand rien ne tient,
`ok` est faux et `suggestions` dit quoi faire (plus de pages, l'autre format, quelles entrées longues couper : un choix
éditorial, à faire seulement à la demande de la personne). Raccourcir ou retirer du contenu est un autre geste
(`document select`, `reword`), jamais un effet de `optimize`.

### Diagnostiquer, améliorer, vérifier (ADR 0025)
Tout est local et sans modèle : des règles, des impressions réelles, et rien d'écrit sans `apply: true`.

- `seav_document diagnose` (`cv` | `cvs` | `all`, `formats`, `measure`, `detail`, `target_fill`, `only_issues`) : par CV, `pages`,
  `fill` (% de la dernière page), `columns` (principale, latérale), `font_pt`, `spacing_pct`, `available` (ce que la
  bibliothèque pourrait encore ajouter : missions, compétences, projets…) et `issues`, chacun avec un identifiant stable
  (`layout.underfilled`, `layout.unbalanced_columns`, `layout.spacing_excess`, `layout.small_font`, `content.experience_thin`,
  `content.unused_projects`, `content.to_confirm`, `check.*`…), une gravité (`error` : certain ; `recommendation` : conseil
  éditorial ; `suggestion` : option) et, en `detail: full`, le message, les éléments concernés, les `actions` possibles et
  `auto` (SeaV sait le corriger seul). `detail: ids` ne rend que les identifiants (suffixés du format quand il est seul
  concerné). Plusieurs CV : seuls ceux qui demandent une intervention sont listés, les autres sont dans `clean`.
  `measure: false` ne juge que les réglages, sans impression : `pages` et `fill` valent alors `null`, jamais 0 % ni « page
  pleine » (voir « Diagnostics sans mesure », ADR 0026).
- `seav_document suggest` (`cv`, `format`, `offer`, `limit`, `measure`) : ce que la bibliothèque pourrait ajouter, classé
  (missions des expériences imprimées d'abord), avec `relevance` (0-100 face au titre, aux compétences du CV et à l'offre),
  `impact_pct` (part de page, estimation) et `fits`. Chaque ligne se choisit seule ; `select` donne l'appel `document select`
  qui ajoute celles qui tiennent. Le classement est local, déterministe et expliqué : `matched_keywords`,
  `related_keywords`, `reason`, `confidence`, `score_parts` (direct, transférable, complémentarité, redondance). Par
  défaut seul ce que la personne a confirmé est proposé ; `include_pending` ou `draft_mode` ouvrent aussi les éléments « à
  confirmer » (`status: to_confirm`, jamais confirmés à sa place), `confirmed_only` les refuse explicitement ; le nombre
  d'éléments pertinents retenus est `pending_relevant`. Rien n'est ajouté.
- `seav_document improve` (`cv`, `mode`, `goal`, `target_fill`, `priority`, `formats`, `lock`, `offer`, `max_iterations`,
  `apply`, `confirm`) travaille sur une copie, d'après des impressions réelles : `mode: layout` (défaut) ne change que la
  densité et la limite de pages, le contenu est strictement le même ; `enrich` ajoute en plus des éléments **de la
  bibliothèque** qui tiennent dans la place restante (le plus pertinent d'abord, un tour trop gros est refait plus petit) ;
  `full` retire en plus, pour tenir la limite, les missions, pastilles, projets et certifications les moins utiles à
  l'`offer` (`confirm: true` ; la bibliothèque n'est jamais touchée). `goal` : `auto`, `one_page`, `two_pages`,
  `readability`, `space`, `fill` (ou un objectif de `optimize`) ; `priority` : `balance`, `text`, `spacing`. `lock` :
  `theme`, `layout`, `colors`, `fonts`, `banner`, `content`, `pages` (thème, couleurs, polices et bandeau ne sont jamais
  modifiés par `improve` ; `pages` refuse un résultat qui changerait la limite). `min_font_pt` / `max_font_pt` (5–14 et 6–16)
  bornent le texte courant. Chaque format est optimisé sur son propre échelon. Le travail
  s'arrête de lui-même : plus rien à ajouter, aucun progrès (les ajouts sans effet sont retirés), régression (le meilleur
  état est gardé), `max_iterations` (1 à 6, défaut 3). La réponse donne `before` et `after` (remplissage, pages, taille du
  texte, espacements, problèmes), `added`, `removed`, `invariants` (`kept` : thème, couleurs, polices, bandeau, contenu),
  `regressions` et `verdict` : `improved`, `no_change`, `regression`, `invariants`, `not_fitting` (seulement quand le contenu
  ne tient vraiment pas), `blocked_by_lock`, `insufficient_content`, `render_unavailable`, `timeout`, `measurement_failed`,
  `cancelled`, `conflict`, avec `retryable`, `content_modified`, `layout_modified` et `available_actions` (voir ADR 0026). Avec
  `apply: true` et un verdict `improved`, le CV est écrit et la réponse donne `backup` et `restore` (l'appel qui remet le CV).
- `seav_document restore` (`cv`, `backup`, `list_backups`, `confirm`) remet **un CV** comme dans une sauvegarde (la bibliothèque et
  les autres CV restent) ; `list_backups: true` liste les sauvegardes qui le contiennent, `backup: last` (défaut) prend la plus
  récente qui diffère ; l'état remplacé est sauvegardé à son tour, et la réponse demande `confirm: true` d'abord.
- `seav_document compare` accepte en plus `with_backup` (un CV contre une de ses sauvegardes), `layout_diff: true` (seulement ce
  qui diffère : taille du texte, espaces, interligne, limite de pages, apparence) et `measure: true` (pages, remplissage,
  colonnes et problèmes des deux, imprimés).
- `seav_document verify` (`cv`, `formats`, `file`) lit le vrai PDF (ou `file`, un PDF exporté, avec un seul format) :
  pages face à la limite, taille de la feuille, texte sélectionnable, chaque texte choisi présent, liens cliquables, images
  (aucune en ATS), ordre de lecture ATS, colonnes ou en-tête coupés. `validated` n'est vrai que si tout a été vérifié et
  réussi ; si le moteur PDF échoue, `limitation` le dit et rien n'est déclaré validé. Chaque format a une `checklist` (chaque
  contrôle vaut `passed`, `failed`, `not_applicable`, `not_performed` ou `unavailable` : pages, taille de la feuille, texte,
  informations manquantes, liens, images, ordre de lecture, contraste, recouvrement des éléments d'une colonne, débordement,
  en-tête coupé ou trop haut, dernière page presque vide, rubriques vides), `advice` (les contrôles non bloquants en échec) et
  `details`. `not_checked` liste ce qui n'est pas mesuré (titre isolé en bas de page, ligne isolée, pied de page, comparaison
  aperçu/PDF) ; avec `file`, rien n'est mesuré et la réponse le dit (`warning`).
- `seav_document render` (`cv`, `format`, `pages`, `width`, `dest_dir`) écrit des images PNG des pages du vrai PDF
  (jamais de données dans la réponse : des chemins) pour un contrôle visuel, sur demande.

Économie de jetons : `compact: true` partout ; `diagnose` avec `detail: ids` et `all: true` ne rend que les CV à traiter ;
`improve` ne répond que par les écarts. Exemple d'enchaînement autonome : `diagnose` → `improve` (`apply: false`) → montrer
le gain → `improve` (`apply: true`) → `verify` → au besoin `restore`.

### Diagnostics sans mesure et moteur PDF indisponible (ADR 0026)
- `seav_status get` donne `capabilities` : `html_render`, `pdf_render`, `docx_export`, `content_diagnosis`,
  `layout_measurement`, `layout_estimation` (faux : SeaV n'estime pas une mise en page sans l'imprimer) et, quand le moteur
  ne peut pas imprimer, `pdf_render_reason` (`render_engine_unavailable`) et `pdf_render_detail`. SeaV ne lance pas
  d'impressions tant que le moteur est connu indisponible et ne contourne jamais ses protections (pas de `--no-sandbox`).
- Chaque réponse de mesure dit `measurement_status` (`measured`, `not_requested`, `unavailable`, `timeout`, `failed`,
  `refused`, `partial`) et, par format, la raison (`render_engine_unavailable`, `timeout`, `render_failed`). Une mesure
  absente vaut `null`, jamais 0 % ni une page pleine ; un diagnostic sans mesure juge le contenu et les réglages, et ajoute
  `measure.unavailable` (`suggestion`, `retryable`). Un CV vide répond `content.empty` (« Votre CV ne contient pas encore
  suffisamment d'informations pour être optimisé… ») et `improve` renvoie `insufficient_content`, sans impression.
- La taille du texte vient d'une seule source (`typography.py`) : `font_pt` est la taille configurée, `font_measured_pt`
  celle que le moteur a dessinée, `font_source` dit laquelle (`configured` | `measured`).
- Un échec d'impression ne dit rien du CV : `improve` répond `render_unavailable`, `timeout` ou `measurement_failed` avec
  `retryable`, `available_actions` (`diagnose_content`, `suggest_content`, `inspect_layout_settings`), `content_modified:
  false` et `layout_modified: false` ; rien n'est retiré ni remplacé.
- `seav_appearance fix_contrast` (`cv`, `apply`) corrige au plus petit pas les couleurs qui ne se lisent pas (texte,
  titres, texte d'en-tête choisi à la main, couleurs d'une bannière unie ou dégradée, voile d'une image) : la teinte, le style et
  le modèle de bannière restent. `apply: false` (défaut) liste `changes` (avant, après, contraste avant et après) et
  `remaining` ; `apply: true` écrit, rend `backup` et `undo`. Dans l'application : « Corriger automatiquement le contraste »
  (page Apparence, carte Couleurs), annulable d'un clic.

### Corriger et optimiser
`seav_validate cv` / `workspace` (liens, texte d'exemple resté, doublons, éléments à confirmer, mise en page) ; `seav_search
duplicates` ; reformulations par CV ; `seav_appearance set` (modèle, couleurs, police, échelle, marges, espacement, titres, décor, colonnes) ; au besoin
`seav_export restore` pour revenir en arrière (l'état courant est sauvegardé d'abord).

## Appeler l'API sans ReefKit Tools

```powershell
'{"api":1,"op":"status.get","args":{}}' | Set-Content demande.json -Encoding utf8
.\SeaV.exe --api demande.json reponse.json     # réponse : {"ok":true,"result":{…}} ou {"ok":false,"error":{…}}
```

Enveloppe de la demande : `{"api": 1, "op": "domaine.action", "args": {…}, "dry_run": false, "allow_dirs": ["C:/…"]}`.
`dry_run` valide et dit ce qui changerait, sans rien écrire. Codes d'erreur stables : `invalid_input`, `not_found`,
`permission_denied`, `conflict`, `locked`, `not_configured`, `data_error`, `io_error`, `unsupported`, `internal`.
`SeaV.exe` étant une application sans console, le résultat est dans le fichier de réponse. En développement :
`python -m seav --api demande.json reponse.json`. Le fichier `assets/agent.json` (`{"api": 1, "version": "…"}`) annonce
l'interface sans lancer l'application ; il suit `__version__` (test).

## Limites connues

- Pas d'interrupteur « Assistants IA » dans les réglages de SeaV : l'accès se coupe dans ReefKit Tools.
- Photo et bannière image : à régler dans SeaV (page Apparence).
- Un PDF de SeaV a du vrai texte, des polices incorporées (sous-ensembles), des liens, sa langue, son titre et son auteur ;
  il n'est pas balisé et le texte y est écrit lettre par lettre : un éditeur de PDF ne reconstruit pas toujours des
  paragraphes. Pour un fichier à retoucher, utiliser `seav_export docx`.
- Les thèmes personnels sont dans le dossier `themes` de l'espace de travail (et leurs réglages préférés dans
  `reglages.json`) : ils ne sont ni dans le paquet de données ni dans les sauvegardes ; `export` les met à l'abri.
- Une fenêtre qui se recharge après un changement d'assistant revient à l'Accueil.
- Le connecteur et l'API n'ont pas été essayés avec un assistant réel de bout en bout, seulement par session MCP de test.
- `seav_generate` ne comprend pas le sens d'une offre : il reconnaît les technologies et pratiques d'un petit lexique
  (avec leurs graphies et leurs technologies voisines, dites « proche de… » et jamais présentées comme maîtrisées) et compte les
  autres mots pour bien moins (`offer_match`, ADR 0026). Il ne lit pas les PDF, ne vérifie pas qu'une expérience est vraie et ne traduit rien. Sans moteur
  PDF il fabrique le CV mais ne mesure pas la page (`ready_unmeasured`, estimation donnée à titre indicatif).
- Les contrôles « titre de rubrique seul en bas de page », « ligne isolée » et « position du pied de page » restent
  `not_performed` : le moteur d'impression ne donne pas les coupures de page de façon fiable. L'aperçu et le PDF viennent du
  même moteur ; on ne les compare pas, le PDF est lu directement. Le défilement synchronisé des deux aperçus n'existe pas
  (la visionneuse PDF de Chromium n'offre aucune API de défilement).
- Dans un bac à sable qui interdit à Chromium de créer son bureau (objet de tâche Windows avec la limite d'interface
  « bureau », certains lanceurs d'agents), Qt WebEngine s'arrête avec le code 2147483651 (0x80000003) : SeaV le détecte
  avant d'imprimer et répond `internal` avec la cause, sans jamais désactiver les protections de Chromium (`--no-sandbox`
  n'est pas utilisé). Lancer SeaV hors de ce bac à sable, ou lui accorder l'accès au bureau, règle le problème ; les
  opérations qui n'impriment pas (`status`, `items`, `document get`…) fonctionnent partout.
- Deux exports du **même** CV lancés en même temps peuvent se disputer le nom du fichier (« Le PDF n’a pas pu être écrit ») :
  les relancer l'un après l'autre.
- `search find` `mode: ranked` compte des mots (racine de six lettres, mots vides français et anglais) : il ne comprend
  pas le sens, il ne connaît pas les synonymes. Les mots rares pèsent plus que les mots fréquents de la bibliothèque.
- L'import (`seav_import`) n'écrit pas les sous-éléments : il crée les éléments, puis `seav_items add` (`formation.acquis`…)
  ajoute les sous-éléments, un par un ou en liste à la création du parent.
- Le CV ATS imprime les sous-éléments choisis ; sa feuille de style masque encore le texte libre (`detail`) des formations
  après la première (comportement d'avant), alors que le fichier Word l'écrit pour toutes.
