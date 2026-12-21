"""Kullanıcı verisinin klasörü (settings.json, session.json, apps.json) ve indirilen ses modelinin yeri.

Windows: %APPDATA%\\Forkdive · macOS: ~/Library/Application Support/Forkdive · Linux: ~/.config/forkdive

Uygulamanın eski adı Freedive idi. Yeni klasör yoksa eskisinin içeriği bir kez kopyalanır; eskisine dokunulmaz.
Çekirdek ve motor ayrı Python'larda, aynı anda açılabilir: kopya yan klasörde hazırlanır ve tek adımda yerine konur.
Yalnızca standart kütüphane kullanır.
"""
import os, shutil, sys, time
from pathlib import Path


def folder():
    if sys.platform == "darwin": return Path.home() / "Library/Application Support/Forkdive"
    if sys.platform != "win32": return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "forkdive"
    base = Path(os.environ.get("APPDATA", str(Path.home())))
    new, old = base / "Forkdive", base / "Freedive"
    tmp = base / f"Forkdive.{os.getpid()}.tmp"
    for _ in range(5):                               # eski uygulama o an yazıyor olabilir
        if new.exists() or not old.is_dir(): break
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            shutil.copytree(old, tmp, ignore=shutil.ignore_patterns("*.tmp", "engine.log"))
            os.rename(tmp, new)                      # Windows'ta hedef varsa hata verir: öbür süreç önce bitirmiş
        except OSError:
            if not new.exists(): time.sleep(0.1)
    shutil.rmtree(tmp, ignore_errors=True)
    return new


def models():
    if sys.platform == "win32": return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Forkdive" / "models"
    if sys.platform == "darwin": return folder() / "models"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "forkdive" / "models"


DIR = folder()
MODELS = models()
