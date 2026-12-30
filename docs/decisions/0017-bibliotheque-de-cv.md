# 0017 — Mes CV devient une bibliothèque de CV

Date : 2026-12-28. Statut : adoptée. Format des données : **3** (inchangé ; trois clés facultatives de plus).

## Contexte

Mes CV était une liste de lignes à boutons répétés, pensée pour quatre CV. Un assistant (ReefKit Tools) peut maintenant
en créer un par offre d'emploi : il faut gérer des dizaines de documents, distinguer ceux qu'on garde de ceux qui ne
servent qu'une fois, savoir lesquels une IA a écrits, et pouvoir nettoyer en lot sans jamais toucher au reste.

## Décisions

1. **Deux propriétés indépendantes, trois clés facultatives dans `cvs/<id>.yaml`** : `type` (`reference` par défaut,
   ou `unique`), `provenance` (`assistant` ; absente = faite à la main) et `cree` (date ISO). La valeur par défaut n'est
   **jamais écrite** : un CV d'avant n'a pas une ligne de plus, reste « de référence » et n'a jamais de provenance IA
   (rien n'est deviné). Pas de montée de version du format : `_read` refuse toujours tout format autre que 3 et ces clés
   se comportent comme `apparence`. Valeurs vérifiées par `model.check` (en français).
2. **La provenance est un fait, pas un réglage.** Tout CV créé par l'API est marqué `assistant` (l'enveloppe n'identifie
   pas le client : « créé par l'API » = « créé par un assistant »). Une copie faite dans la fenêtre n'hérite ni de la
   provenance ni de la date ; elle garde le type. Changer le type à la main ne change pas la provenance.
3. **Mes CV = deux vues d'un même modèle** : liste compacte (une ligne par CV) et grille de documents (feuilles A4 avec
   **vraie miniature**). Le tri et les filtres ne sont qu'un *affichage* (`cv_library.visible_ids`, pur) : l'ordre manuel
   (`ordre`) n'est jamais réécrit par eux, et glisser-déposer / Alt+Haut / Alt+Bas ne sont offerts que lorsque ce qu'on
   voit **est** l'ordre manuel. Vue, tri et ordre manuel sont gardés entre deux sessions (`reglages.json`, clé
   `bibliotheque_cv`, fusionnée avec les autres réglages).
4. **Sélection groupée** : clic, Ctrl+clic, Maj+clic, flèches, Ctrl+A, Échap ; barre d'actions contextuelle et menu
   contextuel (mêmes actions). Les protections restent : suppression groupée = **une** confirmation qui liste les CV et
   prévient pour ceux « de référence », réelle seulement à l'enregistrement après sauvegarde dans `backups`, Ctrl+Z qui
   ramène exactement ces CV (l'étape d'historique est validée juste avant), le dernier CV de l'espace jamais supprimé.
5. **Miniatures** (`thumbnails.py`) : une seule page web cachée (`pdf_engine.make_local_page`, hors écran) met le CV en
   page à la largeur d'une feuille A4 et en prend une image, **un CV à la fois quand la boucle d'événements est libre**,
   en pause quand la page n'est pas visible ou qu'un export tourne. Cache disque hors de l'espace de travail
   (`workspace.thumbnails_folder` : jamais sauvegardé, exporté ni synchronisé) sous un nom qui est l'empreinte de tout ce
   dont dépend le CV (contenu, profil, thème, images, version) : le même CV n'est jamais redessiné, un CV modifié garde
   l'ancienne vignette jusqu'à la nouvelle. QtPdf n'est pas disponible dans le paquet ; Qt WebEngine l'est déjà.
6. **Qualité sur la vignette** : coche verte, avertissement jaune ou erreur rouge dans un coin ; l'infobulle donne la
   liste des problèmes (bloquants d'abord). Mêmes contrôles que partout (`checks.check_cv`), recalculés avec le même
   délai de 400 ms.
7. **API / MCP** : `document.create` accepte `type` ; `document.list` filtre par `type` et `provenance` et rend les deux
   avec `created` ; `document.set` change le `type` ; **`document.delete_unique`** supprime des CV *uniques* en lot
   (tous, ou ceux de `cvs`). Sans `confirm: true` la réponse est `needs_confirmation` avec la liste des CV concernés ;
   un CV de référence cité est refusé par son nom (aucun CV n'est alors supprimé), un lot qui viderait l'espace de travail
   est refusé, ni le profil ni les bibliothèques ne sont touchés, une copie de chaque CV part dans les sauvegardes.

## Conséquences

- La suppression en lot par un assistant ne peut atteindre qu'un CV que la personne a elle-même rangé comme « unique »
  (ou qu'un assistant a créé comme tel) ; passer un CV de référence en « unique » est un acte explicite (`document.set`).
- Le violet de « IA » et le cuivre de « Unique » sont les seules couleurs ajoutées au système ReefKit.
- Mes CV ne mesure pas le CV pour les contrôles de mise en page tant que l'aperçu n'a pas tourné : l'état de qualité de la
  bibliothèque est celui des contrôles sans impression.
