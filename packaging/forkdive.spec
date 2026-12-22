# pyinstaller packaging/forkdive.spec   (run from the repository root, after packaging/build.py speech)
import os, sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

root = Path(SPECPATH).parent
desktop = root / "desktop"
sys.path.insert(0, str(desktop))
import runtime

win, mac = sys.platform == "win32", sys.platform == "darwin"
names = [p.stem for p in desktop.glob("*.py")]
osal = {"win32": ["win", "wintabs"], "darwin": ["mac"], "linux": ["linux", "wayland", "x11", "keysyms"]}[sys.platform]
hidden = names + ["osal"] + ["osal." + n for n in osal] + ["freefall.providers.chatgpt", "freefall.audio.vad", "freefall.audio.utterance"]
datas = [(str(desktop / "assets"), "assets"), (str(desktop / "lang"), "lang"), (str(desktop / "FREEFALL-LICENSE"), "."), (str(root / "LICENSE"), "."), *collect_data_files("certifi")]
if not win:
    hidden += ["qtui"]
    datas += [(str(p), str(p.parent.relative_to(desktop))) for p in (desktop / "qtui").rglob("*") if p.is_file() and p.suffix not in (".py", ".pyc")]
binaries = [(str(p), "speech") for p in (root / "packaging" / "build" / "speech").iterdir()]
if sys.platform == "linux": binaries.append((os.environ["PORTAUDIO"], "."))

a = Analysis([str(desktop / "forkdive.py")], pathex=[str(desktop)], hiddenimports=hidden, datas=datas, binaries=binaries,
             hooksconfig={"gstreamer": {"include_plugins": ["coreelements", "app", "videoconvertscale", "pipewire"]}},
             excludes=["tkinter", "numpy", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtPdf"])
# the system's own PipeWire library must match its plugins and daemon
a.binaries = [b for b in a.binaries if not Path(b[0]).name.startswith("libpipewire-0.3")]
pyz = PYZ(a.pure)
icon = str(desktop / "assets" / "Forkdive.ico") if win else None
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="forkdive-core" if win else "forkdive", console=not (win or mac), icon=icon)
parts = [exe]
if win: parts.append(EXE(pyz, a.scripts, exclude_binaries=True, name="forkdive-engine", console=True, icon=icon))
coll = COLLECT(*parts, a.binaries, a.datas, name="forkdive")
if mac:
    BUNDLE(coll, name="Forkdive.app", icon=str(root / "packaging" / "build" / "forkdive.icns"), bundle_identifier="dev.zers.forkdive",
           version=runtime.VERSION, info_plist={
               "LSUIElement": True, "LSMinimumSystemVersion": "14.0", "NSHighResolutionCapable": True,
               "NSMicrophoneUsageDescription": "Forkdive uses the microphone to turn what you say into text on this Mac.",
               "NSScreenCaptureUsageDescription": "Forkdive looks at the screen to do what you ask.",
               "NSAppleEventsUsageDescription": "Forkdive opens and uses the apps you ask for."})
