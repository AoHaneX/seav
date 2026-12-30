# Aperçu stable et parcours multilingue (2026-12-29)

Second audit du jour, repris sur un espace fictif (bibliothèque française vide + CV anglais, puis démo). Aucun changement
de format de fichier ni d'API : `docs/api-assistants.md` est inchangé.

## Corrigé

| Constat | Correction (à la source) |
|---|---|
| Mon profil : onglet « Français » sélectionné alors que les champs anglais sont chargés (Accueil → CV récent anglais) | `LibrarySelector.set_entries` suit la bibliothèque chargée (l'onglet « Informations communes » est gardé quand c'est l'espace affiché) ; Accueil, « Ouvrir ce CV », sélecteur de langue et gestion des bibliothèques passent par là ; aperçu et export d'un CV d'une autre langue ne changent pas la bibliothèque éditée |
| Aperçu : graphique à pleine largeur qui déborde dans le volet réduit (Graphique → Comparer) | Voile (`preview.Veil`) : dernière image du CV mise à l'échelle comme le visionneur le fera, posée dès que le volet change de taille, retirée quand il a eu le temps de se recaler **et** a peint la page |
| Aperçu : grande zone sombre à l'ouverture, au repli des contrôles, au réaffichage | Un visionneur qu'on vient de montrer est une zone plate un instant (jusqu'à ~1 s) : le voile reste jusqu'à ce que `grab()` montre autre chose qu'une couleur unie (`Pane._uncover`, 40 essais de 60 ms au plus) ; le voile est remis **au-dessus** du visionneur que `QStackedLayout` vient de remonter |
| Aperçu : retour en haut après « Actualiser » sur un CV identique | `engine.pdf_signature` (SHA-256 du PDF sans `/CreationDate`, `/ModDate`, `/ID`) : un tirage qui dessine la même chose n'est pas rechargé, zoom et position restent |
| Aperçu : un autre CV ou format laisse l'ancien affiché sous le nouveau titre | Suivi du CV par volet (`pane.cv`), volet vidé et message d'attente quand le CV demandé change, résultats d'un rendu périmé jetés (`_stale`), le dernier rendu demandé gagne toujours |
| Pas de zoom « page entière » | « Page entière » (`view=Fit`) ajouté à « Largeur » et aux pourcentages ; le zoom rouvre le PDF sans réimprimer |
| (trouvé à l'essai sur l'exe) Retour à un zoom déjà utilisé (100 % → Largeur) : l'ancien zoom reste 8 s | Chaque chargement a une adresse à lui (`?n=`) : le visionneur ignorait le rechargement de l'adresse qu'il tenait déjà (ni `loadFinished`, ni échange avant la minuterie de 8 s) |
| Mes CV : « Aucun CV » au-dessus de cinq CV anglais | Compteur à portée : « Aucun CV en Français · 5 en English » ; liste vide qui renvoie aux autres langues |
| Aide « changez de bibliothèque pour ouvrir un CV » contredit « Ouvrir ce CV » | Texte aligné : « Ouvrir ce CV » affiche la bibliothèque pour la modifier, « Aperçu » et « Exporter » n'en changent pas |
| Accueil : « Créez un CV d'abord » à côté de CV anglais | « Mon CV pas à pas » dit à quelle bibliothèque s'appliquent les étapes, et l'étape CV mène au CV le plus récent d'une autre langue (`progress.steps(elsewhere=…)`) |

## Vérifié

- Tests ciblés : `test_multilingual_exports` (18, dont Accueil → CV anglais → Mon profil par toutes les voies, portées des
  compteurs, étapes de l'Accueil), `test_preview_settle` (9 : signature, tirage identique écarté, rendu tardif ignoré,
  voile à la taille, voile jusqu'à la peinture, voile au-dessus du visionneur remonté), `test_preview` (zoom, aller-retour
  de zoom, CV différent, succession rapide), `test_library_ui`. Les deux derniers correctifs (voile remonté, adresse
  distincte) échouent sans leur ligne.
- **Exe Windows réel** (`SeaV.exe`, espace fictif `SEAV_HOME`, piloté par UI Automation, mesure d'images : proportion de
  gris uni du visionneur par capture, toutes les 60 à 150 ms) à 1 250 px, plein écran (1 936 × 1 048) et 1 000 / 1 450 px :
  Graphique ↔ ATS ↔ Comparer, repli / dépli des contrôles, redimensionnement, « Page entière », 100 % ↔ Largeur,
  succession rapide de 4 formats (ATS affiché à la fin), volet à côté (ouverture, trois formats, masquer / réafficher,
  redimensionnement) : aucune capture de zone sombre unie, texte toujours lisible. Défilement + « Actualiser » (Largeur
  et 100 %) : 0 pixel de différence sur 24 captures.
- Suite complète, ruff, mypy, bandit : voir le résumé de fin de session.

## Pas fait / limites

- La position de lecture n'est conservée que si le CV est **identique** : le visionneur PDF de Chromium n'expose ni sa
  position ni JavaScript (iframe hors processus) ; un CV modifié rouvre en haut (voile en attendant).
- Les toutes premières captures d'un redimensionnement de fenêtre montrent l'ancienne mise en page ou une zone noire
  du système (Windows, pas le visionneur) pendant 1 à 2 images.
- Si `grab()` ne peut pas lire le visionneur (pilote graphique), le voile retombe au bout de 2,4 s au plus, ou reste neutre
  sans image du CV : jamais bloqué.
- Pas d'essai sur un bureau HiDPI mélangé (écran principal à 100 %), ni avec une vraie souris sur les poignées de la
  fenêtre (déplacement par `MoveWindow`). La suite complète hors écran de l'audit aborte sur `0x80000003` chez l'auditeur :
  non reproduit ici (tout passe), non expliqué.
- `SeaV.exe` reconstruit (`release/SeaV-v0.2.0-win64.zip`), rien commité ni publié.
