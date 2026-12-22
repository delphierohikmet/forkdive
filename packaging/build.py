"""Forkdive paketleri. Kullanım: python packaging/build.py speech|app|package   (depo kökünden, sırayla)

Windows: dist-app/Forkdive-windows-x64.exe · macOS: …-macos-arm64.dmg · Linux: …-linux-x86_64.AppImage ve .deb
"""
import os, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD, OUT = ROOT / "packaging" / "build", ROOT / "dist-app"
sys.path.insert(0, str(ROOT / "desktop"))
import runtime

WIN, MAC, V = sys.platform == "win32", sys.platform == "darwin", runtime.VERSION


def run(*args, **kw):
    print("+", *args, flush=True); subprocess.run([str(a) for a in args], check=True, cwd=kw.pop("cwd", ROOT), **kw)


def speech():
    """whisper.cpp çözücüsünü ve yanında duracak kitaplıkları derle."""
    work, out = BUILD / "cmake", BUILD / "speech"
    run("cmake", "-S", "desktop", "-B", work, "-DCMAKE_BUILD_TYPE=Release", *(["-DCMAKE_OSX_DEPLOYMENT_TARGET=14.0"] if MAC else []))
    run("cmake", "--build", work, "--config", "Release", "--parallel", str(os.cpu_count()), *(["--target", "forkdive-speech"] if MAC else []))
    shutil.rmtree(out, ignore_errors=True); out.mkdir(parents=True)
    for p in (work / "bin").iterdir():
        if p.is_file() and (p.name.startswith("forkdive-speech") and p.suffix in ("", ".exe") or p.suffix == ".dll" or ".so" in p.name):
            shutil.copy2(p, out / p.name)               # bağlantılar dosya olarak kopyalanır
    run(out / ("forkdive-speech" + runtime.EXE), "--probe")


def app():
    if MAC:
        icons = BUILD / "forkdive.iconset"; shutil.rmtree(icons, ignore_errors=True); icons.mkdir(parents=True)
        for n in (16, 32, 128, 256, 512):
            for k in (1, 2):
                run("sips", "-z", n * k, n * k, "desktop/assets/forkdive.png", "--out", icons / f"icon_{n}x{n}{'@2x' if k == 2 else ''}.png", stdout=subprocess.DEVNULL)
        run("iconutil", "-c", "icns", icons, "-o", BUILD / "forkdive.icns")
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--distpath", BUILD / "app", "--workpath", BUILD / "work", "packaging/forkdive.spec")
    if WIN: run("dotnet", "publish", "ui-winui/ForkdiveUI.csproj", "-c", "Release", "-r", "win-x64", "-o", BUILD / "ui", "-v", "q", "--nologo")


def package():
    OUT.mkdir(exist_ok=True)
    (windows if WIN else mac if MAC else linux)()


def windows():
    iscc = shutil.which("ISCC") or r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    run(iscc, "/Q", f"/DVersion={V}", f"/O{OUT}", "packaging/windows.iss")


def mac():
    app_, stage = BUILD / "app" / "Forkdive.app", BUILD / "dmg"
    run("codesign", "--force", "--deep", "--sign", "-", app_)     # Apple hesabı yok: yerel imza
    run("codesign", "--verify", "--deep", "--strict", app_)
    shutil.rmtree(stage, ignore_errors=True); stage.mkdir()
    run("ditto", app_, stage / "Forkdive.app"); (stage / "Applications").symlink_to("/Applications")
    run("hdiutil", "create", "-volname", "Forkdive", "-srcfolder", stage, "-ov", "-format", "UDZO", OUT / f"Forkdive-macos-arm64.dmg")


DESKTOP = """[Desktop Entry]
Type=Application
Name=Forkdive
Comment=Talk to your computer and let it do the clicking
Comment[tr]=Bilgisayarınla konuş, tıklamayı o yapsın
Exec=forkdive
Icon=dev.zers.forkdive
Categories=Utility;
StartupNotify=false
"""


def linux():
    name = "dev.zers.forkdive"
    tree = BUILD / "deb"; shutil.rmtree(tree, ignore_errors=True)
    lib, share = tree / "opt/forkdive", tree / "usr/share"
    shutil.copytree(BUILD / "app" / "forkdive", lib, symlinks=True)
    for d in ("DEBIAN", "usr/bin", "usr/share/applications", "usr/share/icons/hicolor/512x512/apps", "usr/share/doc/forkdive"): (tree / d).mkdir(parents=True, exist_ok=True)
    (tree / "usr/bin/forkdive").symlink_to("/opt/forkdive/forkdive")
    (share / f"applications/{name}.desktop").write_text(DESKTOP, "utf8")
    shutil.copy(ROOT / "packaging/forkdive-512.png", share / f"icons/hicolor/512x512/apps/{name}.png")
    shutil.copy(ROOT / "LICENSE", share / "doc/forkdive/copyright")
    size = sum(p.stat().st_size for p in lib.rglob("*") if p.is_file()) // 1024
    (tree / "DEBIAN/control").write_text(f"""Package: forkdive
Version: {V}
Architecture: amd64
Maintainer: zers <noreply@zers.dev>
Installed-Size: {size}
Depends: {(ROOT / 'packaging/deb-depends.txt').read_text().strip()}
Section: utils
Priority: optional
Homepage: https://forkdive.zers.dev
Description: Voice agent that sees the screen and works the mouse and keyboard
 Hold a key, say what you want, and Forkdive opens apps, types and clicks.
 It uses your own Codex CLI or Claude Code sign-in.
""", "utf8")
    run("dpkg-deb", "--root-owner-group", "-Zxz", "--build", tree, OUT / f"Forkdive-linux-x86_64.deb")

    image = BUILD / "AppDir"; shutil.rmtree(image, ignore_errors=True)
    shutil.copytree(lib, image / "opt/forkdive", symlinks=True)
    (image / "AppRun").write_text('#!/bin/sh\nexec "${APPDIR:-$(dirname "$(readlink -f "$0")")}/opt/forkdive/forkdive" "$@"\n'); (image / "AppRun").chmod(0o755)
    (image / f"{name}.desktop").write_text(DESKTOP, "utf8"); shutil.copy(ROOT / "packaging/forkdive-512.png", image / f"{name}.png")
    run(os.environ.get("APPIMAGETOOL", "appimagetool"), "--appimage-extract-and-run", image, OUT / f"Forkdive-linux-x86_64.AppImage", env={**os.environ, "ARCH": "x86_64"})


if __name__ == "__main__":
    {"speech": speech, "app": app, "package": package}[sys.argv[1]]()
