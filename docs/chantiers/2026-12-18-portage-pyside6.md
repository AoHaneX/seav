# Chantier du 2026-12-18 : portage d'Atelier CV vers PySide6

Copie de l'éditeur Tkinter `CV_BlueShrimp` dans `Reefkit/apps/AtelierCV`, charte BlueShrimp. Note remise à jour après la recette
(voir aussi `2026-12-18-corrections-recette.md`).

## Fait

- Moteur copié (`engine.py`), HTML identique octet pour octet à l'original ; langues, logique de document, dossier de
  travail (`Documents\Atelier CV`, `ATELIER_CV_HOME`), modèles, styles d'impression et fichiers de départ fictifs dans
  le paquet.
- Ressources : mascotte provisoire (crevette Shrimpy), icônes, fond marin, icônes cuivrées, Chakra Petch ; provenance
  et SHA-256 dans `src/atelier_cv/assets/ASSETS.md`.
- Socle du projet : `pyproject.toml` (paquet `atelier-cv`, extras dev, audit, build, marqueur `slow`),
  `.gitignore`, `LICENSE`, `scripts/check.ps1` et `scripts/security.ps1`.
- Documentation : `README.md`, `AGENTS.md`, `THIRD_PARTY_NOTICES.md`, spécification avec tableau de parité,
  architecture, décisions 0001 (PySide6) et 0002 (dossier de travail, limite Chromium), distribution Windows.
- Interface PySide6 (`window.py`, `theme.py`, `forms.py`, `appearance.py`, `visibility.py`, `widgets.py`) et point
  d'entrée : fenêtre qui se lance, tous les onglets, export PDF dans un fil séparé, fermeture avec confirmation.
- Tests portés vers `atelier_cv` : 118 passent, dont les 8 tests PDF (Chromium installé avec
  `python -m playwright install chromium`).
- `scripts/check.ps1` (ruff, format, mypy, pytest) et `scripts/security.ps1` (Bandit, pip-audit) passent en entier.

## Pas fait

- Lancement vérifié hors écran uniquement (tests, captures) : à refaire sur un vrai bureau Windows 11 (anneaux de
  focus, molette, boîtes de dialogue natives, traductions Qt, identité dans la barre des tâches, double lancement).
- Décision sur la production du PDF (Chromium) : ouverte, bloquante pour la distribution (message clair déjà prévu
  si le moteur manque, mais pas de moteur embarqué).
- Nom et mascotte définitifs ; licence à confirmer ; icône `.ico`, spec PyInstaller, installeur Inno Setup, outil de
  release, CI, entrée dans `Reefkit/reefkit/catalog.json`, `CHANGELOG.md`.
- Contenu de départ encore orienté « développeur Python » (titres, accroches, projets) : à neutraliser avant
  diffusion.
- Dépôt Git non créé (volontairement) ; pas de `requirements-tested.txt`.
