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

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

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
    # Platform connectors are imported by name at runtime
    # (chattoon.core.streams.<platform>); without this the frozen app
    # reported "No module named 'chattoon.core.streams.youtube'" on Windows.
    *collect_submodules("chattoon"),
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
    ],
    noarchive=False,
)
# The PySide6 hook collects every Qt library, QML module and translation.
# Keep all Qt modules: QtWebEngineCore.dll chain-depends on several that
# ChatToon never imports directly (WebChannel, Positioning, Pdf...), and
# trimming them made the frozen app die on real Windows with DLL load
# failures. Only drop devtools resources and non-en/pt translations.
def _keep(dest: str) -> bool:
    path = dest.replace("\\", "/")
    if "qtwebengine_devtools_resources" in path:
        return False
    if "/translations/" in path:
        name = path.rsplit("/", 1)[-1]
        return "_en" in name or "_pt" in name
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
