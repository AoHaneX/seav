# 0024 — Une bibliothèque de thèmes d'apparence

Date : 2026-12-30. Statut : adoptée. Format des données : **3** (inchangé, aucune migration : `apparence.theme` et
`apparence.banniere.*` sont facultatifs ; un CV d'avant se charge et s'imprime sans changement). Suite de l'ADR 0019
(modèles d'apparence et personnalisation modulaire) et de l'ADR 0023 (la densité par format).

## Contexte

L'apparence d'un CV (`apparence`, ADR 0019) était réglable à la main, avec quatre « modèles d'apparence » qui ne
changeaient que quelques réglages. Le style de référence de l'utilisateur (« Bubble », dégradé marine, trois bulles
turquoise, sans filet) n'existait que dans une règle CSS écrite à la main dans `styles/theme.css` du TestSpace : ni
partageable, ni appliquable à un autre CV, ni connu d'un assistant. Il fallait une vraie bibliothèque, **sans second
système concurrent** de l'apparence.

## Décisions

1. **Un thème est un bloc `apparence` sans rien de personnel.** Il garde tout le style (couleurs, polices, bannière et son
   image décorative, colonnes, marges, titres, compétences, puces, forme de la photo, façon de choisir la densité, cible de
   remplissage) et jamais ce qui appartient à un CV : les sauts de page (`pagination`), l'affichage de la photo
   (`photo.afficher`), l'échelon mesuré (`densite.niveau`, `niveau_ats`, `colonne`), la marque `theme`. Aucun texte du CV
   n'y entre (le texte du surtitre reste dans le CV, son apparence dans le thème). Module sans Qt : `themes.py`.
2. **Trois sortes de thèmes, une seule liste.** Les huit thèmes intégrés (`themes_builtin.py`) : Bubble, Abyss, Coral,
   Lagoon, Minimal, Corporate, Developer, Paper, de portée `complet` ; les quatre retouches d'avant (Aéré, Compact, En-tête
   centré, Colonne à gauche), de portée `retouche` (ne fixent que quelques réglages, fusionnés dans le style du CV) ; les
   thèmes de l'utilisateur, un dossier chacun, `<racine>/themes/<id>/theme.json` + `img-xxxxxxxx.jpg`. Les modèles
   enregistrés avant (`reglages.json`) sont lus une fois dans ce dossier (`migrate_looks`) ; l'ancien réglage reste en place.
   Les favoris et le thème par défaut sont dans `reglages.json`, clé `themes`.
3. **Un CV garde une copie, pas un lien.** Appliquer un thème copie le bloc dans le CV et y pose `apparence.theme = {"id"}`.
   Modifier, renommer ou supprimer un thème ne change jamais un CV qui l'a déjà : il faut le réappliquer (à un CV, à
   plusieurs, à une bibliothèque, à tous, avec aperçu `dry_run` et confirmation quand un style existant est remplacé).
   L'image décorative est copiée dans l'espace de travail à l'application et dans le thème à l'enregistrement : elle survit
   à la suppression du fichier d'origine.
4. **« Personnalisé » est calculé, pas stocké.** `themes.differences(bloc, thème)` liste les parties du CV qui s'écartent
   du thème d'origine ; vide = « thème X », non vide = « Personnalisé », thème supprimé = « thème perdu ». L'interface
   propose alors : enregistrer dans le thème, enregistrer sous un nouveau nom, revenir au thème, annuler (Ctrl+Z).
5. **Thème préféré.** Un seul, dans les réglages. `document.create` (API, assistant, fenêtre « Nouveau CV » quand le modèle
   choisi est « par défaut ») le donne au nouveau CV, sauf si l'on demande un `theme` précis, un `look`, ou `copy_from`
   (qui garde le style du CV copié) ; `theme: "none"` n'en donne aucun. Un `look` explicite n'est jamais posé sur le thème
   préféré (`document.compose` injecte `theme: "none"`).
6. **Bannière : `apparence.banniere`** gagne cinq types (`modele`, `aucune`, `unie`, `degrade`, `image`) et des réglages
   fins facultatifs : `couleur2`, `angle`, `voile`, `filet` (`actif`, `epaisseur` en mm, `couleur`), `decorations` (`actif`,
   `couleur`, `taille`, `position`, `opacite`), `textes` (couleur de chaque ligne de l'en-tête). Présent sans `actif` = actif.
   Sans clé, le rendu est **octet pour octet** celui d'avant (tests d'or). Bubble n'a plus de règle manuelle : le filet est
   un réglage enregistré (`filet.actif: false`). *Une règle CSS écrite à la main dans `styles/theme.css` passe toujours après
   et l'emporte (le Généraliste du TestSpace garde la sienne ; elle masque un filet coloré demandé).*
7. **Surtitre** : clé `surtitre` du CV (texte de 80 caractères au plus, `document set`, champ « Surtitre » de l'éditeur),
   affiché par le CV graphique seulement ; couleur et affichage dans le thème.
8. **Fichier `.seavtheme`** (`theme_package.py`) : un ZIP de huit entrées au plus (manifeste, `theme.json`, miniature, images JPEG
   de `assets/`), jamais de feuille de style, de script, de police, de lien ni de chemin. La lecture refuse tout nom hors
   liste, dossier, lien, entrée chiffrée ou trop grosse, archive qui gonfle (limites 16 Mo / 14 Mo décompressés), image qui
   n'en est pas une, version plus récente ; ne garde de `apparence` que les clés connues et les revalide avec les règles d'un
   CV. Octets identiques pour un même thème (dates fixes). Un nom déjà pris est refusé (le nom du fichier est remplaçable).
9. **API et connecteur** : un module `api/ops_theme.py` (`theme.list|get|default|set_default|create|update|rename|duplicate|
   delete|favorite|apply|export|import`, réponses compactes, ids stables, nom accepté à la place de l'id) ; les anciennes
   opérations `appearance.templates|apply_template|save_template|delete_template` restent, réécrites sur les thèmes (mêmes
   noms et clés de réponse). Écriture par `Session.commit` sous `WriteLock`, suppression et remplacement après `confirm`,
   chemins dans les dossiers autorisés seulement. Onzième outil du connecteur : `seav_themes`.
10. **Interface** : la page Apparence remplace la carte « Modèles d'apparence » par une galerie (Thème par défaut, Favoris,
    Thèmes intégrés, Mes thèmes) ; vignette, nom, description, **Appliquer** et un menu (prévisualiser, modifier, dupliquer,
    renommer, favori, par défaut, exporter, supprimer). Le contrôleur (`theme_controller.py`) porte toutes les actions et les
    questions posées à l'utilisateur ; la fenêtre ne garde que le câblage.
11. **Les polices d'un thème atteignent l'ATS.** Le CV ATS ignore bannière, photo et couleurs mais suit déjà `police`,
    `echelle`, `marges`, `espacement`, `densite` (ADR 0019/0022). Un thème qui change la police change donc aussi le CV ATS :
    c'est voulu pour sept des huit thèmes (Georgia, Segoe, Verdana, Arial, Calibri, Consolas : un test exige au moins cinq
    polices de titres différentes) ; Bubble ne fixe pas de police (le Chakra Petch du graphique est le défaut, l'ATS reste
    en Arial). Vérifié : pour chaque thème complet, le HTML ATS est celui du seul bloc réduit aux parties
    que l'ATS lit.

## Conséquences

- TestSpace (vrai PDF) : Bubble donné par défaut à un nouveau CV et à six copies des CV d'essai, optimisés en `auto` ;
  **pages ATS inchangées (1→1 ×4, 2→2 ×2), zéro image dans l'ATS, texte ATS identique** (sauf un retour à la ligne d'URL du
  Minimal, dû au changement de densité) ; rendu de `mon-cv` avec Bubble **identique au pixel** à celui de la règle manuelle
  (840 × 1 180).
- Les thèmes de l'utilisateur vivent dans `<racine>/themes/`, **hors du paquet de données et des sauvegardes** : les
  sauvegarder = les exporter (`.seavtheme`). Un thème intégré ne se supprime ni ne se modifie : il se duplique.
- Un thème peut donner un CV qui déborde (Minimal avait coupé l'en-tête du CV de démonstration ; corrigé : interligne serré,
  hauteur d'en-tête par défaut) : `document.optimize` règle ensuite le remplissage ; les thèmes ne promettent pas la page.
- Les vignettes et l'aperçu de la galerie sont des dessins schématiques (Qt), pas des captures du vrai rendu : un test
  exige huit thèmes complets aux structures différentes.

## Pas retenu

- Un lien vivant CV → thème (modifier un thème changerait tous les CV : contraire à « jamais en silence »).
- Une seconde famille de réglages à côté de `apparence` (les thèmes *sont* des blocs `apparence`).
- Du CSS libre dans un thème (donnée seulement : aucune exécution, aucune ressource distante).
