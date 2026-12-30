"""Copy the licence texts and the inventory of the bundled components next to the Windows build.

Run with the Python of the build environment (scripts/build_windows.ps1 does it), so that the copied texts are those
of the exact versions embedded by PyInstaller:

    python packaging/collect_licenses.py dist/SeaV/licenses

What the Qt for Python wheels really ship is only a pointer to the commercial licence and SBOM files (listing the Qt
modules, not the third-party code inside Chromium): the SBOMs are copied as they are, the LGPL and GPL texts come from
packaging/licenses. The Chromium credits are NOT in the wheels: see THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import shutil
import sys
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
# Distribution name, licence file inside its metadata, name in the build.
PACKAGE_LICENSES = [
    ("pyinstaller", "COPYING.txt", "PyInstaller-COPYING.txt"),
    ("jinja2", "LICENSE.txt", "Jinja2-LICENSE.txt"),
    ("markupsafe", "LICENSE.txt", "MarkupSafe-LICENSE.txt"),
    ("pyyaml", "LICENSE", "PyYAML-LICENSE.txt"),
    ("pypdf", "LICENSE", "pypdf-LICENSE.txt"),
]
SBOM_DISTRIBUTIONS = ("PySide6-Essentials", "PySide6-Addons", "PySide6-WebEngine", "shiboken6")
INVENTORY = (
    "PySide6-Essentials",
    "PySide6-Addons",
    "PySide6-WebEngine",
    "shiboken6",
    "Jinja2",
    "MarkupSafe",
    "PyYAML",
    "pypdf",
    "pyinstaller",
)
FONT_LICENSE = ROOT / "src" / "seav" / "assets" / "licenses" / "chakra-petch-OFL.txt"


def dist_file(distribution: str, file_name: str) -> Path:
    # The first match is the package's own licence file, found by its short path inside dist-info.
    files = sorted(metadata.distribution(distribution).files or [], key=lambda entry: len(str(entry)))
    for entry in files:
        if entry.name == file_name and "dist-info" in str(entry):
            return Path(str(entry.locate()))
    raise FileNotFoundError(f"{file_name} introuvable dans les métadonnées de {distribution}")


def inventory() -> str:
    lines = ["Composants Python embarqués (versions de l'environnement de construction)", ""]
    for name in INVENTORY:
        meta = metadata.metadata(name)
        licence = meta.get("License-Expression") or meta.get("License") or "voir le texte fourni"
        lines.append(f"{meta['Name']} {meta['Version']} : {licence}")
    lines += ["", f"Python {sys.version.split()[0]} : licence PSF (Python-LICENSE.txt)"]
    return "\n".join(lines) + "\n"


def collect(destination: Path) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    sources = [(Path(sys.base_prefix) / "LICENSE.txt", "Python-LICENSE.txt")]
    sources += [(dist_file(name, file_name), target) for name, file_name, target in PACKAGE_LICENSES]
    sources += [(path, path.name) for path in sorted((HERE / "licenses").glob("*.txt"))]
    sources.append((FONT_LICENSE, "ChakraPetch-OFL.txt"))
    for name in SBOM_DISTRIBUTIONS:
        for entry in metadata.distribution(name).files or []:
            if "sboms" in entry.parts and entry.name.endswith(".cdx.json"):
                sources.append((Path(str(entry.locate())), f"sbom/{entry.name}"))
    written = []
    for source, target in sources:
        if not source.is_file():
            raise FileNotFoundError(f"Licence introuvable : {source}")
        (destination / target).parent.mkdir(parents=True, exist_ok=True)
        written.append(Path(shutil.copyfile(source, destination / target)))
    (destination / "INVENTAIRE.txt").write_text(inventory(), encoding="utf-8")
    return written


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage : python collect_licenses.py <dossier de destination>")
    for path in collect(Path(sys.argv[1])):
        print(path.name)
