# 0003 — QtWebEngine fabrique les PDF (Playwright retiré)

Date : 2026-12-18. Statut : adoptée. Elle lève la limite ouverte de [`0002`](0002-workspace-and-package-resources.md).

## Contexte

Le PDF était fabriqué par Chromium piloté par Playwright. Le paquet `playwright` ne contient pas le navigateur : il
faut `python -m playwright install chromium` (environ 150 Mo, Internet requis). Une application autonome ne peut pas
demander cela à une personne qui l'installe. La V2 veut aussi un **aperçu intégré** qui montre exactement ce que le PDF
contiendra, y compris pour des modifications pas encore enregistrées.

## Essai (2026-12-18)

`QWebEnginePage.load(fichier HTML)`, puis `printToPdf` en A4, appliqué aux deux formats du CV de départ (premier essai
sans marge : voir « Marges » plus bas, la règle CSS `@page` n’y est pas honorée) :

- 1 page A4 (595 × 842 pt) pour chacune des 8 combinaisons (4 versions × 2 formats) ;
- polices et couleurs conformes (Chakra Petch embarquée dans le PDF du format graphique), texte extractible, liens
  cliquables ;
- les 8 PDF sortent en un peu moins de 4 secondes sur la machine de développement, démarrage de Chromium compris ;
- fonctionne hors écran (`QT_QPA_PLATFORM=offscreen`, utilisé par les tests) comme sur le bureau Windows (plateforme
  `windows`), avec ou sans `AA_ShareOpenGLContexts` ;
- Chromium 140 (`qWebEngineChromiumVersion()` : 140.0.7339.264) pour PySide6 6.12.1.

## Décision

`PySide6-WebEngine` remplace Playwright. Le module `pdf_engine.py` (`PdfRenderer`) tient **une** page web et une file
de travaux ; l'export (`export.py`, `ExportController`) enchaîne les travaux dans le fil de l'interface, vérifie chaque
PDF avec `engine.check_pdf` (sans Qt), puis renomme tous les PDF d'un coup. L'aperçu intégré (`preview.py`, étape E1,
utilise le même moteur : aperçu et PDF sont identiques par construction.

Points de conception :

- **Un seul fil.** Qt WebEngine ne vit que dans le fil de l'interface : tout est asynchrone, par signaux. Plus de fil
  de travail.
- **Prêt avant d'imprimer.** La page est interrogée toutes les 50 ms jusqu'à `document.readyState === 'complete'` et
  `document.fonts.status === 'loaded'` (une promesse n'est pas attendue par `runJavaScript`), puis une pause de 300 ms,
  valeur validée sur les vrais CV.
- **Débordement horizontal.** Même test qu'avant (`.page` plus large que sa boîte). Une page sans fenêtre n'a pas de
  largeur (`innerWidth` vaut 0, ce qui ferait déborder à tort le format ATS) : la feuille reçoit la largeur d'une page A4
  le temps de la mesure.
- **Délai de 30 secondes** par travail, avec un message en français ; la page est alors reconstruite, car une page
  abandonnée peut encore répondre.
- **Marges.** `printToPdf` imprime avec les marges de la `QPageLayout` reçue et ignore la règle CSS `@page` (constaté
  sur le PDF ATS : 7 mm de marge en haut et en bas perdus avec des marges nulles, par rapport à Playwright qui
  honorait `prefer_css_page_size`). `pdf_engine.page_margins` lit donc `@page { margin: … }` dans le HTML (1 à 4
  valeurs en mm) et construit la mise en page avec ; le format graphique (marge 0) n’est pas touché.
- **Titre du PDF.** Chromium n’écrit pas `/Title` via Qt : l’export le pose après coup avec `pypdf`
  (`engine.set_pdf_title`, le `<title>` du HTML), au mieux, sans jamais faire échouer l’export.
- **Aucun accès réseau ni autre fichier.** Un CV est un fichier local autonome. La page vit dans un profil sans
  stockage (ni cache ni cookie sur le disque), `LocalContentCanAccessRemoteUrls` et `LocalContentCanAccessFileUrls`
  sont désactivés et un intercepteur de requêtes refuse tout ce qui n’est pas `file:`, `data:`, `blob:` ou `about:`,
  et tout `file:` autre que le CV imprimé lui-même. Le visionneur de l’aperçu ajoute `chrome-extension:` et
  `chrome:` (c’est une extension de Chromium) et n’ouvre que les PDF de l’aperçu. Couches testées chacune : un CV ne
  peut rien charger en ligne ni lire un autre fichier. **Limite connue** : `<link rel="preconnect">` ouvre une
  connexion TCP sans requête, donc sans passer par l’intercepteur ; il faudrait pour cela du HTML injecté. Les
  champs du CV sont échappés par Jinja, et `engine.render_html` refuse un `theme.css` contenant `<` (le thème est
  inséré tel quel) : la porte d’entrée est fermée, mais le moteur seul ne garantit pas l’absence de connexion nue.
  Greffons, ouverture de fenêtres, presse-papiers, icônes, capture d'écran et contenu
  mixte sont désactivés ; JavaScript reste actif (contrôle du débordement).
- **`AA_ShareOpenGLContexts`** est posé avant la création de `QApplication` (`__main__.py`, `tests/conftest.py`) comme
  le demande la documentation Qt pour QtWebEngineWidgets. Vérifié ici : l'impression par `QWebEnginePage` fonctionne sans,
  hors écran comme sur le bureau Windows ; l'attribut est donc une précaution pour l'aperçu (`QWebEngineView`), sans effet
  mesuré sur l'impression.
- **Même contrat qu'avant** pour la fenêtre : signal `done(succès, résultat)`, verrou « occupé », fermeture refusée
  pendant un export, `*.pending.pdf` renommés ensemble ou supprimés, `next_available_path` (jamais d'écrasement).

## Conséquences

- **Paquet plus lourd** : `PySide6-WebEngine` exige `PySide6-Addons`. Dans le `.venv`, `PySide6/` pèse 650 Mo dont
  `Qt6WebEngineCore.dll` 195 Mo et `resources/` 102 Mo ; le paquet distribué ajoutera environ 300 Mo (à mesurer à
  l'étape de distribution, avec le filtrage des modules inutiles).
- **Playwright disparaît** : plus de `playwright install`, plus de pilote Node, plus de téléchargement. Rien à
  installer en dehors de l'application.
- **Un seul moteur** pour l'aperçu et le PDF.
- **Licences** : Qt WebEngine est sous LGPL v3 (ou GPL) et embarque Chromium (BSD 3 clauses) avec ses composants tiers :
  `THIRD_PARTY_NOTICES.md`, inventaire complet à produire à l'étape de distribution.
- `python -m atelier_cv.engine` ne produit plus que le HTML (le moteur reste sans Qt) ; le PDF se fabrique dans
  l'application.
- `check_pdf` lit désormais le texte de **toutes** les pages pour chercher les rubriques (avant : première page
  seulement, ce qui refusait à tort un CV de 2 à 5 pages autorisé par `max_pages`).

## Risques

- **Le rendu dépend de la version de Qt WebEngine.** Une mise à jour de PySide6 change Chromium, donc peut changer
  une césure ou un espacement : le HTML est protégé par des empreintes (`tests/test_render_golden.py`) mais pas le
  rendu du PDF, seulement vérifié (1 page, rubriques, liens). Garder `PySide6-WebEngine` borné (`>=6.8,<7`) et relire
  les PDF de départ à chaque montée de version.
- **Intégration continue sans écran** : les tests passent en `offscreen` ; un poste sans GPU ni pilote graphique n'a
  pas été essayé. Les tests PDF portent le marqueur `slow` (`check.ps1 -SkipSlow`).
- **Mémoire** : Chromium démarre des processus à l'export ; la page est libérée après chaque export.
- **Chemin trop long** : Chromium traite un fichier dont le chemin dépasse environ 260 caractères comme du texte ;
  la page sans `.page` est refusée (message « n’a pas pu être ouvert ») au lieu d’imprimer le source du HTML.
- **Pas de recette sur un vrai bureau** avec affichage : vérifié hors écran et avec la plateforme `windows` sans fenêtre
  visible.
