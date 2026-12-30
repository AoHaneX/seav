# 0019 — Sélection modulaire, apparence personnalisable, PDF et Word

Date : 2026-12-28. Statut : adoptée. Format des données : **3** (inchangé : toute clé nouvelle de `apparence:` est
facultative, absente = comme avant).

## Contexte

SeaV sait composer un CV à partir d'une bibliothèque (ADR 0015) et le mettre en forme (ADR 0007), mais trois choses
manquaient : voir et régler vite ce qu'un CV retient (compteurs, tout / rien, recherche), changer sérieusement la mise en
page du CV graphique sans en faire un éditeur graphique, et savoir ce que les PDF donnent à un autre outil. Un assistant
devait aussi pouvoir fabriquer un CV de candidature sans toucher au profil.

## Décisions

### Sélection (rien de neuf dans le modèle, tout dans l'usage)

1. **Une seule logique pour toutes les rubriques** : un élément est montré, masqué ou déplacé *par CV* (et, si la
   rubrique le demande, *par format*). Déjà vrai pour les expériences et missions, compétences et pastilles, projets,
   formations, langues, certifications, centres d'intérêt, compétences transversales et informations complémentaires
   (`SelectionList`). Ajouts de cette décision : un en-tête **compteur « N/M affichés »**, **Tout afficher / Tout masquer**
   (un seul pas d'historique) et une **recherche** (à partir de 7 éléments) ; pendant une recherche on ne déplace pas.
2. **Un nouvel élément du profil n'apparaît jamais tout seul dans un CV existant** (ADR 0015, `propagate`). Les pastilles
   d'une catégorie sont désormais **toujours écrites en liste explicite** dès qu'on en masque ou rétablit une.
3. **Les originaux ne sont jamais supprimés par un masquage** ; les reformulations par CV (`surcharges`) restent propres
   au CV.
4. **Une compétence appartient à une seule catégorie.** Une appartenance multiple demanderait un registre de compétences
   partagé, une migration et une API plus lourde, pour peu de gain. À la place : les **doublons entre catégories sont
   signalés** (note sous la liste, jamais bloquante), une pastille peut être **renommée** (F2 / clic droit) et **déplacée**
   vers une autre catégorie **en gardant son identifiant** ; les CV qui l'avaient choisie la suivent
   (`cv_manager.chip_moved`), ceux qui l'avaient masquée la laissent masquée.
5. **Liens par CV** (ajoutés après coup) : un CV choisit les liens du haut de page par une clé `liens` (liste d'identifiants,
   aussi par format : `formats.<format>.liens`). **Sans clé, tous les liens s'affichent, les nouveaux compris** : un
   nouveau CV et « Tout afficher » n'écrivent rien, et `propagate` ne retient pas un nouveau lien (les coordonnées ne
   restent pas cachées par surprise). Le masquage du profil (`masquer_ats`, `masquer_graphique`) l'emporte toujours. Les
   liens vivent dans `profil.yaml`, commun à toutes les langues : **un identifiant disparu est ignoré, sans erreur**
   (les identifiants sont aléatoires, jamais réutilisés), au lieu d'obliger à corriger les CV des autres langues. Ce
   n'est pas une rubrique : `liens` est dans `FORMAT_SELECTIONS` et `SECTION_SELECTIONS` mais pas dans
   `OPTIONAL_REFERENCES`, ni dans `choices()` (qui nourrit l'assistant du CV vide : « tous les liens » ne rend pas un CV
   non vide).

### Apparence

6. **Un tableau, `appearance_model.CHOICES`**, décrit chaque réglage « un choix parmi quelques mots » (étiquette, valeurs,
   défaut, CV graphique seulement ou non) ; le panneau, la validation, les options de l'API et les contrôles en sont tous
   tirés. Nouvelles parties : `espacement` (interligne, rubriques, éléments), `tailles` (nom, poste, titres de rubriques),
   `decor` (trait sous les titres, puces, **compétences en texte / pastilles / liste**, fond et bordure de la colonne
   latérale), `disposition` (largeur et côté de la colonne latérale, **rubriques de la colonne latérale**), `entete`
   (hauteur, alignement) et, dans `photo`, `taille` et `position`.
7. **Un réglage au défaut n'écrit rien** (ni dans le fichier, ni dans le CSS, ni dans le HTML) : un CV que personne n'a
   touché s'imprime octet pour octet comme avant (les empreintes de `test_render_golden.py` n'ont pas changé).
8. **Les tailles suivent la taille du texte** : le CSS généré n'écrit que des `em`, des `mm` ou `zoom` (jamais de `pt`,
   que `engine.scale_font_sizes` ne met à l'échelle que dans les feuilles de base). La hauteur de l'en-tête est
   relative au type de bannière (44 mm sans bannière, 50 mm sinon, −6 / +8 mm) ; un avertissement signale une photo trop
   grande pour l'en-tête.
9. **Le CV ATS reste sobre** : il ne suit que l'espacement (interligne, espaces), la police, la taille du texte et les
   marges. Tout le reste est ignoré à l'impression ATS.
10. **Modèles d'apparence** : quatre modèles fournis (`LOOKS` : Aéré, Compact, En-tête centré, Colonne à gauche) et les
    modèles **personnels** de l'utilisateur (« Enregistrer l'apparence de ce CV comme modèle »), gardés dans
    `reglages.json` du dossier de travail (comme les préférences d'affichage : hors paquet de données et hors
    sauvegardes, 30 au plus, sans l'image de bannière). **Appliquer un modèle remplace les parties qu'il règle**, le
    reste (couleurs, photo…) ne bouge pas ; l'action est annulable (Ctrl+Z) dans la fenêtre.
11. **Gabarit** : `base.html` reçoit `aside_sections` (rubriques de la colonne latérale) et `skills_style` ; absents, il
    écrit exactement ce qu'il écrivait.

### PDF modifiables, honnêtement

12. Constat sur les PDF réels (Qt WebEngine, Chromium 140) : **texte réel** (jamais une image), polices **incorporées en
    sous-ensemble** avec table `ToUnicode`, **liens** conservés, **aucun chiffrement**, ordre de lecture correct en ATS,
    aucune image en ATS. Ajouté : `/Lang` (langue du document), `/Author`, `/Subject` (avec `/Title`) par
    `engine.set_pdf_title`.
13. **Ce que nous ne promettons pas.** Chromium écrit le texte **caractère par caractère** (un `Td`+`Tj` par glyphe) et
    n'écrit **pas de PDF balisé** (`/StructTreeRoot`) ; les polices sont des **sous-ensembles** : un éditeur PDF peut
    corriger une lettre déjà présente, mais pas ajouter un caractère absent du CV, et il ne reconstruit pas toujours des
    paragraphes. Un texte extractible n'est pas un PDF éditable partout. Pour modifier un CV, le plus fiable reste de
    **modifier dans SeaV puis réexporter** ; pour un fichier à retoucher ailleurs : le Word ci-dessous.

### Word (.docx)

14. **`docx_export.py`** (sans Qt, sans bibliothèque : `zipfile` + XML) écrit le **contenu ATS** du CV (mêmes rubriques,
    ordre, titres, missions et reformulations) en **une colonne**, avec les **styles de Word** (Titre, Titre 1, Titre 2,
    Liste à puces, Lien hypertexte), des liens réels, sans photo ni décor. Il ne remplace pas le PDF et ne reproduit pas
    le CV graphique. Contrôlé par XML et converti par LibreOffice ; **pas essayé dans Word**.
15. **API et MCP** : `export.docx`, `appearance.templates|apply_template|save_template|delete_template`, `appearance.set`
    accepte les nouvelles parties, `document.select` nomme les listes propres qu'un `layout=both` écrase
    (`dropped_own`), `appearance.copy` accepte `cv` comme source. ReefKit Tools : `seav_export docx`, `seav_appearance
    templates|apply_template|save_template|delete_template`.

## Conséquences

- Le fichier d'un CV peut contenir cinq nouvelles parties d'`apparence` ; un SeaV plus ancien les signalerait comme clés
  inconnues (elles sont conservées, jamais perdues).
- Une apparence très aérée peut faire déborder un CV plein : l'impression est alors refusée avec l'explication habituelle
  (colonne coupée), jamais en silence.
- Non fait : disposition libre (glisser les rubriques entre colonnes à la souris), modèles personnels dans les sauvegardes,
  ordre des éléments masqués conservé, Word à deux colonnes ou avec photo.

*Suite (2026-12-30) : les modèles d'apparence deviennent une bibliothèque de thèmes complète, voir l'[ADR 0024](0024-bibliotheque-de-themes.md).*
