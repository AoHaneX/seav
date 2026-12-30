# 2026-12-29 — Restitution fidèle, remplissage et mise en page

Décisions : [ADR 0021](../decisions/0021-restitution-remplissage-et-mise-en-page.md). Rien n'est publié ni versionné
(0.2.0 locale, pas de dépôt).

## Fait

- **Restitution.** Perte réelle corrigée : le CV ATS n'imprimait le détail que de la première formation. `fidelity.py`
  compare ce qui est sélectionné et ce qui est imprimé (HTML, PDF, Word) ; `document.fill verify` l'expose. Mesuré sur
  8 CV : rien ne manque, en graphique, en ATS et en Word.
- **Remplissage** : jauge dans l'aperçu (« 1 page · 684 mots · 87 % occupés », place restante, colonnes, couleur par niveau),
  mesurée sur le vrai PDF. CV graphique multi-pages : la page coule au lieu de couper (`visuel-flux.css`).
- **Densité** (5 modes, 17 réglages, échelle −6…+6, par CV, compatible avec les modèles d'apparence) et **sauts de page**.
- **Optimiser la mise en page** (fenêtre, bouton de l'aperçu, `document.optimize`) : 5 objectifs, vraies impressions,
  jamais un mot touché, réversible, message et pistes quand rien ne tient, taille du texte annoncée quand il a dû baisser.
- **Aperçu** : zoom libre, Ctrl + molette, Ctrl +/−/0, repères (feuille, colonnes) dans l'aperçu seulement.
- **Choisir en sachant** : compteurs, filtre Tous / Sélectionnés / Non sélectionnés, « Rétablir », ligne « Pas dans ce CV ».
- **API / connecteur** : `document.fill|unused|compare|optimize`, densité et pagination dans `appearance.set` ; connecteur
  ReefKit Tools à jour (actions `fill`, `unused`, `compare`, `optimize`, 117 tests). Une panne du moteur PDF sort en `internal`.
- **TestSpace** : deux CV complets (`cv-complet-reference`, `cv-complet-technique-tout`), six CV d'origine intacts.

## Avant / après (CV du TestSpace, mesures sur de vrais PDF)

« Avant » : mise en page d'origine. « Après » : `Optimiser — espace` (jamais plus serré, remplit les pages permises).
Informations perdues avant : détails de formation non imprimés en ATS (corrigé : 0 partout).

| CV (mots PDF) | Format | Avant : pages · % occupé | Après : pages · % occupé | Échelon | Info manquante avant → après |
| --- | --- | --- | --- | --- | --- |
| Généraliste (506 / 545) | graphique / ATS | 1 · 77 % / 1 · 96 % | 1 · 91 % / 1 · 96 % | +3 / 0 | ATS : 2 → 0 |
| Backend Python (457 / 493) | graphique / ATS | 1 · 71 % / 1 · 89 % | 1 · 95 % / 1 · 97 % | +4 / +2 | ATS : 2 → 0 |
| Web (398 / 434) | graphique / ATS | 1 · 66 % / 1 · 82 % | 1 · 89 % / 1 · 94 % | +4 / +3 | ATS : 2 → 0 |
| Logiciel (456 / 491) | graphique / ATS | 1 · 72 % / 1 · 89 % | 1 · 85 % / 1 · 97 % | +3 / +2 | ATS : 2 → 0 |
| Backend EN (337 / 371) | graphique / ATS | 1 · 63 % / 1 · 82 % | 1 · 90 % / 1 · 96 % | +5 / +3 | ATS : 2 → 0 |
| TELUS · QA EN (331 / 363) | graphique / ATS | 1 · 58 % / 1 · 76 % | 1 · 88 % / 1 · 95 % | +6 / +4 | ATS : 2 → 0 |
| CV complet — Référence (796 / 850) | graphique / ATS | 2 · 18 % / 2 · 35 % | 2 · 69 % / 2 · 88 % | +6 / +6 | ATS : 3 → 0 |
| CV complet — Technique (864 / 910) | graphique / ATS | 2 · 41 % / 2 · 75 % | 2 · 77 % / 2 · 94 % | +4 / +2 | ATS : 3 → 0 |

« Une page » sur le CV de référence : tient en graphique (échelon −5, texte ramené à 6,6 pt : la limite de lisibilité de
SeaV, annoncée), refusé en ATS ; le CV « tout » ne tient sur une page dans aucun format, avec le message et les pistes.

## Pas fait / limites

- Équilibrage automatique des colonnes : non (signalé par la jauge et `document.fill`, la répartition reste un choix).
- Le texte courant du CV graphique reste à 7,0 pt nominal : l'idéal de 10 pt ne tient pas dans cette feuille.
- Panne d'export PDF de l'essai automatisé : **non reproduite avec le nouveau moteur** (16 exports sur 8 CV, graphique et
  ATS, tous réussis, y compris sans fenêtre). Cause probable, mesurée avec l'ancienne version de SeaV : elle **refusait**
  l'export graphique des deux CV complets (« une colonne est coupée en bas de la page ») ; le nouveau moteur les imprime
  sur 2 pages. Ce que SeaV pouvait corriger l'a été : une panne du moteur sort en `internal` (refaire l'appel),
  un refus du CV en `invalid_input`, avec le CV et le format en détails. Les protections de Qt WebEngine ne sont pas touchées.
- Le Word ne reprend pas `apparence` (une colonne, Arial 10 pt) : tout le contenu est là, pas la mise en forme.
- Non essayés : un vrai assistant branché au connecteur, l'écran HiDPI réel, l'installeur.

## Contre-audit (ancienne version compilée = BASE, pas de Git : comparaison en boîte noire + deux relectures indépendantes)

- Identique à avant : PDF graphiques d'une page (0 pixel de différence, mêmes pages et mots) ; PDF ATS : mêmes pages
  (1 → 1, 2 → 2), aucun mot perdu, +13 à +31 mots (détails de formation).
- Corrigé après le contre-audit : l'état « avant » de l'optimiseur était jugé contre une seule page ; `undo` ne rétablissait
  ni la limite de pages ni l'ancienne densité (maintenant une liste d'appels, testée) ; une limite de pages qui baisse ou une
  densité choisie (compact, aéré, personnalisé) ne sont remplacées qu'avec `confirm` (la fenêtre l'écrit avant « Appliquer ») ;
  « libre / lisibilité / espace » ne relèvent plus la limite de pages du CV ; conflit si la bibliothèque change pendant la
  recherche ; `niveau` NaN/∞ et sauts de page mal formés refusés en clair au lieu d'une exception ; message sans « 99 pages » ;
  PDF sans texte → pas de jauge ; Ctrl + molette latérale sans zoom ; ligne « Pas dans ce CV » lue dans le format du CV ;
  curseurs à 0 mm mal dessinés.
- Corrigé ensuite : « Tout désélectionner » sous un filtre ne décoche plus que les lignes affichées (l'élément s'en va
  seulement s'il n'en reste aucune de cochée) ; le réglage « Taille du texte courant », qui agit sur tout le CV, s'appelle
  « Taille du texte (tout le CV) ».
- Laissé tel quel : le réglage `plan` n'a pas de garde propre (aucun défaut démontré : la validation du rendu couvre les
  valeurs hostiles).
