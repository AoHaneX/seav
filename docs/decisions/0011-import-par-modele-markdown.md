# 0011 — Import du profil par modèle Markdown, rempli avec une IA

Date : 2026-12-19. Statut : adoptée. Elle **n'ajoute aucun champ** à `profil.yaml` ni à `cvs/` (`format_version: 2`) et ne
touche pas au rendu HTML : un import est une modification ordinaire du profil en mémoire.

## Contexte

Remplir un profil à la main est long. Beaucoup d'utilisateurs ont déjà un CV ou des notes qu'une IA de conversation sait
mettre en forme. Atelier CV ne parle à aucune IA (aucun réseau, aucune clé, aucune dépendance) : il fournit un **fichier
modèle** que l'utilisateur donne à l'IA de son choix, puis il **relit sa réponse** (fichier ou texte collé).

## Décisions

### Grammaire (une règle par ligne, `profile_markdown.py`)

- `## Section` ouvre une section (11 : identité et contacts, liens, expériences, formations, compétences, langues,
  projets, certifications, centres d'intérêt, compétences transversales, informations complémentaires) ; `### Titre`
  ouvre un élément, et le titre **est** son champ principal (poste, titre, nom, catégorie, nom du lien).
- `Champ : valeur`, une ligne par champ ; la suite d'une valeur longue est décalée de quatre espaces. `- texte` ouvre une
  entrée de liste (missions, compétences d'une catégorie, intérêts, transversales) ; une langue tient sur une ligne
  (`- Anglais : B2`).
- Tout ce qui précède la première section est ignoré (les consignes). Un bloc ```` ```exemple ```` est sauté : le modèle
  en porte un par section, fabriqué avec le même générateur (un test relit l'exemple tel quel). Les commentaires HTML
  `<!-- -->` sont retirés. Un bloc vide copié du modèle (`### [Poste]`) n'est pas du contenu.
- Le « brouillon » (`draft`) est la forme commune du générateur et du lecteur : le profil sans identifiants. Aller-retour
  exact (profil → modèle prérempli → lecture → même contenu) vérifié sur le profil de départ et sur un profil riche
  (accents, deux-points, `C#`, guillemets, HTML, textes sur plusieurs lignes). Les réglages d'affichage des liens et des
  projets (`masquer_*`), la photo, les recommandations et la méthode n'appartiennent pas au modèle.

### Tolérance (ce que les IA produisent vraiment)

Clôtures ```` ``` ```` ou `~~~` autour de la réponse, texte avant ou après, CRLF, espaces et tabulations en fin de ligne,
guillemets typographiques autour d'une valeur, étiquettes en gras (`**Nom :**`), puces `-`, `*`, `•`, `+` ou `1.`, lignes
vides en trop, tirets de toute sorte (`—`, `–`, `-`) dans un titre « Poste — Entreprise » (coupé, avec un avertissement),
accents et casse des étiquettes (alias : `ville`, `courriel`, `tel`…), numérotation des titres, ordre des sections et des
champs libre, liens `[texte](url)` et `<https://…>`. Les marques de remplissage (`[à compléter]`, `...`, `…`, `N/A`,
`<à remplir>`, `-`) valent « vide ». Une valeur **entière** « à confirmer » est laissée vide et l'élément est marqué ; une
valeur qui contient « à confirmer » est gardée telle quelle et l'élément est marqué aussi.

### Rigueur (ce qui n'est jamais deviné)

Le lecteur **ne lève jamais d'exception** et classe ce qu'il ne comprend pas, avec son numéro de ligne : *erreurs*
(champ inconnu, section inconnue, bloc sans titre, adresse refusée, ligne hors bloc : la ligne est ignorée), *réserves*
(utilisé mais à vérifier : titre coupé, texte rattaché à la ligne précédente, champ en double, langue sans niveau, texte
coupé), *lignes ignorées*. Sections absentes, blocs vides, champs vides et éléments à confirmer sont comptés. Un texte sans
aucune section reconnue est une erreur, pas un silence. Sections en double : lues toutes les deux, avec une réserve.

### Sécurité

- Taille limitée à 1 Mo (fichier lu au plus à cette taille + 1 octet) ; 200 éléments par section ; champs de 200
  caractères (2 000 pour les textes longs et les missions), coupés avec une réserve ; 100 notes par catégorie dans le
  rapport (le reste est compté).
- Caractères de contrôle, invisibles et de changement de sens d'écriture (U+200B…U+200F, U+202A…U+202E, U+2060…U+2069,
  BOM) supprimés, avec leur nombre dans le rapport. UTF-8 (avec ou sans BOM) ; sinon Windows-1252, dit.
- Aucune interprétation : le HTML reste du texte (échappé à l'affichage comme aujourd'hui). Adresses vérifiées avec les
  règles du modèle (`model.address_problem` pour liens, GitHub et projets, `model.url_problem` pour les certifications) :
  `javascript:`, `data:`, `file:` et variantes avec caractères parasites sont refusés avec la ligne ; un lien sans adresse
  valide est écarté.
- Aucun accès réseau : les modules ne font aucun import de `socket`, `urllib`, `http`, etc. (test d'analyse du code).
- Le fichier modèle est écrit en UTF-8, jamais par-dessus un fichier existant : mode `x` et nom libre suivant
  (`… (2).md`), même si la boîte d'enregistrement a laissé choisir un fichier existant.

### Fusion (`profile_import.py`, sans Qt) et boîte de dialogue (`import_dialog.py`)

- `build(profil, brouillon, marques, mode, ignorer_à_confirmer, réservés)` renvoie le profil **tel qu'il serait**, validé
  par `model.validate`, sans toucher à celui qu'on lui donne ; une erreur de validation lève `ImportRefused` (français) et
  rien ne change. Identifiants : `model.new_id` avec les identifiants en cours **et** ceux supprimés depuis l'ouverture
  (`ProfileEditor.reserved_ids`).
- **Ajouter à mon profil** (par défaut) : ce qui est nouveau est ajouté à la fin ; un élément égal à un existant est
  ignoré (clé normalisée : sans accents, sans casse, espaces et apostrophes unifiés ; clé = titre + organisme + période
  pour une formation, poste + entreprise + période pour une expérience, nom pour une langue, etc.). Une catégorie de
  compétences qui existe déjà reçoit seulement les compétences qui lui manquent. Aucun texte existant n'est écrasé : pour
  l'identité, un champ vide est rempli, un champ déjà rempli est gardé et le désaccord est montré.
- **Remplacer mon profil** : dans chaque section que le fichier remplit, ses éléments prennent la place des actuels ; un
  élément encore présent **garde son identifiant, ses missions et ses réglages** (les CV continuent de l'afficher) ; les
  autres sont retirés et listés. Une section que le fichier laisse vide est **gardée**, un champ vide ne vide jamais un
  champ rempli. Une confirmation en français liste ce qui sera remplacé (« Formations : 3 actuel(s) remplacé(s) par 1 »).
  Photo, recommandations, méthode, CV et apparence ne changent pas.
- « Ne pas importer les éléments à confirmer » laisse de côté les éléments marqués. Sinon ils entrent, et une ligne
  `Rubrique : élément (champ) : à confirmer (import du modèle)` est ajoutée à `a_confirmer` : l'étape « À confirmer » de
  l'accueil reste juste sans nouvelle étape.
- La fenêtre applique le résultat comme **une modification ordinaire** : étape d'historique fermée avant, `editor.load`,
  `propagate` des CV selon les règles du modèle (nouvelles formations, langues, expériences ajoutées aux CV ; nouvelles
  missions, catégories et projets masqués), étape d'historique après, indicateur « non enregistré ». **Rien n'est écrit**
  avant « Enregistrer » ; Ctrl+Z annule l'import ; la sauvegarde habituelle de l'enregistrement reste le filet. Pas de
  sauvegarde supplémentaire.
- Entrées : menu Fichier (« Importer mon profil depuis un fichier… », « Obtenir le modèle à remplir avec une IA… »),
  bouton « Remplir avec une IA » sur l'Accueil et sur Mon profil. La boîte explique les trois étapes et dit : « Atelier CV
  n'envoie rien sur Internet : c'est vous qui donnez le fichier à votre IA. »

## Écarté

- **Import d'un PDF ou d'un CV existant** : volontairement pas construit. Lire un PDF de CV est une devinette (colonnes,
  pictogrammes, ordre) et ferait apparaître des textes que l'utilisateur n'a pas écrits. Une piste possible plus tard :
  une fonction **« estimation à vérifier »**, clairement étiquetée, qui préremplit le modèle Markdown (donc passe par la même
  revue et le même rapport), jamais le profil directement.
- Champ « accroche » dans le modèle : il appartient à chaque CV, pas au profil.
- Fusion de champs au niveau du mot, mise à jour d'un élément existant en mode « Ajouter » : cela écraserait du texte.

## Conséquences et limites

- Une mission dont le texte commence par une étiquette connue du bloc (par exemple « Contrat : … ») est lue comme un champ ;
  les lignes vides à l'intérieur d'une valeur sont perdues.
- Une langue sans niveau est importée avec une réserve, mais l'éditeur refusera l'enregistrement tant qu'elle n'en a pas.
- Vérifié hors écran seulement (tests et captures) ; aucune IA réelle n'a été essayée.
