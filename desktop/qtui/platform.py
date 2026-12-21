"""Cross-platform OS helpers for the Forkdive Qt interface.

Uses only Python stdlib and PySide6-Essentials. Every native call is guarded by
platform and Qt QPA backend checks so headless/offscreen runs remain safe.
"""
from __future__ import annotations

import ctypes
from functools import lru_cache
import os
from pathlib import Path
import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
MARK_SVG = ASSETS_DIR / "mark.svg"

_WDA_EXCLUDEFROMCAPTURE = 0x11
_SPI_GETCLIENTAREAANIMATION = 0x1042

# macOS NSWindow constants
_NS_WINDOW_COLLECTION_CAN_JOIN_ALL_SPACES = 1 << 0
_NS_WINDOW_COLLECTION_STATIONARY = 1 << 4
_NS_WINDOW_COLLECTION_IGNORES_CYCLE = 1 << 6
_NS_WINDOW_COLLECTION_FULL_SCREEN_AUXILIARY = 1 << 8
_NS_STATUS_WINDOW_LEVEL = 25
_NS_WINDOW_SHARING_NONE = 0


def is_wayland() -> bool:
    """Return True when running on Wayland where windows cannot self-position."""
    plat = (QGuiApplication.platformName() or "").lower()
    if plat.startswith("wayland"):
        return True
    if sys.platform.startswith("linux"):
        if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
            return True
        if os.environ.get("WAYLAND_DISPLAY"):
            return True
    return False


def _read_ini_key(path: Path, key: str) -> str | None:
    try:
        text = path.read_text("utf-8", errors="ignore")
    except OSError:
        return None
    target = key.lower()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";", "[")):
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip().lower() == target:
            return v.strip()
    return None


def _macos_reduce_motion() -> bool | None:
    try:
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        cf.CFStringCreateWithCString.restype = ctypes.c_void_p
        cf.CFPreferencesCopyAppValue.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        cf.CFPreferencesCopyAppValue.restype = ctypes.c_void_p
        cf.CFBooleanGetValue.argtypes = [ctypes.c_void_p]
        cf.CFBooleanGetValue.restype = ctypes.c_bool
        cf.CFGetTypeID.argtypes = [ctypes.c_void_p]
        cf.CFGetTypeID.restype = ctypes.c_ulong
        cf.CFBooleanGetTypeID.argtypes = []
        cf.CFBooleanGetTypeID.restype = ctypes.c_ulong
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        cf.CFRelease.restype = None

        utf8 = 0x08000100
        key = cf.CFStringCreateWithCString(None, b"reduceMotion", utf8)
        app = cf.CFStringCreateWithCString(None, b"com.apple.universalaccess", utf8)
        if not key or not app:
            if key:
                cf.CFRelease(key)
            if app:
                cf.CFRelease(app)
            return None
        try:
            val = cf.CFPreferencesCopyAppValue(key, app)
            if not val:
                return False
            try:
                if cf.CFGetTypeID(val) == cf.CFBooleanGetTypeID():
                    return bool(cf.CFBooleanGetValue(val))
                return None
            finally:
                cf.CFRelease(val)
        finally:
            cf.CFRelease(key)
            cf.CFRelease(app)
    except Exception:
        return None


def motion_allowed() -> bool:
    """Return False when the user requested reduced motion / disabled animations."""
    override = os.environ.get("FORKDIVE_REDUCED_MOTION")
    if override == "1":
        return False
    if override == "0":
        return True
    return _system_motion()


@lru_cache(maxsize=1)
def _system_motion() -> bool:
    # Read once: the animations ask on every frame.
    if sys.platform == "win32":
        try:
            enabled = ctypes.c_int(1)
            ok = ctypes.windll.user32.SystemParametersInfoW(
                _SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0
            )
            if ok:
                return bool(enabled.value)
        except Exception:
            pass
        return True

    if sys.platform == "darwin":
        reduced = _macos_reduce_motion()
        if reduced is not None:
            return not reduced
        return True

    if sys.platform.startswith("linux"):
        cfg_home = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
        for gtk_ver in ("gtk-4.0", "gtk-3.0"):
            val = _read_ini_key(cfg_home / gtk_ver / "settings.ini", "gtk-enable-animations")
            if val is not None and val.lower() in ("false", "0", "no"):
                return False
        kde_val = _read_ini_key(cfg_home / "kdeglobals", "AnimationDurationFactor")
        if kde_val is not None:
            try:
                if float(kde_val) <= 0.0:
                    return False
            except ValueError:
                pass
        return True

    return True


def system_font(
    *,
    pixel_size: int | None = None,
    point_size: float | None = None,
    weight: QFont.Weight | None = None,
) -> QFont:
    """Return Segoe UI Variable Text on Windows and the OS system font on Linux/macOS."""
    if sys.platform == "win32":
        font = QFont("Segoe UI Variable Text")
    else:
        font = QFont(QGuiApplication.font())
    if pixel_size is not None:
        font.setPixelSize(pixel_size)
    elif point_size is not None:
        font.setPointSizeF(point_size)
    if weight is not None:
        font.setWeight(weight)
    return font


def _configure_macos_overlay(win_id: int, *, click_through: bool, exclude_capture: bool) -> None:
    libobjc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    libobjc.sel_registerName.argtypes = [ctypes.c_char_p]
    libobjc.sel_registerName.restype = ctypes.c_void_p

    raw_send = ctypes.cast(libobjc.objc_msgSend, ctypes.c_void_p).value
    if not raw_send:
        return

    def call(obj: int, sel_name: bytes, restype, argtypes, *args):
        sel = libobjc.sel_registerName(sel_name)
        fn = ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes)(raw_send)
        return fn(ctypes.c_void_p(obj), sel, *args)

    nswindow = call(win_id, b"window", ctypes.c_void_p, ())
    if not nswindow:
        return

    behavior = (
        _NS_WINDOW_COLLECTION_CAN_JOIN_ALL_SPACES
        | _NS_WINDOW_COLLECTION_STATIONARY
        | _NS_WINDOW_COLLECTION_IGNORES_CYCLE
        | _NS_WINDOW_COLLECTION_FULL_SCREEN_AUXILIARY
    )
    call(nswindow, b"setCollectionBehavior:", None, (ctypes.c_ulong,), behavior)
    call(nswindow, b"setLevel:", None, (ctypes.c_long,), _NS_STATUS_WINDOW_LEVEL)
    call(nswindow, b"setHidesOnDeactivate:", None, (ctypes.c_bool,), False)
    if click_through:
        call(nswindow, b"setIgnoresMouseEvents:", None, (ctypes.c_bool,), True)
    if exclude_capture and os.environ.get("FORKDIVE_SHOW_IN_CAPTURE") != "1":
        call(nswindow, b"setSharingType:", None, (ctypes.c_ulong,), _NS_WINDOW_SHARING_NONE)


def configure_overlay(widget, *, click_through: bool = False, exclude_capture: bool = True) -> None:
    """Apply native overlay flags (capture exclusion, macOS full-screen & click-through)."""
    plat = (QGuiApplication.platformName() or "").lower()
    if plat == "offscreen":
        return

    if sys.platform == "win32" and plat == "windows":
        if exclude_capture and os.environ.get("FORKDIVE_SHOW_IN_CAPTURE") != "1":
            try:
                ctypes.windll.user32.SetWindowDisplayAffinity(
                    int(widget.winId()), _WDA_EXCLUDEFROMCAPTURE
                )
            except Exception:
                pass
        return

    if sys.platform == "darwin" and plat == "cocoa":
        try:
            _configure_macos_overlay(
                int(widget.winId()),
                click_through=click_through,
                exclude_capture=exclude_capture,
            )
        except Exception:
            pass


def load_mark_icon() -> QIcon:
    """Render ``assets/mark.svg`` into a multi-size ``QIcon``."""
    icon = QIcon()
    if not MARK_SVG.is_file():
        return icon
    renderer = QSvgRenderer(str(MARK_SVG))
    if not renderer.isValid():
        return icon
    for size in (24, 32, 64, 128):
        pixmap = QPixmap(QSize(size, size))
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        renderer.render(painter)
        painter.end()
        icon.addPixmap(pixmap)
    return icon
