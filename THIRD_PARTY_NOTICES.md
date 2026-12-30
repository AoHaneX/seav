# Composants tiers

Le code de SeaV est distribué sous licence MIT, et ses illustrations (logo, icônes, fond marin) sont
réservées (voir [`LICENSE`](LICENSE)). Le nom et le choix définitif de la licence restent à confirmer
(voir [`docs/distribution-windows.md`](docs/distribution-windows.md)).

## Ce que contient la version Windows autonome

`SeaV.exe` et son dossier `_internal` sont construits par PyInstaller (versions de l'environnement de construction
du 2026-12-19). Les textes de licence complets sont dans le dossier `licenses\` à côté de `SeaV.exe` ;
`licenses\INVENTAIRE.txt` est généré à chaque construction avec les versions réellement embarquées.

| Composant | Version | Licence | Usage |
|---|---|---|---|
| Python (interpréteur et bibliothèque standard) | 3.13 | PSF License (`Python-LICENSE.txt`) | Exécution de l'application |
| Bibliothèques fournies avec Python : OpenSSL 3 (`libcrypto`, `libssl`), libffi, expat | selon Python | Apache 2.0 (OpenSSL 3), MIT (libffi), MIT (expat) | Modules `ssl`, `ctypes`, `xml` de Python (non utilisés pour des appels réseau : l'application n'en fait aucun) |
| PyInstaller (bootloader et exécutable) | 6.22 | GPL v2 ou plus récente **avec exception de distribution** : le bootloader peut être embarqué dans une application sous n'importe quelle licence (`PyInstaller-COPYING.txt`) | Construction de l'exécutable |
| PySide6-Essentials, PySide6-Addons, Shiboken6 (Qt for Python ; Qt Core, Gui, Widgets, Network, PrintSupport, OpenGL, Quick, Qml, WebChannel, Positioning…) | 6.12.1 | GNU LGPL v3 (ou GPL v2 / v3, ou licence commerciale Qt) | Interface |
| PySide6-WebEngine, Qt WebEngine (Chromium 140.0.7339.264 intégré à Qt) | 6.12.1.140 | Modules Qt : GNU LGPL v3 (ou GPL v2 / v3, ou commerciale). Chromium : BSD 3 clauses, avec de nombreux composants tiers sous leurs propres licences (voir plus bas) | Impression des PDF et aperçu intégré |
| Jinja2 | 3.1.6 | BSD 3 clauses | Modèles HTML des CV |
| MarkupSafe (dépendance de Jinja2) | 3.0.4 | BSD 3 clauses | Échappement HTML |
| PyYAML | 6.0.5 | MIT | Lecture et écriture des fichiers de données |
| pypdf | 6.21.4 | BSD 3 clauses | Vérification des PDF (pages, texte) |
| Police Chakra Petch Bold | — | SIL Open Font License 1.1 (`ChakraPetch-OFL.txt`) | Titre, CV graphique |

Outils de développement et de construction, non distribués : pytest (MIT), Ruff (MIT), mypy (MIT), Bandit (Apache 2.0),
pip-audit (Apache 2.0) et Pillow (MIT-CMU), qui sert seulement à fabriquer l'icône `.ico`.

## Qt et la LGPL v3 : obtenir le code, remplacer les bibliothèques

Qt est lié dynamiquement : les bibliothèques de Qt sont des fichiers séparés (`.dll` et `.pyd`) dans le dossier
`_internal\PySide6\` de l'application. Vous pouvez les remplacer par une version modifiée de la même bibliothèque Qt
(même numéro de version, compilée de façon compatible), comme le permet la LGPL v3 : fermez l'application, remplacez le
fichier, relancez. Le texte de la licence est dans `licenses\LGPL-3.0.txt` (et `licenses\GPL-3.0.txt` à laquelle elle
renvoie). Aucune modification de Qt n'est faite par SeaV : les fichiers sont ceux des paquets `PySide6-*` de PyPI,
dont on retire seulement des modules inutilisés pour réduire la taille.

Le code source correspondant est disponible : Qt 6.12 sur <https://code.qt.io/> et <https://download.qt.io/>, Qt for
Python (PySide6, Shiboken6) sur <https://code.qt.io/cgit/pyside/pyside-setup.git/>, et les paquets exacts sur
<https://pypi.org/project/PySide6-Essentials/>, <https://pypi.org/project/PySide6-Addons/> et
<https://pypi.org/project/PySide6-WebEngine/>.

## Qt WebEngine et Chromium

Qt WebEngine embarque Chromium et ses dépendances. Qt en dresse la liste des composants tiers et de leurs licences :
<https://doc.qt.io/qt-6/qtwebengine-licensing.html> (page « Qt WebEngine Licensing » et pages d'attribution liées), et le code source de Qt WebEngine est sur <https://code.qt.io/cgit/qt/qtwebengine.git/>.

**Lacune connue, honnêtement dite :** les paquets `PySide6-*` de PyPI ne contiennent ni le fichier de crédits de
Chromium ni les textes de ses composants tiers (ils ne livrent que le texte de la licence commerciale Qt et des SBOM
qui listent les modules Qt, pas le code tiers de Chromium). Le dossier `licenses\sbom\` reprend ces SBOM tels quels.
L'inventaire complet de Chromium n'est donc **pas** embarqué : il est à produire à partir du code source de Qt WebEngine
(fichiers `LICENSE` et `README.chromium` de `src/3rdparty/chromium`) avant une distribution publique. La version et la
licence de chaque composant de Chromium ne sont pas vérifiées ici ; l'application ne diffuse pas non plus de codecs
audio ou vidéo (aucune lecture de média). Cette tâche reste à la charge de l'auteur (voir `docs/distribution-windows.md`).

## Données de l'application

L'application ne contacte aucun serveur : le moteur PDF refuse toute requête qui n'est pas locale.

Les versions et licences de ce document viennent des métadonnées installées dans l'environnement de construction ;
à revérifier à chaque mise à jour de dépendance.
