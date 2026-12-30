# Chantier du 2026-12-18 : corrections après recette

## Fait

- **Lisibilité** : titre et sous-titre de chaque page posés sur un panneau (plus de texte à même l'image du fond) ;
  bordures des champs et cases à 3:1 ; anneau de focus visible sur l'œil, les flèches et retour/avance.
- **Vocabulaire** : plus de clé brute à l'écran (Recommandations, Citation, Auteur, Ma façon de travailler, Nombre de
  pages maximum, Mission 1…) ; « Masquer ce lien » ou « ce projet » selon la page ; champ « Nom » inutile retiré des
  pages CV ; choix de présentation « CV graphique » / « CV simple pour les logiciels de recrutement (ATS) ».
- **CV imprimé** : le libellé GitHub vient du lien saisi (il affichait un pseudo figé) ; la ligne « PYTHON · BACKEND ·
  APPLICATIONS » est supprimée.
- **Saisie** : le nombre de pages maximum est un entier de 1 à 5, contrôlé à l'enregistrement ; un nombre à moitié
  tapé ne bloque plus l'ajout d'une formation, d'un groupe ou d'un projet ; le code couleur n'est plus limité à
  7 caractères et dit en toutes lettres quand il est faux.
- **Messages** : après un export raté, la barre d'état garde « Le PDF précédent est conservé » ; un blocage du rendu
  final affiche la raison et les pages concernées ; message clair si Chromium manque ; dossier non inscriptible ou
  application déjà ouverte : deux messages distincts.
- **Premier lancement** : carte de bienvenue affichée tant qu'il n'y a pas eu d'enregistrement, ses trois étapes
  sont de vrais boutons ; phrases d'accroche après la carte d'identité ; bouton « Ajouter une formation » sous les
  formations ; page choisie colorée selon sa famille.
- **Clavier et écran** : plus d'arrêts invisibles sur les zones de défilement ; hauteur minimale limitée à l'écran ;
  la barre de progression n'agrandit plus le bas de la fenêtre ; menus avec Alt+F et Alt+É.
- **Retrait** : une croix sur chaque formation, groupe de compétences et projet les retire (Ctrl+Z les ramène) ; un
  projet ou un groupe retiré disparaît aussi des CV qui l'affichaient ; les pages vides expliquent quoi faire.
- **Fichiers** : les `*.pending.pdf` d'un export interrompu sont effacés au lancement ; dossier de travail cherché
  dans le dossier « Documents » connu de Windows (redirection OneDrive comprise).
- **Outillage** : ruff, mypy, Bandit et pip-audit passent ; `scripts/make_icons.py` régénère les icônes depuis la
  mascotte ; Chromium installé dans l'environnement de développement (les tests PDF tournent).

## Choix et limites

- La charte suit CoralPick (docstring de `theme.py`) : fond redimensionné en lissé, bordures de champs plus claires
  que les jetons pour tenir 3:1.
- Les doublons d'une liste de CV sont fusionnés au chargement, volontairement (test dédié).
- Les séparateurs de ligne exotiques (U+2028, retour chariot seul) d'un fichier écrit à la main deviennent des sauts
  de ligne normaux dans les zones de texte multilignes.

## Pas fait

- Mascotte par page, images de listes vides, progression « 3 sections sur 5 », deux colonnes, cartes repliables,
  icônes cuivrées pour Enregistrer, Aperçu et PDF (demande d'illustrations).
- Moteur PDF embarqué ; renommage du dossier de données avec migration ; contenu de départ neutre.
- Rien n'a été vérifié sur un vrai écran Windows.
