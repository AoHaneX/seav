# Ressources embarquées dans SeaV

Toutes les ressources utilisées à l'exécution sont dans ce dossier : l'application n'ouvre aucun fichier de
l'arborescence `!BlueShrimp`. Les empreintes SHA-256 sont celles des fichiers de ce dossier (calculées le 2026-12-18 ; celles du logo et des icônes le 2026-12-28).

| Fichier | Provenance | SHA-256 | Licence |
| --- | --- | --- | --- |
| `branding/mascot.png` (512 × 512, 78 Ko) | Logo de SeaV, fourni par l'auteur le 2026-12-28 (vague et feuille de CV sur une plage, pixel art, 1254 × 1254 WebP). Fond rendu transparent (alpha < 40 mis à 0), recadrage sur la silhouette avec 3 % de marge, mise au carré, réduction Lanczos à 512 px, puis compression Shrimp'It (PNG à palette, qualité 80). | `0fb6699d0f6da747e02d853a21aea9e8a22325a4a90e634eed94927797c5b95f` | Tous droits réservés (voir `LICENSE`) |
| `branding/icon-16.png` | Même dérivation que le logo, 16 × 16 (`scripts/make_icons.py`) | `5fc999b182ae3d14273eb7a1350221e75399c8a2fadf253c216067730d706bee` | Tous droits réservés |
| `branding/icon-20.png` | Même dérivation que le logo, 20 × 20 (`scripts/make_icons.py`) | `1a4eb74758d56c2fcf94894ae4b09ce61bee762eca24dbfdf7ba48436271ce45` | Tous droits réservés |
| `branding/icon-24.png` | Même dérivation que le logo, 24 × 24 (`scripts/make_icons.py`) | `f95e331c289088ba8b173c5a7d81029b55d20283421f59ed1db8d2b05d5b4510` | Tous droits réservés |
| `branding/icon-32.png` | Même dérivation que le logo, 32 × 32 (`scripts/make_icons.py`) | `519e8332bc81f7827df2f1467baf6202245b5241f234730a9d5c85926e57a718` | Tous droits réservés |
| `branding/icon-48.png` | Même dérivation que le logo, 48 × 48 (`scripts/make_icons.py`) | `373d0a47f22475a8b7446dcaa8cc00d854257c887518a55e3b1bdcb8718518fc` | Tous droits réservés |
| `branding/icon-64.png` | Même dérivation que le logo, 64 × 64 (`scripts/make_icons.py`) | `2476cd1ecf25e6e10cecd4f335a35ddafd761018d44b6d8cb4eb8faf696a0275` | Tous droits réservés |
| `branding/icon-128.png` | Même dérivation que le logo, 128 × 128 (`scripts/make_icons.py`) | `31a1c541ad1fa51a5146498e1a7d3e205a383b4972c9697524527fe8d10b91ed` | Tous droits réservés |
| `backgrounds/ocean.webp` (1586 × 992, 44 Ko) | Plage pixel art en plein jour (rayons de soleil, mer, sable), fournie par l'auteur le 2026-12-28 et compressée avec Shrimp'It (WebP, qualité 80, sans changement de taille). Peint derrière la fenêtre en « cover » centré, sous un voile bleu nuit qui garde le texte lisible. Remplace l'ancien fond marin de la suite (1024 × 640, identique à celui de CoralPick). | `ba5a28416905eadf66954da16512107697b56381c48251732383f8758a1c0924` | Tous droits réservés |
| `icons/nav-home.png` (128 × 128) | Illustration de navigation ReefKit pour « Accueil (ancre) », copie **octet pour octet** de `Reefkit/reef-design/assets/nav-icons/nav-home.png` (même empreinte que son `README.md`) | `a96022c2b0cdc508fcf2c0737eba922e60daa528ef5cca2dc5487b64a6c6cbd8` | Tous droits réservés ; droits à confirmer par l'auteur, ne pas redistribuer hors de ReefKit |
| `icons/nav-profiles.png` (128 × 128) | Illustration de navigation ReefKit pour « Mon profil (scaphandrier) », copie **octet pour octet** de `Reefkit/reef-design/assets/nav-icons/nav-profiles.png` (même empreinte que son `README.md`) | `5ac401f2b244a6901c85e748caedc36a42ad842fa878773faae85862747bf0b7` | Tous droits réservés ; droits à confirmer par l'auteur, ne pas redistribuer hors de ReefKit |
| `icons/nav-layers.png` (128 × 128) | Illustration de navigation ReefKit pour « Apparence (calques) », copie **octet pour octet** de `Reefkit/reef-design/assets/nav-icons/nav-layers.png` (même empreinte que son `README.md`) | `315fe78b326cacad4dbba3ded43047f53ff64ae6e093907c9b99b14621abd3ec` | Tous droits réservés ; droits à confirmer par l'auteur, ne pas redistribuer hors de ReefKit |
| `icons/*.svg` (eye, download, save, plus, pencil, copy, trash, folder, tag, undo, redo, document, list, grid) | Icônes au trait dessinées pour SeaV, grille 64, trait 5, extrémités arrondies (même géométrie que SeaKey et SquidLink) ; teintées à l'affichage par `theme.line_icon()`. Mes CV, Exports et Aperçu n'ont pas d'illustration ReefKit adaptée : ils prennent `document`, `download` et `eye` en cyan. `list` et `grid` (bascule liste / grille de Mes CV) sont de la même famille. Le violet de l'étiquette « IA » (`#9C86F0`) et le cuivre de « Unique » (`#D9904F`) ne sont pas dans les jetons ReefKit : ce sont les seules couleurs ajoutées pour Mes CV. | — | Tous droits réservés |
| `icons/close.png` (256 × 256) | Croix cuivrée de la suite ReefKit, copie identique de `Reefkit/apps/CoralPick/src/coralpick/assets/icons/close.png` | `8192b10be22a5a014012bbf743457391cd6890d6229724ea36ea065df235577a` | Tous droits réservés |
| `icons/check.png` (36 × 36) | Coche des cases, copie identique de `Reefkit/reef-design/assets/check.png` | `db13cd8b1c40a7c9cfc636bc4f9e0ec428699638f6a001550d710a90e6dbfbd1` | Tous droits réservés |
| `fonts/chakra-petch-bold.ttf` | Chakra Petch Bold (Cadson Demak), copie identique de `Reefkit/apps/Shrimpit/src/shrimpit/assets/fonts/chakra-petch-bold.ttf` ; sert au titre de la fenêtre et au CV graphique (intégrée en base64 dans le HTML) | `65fbf76d95651697275e19db4d717c0e95a789ddd3476478b05292104db278a0` | SIL OFL 1.1, `licenses/chakra-petch-OFL.txt` |
| `licenses/chakra-petch-OFL.txt` | Texte de la licence OFL, copie identique de celui de CoralPick | `13831d02389d917d22fcfa6c79f98f8acbf61d230add0e73a4d4dc5f3bfb9e56` | — |

## Placeholders et ressources manquantes

- **Logo** : définitif depuis le 2026-12-28. Pour le remplacer : déposer la nouvelle image dans `branding/mascot.png`
  (fond transparent, carrée), puis lancer `python scripts/make_icons.py` (`icon-16.png` à `icon-128.png`).
- **Icône `.ico`** de l'exécutable et de l'installateur : générée au build depuis `branding/mascot.png`.
- Icônes sans équivalent ReefKit (ajout de ligne, suppression, enregistrement, aperçu, PDF, dossier) : les pictogrammes
  système de Qt ou du texte servent en attendant des icônes cuivrées dans le style de la suite.
