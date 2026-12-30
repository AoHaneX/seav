# Chantier du 2026-12-18 : V2 étape E6, Contrôles de qualité du CV

## Fait

- **Constats** (`checks.py`, pur, ADR 0008) : pour chaque CV et chaque format, une liste de constats `bloquant` /
  `à vérifier` / `conseil`, en français, avec explication, correction et « où aller ». Aucun ne change un document ni
  une taille de texte ; seuls les `bloquant` (débordement, colonne ou en-tête coupés, trop de pages ; en rendu final,
  e-mail, téléphone et « à confirmer ») empêchent un export.
- **Mise en page mesurée sans impression en plus** : `MEASURE_SCRIPT` lit, dans l'impression de l'aperçu, la position de
  chaque rubrique et entrée, la colonne, l'en-tête et les deux colonnes. Les refus existants gardent leur texte et
  ajoutent « À l'origine : … » quand un coupable peut être nommé (« En bas de la colonne de droite, la page coupe le
  projet « Météo locale » », « La rubrique « Projets » continue sur la page 2. »). Testé sur de vraies impressions.
- **Informations incomplètes** : e-mail, téléphone, nom vides ou mal écrits ; texte d'exemple resté (coordonnées,
  expériences, projets, formations, liens, titre, accroche, y compris un élément identique à celui du profil de
  départ) ; rubrique vide ; accroche vide ; aucune compétence ; ni expérience ni projet ; expérience sans poste,
  entreprise ou dates ; formation sans titre ; projet sans nom ou sans description ; rubriques attendues absentes du
  CV ATS.
- **Liens sans réseau** (`link_rules.py`) : table de 70 liens (94 tests), e-mail et téléphone ; chaque refus dit le
  problème, la correction et, quand c'est sûr, l'adresse corrigée ; doublons, lien sans texte, texte égal à l'adresse.
- **Lisibilité** : taille du texte estimée (seuils calés sur ce que les feuilles impriment), accroche trop longue ou trop
  courte, mot de plus de 35 caractères, plus de 35 puis 50 pastilles, marges étroites, photo activée sans photo,
  bannière image, contrastes de l'étape E5, page presque pleine.
- **ATS** : le HTML généré est audité (aucune image ni colonne, aucun élément masqué, le titre de chaque rubrique) ;
  **chaque PDF exporté est relu** (`pdf_verify.py`) : texte extractible, titres, éléments masqués absents du texte et des
  liens `/URI`, aucune image en ATS (y compris dans un formulaire imbriqué). Échec : PDF supprimé, export refusé (tout ou
  rien existant) ; succès : « Vérifié : … » dans le message de fin. Aucune phrase ne prétend qu'un logiciel de tri
  précis lira le CV.
- **Interface** (`quality_panel.py`) : panneau « Contrôles » sous l'aperçu (repliable, selon le format affiché), dans
  Exports avant d'exporter (CV et format choisis, bloquants du rendu final compris), pastilles dans Mes CV et dans
  l'en-tête de l'éditeur ; pictogramme **et** mot de gravité (quatre formes), « Aller à » au clavier avec nom
  accessible, état vide honnête (« Aucun problème repéré » et ce qui a été vérifié), recalcul 400 ms après la dernière
  modification, seulement pour l'espace affiché. `MainWindow.jump_to` ouvre la page du profil, l'élément de la
  liste, le champ du CV ou la carte d'apparence. Les blocages alimentent l'étape « prêt pour l'export final » de l'Accueil.
- **Défaut trouvé en route** : un bouton rendu visible avant d'avoir un parent s'ouvrait un instant en fenêtre et
  désactivait la fenêtre principale (deux tests de clavier échouaient) ; corrigé, avec un test qui échoue sans la
  correction. Un panneau défilant rempli de nouveau écrasait ses lignes à quelques pixels (vu sur capture à 900 × 600) :
  hauteur recalculée, test ajouté.
- **Tests** : de 842 à 1 048 ; nouveaux `test_link_rules.py` (94), `test_checks.py` (65), `test_checks_pdf.py` (8,
  vraies impressions), `test_pdf_verify.py` (12, dont export réel, fuite d'un élément masqué et PDF modifié avec une
  image), `test_quality_panel.py` (27 : panneau 0 / 3 / 15 constats, noms accessibles, touches, aucune fenêtre parasite,
  badges, aperçu réel qui nomme le coupable, « Aller à », Accueil). `ruff`, `ruff format`, `mypy`, pytest complet,
  `scripts/check.ps1`, `scripts/security.ps1` : verts. Empreintes de `test_render_golden.py` inchangées ; le HTML des CV
  existants n'a pas changé (les mesures ne font que lire la page d'impression).
- Captures hors écran regardées (1240 × 860 et 900 × 600, 0, 3 et 15 constats) : Exports, aperçu, Mes CV, éditeur.
  Coût mesuré : environ 20 ms par CV pour les constats, 26 ms de plus pour auditer le HTML ATS.

## Pas fait

- Disponibilité d'un lien (aucun accès réseau, par choix) ; contrôles de mise en page d'un CV jamais ouvert dans
  l'aperçu (Exports le dit ; le refus à l'export reste actif) ; aucune correction automatique.
- **Écarts avec la demande** : seuils de taille du texte à 7,0 / 6,5 pt (graphique) et 8,8 / 8,0 pt (ATS), non 8,5 / 9 pt,
  qui auraient signalé tous les CV d'exemple ; pastilles à 35 / 50 plutôt que 20 ; `tests/test_editor.py::run_export` simule
  désormais la relecture du PDF (son moteur d'impression factice écrit un faux PDF illisible), la vraie relecture est
  testée à part (`test_pdf_verify.py`).
  `tests/test_cv_editor.py::test_refreshing_after_a_profile_edit_keeps_the_scroll_and_the_focused_control` attendait 50 ms
  fixes que la mise en page se stabilise : elle échouait quand l'ordinateur était très chargé ; elle attend maintenant que la
  hauteur cesse de changer (mêmes vérifications).
- Le contraste d'une image reste jugé sur sa couleur moyenne (limite de l'étape E5) ; les estimations de lignes et de
  densité sont approximatives.
- **Vérifié hors écran seulement** : plateforme `offscreen`, `QWidget.grab`, événements synthétiques ; pas de recette sur
  un vrai bureau Windows 11 ni avec un lecteur d'écran. Rien n'a touché `Documents\Atelier CV`.

## Ce que vous verrez au prochain lancement

- Mes CV : une pastille par CV (« 1 à vérifier · 2 conseils ») ; l'éditeur d'un CV a la sienne.
- Aperçu : sous l'image, une barre « Contrôles : … » qui s'ouvre sur la liste ; Exports : une carte « Contrôles avant
  l'export » pour les CV et le format cochés.
- Avec le CV d'exemple, attendez des « à vérifier » : il reste du texte d'exemple (ville, liens, expériences).
- Après un export : « Vérifié : texte extractible, 6 titres de rubrique présents, aucun élément masqué dans le texte ni
  dans les liens, aucune image. »
