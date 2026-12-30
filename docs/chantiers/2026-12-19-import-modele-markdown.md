# Chantier du 2026-12-19 : import du profil par modèle Markdown (« Remplir avec une IA »)

Décision : [ADR 0011](../decisions/0011-import-par-modele-markdown.md). Guide utilisateur : [`../modele-import.md`](../modele-import.md).

## Fait

- **Générateur** (`profile_markdown.py`, sans Qt) : modèle vide ou prérempli avec le profil en mémoire, consignes en
  français neutres (« ton assistant IA », aucun nom d'outil ou d'éditeur), un exemple fictif **par section** dans un bloc
  `exemple` (ignoré à la lecture, fabriqué par le même générateur) et un bloc vide à copier ; écriture en UTF-8, jamais par-dessus
  un fichier (mode `x`, nom libre suivant `… (2).md`).
- **Lecteur tolérant** : ne lève jamais d'exception ; erreurs / réserves / lignes ignorées avec numéros de ligne ; limites
  (1 Mo, 200 éléments par section, 200 et 2 000 caractères par champ) ; caractères de contrôle retirés ; adresses
  contrôlées avec les règles du modèle ; HTML jamais interprété. Aller-retour exact vérifié (profil de départ, profil riche).
- **Fusion** (`profile_import.py`, sans Qt) : « Ajouter » (doublons ignorés par clé normalisée, aucun texte écrasé, identité
  jamais écrasée) et « Remplacer » (les éléments qui restent gardent leur identifiant et leurs réglages, sections vides
  gardées), option « Ne pas importer les éléments à confirmer », lignes `à confirmer` ajoutées à `a_confirmer`, résultat
  validé par `model.validate` avant tout, identifiants par `model.new_id` avec les identifiants supprimés réservés.
- **Interface** : `import_dialog.py` (fichier ou texte collé, rapport, aperçu, mode, aide en trois étapes, phrase sur la
  confidentialité, « Rien n'est enregistré… Ctrl+Z annule l'import »), menu Fichier (deux entrées), bouton « Remplir avec
  une IA » sur l'Accueil (les trois boutons passent à la ligne si la fenêtre est étroite) et sur Mon profil. L'import est
  une modification ordinaire : annulable, propagée aux CV, indicateur « non enregistré », rien d'écrit avant Enregistrer.
- **Tests** : 103 nouveaux (1096 → 1199) : `test_profile_markdown.py` (aller-retour, 41 entrées désordonnées, limites,
  absence d'imports réseau), `test_profile_import.py` (ajout, remplacement, doublons, identifiants, validation),
  `test_import_flow.py` (fenêtre : annuler, CV qui suivent, refus sans effet, modèle jamais écrasé, clavier, captures
  1240x860 et 900x600). Les captures ont été regardées : vide, rapport avec réserves, aperçu en mode « Remplacer » ; corrigé :
  hauteur de l'onglet fichier, formulation « (remplacé) » pour l'identité, bouton de l'Accueil qui faisait déborder la fenêtre
  de 900 px (un test existant l'a attrapé).
- `scripts/check.ps1` (ruff, format, mypy, pytest complet) et `scripts/security.ps1` : voir le message final pour le résultat
  de la dernière exécution. Empreintes dorées du rendu : intactes.

## Pas fait

- **Import d'un PDF, de Word ou de LinkedIn** : volontairement pas construit (ADR 0011). Piste : une fonction
  « estimation à vérifier » qui préremplit ce même modèle (jamais le profil directement).
- Champ « accroche » dans le modèle (il appartient à chaque CV). Réglages `masquer_*`, photo, recommandations et méthode
  hors modèle.
- Aide dans l'éditeur du profil au-delà des deux boutons ; pas de copie du modèle dans le presse-papiers.

## Vérifié hors écran seulement

Tout : tests et captures `QWidget.grab()` en offscreen, boîtes de dialogue remplacées par des réponses. Aucune vraie IA,
aucun vrai bureau Windows, aucun vrai sélecteur de fichier (l'option « ne pas confirmer l'écrasement » de la boîte
d'enregistrement n'est vérifiée que par l'appel) ni Notepad n'ont été essayés.

## Ce que l'utilisateur verra

Menu Fichier : « Importer mon profil depuis un fichier… » et « Obtenir le modèle à remplir avec une IA… » ; un bouton
« Remplir avec une IA » sur l'Accueil et en haut de Mon profil. Le premier ouvre une fenêtre (aide en trois étapes, « Obtenir
le modèle… », choix Un fichier / Texte collé, rapport de lecture à gauche, « Ce qui sera fait » à droite, Ajouter ou
Remplacer, case « Ne pas importer les éléments à confirmer », Importer). Après l'import : page Mon profil, message d'état
« Profil importé… Ctrl+Z annule l'import », point « Non enregistré ».

## Risques résiduels

- Une mission qui commence par une étiquette connue (« Contrat : … ») est lue comme un champ ; les lignes vides dans une
  valeur sont perdues ; une langue sans niveau est importée mais bloque l'enregistrement jusqu'à correction.
- Les IA réelles produisent des variantes non prévues : le lecteur les signale plutôt que de les deviner, au prix de
  quelques lignes à corriger à la main.
