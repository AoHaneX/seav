# V3 E2 — Modèle multilingue, stockage et migration

Voir l'ADR [0013](../decisions/0013-modele-multilingue.md).

## Fait

- Format 3 : `profil.yaml` (commun + registre), `bibliotheques/<code>.yaml`, `cvs/<id>.yaml` avec `langue` ; clés
  réservées de CV et `ref` d'élément (schéma et validation seulement).
- Modèle sans Qt : lecture/écriture atomique multi-fichiers, validation en français, `resolve` identique octet pour octet
  (empreintes de rendu inchangées), `propagate` limité à la langue, façade `compose` / `decompose` sans perte.
- Migration V2 → V3 et chaîne V1 → V2 → V3 : sauvegarde vérifiée par empreintes, bascule avec annulation, reprise,
  idempotence. La langue n'est jamais devinée : question posée avant la fenêtre.
- Paquet de données au format 2 (un paquet V2 est refusé), sauvegardes `migration-v2-` listées, brouillon V3 et mise de
  côté des anciens brouillons.
- Ressources `blank/` et `demo/` converties.
- Tests : modèle, migration (pannes à chaque remplacement), données, rendu.

## Pas fait

- Aucun sélecteur de langue ni gestion de bibliothèques dans l'interface (E3), aucun choix de langue pour un CV (E4).
- `surcharges`, `elements_locaux`, `titres_rubriques`, `libelles`, `ref` : schéma seulement, aucun éditeur.
- Import d'un paquet de format 1 : refusé, pas converti.
- Le paquet Windows n'a pas été reconstruit.

## Vérifié sur copies seulement

Les migrations ont été essayées sur des fixtures fictives et sur des copies hors du dossier de l'utilisateur. Le dossier
réel de l'utilisateur n'a jamais été lu ni modifié. Rien n'a été vérifié à l'écran sur un vrai poste (hors écran
seulement).

## Ce que l'utilisateur verra

- Au premier lancement après la mise à jour, avant la fenêtre : « Dans quelle langue est rédigé votre profil ? »
  (français présélectionné ; Annuler quitte sans rien changer).
- Une sauvegarde `backups/migration-v2-<date>/` (et `migration-v1-` pour une V1), un message unique dans la fenêtre.
- Une version précédente de l'application ne pourra plus ouvrir ces données (voulu).

## Après relecture

Relecture indépendante de l'étape E2, faite sur des copies et des fixtures uniquement (jamais le dossier réel de
l'utilisateur ; les données privées de l'auteur n'ont servi qu'en copie jetable, rien n'en est copié ici).

### Fait

- Migration vérifiée : un dossier V2 riche (plusieurs CV avec surcharges ATS et listes de pastilles, éléments masqués,
  images et photo, apparence par CV, ordres de rubriques, liens avec drapeaux par format, clés inconnues à tous les niveaux,
  brouillon, sauvegardes, `exemples-ecartes.yaml`, PDF) : 539 valeurs retrouvées dans le format 3, identifiants inchangés,
  images, `styles/theme.css`, `output/` et `backups/` intacts (seulement des ajouts), rien d'écrit hors du dossier.
- Rendu : pour chaque CV et chaque format, HTML (brouillon et final) identique octet pour octet entre l'ancien moteur figé
  et le moteur actuel, sur le jeu privé, le jeu fictif de départ et la fixture (48/48).
- Pannes : arrêt brutal, exception et disque plein à chacune des 75 opérations disque de la migration : V2 intact ou
  reprenable, résultat final identique à une exécution propre ; deux instances simultanées, fichier en lecture seule,
  codes de bibliothèque hostiles, bibliothèque absente, défauts multiples, CV d'une autre langue : message français, jamais
  d'exception ni d'écriture hors du dossier. Paquets de données hostiles refusés.
- Langue : « Annuler » (par `__main__`, avec une boîte simulée) ne change aucun fichier, y compris pour un dossier V2 vide
  ou presque vide ; clavier de la boîte (Entrée, Échap, flèches, Tab) vérifié.
- Fenêtre : parcours de tous les espaces, enregistrement sans modification (octets identiques), modification commune +
  bibliothèque, annuler/rétablir, aperçu, export PDF, export puis import du paquet, restauration, récupération du
  brouillon après arrêt brutal, nettoyage des exemples : aucun traceback.
- Corrigé (chaque point a un test) : une clé `langue`, `surcharges`, `libelles`… d'un CV V2 était écrasée ou bloquait la
  migration (désormais gardée sous `<clé>_v2`, avec une remarque) ; une clé `ref` d'une fiche V2 qui n'est pas une clé de
  correspondance bloquait la migration (gardée sous `ref_v2`) ; une clé commune (`nom`…) tapée à la main dans une
  bibliothèque l'emportait en silence puis était enregistrée dans `profil.yaml` (maintenant une erreur nette, et inversement) ;
  un dossier `.migration-v3-staging` oublié par un arrêt après la bascule n'était jamais retiré.
- Lenteur des tests : la cause est un cumul de widgets. Chaque test laissait sa fenêtre vivante (~1 000 widgets, 80 000 après
  80 tests), et trois tests qui posent la feuille de style de l'application la réappliquaient à tous (32 s par appel à
  80 000 widgets). `tests/conftest.py` supprime maintenant les fenêtres et dialogues de l'application après chaque test
  (`release_windows`). Durée : suite complète environ 13 min avant, 4 min 05 après (1 398 tests) ; sans les tests `slow`,
  1 328 tests en 2 min 45. `README.md` et `AGENTS.md` donnent la commande rapide.

### Pas fait

- Les tests `slow` (vrais PDF) ne sont pas accélérés : ils impriment réellement.
- Un lien (jonction) posé à la main sur `bibliotheques/` est suivi à l'enregistrement, comme `cvs/` en V2 : seule la
  migration refuse les liens. Non modifié.
- Si l'étape de bascule échoue de façon durable (disque plein pendant la restauration), les fichiers de CV peuvent être
  déjà au format 3 alors que `profil.yaml` est encore en V2 : la relance reprend sans perte (copie dans `backups/`), mais le
  message dit « vos fichiers n'ont pas été modifiés ». Non modifié.
- Rien n'a été vérifié à l'écran sur un vrai poste.
