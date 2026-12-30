# 0010 — Distribution Windows : PyInstaller (dossier), Inno Setup, élagage de Qt (étape E9)

Date : 2026-12-19. Statut : adoptée pour la construction ; la publication reste à décider par l'auteur. Suit le modèle
de CoralPick sans toucher aux autres applications.

## Contexte

L'application doit pouvoir s'installer sur un Windows 11 sans Python, avec Qt WebEngine (Chromium) qui fabrique les PDF
([`0003`](0003-qtwebengine-pdf.md)) et sans que le dossier de l'utilisateur soit jamais touché
([`0002`](0002-workspace-and-package-resources.md), [`0009`](0009-securite-des-donnees-e7.md)).

## Décisions

- **PyInstaller en mode dossier** (`packaging/atelier-cv.spec`, sans console), pas un fichier unique : un fichier unique
  se décompresserait de 320 Mo à chaque lancement et serait plus souvent mis en quarantaine par les antivirus. Le dossier
  est archivé tel quel ; `AtelierCV.exe` est à la racine de l'archive (exigence du Launcher ReefKit).
- **Élagage de Qt mesuré** : 573 Mo avant, 322 Mo après (modules jamais importés, fichiers de développement de
  Chromium, langues, `qml`). La liste est vérifiée par l'autotest : retirer `Qt6Quick` et `Qt6Qml`, que
  `Qt6WebEngineCore.dll` importe, a fait échouer le démarrage de WebEngine, donc ils sont conservés. Pas d'UPX
  (antivirus, gain faible, risque de corruption).
- **Autotest `--self-test`** : le même programme se vérifie lui-même (ressources, Qt, **impression des deux PDF de
  départ**, fenêtre principale) dans un dossier jetable. Il sert à pytest, au script de construction et à la recette.
- **PyInstaller et Pillow seulement dans l'extra `build`** de `pyproject.toml` (bornes fixées), jamais dans les
  dépendances d'exécution ; `security.ps1` audite aussi PyInstaller.
- **Icône** : l'`.ico` est fabriquée à la construction depuis le logo ; aucun binaire dans le dépôt.
- **Outil de release commun** : `packaging/reefkit_release.py` est copié **à l'identique** (même empreinte que dans les
  autres dépôts ReefKit) ; seul `packaging/release.json` est propre à l'application.
- **Installeur Inno Setup** (`packaging/atelier-cv.iss`) : utilisateur courant seulement, sans droits d'administrateur,
  sans clé de registre ni démarrage automatique. La désinstallation **ne supprime jamais** le dossier de travail sauf
  réponse « Oui » (défaut « Non ») à une question explicite ; silencieuse, elle le garde toujours. Le dossier visé est
  `{userdocs}\Atelier CV` (Documents redirigé compris) ; `ATELIER_CV_HOME`, variable de développement, est ignorée.
- **Licences** : textes et inventaire dans `licenses\` (générés par `packaging/collect_licenses.py`), avis dans
  `THIRD_PARTY_NOTICES.md`, y compris comment remplacer les bibliothèques Qt (LGPL v3, liaison dynamique).
- **Rien n'est publié** par la construction : ni dépôt, ni release, ni entrée de catalogue, ni signature.

## Conséquences

- Paquet lourd (archive 135 Mo, installeur 95 Mo, dossier 322 Mo), dû à Chromium ; accepté.
- Exécutable non signé : avertissement SmartScreen, comme les autres applications ReefKit.
- Les crédits de Chromium ne sont pas dans les paquets PySide6 : lacune écrite dans les notices, à combler avant la
  publication.
- Renommer l'application change plusieurs constantes (voir « Nom » dans `distribution-windows.md`) ; l'`AppId` de
  l'installeur ne doit pas changer.
