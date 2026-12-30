# Chantier du 2026-12-18 : V2 étape E2, modèle de données

## Fait

- **Modèle V2** (`model.py`, sans Qt) : `profil.yaml` unique et `cvs/<id>.yaml` (un fichier par CV), `format_version: 2`,
  identifiants stables (migration déterministe `for-1`, `lan-1`... ; nouveaux `<préfixe>-<8 hex>`), validation en
  français qui nomme fichier et élément, `resolve(profil, cv, format)` qui donne aux gabarits tout ce qu'il leur faut.
  Fichier de format plus récent : refusé, rien écrit. Nouvelles listes vides (certifications, centres d'intérêt,
  compétences transversales, compléments) qui traversent le modèle sans perte. `masquer_graphique` (liens, projets).
- **Migration V1 → V2** (`migration.py`, sans Qt) : copie vérifiée par empreinte dans `backups/migration-v1-…`, conversion
  validée en mémoire, écriture en dossier de préparation, mise en place (`cvs/` puis `profil.yaml`), relecture, puis
  suppression des seuls fichiers V1 que la sauvegarde contient. Reprise après interruption, résultat déterministe,
  rapport affiché une fois dans la fenêtre.
- **Moteur et éditeur** : le moteur lit le nouveau modèle ; HTML identique octet pour octet (empreintes de
  `test_render_golden.py` inchangées). L'éditeur passe par une vue transitoire (`document.py`) qui refuse à l'ouverture
  ce qu'elle ne sait pas montrer sans perte.
- **Corrections après relecture indépendante** (chacune avec un test qui échoue sans elle, vérifié par mutation) :
  - un `profil.yaml` V2 gagne toujours : des fichiers V1 restés (fichier verrouillé, retour arrière de version) ne
    reconvertissent plus rien par-dessus des CV édités et n'écrasent plus un fichier de format plus récent ; si le V2 est
    illisible, erreur française sans rien écrire ;
  - verrou d'instance pris **avant** la migration (`__main__.py`) ; `_swap_in` vérifie la préparation avant de mettre
    quoi que ce soit de côté ; `cvs/` mis de côté est remis en place si la mise en place échoue ;
  - enregistrement de plusieurs fichiers « tout ou rien » (`model._write_all` : temporaires d'abord, remplacements en
    boucle serrée, restauration des fichiers déjà remplacés) ;
  - dossier `data/`, `versions/` ou `styles/` en jonction ou lien symbolique : refusé avant toute écriture ;
  - dates YAML non guillemetées gardées comme texte ; clés inconnues des langues conservées ; `affichage` et
    `masquer_graphique` d'origine V1 renommés `*_v1` ; remarques de migration ajoutées au message de la fenêtre ;
    `moved` du rapport juste quand deux noms donnent le même identifiant de CV ;
  - messages d'erreur YAML en français avec ligne et colonne (plus de « <byte string> ») ; fichier invalide dans `cvs/`
    nommé (« web - Copie.yaml ») ; identifiants de CV bornés à 64 caractères, sans nom réservé Windows ;
  - éditeur : un nouveau groupe ou projet ne reprend pas l'identifiant d'un élément retiré depuis le dernier
    enregistrement ; l'aperçu ignore les lignes de langue vides ou en double ; nom accessible « Lien 1 » (singulier) ;
    `theme.css` écrit par la même fonction atomique.
- **Docs** : ADR 0004 (reprise, enregistrement multi-fichiers, différences assumées), plan V2, architecture.
- **Vérifications** : 381 tests passent ; `ruff`, `ruff format`, `mypy`, `scripts/check.ps1` et `scripts/security.ps1`
  passent. Équivalence avec le moteur figé de l'étape E1 : 48 fichiers sur 48 identiques (3 dossiers V1 × 4 CV × 2
  formats × brouillon et final, dont les données réelles de l'auteur, comparées hors dépôt, rien n'en est copié).

## Pas fait

- **Registre des identifiants supprimés** : un groupe ou projet peut reprendre l'identifiant d'un élément retiré avant
  un enregistrement antérieur (identifiants choisis par l'éditeur : `#N`, slug). Les identifiants des listes sont
  aléatoires (32 bits).
- **Sauvegarde sans changement** : un enregistrement sans modification crée toujours un dossier `backups/` (la carte de
  bienvenue s'en sert pour reconnaître une première visite) ; `theme.css` peut être reformaté à l'enregistrement.
- **Refus assumés** (ADR 0004) : doublon dans une sélection V1 et un seul fichier de version invalide bloquent la
  migration ; la V1 les rendait. Un `profil.yaml` absent alors que `cvs/` existe n'est pas ressemé (message d'erreur).
- **Migration sans version V1** : donne un dossier à zéro CV que l'éditeur refuse (message), non ressemé.
- **Fichier V1 verrouillé** : s'il reste un fichier autre que `data/profil.yaml`, il n'est nettoyé qu'au lancement
  suivant si `profil.yaml` V2 se charge ; la sauvegarde le contient dans tous les cas.
- Pas d'éditeurs V2 directs (E3, E4), pas d'apparence par CV (E5).
- **Vérifié hors écran ou sur copies seulement** : fenêtre en plateforme `offscreen`, migration sur copies (jeu de
  départ, fixture, copie privée des données de l'auteur) ; jamais sur `Documents\Atelier CV`. Concurrence de deux
  lancements testée par un sous-processus qui trouve le verrou pris, pas par deux vraies fenêtres. Pas de recette sur un
  vrai bureau Windows 11 (OneDrive, antivirus, vrai fichier verrouillé).

## Ce que vous verrez au prochain lancement

- Conversion automatique du dossier de travail, une seule fois : le bandeau de la fenêtre dit « Vos données ont été mises
  à jour vers le nouveau format. Une copie de l'ancien format est dans backups\migration-v1-… » (plus les remarques
  éventuelles : note retirée, fichier non supprimé). Rien n'est jamais supprimé de `backups/`.
- Si la conversion échoue : une boîte de dialogue en français, vos fichiers V1 intacts, l'emplacement de la copie.
- Dossier ouvert deux fois : « Atelier CV est déjà ouvert sur ce dossier. »
- Éditeur transitoire jusqu'à E3 et E4 : mêmes pages qu'avant, avec en plus « Masquer dans les CV graphiques ». Une
  version précédente de l'application ne lit plus ce dossier (retour en arrière à la main via la sauvegarde).
