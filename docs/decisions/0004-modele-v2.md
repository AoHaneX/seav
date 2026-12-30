# 0004 — Modèle de données V2 : un profil commun, un fichier par CV, des identifiants stables

Date : 2026-12-18. Statut : adoptée (étape E2 de la V2) ; précisée par [`0005`](0005-profil-e3.md) (étape E3).

## Contexte

Le modèle V1 répartit les données dans `data/profil.yaml`, `experiences.yaml`, `competences.yaml`, `projets.yaml` et
dans quatre fichiers `versions/<nom>.yaml` dont la liste est figée dans le code (`PROFILES`). Il a trois défauts pour
la V2 : les formations, langues, liens et stages ne sont identifiés que par leur **position** (une suppression ou un
tri casse les CV qui s'y réfèrent) ; une seule expérience « principale » peut avoir des missions ; le nombre de CV est
fixe. Les rubriques à venir (certifications, centres d'intérêt, compétences transversales, compléments), les éditeurs
de l'étape E3 et la gestion des CV de l'étape E4 demandent un modèle ouvert, sans changer le HTML imprimé.

## Décision

Le dossier de travail passe au **format 2** :

```
profil.yaml            le profil professionnel commun (un seul fichier)
cvs/<cv_id>.yaml       un fichier par CV
styles/theme.css       inchangé (l'apparence par CV est l'étape E5)
backups/  output/      inchangés
```

Les deux sortes de fichiers commencent par `format_version: 2`. Un fichier de format plus récent est **refusé**
(message français, rien n'est écrit, y compris à l'enregistrement) ; un fichier sans `format_version` ou d'un format
plus ancien est refusé aussi.

### `profil.yaml`

`format_version`, puis les champs d'identité de la V1 sous les mêmes noms (`nom`, `localisation`, `email`,
`telephone`, `disponibilite`, `github`, `a_confirmer`, `recommandations`, `methode`) et :

| Clé | Forme |
|---|---|
| `liens` | liste de `{id, label, url, masquer_ats, masquer_graphique}` |
| `langues` | liste de `{id, nom, niveau}` |
| `formations` | liste de `{id, titre, organisme, periode, detail}` |
| `experiences` | liste de `{id, poste, entreprise, contrat, periode, affichage, description, missions}` ; `missions` = `{id de mission: texte}` |
| `competences` | `{id de groupe: {titre, elements: [{id, texte}]}}` (pastilles identifiées depuis E3, voir `0005`) |
| `projets` | `{id de projet: {nom, type, description, stack, url, masquer_ats, masquer_graphique}}` |
| `certifications`, `centres_interet`, `competences_transversales`, `complements` | listes d'éléments à `id` (formes et rubriques correspondantes : `0005`) |
| `recommandations` | liste de `{id, citation, auteur}` |

Toutes les expériences sont de même nature. `affichage` ne sert qu'à garder le HTML identique : `missions` imprime le
bloc de l'expérience principale (« contrat · période » puis la liste des missions choisies par le CV), `description`
imprime le bloc d'un stage (« contrat · période » puis le paragraphe). La migration donne `missions` à l'ancienne
expérience principale et `description` à chaque stage (avec `contrat: Stage`, que le modèle imprimait déjà en dur).
`masquer_graphique` est nouveau (faux par défaut) et reprend le nom de `masquer_ats`.

### `cvs/<cv_id>.yaml`

`format_version`, `id` (= nom du fichier : minuscules, chiffres et tirets, 64 caractères au plus, jamais un nom
réservé de Windows comme `con` ou `nul`), `nom` (nom affiché : « Généraliste »...),
`ordre` (entier ; la liste des CV est triée par `(ordre, id)`), `titre`, `accroche`, `template` (`visuel.html` ou
`ats.html`, la mise en page par défaut), `max_pages` (1 à 5) et les **sélections**, toutes par identifiant et ordonnées :

- `experiences` : `[{id: <id d'expérience>, missions: [<ids de missions>]}]` ;
- `competences`, `projets`, `formations`, `langues` : listes d'identifiants ;
- `certifications`, `centres_interet`, `competences_transversales`, `complements` : listes d'identifiants **facultatives** (clé absente = tous les éléments du profil, voir `0005`) ;
- `formats` : `{graphique: {rubriques: [...]}, ats: {rubriques: [...]}}` (V1 : `rubriques_visuel` et `rubriques_ats` ;
  identifiants de rubriques inchangés : `profil`, `competences`, `experiences`, `projets`, `formation`, `langues`).

Un identifiant absent d'une sélection signifie « masqué » (comme en V1). Un identifiant inconnu est une erreur de
validation (message français qui nomme le fichier et l'identifiant). Les réglages propres à un format (E4) s'ajouteront
dans `formats.<format>` sans changer `format_version` : la structure est volontairement additive, et les clés
inconnues sont conservées à l'enregistrement.

### Identifiants

Chaînes ; uniques **par genre** dans un profil ; jamais réattribuées à un autre élément. Les identifiants de la
migration sont **déterministes** : les clés V1 sont conservées (`#1`, `budget`, `scripts`...), les éléments de liste
reçoivent `<préfixe>-<n>` (`lie-1`, `lan-1`, `for-1`, `exp-1`, `rec-1`). Ceux que crée l'application (`model.new_id`) sont
`<préfixe>-<8 chiffres hexadécimaux>` tirés au hasard et ne coïncident jamais avec un identifiant existant que
l'appelant fournit. Limite assumée : « jamais réutilisé après suppression » repose sur la probabilité (2⁻³² par
paire) et non sur un registre des identifiants supprimés ; l'appelant peut ajouter les identifiants qu'il vient de
supprimer à `existing`. Un registre serait à ajouter si un CV sauvegardé devait un jour pouvoir être rouvert sur un
profil plus récent.

### Modules

- `model.py` (sans Qt) : constantes, `new_id`, `ensure_ids`, `normalise_profile` / `normalise_cv` (valeurs par défaut,
  conversions, ordre des clés, clés inconnues conservées), `check` / `validate`, lecture et écriture
  (`load_profile`, `load_cv`, `cv_ids`, `load_model`, `save_profile`, `save_cv`, `save_model`) et `resolve`.
- `migration.py` (sans Qt) : `convert_v1` (conversion pure), `migrate_if_needed`, `MigrationReport`.
- `model.resolve(profil, cv, format)` renvoie exactement ce que les modèles Jinja consomment pour **un** format : liens
  déjà filtrés, expériences résolues (le texte des missions choisies, dans l'ordre du CV), compétences, projets,
  formations et langues dans l'ordre du CV, ordre des rubriques du format. `base.html` ne fait plus aucune
  recherche par identifiant. Les projets et formations masqués ou vides restent dans la liste avec `visible: false`,
  pour que le HTML garde exactement les mêmes blancs que la V1 (les empreintes de `tests/test_render_golden.py`
  n'ont pas changé).

## Migration V1 → V2

Détection : `data/profil.yaml` existe et `profil.yaml` n'existe pas. Rien à faire pour un dossier V2 ou vide.

1. **Contrôle à blanc** : la conversion est faite en mémoire. Une donnée qui ne se convertit pas fidèlement (une
   mission, un projet ou un groupe qu'un CV montre mais qui n'existe pas ; un doublon ; une rubrique inconnue ; un
   YAML illisible, un dossier `data/`, `versions/` ou `styles/` qui est un raccourci ou une jonction) arrête tout
   **avant la moindre écriture**, avec un message français. Les erreurs de lecture et de cohérence nomment le fichier
   V1 ; celles de la validation finale citent les noms du nouveau format (`profil.yaml` = le dossier `data`,
   `cvs/<nom>.yaml` = `versions/<nom>.yaml`), et le message le rappelle. Deux refus sont des changements assumés par
   rapport à la V1, qui rendait ces données : une sélection qui nomme deux fois le même élément (doublon permis par
   les fichiers V1) et un seul fichier de version invalide (la V1 n'échouait que pour ce CV, la V2 refuse d'ouvrir le
   dossier tant qu'un fichier V1 n'est pas corrigé à la main). Une date YAML non entre guillemets (`periode:
   2025-09-01`) devient le texte `2025-09-01`, comme la V1 l'imprimait.
2. **Sauvegarde** de `data/`, `versions/` et `styles/theme.css` dans `backups/migration-v1-<horodatage>/`, chaque fichier
   copié étant vérifié par empreinte SHA-256. Un échec laisse le dossier V1 intact et le message donne l'emplacement de
   la copie.
3. Conversion refaite sur les fichiers, écriture dans un dossier de préparation `.migration-v2-staging/`, relecture et
   comparaison avec ce qui a été construit.
4. **Mise en place** : `cvs/` d'abord, `profil.yaml` en dernier (c'est le point de validation) ; relecture depuis
   l'emplacement final. Un échec défait la mise en place : le dossier redevient le dossier V1.
5. Seulement ensuite, suppression des fichiers V1 **que la sauvegarde contient à l'identique**, puis des dossiers
   `data/` et `versions/` s'ils sont vides. Les autres fichiers (notes de l'utilisateur) ne sont pas touchés. `backups/`
   n'est jamais vidé, `output/` n'est jamais touché.

Reprise après interruption : un dossier de préparation oublié est supprimé et refait ; un `cvs/` laissé par un essai
interrompu avant la validation est **mis de côté** dans `backups/migration-v1-.../v2-ecarte/` (et remis en place si la
mise en place échoue). **Un `profil.yaml` V2 gagne toujours** : un dossier qui en a un n'est jamais converti de
nouveau, même si des fichiers V1 traînent (un fichier verrouillé n'a pas pu être supprimé, ou retour d'une version
plus ancienne). Ces fichiers sont seulement nettoyés, ceux que la sauvegarde contient à l'identique, si le V2 se charge.
Si ce V2 ne se charge pas (faute de frappe, fichier plus récent), l'erreur est levée telle quelle, en français, **sans
rien écrire** : un vieux fichier V1 ne doit jamais remplacer ce que l'utilisateur a modifié depuis. (Une première
version laissait les fichiers V1 l'emporter quand le V2 était invalide : un fichier V1 non supprimé aurait reconverti
les anciennes données par-dessus les CV édités.) Sans `profil.yaml`, les fichiers V1 gagnent et la migration est
faite ou refaite ; des fichiers V1 sans `data/profil.yaml` ni `cvs/` sont refusés (message), jamais recouverts par le
jeu de départ. Les mêmes données V1 donnent les mêmes octets V2 (écriture UTF-8, fins de ligne LF, clés dans un
ordre fixe) ; une deuxième exécution ne fait rien. `__main__.py` prend le **verrou d'instance** (`QLockFile`) avant
`engine.set_root`, donc avant toute migration : deux lancements simultanés ne convertissent pas en même temps (le
second dit « déjà ouvert »). `_swap_in` vérifie que le dossier de préparation est encore là avant de mettre quoi que ce
soit de côté.

Sans perte : les formes V1 anciennes sont normalisées comme la V1 le faisait (compétences en `texte`, langues en texte
via `languages.migrate_profile_languages`, `masquer_ats` des projets, `rubriques_*` par défaut). Une clé inconnue
reste sous le même nom ; si la V2 donne ce nom à autre chose elle devient `<nom>_v1` ; les clés inconnues de
`experiences.yaml` hors `principale` et `stages` vont dans `reste_v1.experiences`. Un `id` ou un `contrat` d'un stage V1
(que le HTML ignorait) est gardé sous `id_v1` ou `contrat_v1` ; un `affichage` d'expérience et un `masquer_graphique`
de lien ou de projet, inconnus de la V1, sous `affichage_v1` et `masquer_graphique_v1` (la migration ne les prend pas
pour les siens). Les clés inconnues d'une langue sont gardées aussi. Un `nom` de version qui diffère du nom du fichier est
gardé sous `nom_v1`. Seule perte voulue : les notes « à confirmer » sur l'anglais que la V1 retirait déjà à chaque
rendu ; elles sont signalées dans `MigrationReport.notes`, que la fenêtre affiche à la suite du message (avec les
fichiers V1 qui n'ont pas pu être supprimés), et restent dans la sauvegarde. Le filtre de la V1 est large (une note
qui contient « anglais » et « ajouter », « niveau » ou « confirmer ») : sa victime éventuelle est donc nommée.

Les fichiers de départ (`starter/profil.yaml`, `starter/cvs/*.yaml`) sont exactement ce que la migration produit à partir
de `tests/fixtures/v1_workspace`. `workspace.ensure_workspace` migre un dossier V1 puis ne copie le profil et les CV de
départ que dans un dossier qui n'a ni `profil.yaml` ni `cvs/` : un CV supprimé par l'utilisateur ne revient pas. Une
migration qui échoue lève `MigrationError` et ne sème rien.

## Enregistrement de plusieurs fichiers

`model.save_model` n'est atomique que fichier par fichier au niveau du système ; pour qu'un échec en cours de route ne
laisse pas un `profil.yaml` neuf et des CV anciens (un dossier que l'application refuserait d'ouvrir : une référence
vers un élément supprimé), `_write_all` écrit **d'abord tous les fichiers temporaires**, puis les remplace dans une
boucle serrée ; si un remplacement échoue, les fichiers déjà remplacés retrouvent leurs octets d'avant (et ceux qui
venaient d'être créés sont supprimés). Si cette restauration échoue elle-même (disque plein, verrou), la sauvegarde
`backups/<horodatage>/` faite juste avant par `document.save_state` contient les anciens fichiers.

## Différences assumées avec le rendu V1

Rendu identique octet pour octet pour toute donnée écrite par l'application ou par la V1 ; restent, sur des YAML
édités à la main : `null` (`detail:` vide, `telephone:` vide...) s'imprime vide au lieu du mot `None` de la V1 ; une
pastille `null` est ignorée ; un titre `0` ou `false` (valeur « fausse » seule dans une formation ou un projet) est
imprimé alors que la V1 masquait le bloc ; une note « à confirmer » sur l'anglais saisie **après** la migration
bloque l'export final (la V1 la retirait en silence à chaque rendu : la migration l'a retirée une fois). L'aperçu
des modifications non enregistrées ignore les lignes de langue vides ou en double (comme le rendu V1) alors que
l'enregistrement les refuse.

## Pourquoi

- **Un seul `profil.yaml`** plutôt que quatre fichiers : les identifiants doivent être uniques et les références
  vérifiées sur l'ensemble ; une écriture atomique d'un fichier est plus simple et plus sûre que quatre.
- **Dictionnaires par identifiant** gardés pour les compétences, projets et missions : la V1 les identifiait déjà
  ainsi, l'ordre d'insertion donne l'ordre, et la migration garde les clés (`#1`, `budget`...) sans rien inventer.
  Les listes à `id` servent là où la V1 n'avait que la position.
- **Les CV ne contiennent que des identifiants** : modifier le profil se propage à tous les CV ; supprimer un élément
  impose de le retirer des CV, que la validation rappelle.
- **`affichage`** plutôt qu'une refonte des modèles : la V2 reste identique octet pour octet pour les données actuelles
  (empreintes inchangées, et rendu identique à celui du moteur de l'étape E1 sur les données réelles de l'auteur et sur
  le jeu de départ, vérifié hors dépôt).

## Reporté

- `github` reste un champ à part (décision E3 : sa fusion dans `liens` n'est pas sans perte, voir `0005`).
- Réglages propres à chaque format (sélections, ordre) : fait en E4 ([`0006`](0006-mes-cv-e4.md)). Les identifiants de pastilles, les quatre rubriques
  (certifications, centres d'intérêt, compétences transversales, compléments) et la propagation du profil vers les
  CV sont décidés en E3 : [`0005`](0005-profil-e3.md).
- Apparence par CV : E5. Sauvegarde automatique, export, import, restauration : E7.
- Suppression d'un CV : `save_model` n'efface jamais un fichier `cvs/` absent de son argument ; E4 ajoute `removed=[ids]`, seul chemin qui efface ([`0006`](0006-mes-cv-e4.md)).
- Les éditeurs du profil travaillent directement sur le modèle V2 depuis l'étape E3 ; les pages de CV transitoires ont disparu en E4 ([`0006`](0006-mes-cv-e4.md)) ; le paragraphe « Raccordement » ci-dessous décrit l'état d'avant E4.

## Raccordement du moteur et de l'éditeur

- **Moteur** : `engine.PROFILES`, `normalize_*` et `validate_section_order` disparaissent ; la liste des CV est
  `model.cv_ids(engine.ROOT)`. `load_documents(cv_id)` renvoie `{"profil", "cv"}` (normalisés), `render_html(cv_id,
  documents=None, ...)` passe par `model.validate` puis `model.resolve` ; le contrôle « Rendu final » garde ses règles et
  ses messages (profil, expériences, compétences, projets) ; noms de sortie `CV_<prénom>_<id du CV>` inchangés ;
  la ligne de commande `--version` accepte les identifiants du dossier `cvs/` (défaut : le premier).
- **État de l'éditeur (E3)** : le profil est édité directement (`profile_editors.ProfileEditor`) ; chaque CV a une page
  transitoire jusqu'à E4 (`document.build_pages` / `sync_pages` / `to_model` / `save_state`, voir `architecture.md`).
  Une page ne possède que ses clés (titre, accroche, présentation, pages maximum, listes œil / flèches) ; le reste du CV
  vient de `base`. `model.propagate` fait suivre les sélections des CV au profil (ADR 0005).
- **Refus plutôt que perte** : un dossier V2 valide que ces pages ne savent pas représenter (aucun CV, un CV dont la
  sélection d'expériences, de formations ou de langues n'est pas « tout le profil, dans l'ordre du profil », clés propres
  à un format au-delà de `rubriques`) est refusé à l'ouverture, avec un message qui dit quoi et « Aucun fichier n'a été
  modifié ». Plusieurs expériences à missions sont désormais permises (E3). Les listes de missions de chaque expérience
  dans un CV sont gardées telles quelles.
- **Enregistrement** : `model.save_model(..., previous=...)` n'écrit que les fichiers dont le contenu normalisé change
  (un fichier modifié à la main et non touché garde ses octets) mais refuse l'enregistrement entier si un seul fichier
  vient d'un format plus récent. `document.save_state` sauvegarde d'abord `profil.yaml`, `cvs/*.yaml` et `theme.css` dans
  `backups/<horodatage>/` (comme avant, toujours l'ensemble), puis écrit.
- **Identifiants** : un nouvel élément reçoit son identifiant dès sa création dans `ProfileEditor` (`model.new_id`, avec
  tous les identifiants vus pendant la session, supprimés compris) ; `to_model` ne réattribue jamais un identifiant
  existant. Les groupes de compétences, projets et missions créés par l'éditeur ont un identifiant préfixé aléatoire
  (`com-…`, `pro-…`, `mis-…`), jamais saisi ni montré ; ceux qui viennent de la V1 gardent leur clé (`#N`, `budget`).
- **Interface** : `masquer_graphique` et `masquer_ats` sont deux cases « Afficher dans le CV graphique » / « Afficher dans
  les CV ATS » (liens et projets : case cochée = drapeau `masquer_*` à faux). Le nom affiché d'un CV est le champ `nom` du fichier ; l'ordre des onglets et de la liste « Version » est
  celui de la liste des CV. La fenêtre affiche une seule fois, dans la barre d'état (style succès), le message de la
  migration (`workspace.last_migration`) ; `__main__.py` explique en français une migration en échec, un format plus
  récent et un dossier que l'éditeur ne montre pas, sans rien écrire.
- **Pas de changement** : le rendu. Les empreintes de `tests/test_render_golden.py` n'ont pas bougé ; le moteur
  raccordé donne le même HTML que le moteur figé de l'étape E1 sur trois dossiers V1 (jeu de départ, fixture, données
  réelles d'un auteur), 4 CV × 2 formats chacun, comparés octet pour octet (hors dépôt).

## Conséquences

- Le dossier V2 n'est pas lisible par une version précédente de l'application (elle ne retrouve pas `data/`) ; la
  sauvegarde `backups/migration-v1-.../` permet de revenir en arrière à la main.
- `engine.PROFILES`, `document.FILES` et les tests qui lisaient `data/` et `versions/` ont disparu (étape E2).
- Tout nouveau champ se règle dans les `*_SPEC` de `model.py` (ordre des clés, valeur par défaut, type attendu) ; une
  nouvelle forme incompatible exigerait `format_version: 3` et sa propre migration.
