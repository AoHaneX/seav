# Chantier du 2026-12-18 : V2 étape E1, moteur PDF (première partie)

## Fait

- **Empreintes de départ** : `tests/test_render_golden.py` fixe le SHA-256 des 8 rendus HTML du CV de départ
  (4 versions × 2 formats), pris avant tout changement. Seule normalisation : fins de ligne ramenées à LF (Windows
  écrit CRLF) ; le HTML ne contient ni chemin absolu ni horodatage. Vert avant et après le découpage du moteur.
- **Moteur sans Qt** : `render_html` (pur, accepte des documents en mémoire sans les modifier, écrit rien) ;
  `render_profile` le rappelle, mêmes fichiers de sortie ; `check_pdf` (pages, rubriques extractibles, mêmes messages,
  PDF refusé supprimé, PDF illisible signalé en français) ; `export_pdf` et Playwright retirés.
- **`pdf_engine.PdfRenderer`** : une page Qt WebEngine, une file de travaux, signal `finished(succès, résultat)`,
  attente des polices, contrôle du débordement, impression A4, délai de 30 s avec message clair (la page est alors
  reconstruite), aucun accès réseau (profil sans stockage, paramètre de page et intercepteur de requêtes, testés
  séparément), page libérée par `close()`.
- **`export.ExportController`** remplace le fil de travail : mêmes `done(succès, résultat)`, verrou « occupé »,
  renommage atomique, aucun écrasement, nettoyage des `*.pending.pdf`. `window.py` : un `PdfRenderer` et un contrôleur
  à la place du `QThread`. Message d'échec du moteur en français sans jargon (plus de « playwright install »).
- **Dépendances** : Playwright retiré de `pyproject.toml` ; `PySide6-WebEngine>=6.8,<7` ajouté (Addons vient avec,
  obligatoire). `AA_ShareOpenGLContexts` posé dans `__main__.py` et `conftest.py` ; vérifié sans effet sur
  l'impression, hors écran comme sur la plateforme `windows`.
- **Tests** (154 passent ; `check.ps1` et `security.ps1` passent) : `test_pdf.py` réécrit sur `pdf_engine` (8 CV de
  départ : 1 page A4, rubriques, liens, police embarquée, ordre de la file, débordement, délai, réseau) ;
  `test_pdf_visibility.py` (lien et projet masqués absents du PDF ATS, texte et liens, présents dans le graphique ; PDF
  ATS sans image ni bannière) ; `test_export.py` (succès, échec forcé, jamais d'écrasement) ; `test_engine_pure.py`.
  `test_editor.py` : les deux tests d'export passent par un faux moteur.
- **Docs** : ADR 0003, ADR 0002 et `distribution-windows.md` mis à jour, architecture, README, spécification, notices
  tierces.

## Pas fait

- Aperçu intégré (`QWebEngineView`), bascule graphique / ATS et comparaison : partie 2 de l'étape E1.
- ~~Playwright reste installé dans le `.venv`~~ : désinstallé (voir la troisième partie).
- Pas de recette avec affichage réel sur un bureau Windows 11 ; pas d'essai sans GPU ni en intégration continue.
- Poids réel du paquet distribué, filtrage des modules Qt, inventaire des licences de Chromium : étape E9.
- `python -m atelier_cv.engine` ne fait plus de PDF (option `--html-only` supprimée, sans objet).

# Deuxième partie : aperçu intégré

## Fait

- **`src/atelier_cv/preview.py`** (côté Qt) : `PreviewPage` et `Pane`. Le HTML est rendu en mémoire par
  `engine.render_html` à partir des documents **non enregistrés** (`MainWindow._preview_input` : `collect()`, couleurs
  et tailles de l'écran Apparence, version et « Rendu final » du panneau d'export), écrit dans un `QTemporaryDir` de
  session, imprimé par un `PdfRenderer` dédié (même moteur que l'export) puis affiché dans un `QWebEngineView` avec le
  visionneur PDF de Chromium (`PdfViewerEnabled`, `PluginsEnabled`, fragment `#toolbar=0&navpanes=0&view=FitH`).
  **Vérifié à l'écran hors écran** (captures `e1-*.png` à 1240 × 860 et 900 × 600) : le visionneur affiche bien le CV.
- **Page « Aperçu »** dans la barre latérale, groupe « Voir mon CV » (le panneau d'export reste en bas : il fournit la
  version). Une barre d'outils : bascule `CV graphique | CV ATS | Comparer` (vrais boutons, nom accessible, focus
  visible, flèches pour changer de segment, un seul arrêt de Tab), **Actualiser** (F5), libellé d'état (« 1 page A4 »,
  « Dépasse : 2 pages — raccourcissez un texte ou retirez un élément. »). « Comparer » : graphique à gauche, ATS à
  droite, titres alignés ; sous 560 px de large les deux CV s'empilent et la page défile. Graphique = mise en page
  `visuel`, ATS = `ats`, quel que soit le modèle de la version.
- **Actualisation** : forcée (bouton, F5, action Aperçu) ou automatique après 1 s de calme quand la page est visible
  (`mark_dirty`, annuler / rétablir, version, « Rendu final »). Jamais deux impressions à la fois : une demande
  pendant un rendu attend, une seule suit, avec les dernières modifications. Si le HTML d'un format n'a pas changé, il
  n'est pas réimprimé. Un échec (donnée incomplète, rendu final bloqué, débordement, moteur absent) s'écrit en français
  dans la page à la place du CV.
- **Fenêtre** : Aperçu (bouton, Ctrl+P, Fichier) ouvre la page et l'actualise, sans enregistrer, sans sauvegarde, sans
  « modifié ». L'ancien comportement devient **Fichier > Ouvrir dans le navigateur** (`preview_in_browser`).
  Fermeture : visionneurs libérés et dossier temporaire supprimé.
- **Sans piège clavier** : Tab et Maj+Tab dans un visionneur passent au contrôle voisin (filtre d'événements : Chromium
  garderait sinon le focus dans sa page). Les flèches, PgPréc/PgSuiv, Début/Fin et Ctrl + molette restent à
  la disposition du visionneur ; les liens du PDF ne s'atteignent donc pas à la touche Tab dans l'aperçu.
- **`pdf_engine.make_local_page`** : la page « locale seulement » (profil sans stockage, droits retirés, intercepteur)
  est factorisée et sert au moteur d'impression et au visionneur (qui ajoute `chrome-extension` et `chrome` aux
  schémas autorisés, le visionneur étant une extension de Chromium). `engine.count_pdf_pages` (pypdf).
- **Tests** (`tests/test_preview.py`, 22) : construction sans Chromium, flèches, empilement, rendu réel des deux formats
  dans le dossier temporaire, modification non enregistrée visible dans le texte du PDF sans qu'un fichier du dossier
  de travail change, visionneur réellement peint (pixels), Tab, dossier supprimé à la fermeture, erreurs, pas de double
  rendu, rien réimprimé, F5, temporisation, annuler. `tests/test_editor.py` : le test de l'ancien Aperçu devient
  celui de « Ouvrir dans le navigateur ». `tests/conftest.py` : `--disable-gpu` pour Chromium (hors écran, sans cela le
  visionneur ne peint rien).

## Pas fait

- Pas de recette sur un vrai bureau Windows 11 avec GPU : le visionneur PDF y utilise l'accélération matérielle, non
  essayée ici (les tests et captures forcent le rendu logiciel).
- Le comportement de Tab est vérifié avec des événements clavier simulés, pas avec un vrai clavier ni un lecteur d'écran
  (le nom accessible du visionneur est posé, son contenu PDF reste celui de Chromium).
- ~~Dossiers `atelier-cv-apercu-*` non nettoyés~~ : nettoyés au lancement (troisième partie).
- Zoom ou ajustement de page choisis par l'utilisateur : le visionneur s'ouvre toujours ajusté à la largeur après une
  actualisation.

# Troisième partie : corrections après relecture indépendante

## Fait

- **Marges de page (bloquant)** : Qt imprime avec les marges de sa `QPageLayout` et ignore `@page`. Le PDF ATS avait
  perdu ses 7 mm en haut et en bas (le nom à 1,3 mm du bord). `pdf_engine.page_margins` lit la règle `@page { margin }`
  du HTML (1 à 4 valeurs en mm) et la met dans la mise en page ; le graphique (marge 0) ne change pas. Tests : lecture
  des marges, texte de la page 1 **et** de la page 2 d’un CV ATS de 2 pages à plus de 6 mm du haut (le test échoue
  sans la correction), marges des feuilles livrées. ADR 0003, architecture et plan corrigés.
- **Export qui ne se terminait plus** : `engine.discard` (suppression qui ne lève jamais) remplace tous les `unlink` de
  nettoyage (`PdfRenderer._finish`, `ExportController._fail`, `check_pdf`). Test avec un `*.pending.pdf`
  impossible à supprimer : `done(False, …)` arrive.
- **Renommage non atomique** : si un renommage échoue, les PDF déjà posés par cet export sont retirés et le message est
  français (`MESSAGE_WRITE`). Test.
- **Chemin trop long** : une page sans `.page` n’est plus imprimée (message « n’a pas pu être ouvert »), au lieu du source
  du HTML sur plusieurs pages. Test.
- **Titre du PDF** : `engine.set_pdf_title` (pypdf, au mieux) reprend le `<title>` ; liens et texte vérifiés intacts.
  `/ViewerPreferences` n’est pas reproduit.
- **Lecture d’autres fichiers (majeur)** : l’intercepteur n’accepte plus que le CV imprimé (page d’impression) ou les PDF
  de l’aperçu (visionneur) comme `file:` ; `LocalContentCanAccessFileUrls` est coupé pour la page d’impression ;
  `render_html` refuse un `theme.css` contenant `<` (c’était la porte d’entrée du script). Tests : `fetch` et `iframe`
  sur un fichier secret, chaque couche prouvée seule ; thème avec `</style><script>` ; le visionneur ne peut pas être
  envoyé vers un autre fichier. Cela règle aussi la navigation `file:` d’un lien du PDF dans le visionneur.
- **Aperçu sans clignotement** : deux visionneurs par format qui alternent ; le nouveau PDF charge dans celui qui est
  caché sous l’autre puis ils s’échangent 300 ms après la fin du chargement. Premier affichage : le message d’attente
  reste jusqu’à ce que le PDF soit prêt. Test.
- **Contrôle de contenu dans l’aperçu** : mêmes rubriques exigées que l’export (`engine.missing_sections`) ; une rubrique
  coupée donne un état orange « du contenu est coupé : Projets n’apparaît pas dans le PDF ». Test.
- **Messages d’erreur de l’aperçu** : texte propre au moteur et à l’écriture (plus « ouvrez avec Aperçu »), format nommé
  (« L’aperçu du CV ATS… »), « Cliquez sur Actualiser pour réessayer » hors erreurs de contenu, et un échec du moteur est
  réessayé au prochain rafraîchissement. Tests.
- **Version et Rendu final** : redessinés tout de suite (`PreviewPage.changed`), plus de seconde d’attente. Test.
- **Fenêtre minimale 900 × 600** : `STACK_BELOW` passe de 560 à 840 px, les deux CV de « Comparer » s’empilent (au lieu de
  deux colonnes d’environ 290 px). Test réécrit en conséquence.
- **Dossiers temporaires** : `remove_stale_folders` au lancement supprime les `atelier-cv-apercu-*` de plus d’un jour.
  Test. Limite : une autre session restée inactive plus d’un jour perdrait son dossier (le dit alors la page).
- **Documentation** : ADR 0003 (marges, titre, schémas du visionneur, limite de `preconnect`), plan V2, architecture.
- **Venv** : `playwright` et `greenlet` désinstallés (`pyee` n’y était pas).
- **Tests** : 195 passent ; `ruff`, `ruff format`, `mypy`, `check.ps1` et `security.ps1` passent. Captures
  `e1fix-*` (graphique, ATS, comparer, erreur, à 1240 × 860 et 900 × 600) regardées.

## Pas fait

- **Position de défilement** conservée après une actualisation : le visionneur revient en haut de page (le blanc, lui,
  a disparu). Pas de moyen simple de lire la position dans le visionneur PDF de Chromium.
- **`<link rel="preconnect">`** : connexion TCP nue non bloquée par le moteur seul ; le thème est maintenant refusé s’il
  contient `<`, ce qui ferme l’accès, mais aucun test avec écouteur TCP ni option `--host-resolver-rules` (à reprendre
  en E7 si des CV importés arrivent avec leur HTML).
- **Dépassement horizontal** : le message ne dit toujours pas quel champ déborde (étape E6) ; le format est nommé.
- Pas de refus explicite d’un chemin de plus de 240 caractères (le message générique « n’a pas pu être ouvert » suffit).
- Pas de « page entière » dans l’aperçu, ni le nom de la version dans l’état de la barre d’outils.
- **Vérifié hors écran seulement** : tout (tests et captures : plateforme `offscreen`, `--disable-gpu`). Pas de recette
  sur un vrai bureau Windows 11 avec GPU, DPI > 100 %, vraies touches dans le visionneur PDF, menu contextuel du
  visionneur, PDF de plusieurs pages graphiques (`max_pages` > 1 en graphique), délai de 30 s réel.
- Le titre du PDF et les marges ATS sont vérifiés par pypdf (position du texte), pas par comparaison de pixels avec
  l’ancien rendu Playwright.
