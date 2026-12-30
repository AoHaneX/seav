# Chantier du 2026-12-19 : V3 E1, profil vierge et isolation de la démonstration

Décision : [ADR 0012](../decisions/0012-profil-vierge-et-exemples.md). Plan : la V3 (notes du dépôt).

## Fait

- **Départ séparé** : `blank/` (profil vide, un CV vide « Mon CV ») pour tout dossier neuf ; `demo/` (ex-`starter/`, octets
  inchangés, empreintes du rendu de référence inchangées) seulement pour la démonstration, les tests et l'autotest.
  `ensure_workspace(root, seed=BLANK)`, `prepare_demo` sème `demo/`. `selftest`, `progress.starter_example`, `pyproject`
  (données du paquet), `AGENTS.md`, README, architecture, spécification et ADR 0002 suivent le renommage ; la spécification
  PyInstaller (`collect_data_files`) n'a pas eu à changer.
- **Un profil vide marche partout** : Accueil à 0 % (« Commençons par vous »), étapes, éditeurs, éditeur de CV, enregistrement
  (le profil vierge s'enregistre tel quel), brouillon, historique, export des données, contrôles de qualité. Corrigé : plus
  d'obligation d'avoir une langue pour enregistrer ; aperçu d'un CV vide en message clair (rien n'est imprimé) ; export PDF
  et « Ouvrir dans le navigateur » refusés pour un CV vide, avec la raison.
- **Détection exacte** (`example_cleanup.py`, sans Qt) : empreinte du contenu complet normalisé de chaque élément et de chaque
  CV ; champs d'identité identiques ; jamais de ressemblance ; jamais de suppression automatique.
- **Nettoyage guidé** : `Fichier > Nettoyer les exemples…`, avis sur l'Accueil (masquable : « Plus tard »), avertissement
  non bloquant dans l'import avec bouton. Fenêtre : liste groupée à cases, aperçu exact (retiré du profil, CV supprimés, ce
  que chaque CV perd), bouton qui nomme le nombre, « Ce sont mes données » (préférence `exemples-ecartes.yaml`, écriture
  atomique, hors export et sauvegardes), clavier, noms accessibles. Application en une modification annulable après une copie
  `backups/avant-nettoyage-…` visible dans « Restaurer une sauvegarde… » (type « avant nettoyage ») ; si tous les CV partent, un
  CV vide « Mon CV » est créé.
- **Démonstration** : dossier jetable inchangé ; tests qu'une session (nettoyage et enregistrement compris) ne change aucun
  octet du dossier réel et qu'aucune donnée de démonstration n'entre dans un dossier réel vierge.
- **Tests** : `tests/test_blank_profile.py` (11), `tests/test_example_cleanup.py` (28), compléments dans `test_workspace.py` ;
  le scénario de l'incident (dossier d'exemples + import « Ajouter » d'un profil fictif aux formulations proches) : détection =
  exactement les exemples, nettoyage = exactement les données personnelles, annulation, sauvegarde restaurable.
- Captures hors écran (1240 x 860 et 900 x 600) de l'Accueil vierge, de la fenêtre de nettoyage et de l'avertissement d'import,
  regardées : cases de la liste rendues plus visibles après la première capture.

## Pas fait

- Aucune reconstruction du paquet Windows (étape ultérieure) ; `release/` et `dist/` non touchés.
- Pas de nettoyage automatique, ni au lancement ni à la mise à jour : voulu.
- Le multilingue (E2 et suivantes) n'est pas commencé.
- Un élément d'exemple **modifié** (pastille ajoutée à un groupe d'exemple, mission retouchée) n'est pas détecté ; les CV qui le
  sélectionnent non plus. Ils restent à nettoyer à la main.
- L'avis de l'Accueil se masque pour la session seulement ; seul « Ce sont mes données » écarte pour de bon.

## Vérifié hors écran seulement

Tout : tests et captures `QWidget.grab()` en offscreen, boîtes de dialogue remplacées. Aucun vrai bureau Windows, aucun vrai
dossier `Documents\Atelier CV` (jamais lu ni écrit), aucune fenêtre réelle lancée.

## Ce que l'utilisateur verra

- **Nouveau dossier** : Accueil « Bienvenue dans Atelier CV ! / Commençons par vous… », 0 %, sept étapes à faire, un CV « Mon CV »
  vide ; l'aperçu dit que le CV est encore vide ; l'import « Ajouter » remplit simplement le profil.
- **Dossier qui contient déjà des exemples** (ancienne version) : **rien ne change tout seul**. L'Accueil affiche « Votre profil
  contient peut-être des exemples de démonstration » avec « Nettoyer les exemples… » et « Plus tard » ; le menu Fichier a la même
  entrée ; l'import prévient avant d'importer. Le nettoyage montre tout, fait une copie, se défait avec Ctrl+Z et ne s'écrit qu'à
  l'enregistrement.
- **Démonstration** : comme avant (bandeau, « Quitter la démonstration »), avec les exemples fictifs.

## Risques résiduels

- Une langue « Français, langue maternelle » identique à l'exemple est proposée au nettoyage (mais sans avis ni avertissement si
  elle est seule) : à écarter avec « Ce sont mes données ».
- Si l'utilisateur a modifié un exemple puis tout importé, il reste des morceaux d'exemple que seule la lecture de Mon profil
  révèle.
- La copie `avant-nettoyage` est celle de l'état **enregistré** ; les modifications non enregistrées sont couvertes par
  Ctrl+Z, pas par la copie.
