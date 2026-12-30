# Chantier du 2026-12-18 : V2 étape E5, Apparence

## Fait

- **Apparence par CV** (`appearance_model.py`, ADR 0007) : bloc facultatif et clairsemé `apparence:` dans chaque CV
  (modèle, bannière, photo, couleurs, polices, taille du texte, marges) ; `styles/theme.css` reste la base commune. Sans
  bloc, le HTML est identique octet pour octet (empreintes de `test_render_golden.py` inchangées ; 4 CV × 2 formats
  identiques au moteur figé de l'étape E1 sur les deux jeux V1 disponibles, comparaison faite sur des copies).
- **Espace Apparence** (`look_panel.py`) : choix du CV (dernière entrée « Style de base », l'ancienne page), cartes Modèle,
  Bannière, Photo, Couleurs, Texte, Marges ; « Appliquer à tous les CV… » (confirmation qui liste ce qui est remplacé,
  annulable) ; « Revenir au style par défaut ». Les modifications non enregistrées alimentent l'aperçu ; annuler,
  rétablir et l'indicateur « non enregistré » les couvrent.
- **Bannière** : classique (l'aspect d'origine, défaut), cinq modèles marins, aucune (en-tête clair), couleur unie, image.
  Couleur du texte de l'en-tête calculée (contraste ≥ 4,5, sinon teinte corrigée ou avertissement).
- **Images** (`images.py`, `image_tools.py`, `crop.py`, `crop_dialog.py`) : PNG, JPEG, WebP reconnus par contenu, 15 Mo et
  8 000 px au plus, lien symbolique refusé, refus en français ; fenêtre de recadrage (proportion verrouillée, zoom,
  souris, clavier, aperçu) ; résultat JPEG réduit dans `images/<id>.jpg`, référencé par id, embarqué en `data:` ;
  l'original n'est jamais touché ; écriture et suppression seulement à l'enregistrement (copie dans
  `backups/<date>/images/`), annulable avant.
- **Photo facultative** : choisie dans Mon profil > Identité, activée CV par CV (défaut : non), format graphique seulement.
  **Le PDF ATS ne contient aucune image**, même avec toutes les options graphiques actives (test sur le PDF imprimé).
- **Modèles** Sobre, Moderne (= aujourd'hui), Professionnel en une ou deux colonnes ; polices (7), taille du texte (jamais
  réduite toute seule), marges (ATS par `@page`, la dernière règle du `<style>` gagne).
- **Défaut trouvé** : Skia (PDF) imprime les dégradés avec transparence trop foncés ; la décoration n'utilise que des
  bordures, fonds `rgba` et ombres (noté dans `AGENTS.md`).
- **Tests** : de 689 à 828 ; nouveaux `test_appearance_model.py` (52), `test_images.py` (23), `test_crop.py` (27),
  `test_look.py` (27), `test_appearance_pdf.py` (8, vrais PDF), plus `page_margins` et la carte photo du profil.
  `ruff`, formatage, `mypy`, pytest complet, `scripts/check.ps1`, `scripts/security.ps1` : verts.
- **PDF mesurés** (CV généraliste, octets) : défaut 105 494 ; Sobre 94 833 ; Professionnel 125 096 ; sans bannière 77 581 ;
  lagon 94 187 ; corail 110 762 ; récif 96 729 ; algues 96 086 ; sable 113 761 ; unie 87 392 ; image 108 953 ; photo
  111 932 ; ATS 87 484 ; ATS avec toutes les options 83 980. Texte extractible et liens actifs (7 en graphique, 5 en ATS).
- Captures hors écran regardées (1240 × 860 et 900 × 600) : chaque carte, chaque type de bannière, fenêtre de recadrage
  (bannière, photo), page du profil ; rendus PDF réels de chaque modèle et bannière regardés en PNG.

## Pas fait

- Recadrer de nouveau sans rechoisir le fichier (la source n'est pas gardée).
- **Une colonne** : le CV graphique d'exemple déborde à 110 % de texte (il tient à 90 %) ; l'écran le dit, l'export refuse,
  le texte n'est jamais réduit tout seul.
- Contraste d'une image jugé sur sa couleur moyenne seulement ; clés inconnues d'un bloc `apparence` ignorées sans message.
- Polices : fournies par l'ordinateur qui imprime (dit à l'écran).
- Aperçu dans le visionneur PDF de Chrome non capturé ; contrôles de qualité (E6) ; sauvegarde automatique (E7).
- **Vérifié hors écran seulement** : plateforme `offscreen`, `QWidget.grab`, souris et clavier par événements synthétiques.
  Pas de recette sur un vrai bureau Windows 11. Le test du lien symbolique est ignoré sans privilège pour en créer un
  (une variante simulée le couvre). Rien n'a touché `Documents\Atelier CV`.

## Ce que vous verrez au prochain lancement

- **Apparence** s'ouvre sur « Quel CV mettre en forme ? » ; vos CV gardent leur aspect d'avant tant que vous ne réglez rien.
- Pour chaque CV : modèle, bannière (dont « Mon image… » avec recadrage), photo, couleurs, polices, taille du texte, marges ;
  l'aperçu suit tout de suite, rien n'est écrit avant « Enregistrer ».
- Mon profil > Identité a une carte « Photo (facultative) » ; elle n'apparaît dans un CV que si vous l'activez dans Apparence.

## Après relecture

Relecture indépendante (images hostiles, YAML écrit à la main, sécurité du CSS, sûreté des données, pureté de l'ATS, PDF
réels rasterisés et regardés, captures, boîte de recadrage). Les corrections ont chacune un test qui échoue sans elles.

### Fait

- **Voile d'image de bannière faux dans le PDF** (majeur) : le voile était un `linear-gradient(rgba, rgba)`, donc le piège
  Skia que l'ADR interdit ; mesuré sur les pixels, un voile blanc sortait gris moyen (image = 0,5 × image + 64 au lieu de
  + 128), ce qui faussait le contraste calculé (texte sombre sur une image moyenne de luminance proche de 0,18 : environ
  3,9 pour 1 au lieu de plus de 4,5). Le voile est maintenant une couche plate `header::before` ; pixels revérifiés.
- **Plantage sur un YAML écrit à la main** (majeur) : `style`, `type`, `modele`, `forme` ou `marges` donnés en liste ou
  en dictionnaire levaient `TypeError` à l'ouverture ; une couleur de clé inconnue (`couleurs: {foo: …}`) passait la
  validation puis levait `KeyError` à l'impression. Les deux donnent maintenant un refus français ou sont ignorées ;
  `colonnes: true` est refusé (il passait pour 1).
- **En-tête coupé sans rien dire** (majeur) : l'en-tête graphique a une hauteur fixe ; un nom, des contacts ou des liens
  trop longs (la photo rétrécit la zone de texte) étaient coupés dans le PDF sans refus. L'export et l'aperçu refusent
  maintenant avec un message qui dit quoi faire (`MESSAGE_HEADER`). Aucun faux refus sur les quatre CV de chacun des deux
  jeux V1 convertis (visuel et ATS).
- **Boîte de recadrage trop petite** (mineur) : à sa taille minimale, l'image recouvrait la ligne du zoom (texte
  explicatif sur plus de lignes). Taille minimale portée à 860 × 600.
- **Avertissement manquant** (mineur) : un « liens et soulignements » sombre rendait le poste illisible dans l'en-tête
  classique sans rien dire ; l'écran prévient maintenant.
- Tests : 828 → 842. ADR 0007 mis à jour (voile, refus d'en-tête). `ruff`, `ruff format`, `mypy`, pytest complet,
  `scripts/check.ps1`, `scripts/security.ps1` : verts.

### Vérifié sans rien trouver

- Images : fichiers vides, tronqués, corrompus, 1 × 1, 8 001 px, bombe PNG 8 000 × 8 000, SVG, GIF, BMP, faux WebP,
  PNG 16 bits, CMYK, JPEG tourné par EXIF (appliqué), WebP animé (première image), mauvaise extension : tous refusés en
  français ou lus ; jamais de plantage. L'URI `data:` ne contient que du base64 et un type fixé par le contenu ; aucune
  couleur, police ou marge saisie n'atteint le CSS autrement que par des listes fermées ou un motif `#rrggbb` strict.
- Données : ouvrir puis enregistrer sans rien changer laisse tous les fichiers identiques ; dupliquer un CV partage
  l'image (aucune référence pendante) ; supprimer l'original puis la copie ne l'efface qu'à la fin, après copie dans
  `backups/` ; un enregistrement qui échoue (remplacement ou suppression refusés) laisse le disque intact ; annuler,
  rétablir, appliquer à tous, revenir au style par défaut et retirer la photo se comportent comme décrit.
- Octets : les deux jeux V1 convertis donnent les mêmes HTML que le moteur figé (8 rendus chacun) par `render_html`.
- ATS : avec toutes les options (bannière image, photo, modèle, couleurs hostiles), le PDF a 0 image, le même texte que
  sans réglage, 1 page ; les couleurs par CV ne s'appliquent jamais à l'ATS.
- Contraste : le texte automatique d'une couleur unie ou d'une image reste à 4,5 pour 1 au moins sur tout l'espace RVB
  (pas de 5) ; chaque modèle prédéfini aussi. Recadrage : 30 000 opérations aléatoires, y compris images de 1 px ou très
  larges, gardent le cadre dans l'image, à la bonne proportion, zoom entre 1 et 8.

### Pas fait

- Le contraste du texte sur une image reste jugé sur la couleur moyenne : une image très rayée peut rester peu lisible
  (limite déjà notée).
- Une image en lecture seule devenue inutile fait échouer l'enregistrement (message français, rien n'est modifié) tant
  qu'elle l'est : même comportement que les fichiers de CV.
- Le décompte « N réglages propres » compte les sous-réglages (une image de bannière en fait 3) : sans gravité.
- Un JPEG tronqué en plein milieu est accepté avec la partie lisible ; l'image décodée d'au plus 8 000 × 8 000 px occupe
  jusqu'à 250 Mo le temps du recadrage.
- Toujours hors écran seulement : pas de recette sur un vrai bureau Windows 11.
