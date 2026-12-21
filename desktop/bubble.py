"""Forkdive ekran baloncuğu: cevapları ve görme motorunun adımlarını imlecin yanında gösterir.

Tıklamaları geçirir (oyunu engellemez) ve ekran görüntüsünden hariç tutulur, böylece model
kendi baloncuğunu görmez. Metin uzunluğuna göre bir süre kalır, sonra yumuşakça kaybolur.
"""
import ctypes
import os
import sys
from PySide6.QtCore import Qt, QTimer, QPoint, QPropertyAnimation, QEasingCurve, QRectF
from PySide6.QtGui import QColor, QPainter, QFont, QFontMetrics, QCursor, QGuiApplication, QPainterPath

WDA_EXCLUDEFROMCAPTURE = 0x11
MAX_W = 380
PAD_X, PAD_Y = 16, 11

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


def _bubble_font():
    if sys.platform == "win32":
        return QFont("Segoe UI Variable Text", 11)
    font = QFont(QGuiApplication.font())
    font.setPointSize(11)
    return font


class Bubble:
    def __init__(self):
        self.available = not _is_wayland()
        self.excluded = False
        if not self.available:
            self.font = None
            self.view = None
            self.fade = None
            self.timer = None
            return

        from PySide6.QtWidgets import QWidget

        class View(QWidget):
            def __init__(v):
                super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
                                 | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
                v.setAttribute(Qt.WA_TranslucentBackground)
                v.setAttribute(Qt.WA_ShowWithoutActivating)
                v.text = ""

            def paintEvent(v, e):
                p = QPainter(v); p.setRenderHint(QPainter.Antialiasing)
                r = QRectF(v.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
                path = QPainterPath(); path.addRoundedRect(r, 18, 18)
                p.fillPath(path, QColor(16, 16, 18, 240))
                p.setPen(QColor(255, 255, 255, 26)); p.drawPath(path)
                p.setPen(QColor("#eeeeef")); p.setFont(self.font)
                p.drawText(r.adjusted(PAD_X, PAD_Y, -PAD_X, -PAD_Y), Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignVCenter, v.text)

        self.font = _bubble_font()
        self.view = View()
        self.fade = QPropertyAnimation(self.view, b"windowOpacity")
        self.fade.setEasingCurve(QEasingCurve.OutCubic)
        self.fade.finished.connect(lambda: self.view.hide() if self.view.windowOpacity() < 0.05 else None)
        self.timer = QTimer(); self.timer.setSingleShot(True); self.timer.timeout.connect(self.hide)

    def show(self, text, seconds=None):
        if not self.available:
            return
        text = " ".join(str(text).split())
        if not text:
            return
        v = self.view
        v.text = text
        fm = QFontMetrics(self.font)
        br = fm.boundingRect(0, 0, MAX_W - 2 * PAD_X, 10000, Qt.TextWordWrap, text)
        w, h = br.width() + 2 * PAD_X + 2, br.height() + 2 * PAD_Y
        pos = QCursor.pos()
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        x = min(max(pos.x() + 18, g.left() + 8), g.right() - w - 8)
        y = pos.y() + 22
        if y + h > g.bottom() - 8:
            y = pos.y() - h - 14
        v.setGeometry(x, max(y, g.top() + 8), w, h)
        if not v.isVisible():
            v.setWindowOpacity(0.0); v.show()
            if not self.excluded:
                _configure_overlay(int(v.winId()))
                self.excluded = True
            self.fade.stop(); self.fade.setDuration(160)
            self.fade.setStartValue(0.0); self.fade.setEndValue(1.0); self.fade.start()
        v.update()
        # Okuma süresi: kelime başına ~0,35 sn, en az 2,5 en çok 12 sn.
        self.timer.start(int((seconds or min(12, max(2.5, len(text.split()) * 0.35))) * 1000))

    def hide(self):
        if not self.available:
            return
        v = self.view
        if not v.isVisible():
            return
        self.fade.stop(); self.fade.setDuration(220)
        self.fade.setStartValue(v.windowOpacity()); self.fade.setEndValue(0.0)
        self.fade.start()
