# Chantier du 2026-12-19 : V2 étape E9, Distribution Windows

E8 (tutoriel de la mascotte) est **sautée par décision de l'auteur**, pour l'instant.

## Fait

- **Construction** : `packaging/atelier-cv.spec` (PyInstaller, dossier, sans console, version, icône), `launcher.py`,
  `scripts/build_windows.ps1` (sans `-ExecutionPolicy Bypass`), extra `build` (`pyinstaller`, `Pillow`) hors des
  dépendances d'exécution. Icône `.ico` 16 à 256 px fabriquée depuis la mascotte (`scripts/make_icons.py --ico`).
- **Mesures** : dossier 573 Mo sans élagage, **322 Mo** élagué ; archive `AtelierCV-v0.1.0-win64.zip` 135,5 Mo ;
  installeur 95,0 Mo ; construction complète environ 140 s. Le premier élagage a retiré à tort `Qt6Quick` et `Qt6Qml`
  (importés par `Qt6WebEngineCore.dll`) : l'autotest l'a détecté, ils sont remis.
- **`--self-test`** (`selftest.py`) : ressources, Qt et WebEngine, dossier jetable, deux PDF de départ imprimés et relus
  (une page, texte extractible, ATS sans image), fenêtre construite sans être montrée ; code 0 ou 1. Test pytest ajouté
  (`tests/test_main.py`, marqueur `slow`).
- **Livraison** : `release.json`, `reefkit_release.py` copié à l'identique de CoralPick (même empreinte), zip,
  installeur Inno Setup compilé (`packaging/atelier-cv.iss`, utilisateur courant, désinstallation sans effet sur
  `Documents\Atelier CV` sauf « Oui »), `SHA256SUMS.txt`, notes de release provisoires.
- **Licences** : `THIRD_PARTY_NOTICES.md` réécrit (Python, PyInstaller et son exception, Qt LGPL v3 et remplacement des
  bibliothèques, Qt WebEngine et Chromium, Jinja2, MarkupSafe, PyYAML, pypdf, Chakra Petch), `collect_licenses.py` qui
  livre textes, SBOM des wheels et inventaire généré.
- **Données personnelles** : fichiers de départ et dépôt comparés programmatiquement au jeu privé de l'auteur (nom,
  adresse, téléphone, compte) : aucune occurrence dans `starter/`.
- **Documentation** : `docs/distribution-windows.md` réécrit, section du README, ADR 0010, plan V2 mis à jour.

## Vérifié sur l'exécutable construit (bureau Windows réel de cette machine)

- Autotest depuis le dossier et depuis l'archive décompressée dans un chemin à espaces et accents, sans Python dans le
  `PATH`, dossier de travail temporaire : réussi.
- Fenêtre lancée 9 s pour de vrai, fermée proprement : aucun `AtelierCV.exe` ni `QtWebEngineProcess.exe` restant.
- Installation et désinstallation silencieuses de l'installeur dans un chemin à espaces et accents, sans administrateur ;
  l'application installée passe l'autotest ; `Documents\Atelier CV` de l'auteur intact (jamais ouvert ni modifié).

## Pas fait

- Aucune publication : pas de dépôt, de release, de tag, d'entrée dans `catalog.json`, pas de signature de code.
- Inventaire complet des composants tiers de Chromium (absent des wheels PySide6) : seulement un renvoi.
- CI (`.github/workflows/`), `CHANGELOG.md`.
- Réponse « Oui » à la question de désinstallation ; mise à jour par-dessus une version précédente.
- Aperçu intégré (lecteur PDF de Chromium) sur l'exécutable construit : non exercé par l'autotest, seulement la
  construction de la fenêtre et l'impression des PDF.
- Documents redirigé vers OneDrive, mise à l'échelle 150 % et 200 %, antivirus tiers : non essayés.

## Ce que l'auteur doit décider

Nom définitif (et sort du dossier `Documents\Atelier CV`), mascotte définitive, licence (et dépôt public ou privé),
signature de code et acceptation de l'avertissement SmartScreen, création du dépôt et publication de la release, entrée
du catalogue ReefKit, production des crédits de Chromium, et le sort de la liste de mots interdits de
`tests/test_starter.py` qui contient des éléments de son identité.
