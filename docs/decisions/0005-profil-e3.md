# 0005 — Profil V2 (étape E3) : pastilles identifiées, quatre nouvelles rubriques, propagation vers les CV

Date : 2026-12-18. Statut : adoptée. Elle **précise** [`0004`](0004-modele-v2.md) avant la première ouverture d'un
dossier V2 chez l'utilisateur : le format reste `format_version: 2`, sans migration v2 → v2.1 (aucun dossier V2 réel
n'existe encore ; les fichiers de départ et la migration V1 → V2 sont régénérés ensemble).

## Décisions

### Pastilles de compétences identifiées

`competences.<groupe>.elements` devient une liste de `{id, texte}` (avant : liste de textes). L'identifiant est
unique dans **tout** le profil (pas seulement dans le groupe : une pastille déplacée d'un groupe à l'autre garde le
sien). La migration V1 les numérote `ele-<n>` (un seul compteur sur tout le profil, dans l'ordre des groupes) ;
l'application en crée `ele-<8 hexa>` (`model.new_id("element", ...)`). Une pastille écrite à la main comme simple
texte est normalisée en `{id: "", texte}` ; `ensure_ids` lui donne un identifiant à l'enregistrement, mais **le
chargement d'un fichier dont une pastille n'a pas d'identifiant est refusé** (comme pour les autres listes). `resolve`
donne toujours des textes aux modèles : le HTML ne change pas d'un octet.

### Quatre rubriques de plus

| Rubrique (`rubriques`) | Liste du profil | Élément | Titre imprimé |
|---|---|---|---|
| `certifications` | `certifications` | `{id, titre, organisme, date, url}` | Certifications |
| `centres_interet` | `centres_interet` | `{id, texte}` | Centres d’intérêt |
| `competences_transversales` | `competences_transversales` | `{id, texte}` | Compétences transversales |
| `complements` | `complements` | `{id, titre, texte}` | Informations complémentaires |

Elles sont dans `SECTION_IDS` (donc proposées par les listes œil/flèches des CV) mais dans **aucune** liste de rubriques
par défaut : les CV existants s'impriment à l'identique (les empreintes de `tests/test_render_golden.py` n'ont pas
changé, ni le rendu des trois jeux V1 comparés au moteur figé de l'étape E1). Un CV qui en liste une montre **tous** les
éléments du profil, dans l'ordre du profil, sauf s'il porte, sous la même clé, une liste d'identifiants explicite
(clé absente = tout ; clé vide `centres_interet:` = liste vide ; l'étape E4 matérialise ces listes à la première modification, ADR 0006). Les éléments
entièrement vides ne sont pas imprimés. Le titre de rubrique est toujours imprimé quand le CV la liste (comme les six
rubriques historiques : le contrôle « rubriques présentes dans le PDF » reste vrai).

Mise en page : en colonne de droite du CV graphique (même famille que « Langues » ; centres d’intérêt et compétences
transversales en pastilles), en liste simple sous un titre pour le CV ATS (virgules entre les pastilles pour que le
texte extrait reste lisible). Leurs styles sont dans `styles/visuel-rubriques.css` et `styles/ats-rubriques.css`,
**joints à la feuille de style seulement si le CV montre une de ces rubriques** (`engine.render_html`) : c'est ce qui
garde les empreintes inchangées (la feuille fait partie du HTML). Limite connue : la page graphique a une hauteur fixe
(`overflow: hidden`) ; un CV qui cumule beaucoup de compétences et ces rubriques peut déborder de la colonne de droite,
comme une très longue liste de compétences le faisait déjà (le contrôle « une page » ne le détecte pas).

### Adresses

Deux règles, dans `model.py` :

- `model.url_problem(url)` (stricte) : vide ou commençant par `https://` / `http://` (casse indifférente), sinon une
  phrase française. Elle s'applique à `certifications[].url` (refus à la validation) ; `resolve` n'imprime jamais un lien
  de certification qui n'est pas http(s).
- `model.address_problem(url)` (douce, ajoutée à la revue de fin d'étape) : refuse seulement une adresse qui **commence
  par un schéma autre que http(s)** (`javascript:`, `data:`, `file:`, `vbscript:`, `mailto:`, `C:\…`), après avoir
  retiré les espaces et caractères de contrôle que les navigateurs ignorent (`java<tab>script:`). Elle s'applique à
  `liens[].url`, `projets[].url` et `github` : refus à la validation (donc à l'enregistrement, et à l'ouverture d'un
  dossier qui en contiendrait, avec un message qui nomme l'élément), refus dans l'éditeur (`ProfileError` qui ramène sur
  le champ), et `resolve` n'imprime jamais (`model.printable_address`) une adresse refusée par cette règle. Une adresse
  **sans schéma** (`github.com/x`, `/page`) reste acceptée : les données V1 n'avaient aucune règle, et un dossier réel
  ne doit pas devenir illisible ni changer d'un octet (vérifié : toutes les adresses des trois jeux V1 sont en https).

Pourquoi deux règles : la revue a montré qu'un lien `file:///C:/…` ou `javascript:` finissait comme action `/URI` dans le
PDF envoyé à un recruteur. La règle stricte aurait cassé d'éventuelles adresses V1 sans schéma ; la douce ferme le
risque (un schéma exécutable ou local) sans toucher aux données existantes. L'éditeur (`url_hint`) avertit déjà à la
saisie, et l'aperçu (`ProfileEditor.check_addresses`) dit le problème avec les mots de l'éditeur.

### `github` reste un champ à part

Le fondre dans `liens` n'est pas sans perte : le CV graphique imprime l'adresse sans schéma (`github.com/x`), pas un
libellé ; le CV ATS retire `https://` **et** `http://` (les liens ne retirent que `https://`) ; le champ n'a pas de
réglage « masquer ». Une fusion changerait des octets pour des adresses `http://` ou ferait perdre l'ordre « liens puis
GitHub ». Il reste donc un champ propre, que l'éditeur de liens montre à part.

### Propagation du profil vers les CV (`model.propagate`)

Fonction pure `propagate(profile, cvs, previous=None) -> cvs`, appelée après chaque modification du profil :

- les identifiants supprimés du profil quittent **toutes** les sélections des CV (expériences, missions, groupes de
  compétences, projets, formations, langues, listes explicites des rubriques de l'étape E3) ;
- les nouvelles formations, langues et expériences (avec toutes leurs missions) sont ajoutées à chaque CV (règle V1
  « tout est montré » ; `document.editor_limits`, qui l'exigeait, a disparu en E4) ; un CV qui montre tout suit un nouvel **ordre** du
  profil, un CV qui en masque une partie garde le sien ;
- les nouvelles missions, groupes de compétences et projets restent **masqués** jusqu'à ce qu'un CV les montre ;
- un profil inchangé donne des CV égaux (mêmes octets une fois enregistrés).

`previous` (le profil avant la modification, par exemple celui du dernier enregistrement) rend « nouveau » exact ;
sans lui, « nouveau » veut dire « absent de la sélection », ce qui est exact tant qu'un CV ne peut pas masquer une
formation, une langue ou une expérience (E3) ; l'étape E4 l'a fourni (`previous` de `model.propagate`, ADR 0006).

### Autres aides pour les éditeurs

`model.LANGUAGE_LEVELS` (niveaux suggérés ; le champ reste un texte libre), `model.used_ids(profile)` (tous les
identifiants en usage, par genre : à compléter avec ceux que l'éditeur vient de supprimer avant `new_id`),
`model.blank_item(clé, id)` (élément vide d'une liste du profil), `model.BASE_SECTION_IDS` / `EXTRA_SECTION_IDS`.

## Éditeurs du profil et fenêtre (intégration)

- `profile_editors.ProfileEditor` édite le profil V2 directement (plus de vue générique : `document.build_view`,
  `load_view` et `save_view` n'existent plus). Douze pages : identité, liens (avec le champ `github` à part), expériences
  (missions ajoutées, retirées, déplacées ; « Afficher comme » missions ou description), formations, compétences
  (pastilles, catégories, recherche), langues (niveaux suggérés + texte libre), projets, certifications, centres
  d'intérêt, compétences transversales, compléments, recommandations / méthode / « à confirmer » (rien n'est perdu).
- **Lignes laissées vides** : une ligne dont tous les champs texte sont vides n'entre pas dans le profil
  (`ProfileEditor.profile()` la retire et supprime les espaces en trop). Conséquence pour les données qui en contenaient
  (une formation ou un projet vide issu de la V1) : le premier enregistrement les retire des fichiers et des sélections
  des CV, et le HTML imprimé ne perd qu'un bloc vide (identique aux espaces près, vérifié sur les trois jeux V1). Un
  enregistrement sans modification de données sans ligne vide laisse tous les fichiers identiques octet pour octet.
- **Limites de l'éditeur (levées en E4, ADR 0006 : un CV peut maintenant masquer une expérience, une formation ou une
  langue ; `document.editor_limits` n'existe plus)** : un CV devait montrer toutes les expériences, formations et langues
  du profil dans l'ordre du profil (c'est ce que `propagate` maintient) ; plusieurs expériences avec `affichage:
  missions` sont permises.
- L'aperçu des modifications non enregistrées ne bloque jamais : `profile(strict=False)` ignore les contrôles, et
  `document.preview_documents` ignore les lignes de langue vides ou en double **dans le profil et dans la sélection du
  CV** (avant la revue, l'identifiant de la ligne ignorée restait dans le CV et faisait échouer l'aperçu avec un nom de
  fichier et un identifiant). Une adresse non imprimable arrête l'aperçu avec la phrase de l'éditeur. Les contrôles
  stricts lèvent `ProfileError`, dont la page est ouverte et le premier champ fautif pris par le focus : langue en
  double (« Anglais » et « English » sont la même langue, `languages.canonical_name`), langue sans niveau, niveau sans
  langue, aucune langue du tout (la rubrique « Langues » est exigée par le contrôle du PDF), adresse refusée.
- Les textes que l'éditeur crée (accessibilité comprise) sont tous en français et ne montrent jamais d'identifiant.

## Conséquences

- Les fichiers de départ (`starter/profil.yaml`) sont toujours exactement le résultat de la migration de
  `tests/fixtures/v1_workspace` ; ils contiennent des pastilles `{id, texte}` et quatre listes vides.
- Une version plus ancienne de ce travail (avant E3) qui aurait écrit des pastilles en texte nu ne peut plus être
  chargée sans les identifiants ; aucun dossier de ce type n'existe hors développement.

## Revue de fin d'étape (2026-12-18)

Corrections décidées après trois relectures indépendantes ; chacune a un test qui échoue sans elle.

- **Accueil honnête** (`progress.py`) : une pastille ne compte comme nouvelle que par son **texte** (renommer une
  catégorie ne rend plus l'exemple « rempli ») ; les langues ne comptent que s'il y a une ligne qui n'est pas dans
  l'exemple ; « Prêt pour l'export final » exige le nom et un contact, et `example_leftovers` compte ce qui vient encore de
  l'exemple (ville, adresses, expériences, formations, projets, liens, recommandations, méthode) : l'étape reste à faire
  et mène à la page concernée. **Décision** : ce contrôle ne **bloque pas** l'export final du moteur
  (`engine.final_blockers` ne regarde toujours que « à confirmer / à compléter ») ; il informe l'Accueil, parce qu'un
  mot comme « exemple » peut être légitime dans un vrai CV. `engine.final_blockers` nomme maintenant les vraies pages de
  Mon profil (« Expériences, Compétences… », « À confirmer ») au lieu de l'ancien onglet « Profil ».
- **CV graphique coupé** : le moteur PDF mesure aussi la hauteur des colonnes (`.columns`, hauteur fixe) : un contenu qui
  dépasse est refusé à l'export et signalé dans l'aperçu (`MESSAGE_CLIPPED`, avec trois pistes en français), au lieu
  d'un PDF vert qui perd des éléments sans le dire. Aucun faux positif sur les huit CV du jeu de départ, de la fixture et
  des deux jeux réels V1 (hors dépôt) ; le CV ATS passe sur une deuxième page comme avant.
- **Enregistrement tout ou rien, thème compris** : `styles/theme.css` entre dans le même lot que `profil.yaml` et les CV
  (`model.save_model(..., extra_files=...)`) ; en cas d'échec tout est remis et le dossier de sauvegarde de l'essai est
  retiré ; le message est écrit en français (`document.describe_write_error`).
- **Missions masquées gardées** : une expérience passée en « Description libre » puis remise en « Liste de missions »
  avant un enregistrement retrouve ses missions masquées (`document.kept_key`, clé de page « gardees:<id> » ignorée par
  les formulaires).
- **Clavier et lecture** : le bouton « + Ajouter … » a un focus visible ; Entrée presse un bouton (filtre d'événements
  de la fenêtre) ; Tab entre dans la section du profil affichée ; l'ordre de tabulation de l'Accueil est refait quand les
  cartes sont reconstruites ; la page « À confirmer et recommandations » montre la liste « À confirmer » en premier ;
  les pages des quatre rubriques nouvelles ont un bouton « Afficher dans mes CV… » qui ouvre Mes CV à la liste des
  rubriques ; supprimer une pastille le dit dans la barre d'état ; les textes saisis s'affichent tels quels (jamais
  interprétés comme du HTML) ; `&` dans une pastille ou un nom de CV n'est plus un raccourci clavier.
- **Petite fenêtre** : barre du bas en deux rangées sous 1180 px ; titres de cartes et pastilles longs coupés par « … »
  (texte entier en infobulle) au lieu de pousser les boutons hors de l'écran ; contenu des pages du profil limité à
  980 px de large ; Apparence n'affiche plus les noms de variables CSS mais l'usage de chaque couleur.
