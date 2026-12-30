# 0020 — CV entièrement modulaire : sous-éléments, composition et réponses courtes

Date : 2026-12-29. Statut : adoptée. Format des données : **3** (inchangé, aucune migration : toute clé nouvelle est
facultative et n'est écrite que si elle a du contenu ; un fichier d'avant se charge et se réécrit à l'identique).

## Contexte

Un CV choisissait déjà ses expériences, ses missions, ses catégories de compétences et leurs pastilles, ses projets, etc.
(ADR 0015, 0019). Mais un projet, une formation ou une certification restait un bloc : impossible de n'imprimer que 3
des 7 acquis d'une formation, ou que 3 des technologies d'un projet. Et un assistant devait enchaîner six appels pour
composer un CV, chacun renvoyant des centaines de lignes qu'il connaissait déjà.

## Décisions

1. **Des sous-listes, pas un nouveau modèle.** `model.SUBLISTS` : une expérience (réalisations, résultats,
   technologies), une formation (acquis, compétences développées, projets et travaux, technologies et outils), un projet
   (réalisations, responsabilités, résultats, technologies, liens avec adresse), une certification (compétences
   associées). Un sous-élément est `{id, texte}` (`id` : `sou-<8 hex>`, unique dans tout le profil, jamais réutilisé).
   Une sous-liste vide n'est pas écrite : les fichiers d'avant sont inchangés. **Les textes libres d'avant (`detail`,
   `stack`) ne sont jamais découpés** ; dès qu'un projet a des technologies en liste, elles remplacent `stack` à
   l'impression.
2. **Le CV référence les identifiants, ne copie rien.** Quatre clés, `sous_experiences`, `sous_formations`,
   `sous_projets`, `sous_certifications` : `{id du parent: [ids des sous-éléments]}`, dans l'ordre d'impression, aussi par
   format (`formats.<format>.sous_…`, `FORMAT_SELECTIONS` et `SECTION_SELECTIONS` : « choisir autrement pour le CV ATS »
   marche rubrique par rubrique). **Strict** : un parent sans entrée n'imprime aucun sous-élément ; un sous-élément ajouté
   à la bibliothèque n'apparaît dans aucun CV existant ; `propagate` ne fait que retirer (identifiant supprimé,
   parent supprimé). Un identifiant orphelin est refusé à la validation.
3. **Un seul filtre d'impression.** `model.resolve_composed` (HTML, PDF, Word, aperçu, API, contrôle ATS) lit
   `chosen_sub_items` ; `checks.visible_items` / `hidden_items` comptent les sous-éléments pour le contrôle de fuite (un
   texte non choisi trouvé dans le HTML est un constat bloquant). Les CV existants s'impriment **octet pour octet comme
   avant** (les empreintes de `test_render_golden` n'ont pas bougé) : les macros du gabarit n'émettent rien quand la
   liste est vide, et les styles `<style>-details.css` ne sont joints que si un CV imprime une sous-liste.
4. **Reformulation par CV** : `overrides.OVERRIDABLE` couvre les sous-éléments (`texte`) ; la bibliothèque n'est jamais
   touchée. **Suivi** (`suivi.py`) : un sous-élément ajouté par un assistant est « à confirmer » et bloque l'export final ;
   une copie dans une autre langue (`translations.create_version`) apporte ses sous-éléments « à traduire ». Les
   correspondances `ref` entre langues restent sur les éléments de premier niveau (limite connue).
5. **Interface.** Saisie dans Mon profil : une liste par sous-liste sous le bloc de l'élément (ajouter, modifier, monter,
   descendre, supprimer, noms accessibles). Choix dans le CV : `SectionPicker` devient un **arbre** (case à trois états :
   non choisi / en partie / entièrement ; compteur par élément et par liste ; « Tout / Aucun » par liste et pour toute la
   rubrique ; recherche ; flèches pour l'ordre ; « Appliquer au CV » / « Annuler » : **rien n'est écrit avant l'Application**).
   Les boutons « Composer ce CV » montrent « Expériences — 2/5 » (`CVEditor.compose_buttons`). **Les anciennes listes à œil
   (`SelectionList`, `LibraryPicker`, dépliants Missions / Pastilles) sont conservées** : leur retrait attend la validation
   du nouveau sélecteur par la personne (deux chemins concurrents le temps de cette validation, un seul modèle de données).
6. **API / MCP.** Aucune nouvelle famille d'outils : les dix outils `seav_*` sont étendus.
   - Genres qualifiés (`formation.acquis`, `projet.technologies`…) dans `items.*` et `search.*` ; `document.select`
     reçoit `details` (`{parent: [ids] | "all"}`, `mode` et `layout` comme le reste) ; `_family` fait suivre confirmation et
     suppression d'un parent à ses sous-éléments.
   - `search.find` `mode: ranked` (`search.rank`) : classement **local et déterministe** d'une offre d'emploi (mots vides
     retirés, racine de six lettres, poids selon la rareté du mot dans la bibliothèque), les meilleurs sous-éléments sous
     chaque élément ; l'assistant garde la décision. Ni modèle embarqué ni appel réseau.
   - `document.compose` : **une opération atomique** (création ou CV existant, réglages, sélection, reformulations,
     modèle d'apparence, contrôles) qui réutilise les mêmes fonctions que `create` / `set` / `select` / `reword`
     (`_create`, `_apply_settings`, `_apply_select`, `_apply_reword`) et un seul `Session.commit` : une validation, une
     sauvegarde, une ligne de journal ; une erreur n'écrit rien.
   - `compact: true` sur toute opération (`api/compact.py`, registre `agent.COMPACT`) ; `items.get` `fields`,
     `document.preview` `parts`, `next_offset` sur les listes paginées. Les limites du connecteur (`max_pages`, texte d'une
     reformulation) sont réalignées sur celles de l'API.

## Conséquences

- Mesure sur les données de démonstration (caractères de réponse) : dix lectures courantes 47 025 → 15 909 (−66 %) ;
  composer un CV : six appels 8 336 → un appel compact 1 662 (−80 %).
- Le Word écrit les sous-éléments choisis (jamais les autres) ; le CV ATS les imprime aussi, mais garde la règle d'avant
  qui masque le texte libre `detail` des formations après la première.
- Étude (non faite) : des rubriques personnalisées (titre + description + liste choisissable) se feraient avec le même
  mécanisme de sous-listes sur `complements`.
