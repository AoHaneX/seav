# Architecture de SeaV

## Vue d'ensemble

```text
src/seav/
├── __main__.py     point d'entrée : crée l'application Qt, le dossier de travail et la fenêtre
├── window.py       fenêtre principale : cinq espaces (Accueil, Mon profil, Mes CV, Apparence, Exports) + Aperçu, annuler/rétablir, enregistrement, enchaînement des exports
├── home.py         page d'accueil : anneau de progression, cartes d'étapes, raccourcis
├── progress.py     étapes et pourcentage de l'accueil, restes de l'exemple — sans Qt
├── profile_editors.py  `ProfileEditor` : les douze pages du profil (identité, liens, expériences, formations, compétences en pastilles, langues, projets, certifications, centres d'intérêt, compétences transversales, compléments, notes), sur le profil V2 directement
├── profile_widgets.py  pastilles (`ChipField`), cartes d'élément avec flèches, aides de saisie
├── cv_list.py      « Mes CV » : bibliothèque de CV (liste ou grille, sélection groupée, barre d'actions, menu, glisser-déposer, filtres, tris) et boîtes de dialogue du nom et du nouveau CV
├── cv_tiles.py     les tuiles de la bibliothèque : ligne compacte et carte (miniature A4, marque de qualité, étiquettes)
├── cv_library.py   ce que la bibliothèque montre et dans quel ordre (recherche, filtres, tris, plages ; pur, sans Qt)
├── thumbnails.py   miniatures des CV : une page web cachée, une image à la fois, cache sur disque hors de l'espace de travail
├── cv_editor.py    `CVEditor` : un CV édité directement sur le modèle V2 (champs, langue en lecture seule, assistant du CV vide, sélections, « Ajouter depuis ma bibliothèque » (`LibraryPicker`), ordre, interrupteur « CV ATS », missions, pastilles, titres des rubriques)
├── selection_list.py  `SelectionList` : lignes œil / glisser-déposer / Alt+Haut-Bas / flèches
├── cv_manager.py   noms, identifiants, nouveau CV vide (`blank_cv`, `look_block`) / copie / ordre / suppression, « tout afficher », CV vide (`is_empty`), textes et ordre des lignes — sans Qt
├── exports_page.py espace Exports en deux onglets (« Nouvel export » : liste des CV à 60 % + configuration à 40 %, `TwoColumns` ; « Historique ») : formats cochables (PDF graphique, PDF ATS, Word), brouillon/final, contrôles, nombre de fichiers, un seul bouton « Exporter N fichiers », état enregistré/non enregistré
├── exports_picker.py la liste des CV à exporter (`CvPicker`, `CvRow` : une ligne cliquable, badge de langue, marque de qualité réelle ; recherche, filtre de langue, « Tout sélectionner » à trois états, compteur)
├── exports_history.py l'historique des fichiers de `output/` (`HistoryPanel`, `ExportedFile`, `list_exports` : recherche, filtre de format, ouvrir / ouvrir l'emplacement / copier le chemin)
├── theme.py        charte BlueShrimp : couleurs, feuille de style Qt, icônes, fond marin, police du titre
├── model.py        modèle V3 : identifiants stables, normalisation, validation, lecture/écriture de profil.yaml, bibliotheques/ et cvs/, `resolve`, façade compose/decompose — sans Qt
├── content_languages.py codes de langue (BCP 47) et noms affichés — sans Qt
├── language_dialog.py   question « Dans quelle langue est rédigé votre profil ? » avant la fenêtre
├── migration.py    conversion V1 → V2 → V3 (data/, versions/ ; profil unique → bibliothèque), avec sauvegardes vérifiées — sans Qt
├── document.py     ouverture (`load_base`), `assemble` (profil + CV → modèle accordé via `model.propagate`), aperçu, enregistrement natif avec sauvegarde (`save_state`, et `load_all` / `save_all` pour toutes les bibliothèques) — sans Qt
├── libraries.py    opérations sur les bibliothèques (créer, copier, défaut, renommer, archiver, supprimer, fichier `bibliotheque-<code>.yaml`, import) : `Workspace` → nouveau `Workspace`, `LibraryError` — sans Qt
├── library_controller.py / library_dialogs.py  sélecteur « Vous modifiez », fenêtre « Bibliothèques », création, import (ADR 0014)
├── translations.py correspondances entre langues par `ref` (versions, créer/lier/dissocier, comparaison) — sans Qt, jamais de traduction automatique (ADR 0018)
├── translation_controller.py / translation_widgets.py  pastilles de langue sur les cartes, comparaison côte à côte, créer ou lier une version
├── side_preview.py `PreviewSplit` : l'aperçu posé à droite de l'édition d'un CV et d'Apparence (une seule `PreviewPage`, déplacée)
├── api/ops_translations.py  `translations.list|add|link|unlink`
├── api/compact.py  la forme courte des réponses (`compact: true`, registre `agent.COMPACT`) — sans Qt (ADR 0020)
├── history.py      annuler / rétablir : liste d'instantanés complets du document — sans Qt
├── appearance.py   page « Style de base » : couleurs et taille du texte de `styles/theme.css`
├── appearance_model.py  apparence d'un CV (`apparence:`) : schéma, `CHOICES`, modèles `LOOKS`, validation, contraste, CSS généré (`plan`) — sans Qt (ADR 0019)
├── docx_export.py       CV en Word (.docx) : contenu ATS, styles de Word, liens réels — sans Qt, sans bibliothèque (ADR 0019)
├── fidelity.py          ce qu'une sélection doit imprimer, cherché dans le texte rendu (HTML, PDF, Word) — sans Qt (ADR 0021)
├── fill.py / fill_meter.py  remplissage mesuré sur le PDF (pages, mots, % occupé, place restante, colonnes) et la jauge de l'aperçu (ADR 0021)
├── density.py           densité de la page : échelle −6…+6, 17 réglages, `Outcome`, `apply` / `restore` — sans Qt (ADR 0021)
├── optimize.py / optimize_dialog.py  « Optimiser la mise en page » : recherche sur de vraies impressions, jamais le contenu (ADR 0021)
├── coverage.py          compteurs, éléments non utilisés, comparaison de deux CV — sans Qt (ADR 0021)
├── api/ops_layout.py    `document.fill|unused|compare|optimize`
├── search.py            recherche, doublons et `rank` (classement local d'une offre d'emploi par comptage de mots) — sans Qt (ADR 0020)
├── section_picker.py    choix d'une rubrique : arbre à cases à trois états, compteurs, ordre, Appliquer / Annuler (ADR 0020)
├── images.py       images du dossier de travail (`images/img-XXXXXXXX.jpg`) : validation d'un fichier, identifiants, `ImageStore`, URI `data:` — sans Qt
├── image_tools.py  décodage, recadrage, réduction et JPEG des images (QImage)
├── crop.py         géométrie du cadre de recadrage (`CropBox` : proportion verrouillée, zoom, coins, flèches) — sans Qt
├── crop_dialog.py  `CropDialog` : fenêtre de recadrage (souris, clavier, zoom, aperçu du résultat)
├── look_panel.py   espace Apparence : choix du CV, cartes Modèle / Bannière / Photo / Couleurs / Texte / Marges
├── widgets.py      composants communs (cartes, champs, cases, flux, fenêtre à fond marin)
├── engine.py       rendu Jinja2 → HTML autonome (`render_html`, pur), vérification d'un PDF (`check_pdf`) — sans Qt (sauf la recherche du dossier Documents, import paresseux de `QtCore` dans `workspace.documents_folder` quand `SEAV_HOME` n'est pas défini)
├── pdf_engine.py   `PdfRenderer` : imprime le HTML en PDF A4 avec Qt WebEngine, file de travaux, aucun accès réseau
├── export.py       `ExportController` : enchaîne les impressions, vérifie, renomme tous les PDF d'un coup
├── preview.py      `PreviewPage` : aperçu intégré (barre d'outils, un ou deux visionneurs PDF), dossier temporaire de session
├── languages.py    migration et validation des langues du profil — sans Qt
├── workspace.py    dossier de travail, ressources du paquet, fichiers de départ — sans Qt
├── templates/      base.html, visuel.html, ats.html (ressources du paquet, lecture seule)
├── styles/         visuel.css, visuel-modeles.css, ats.css (impression A4, ressources du paquet, lecture seule)
├── blank/          profil vide, un CV vide « Mon CV », styles/theme.css : le départ d'un dossier neuf (ADR 0012)
├── demo/           exemples fictifs (ex-`starter/`) : mode démonstration, tests et outils, jamais un dossier réel
├── example_cleanup.py  détection exacte des exemples livrés et plan de nettoyage — sans Qt ; cleanup_dialog.py : la fenêtre
└── assets/         logo, icônes ReefKit, fond marin, Chakra Petch (provenance : ASSETS.md)
scripts/            check.ps1, security.ps1
tests/              pytest hors écran, dossier de travail temporaire
```

Règle de découpage (voir `AGENTS.md`) : `model.py`, `migration.py`, `engine.py`, `document.py`, `cv_manager.py`, `libraries.py`, `appearance_model.py`, `docx_export.py`, `images.py`, `crop.py`, `progress.py`, `history.py`, `languages.py` et `workspace.py` n'importent pas
Qt et se testent seuls ; l'interface ne contient ni règle de validation ni génération de HTML.

## Dossier de travail et ressources

- `workspace.default_root()` : `SEAV_HOME` si défini, sinon `Documents\SeaV`.
- `workspace.ensure_workspace(root)` : crée le dossier, **convertit un dossier V1** (`migration.migrate_if_needed`,
  voir ci-dessous), copie depuis `blank/` (paramètre `seed`, `demo/` pour la démonstration et les tests) chaque fichier manquant (jamais d'écrasement ; `profil.yaml` et `cvs/`
  seulement dans un dossier qui n'a ni l'un ni l'autre : un CV supprimé ne revient pas), crée `backups/` et `output/`.
  Le rapport de la conversion est dans `workspace.last_migration` ; la fenêtre l'affiche une seule fois.
- `engine.ROOT` est une variable de module : `engine.set_root(chemin)` la change et prépare le dossier. Tout le code
  la lit sous la forme `engine.ROOT` (pas `from .engine import ROOT`, qui figerait l'ancienne valeur).
- Modèles, feuilles d'impression et police se lisent dans le paquet (`TEMPLATES`, `STYLES`, `FONT`) ; l'utilisateur
  ne les modifie pas. Ses couleurs et tailles de texte sont dans `styles/theme.css` du dossier de travail.

## Modèle de données V3 (étape E2 de la V3, ADR 0013)

Depuis le format 3, `profil.yaml` ne contient que le commun (identité, contact, photo, liens) et le registre des
bibliothèques ; chaque langue a son `bibliotheques/<code>.yaml`, et chaque CV porte une `langue`. `model.Workspace`,
`load_workspace` / `save_workspace`, `resolve(common, library, cv, layout)` et la façade `compose` /
`decompose` sont décrits dans l'ADR 0013. Depuis E3 (ADR 0014), la fenêtre garde toutes les bibliothèques en mémoire,
édite l'une d'elles composée avec le commun, et l'instantané d'annulation, le brouillon et l'enregistrement portent tout
l'espace de travail. Le paragraphe suivant décrit le modèle V2 d'origine (ADR 0004), dont la forme
« composée » reste celle que manipule la fenêtre.

Le dossier de travail contenait (V2) `profil.yaml` (le profil commun, éléments à identifiant stable) et un `cvs/<id>.yaml`
par CV (des identifiants ordonnés : expériences et leurs missions, compétences, projets, formations, langues,
rubriques de chaque format). `model.py` lit, normalise, valide et écrit ces fichiers (atomiquement, refus d'un fichier de
format plus récent) ; `model.resolve(profil, cv, format)` produit exactement ce que `base.html` consomme (liens déjà
filtrés par format, textes des missions choisies, éléments dans l'ordre du CV), le gabarit ne cherche plus rien par
identifiant. La liste des CV vient du dossier (`model.cv_ids`), plus d'une constante.

`migration.py` convertit un dossier V1 au lancement : contrôle à blanc en mémoire, copie vérifiée par empreinte dans
`backups/migration-v1-<horodatage>/`, écriture dans un dossier de préparation, relecture, mise en place, puis retrait des
seuls fichiers V1 identiques à la copie. Un échec laisse le dossier V1 tel quel (`MigrationError`, message français).

**L'état de la fenêtre (E3).** Le **profil** vit dans `ProfileEditor` : il travaille directement sur le profil V2 (un
dictionnaire normalisé, `profile(strict)` en rend une copie propre, `load(profil)` reconstruit les pages sans émettre
`changed`) ; ses identifiants ne sont jamais montrés, les nouveaux viennent de `model.new_id` avec tous ceux déjà vus
pendant la session (un identifiant supprimé n'est pas réattribué avant la fermeture). Chaque **CV** est édité sur place dans `self.cvs`, un dictionnaire ordonné de CV V2 (l'ordre est celui de la liste,
`ordre`) : `CVEditor` change le dictionnaire du CV ouvert et émet `changed`. La fenêtre garde aussi `self.base` (le
dernier état enregistré), `self._synced` (le profil auquel les CV ont été accordés la dernière fois, le `previous` de
`model.propagate`) et `self._baseline` (les éléments du profil à l'ouverture, pour la note « Nouveau : masqué dans ce
CV »). Une modification du profil lance, après 250 ms de calme, `_follow_profile` (`propagate` puis reconstruction de
l'éditeur de CV ouvert en gardant défilement et focus). Depuis l'étape E4 de la V3 (ADR 0015), `propagate` **retire** ce
qui a disparu mais n'**ajoute jamais** rien à un CV : tout nouvel élément reste masqué et signalé jusqu'à ce que
l'utilisateur le choisisse (œil, ou « Ajouter depuis ma bibliothèque »).

**Création et contenu d'un CV (V3 E4).** `NewCvDialog` (`cv_list.py`) rend un `NewCv` (nom, langue, modèle, départ) ;
`MainWindow.new_cv` crée un CV vide (`cv_manager.blank_cv`, listes écrites vides) ou la copie d'un CV de la même langue
(`duplicate_cv`) ; un CV d'une autre langue est créé dans les CV « des autres langues » puis `library_ctl.switch` ouvre
sa bibliothèque. Les titres de rubrique d'un CV (`titres_rubriques`) sont lus par `model.custom_titles` /
`section_title`, ajoutés à `resolve` sous `titres` (seulement les titres changés : un CV sans titre perso donne le même
HTML) et suivis par `engine.missing_sections`, `pdf_verify.verify_pdf`, `export.py`, l'aperçu et `checks.py` ;
`checks.unusual_titles` donne le conseil sur un titre ATS inhabituel. `document.assemble(profil, cvs, previous)` normalise, donne un
identifiant aux éléments nouveaux et accorde les CV au profil ; `document.save_state` valide, copie dans
`backups/<horodatage>/` le profil, **tous** les CV (y compris ceux qui sont supprimés) et `theme.css`, n'écrit que ce qui
change et efface les fichiers des CV supprimés dans le même lot tout ou rien. Un état non modifié laisse tous les
fichiers identiques octet pour octet (à une réserve : l'éditeur du profil retire les lignes laissées vides, voir
ADR 0005). Plus aucun dossier V2 valide n'est refusé à l'ouverture, sauf un dossier sans CV (ADR 0006).

**Mise en page adaptative et correspondances (ADR 0018).** `widgets.ResponsiveGrid` pose les cartes en 1 à 3 colonnes selon la
largeur (seul le nombre de colonnes change : rien n'est reconstruit), `Card(fold=True)` et `ItemCard` se replient, `FitStack`
remplace `QStackedWidget` quand la pile ne doit pas prendre la taille de sa plus grande page. Les préférences d'affichage
(barre latérale réduite, aperçu à côté et sa largeur) vont dans `reglages.json` via `recovery.ui_pref` / `set_ui_pref`,
jamais dans les données. `MainWindow._place_preview` déplace l'unique `PreviewPage` entre l'espace Aperçu et le volet de
`side_preview.PreviewSplit`. `translations.py` (pur) lit `ref` comme clé de groupe : les éléments de même type et de même
`ref` dans deux bibliothèques sont deux versions d'un élément ; `TranslationController` ne fait que demander, chaque
action est une étape d'annulation de `LibraryController._apply`, et rien n'écrit dans une autre langue sans geste explicite.

**Mes CV, bibliothèque (ADR 0017).** `cv_list.CVListPage` montre `cv_library.visible_ids` (filtres, tris : un affichage, l'ordre
manuel n'est jamais réécrit) en liste ou en grille de `cv_tiles` ; `thumbnails.Thumbnails` fournit les miniatures. Elle ne fait
que demander (signaux ci-dessous, avec des *listes* d'identifiants) ; `MainWindow` applique (`duplicate_cvs`, `delete_cvs`,
`move_cvs`, `shift_cvs`, `set_cvs_type`, `preview_cv`, `export_cvs`). Type, provenance et date d'un CV : trois clés
facultatives (`model.CV_META_KEYS`), jamais écrites à leur valeur par défaut.

**Mes CV (E4, ADR 0006).** `cv_list.CVListPage` ne fait que demander (signaux : nouveau, ouvrir, renommer, dupliquer,
supprimer, déplacer) ; `MainWindow` change `self.cvs` et appelle `_cvs_changed`, qui remet à jour la liste, les cases
d'Exports, le choix de l'aperçu, l'en-tête de l'éditeur et l'Accueil. Les boîtes de dialogue sont des méthodes
remplaçables dans les tests (`_ask_new_cv`, `_ask_rename`, `_confirm_delete`). Les sélections propres à un format
(`formats.<format>.<clé>`) sont lues par `model.selection` et créées / retirées par `model.make_separate` /
`make_shared`.

**Apparence (E5, ADR 0007).** Le bloc `apparence:` de chaque CV est lu par `appearance_model.plan(...)`, qui rend
les classes du `<body>`, la feuille `visuel-modeles.css` à joindre ou non, le CSS généré (ajouté **après** la mise à
l'échelle des tailles, donc jamais remis à l'échelle), la mise en colonne unique et les avertissements de contraste. Un
CV sans bloc produit exactement les octets d'avant. Les images sont dans `images/` ; `ImageStore` garde leurs octets en
mémoire (annuler fonctionne), `document.save_state(..., pictures=store)` les écrit dans le même lot tout ou rien que le
reste et efface les `img-*.jpg` plus référencés **après** les avoir copiés dans `backups/<horodatage>/images/`. Au rendu,
`engine.image_bytes` lit l'image (ou le dictionnaire `documents["images"]` de l'aperçu) et la page l'embarque en URI
`data:` : le moteur PDF n'a toujours aucun accès réseau ni aucun fichier voisin. `pdf_engine.page_margins` lit la dernière
règle `@page` du `<style>` (une marge d'apparence vient après celle de la feuille). Les boîtes de dialogue de la fenêtre
sont remplaçables dans les tests (`_ask_image_file`, `_crop`, `_confirm_apply_all`).

**Contrôles de qualité (E6, ADR 0008).** `checks.check_cv(profil, cv, theme=, measurements=, html=, final=, example=)`
(pur) rend des `Finding` triés ; `link_rules.check_link` juge la syntaxe d'un lien sans réseau ; `pdf_verify.verify_pdf`
relit un PDF avec pypdf. La mesure de mise en page est faite par `pdf_engine.MEASURE_SCRIPT` dans l'impression même
(signal `PdfRenderer.measured`), rangée par `PreviewPage.measures[(cv, format)]` avec le nombre de pages. La fenêtre
garde `_measures` (une mesure avec le compteur d'éditions de son moment : périmée, elle est ignorée), recalcule après
400 ms de calme pour l'espace affiché (badges de Mes CV, panneau d'Exports, panneau de l'aperçu) et traduit « Aller à »
(`checks.Target`) en `MainWindow.jump_to`. `ExportController(..., profile=)` relit chaque PDF après `check_pdf` et avant
`set_pdf_title` ; un échec passe par `_fail` (tout ou rien). `quality_panel.py` ne fait qu'afficher des `Finding`.

**Données (E7, ADR 0009).** `recovery.py` (brouillon `recovery/draft/` et `reglages.json`), `data_package.py` (export en
`.zip` avec manifeste, `inspect_package` défensif vers un dossier de préparation, `replace_workspace` : copie
`backups/<préfixe>-<horodatage>/` puis remplacement tout ou rien de `profil.yaml`, `cvs/`, `images/`, `styles/theme.css`
avec retour arrière) et `backups.py` (liste, aperçu, restauration, espace, suppression manuelle) sont sans Qt ;
`data_dialogs.RestoreDialog` ne fait que choisir. `MainWindow` garde deux minuteries (`_autosave_timer` 30 s,
`_idle_timer` 8 s), `autosave_now`, `offer_recovery` (appelée par `__main__` après `show`), `export_data`, `import_data`,
`restore_backup`, `start_demo` / `leave_demo`. Un remplacement de fichiers ou un changement de dossier ne rafistole pas la
fenêtre : elle se ferme avec `switch_request` (`"reload"`, `"demo"`, `"real"`) et la boucle de `__main__` en ouvre une
neuve (le verrou du dossier réel reste tenu ; `engine.set_root` rebranche). `workspace.prepare_demo` vide puis regarnit
le dossier de démonstration (jamais s'il n'a pas le fichier `.seav-demo`). Les boîtes de dialogue sont remplaçables
dans les tests (`_ask_recovery`, `_ask_package`, `_confirm`, `_ask_backup`).

**Import par modèle Markdown (ADR 0011).** `profile_markdown.py` (sans Qt, sans réseau) porte la grammaire
(`SECTIONS`), le générateur (`template(profil)` vide ou prérempli, `write_template`, `free_path`) et le lecteur tolérant
(`parse`, `parse_bytes` : jamais d'exception, `ParseResult` = brouillon sans identifiants + marques « à confirmer » +
`Report` avec numéros de ligne) ; le brouillon (`draft_of(profil)`) est la forme commune des deux sens, d'où l'aller-retour
exact. `profile_import.py` (sans Qt) fait la fusion : `build(profil, brouillon, marques, mode, ignorer, réservés)` renvoie
un `Outcome` (profil validé par `model.validate`, ou `ImportRefused`) sans toucher à l'entrée ; modes `ADD` (nouveautés
ajoutées, doublons par clé normalisée ignorés, rien d'écrasé) et `REPLACE` (les éléments qui restent gardent leur
identifiant). `import_dialog.ImportDialog` ne fait que choisir (fichier ou texte collé, rapport, aperçu, mode) et expose
`outcome` ; `MainWindow.import_profile` / `apply_import` en font **une modification ordinaire** (`_commit_history`,
`editor.load`, `_follow_profile`, `_commit_history` : donc annulable, propagée aux CV, non enregistrée) ; `get_template`
écrit le modèle. Boîtes remplaçables dans les tests : `_ask_template_mode`, `_ask_template_path`, `_ask_import`,
`ImportDialog._ask_file`, `ImportDialog.confirm_replace`.

## De la saisie au PDF

1. **Ouverture** : `set_root(default_root())` (conversion V1 → V2 si besoin) ; la fenêtre charge le modèle V2 validé
   (`document.load_base`) et `styles/theme.css`, donne le profil à `ProfileEditor` et la liste des CV à `CVListPage`. Un fichier de format plus récent, une conversion en échec ou un
   dossier sans CV donnent une boîte de dialogue en français (`__main__.py`), rien n'est écrit.
2. **Barre du bas** : état, indicateur « Non enregistré » et boutons sur une rangée ; sous 1180 px de large, l'état
   passe sur sa propre rangée au-dessus (`MainWindow._place_dock`), pour que les messages restent lisibles à 900 × 600.
   Entrée presse le bouton qui a le focus (un filtre d'événements de la fenêtre : Qt ne le fait que pour Espace hors
   boîte de dialogue).
3. **Édition** : `ProfileEditor` et `CVEditor` modifient un état en mémoire (`changed`) ; un indicateur « modifié »
   est posé, l'étape d'annulation est validée après 600 ms de calme, l'éditeur de CV ouvert suit le profil après 250 ms,
   l'accueil recalcule la progression quand il est affiché.
4. **Enregistrer** : la fenêtre collecte le profil (`ProfileEditor.profile()`, qui refuse en français une langue en
   double ou sans niveau, l'absence de langue et une adresse qui n'est pas web, et ramène sur la page du problème) et `self.cvs`, valide les
   couleurs (`#RRGGBB`) et les tailles de texte (75–160 %), puis `document.save_state` valide (langues, page maximum, rubriques, références croisées par
   `model.validate`), copie les fichiers actuels dans `backups/<horodatage>/` et remplace chaque fichier modifié de façon
   atomique (fichier `.tmp` puis `os.replace`), `styles/theme.css` compris : tout ou rien. Une erreur de validation ou
   d'écriture n'écrit rien (les fichiers déjà remplacés sont remis, le dossier de sauvegarde de l'essai est retiré) ; une
   erreur du disque est dite en français (`document.describe_write_error`), sans le texte du système.
5. **Aperçu** : page « Aperçu » de la barre latérale (groupe « Voir mon CV »), `preview.PreviewPage`. La fenêtre lui
   fournit les documents **tels qu'ils sont saisis** (profil collecté et `self.cvs` accordés par `document.assemble`,
   couleurs et tailles de l'écran Apparence, CV et « Rendu final » de la barre de l'aperçu ; une adresse non imprimable
   est dite avec les mots de l'éditeur, une langue en double est ignorée avec son identifiant dans le CV :
   `document.preview_documents`) ; `engine.render_html` (pur, le contrôle « Rendu final » et
   `model.resolve` en tête, `StrictUndefined`, styles, police et thème
   intégrés) produit le HTML en mémoire, écrit dans un dossier temporaire de session (`QTemporaryDir`, supprimé à la
   fermeture de la fenêtre, jamais `output/`), imprimé en A4 par un `PdfRenderer` dédié (le même moteur que l'export,
   donc le même PDF) puis affiché par le visionneur PDF de Chromium dans un `QWebEngineView` (fragment
   `#toolbar=0&navpanes=0&view=FitH`, aucun accès réseau). Le format graphique utilise toujours la mise en page `visuel`
   et le format ATS `ats`, quel que soit le modèle de la version. Ni enregistrement, ni sauvegarde, ni marque « modifié ».
   Actualisation : bouton ou F5 (forcée), automatique après une seconde de calme quand la page est visible
   (`mark_dirty`, annuler / rétablir, changement de version ou de « Rendu final »), jamais deux impressions à la fois
   (la dernière demande attend), rien n'est réimprimé si le HTML n'a pas changé. Une erreur (donnée incomplète, rendu
   final bloqué, débordement) s'écrit à la place du CV. Le visionneur n'est créé qu'au premier aperçu ; chaque format en a deux qui alternent (le nouveau PDF charge dans celui qui n'est pas à l'écran, puis ils sont échangés : pas de blanc). Chaque chargement a une adresse à lui (`?n=`) : le visionneur ignore le rechargement de celle qu'il tient déjà. Le volet qui change de taille ou qui vient d'être montré est caché par un voile (`preview.Veil` : dernière image du CV, mise à l'échelle comme le visionneur le fera, ou le message d'attente) jusqu'à ce qu'il ait fini de se recaler **et** de peindre la page (`Pane._uncover`) ; un PDF qui dessine la même chose que celui à l'écran (`engine.pdf_signature`, dates et identifiant du PDF ignorés) n'est pas rechargé, donc zoom et position de lecture restent ; le zoom « Page entière » (`view=Fit`) s'ajoute à « Largeur » et aux pourcentages et rouvre le PDF sans le réimprimer. Limite : la position de lecture n'est pas conservée quand le contenu change (le visionneur de Chromium n'expose pas sa position). L'aperçu applique aussi le contrôle de contenu de l'export (une rubrique coupée par la feuille est signalée en orange). Fichier >
   Ouvrir dans le navigateur garde l'ancien parcours : `engine.render_profile` écrit
   `output/CV_<prénom>_<version>.html` après enregistrement et l'ouvre.
6. **Exports** : espace **Exports** (`exports_page.ExportsPage`, deux onglets). « Nouvel export » : à gauche les CV
   (`exports_picker.CvPicker`, de toutes les langues, le nom sans la langue, la langue en pastille), à droite la
   configuration : formats cochables indépendamment (PDF graphique, PDF ATS, Word), brouillon ou rendu final, contrôles
   avant l'export (les vrais, `quality_panel`), résumé « N fichiers PDF • X CV » et **un seul** bouton « Exporter N
   fichiers » (`ExportRequest.count` = CV × formats), éteint (avec la raison dite dessous) sans CV, sans format, avec un
   contrôle bloquant ou un rendu final refusé. « Historique » : les fichiers de `output/` (`exports_history`). La barre
   permanente (Aperçu, Enregistrer) est cachée dans cet espace : un pied de page (`ExportsPage.footer`) dit « Toutes les modifications sont enregistrées » ou « Modifications non enregistrées »,
   propose « Enregistrer » (le même `MainWindow.save`, mêmes protections) et rappelle que l'export contient ce qui est
   tapé, pas les fichiers du CV. `MainWindow.export` est le seul point d'entrée : `pdf(request)` rend un ou deux HTML par
   CV coché (`_graphique` et `_ATS`), puis un `ExportController` par CV, l'un après l'autre (tout ou rien pour chaque CV,
   pas entre les CV), confie les travaux un par un à `PdfRenderer`, dans le fil de l'interface (Qt WebEngine est asynchrone : l'interface reste
   libre) ; les fichiers Word (`docx_export.write_cv`, même moteur qu'avant) ne sont écrits qu'**après** les PDF vérifiés. Pour chaque travail : chargement, attente des polices, contrôle du débordement horizontal et de la coupure du bas des
   colonnes du CV graphique (hauteur fixe : `pdf_engine.MESSAGE_CLIPPED`), impression A4
   (`printToPdf` ; les marges viennent de la règle CSS `@page` de chaque format, lue par `pdf_engine.page_margins` car Qt
   n’applique que celles de sa mise en page). Puis `engine.check_pdf` (`pypdf`) compte les
   pages (`max_pages`, 1 par défaut) et vérifie que le texte de chaque rubrique est extractible. Les PDF sont écrits
   sous `*.pending.pdf` puis renommés ensemble : un échec ne laisse ni PDF partiel ni écrasement du PDF précédent. Le
   contrôleur répond à la fenêtre par le signal `done(succès, résultat)`.

## Dépendances externes

| Dépendance | Rôle | Remarque |
| --- | --- | --- |
| PySide6-Essentials | Interface | Qt Widgets, Gui, Core uniquement |
| Jinja2 | Modèles HTML | autoéchappement activé |
| PyYAML | Fichiers de données | `safe_load` et `safe_dump` uniquement |
| pypdf | Vérification des PDF | |
| PySide6-WebEngine (avec PySide6-Addons) | Impression PDF et aperçu intégré (visionneur PDF de Chromium) | Chromium est dans le paquet : rien à installer. Voir `decisions/0003-qtwebengine-pdf.md` |

Note : à relire avec le code final lors de la recette sur un vrai bureau.
