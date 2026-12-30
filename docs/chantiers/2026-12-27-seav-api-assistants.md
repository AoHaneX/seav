# Chantier — SeaV et l'API locale des assistants (2026-12-27)

Décisions : [ADR 0016](../decisions/0016-seav-et-api-assistants.md). Mode d'emploi : [api-assistants.md](../api-assistants.md).

## Fait

- **Renommage Atelier CV → SeaV** (paquet, exécutable, dossier `Documents\SeaV`, `SEAV_HOME`), reprise des données par
  **copie vérifiée** de `Documents\Atelier CV` (jamais déplacé), `ATELIER_CV_HOME` toujours lue, ancien marqueur de
  traduction compris. YAML conservé. Logo provisoire (remplacé le 28/12, voir plus bas) et icônes.
- **Logo définitif** reçu et appliqué le 28/12 : `assets/branding/mascot.png` (fond transparent, 512 px, 80 Ko après Shrimp'It), `icon-16` à `icon-128` régénérées par `scripts/make_icons.py`. `scripts/make_logo.py` et `icons/settings.png` (engrenage) supprimés ; Apparence reprend la pastille de couleur des autres pages (celle d'Accueil), sans icône voxel : aucune n'existe dans l'application.
- **Interface alignée sur ReefKit** (28/12) : navigation avec les illustrations officielles `reef-design/assets/nav-icons` (Accueil = ancre, Mon profil = scaphandrier, Apparence = calques) copiées octet pour octet ; Mes CV, Exports et Aperçu en icônes SVG au trait (Qt SVG n'est plus retiré du paquet). Icônes SVG aussi sur Enregistrer, Aperçu, Ouvrir mes fichiers, Nouveau CV et les boutons de chaque CV. Test `test_icons.py` ; l'auto-test de l'exe contrôle les icônes.
- **Fenêtre classique, barre de menus** (28/12, remplace l'essai de fenêtre sans cadre fait plus tôt le même jour) : on garde la barre de titre Windows (réduire, agrandir, fermer ; le plein écran est l'agrandissement du système) et une vraie barre de menus en haut, comme Manta Layers : Fichier, Édition (annuler / rétablir), Aller à (les pages, Ctrl+1 à Ctrl+5). La barre reprend la palette de Manta et de Narwhave (fond nuit, entrée choisie cyan). Plus de boutons d'annulation dans la fenêtre : Ctrl+Z / Ctrl+Y et le menu Édition. Retirés : `TitleBar`, le redimensionnement par les bords, `minimize.png`, `maximize.svg`, `restore.svg`, `compass.svg`. Navigation : barre d'accent à gauche de la page active ; le logo est au pied de la barre latérale. Mes CV prend l'icône SVG « document » (le livre ReefKit est retiré).
- **Moteur** : audité, conservé (rendu d'or inchangé). Ajouts : `suivi.py` (à confirmer / à traduire, provenance),
  `overrides.py` (reformulation par CV, bibliothèque intacte), `itemkinds.py` (ajout, modification, déplacement, suppression
  d'éléments), `search.py` (doublons et quasi-doublons), `concurrency.py` (verrou, révision, journal).
- **API locale** `SeaV.exe --api` : ~48 opérations (état, profil, bibliothèques, éléments, import, CV, apparence, contrôles,
  PDF, sauvegardes), sans Qt sauf l'impression hors écran ; confirmation avant tout écrasement ; `dry_run` ; `base_revision`.
- **Fenêtre** : suit les écritures d'un assistant (rechargement, ou choix à l'enregistrement) ; enregistrements sous verrou ;
  écrans « Éléments à confirmer » et « Reformuler pour ce CV » pour l'usage manuel.
- **Connecteur ReefKit Tools** `seav` : 10 outils groupés, CLI, configuration, documentation (connecteurs, MCP, CLI, sécurité, launcher).
- **Tests** : `test_api.py` (enveloppe, confirmations, dossiers autorisés, conflit et verrou, scénario complet données →
  PDF personnalisé, reprise de l'ancien dossier, processus `--api`), `test_assistant_model.py`, `test_external_changes.py`,
  `test_assistant_dialogs.py` ; côté Tools `test_seav.py` (64) et `e2e/test_seav_real.py` (scénario réel par MCP et CLI).
- Contrôles : Ruff, format, mypy, Bandit propres côté SeaV ; Ruff, format et 246 tests côté Tools.
- Exécutable : `scripts\build_windows.ps1 -SkipInstaller` (201 s) réussi le 28/12 ; `SeaV.exe --self-test` passe
  (marqueur `assets/agent.json`, lecture du dossier par l'API, PDF graphique et ATS vérifiés, fenêtre construite), y compris
  depuis l'archive portable `release\SeaV-v0.2.0-win64.zip`. Rien n'est publié.
- Suite SeaV complète (11 min 50) : 1568 réussis, 6 échecs. Les 2 échecs dus au chantier (`surcharges` n'est plus une clé
  « réservée sans effet » ; le fichier de verrou `.seav-write.lock` reste dans le dossier) sont corrigés dans les tests et
  les fichiers concernés repassent (231 réussis). Un premier passage bloquait : un test écrivait un fichier puis enregistrait,
  ce qui ouvrait la boîte « Les fichiers ont changé » ; les tests répondent maintenant « Annuler » par défaut.

## Pas fait / à faire

- **Aucune release, aucun commit, aucun tag** : à valider d'abord.
- Essai avec un **assistant réel** (seulement des sessions MCP de test) ; installeur Inno Setup **non construit** ;
  `pip-audit` non lancé.
- Pas repris de la suite ReefKit : la boîte d'erreur commune (`templates/Reef-App-Template`, SeaV garde ses `QMessageBox`) et l'interrupteur « icônes classiques / ReefKit » de SeaKey (SeaV n'a plus que le rendu ReefKit).
- Interrupteur « Assistants IA » dans les réglages de SeaV ; photo et bannière image par l'API ; la fenêtre rechargée
  revient à l'Accueil.
- Les 4 échecs `test_model.py::test_the_resolved_context_prints_the_exact_html_of_the_first_version[*-visuel]`, antérieurs au
  chantier, sont corrigés (28/12) : le rendu du test ne suivait plus le moteur depuis le 19 décembre (en-tête propre sans
  apparence : `look.css`, `body_extra`, `single_column`). Seul `render_resolved` a changé, les empreintes de référence sont
  intactes. Suite complète non relancée depuis ; `test_model.py` et `test_render_golden.py` passent (119).
- Dans ReefKit Tools : les modifications déjà en cours (JellyTimer, etc.) n'ont pas été touchées ; rien n'y est commité.
