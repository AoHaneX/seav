# 0021 — Restitution fidèle, remplissage mesuré et mise en page optimisée

Date : 2026-12-29. Statut : adoptée. Format des données : **3** (inchangé, aucune migration : `apparence.densite` et
`apparence.pagination` sont facultatives et n'écrivent rien tant qu'elles valent leur défaut ; un CV d'avant se charge
sans migration). Rendu : un CV graphique d'une page s'imprime **identique** à avant (0 pixel de différence mesuré) ; les
CV ATS gagnent le détail de chaque formation et les règles de pagination (titres jamais seuls, puces non coupées), donc
leur HTML et les empreintes de `test_render_golden` ont changé exprès (mesuré contre l'ancienne version : aucun mot
perdu, +13 à +31 mots, même nombre de pages sur les 8 CV).

## Contexte

Un CV sélectionne ce qu'il imprime (ADR 0015, 0019, 0020), mais rien ne disait **ce que l'impression contenait
vraiment**, ni **quelle part de la page elle remplissait** : des CV graphiques à 58–77 % de remplissage côtoyaient des
CV ATS à 96 %, et un CV d'une page qui en demandait deux n'avait que des réglages de marges et de tailles pour s'en
sortir, à tâtons. L'audit de la restitution a aussi trouvé une vraie perte silencieuse : le CV ATS n'imprimait le détail
(`detail`) que de la **première** formation.

## Décisions

1. **Rien de sélectionné ne disparaît en silence.** `fidelity.py` (sans Qt) relève ce qu'une sélection doit imprimer
   (`expected`, depuis `resolve_composed`) et le cherche dans le texte rendu (HTML, texte du PDF, Word ; casse, espaces,
   guillemets et tirets normalisés : un PDF recoupe les lignes). `unprinted` dit ce que le **choix d'affichage** laisse
   volontairement de côté (la description d'une expérience qui s'imprime en missions) : une information, pas une perte.
   Corrigé : le détail de **chaque** formation s'imprime en ATS.
2. **Le remplissage se mesure sur le vrai PDF.** `fill.py` lit la géométrie du texte du PDF (pypdf, sans le pied de page
   du CV graphique) : pages, mots, part occupée de chaque page et de la dernière, place restante en mm, part de chaque
   colonne, niveau (`spacieux` < 70 %, `équilibre`, `juste` ≥ 97 %, `dépasse` : plus de pages que la limite) et notes
   (colonnes déséquilibrées, dernière page presque vide). Purement informatif : jamais un blocage, jamais dans un export.
3. **Un CV graphique peut couler sur plusieurs pages** (`visuel-flux.css`, si `max_pages > 1`) : la page grandit au lieu de
   couper la colonne ; une page seule s'imprime **identique** à avant (0 octet de différence mesuré).
4. **La densité est une échelle, pas dix réglages à deviner.** `density.py` : modes automatique / compact / équilibré /
   aéré / personnalisé, 17 réglages (texte, nom, poste, titres, interligne, espaces entre paragraphes, missions,
   expériences, projets, rubriques, compétences, listes, marges, colonne principale, gouttière, en-tête), un **échelon**
   de −6 à +6 qui resserre **les espaces d'abord et le texte en dernier**. Elle se **multiplie** aux réglages existants
   (`espacement`, `marges`, `tailles`) : sans densité, le CSS est identique.
5. **« Optimiser la mise en page » ne touche jamais au contenu.** `optimize.LayoutSearch` imprime pour de vrai (dichotomie
   sur les échelons, 4 à 6 impressions, 5 à 10 s), pour les objectifs une page, deux pages, libre, lisibilité, espace ;
   le plus contraignant des deux formats décide. Un échelon qui n'est pas lisible (`readable_floor`) n'est jamais essayé ;
   la dernière page doit rester sous 97 % (sinon un mot de plus ouvre une page). Quand rien ne tient : `ok` faux, un
   message et des pistes (autoriser une page de plus, l'autre format, les entrées les plus longues : **un choix
   éditorial qui reste à la personne**). L'application écrit `densite` (et `max_pages` pour une / deux pages) et rend de
   quoi revenir en arrière (`undo`, la liste des appels qui rétablissent la densité et la limite d'avant). Une densité
   choisie (compact, aéré, personnalisé) ou une limite qui baisse ne sont remplacées qu'avec `confirm` (`density.replaced`).
6. **Sauts de page** : `apparence.pagination.sauts` (une liste de rubriques), pris en compte seulement si le CV peut avoir
   plusieurs pages. Titres jamais orphelins, éléments longs scindables (`.entry.split`), lignes jamais coupées en deux.
7. **Choisir en sachant** (`coverage.py`, sans Qt) : compteurs par rubrique et par élément (« Expériences 3/3,
   Atelier Océan missions 6/8 »), liste de ce que la bibliothèque a et que le CV n'imprime pas, comparaison de deux CV. Le
   sélecteur gagne un filtre Tous / Sélectionnés / Non sélectionnés et « Rétablir » ; l'éditeur dit ce qui n'est pas dans
   le CV.
8. **API et connecteur.** `document.fill`, `document.unused`, `document.compare`, `document.optimize` (écriture, `confirm`
   avant de remplacer une densité réglée à la main, deux phases : lecture → impression sans verrou → réouverture en
   écriture avec vérification que le CV n'a pas changé), `appearance.set` (`densite`, `pagination`). Réponses courtes
   (`compact`). Une défaillance du **moteur** PDF sort en `internal` (le CV n'y est pour rien, on peut refaire l'appel) ; un
   refus du **CV** reste `invalid_input`.
9. **Aperçu.** Zoom libre (Ctrl + molette, Ctrl +/−/0, « 130 % » ajouté à la liste), repères facultatifs (la feuille et les
   colonnes en pointillés, **dans l'aperçu seulement** : `render_html(guides=True)`, jamais appelé par un export),
   jauge de remplissage et bouton « Optimiser… » dans la barre.

## Limites assumées

- Le texte courant du CV graphique est à 7,0 pt nominal (7,35 pt rendus) ; l'idéal de 10 pt ne tient pas dans une feuille
  qui porte deux colonnes et un pied de page. L'échelon le plus serré ramène le texte à 6,6 pt (limite de lisibilité de
  `checks`) et le dit.
- L'équilibrage automatique des colonnes n'existe pas : le déséquilibre est signalé (jauge, `document.fill`) et la
  répartition reste un choix (`disposition`).
- Le Word ne reprend pas `apparence` (une colonne, Arial 10 pt) ; il reprend en revanche **tout** le contenu choisi
  (vérifié par `fidelity`).

## Suite

L’échelle par défaut de l’optimisation, le diagnostic local, `document.improve` et la fenêtre « Optimiser mon CV » sont repris par l’[ADR 0025](0025-echelle-typographique-diagnostic-et-autonomie-des-assistants.md).
