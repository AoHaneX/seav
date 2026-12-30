# Créateur de CV entièrement modulaire (2026-12-29)

ADR 0020. Format des données inchangé (3), version inchangée (0.2.0), rien publié, aucune migration : voir l'ADR.

## Fait

| Demande | Réalisation |
|---|---|
| Audit de l'existant, réutilisation | Quatre lectures (modèle, éditeurs, API/connecteur, rendus) ; tout passe par `resolve_composed`, `itemkinds`, `overrides`, `suivi`, `Session.commit` ; aucune logique d'impression dupliquée |
| Sous-éléments sélectionnables (expériences, formations, projets, certifications) | `model.SUBLISTS`, identifiants `sou-…`, clés `sous_*` par CV et par format ; impression HTML / PDF / Word, contrôle de fuite, `propagate`, suivi, traductions |
| « 7 acquis → 3 dans un CV », « 7 missions → 4 » | `tests/test_sublists.py` (18 tests), `tests/test_api_modular.py` (compose, details, PDF réel des deux formats) |
| Saisie dans Mon profil | une liste par sous-liste sous l'élément (3 tests dans `test_profile_editors.py`) |
| Fenêtre de sélection (arbre, partiel, compteurs, tout / aucun, recherche, ordre, Appliquer / Annuler) | `section_picker.py`, `CVEditor._choose_section`, `tests/test_section_picker.py` (9 tests) |
| Compteurs sur les rubriques | boutons « Expériences — 2/5 » (`ComposeButton`, coupés au milieu si la page est étroite) |
| MCP : étendre avant d'ajouter | genres `formation.acquis`…, `document.select details`, `search.find mode ranked`, `items.get fields`, `document.preview parts`, `document.compose`, `compact` partout ; connecteur et ses tests alignés |
| Économie de jetons | `compact`, `compose` (−80 % sur six appels), pagination `next_offset`, réponses d'écriture sans sauvegarde ni notes |
| Scénario de bout en bout | `test_from_an_old_cv_to_a_backend_cv_and_its_word_file`, `test_the_pdf_of_both_formats_holds_only_what_the_cv_chose` |

## Pas fait, ou volontairement différé

- **Retrait des anciennes listes à œil / « Ajouter depuis ma bibliothèque » / dépliants** : attend que le nouveau
  sélecteur soit validé (« une fois le nouveau système validé »). Un seul modèle de données, deux chemins d'interface.
- **Description libre** (`detail` d'une formation, `description` d'un projet ou d'une expérience) : toujours imprimée avec
  son élément, pas choisissable à part par CV (le reword ne peut pas la vider). Reste l'écart principal avec la demande.
- Rubriques personnalisées : étude seulement (ADR 0020).
- Correspondances `ref` entre langues : éléments de premier niveau seulement.
- L'import (`seav_import`) ne crée pas de sous-éléments : `seav_items add` les ajoute ensuite.
- Pas d'essai avec un assistant réel.
