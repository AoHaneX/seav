# Journal des modifications

## 0.2.0

Première version publiée. SeaV s'appelait
Atelier CV ; son espace de travail est repris au premier lancement, sans rien perdre.

- Un profil unique (coordonnées, expériences, formations, compétences, langues, projets, certifications, centres
  d'intérêt) et autant de CV que d'offres : on compose chaque CV élément par élément, jusqu'aux missions et aux
  compétences, avec un aperçu qui reste fidèle au PDF.
- Deux formats par CV : graphique et ATS (texte brut, sans image), exportés en PDF A4 vérifiés (une page, texte
  extractible, rubriques présentes).
- CV multilingues : une bibliothèque par langue, des versions d'un même élément reliées entre elles (`ref`), rien traduit
  sans votre accord.
- Des diagnostics fiables : sans mesure (moteur PDF indisponible), SeaV ne dit plus « page pleine » et n'invente aucun pourcentage ; la taille du texte annoncée est celle que la page imprime (8,82 pt, non 8,40) ; une impression ratée n'est jamais un CV qui « ne tient pas » ; les suggestions suivent l'offre, avec une explication, et les éléments à confirmer restent à part ; « Corriger automatiquement le contraste » (annulable) ; la vérification du PDF détaille chaque contrôle.
- Mise en page : jauge de remplissage, densité propre à chaque format, **Optimiser mon CV** (analyse, avant/après,
  suggestions de ce que la bibliothèque pourrait ajouter) qui ne touche jamais au contenu.
- Apparence : modèles, bibliothèque de thèmes (huit intégrés, galerie, fichiers `.seavtheme`, thème par défaut), liens et
  réglages par CV, export Word.
- Un CV complet pour une offre en un appel (`seav_generate`), avec niveaux de confiance, modes de validation, confirmations
  par groupe, annulation d'un import, contradictions gardées avec leur source, relecture contre les documents d'origine et
  réglages « Génération avec une IA » (menu Fichier).
- La fenêtre « Optimiser mon CV » s'adapte à l'écran (de 1280 × 720 à 4K, de 100 à 200 %) : actions toujours visibles,
  aperçu à la place des choix quand l'écran ne tient pas les deux.
- Pilotable par un assistant IA : interface locale `SeaV.exe --api` et connecteur `seav_*` de ReefKit Tools (12 outils).
  Rien d'existant n'est remplacé ni supprimé sans `confirm`, ce qu'un assistant déduit ou dont il n'est pas sûr reste « à confirmer »
  (le reste, issu de votre CV, est utilisable tout de suite sauf en mode strict), chaque écriture est sauvegardée et réversible.
- Tout reste sur l'ordinateur : aucun compte, aucun appel réseau (le moteur PDF refuse toute requête non locale).
