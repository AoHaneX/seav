# 0008 — Contrôles de qualité du CV (étape E6)

Date : 2026-12-18. Statut : adoptée. Elle **ajoute** des contrôles sans toucher au modèle de données (`format_version: 2`,
aucun champ nouveau dans les fichiers) ni au HTML : un CV s'imprime exactement comme avant. Les contrôles **disent**,
ils ne **corrigent** jamais : en particulier, aucune taille de texte n'est jamais changée automatiquement.

## Décisions

### Un constat, trois gravités, deux formats

`checks.check_cv(profil, cv, …)` (pur, sans Qt, sans réseau, sans disque) rend une liste de `Finding` :
`id`, `severity`, `format`, `title`, `explanation`, `how_to_fix`, `target`.

- **`bloquant`** : l'export de ce CV est refusé (débordement, colonne ou en-tête coupés, plus de pages que choisi ; en
  rendu final aussi : e-mail ou téléphone vide, mentions « à confirmer »). Rien d'autre ne bloque jamais.
- **`a_verifier`** : probablement une erreur (texte d'exemple resté, rubrique vide, expérience sans dates, lien mal écrit,
  mot trop long, contraste insuffisant…).
- **`conseil`** : une question de confort (accroche longue, marges étroites, page presque pleine, beaucoup de pastilles).
- **`format`** : `graphique`, `ats` ou `tous`. Un constat identique dans les deux formats est dit une fois (`tous`) ; la
  phrase est écrite sans dépendre du format pour que cette fusion marche.
- Les textes sont en français, sans identifiant brut : un élément est nommé (« le projet « Météo locale » »), la
  correction est dite avec les mots de l'écran (« Mon profil, Identité »). L'ordre est : gravité, puis format, puis ordre
  du CV. `target` (`checks.Target`) dit où mène « Aller à » : Mon profil (page, élément, champ), Mes CV (CV, partie) ou
  Apparence (CV, carte).

### Ce qui est contrôlé

| Domaine | Contrôles |
|---|---|
| Mise en page (mesurée) | plus de pages que choisi (ATS), colonne coupée en bas (graphique), en-tête coupé, texte plus large que la page, page presque pleine (≥ 97 %) |
| Informations | nom, e-mail, téléphone vides ou mal écrits ; texte d'exemple du profil de départ (coordonnées, expériences, projets, formations, liens, titre, accroche) ; rubrique affichée mais vide ; accroche vide ; aucune compétence ; ni expérience ni projet ; expérience sans poste, entreprise ou dates ; formation sans titre ; projet sans nom ou sans description ; rubriques attendues absentes du CV ATS |
| Liens (sans réseau) | `link_rules.check_link` : espaces, schéma inconnu ou dangereux (`javascript:`, `file:`…), « https// », double schéma, adresse sans point, adresse locale ou IP privée, domaine d'exemple, `http` simple, adresse très longue ; doublons ; lien sans texte ; texte égal à l'adresse |
| Lisibilité | taille du texte, accroche (trop longue, trop courte), mot de plus de 35 caractères, plus de 35 / 50 pastilles, marges étroites, photo activée sans photo, bannière image, contrastes (`appearance_model.warnings`, E5) |
| ATS | page sans image, sans colonne, sans élément masqué, avec le titre de chaque rubrique choisie (`checks.audit_ats_html`, lu sur le HTML généré) |

**Seuils de taille du texte (écart assumé avec la demande).** La demande parlait de 8,5 pt (graphique) et 9 pt (ATS).
Les feuilles livrées impriment le texte courant à environ 7 pt (graphique, taille 100 %) et 8,8 pt (ATS) : ces seuils
auraient signalé **tous** les CV d'exemple. Les seuils sont donc calés sur ce qui est réellement imprimé
(`checks.BODY_PT`, `SMALL_PT`) : conseil sous 7,0 pt (graphique) / 8,8 pt (ATS), « à vérifier » sous 6,5 / 8,0 pt. Ils ne
se déclenchent que si la personne a **baissé** la taille ; l'écran dit la taille estimée et ne la change pas.
Même logique pour les pastilles (35 puis 50, pas 20) et l'accroche (cinq lignes estimées).

### Mesures : lues dans l'impression de l'aperçu, pas dans une seconde impression

`pdf_engine.MEASURE_SCRIPT` s'exécute dans la page d'impression, dans le même état temporaire « largeur A4 » que
`OVERFLOW_SCRIPT` (qui restaure la page avant l'impression) : position de chaque rubrique et entrée (`[data-section]`,
`.entry`), colonne qui la porte, texte qui dépasse de sa colonne, parties de l'en-tête (nom, titre, contacts, liens)
coupées ou trop larges, haut et bas des deux colonnes. `checks.parse_measurement` en fait des millimètres (`Measurement`).
Le moteur émet `measured(html, Measurement)` juste avant d'imprimer ou de refuser ; `PreviewPage` la range par
(CV, format) avec le nombre de pages, **aucune impression en plus**.

- Les refus existants gardent leur message d'origine ; quand un coupable peut être nommé, il suit : `À l’origine : En bas
  de la colonne de droite, la page coupe le projet « Météo locale ». …`. Sans coupable connu (page sans `[data-section]`),
  le message est strictement le même qu'avant.
- Une mesure n'est **valable** que pour les documents qu'elle a lus : la fenêtre compare un compteur d'éditions
  (`_edit_stamp`, augmenté à chaque modification, annulation ou rétablissement) au compteur du moment de l'aperçu ; une
  mesure périmée est ignorée. La page Exports le dit quand un CV choisi n'a pas encore été mesuré (« ouvrez son aperçu »)
  au lieu de laisser croire qu'il est bon : le refus à l'export reste, lui, toujours actif.

### Vérification après l'export (`pdf_verify.py`)

Après `engine.check_pdf`, chaque PDF écrit est relu avec pypdf : texte extractible (et le nom présent), titre de chaque
rubrique choisie, **aucun texte ni adresse d'un élément masqué** dans le texte ni dans les annotations `/URI`
(`checks.hidden_items` ne garde que ce qui n'est pas imprimé ailleurs dans le format, pour qu'une pastille masquée
« Python » ne soit pas prise pour une fuite si « Python » est imprimé ailleurs), et, pour le CV ATS, **aucune image**
(XObject `/Image`, y compris dans les formulaires imbriqués). Un échec supprime le PDF temporaire et refuse tout l'export
(le mécanisme tout ou rien existant) ; un succès ajoute « Vérifié : texte extractible, 6 titres de rubrique présents,
aucun élément masqué dans le texte ni dans les liens, aucune image. » au message de fin. **Rien n'est dit d'un logiciel
de tri en particulier** ; l'écran rappelle que ces contrôles ne garantissent ni un résultat ni le comportement d'un
logiciel donné.

### Interface

`quality_panel.QualityPanel` (liste de lignes : pictogramme **et** mot de gravité, format, titre, explication,
« Comment corriger », bouton « Aller à » au nom accessible « Aller à : titre ») et `QualityBadge` (pastille « 1 bloquant ·
2 à vérifier »). Quatre pictogrammes de **formes** différentes (disque à croix, triangle, anneau, coche), jamais la
couleur seule. Trois endroits : sous l'aperçu (repliable, par format affiché), page Exports (avant d'exporter, pour les
CV et le format choisis, bloquants du rendu final compris), pastilles dans Mes CV et l'en-tête de l'éditeur de CV. L'état
vide est honnête : « Aucun problème repéré » et la liste de ce qui a été vérifié (la mise en page n'y figure que si elle
a été mesurée). Les calculs sont regroupés : 400 ms après la dernière modification, et seulement pour l'espace affiché
(environ 20 ms par CV, sans impression). Les blocages alimentent l'étape « prêt pour l'export final » de l'Accueil, après
ceux du profil. `MainWindow.jump_to(Target)` ouvre le bon espace et donne le clavier au champ, à l'élément ou au réglage.

## Conséquences et limites

- Une mesure ne vaut que pour le CV tel qu'il a été dessiné par l'aperçu ; un CV jamais ouvert dans l'aperçu n'a pas de
  contrôle de mise en page avant l'export (qui refuse de toute façon).
- Les seuils de lisibilité et de densité sont des estimations (largeur moyenne d'un caractère = la moitié de la taille).
- La syntaxe d'un lien est vérifiée ; sa **disponibilité** ne l'est pas (aucun accès réseau, par choix).
- Le contraste n'est vérifié que sur ce que l'étape E5 sait calculer (couleurs, bannière par sa couleur moyenne).
- Vérifié hors écran seulement : plateforme `offscreen`, `QWidget.grab`, événements synthétiques.
