"""Görev sürerken imlecin çevresindeki halka: fareyi şu an Forkdive'ın kullandığı belli olsun.

Tıklamaları geçirir ve ekran görüntüsünden hariçtir (model görmez). Boştayken penceresi de zamanlayıcısı da kapalıdır.
"""
import ctypes, os, sys, time
from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

SIZE = 76
WDA_EXCLUDEFROMCAPTURE = 0x11

# macOS NSWindow constants
_NS_COLLECTION_BEHAVIOR = (1 << 0) | (1 << 4) | (1 << 6) | (1 << 8)
_NS_STATUS_WINDOW_LEVEL = 25
_NS_WINDOW_SHARING_NONE = 0


def _is_wayland():
    plat = (QGuiApplication.platformName() or "").lower()
    if plat.startswith("wayland"):
        return True
    if sys.platform.startswith("linux"):
        return os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))
    return False


def _configure_macos_overlay(win_id):
    try:
        libobjc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        libobjc.sel_registerName.argtypes = [ctypes.c_char_p]
        libobjc.sel_registerName.restype = ctypes.c_void_p
        raw_send = ctypes.cast(libobjc.objc_msgSend, ctypes.c_void_p).value
        if not raw_send:
            return

        def call(obj, sel_name, restype, argtypes, *args):
            sel = libobjc.sel_registerName(sel_name)
            fn = ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes)(raw_send)
            return fn(ctypes.c_void_p(obj), sel, *args)

        nswindow = call(win_id, b"window", ctypes.c_void_p, ())
        if not nswindow:
            return
        call(nswindow, b"setCollectionBehavior:", None, (ctypes.c_ulong,), _NS_COLLECTION_BEHAVIOR)
        call(nswindow, b"setLevel:", None, (ctypes.c_long,), _NS_STATUS_WINDOW_LEVEL)
        call(nswindow, b"setHidesOnDeactivate:", None, (ctypes.c_bool,), False)
        call(nswindow, b"setIgnoresMouseEvents:", None, (ctypes.c_bool,), True)
        if os.environ.get("FORKDIVE_SHOW_IN_CAPTURE") != "1":
            call(nswindow, b"setSharingType:", None, (ctypes.c_ulong,), _NS_WINDOW_SHARING_NONE)
    except Exception:
        pass


def _configure_overlay(win_id):
    plat = (QGuiApplication.platformName() or "").lower()
    if plat == "offscreen":
        return
    if sys.platform == "win32" and plat == "windows":
        try:
            ctypes.windll.user32.SetWindowDisplayAffinity(win_id, WDA_EXCLUDEFROMCAPTURE)
        except Exception:
            pass
    elif sys.platform == "darwin" and plat == "cocoa":
        _configure_macos_overlay(win_id)


class Halo(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground); self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.resize(SIZE, SIZE)
        self.available = not _is_wayland()
        self.goal = self.alpha = 0.0; self.hit = -9.0; self.excluded = False
        self.timer = QTimer(self); self.timer.setInterval(16); self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.tick)

    def on(self, active):
        if not self.available:
            self.goal = 0.0
            return
        self.goal = 1.0 if active else 0.0
        if active and not self.timer.isActive():
            self.follow(); self.show(); self.timer.start()
            if not self.excluded:
                _configure_overlay(int(self.winId())); self.excluded = True

    def pulse(self):
        if not self.available:
            return
        self.hit = time.monotonic()

    def follow(self):
        p = QCursor.pos(); self.move(p.x() - SIZE // 2, p.y() - SIZE // 2)

    def tick(self):
        self.alpha += (self.goal - self.alpha) * 0.22
        if self.goal == 0 and self.alpha < 0.02:
            self.alpha = 0.0; self.timer.stop(); self.hide(); return
        self.follow(); self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setOpacity(self.alpha)
        c = QPointF(SIZE / 2, SIZE / 2)
        g = QRadialGradient(c, 30)
        for stop, a in ((0.0, 0), (0.45, 30), (0.72, 80), (1.0, 0)): g.setColorAt(stop, QColor(38, 178, 176, a))
        p.setPen(Qt.NoPen); p.setBrush(g); p.drawEllipse(c, 30, 30)
        p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(230, 255, 252, 210), 1.6)); p.drawEllipse(c, 19, 19)
        t = (time.monotonic() - self.hit) / 0.42
        if 0 <= t < 1:
            e = 1 - (1 - t) ** 3
            p.setPen(QPen(QColor(120, 235, 225, int(220 * (1 - t))), 2.2)); p.drawEllipse(c, 12 + 24 * e, 12 + 24 * e)
