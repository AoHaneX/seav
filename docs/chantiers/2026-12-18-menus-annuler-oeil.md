# Chantier du 2026-12-18 : menus, retour/avance, œil

## Fait

- Barre du haut : flèches retour et avance (annuler / rétablir, Ctrl+Z et Ctrl+Y) et menus **Fichier**
  (Enregistrer, Aperçu, Générer le PDF, Ouvrir mes fichiers, Quitter) et **Édition**.
- Historique (`history.py`) : un instantané complet (documents et apparence) par pause de 0,6 s après une saisie ;
  couvre champs, œil, flèches, ajouts, couleurs et tailles de texte. Revenir à l'état enregistré enlève le
  voyant « non enregistré ».
- Listes de choix des CV (missions, groupes de compétences, projets, rubriques graphique et ATS) : une ligne par
  élément avec **œil** (montré ou masqué) et **flèches** d'ordre, à la place du texte « un identifiant par ligne ».
  Supprimer une ligne n'est plus le moyen de masquer. Le YAML enregistré garde exactement le même format (un élément
  masqué est simplement absent de la liste). Un nouveau projet ou groupe arrive l'œil fermé dans les quatre CV.
- Bordures des cartes passées à 2 px, plus claires. Texte « Bon à savoir » réécrit. Tests ajoutés (97 passent).

## Pas fait

- Le sens exact de la fin de la demande (« un menu pour… ») n'est pas connu : seuls Fichier et Édition existent.
- L'œil n'est pas utilisé pour « Masquer ce projet dans les CV ATS » (case à cocher conservée) ni pour les
  coordonnées, formations ou langues, qui n'ont pas de notion de masquage.
- Ctrl+Z dans un champ de texte annule d'abord la frappe de ce champ (comportement Qt) ; les flèches et le menu
  annulent tout l'historique.
- Pas de lancement réel sous Windows : vérifié hors écran (tests, captures). `ruff` signale encore 4 imports non
  triés dans des modules déjà portés ; mypy non lancé.
