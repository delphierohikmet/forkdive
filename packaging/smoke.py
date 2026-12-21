"""Paketlenmiş uygulamayı gerçekten çalıştır: denetim, çekirdek, motor, boru, ses çözücü. CI'da çalışır; ayrı veri klasörü kullanır.

Ses denemesi küçük bir modelle yapılır; tanıma kalitesini değil, zincirin uçtan uca çalıştığını gösterir.
"""
import json, os, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIN, MAC = sys.platform == "win32", sys.platform == "darwin"
APP = ROOT / "packaging/build/app"
EXE = APP / ("forkdive/forkdive-core.exe" if WIN else "Forkdive.app/Contents/MacOS/forkdive" if MAC else "forkdive/forkdive")
ENGINE = EXE.with_name("forkdive-engine.exe") if WIN else EXE
data = tempfile.mkdtemp()
os.environ.update(APPDATA=data, LOCALAPPDATA=data, XDG_CONFIG_HOME=data, XDG_DATA_HOME=data, HOME=data, FORKDIVE_PIPE=f"smoke{os.getpid()}")
if not WIN: os.environ["QT_QPA_PLATFORM"] = "offscreen"

r = subprocess.run([ENGINE, "--check"], capture_output=True, text=True, encoding="utf8", timeout=120)
print(r.stdout, r.stderr[-3000:], flush=True); assert r.returncode == 0, r.returncode

speech = next(p for p in APP.rglob("forkdive-speech*") if p.is_file() and p.suffix in ("", ".exe"))
model = Path(data) / "tiny.bin"
urllib.request.urlretrieve("https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny-q5_1.bin", model)
pcm = bytes(32000)
r = subprocess.run([speech, model, "--cpu"], input=struct.pack("<I", len(pcm)) + pcm, capture_output=True, timeout=300, cwd=speech.parent)
assert r.returncode == 0 and len(r.stdout) >= 4, (r.returncode, r.stderr[-500:])
print("speech worker answered", len(r.stdout) - 4, "bytes")

sys.path.insert(0, str(ROOT / "desktop"))
from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalSocket
app = QCoreApplication([])
core = subprocess.Popen([EXE, "--core"])
try:
    end, sock = time.monotonic() + 60, None
    while time.monotonic() < end:
        assert core.poll() is None, f"core exited with {core.returncode}"
        s = QLocalSocket(); s.connectToServer(os.environ["FORKDIVE_PIPE"])
        if s.waitForConnected(500): sock = s; break
        time.sleep(0.3)
    assert sock, "the core did not open its pipe"
    seen, buf = set(), b""
    while time.monotonic() < end and not {"ui", "settings"} <= seen:
        sock.waitForReadyRead(500); buf += bytes(sock.readAll())
        *lines, buf = buf.split(b"\n")
        seen |= {json.loads(x)["t"] for x in lines if x}
    assert {"ui", "settings"} <= seen, seen
    time.sleep(3); assert core.poll() is None, "the core stopped"
    sock.write(b'{"c":"quit"}\n'); sock.flush(); sock.waitForBytesWritten(1000)
    code = core.wait(20)
    assert code == 0, f"core exit code {code}"
    print("core and engine ran and closed cleanly")
finally:
    if core.poll() is None: core.kill()
log = next(Path(data).rglob("engine.log"), None)
if log: print("engine.log:", log.read_text("utf8", "replace")[-2000:] or "(empty)")
