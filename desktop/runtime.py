"""Forkdive'ın kendisi nerede ve nasıl çalışıyor: paketlenmiş uygulama ya da kaynak klasörü. Yalnızca standart kütüphane."""
import os, sys
from pathlib import Path

VERSION = "1.0.0"  # x-release-please-version
FROZEN = bool(getattr(sys, "frozen", False))
HERE = Path(__file__).resolve().parent
EXE = ".exe" if sys.platform == "win32" else ""


def command(mode):
    """Kendi süreçlerimizden birini (--core, --engine) başlatan komut."""
    if not FROZEN:
        return [sys.executable, "-B", str(HERE / "forkdive.py"), mode]
    exe = Path(sys.executable)
    if sys.platform == "win32" and mode == "--engine":       # penceresiz exe'nin stdin/stdout'u olmaz
        exe = exe.with_name("forkdive-engine.exe")
    return [str(exe), mode]


def speech_bin():
    if os.environ.get("FORKDIVE_SPEECH"): return Path(os.environ["FORKDIVE_SPEECH"])
    root = Path(getattr(sys, "_MEIPASS", HERE)) if FROZEN else HERE.parent / "packaging" / "build"
    return root / "speech" / ("forkdive-speech" + EXE)


def prepare():
    """Süreç başında bir kez: başlattığımız programlar (codex, claude, tarayıcı) temiz bir ortam görsün."""
    if FROZEN and sys.platform == "linux":                   # paketin kütüphaneleri başka programlara sızmasın
        old = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        if old: os.environ["LD_LIBRARY_PATH"] = old
        else: os.environ.pop("LD_LIBRARY_PATH", None)
    if sys.platform != "win32":                              # menüden açılan uygulama kabuğun PATH'ini almaz
        home = Path.home()
        extra = [home / ".local/bin", home / ".claude/local", Path("/opt/homebrew/bin"), Path("/usr/local/bin"),
                 home / ".npm-global/bin", home / ".bun/bin", home / ".volta/bin",
                 *sorted(home.glob(".nvm/versions/node/*/bin"), reverse=True)]
        have = os.environ.get("PATH", "/usr/bin:/bin").split(":")
        os.environ["PATH"] = ":".join(have + [str(p) for p in extra if p.is_dir() and str(p) not in have])
