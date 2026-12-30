# 0016 — SeaV (ex-Atelier CV) et l'API locale des assistants

Date : 2026-12-27. Statut : adoptée. Format des données : **3** (inchangé ; ajouts facultatifs).

## Contexte

Atelier CV devient SeaV, application de la suite ReefKit, utilisable à la main **et** pilotable de bout en bout par une
IA (ReefKit Tools). Il faut une interface structurée, indépendante de la fenêtre, qui ne trahisse jamais les données de
l'utilisateur, et un renommage sans perte.

## Décisions

1. **Renommage.** Paquet `seav`, `SeaV.exe`, dossier `Documents\SeaV`, variable `SEAV_HOME`. Au premier lancement, un
   dossier `Documents\Atelier CV` est **copié** (jamais déplacé) vers `Documents\SeaV`, fichier par fichier, comparé octet
   pour octet, dans un dossier voisin renommé en fin de copie (`workspace.adopt_legacy_folder`, test). `ATELIER_CV_HOME`
   reste lue. Les textes `atelier-cv:traduction` des anciens modèles Markdown sont encore compris. Le YAML est conservé :
   aucun problème technique ne justifiait un autre stockage.
2. **API locale = `SeaV.exe --api demande.json reponse.json`** (convention de CoralPick et JellyTimer : `agent.json`,
   enveloppe `{api, op, args, dry_run, allow_dirs}`, codes d'erreur stables). Pas de serveur résident : un processus court,
   qui lit et écrit lui-même les fichiers, fenêtre ouverte ou non. Une opération = une fonction (`src/seav/api/ops_*.py`),
   sans Qt sauf l'impression (`rendering.py`, paresseux, hors écran).
3. **Un seul chemin d'écriture** : `Session.commit` valide (`model.validate_workspace`), écrit avec `document.save_all`
   (sauvegarde, tout ou rien), tient le journal et rend la nouvelle `revision`. Verrou `.seav-write.lock` (distinct du
   `.seav.lock` de la fenêtre) ; `base_revision` pour les écritures sur données périmées.
4. **Jamais d'écrasement silencieux** : les opérations qui remplacent ou suppriment du contenu existant renvoient
   `needs_confirmation` et ne changent rien sans `confirm: true`. Les opérations de CV (créer, sélectionner, reformuler,
   apparence) n'en demandent pas : elles ne touchent pas la bibliothèque et sont sauvegardées et journalisées.
5. **Provenance et confirmation (`suivi`).** Ce qu'un assistant ajoute ou importe porte `suivi: {statut: a_confirmer,
   origine, source, date}` (dans la bibliothèque, par identifiant ; les clés inconnues survivent déjà à `compose` /
   `decompose`). Un CV qui imprime un élément non confirmé ne peut pas être exporté en final. Distinct de la liste libre
   `a_confirmer` du profil, qui bloque comme avant. Les copies de langue sont `a_traduire` (non bloquant).
6. **Reformulation par CV (`surcharges`).** Dans le fichier du CV : `{id: {champ: {texte, base}}}`, `base` = empreinte du
   texte de bibliothèque d'origine. `model.effective_profile` applique les reformulations juste avant le rendu et les
   contrôles ; un CV sans reformulation est imprimé octet pour octet comme avant (test d'or inchangé). Un texte de
   bibliothèque modifié après coup rend la reformulation `stale`, sans rien changer tout seul.
7. **Cohérence avec la fenêtre.** La fenêtre relit une empreinte des fichiers toutes les 2 s : rechargement silencieux si
   rien n'est en cours de modification, sinon avertissement et choix à l'enregistrement (la copie de l'état trouvé est
   gardée). Un enregistrement de la fenêtre conserve `suivi` et `surcharges` (test).
8. **Connecteur** dans ReefKit Tools (`connectors/seav.py`) : dix outils groupés, aucune logique de CV, chemins contrôlés des
   deux côtés. Aucune release n'est publiée avant validation.

## Conséquences

- Toute nouvelle opération : une fonction, un test (`tests/test_api.py`), une ligne dans `docs/api-assistants.md`.
- Les identifiants de mission dupliqués (anciens fichiers édités à la main) rendent une opération `ambiguous` plutôt que
  d'agir sur le mauvais élément.
- Photo et bannière image ne passent pas par l'API (version 1).
