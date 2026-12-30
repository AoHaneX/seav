# 0013 — Modèle multilingue : bibliothèques par langue, format 3, migration

Date : 2026-12-19 (V3, étape E2). Statut : adoptée. Format des données : **3**.

## Contexte

Le profil V2 est un seul `profil.yaml` rédigé dans une seule langue. Pour des CV en plusieurs langues, il faut séparer
ce qui est commun (identité, contact, photo, liens) de ce qui est rédigé (expériences, compétences, projets…), sans
jamais mélanger les langues ni perdre une donnée au passage.

## Décisions

### 1. Disposition des fichiers (format 3)

- `profil.yaml` : données communes (`nom`, `email`, `telephone`, `github`, `photo`, `liens`), le registre
  `bibliotheques: [{code, libelle, defaut, archivee}]` et la clé réservée `interface_langue`.
- `bibliotheques/<code>.yaml` : tout ce qui est écrit dans cette langue (les autres rubriques du profil V2).
- `cvs/<id>.yaml` : comme en V2, plus `langue` (code d'une bibliothèque). Clés réservées facultatives, schéma et
  validation seulement (pas d'éditeur) : `surcharges`, `elements_locaux`, `titres_rubriques`, `libelles`.
- `images/`, `styles/`, `backups/`, `recovery/` : inchangés.
- Les éléments peuvent porter un `ref` facultatif (schéma et validation seulement), prévu pour relier un élément à son
  équivalent dans une autre langue. Les identifiants restent uniques **par bibliothèque** (`new_id` par bibliothèque).

### 2. Codes de langue

Motif BCP 47 simple (`fr`, `en`, `pt-BR`) et table de noms affichés (fr, en, de, es, it) dans `content_languages.py`.
Le code sert de nom de fichier : il suit les règles des identifiants de CV (aucun séparateur, aucun nom réservé Windows,
longueur bornée). Un code hostile est refusé avant tout accès disque.

### 3. API du modèle (sans Qt)

`Workspace(common, libraries, cvs)` ; `load_workspace`, `save_workspace` (écriture atomique multi-fichiers : temporaires
d'abord, remplacements ensuite, restauration en cas d'échec), `check_workspace` (messages en français qui nomment le
fichier et l'élément), `resolve(common, library, cv, layout)` (octet pour octet le contexte de la V2 : les empreintes de
`test_render_golden.py` n'ont pas bougé) et `propagate(..., langue=)` limité aux CV de la langue concernée.

### 4. Façade de compatibilité (transitoire)

La fenêtre et les éditeurs travaillent encore sur un profil « composé » (la forme V2) de la bibliothèque par défaut.
`compose(common, library)` et `decompose(profile, common, library)` sont sans perte et conservent les clés inconnues.

| Clé | Propriétaire |
| --- | --- |
| `nom`, `email`, `telephone`, `github`, `photo`, `liens` | commun (`profil.yaml`) |
| `localisation`, `disponibilite`, `langues`, `formations`, `experiences`, `competences`, `projets`, `certifications`, `centres_interet`, `competences_transversales`, `complements`, `recommandations`, `methode`, `a_confirmer` | bibliothèque |
| `bibliotheques`, `interface_langue` | commun seulement ; `code` : bibliothèque seulement |
| clé inconnue | reste du côté où elle a été lue ; une nouvelle va à la bibliothèque |

Une clé présente des deux côtés, ou portant un nom réservé, est une erreur nette (`ModelError`). Les fonctions de façade
(`load_profile`, `save_profile`, `save_cv`, `context`, `load_cv_documents`, `save_composed`) agissent sur une bibliothèque ;
les autres bibliothèques et les CV d'une autre langue ne sont pas touchés sur le disque. La façade disparaîtra quand
les éditeurs seront rendus sensibles à la langue (E3 et suivantes).

### 5. Migration V2 → V3 (et V1 → V2 → V3)

`migration.migrate_if_needed(root, library_code=None)` applique la même mécanique que V1 → V2 : copie de sauvegarde
vérifiée par empreintes (`backups/migration-v2-<horodatage>/`), écriture dans un dossier temporaire, relecture et
comparaison, bascule (`bibliotheques/`, puis les CV un par un, puis `profil.yaml` en dernier : point de validation),
annulation en cas d'échec, reprise après arrêt brutal, idempotence. Une V1 enchaîne les deux étapes, avec deux sauvegardes.

**La langue n'est jamais devinée.** Sans `library_code`, la migration renvoie `NeedsLanguage` après un essai à blanc
en mémoire (les erreurs de conversion apparaissent avant la question). `__main__` pose alors, **avant** la fenêtre,
« Dans quelle langue est rédigé votre profil ? » (français présélectionné) ; Annuler quitte sans rien modifier. Les clés
V2 homonymes de clés réservées (profil, `langue` et clés réservées d'un CV, `ref` d'une fiche) sont conservées sous `<clé>_v2`. Le message de rapport est montré une fois dans la fenêtre.

### 6. Paquet de données, sauvegardes, brouillons

- Le paquet exporte `bibliotheques/` ; `PACKAGE_FORMAT` passe à 2. **Un paquet de format 1 (V2) est refusé** avec un
  message clair : l'importer demanderait de deviner la langue, ce que l'import ne peut pas demander proprement. Il peut
  être ouvert avec la version précédente de l'application. L'import reste sûr face à un paquet hostile (noms, taille,
  liens, codes de langue).
- La fenêtre de restauration liste les sauvegardes `migration-v2-` avec leur type. Une sauvegarde au format < 3 n'est pas
  restaurable (une note l'explique) : elle se retrouve dans le dossier `backups/`.
- Le brouillon utilise la disposition V3 (`meta.json` porte la bibliothèque). Un brouillon d'ancien format n'est **jamais
  supprimé en silence** : la fenêtre le met de côté (`recovery/abime-*`) et en informe l'utilisateur.
- Le fichier de préférence de l'étape E1 (`exemples-ecartes.yaml`) est inchangé.

### 7. Une version plus ancienne ne peut pas ouvrir une V3

Voulu. Une application qui ne connaît que le format 2 refuse un `format_version` supérieur avec un message français
(`FormatVersionError`) ; aucune écriture n'a lieu. La sauvegarde `migration-v2-` est la voie de retour.

## Conséquences

- Tout lecteur ou écrivain direct de `profil.yaml` est passé par le modèle ; `resolve` de V2 est devenu
  `resolve_composed`.
- Les ressources `blank/` et `demo/` sont au format 3 (français, une bibliothèque `fr`).
- Les actions utilisateur sur plusieurs langues (créer une bibliothèque, choisir la langue d'un CV) arrivent en E3 et E4.
