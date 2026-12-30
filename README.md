# SeaV

> SeaV (« Sea » + « CV ») s'appelait Atelier CV. Son logo (une vague en pixel art qui déferle sur une plage où
> repose un CV) est dans `assets/branding/mascot.png`.
> Vos données d'Atelier CV sont reprises au premier lancement, sans rien perdre (voir « Où sont mes fichiers ? »).

Un atelier pour fabriquer son CV en quelques minutes, pensé pour les jeunes qui cherchent un stage, une alternance
ou un premier emploi. Pour Windows 11 x64, de la suite ReefKit. Tout reste sur votre ordinateur : aucun compte, aucun
envoi sur Internet. On l'utilise à la main, ou on le **confie à une IA** (via ReefKit Tools) qui enrichit votre
profil, prépare un CV pour une offre, traduit, corrige et imprime le PDF — sans jamais rien inventer ni écraser sans
votre accord.

## En trois étapes

1. **Remplir** : l'**Accueil** montre où vous en êtes et vous mène à l'étape suivante ; **Mon profil** réunit vos
   coordonnées, liens, expériences, formations, compétences (en pastilles), langues, projets, certifications, centres
   d'intérêt… L'atelier est fourni avec un exemple à remplacer par vos propres informations.
2. **Regarder** : le bouton **Aperçu** (Ctrl+P) montre le CV dans l'atelier, tel qu'il sera exporté, même si vos
   modifications ne sont pas enregistrées. Il se met à jour tout seul ; **Fichier > Ouvrir dans le navigateur**
   garde l'ancienne façon de faire.
3. **Exporter** : l'espace **Exports** (Ctrl+5) crée des PDF A4 vérifiés (une page, texte lisible par les machines) pour
   les CV que vous cochez, en graphique, en ATS ou les deux, et liste ceux que vous avez déjà faits.

## Fonctions

Dans **Mes CV → Modifier → Composer ce CV**, ouvrez une rubrique pour retrouver tous les éléments de la langue du CV.
Cochez les expériences et leurs missions ou les catégories et leurs compétences. La recherche conserve les choix masqués.
Vérifiez les formats dans lesquels la rubrique doit apparaître, puis cliquez sur **Appliquer au CV**.
**Annuler** laisse le CV intact. L’ordre et les reformulations restent modifiables dans l’éditeur.

- **Cinq espaces** (Ctrl+1 à Ctrl+5) : Accueil, Mon profil, Mes CV, Apparence, Exports.
- **Mes CV est une bibliothèque** : une **liste** compacte ou une **grille** de feuilles A4 avec la vraie miniature de chaque CV (coche, avertissement ou erreur dans un coin, les problèmes en infobulle). Un clic sélectionne, Ctrl+clic ajoute, Maj+clic prend une plage, un double-clic ouvre ; la barre d'actions et le clic droit agissent sur toute la sélection (modifier, renommer, dupliquer, prévisualiser, exporter, changer le type, supprimer, avec une seule confirmation). Recherche, filtres (type, provenance, langue, format, qualité) et tris n'abîment jamais l'ordre manuel ; la vue et le tri sont gardés. Un CV est **de référence** (à garder) ou **unique** (fait pour une candidature, badge « Unique ») ; le badge « IA » dit qu'un assistant l'a créé.
- **Autant de CV que vous voulez** (quatre au départ : généraliste, backend, logiciel, web) : on écrit les informations
  une fois dans Mon profil ; dans **Mes CV** on crée un CV (nom, **langue** de sa bibliothèque — définitive —, modèle visuel, vide ou copie d'un CV de la même
  langue), on le renomme, le duplique, le supprime (confirmation, annulable jusqu'à l'enregistrement, copie gardée dans `backups\`) et
  on les range. Chaque CV choisit ce qu'il montre (**œil**, sans effacer les données) et dans quel ordre (glisser-déposer,
  Alt+Haut / Alt+Bas ou flèches), avec sa propre accroche et, si on veut, ses propres **titres de rubrique** ; un CV neuf est **vide** (un assistant propose
  « Tout afficher » ou « Choisir ») et un élément ajouté plus tard à la bibliothèque n'entre jamais tout seul dans un CV
  (il est signalé « Nouveau : masqué ») ; le **CV ATS** peut avoir une sélection différente de celle
  du CV graphique.
- **Retour et avance** : deux flèches en haut (ou Ctrl+Z et Ctrl+Y) annulent et rétablissent n'importe quelle
  modification, de la saisie d'un champ à l'ajout d'un projet. Un menu **Fichier** et un menu **Édition** les complètent.
- Deux **formats** :
  - **Graphique** : deux colonnes, couleurs et décoration, pour une candidature lue par une personne.
  - **ATS** : une seule colonne, sobre, sans décor, pour les sites de recrutement dont un logiciel (ATS) lit le CV
    avant un humain. Un projet peut être caché des CV ATS tout en restant dans les CV graphiques.
- **Aperçu intégré** : bascule entre le CV graphique, le CV ATS ou les deux côte à côte (« Comparer »), nombre de
  pages affiché, bouton **Actualiser** (F5). Rien n'est enregistré ni écrit dans votre dossier par l'aperçu.
- Les deux formats tiennent sur **une page A4**. Le PDF n'est pas créé si le contenu déborde : l'atelier le dit,
  il faut alors raccourcir un texte, retirer un projet ou réduire la taille du texte.
- **Apparence propre à chaque CV** : modèle (Sobre, Moderne, Professionnel ; une ou deux colonnes), bannière (aspect
  d'origine, modèles marins, aucune, couleur unie ou **votre image recadrée**), **photo facultative** (jamais dans le CV
  ATS), couleurs, polices, taille du texte (75 % à 160 %, jamais réduite toute seule) et marges. Un bouton applique
  l'apparence d'un CV à tous les autres ; un autre revient au style par défaut. Un CV sans réglage s'imprime comme avant.
  Vos images ne sont jamais modifiées : l'atelier garde une copie recadrée et réduite dans `images\`.
- **Contrôles de qualité** : pour chaque CV et chaque format, l'application dit ce qui est faux ou fragile (CV qui
  déborde ou passe sur une deuxième page, colonne ou en-tête coupés, avec l'élément en cause ; coordonnées ou rubriques
  oubliées, texte d'exemple resté ; liens mal écrits (sans les ouvrir) ; texte trop petit, accroche trop longue, mots
  trop longs, contrastes), avec la gravité en toutes lettres (bloquant, à vérifier, conseil) et un bouton « Aller à ».
  Les contrôles sont sous l'aperçu, dans Exports avant d'exporter, et en pastilles dans Mes CV. Seuls les points
  « bloquants » empêchent un export ; le texte n'est jamais réduit tout seul. Après chaque export, chaque PDF est relu :
  texte extractible, titres des rubriques, aucun élément masqué (texte ou lien), aucune image dans le CV ATS ; le résumé
  « Vérifié : … » s'affiche. Ces contrôles ne garantissent aucun résultat ni le comportement d'un logiciel de tri.
- **Rendu final** : sans cette case, le CV porte une mention de brouillon ; avec elle, l'export est refusé tant qu'il
  reste des informations « à confirmer » ou « à compléter », pour ne pas envoyer un CV inachevé.
- Format « Les deux » (graphique et ATS) et plusieurs CV d'un coup dans l'espace Exports.
- Compétences en **pastilles** (taper puis Entrée, recherche, catégories), langues avec niveau suggéré ou libre,
  plusieurs expériences avec leurs missions, formations, projets, certifications, centres d'intérêt, compétences
  transversales et informations complémentaires (ces quatre dernières sont des rubriques à afficher dans un CV).
- Chaque enregistrement garde une **copie des fichiers précédents** dans `backups\`.
- **Vos données sont protégées** (menu Fichier) : un **brouillon de secours** est gardé toutes les 30 secondes dans
  `recovery\` (jamais à la place de vos fichiers) et proposé si l'application s'est arrêtée brutalement ; **Exporter toutes
  mes données…** crée une archive `.zip` (dossier `exports-donnees\`) ; **Importer des données…** la vérifie, montre ce
  qu'elle contient et garde une copie de l'état actuel avant de remplacer ; **Restaurer une sauvegarde…** remet un état de
  `backups\` (en copiant d'abord l'état actuel) ; le **mode démonstration** ouvre un faux profil jetable sans toucher à vos
  fichiers.
- **Remplir avec une IA** (menu Fichier, Accueil, Mon profil) : *Obtenir le modèle à remplir avec une IA…* écrit un fichier
  Markdown (vide, ou prérempli avec votre profil) à donner à l'IA de votre choix ; *Importer mon profil depuis un fichier…*
  relit sa réponse (fichier ou texte collé), montre un rapport et un aperçu, puis ajoute à votre profil ou le remplace après
  confirmation. SeaV n'envoie rien sur Internet ; l'import est une modification annulable (Ctrl+Z) et rien n'est
  enregistré avant « Enregistrer ». Voir [`docs/modele-import.md`](docs/modele-import.md).

- **Éléments à confirmer** (menu Fichier) : ce qu'un assistant ou un import a ajouté, ou ce qu'une copie de langue
  attend encore de traduction, avec sa source et sa date. Vous relisez, puis confirmez les éléments cochés ou tout. Un
  CV qui imprime un élément non confirmé ne peut pas être exporté en version finale.
- **Reformuler pour ce CV** (page d'un CV) : écrire une mission ou une description autrement **pour ce CV seulement** ;
  la bibliothèque et les autres CV ne changent pas, et on peut revenir au texte de la bibliothèque à tout moment.

## Piloter SeaV avec une IA

SeaV s'utilise très bien sans IA. Avec [ReefKit Tools](../../ReefKit-Tools), un assistant (Claude, ChatGPT…) peut tout faire
de bout en bout, **sur votre ordinateur** : enrichir le profil depuis un CV, un export LinkedIn ou un portfolio (doublons
repérés, source gardée, éléments « à confirmer »), préparer un CV pour une offre d'emploi (sélection, accroche,
reformulations, ordre, contrôle de mise en page, PDF), gérer des bibliothèques dans plusieurs langues, corriger et
optimiser. L'application n'a aucun compte ni fournisseur d'IA : c'est l'assistant que vous choisissez qui appelle l'API
locale (`SeaV.exe --api`), limitée aux dossiers que vous autorisez. Garanties : rien d'existant n'est remplacé sans
accord, rien n'est inventé, chaque écriture fait une sauvegarde, la fenêtre ouverte suit les changements. Mode d'emploi,
liste des outils et garanties : [`docs/api-assistants.md`](docs/api-assistants.md).

## Installer

Une version autonome (archive portable et installeur, sans Python) se construit, mais n'est **pas encore publiée** :
voir [`docs/distribution-windows.md`](docs/distribution-windows.md) pour l'état et ce qui reste à décider.

### Depuis les sources (PowerShell, Python 3.11 ou plus récent)

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m seav
```

Rien d'autre à installer : le moteur qui fabrique les PDF (Qt WebEngine, basé sur Chromium) est dans les paquets pip
(environ 650 Mo avec Qt). Voir [`docs/decisions/0003-qtwebengine-pdf.md`](docs/decisions/0003-qtwebengine-pdf.md).

### Construire la version Windows autonome

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[build]"
powershell -NoProfile -File scripts\build_windows.ps1
```

Fabrique dans `release\` `SeaV-vX.Y.Z-win64.zip`, l'installeur (si Inno Setup 6 est installé ; sinon
`-SkipInstaller`) et `SHA256SUMS.txt`, après avoir testé l'exécutable construit (`SeaV.exe --self-test` : ressources,
Qt, impression de deux PDF, dans un dossier jetable). Dossier d'environ 320 Mo, archive d'environ 135 Mo. Rien n'est
publié. Détails, mesures et décisions : [`docs/distribution-windows.md`](docs/distribution-windows.md).

## Plusieurs langues

Sous **Mon profil**, la ligne « Vous modifiez : … » choisit la langue que vous rédigez. **Gérer les langues** (ou Fichier > Bibliothèques…) crée une langue (vide, copie d’une autre, import Markdown, modèle de traduction), la définit par défaut, la renomme, la duplique, l’archive, la supprime (refusé tant qu’un CV l’utilise) ou l’exporte / l’importe en fichier `bibliotheque-<code>.yaml`. Rien n’est écrit avant **Enregistrer**, et tout s’annule.

## Où sont mes fichiers ?

Dans le dossier **`Documents\SeaV`**, créé au premier lancement (le bouton **Ouvrir les fichiers** l'ouvre). Si vous aviez
**`Documents\Atelier CV`**, il est **copié** (jamais déplacé) vers `Documents\SeaV`, fichier par fichier et vérifié, au premier
lancement ; l'ancien dossier reste intact. La variable `ATELIER_CV_HOME` est toujours comprise :

| Dossier | Contenu |
| --- | --- |
| `profil.yaml` | Vos données communes : identité, contact, photo, liens, et la liste de vos bibliothèques de langue |
| `bibliotheques\` | Un fichier par langue (`fr.yaml`…) : tout ce qui est rédigé dans cette langue (langues, formations, expériences, compétences, projets, certifications, centres d’intérêt ; YAML lisible, chaque élément a un identifiant stable) |
| `cvs\` | Un CV par fichier : titre, accroche, rubriques et éléments choisis (par identifiant) |
| `styles\theme.css` | Couleurs et taille du texte du CV |
| `output\` | Les CV produits : HTML (réécrit à chaque aperçu) et PDF (un PDF existant n’est jamais écrasé : `_1`, `_2`…) |
| `exports-donnees\`, `recovery\` | Vos archives d’export complet ; le brouillon de secours (supprimé à l’enregistrement) |
| `backups\` | Une copie datée des fichiers avant chaque enregistrement ou changement d'un assistant (`…-api`) ; une copie de l’ancien format avant la mise à jour des données (`migration-v1-…`) |
| `import\`, `journal-api.jsonl` | Dossier d'import ouvert aux assistants ; journal des changements faits par un assistant |

**Mise à jour d’un dossier de l’ancienne version** (`data\` et `versions\`) : au premier lancement, l’application copie
d’abord vos anciens fichiers dans `backups\migration-v1-…`, vérifie la copie, convertit vos données sans rien perdre,
puis le dit une fois dans la barre d’état. Si la conversion échoue, vos anciens fichiers restent en place et un message
vous explique pourquoi. Un dossier écrit par une version plus récente de l’application est refusé sans être modifié.

Les modèles de CV et les feuilles de style d'impression font partie de l'application et ne sont pas dans ce dossier :
une mise à jour les remplace sans toucher à vos données. La variable d'environnement `SEAV_HOME` désigne un autre
dossier de travail (utile pour tester ou pour un usage portable).

## ATS ou graphique : lequel choisir ?

- **Graphique** pour donner votre CV en main propre, l'envoyer directement à une personne ou le mettre sur un site
  perso : il se remarque.
- **ATS** quand vous postulez via un formulaire en ligne : certains logiciels trient les CV avant qu'une personne
  les voie, et lisent mieux une page simple, en une colonne. Aucun outil ne peut garantir une lecture identique par
  tous les logiciels : l'atelier vérifie la page A4 et le texte extractible, pas une note de recrutement.

**Règle d'or : une page.** Pour un premier emploi, un stage ou une alternance, une page suffit et se lit plus
volontiers. L'atelier la fait respecter : un PDF de deux pages n'est pas produit.

## Tests et contrôles

```powershell
powershell -NoProfile -File scripts\check.ps1
```

```powershell
powershell -NoProfile -File scripts\security.ps1
```

`check.ps1` lance Ruff, la vérification du formatage, mypy et pytest (Qt hors écran, dossier de travail temporaire :
les tests ne touchent jamais à `Documents\SeaV`). Les tests marqués `slow` fabriquent de vrais PDF avec
Qt WebEngine (quelques secondes, rien à installer). `check.ps1` lance **tout** (c'est le contrôle avant livraison) ; pour une
vérification rapide pendant le travail : `.venv\Scripts\python.exe -m pytest -q -m "not slow"` (ou `check.ps1 -SkipSlow`),
puis un seul `check.ps1` complet à la fin. `security.ps1` lance `pip check`, Bandit puis pip-audit.

## Structure

- `src/seav/` : `engine.py` (génération HTML et vérification des PDF, sans Qt), `pdf_engine.py` et `export.py` (impression PDF par Qt WebEngine), `model.py` (modèle de données V2 : identifiants, validation, lecture et écriture, `resolve`, sans Qt),
  `migration.py` (conversion V1 → V2 avec sauvegarde, sans Qt), `document.py` (ouverture, accord des CV avec le profil, validation,
  enregistrement, sans Qt), `cv_manager.py` (noms, identifiants, CV nouveaux ou copiés, ordre, sans Qt), `cv_list.py`,
  `cv_editor.py` et `selection_list.py` (Mes CV), `cv_list.py`, `cv_tiles.py`, `cv_library.py` et `thumbnails.py` (la bibliothèque de CV : liste ou grille, miniatures, sélection groupée, filtres), `appearance_model.py`, `images.py` et `crop.py` (apparence par CV, images et recadrage, sans Qt), `docx_export.py` (CV en Word, sans Qt), `image_tools.py`, `crop_dialog.py` et `look_panel.py` (apparence), `checks.py`, `link_rules.py` et `pdf_verify.py` (contrôles de qualité, sans Qt) avec `quality_panel.py` (leur affichage), `translations.py` (correspondances entre langues par `ref`, sans Qt, jamais de traduction automatique) avec `translation_controller.py`, `translation_widgets.py` et `side_preview.py` (aperçu à côté de la page), `languages.py`, `workspace.py` (dossier de travail, ressources, démonstration), `recovery.py`, `data_package.py` et `backups.py` (brouillon, export / import, restauration, sans Qt) avec `data_dialogs.py`, `example_cleanup.py` et `cleanup_dialog.py` (détection exacte et nettoyage guidé des exemples, ADR 0012), `api/` (API locale des assistants : opérations, enveloppe, verrou), `suivi.py` (éléments à confirmer, provenance), `overrides.py` (reformulations par CV), `itemkinds.py`, `search.py`, `concurrency.py` (verrou, révision, journal), `assistant_dialogs.py` ; `profile_markdown.py` et `profile_import.py` (modèle Markdown à remplir avec une IA : grammaire, lecture tolérante, fusion, sans Qt) avec `import_dialog.py` ; `theme.py`, `window.py`
  (interface PySide6) ; `templates/`, `styles/`, `blank/` et `demo/` (modèles, feuilles d'impression, profil vierge de départ, exemples fictifs de la démonstration) ;
  `assets/` (logo, icônes ReefKit, fond marin, Chakra Petch).
- `docs/` : [`specification.md`](docs/specification.md), [`architecture.md`](docs/architecture.md), [`modele-import.md`](docs/modele-import.md),
  [`api-assistants.md`](docs/api-assistants.md), [`distribution-windows.md`](docs/distribution-windows.md), décisions, notes de chantier.
- `tests/` : pytest.
- `scripts/` : contrôles.

## Licence

Code sous licence MIT ; illustrations et icônes : tous droits réservés ; police Chakra Petch sous SIL OFL 1.1.
Voir [LICENSE](LICENSE) et [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Le choix définitif de la licence reste à
confirmer avant la première distribution.
