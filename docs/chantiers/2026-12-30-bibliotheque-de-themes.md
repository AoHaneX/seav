# 2026-12-30 — Bibliothèque de thèmes et personnalisation avancée

Décisions : [ADR 0024](../decisions/0024-bibliotheque-de-themes.md). Rien n'est publié ni versionné (0.2.0 locale, pas de
dépôt ; format des données 3, aucune migration).

## Fait

- **Un thème = un bloc d'apparence sans rien de personnel** (`themes.py`, `theme_package.py`, `themes_builtin.py`,
  `theme_media.py`) : le style, l'image décorative copiée avec lui, jamais les sauts de page, la photo affichée, l'échelon de
  densité mesuré ni le texte du CV. Un CV garde une **copie** et une marque `apparence.theme` ; modifier ou supprimer un thème
  ne change jamais un CV déjà habillé. « Personnalisé » = écart calculé entre le CV et son thème.
- **Huit thèmes intégrés vraiment différents** : Bubble, Abyss, Coral, Lagoon, Minimal, Corporate, Developer, Paper (bannière,
  polices, colonnes, titres, compétences, séparateurs, cible de remplissage) + les quatre anciennes retouches (Aéré, Compact,
  En-tête centré, Colonne à gauche) devenues des thèmes de portée « retouche ». Les modèles personnels d'avant sont repris
  une fois dans la nouvelle bibliothèque.
- **Bubble** : dégradé #00192D → #021426, trois bulles turquoise, grands cercles translucides, **sans filet** (réglage
  enregistré `filet.actif: false`, plus une règle CSS à la main), nom blanc, poste #1BC5EB, deux colonnes, principale blanche,
  latérale bleu très clair, titres marine, séparateurs cuivre, cible 92 %. Reproductible sur un espace vierge.
- **Bannière avancée** : unie, dégradé (angle), image (importée, recadrée, voile), hauteur, filet haut (actif, épaisseur,
  couleur), décorations (couleur, taille, côté, opacité), couleur de chaque ligne de l'en-tête, alerte de contraste ; **surtitre**
  facultatif (texte dans le CV, apparence dans le thème).
- **Galerie** dans Apparence (Thème par défaut / Favoris / Thèmes intégrés / Mes thèmes) : vignette, description, Appliquer,
  Prévisualiser, Dupliquer, Renommer, Modifier, Supprimer, Favori, Par défaut, Exporter ; barre d'état « thème X / Personnalisé /
  thème perdu » avec Enregistrer dans le thème, Enregistrer sous, Revenir au thème, Annuler, Appliquer à plusieurs CV, Importer.
- **Thème par défaut** : donné à un nouveau CV créé dans la fenêtre ou par une IA sans style demandé (jamais sous un style
  explicite, jamais à une copie).
- **`.seavtheme`** : export/import durci (données seulement : aucun script, feuille de style, police, lien ni chemin ; limites
  de taille, lien, chiffrement, archive qui gonfle ; version plus récente refusée).
- **API / connecteur** : `theme.list|get|default|set_default|create|update|rename|duplicate|delete|favorite|apply|export|import`
  (réponses compactes, ids stables), anciennes opérations de modèles gardées ; `appearance.get|set` et `document.create|set`
  étendus (`theme`, `surtitre`, bannière) ; outil `seav_themes` (onzième) dans ReefKit-Tools, tests et docs à jour.
- **Tests** : `test_themes.py`, `test_api_themes.py`, `test_theme_ui.py`, `test_themes_render.py` (dont impression réelle de
  chaque thème), `test_appearance_banner.py`, `test_look.py` adapté ; connecteur 148 réussis + e2e réel (thème par défaut,
  création, export, import). **Suite complète : 2 064 réussis** (10 min 30), ruff et mypy propres, bandit propre (sept `assert` d'`ops_theme.py` remplacés par un
  assistant typé), pip-audit : seule la faille connue de Pillow 13.0.0 (CVE-2026-137940), sans correctif encore.

## Vérifié sur le TestSpace (vrais PDF, copies jetables ou espace de test)

- Bubble défini comme thème par défaut, **persistant entre processus** ; un nouveau CV le reçoit tout seul ; six copies des CV
  d'essai (minimal, intermédiaire, Java lisible, complet, intégral, Généraliste) habillées de Bubble puis optimisées en `auto` :
  **ATS inchangé** (1→1 ×4, 2→2 ×2 pages, 0 image, texte identique à un retour à la ligne d'URL près), graphique 1/1/1/1/2/2
  pages.
- Rendu de `mon-cv` en Bubble **identique au pixel** à celui de la règle manuelle (840 × 1 180) ; la règle `styles/theme.css`
  du TestSpace est **laissée en place** (fichier de l'utilisateur) : elle est désormais redondante.
- Bannière perso (dégradé violet-rose, filet doré, décorations blanches, surtitre) → thème « Banniere violette » → `.seavtheme`
  (ni texte du CV ni donnée personnelle dedans, relu octet par octet) → **espace vierge** : importé, appliqué à un nouveau CV,
  réglages identiques.
- Ajouts laissés dans le TestSpace : CV `essai-bubble-par-defaut`, `essai-banniere-perso`, `bubble-*` (copies), thème
  « Banniere violette », défaut = Bubble, fichier `exports/banniere-violette.seavtheme`.

## Pas fait / limites

- **Vignettes et aperçu = dessins schématiques** (Qt), pas des captures du vrai rendu (rapide et sans WebEngine) : l'aperçu
  du thème n'est pas la page réelle ; l'essai vrai se fait en appliquant (annulable, Ctrl+Z).
- **Thèmes de l'utilisateur hors paquet de données et sauvegardes** (`<racine>/themes/`) : les exporter pour les garder.
- « Appliquer à plusieurs CV » de l'interface ne couvre que la bibliothèque affichée ; l'API (`library`, `all`) couvre le reste.
- Pas d'éditeur de description d'un thème personnel dans l'interface (API seulement).
- Les anciennes opérations de modèles (`appearance.save_template`…) enregistrent désormais des thèmes (mêmes noms et clés de
  réponse) : un thème n'est plus une simple liste de retouches.
- Le CV ATS suit les **polices**, l'échelle, les marges, l'espacement et la densité d'un thème (comportement d'avant, vérifié) :
  un thème à polices fantaisie change aussi l'ATS (Bubble n'en fixe aucune).
- Le type de bannière par défaut d'un CV sans `banniere` reste « aucune » (inchangé) ; une règle CSS à la main dans
  `styles/theme.css` passe après tout thème et masque un filet demandé.
- Non fait : essai avec un vrai assistant (le connecteur est essayé par un vrai client MCP de test), essai sur un vrai bureau HiDPI,
  installeur.
