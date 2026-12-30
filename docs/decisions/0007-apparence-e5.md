# 0007 — Apparence (étape E5) : un bloc `apparence` par CV, des images dans `images/`

Date : 2026-12-18. Statut : adoptée. Elle **précise** [`0004`](0004-modele-v2.md) et [`0006`](0006-mes-cv-e4.md) avant la
première ouverture d'un dossier V2 chez l'utilisateur : le format reste `format_version: 2`, sans migration. Tout est
**additif** : un CV sans `apparence` et un profil sans `photo` s'impriment à l'identique, octet pour octet.

## Décisions

### Un bloc clairsemé par CV

```yaml
apparence:
  modele:   {style: sobre, colonnes: 1}                      # moderne | sobre | professionnel ; 1 | 2
  banniere: {type: image, image: img-1a2b3c4d, moyenne: "#2a5aa0"}   # modele | aucune | unie | image
  photo:    {afficher: true, forme: rond}                    # rond | arrondi | carre
  couleurs: {navy: "#123abc"}                                # sept couleurs (`COLORS`)
  police:   {titres: georgia, texte: calibri}                # sept polices de la liste (`FONTS`)
  echelle:  {graphique: 1.1, ats: 1.0}                       # 0,75 à 1,25
  marges:   {graphique: larges, ats: etroites}
```

- **Clairsemé** : un réglage égal au style de base est retiré, un bloc vide disparaît (`appearance_model.normalise`,
  idempotent). Absent = « comme avant » : le CV suit `styles/theme.css`, qui reste la base commune.
- **Seul le CV graphique** prend le modèle, la bannière, la photo et les couleurs. Le **CV ATS** reste sobre, en une
  colonne et **sans aucune image** ; seules les polices, la taille du texte et les marges s'y appliquent (les marges par
  `@page`, lues par `pdf_engine.page_margins`, qui prend la **dernière** règle du `<style>`).
- **Validation** en français, qui nomme le CV. Un réglage d'un CV ne touche jamais un autre.
- Le CSS produit (`appearance_model.plan`) est **ajouté après** la mise à l'échelle des tailles de police : il n'est pas
  remis à l'échelle. Les modèles Sobre et Professionnel et la colonne unique viennent de `styles/visuel-modeles.css`,
  jointe seulement quand elle sert (donc rien de plus pour un CV sans réglage).
- **Pas de dégradé avec transparence** dans ce qui s'imprime : Skia (le moteur PDF de Qt WebEngine) imprime ces dégradés
  trop foncés (double transparence, constaté sur des pixels). La décoration marine n'utilise que des bordures, des fonds
  `rgba` et des ombres ; le voile d'une image de bannière est une couche plate (`header::before`) : écrit en dégradé, un
  voile blanc sortait gris moyen dans le PDF (mesuré sur les pixels), ce qui faussait le contraste calculé.

### Bannière

`modele` (« classique » = l'aspect d'origine, défaut ; lagon, corail, récif, algues, sable), `aucune` (en-tête clair
sur le fond de la page, couleurs foncées), `unie` (une couleur), `image`. La couleur du texte de l'en-tête est choisie
par calcul (contraste WCAG, au moins 4,5 : sinon la teinte est assombrie ou éclaircie, ou un avertissement s'affiche).
Pour une image, le calcul se fait sur la **couleur moyenne** gardée (`moyenne`) et un voile à 50 % (blanc ou noir) ; un
texte sur une image très contrastée reste donc jugé sur la moyenne seulement (limite connue).

### Images

- Fichier choisi : PNG, JPEG ou WebP reconnus **par leur contenu**, 15 Mo et 8 000 px au plus, lien symbolique refusé ;
  chaque refus est un message français. Le fichier de l'utilisateur n'est jamais modifié.
- Recadrage (`crop.CropBox`, sans Qt ; `crop_dialog.CropDialog`) : proportion verrouillée (bannière 210:50, photo 1:1),
  zoom 1 à 8, souris (déplacer, coins, molette), clavier (flèches, Maj, + et −, Entrée, Échap), aperçu du résultat.
- Résultat : JPEG qualité 86, 1 260 px de large au plus (bannière) ou 400 px (photo), jamais agrandi, copie plate (fond
  blanc) ; id `img-` + 8 chiffres hexadécimaux, fichier `images/<id>.jpg`. Référencée par son id (`banniere.image`,
  `photo` du profil) et **embarquée en URI `data:`** dans la page : le moteur PDF n'accède toujours à aucun fichier ni réseau.
- **Cycle de vie** : `ImageStore` garde les octets en mémoire, rien n'est écrit au choix. À l'enregistrement,
  `document.save_state` écrit les images référencées et efface les `img-*.jpg` plus référencés dans **le même lot tout
  ou rien**, après les avoir copiés dans `backups/<horodatage>/images/`. Annuler (Ctrl+Z) fonctionne avant et après,
  puisque les octets restent en mémoire. Une référence vers une image introuvable fait refuser l'enregistrement.
- **Photo** : enregistrée une fois dans le profil (Mon profil > Identité), activée CV par CV (défaut : désactivée), format
  graphique seulement (`model.resolve` ne donne `photo_id` qu'à un CV graphique qui l'a demandée).

### Modèles

Sobre, Moderne (= aujourd'hui, 2 colonnes) et Professionnel, chacun en une ou deux colonnes. En une colonne, le CV est
plus haut : à la taille de texte par défaut le CV graphique d'exemple déborde. **Le texte n'est jamais réduit tout seul** :
l'écran le dit et propose de réduire la taille du texte ; l'export refuse (une page, ADR 0003) jusque-là. Il refuse de
même un en-tête dont le texte (nom, contacts, liens) serait coupé par la bande, ce que la photo rend plus probable
(`pdf_engine.MESSAGE_HEADER`).

### Polices

Sept polices de système (Chakra Petch seulement pour les titres, car la police embarquée est en gras). Le PDF contient
les polices utilisées, mais c'est **l'ordinateur qui imprime** qui les fournit : si l'une manque, une voisine la
remplace. L'écran le dit sans jargon.

### Écran

Un sélecteur de CV (dernière entrée : « Style de base », l'ancienne page de couleurs et de tailles), « Appliquer à tous
les CV… » (confirmation qui liste, CV par CV, les réglages remplacés ; annulable) et « Revenir au style par défaut ».
Les changements non enregistrés alimentent l'aperçu ; l'historique (annuler, rétablir, indicateur « non enregistré »)
couvre l'apparence de chaque CV, puisque le bloc vit dans le CV.

## Conséquences

- `model.py`, `document.py`, `engine.py` : `apparence` et `photo` ajoutés, `save_state(..., pictures=)`,
  `engine.image_bytes`. Fichiers V2 existants valides tels quels ; `tests/test_render_golden.py` inchangé.
- Nouveaux modules : `appearance_model.py`, `images.py`, `crop.py` (sans Qt) ; `image_tools.py`, `crop_dialog.py`,
  `look_panel.py` (Qt). Aucune dépendance nouvelle.
- Limites : pas de nouveau recadrage sans rechoisir le fichier ; contraste d'image sur la couleur moyenne ; rendu des
  polices selon l'ordinateur ; clés inconnues d'un bloc `apparence` (ou d'une couleur inconnue) ignorées sans message.
