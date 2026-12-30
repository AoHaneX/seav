# Spécification — SeaV

Nom provisoire (voir `README.md`).

- **Problème utilisateur :** un jeune qui cherche un stage, une alternance ou un premier emploi n'a pas de CV propre,
  ou le refait à la main à chaque candidature. Il lui faut remplir ses informations une fois, obtenir un CV d'une page
  A4 lisible par une personne comme par un logiciel de tri (ATS), sans compte en ligne ni envoi de ses données.
- **Origine :** copie fonctionnelle de l'éditeur Tkinter « BlueShrimp / SeaV » (`CV_BlueShrimp/app.py` et
  `build.py`), portée en PySide6 avec la charte BlueShrimp / Reef Design System. Aucune fonction n'est retirée.
- **Fonctions indispensables (V1) :**
  - **cinq espaces** dans la barre latérale (Ctrl+1 à Ctrl+5) : **Accueil** (bienvenue, progression, étapes qui mènent
    au bon endroit), **Mon profil**, **Mes CV**, **Apparence**, **Exports** ; l'**Aperçu** (Ctrl+P) est sous les cinq ;
  - **Mon profil** : édition du profil commun `profil.yaml` par des éditeurs faits pour chaque rubrique (identité et
    contacts ; liens avec visibilité par format ; expériences et leurs missions ; formations ; compétences en
    pastilles rangées par catégories avec recherche ; langues avec niveaux suggérés ou libres ; projets ;
    certifications ; centres d'intérêt ; compétences transversales ; informations complémentaires ; recommandations,
    méthode et « à confirmer ») ;
  - **Mes CV** : une liste des CV `cvs/<identifiant>.yaml` (quatre au départ, autant qu'on veut ensuite ; le nombre vient
    des fichiers) avec leur nom et leur format par défaut ; **Nouveau CV** (nom, **langue** de la bibliothèque, fixée à la création, modèle Sobre / Moderne / Professionnel en 1
    ou 2 colonnes, départ **vide** — rien n'est sélectionné, un assistant propose « Tout afficher » ou « Choisir » rubrique
    par rubrique — ou **copie d'un CV de la même langue** ; la copie vers une autre langue est reportée), Renommer, Dupliquer, Supprimer (confirmation ; jamais le dernier ; réel à l'enregistrement, après copie dans
    `backups/`, annulable avant), ordre par flèches ou Alt+Haut / Alt+Bas ; l'éditeur d'un CV règle titre, accroche, pages
    maximum (1 à 5), format par défaut, et pour chaque rubrique (expériences et missions, compétences et pastilles,
    projets, formations, langues, certifications, centres d'intérêt, compétences transversales, compléments, ordre des
    rubriques) ce qui est affiché (œil) et dans quel ordre (glisser-déposer, Alt+Haut / Alt+Bas, flèches) ; le CV ATS peut
    avoir sa propre sélection (« Choisir autrement pour le CV ATS ») ; « Ajouter depuis ma bibliothèque » (avec recherche
    quand la liste est longue) pour chaque rubrique ; **titres de rubrique** propres au CV (champ par rubrique, titre
    standard en indication, « Rétablir ») appliqués aux deux formats et à la vérification du PDF ; un nouvel élément du
    profil n'est jamais ajouté tout seul à un CV (ADR 0015) ; un élément masqué dans un format est absent de son
    HTML et de son PDF (ADR 0006) ;
  - **Apparence, CV par CV** (ADR 0007) : modèle Sobre, Moderne ou Professionnel, en une ou deux colonnes ; bannière
    (modèle classique = l'aspect d'origine, modèles marins, aucune, couleur unie, image recadrée) ; photo facultative
    (enregistrée une fois dans le profil, activée CV par CV, jamais en ATS) ; sept couleurs ; polices des titres et du
    texte (liste de polices du système) ; taille du texte 75–160 % ; marges ; « Appliquer à tous les CV » (confirmation) et
    « Revenir au style par défaut » ; le style de base (`styles/theme.css`) reste la page « Style de base » du même espace ;
    le CV ATS reste sobre, en une colonne et sans image (seuls polices, taille et marges s'appliquent) ;
  - **Contrôles de qualité** (ADR 0008) : sous l'aperçu (repliable), dans Exports avant d'exporter et en pastilles dans
    Mes CV et l'en-tête de l'éditeur de CV ; pour chaque CV et format, des constats `bloquant` (l'export est refusé),
    `à vérifier` ou `conseil`, en français, avec la gravité en toutes lettres, la correction et un bouton « Aller à » ;
    mise en page mesurée dans l'impression de l'aperçu (élément en cause nommé), informations incomplètes, texte
    d'exemple, liens (syntaxe seulement, aucun accès réseau), lisibilité, CV ATS ; le texte n'est jamais réduit tout
    seul ; aucune garantie envers un logiciel de tri en particulier ;
  - **Enregistrer** : validation complète avant écriture, copie des fichiers précédents dans `backups/<horodatage>`,
    remplacement atomique de chaque fichier ;
  - **Aperçu** : page intégrée qui montre le CV de la version choisie tel qu'il sera exporté, **modifications non
    enregistrées comprises**, sans rien enregistrer ni écrire dans le dossier de travail (graphique, ATS ou les deux
    côte à côte, nombre de pages, mise à jour automatique) ; **Fichier > Ouvrir dans le navigateur** garde l'ancien
    comportement (enregistre, écrit le HTML dans `output/`, l'ouvre) ;
  - **Exports** : choix des CV, du format (graphique, ATS ou les deux) et de brouillon ou rendu final, liste des PDF
    déjà faits avec « Ouvrir le dossier » ; **Créer les PDF** : enregistre, génère un ou deux HTML par CV, produit un PDF A4 par Qt WebEngine (Chromium intégré à Qt), vérifie
    le nombre de pages, le débordement horizontal et le texte extractible, relit chaque PDF (texte, titres, éléments masqués absents du texte et des liens, aucune image en ATS) et affiche « Vérifié : … », n'écrase jamais un PDF existant, conserve le
    PDF précédent en cas d'échec, ouvre le résultat ; l'export est asynchrone : l'interface reste libre ;
  - **Rendu final** (espace Exports) et format « Les deux » ;
  - **Ouvrir mes fichiers** : ouvre le dossier de travail ;
  - demande d'enregistrement à la fermeture si des modifications sont en cours ; fermeture refusée pendant un export.
- **Format des données (format 3, ADR 0013 ; le format 2 de l'ADR 0004 est converti au lancement, après la question
  de la langue du profil) :** `profil.yaml` (commun + registre), `bibliotheques/<code>.yaml` (le texte, par langue) et un
  fichier par CV avec sa `langue`. Pour mémoire, le format 2 : un `profil.yaml` et un fichier par CV, tous deux commençant par
  `format_version: 2`. Chaque élément du profil a un identifiant stable (`id`, ou clé de dictionnaire pour les
  compétences, projets et missions) ; un CV ne contient que des identifiants, ordonnés (`experiences` avec leurs
  missions, `competences`, `projets`, `formations`, `langues`, `formats.graphique.rubriques`, `formats.ats.rubriques`).
  Un identifiant absent d'une sélection = masqué ; un identifiant inconnu = erreur de validation (message français qui
  nomme le fichier et l'élément). Liens et projets se masquent par format (`masquer_ats`, `masquer_graphique`). Les
  listes `certifications`, `centres_interet`, `competences_transversales` et `complements` sont éditées dans Mon profil
  et deviennent des rubriques de CV (ADR 0005). Les pastilles de compétences ont un identifiant. Un fichier d'un format plus
  récent est refusé sans rien écrire. Un dossier V1 (`data/`, `versions/`) est converti au lancement, sans perte, après
  une copie vérifiée dans `backups/migration-v1-<horodatage>/`, et le rendu reste identique octet pour octet.
  Un CV peut donner à un format ses propres listes (`formats.<graphique|ats>.<clé>`) et choisir des pastilles
  (`pastilles`) ; absentes, tout est partagé et affiché (ADR 0006).
- **Bibliothèques (E3, ADR 0014) :** sélecteur « Vous modifiez : … » dans Mon profil, menu Fichier > Bibliothèques… (créer : vide, copie, import Markdown ou modèle de traduction ; défaut, renommer, dupliquer, archiver / restaurer, supprimer avec contrôle des CV, exporter / importer `bibliotheque-<code>.yaml`) ; tout reste en mémoire et annulable jusqu'à l'enregistrement ; cartes marquées « Commun à toutes les langues » ou « Propre à la bibliothèque X » ; pastille de langue sur chaque CV.
- **Sécurité des données (E7, ADR 0009) :** brouillon de secours toutes les 30 s dans `recovery/` (jamais à la place de
  `profil.yaml` ni de `cvs/`), proposé après un arrêt brutal, effacé à l'enregistrement ; export complet en un `.zip` avec
  manifeste et empreintes ; import vérifié (chemins, liens, tailles, empreintes, format, modèle) avec copie préalable dans
  `backups/import-…` et remplacement tout ou rien ; restauration depuis `backups/` après copie de l'état actuel ; mode
  démonstration sur un dossier jetable. Rien n'est jamais supprimé automatiquement et un PDF existant n'est jamais écrasé.
- **Import par modèle Markdown (ADR 0011, `docs/modele-import.md`) :** « Remplir avec une IA » : un fichier modèle (vide ou
  prérempli avec le profil, jamais écrit par-dessus un fichier) à donner à l'IA de son choix, puis relecture de sa réponse
  (fichier ou texte collé) par un lecteur tolérant qui signale par ligne ce qu'il ne comprend pas (limite 1 Mo, adresses
  contrôlées, texte jamais interprété, aucun réseau). Rapport et aperçu avant tout ; « Ajouter » (doublons ignorés,
  aucun texte écrasé) ou « Remplacer » (confirmation) ; un import est une modification annulable, non enregistrée.
  L'import depuis un PDF n'est pas construit.
- **Hors V1 :** éditeur visuel du CV, import depuis LinkedIn ou un PDF (l'import par modèle Markdown rempli avec une IA existe), autres langues d'interface, nouveaux modèles,
  synchronisation, compte en ligne, export Word.
- **Public cible :** jeunes en recherche de stage, d'alternance ou de premier emploi, sous Windows 11.
- **Charte :** Reef Design System adapté comme dans CoralPick (bleu nuit, cyan pour les actions et le focus, cuivre
  pour les pictogrammes, Segoe UI pour les contrôles, Chakra Petch pour le titre, fond marin). Ton chaleureux et
  encourageant, textes en français.
- **Données :** tout est local, dans `Documents\SeaV` (ou `SEAV_HOME`). Aucune télémétrie, aucun appel
  réseau de l'application (le moteur PDF n'ouvre que le fichier HTML local et refuse toute requête réseau). Le premier lancement copie le
  profil vierge (`blank/` : aucun nom, aucune expérience, un CV vide « Mon CV ») sans jamais écraser un fichier existant ;
  les exemples fictifs (`demo/`) ne servent qu'au mode démonstration, dans son dossier jetable.
- **Critères de réussite :** le HTML produit est identique octet pour octet à celui de l'original pour les mêmes
  données (vérifié sur le moteur) ; un CV de plus d'une page ou sans texte extractible n'est jamais livré ; aucun
  fichier de l'utilisateur n'est perdu (sauvegarde avant chaque enregistrement, PDF précédent conservé en cas d'échec).

## Tableau de parité : Tkinter d'origine → SeaV

La colonne « État » distingue ce qui est établi par les fichiers et tests du moteur de ce qui dépend de l'interface,
**à confirmer par la recette** (lancement réel et parcours manuel).

| Original (Tkinter) | SeaV (PySide6) | État |
| --- | --- | --- |
| `build.py` : rendu HTML, PDF, `--version`, `--final`, `--also-ats`, `--html-only` | `engine.py`, HTML identique octet pour octet (empreintes dans `tests/test_render_golden.py`) ; ligne de commande `python -m seav.engine` conservée pour le HTML (le PDF se fait dans l'application, `--html-only` n'a plus d'objet) | moteur vérifié |
| Racine = dossier du script | Racine = dossier de travail (`engine.ROOT`, `engine.set_root`), modèles et styles d'impression dans le paquet | vérifié (ADR 0002) |
| `languages.py` : migration et validation des langues | `languages.py` identique | tests portés |
| `set_nested`, `next_competence_identifier`, `save_documents`, `LABELS`, `FILES` | `document.py` (sans Qt) : `save_documents` devient `save_state` (même validation, même sauvegarde `backups/<horodatage>/`, même remplacement atomique, plus le fichier des CV supprimés) sur le modèle V2 ; `FILES` disparaît (un profil, un fichier par CV) ; `next_competence_identifier` disparaît (identifiants créés par `model.new_id`) ; la logique de CV est dans `cv_manager.py` | tests portés puis réécrits (E2, E3, E4) |
| Fenêtre 1150 × 820 minimum 850 × 600, thème `clam` | Fenêtre PySide6 aux mêmes minimums, charte BlueShrimp | à confirmer par la recette |
| En-tête « BLUESHRIMP / SEAV », « Modifier · Prévisualiser · Exporter » | Titre Chakra Petch, logo, phrase d'accueil encourageante | à confirmer par la recette |
| Liste « Version » (4 profils) | Une liste de CV dans Mes CV (créer, renommer, dupliquer, supprimer, ordre), un choix « CV affiché » dans l'aperçu et des cases dans Exports, tirés du dossier `cvs/` (les quatre du départ, ou ceux qui existent) | tests hors écran ; à confirmer par la recette |
| Cases « Rendu final », « Générer également une version ATS » | Espace Exports : « Brouillon / Rendu final » et format « Les deux » ; case « Rendu final » dans la barre de l'aperçu | tests hors écran ; à confirmer par la recette |
| Boutons Enregistrer, Aperçu, Générer le PDF (désactivés pendant l'export), Ouvrir les fichiers | Enregistrer et Aperçu en bas de la fenêtre ; « Créer les PDF » dans l'espace Exports ; « Ouvrir mes fichiers » dans la barre latérale ; mêmes règles | tests hors écran ; à confirmer par la recette |
| Curseurs « Texte du CV graphique / ATS » 75–160 %, « Réinitialiser les deux à 100 % » | Mêmes curseurs, valeur affichée en %, réinitialisation | à confirmer par la recette |
| Onglets Profil, Expériences, Compétences, Projets, CV generaliste / backend / logiciel / web, Couleurs | Cinq espaces ; Mon profil a douze pages (dont les quatre d'origine), Mes CV une ligne par fichier de `cvs/`, Apparence les couleurs | tests hors écran ; à confirmer par la recette |
| Champs générés depuis le YAML : zone de texte pour listes, accroche, description, détail et textes longs ; case à cocher pour les booléens ; groupes imbriqués ; « Élément N » | **Profil** : éditeurs dédiés à chaque rubrique (cartes, champs nommés en français, flèches et croix), plus de formulaire générique. **CV** : titre, accroche, pages maximum, format par défaut, et une liste à œil, glisser-déposer, Alt+Haut / Alt+Bas et flèches pour chaque rubrique (missions, pastilles, formations, langues… selon le profil), avec une sélection propre au CV ATS si on le veut | tests hors écran ; à confirmer par la recette |
| Profil : « Ajouter une formation », phrases d'accroche des quatre profils | Mon profil > Formations (ajouter, retirer, déplacer) ; l'accroche est propre à chaque CV (Mes CV) | tests hors écran ; à confirmer par la recette |
| Langues : lignes Langue / Niveau, Ajouter une langue, Supprimer | Mon profil > Langues : niveaux suggérés (A1 à C2, langue maternelle…) ou texte libre, flèches, croix ; une langue en double est refusée | tests hors écran ; à confirmer par la recette |
| Compétences : « Ajouter un groupe de compétences » (identifiant `#N`) | Mon profil > Compétences : catégories (ajout, renommage, ordre, retrait) et pastilles ; identifiants internes, jamais saisis | tests hors écran ; à confirmer par la recette |
| Projets : « Ajouter un projet » (identifiant `[a-z][a-z0-9_]*`, unique) | Mon profil > Projets : « Ajouter un projet », sans identifiant à saisir | tests hors écran ; à confirmer par la recette |
| Couleurs : une ligne par variable `#RRGGBB`, validation, sélecteur de couleur | Mêmes lignes et même validation | à confirmer par la recette |
| Barre d'état (message après chaque action) | Barre d'état | à confirmer par la recette |
| Boîtes `messagebox` (erreurs, confirmation de fermeture, export en cours) | Boîtes de dialogue Qt aux mêmes textes d'erreur | à confirmer par la recette |
| Export PDF dans un `threading.Thread` + file d'événements | `ExportController` et `PdfRenderer` dans le fil de l'interface (Qt WebEngine est asynchrone), signal `done` | à confirmer par la recette |
| `os.startfile` pour ouvrir PDF et dossier, `webbrowser` pour l'aperçu | PDF et dossier : même comportement. **Aperçu** : page intégrée (`preview.py`, PDF imprimé par Qt WebEngine et affiché dans son visionneur PDF), bascule graphique / ATS / comparer, actualisation (bouton, F5, automatique) ; l'ancien aperçu dans le navigateur devient Fichier > Ouvrir dans le navigateur | tests hors écran ; à confirmer par la recette |
| `INSTALLER_ICI.bat`, `LANCER_CV.bat`, installation Python à la main | Lancement `seav` ; installeur à produire (voir `distribution-windows.md`) | non fait |

Ajouts propres à SeaV (aucun ne retire une fonction) : charte BlueShrimp, ton encourageant, exemple de départ
fictif au premier lancement, dossier de travail dans Documents, variable `SEAV_HOME`, case « Masquer dans les CV graphiques » (liens et projets), conversion automatique d'un dossier V1, retrait d'une formation,
du groupe de compétences ou d'un projet (croix du titre ; Ctrl+Z le ramène ; le projet ou le groupe disparaît aussi
des CV qui l'affichaient).
