"""Kurulum dosyasını gerçekten kur, uygulamayı aç, arayüz ile çekirdeğin buluştuğunu gör, ekranın resmini çek. Yalnızca CI'da."""
import glob, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist-app"
WIN, MAC = sys.platform == "win32", sys.platform == "darwin"
if os.environ.get("CI") != "true": sys.exit("only for CI: installs the app on this computer")
one = lambda pattern: glob.glob(str(OUT / pattern))[0]
run = lambda *a, **k: (print("+", *a, flush=True), subprocess.run([str(x) for x in a], check=True, **k))[1]
os.environ.update(FORKDIVE_PIPE=f"installed{os.getpid()}", FORKDIVE_SHOW_IN_CAPTURE="1")

if WIN:
    run(one("*.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
    home = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Forkdive"
    exe, core = [home / "ui/forkdive-ui.exe"], home / "core/forkdive-core.exe"
    assert core.is_file()
elif MAC:
    mount = Path(tempfile.mkdtemp())
    run("hdiutil", "attach", "-nobrowse", "-mountpoint", mount, one("*.dmg"))
    run("ditto", mount / "Forkdive.app", "/Applications/Forkdive.app"); run("hdiutil", "detach", mount)
    exe = ["/Applications/Forkdive.app/Contents/MacOS/forkdive"]
else:
    run(one("*.AppImage"), "--appimage-extract-and-run", "--check") if os.access(one("*.AppImage"), os.X_OK) else sys.exit("AppImage is not executable")
    run("sudo", "apt-get", "install", "-yq", one("*.deb"))
    run("desktop-file-validate", "/usr/share/applications/dev.zers.forkdive.desktop")
    exe = ["/usr/bin/forkdive"]

app = subprocess.Popen([str(x) for x in exe])
sys.path.insert(0, str(ROOT / "desktop"))
from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalSocket
q = QCoreApplication([])
try:
    end, sock = time.monotonic() + 90, None
    while time.monotonic() < end and not sock:
        assert app.poll() is None, f"the interface exited with {app.returncode}"
        s = QLocalSocket(); s.connectToServer(os.environ["FORKDIVE_PIPE"])
        if s.waitForConnected(500): sock = s
        else: time.sleep(0.5)
    assert sock, "the interface did not start the core"
    time.sleep(8)
    assert app.poll() is None, "the interface stopped"
    shot = OUT.parent / "screenshot.png"
    if MAC: subprocess.run(["screencapture", "-x", str(shot)])
    else:
        import mss, mss.tools
        with mss.mss() as m: img = m.grab(m.monitors[0]); mss.tools.to_png(img.rgb, img.size, output=str(shot))
    sock.write(b'{"c":"quit"}\n'); sock.flush(); sock.waitForBytesWritten(1000)
    print("interface exit code", app.wait(25))
finally:
    if app.poll() is None: app.kill()
if WIN:
    run(home / "unins000.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES")
    for _ in range(40):
        if not core.exists(): break
        time.sleep(0.5)
    assert not core.exists(), "uninstall left files"
print("installed app works")
