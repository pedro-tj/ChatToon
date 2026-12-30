# PyInstaller spec for the Windows build (docs/windows.md).
#
# Folder ("onedir") build, not onefile: Qt/QML + QtWebEngine + a 63 MB voice
# model start faster and fail less from a folder, and the person can see (and
# replace) the voice files. The release is the whole dist/ChatToon folder,
# zipped; ChatToon.exe inside it is the program.
#
# Build (on Windows, from the repository root):
#   python packaging/windows/fetch_voice.py
#   pyinstaller packaging/windows/chattoon.spec --noconfirm
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH).resolve().parents[1]
VOICES = ROOT / "build" / "voices" / "piper"
if not (VOICES / "pt_BR-faber-medium.onnx").exists():
    raise SystemExit("Bundled voice missing: run `python packaging/windows/fetch_voice.py` first.")

datas = [
    # Runtime files the app loads by path (gui/app.py, core/overlay_server.py):
    # keep the same layout as the package so __file__-relative paths just work.
    (str(ROOT / "chattoon" / "gui" / "qml"), "chattoon/gui/qml"),
    (str(ROOT / "chattoon" / "web"), "chattoon/web"),
    (str(ROOT / "chattoon" / "i18n"), "chattoon/i18n"),
    # The bundled Piper voice (found through sys._MEIPASS/voices/piper).
    (str(VOICES), "voices/piper"),
    (str(ROOT / "LICENSE"), "."),
]
# piper-tts ships espeak-ng phoneme data it loads by path.
datas += collect_data_files("piper_tts")

binaries = collect_dynamic_libs("onnxruntime")

hiddenimports = [
    "PySide6.QtWebEngineQuick",  # imported lazily in gui/app.py
    "piper_tts",
    "onnxruntime",
]

a = Analysis(
    [str(ROOT / "packaging" / "windows" / "chattoon_entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=[
        "tkinter",
        # Linux-only optional keyring; Windows falls back to the private file.
        "gi",
        # Qt modules ChatToon never imports (the PySide6 hook would collect
        # them all: hundreds of MB the streamer would download for nothing).
        "PySide6.Qt3DAnimation", "PySide6.Qt3DCore", "PySide6.Qt3DExtras",
        "PySide6.Qt3DInput", "PySide6.Qt3DLogic", "PySide6.Qt3DQuick",
        "PySide6.Qt3DQuickAnimation", "PySide6.Qt3DQuickExtras",
        "PySide6.Qt3DQuickInput", "PySide6.Qt3DQuickLogic",
        "PySide6.Qt3DQuickRender", "PySide6.Qt3DQuickScene2D",
        "PySide6.Qt3DQuickScene3D", "PySide6.Qt3DRender",
        "PySide6.QtBluetooth", "PySide6.QtCharts", "PySide6.QtChartsQml",
        "PySide6.QtDataVisualization", "PySide6.QtDataVisualizationQml",
        "PySide6.QtGraphs", "PySide6.QtGraphsWidgets", "PySide6.QtHelp",
        "PySide6.QtLocation", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
        "PySide6.QtNfc", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
        "PySide6.QtPositioning", "PySide6.QtPrintSupport", "PySide6.QtQuick3D",
        "PySide6.QtQuick3DAssetImport", "PySide6.QtQuick3DAssetUtils",
        "PySide6.QtQuick3DEffects", "PySide6.QtQuick3DHelpers",
        "PySide6.QtQuick3DHelpersImpl", "PySide6.QtQuick3DIblBaker",
        "PySide6.QtQuick3DParticleEffects", "PySide6.QtQuick3DParticles",
        "PySide6.QtQuick3DPhysics", "PySide6.QtQuick3DPhysicsHelpers",
        "PySide6.QtQuick3DRuntimeRender", "PySide6.QtQuick3DSpatialAudio",
        "PySide6.QtQuick3DUtils", "PySide6.QtQuick3DXr",
        "PySide6.QtRemoteObjects", "PySide6.QtScxml", "PySide6.QtSensors",
        "PySide6.QtSerialBus", "PySide6.QtSerialPort", "PySide6.QtSpatialAudio",
        "PySide6.QtSql", "PySide6.QtStateMachine", "PySide6.QtTest",
        "PySide6.QtTextToSpeech", "PySide6.QtWebChannel", "PySide6.QtWebSockets",
        "PySide6.QtWebView",
    ],
    noarchive=False,
)
# The PySide6 hook collects every Qt library, QML module and translation.
# Drop what ChatToon never loads (unused Qt modules above, devtools resources,
# translations other than English/Portuguese) so the download stays sane.
_UNUSED_QT = ("3D", "Bluetooth", "Charts", "DataVisualization", "Graphs", "Help",
              "Location", "Multimedia", "Nfc", "Pdf", "Positioning", "PrintSupport",
              "Quick3D", "RemoteObjects", "Scxml", "Sensors", "SerialBus",
              "SerialPort", "SpatialAudio", "Sql", "StateMachine", "Test",
              "TextToSpeech", "WebChannel", "WebSockets", "WebView", "OpenGLWidgets")


def _keep(dest: str) -> bool:
    path = dest.replace("\\", "/")
    if "qtwebengine_devtools_resources" in path:
        return False
    if "/translations/" in path:
        name = path.rsplit("/", 1)[-1]
        return "_en" in name or "_pt" in name
    base = path.rsplit("/", 1)[-1]
    for module in _UNUSED_QT:
        if base.startswith((f"libQt6{module}", f"Qt6{module}", f"Qt{module}.")) \
                or f"/qml/Qt{module}/" in path or f"/qml/Qt{module}." in path:
            return False
    return True


a.binaries = [item for item in a.binaries if _keep(item[0])]
a.datas = [item for item in a.datas if _keep(item[0])]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ChatToon",
    debug=False,
    strip=False,
    upx=False,  # UPX on Qt/onnxruntime binaries causes more trouble than it saves
    console=False,  # windowed app; `ChatToon.exe doctor` still prints when run from a terminal
    icon=str(ROOT / "packaging" / "windows" / "chattoon.ico")
    if (ROOT / "packaging" / "windows" / "chattoon.ico").exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="ChatToon",
)
