# Distribution Windows

**Statut (2026-12-19) : la construction est faite et testée ; rien n'est publié.** Un dossier autonome, une archive
portable et un installeur se fabriquent avec une seule commande ; la publication, le nom, la mascotte, la licence et la
signature restent des décisions de l'auteur (voir « Ce qui reste à l'auteur »).

Modèle suivi : celui de CoralPick (`../../CoralPick/docs/distribution-windows.md`) : PyInstaller (dossier) + Inno Setup
pour l'utilisateur courant, `SeaV-vX.Y.Z-win64.zip`, `SeaV-vX.Y.Z-setup.exe`, `SHA256SUMS.txt`, selon la
convention de release ReefKit 1. Les noms changeront avec le nom définitif. Choix détaillés : [ADR 0010](decisions/0010-distribution-windows.md).

## Construire

Prérequis : Windows 11 x64, le `.venv` du README avec l'extra de construction, et Inno Setup 6 pour l'installeur
(`winget install JRSoftware.InnoSetup` ; sinon `-SkipInstaller`).

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[build]"
powershell -NoProfile -File scripts\build_windows.ps1
```

La politique d'exécution `RemoteSigned` par défaut suffit (pas de `-ExecutionPolicy Bypass`). Le script : vérifie la
version, lance PyInstaller (`packaging/seav.spec`), copie `LICENSE.txt`, `THIRD_PARTY_NOTICES.md` et le dossier
`licenses\` (`packaging/collect_licenses.py`), lance l'autotest du dossier construit, fabrique l'archive, la **décompresse
dans un dossier à espaces et accents** pour relancer l'autotest, compile l'installeur, écrit `SHA256SUMS.txt` et
`release-notes.md`, puis relance l'autotest depuis l'archive dans un profil et un dossier de travail jetables.
Les sorties sont dans `release\` ; `build\`, `dist\` et `release\` sont ignorés par Git. **Rien n'est publié.**

L'icône `.ico` (16 à 256 px) est fabriquée à chaque construction depuis le logo
(`scripts/make_icons.py --ico`, Pillow, extra `build` seulement) : aucun binaire n'est versionné. Changer de mascotte
revient à remplacer `assets/branding/mascot.png`.

## Autotest

```powershell
SeaV.exe --self-test rapport.txt      # ou : python -m seav --self-test
```

Dans un dossier jetable (jamais `Documents\SeaV`), il vérifie les ressources du paquet (modèles, feuilles,
fichiers de départ, police, icônes, fond), démarre Qt et Qt WebEngine, **imprime les deux PDF de départ** (graphique et
ATS) puis les relit : une page A4 chacun, texte extractible, rubriques présentes, aucune image dans l'ATS ; il construit
enfin la fenêtre principale sans l'afficher. Il écrit un résumé français (avec le sens anglais des échecs) dans le
rapport et sur la sortie standard, et rend 0 ou 1. Testé par pytest (`tests/test_main.py`, hors écran) et par
`build_windows.ps1` sur l'exécutable construit.

## Mesures (2026-12-19, cette machine)

| Mesure | Valeur |
| --- | --- |
| Dossier `SeaV` sans élagage (tous les modules Qt) | 573 Mo |
| Dossier `SeaV` élagué (livré) | **322 Mo** (−251 Mo, −44 %) |
| `SeaV-v0.1.0-win64.zip` | 135,5 Mo |
| `SeaV-v0.1.0-setup.exe` (LZMA) | 95,0 Mo |
| Temps de construction complète (PyInstaller, tests, archive, installeur) | environ 140 s |
| Autotest de l'exécutable construit | quelques secondes ; 2 PDF imprimés |

Élagage (`packaging/seav.spec`) : modules Qt jamais importés (3D, graphiques, multimédia, capteurs, QML étendu…),
fichiers de développement de Chromium (`*.debug.*`, `qtwebengine_devtools_resources.pak`), rendu OpenGL logiciel
(`opengl32sw.dll`), traductions autres que le français, fichiers de langues de Chromium autres que `en-US` et `fr`,
dossier `qml`. **Qt6Quick et Qt6Qml restent** : `Qt6WebEngineCore.dll` les importe (table d'import lue avec `pefile`) ;
un premier essai sans eux a échoué à l'autotest, ce qui prouve que l'autotest protège l'élagage. `SEAV_NO_PRUNE=1`
désactive l'élagage (mesure seulement). Le gros du poids restant est Chromium (`Qt6WebEngineCore.dll`, 204 Mo).

## Vérifié sur l'exécutable construit (2026-12-19)

- `SeaV.exe --self-test` depuis le dossier, depuis l'archive décompressée dans un dossier à espaces et accents,
  sans Python dans le `PATH`, avec `SEAV_HOME` sur un dossier temporaire : code 0, deux PDF d'une page.
- Lancement réel de la fenêtre (bureau Windows, pas hors écran) pendant 9 s : titre correct, fermeture propre par
  `CloseMainWindow` (code 0), aucun `SeaV` ni `QtWebEngineProcess` restant, dossier de travail jetable créé.
- Installeur : installation silencieuse (`/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER`) dans un dossier à espaces
  et accents, sans droits d'administrateur ; autotest de l'application installée ; désinstallation silencieuse : fichiers
  et entrée du registre retirés, raccourci du menu Démarrer retiré, dossier `Documents\SeaV` présent avant et après.
- Fichiers de départ : aucune occurrence du nom, de l'adresse, du téléphone ni du compte de l'auteur (comparaison
  programmatique avec son jeu privé, hors dépôt). Une seule occurrence dans les tests : la liste de mots interdits de
  `tests/test_starter.py` (qui relit `demo/`) contient des éléments de son identité (voir « Ce qui reste à l'auteur »).

## Installeur

`packaging/seav.iss` : utilisateur courant seulement (`PrivilegesRequired=lowest`, pas de boîte d'élévation),
installation dans `%LOCALAPPDATA%\Programs\SeaV`, raccourci du menu Démarrer (et du bureau, décoché), aucune clé de
registre hors la désinstallation, aucun démarrage automatique. **La désinstallation ne supprime jamais
`Documents\SeaV`** (dossier « Documents » tel que Windows le connaît, OneDrive compris) sauf si l'utilisateur répond
« Oui » à une question dont le défaut est « Non » ; une désinstallation silencieuse (celle du Launcher) le garde toujours.
Une mise à jour supprime seulement `{app}\_internal`, jamais le dossier de travail. Non testé : la réponse « Oui » à la
question (le dialogue n'a pas été manipulé), et une mise à jour par-dessus une version plus ancienne (il n'y en a pas).

## Licences

`THIRD_PARTY_NOTICES.md` (livré dans le dossier) et `licenses\` : Python, PyInstaller (exception du bootloader), Jinja2,
MarkupSafe, PyYAML, pypdf, Chakra Petch (OFL), LGPL v3 et GPL v3, les SBOM des paquets PySide6 et `INVENTAIRE.txt` généré.
Les paquets PySide6 de PyPI ne livrent **pas** le texte LGPL (seulement la licence commerciale Qt) : il vient de
`packaging/licenses/`. **Lacune** : les crédits de Chromium (composants tiers de Qt WebEngine) ne sont dans aucun paquet
installé ; seul un renvoi vers la documentation de Qt est fourni. À combler avant une distribution publique.

## Ce qui reste à l'auteur

| Sujet | État | À décider ou faire |
| --- | --- | --- |
| **Nom** | « SeaV » provisoire | Nom définitif, puis le répercuter : fenêtre, dossier `Documents\SeaV` (migrer ou garder en repli), exécutable, `release.json`, `.iss` (garder l'`AppId`), dépôt |
| **Logo et icône** | Logo définitif reçu le 2026-12-28 | Rien ; l'`.ico` se régénère seul à la construction |
| **Licence** | MIT + illustrations réservées, copié de CoralPick | Confirmer, et le statut public ou privé du dépôt |
| **Signature, SmartScreen** | Non signé (reporté, comme les autres applications ReefKit) | Un exécutable de 300 Mo non signé déclenchera l'avertissement SmartScreen |
| **Release GitHub** | Préparée le 2026-12-30 : `CHANGELOG.md` écrit, `packaging/release.json` à jour (dépôt `AoHaneX/seav`) ; **rien n'est créé ni publié** | Créer le dépôt, construire (`scripts/build_windows.ps1`), brouillon de release avec les trois fichiers de `release\`, vérifier puis publier (note de chantier de la suite ReefKit du 2026-12-30) |
| **Catalogue** | Pas d'entrée dans le catalogue public de ReefKit | À décider avec la diffusion ; le connecteur ReefKit Tools (`seav_*`) est un dépôt à part |
| **Crédits Chromium** | Renvoi seulement | Produire l'inventaire complet depuis le code source de Qt WebEngine |
| **Test des tests** | Les mots personnels du garde-fou de `tests/test_starter.py` sont dans `tests/private-terms.txt`, ignoré par Git (2026-12-30) | Rien ; sans ce fichier le garde-fou se limite aux mots génériques |
| **CI** | Pas de `.github/workflows/` : les contrôles se lancent à la main (`scripts/check.ps1`, `scripts/security.ps1`) et la release se construit en local | À copier de SardiPing (`checks.yml`, `release.yml`) une fois le dépôt créé ; Qt WebEngine imprime-t-il les PDF sur un exécuteur GitHub ? non vérifié |
| **Recette manuelle** | Jamais faite | Voir ci-dessous |

### Recette manuelle à faire sur un vrai bureau Windows 11

1. Installer `SeaV-v0.1.0-setup.exe` (SmartScreen : « Informations complémentaires », « Exécuter quand même »).
2. Lancer, parcourir les cinq espaces, ouvrir l'**Aperçu** (le lecteur PDF intégré de Chromium n'a été vérifié qu'hors
   écran dans les tests, pas sur l'exécutable construit) et exporter les deux PDF.
3. Avec **Documents redirigé vers OneDrive** : vérifier que `Documents\SeaV` est créé à l'endroit que l'Explorateur
   montre comme « Documents », avec des chemins à accents, et qu'OneDrive ne bloque pas l'écriture (protection contre les
   ransomwares : le message d'erreur de lancement le dit).
4. Machine sans carte graphique dédiée, écran à forte mise à l'échelle (150 %, 200 %) : lisibilité, PDF identiques.
5. Désinstaller, répondre « Non » puis refaire avec « Oui » : seul « Oui » supprime le dossier de travail.
6. Antivirus : vérifier qu'il ne met pas `SeaV.exe` ou `QtWebEngineProcess.exe` en quarantaine.

## Données de l'utilisateur

- `Documents\SeaV\` (ou `SEAV_HOME`) : `profil.yaml`, `cvs/`, `styles/theme.css`, `backups/`, `output/`,
  `images/` (format 2). Hors du dossier d'installation, donc conservé lors des mises à jour.
- Aucune clé de registre, aucun démarrage automatique, aucun appel réseau : le moteur PDF refuse toute requête qui n'est
  pas locale (voir `decisions/0003`).
