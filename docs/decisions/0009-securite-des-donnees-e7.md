# 0009 — Sécurité des données : brouillon, export / import, restauration, démonstration (étape E7)

Date : 2026-12-18. Statut : adoptée. Elle **ajoute** des garde-fous sans toucher au modèle de données (`format_version: 2`,
aucun champ nouveau dans `profil.yaml` ni dans `cvs/`) ni au HTML. Principe commun : **rien n'écrase les fichiers de
l'utilisateur sans copie préalable vérifiée, et un PDF existant n'est jamais écrasé.**

## Décisions

### Brouillon (sauvegarde automatique)

- Ce n'est **pas** un enregistrement silencieux : `recovery.py` écrit l'état en mémoire dans `recovery/draft/` (même
  disposition qu'un dossier de travail : `profil.yaml`, `cvs/`, `images/`, `styles/theme.css`, plus `meta.json` avec l'heure
  et l'état de l'apparence). `profil.yaml` et `cvs/` ne sont jamais touchés.
- Écriture atomique : le nouveau dossier est construit à côté, puis échangé (`draft.new` → `draft`, l'ancien devient
  `draft.old` puis disparaît). Une coupure entre les deux renommages laisse `draft.old`, que la lecture connaît aussi.
- Quand : toutes les 30 s tant que des modifications existent (intervalle fixe) et 8 s après la dernière modification ; pas
  pendant un export ; pas si rien n'a changé depuis le dernier brouillon ; pas si l'état n'est pas encore un modèle valide
  (le brouillon précédent reste). Réglage « Sauvegarde automatique » (menu Fichier, actif par défaut) gardé dans
  `reglages.json` ; un réglage illisible ne désactive jamais le filet. Texte d'état : « Brouillon enregistré à HH:MM ».
- Effacé par un enregistrement normal, par la fermeture (enregistrée ou ignorée à dessein) et par « Supprimer le
  brouillon ». Au lancement suivant un arrêt brutal : « Récupérer mon travail non enregistré » (date et heure du brouillon ;
  Échap = récupérer, jamais supprimer). Récupérer remet l'état dans l'éditeur, **non enregistré** (à vérifier, puis
  Enregistrer) ; l'historique (annuler) n'est pas modifié, il gagne une étape. Un brouillon abîmé n'est pas supprimé : il est
  déplacé dans `recovery/abime-<horodatage>/`.

### Export complet

`Fichier > Exporter toutes mes données…` : un seul `.zip` dans `exports-donnees/` du dossier de travail (en démonstration,
celui de la démonstration) avec `profil.yaml`, `cvs/`, `images/`, `styles/theme.css` et `manifest.json`
(`format_version` du paquet = 1, version de l'application, date, SHA-256 de chaque fichier). Jamais `output/` ni
`backups/`. Écrit dans un fichier temporaire puis renommé (le renommage refuse de remplacer un fichier sous Windows) :
jamais par-dessus un fichier, le nom libre suivant est pris. Si des modifications ne sont pas enregistrées, la fenêtre
demande d'abord (enregistrer / ignorer / annuler).

### Import

`data_package.inspect_package` traite l'archive comme hostile et ne modifie rien : taille de l'archive (250 Mo), nombre
d'entrées (1 000), taille déclarée de chaque fichier (2 Mo YAML, 1 Mo CSS, 5 Mo image) **et** relue avec plafond, total
dépaqueté (200 Mo) ; noms absolus, lettre de lecteur, `..`, parties vides, caractères de contrôle ; liens symboliques ;
doublons ; archive chiffrée ; seuls les noms attendus (`profil.yaml`, `cvs/<id>.yaml`, `images/img-xxxxxxxx.jpg`,
`styles/theme.css`) ; manifeste obligatoire, `format_version` ≤ 1 (un format plus récent est refusé avec un message
« mettez à jour »), contenu exactement égal à la liste du manifeste, empreintes vérifiées, images reconnues par leur
contenu, puis `model.load_model` sur le dossier de préparation (validation complète) et présence de chaque image
utilisée. Tout est dépaqueté dans un dossier de préparation `.import-…` du dossier de travail (même volume : renommage
atomique), supprimé en cas de refus. Un ancien dossier V1 compressé n'est **pas** converti à l'import (refus clair : pas de
`manifest.json`) ; la migration V1 reste celle du lancement.

Après le résumé (CV, nombre d'images, version, date) et une confirmation, `replace_workspace` : (1) copie complète de
l'état actuel dans `backups/import-<horodatage>/`, relue octet par octet ; (2) pour chacune des quatre entrées, l'ancienne
est déplacée vers `.remplace-…` puis la nouvelle mise en place ; (3) une erreur à n'importe quelle étape remet tout en place
(retour arrière) ; (4) les dossiers temporaires partent. **Pas d'« Annuler » pour un import** : la copie est le filet, et
le message dit où elle est. La fenêtre se ferme et `__main__` en ouvre une neuve sur les nouveaux fichiers (rien n'est
rafistolé en place).

### Restauration depuis `backups/`

`Fichier > Restaurer une sauvegarde…` liste les dossiers de `backups/` (date, type : enregistrement, migration, import, CV
supprimé, images, avant restauration, autre), l'espace occupé, et montre pour la sélection les CV et le nombre d'images.
Un dossier bizarre ou partiel (vide, sans profil, ancien format V1, fichier isolé) est listé et expliqué, jamais une
erreur. Restaurer : préparation = fichiers actuels, puis profil et CV **de la sauvegarde** par-dessus (images : celles
d'aujourd'hui plus celles de la sauvegarde, jamais retirées) ; le résultat est validé ; puis le même `replace_workspace`
(copie de l'état actuel dans `backups/avant-restauration-<horodatage>/`, remplacement tout ou rien). Aucune sauvegarde n'est
supprimée par une restauration. « Ouvrir le dossier » ; « Supprimer les anciennes… » est manuel, demande un nombre de
jours, **liste** ce qui partira, demande confirmation, et ne supprime jamais une sauvegarde de migration V1.
Le type « CV supprimé » est une déduction (la sauvegarde contient un CV absent aujourd'hui).

### Mode démonstration

`Fichier > Mode démonstration` ferme la fenêtre (après la question habituelle sur les modifications) et `__main__` en
ouvre une sur un dossier jetable : `%LOCALAPPDATA%\Atelier CV\demo` (à côté de `ATELIER_CV_HOME` quand elle est définie),
vidé et regarni avec le profil fictif « Prénom NOM » **à chaque entrée**. Il n'est vidé que s'il porte le fichier
`.atelier-cv-demo`, et refusé s'il chevauche le dossier réel. Bandeau « Mode démonstration : vos données ne sont pas
touchées » et bouton « Quitter la démonstration ». Tout ce que la fenêtre écrit (enregistrement, brouillon, export,
sauvegardes) passe par `engine.ROOT`, donc reste dans le dossier de démonstration. Le verrou d'instance unique du
dossier réel reste tenu pendant toute la démonstration et `engine.set_root` rebranche le moteur à l'aller et au retour.

## Conséquences et limites

- Le brouillon n'est lu qu'au lancement ; deux fenêtres ne partagent jamais un dossier (verrou de l'étape E2).
- Les images ajoutées et pas encore enregistrées sont dans le brouillon (celles que le modèle utilise).
- L'export ne contient pas `reglages.json` ni les PDF : les PDF se refont, le réglage se refait.
- L'import remplace profil, CV, images et thème ; il ne fusionne pas.
