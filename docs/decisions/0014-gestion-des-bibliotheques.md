# 0014 — Gestion des bibliothèques dans l'interface

Date : 2026-12-19 (V3, étape E3). Statut : adoptée. Format des données : **3** (inchangé).

## Contexte

L'ADR 0013 a posé le modèle (un fichier par langue, un registre dans `profil.yaml`), mais la fenêtre n'éditait que la
bibliothèque par défaut et aucune action n'existait. E3 donne à l'utilisateur de quoi choisir, créer, copier, archiver,
supprimer, exporter et importer des bibliothèques, sans jamais perdre une modification ni mélanger les langues.

## Décisions

### 1. Quatre notions, quatre vocabulaires

| Notion | Où elle se voit | Mot employé |
| --- | --- | --- |
| Bibliothèque modifiée | l'en-tête de Mon profil | « Vous modifiez : Français (fr) » |
| Langue d'un CV | Mes CV (pastille), nouveau CV | « Langue : Français » |
| Langues parlées | une section de la bibliothèque | « Langues parlées » (la clé reste `langues`) |
| Langue de l'interface | aucun écran | français seulement (`interface_langue` réservé) |

Les cartes de Mon profil portent une étiquette : « Commun à toutes les langues » (nom, contacts, photo, GitHub et liens)
ou « Propre à la bibliothèque Français » (tout le reste, y compris la ville et la disponibilité, qui sont rédigées).

### 2. Toutes les bibliothèques sont en mémoire

La fenêtre garde `common` (avec le registre), `libs` (un document par bibliothèque), `cvs` (les CV de la bibliothèque
modifiée) et `other_cvs` (les autres). L'éditeur de profil affiche UNE bibliothèque, composée avec le commun
(`model.compose`) ; `_workspace_now()` recompose l'ensemble (`model.decompose`) : c'est cet espace de travail complet
qui sert à l'enregistrement, au brouillon, à l'instantané d'annulation et à l'export. Changer de bibliothèque n'est pas une
modification (ni sale, ni étape d'historique) : rien n'est perdu.

L'instantané d'annulation est `{ws, code, appearance}` : `ws` (commun, toutes les bibliothèques, tous les CV) est la seule
partie comparée ; `code` (la bibliothèque à l'écran) n'est qu'une vue. Annuler montre la bibliothèque dont la
modification est annulée ; rétablir, celle de l'étape rétablie.

### 3. Opérations pures (`libraries.py`, sans Qt)

Chaque opération prend un `model.Workspace` et en rend un nouveau (l'argument n'est jamais modifié) ; un refus est une
`LibraryError` dont le message français dit quoi faire à la place. La fenêtre applique le résultat en mémoire, comme **une**
étape annulable ; les fichiers ne changent qu'à « Enregistrer » (`document.save_all`, une seule écriture tout ou rien du
modèle) : les bibliothèques créées sont écrites alors, le fichier d'une bibliothèque supprimée est d'abord copié dans
`backups/` puis retiré.

- **Créer** : vide, copie d'une bibliothèque (identifiants conservés, uniques dans chaque bibliothèque ; `ref` n'est ni
  créé ni modifié, E6 est reportée), import Markdown, modèle de traduction. Codes proposés : `content_languages`
  (fr, en, de, es, it) ou tout code valide tapé avec son propre nom.
- **Par défaut** (jamais une archivée), **renommer** (le libellé seul ; code et fichier gardent leur nom), **dupliquer**.
- **Archiver / restaurer** : une bibliothèque archivée disparaît du sélecteur et des choix d'un nouveau CV, garde son
  fichier et ses CV (qui continuent de s'exporter) et est listée sous « Archivées ». La bibliothèque par défaut ne s'archive pas.
- **Supprimer** : refusée pour la bibliothèque par défaut, pour la dernière, et tant qu'un CV l'utilise (la liste des CV est
  dans le message, avec la proposition d'archiver). Pas de réaffectation de CV : les identifiants d'éléments sont propres à
  chaque bibliothèque, un CV ne peut pas changer de langue sans reprise de ses sélections (E4/E6) ; l'utilisateur supprime
  d'abord les CV.

### 4. Importer du Markdown : la cible est choisie, jamais déduite

La boîte d'import affiche toujours « Bibliothèque cible : Nom (code) » ; le contenu va dans la bibliothèque modifiée, la
seule que la boîte connaisse. Créer une langue par import crée d'abord la bibliothèque vide (une étape annulable), puis
ouvre la boîte sur elle ; annuler la boîte retire la bibliothèque créée.

Le modèle de traduction est le modèle Markdown prérempli avec une bibliothèque source, avec un bloc d'en-tête minimal :
une ligne de commentaire lisible par machine `<!-- atelier-cv:traduction version=1 cible=en source=fr -->` et des consignes
en français (traduire les textes seulement, ne rien inventer, garder structure, noms propres, adresses et chiffres). Le
lecteur l'ignore comme contenu, le valide (`ParseResult.declared_target` / `declared_source`, avertissement si illisible
ou contradictoire) et la boîte d'import avertit, avec confirmation, quand la langue annoncée n'est pas celle de la
bibliothèque cible. E7 affinera ce format.

### 5. Le fichier de bibliothèque

`bibliotheque-<code>.yaml` : en-tête (`format_bibliotheque: 1`, `code`, `libelle`, `version_application`, `date`,
`empreinte` SHA-256 du contenu sans son code) puis `bibliotheque:` (le document de la bibliothèque). Jamais écrit
par-dessus un fichier existant (« … (2).yaml »). La lecture traite le fichier comme hostile : taille (2 Mo), UTF-8, ancres
et alias YAML refusés, profondeur et nombre de nœuds bornés, textes bornés, caractères de contrôle et de sens de lecture
refusés, en-tête exact (format plus récent refusé, clé inconnue refusée), empreinte, puis la validation du modèle
(identifiants uniques, adresses par les règles existantes, types, clés communes interdites). Un aller-retour exporter
puis importer redonne le même contenu octet pour octet.

L'import crée une **nouvelle** bibliothèque (code et nom choisis, jamais ceux d'une existante) ou **remplace** une
existante : aperçu détaillé dans la boîte, confirmation qui liste ce qui est remplacé et les CV qui suivent, copie des
fichiers enregistrés (`backups/avant-import-de-bibliotheque-…`, type « avant import de bibliothèque ») avant, une seule étape
annulable. Les CV de cette langue suivent le nouveau contenu (`model.propagate` limité à la langue).

### 6. Brouillon, paquet, sauvegarde

Le brouillon (`recovery.write_workspace_draft`) contient tout l'espace de travail et la bibliothèque à l'écran ; un
brouillon d'une seule bibliothèque (ancien) est posé sur l'état enregistré. Le paquet de données contenait déjà toutes les
bibliothèques (ADR 0013) ; l'enregistrement sauvegarde tous les fichiers avant d'écrire.

## Limites connues

- Mes CV, l'aperçu et les exports travaillent sur les CV de la bibliothèque modifiée ; les CV des autres langues sont
  listés à part (avec un bouton pour modifier leur bibliothèque). Le choix de la langue d'un nouveau CV est E4.
- Aucune réaffectation d'un CV à une autre bibliothèque, aucune correspondance entre traductions (`ref`, E6).
- Le modèle de traduction est volontairement minimal (E7).
- Vérifié hors écran seulement.
