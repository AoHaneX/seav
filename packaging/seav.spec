# PyInstaller recipe for the Windows build: one folder, no console window.
# Run it through scripts/build_windows.ps1, which also tests and archives the result.
#
# SEAV_NO_PRUNE=1 keeps every Qt module and translation: only used to measure what the pruning saves.

import importlib.util
import os
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

ROOT = Path(SPECPATH).parent
SOURCE = ROOT / "src" / "seav"
VERSION = re.search(r'__version__ = "([^"]+)"', (SOURCE / "__init__.py").read_text(encoding="utf-8"))[1]
NUMBERS = tuple(int(part) for part in VERSION.split(".")) + (0,)
PRUNE = not os.environ.get("SEAV_NO_PRUNE")

# The executable icon is built from the committed mascot PNG at build time (no binary copy in the repository).
_spec = importlib.util.spec_from_file_location("make_icons", ROOT / "scripts" / "make_icons.py")
_icons = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_icons)
ICON = _icons.make_ico(Path(workpath) / "seav.ico")

VERSION_INFO = VSVersionInfo(
    ffi=FixedFileInfo(filevers=NUMBERS, prodvers=NUMBERS),
    kids=[
        StringFileInfo(
            [
                StringTable(
                    "040C04B0",
                    [
                        StringStruct("CompanyName", "BlueShrimp"),
                        StringStruct("FileDescription", "SeaV"),
                        StringStruct("FileVersion", VERSION),
                        StringStruct("InternalName", "SeaV"),
                        StringStruct("LegalCopyright", "Code MIT · illustrations : tous droits réservés"),
                        StringStruct("OriginalFilename", "SeaV.exe"),
                        StringStruct("ProductName", "SeaV"),
                        StringStruct("ProductVersion", VERSION),
                    ],
                )
            ]
        ),
        VarFileInfo([VarStruct("Translation", [0x040C, 1200])]),
    ],
)

# Qt modules that SeaV never imports (and that Qt WebEngine does not load): no Quick / QML / 3D / charts /
# multimedia / sensors... Qt WebEngine's own dependencies (Network, WebChannel, Positioning, OpenGL, PrintSupport...)
# are NOT listed here: PyInstaller follows them from Qt6WebEngineCore.dll.
UNUSED_QT = [
    f"PySide6.{name}"
    for name in (
        "Qt3DAnimation Qt3DCore Qt3DExtras Qt3DInput Qt3DLogic Qt3DRender QtBluetooth QtCharts QtConcurrent QtDBus "
        "QtDataVisualization QtDesigner QtGraphs QtGraphsWidgets QtHelp QtHttpServer QtLocation QtMultimedia "
        "QtMultimediaWidgets QtNetworkAuth QtNfc QtPdf QtPdfWidgets QtQuick3D QtQuickControls2 "
        "QtQuickTest QtRemoteObjects QtScxml QtSensors QtSerialBus QtSerialPort QtSpatialAudio "
        "QtSql QtStateMachine QtSvgWidgets QtTest QtTextToSpeech QtUiTools QtVirtualKeyboard QtWebEngineQuick "
        "QtWebSockets QtWebView QtXml"
    ).split()
]
analysis = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=collect_data_files("seav", excludes=["**/__pycache__/**"]),
    excludes=["tkinter", "PIL", "unittest", "pydoc_data"] + (UNUSED_QT if PRUNE else []),
    noarchive=False,
)

# Qt libraries and data that nothing in the app, nor Qt WebEngine's printing, loads (checked by the self-test and the
# smoke test of the built folder): the software OpenGL renderer and the Chromium developer tools. Qt6Quick and
# Qt6Qml stay: Qt6WebEngineCore.dll links them (found with the import table; the self-test fails without them).
UNUSED_FILES = {
    "opengl32sw.dll",
    "qtwebengine_devtools_resources.pak",
}
# Qt Quick add-ons that Qt6WebEngineCore does not link (only Qt6Quick, Qt6Qml*, Qt6QuickWidgets are kept).
UNUSED_PREFIXES = (
    "Qt6Pdf", "Qt63D", "Qt6Multimedia", "Qt6Charts", "Qt6Designer", "Qt6Help", "Qt6Quick3D", "Qt6QuickControls2",
    "Qt6QuickDialogs2", "Qt6QuickTest", "Qt6QuickTimeline", "Qt6QuickParticles", "Qt6QuickEffects",
    "Qt6QuickShapes", "Qt6QuickTemplates2", "Qt6QuickNativeStyle", "Qt6QuickLayouts", "Qt6Graphs",
    "Qt6DataVisualization", "Qt6Location", "Qt6Labs", "Qt6ShaderTools", "Qt6QmlXmlListModel", "Qt6QmlDesignSupport",
    "Qt6QmlLocalStorage", "Qt6PositioningQuick", "QtOpenGL.pyd",
)
KEEP_LOCALES = {"en-US.pak", "fr.pak"}  # Chromium's own locale files; the interface is in French
if PRUNE:
    analysis.binaries = [
        e for e in analysis.binaries
        if Path(e[0]).name not in UNUSED_FILES and not Path(e[0]).name.startswith(UNUSED_PREFIXES)
    ]
    kept = []
    for entry in analysis.datas:
        path = Path(entry[0])
        if path.name in UNUSED_FILES or ".debug." in path.name:  # developer-only copies of Chromium's resources
            continue
        if "qml" in path.parts and "PySide6" in path.parts:  # QML plugins: the widgets interface has no QML
            continue
        if path.parent.name == "qtwebengine_locales" and path.name not in KEEP_LOCALES:
            continue
        # Qt's own translations (the "translations" folder): French only; QtWebEngine's locales are handled above.
        if path.parent.name == "translations" and not path.name.endswith("_fr.qm"):
            continue
        kept.append(entry)
    analysis.datas = kept

pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="SeaV",
    console=False,
    icon=str(ICON),
    version=VERSION_INFO,
    upx=False,
)
COLLECT(exe, analysis.binaries, analysis.datas, name="SeaV", upx=False)
