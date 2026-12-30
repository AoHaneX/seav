# Chantier du 2026-12-18 : V2 étape E3, navigation et Mon profil

## Fait

- **Cinq espaces** dans la barre latérale : Accueil, Mon profil, Mes CV, Apparence, Exports (Ctrl+1 à Ctrl+5), l'Aperçu
  dessous (Ctrl+P, F5 gardés). Ouverture sur l'Accueil.
- **Accueil** : salutation, anneau de progression, sept étapes cliquables (coordonnées, accroche, parcours, formations,
  compétences, langues, prêt pour l'export final) qui ouvrent la bonne page de Mon profil, la bonne page de CV ou
  Exports ; les textes d'exemple de départ ne comptent pas comme remplis (`progress.py`, sans Qt) ; mascotte laissée
  telle quelle, pas de tutoriel (E8).
- **Mon profil** (`profile_editors.py`, `profile_widgets.py`) : douze pages sur le profil V2 directement, sans
  identifiant visible ni saisi. Compétences en pastilles (Entrée ou virgules pour ajouter, clic ou Suppr pour retirer,
  flèches entre pastilles, recherche sur toutes les catégories, catégories renommables, déplaçables, retirables),
  langues avec niveaux suggérés et texte libre, liens avec « Afficher dans le CV graphique / ATS », expériences
  multiples avec missions (ajout, retrait, ordre), projets, certifications, centres d'intérêt, compétences
  transversales, compléments, recommandations / méthode / « à confirmer » (rien n'est perdu).
- **Mes CV** : les pages existantes, par bouton de CV. **Apparence** : inchangée. **Exports** : choix des CV, format,
  brouillon ou final, « Créer les PDF » (mêmes contrôles et messages), liste des PDF et « Ouvrir le dossier ».
- **Modèle** (ADR 0005) : pastilles `{id, texte}`, quatre rubriques de CV (certifications, centres d'intérêt,
  compétences transversales, compléments) avec leurs gabarits et styles joints seulement quand elles sont utilisées,
  `model.propagate` après chaque modification du profil. Empreintes de `test_render_golden.py` inchangées.
- **Intégration** : fenêtre sur le vrai `ProfileEditor` (plus de fabrique ni de faux éditeur dans les tests, plus de
  formulaires génériques côté profil) ; code mort retiré (`next_competence_identifier`, `forms.refresh_choices`,
  `VisibilityList.set_texts`) ; ordre de tabulation des actions aligné sur l'écran (Aperçu puis Enregistrer) ;
  en-tête compact pour Mon profil (plus de place sur 900 × 600), anneau de progression moins serré, textes longs d'un
  champ affichés depuis leur début, message de bienvenue raccourci.
- **Tests** : `tests/editor_helpers.py` ; `test_story.py` (session complète : progression, remplissage, CV, enregistrement,
  réouverture à identifiants stables, export réel des deux formats, rendu final bloqué puis permis) ; `test_shell.py`
  (aller à chaque section, ordre de tabulation, pas de `changed` tardif après annuler) ; les anciens tests de fenêtre
  passent par le vrai éditeur sans assertion affaiblie (un seul changement de cible : Tab quitte l'aperçu vers « Aperçu »
  et non plus « Enregistrer », pour suivre l'ordre à l'écran).
- **Corrections après relecture indépendante** (trois relectures : accessibilité et ergonomie, intégrité des données,
  hygiène et tests ; chaque correction a un test qui échoue sans elle, vérifié par mutation ; détail dans l'ADR 0005) :
  - **Accueil trompeur** : renommer une catégorie, ne supprimer que l'espagnol ou ne vider que la liste « à confirmer »
    faisait passer des étapes à « fait » ; l'Accueil ne montre plus « 100 % » tant que du texte d'exemple (ville,
    adresses, expériences, formations, projets, liens, recommandations, méthode) reste dans le profil, et l'étape
    « Prêt pour l'export final » mène à la page concernée (`progress.example_leftovers`) ;
  - **Liens dangereux** : `javascript:`, `data:`, `file:` etc. dans un lien, un projet ou le champ GitHub finissaient en
    action `/URI` du PDF ; refusés à l'enregistrement et dans l'éditeur, jamais imprimés (`model.address_problem`) ;
  - **CV graphique coupé en silence** : une colonne qui dépasse la page est maintenant refusée à l'export et signalée
    dans l'aperçu, avec ce qu'il faut faire ;
  - **Petite fenêtre** : le premier caractère tapé à 900 × 600 écrasait la ligne d'état (1 px) et gonflait la barre du
    bas ; barre en deux rangées sous 1180 px, indicateur raccourci ;
  - **Enregistrement** : `theme.css` dans le même lot tout ou rien que le profil ; erreur de disque en français ; plus de
    dossier de sauvegarde vide après un échec ;
  - **Éditeur de langues** : « aucune langue », langue sans niveau, « Anglais » et « English » ramènent sur la page et
    marquent la ligne (avant : fenêtre d'erreur générale, rien de sélectionné) ; aperçu qui ne casse plus avec une
    langue en double (il montrait un nom de fichier et un identifiant) ;
  - **Clavier** : focus visible sur « + Ajouter… », Entrée presse un bouton, Tab entre dans la section affichée, ordre de
    tabulation de l'Accueil refait ; Ctrl+1 à Ctrl+5 et Ctrl+P testés avec de vraies touches ;
  - **Autres** : missions masquées gardées en passant par « Description libre » ; `&` d'une pastille ou d'un nom de CV
    sans raccourci clavier ; textes saisis jamais lus comme du HTML ; titres et pastilles longs coupés par « … » ;
    pastilles nettoyées des espaces ; suppression d'une pastille dite dans la barre d'état ; boutons « Afficher dans mes
    CV… » sur les quatre pages de rubriques nouvelles ; liste « À confirmer » en tête de sa page ; Apparence sans noms de
    variables CSS ; message du rendu final qui nomme les vraies pages ; code mort retiré (`Card.add_remove_button`) ;
    test de pureté des modules sans Qt.
- **Vérifications** : `scripts/check.ps1` (589 tests, PDF réels compris), `scripts/security.ps1` ; rendu identique octet
  pour octet à l'oracle figé de l'étape E1 sur les trois jeux V1 (4 CV × 2 formats) ; parcours complet de la fenêtre
  réelle hors écran sur une copie du dossier d'un nouvel utilisateur et sur des copies migrées de dossiers V1 ; ouvrir
  puis enregistrer sans rien modifier laisse tous les fichiers identiques octet pour octet, sauf quand le dossier
  contenait des lignes vides (formation ou projets vides d'un jeu réel : retirés, HTML identique aux espaces près).

## Pas fait

- Créer, renommer, dupliquer, supprimer un CV ; sélections par CV des formations, langues, expériences (E4).
- Apparence par CV, bannière, photo (E5) ; contrôles de qualité, dont le débordement de la colonne de droite (E6) ;
  sauvegarde automatique, import / export (E7) ; tutoriel mascotte (E8) ; distribution (E9).
- Règle d'adresse http(s) stricte seulement sur les certifications ; liens, projets et `github` refusent seulement un
  schéma non web et acceptent encore une adresse sans schéma (ADR 0005) ; `github` reste un champ à part.
- Le texte d'exemple resté dans le profil n'est signalé que sur l'Accueil : l'export final du moteur ne le bloque pas
  (un mot comme « exemple » peut être légitime dans un vrai CV).
- Le CV graphique coupé est refusé sans dire quel élément est coupé (E6).
- Cartes repliables (12 expériences = beaucoup de défilement et de tabulations), pastilles qu'on peut renommer,
  collage de 1000 pastilles d'un coup (lent), annuler sur un très gros profil (environ 1 s) : non faits.
- Un texte collé de 100 caractères sans espace dans un message d'aide (« « xxxx… » est déjà dans… ») peut encore
  élargir ce message.
- À 900 × 600 l'aperçu ne montre qu'environ 275 px de hauteur de page (deux barres d'outils et la barre du bas).
- Notice de migration longue : jusqu'à six lignes dans la barre d'état à 900 × 600.
- **Vérifié hors écran seulement** : fenêtre en plateforme `offscreen`, captures par `QWidget.grab` (les visionneuses PDF
  de l'aperçu n'y apparaissent pas), focus et tabulation mesurés par code. Rien sur `Documents\Atelier CV`. Recette sur
  un vrai bureau Windows 11 à faire.

## Ce que vous verrez au prochain lancement

- L'application s'ouvre sur l'Accueil (« Bonjour <prénom> ! » si votre profil n'a plus le nom de l'exemple).
- Vos données sont dans les mêmes fichiers ; la première conversion V1 → V2 se fait comme prévu en E2. Au premier
  enregistrement, les lignes totalement vides de votre profil (s'il y en a) disparaissent.
- Nouvelles rubriques de CV (Certifications, Centres d'intérêt, Compétences transversales, Informations complémentaires) :
  invisibles dans vos CV tant que vous ne les affichez pas (œil des listes « Rubriques du format… » dans Mes CV) ; le
  bouton « Afficher dans mes CV… » de chaque page vous y emmène.
- Un lien dont l'adresse commence par autre chose que http(s) (par exemple `file:` ou `javascript:`) est refusé à
  l'enregistrement, avec la page et le champ à corriger.
- L'Accueil reste sous 100 % tant qu'il reste du texte d'exemple (ville, entreprise, projet…) ; il dit combien et où.
- Un CV graphique trop chargé n'est plus exporté en perdant des éléments : un message dit quoi faire.
