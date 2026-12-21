"""Çekirdek ile arayüz arasındaki boru. Protokol .team/PLAN.md içinde.

Sunucu adı ForkdiveCore (\\\\.\\pipe\\ForkdiveCore), tek istemci, UTF-8 JSON satırları.
"""
import json, os, queue, threading
import live, prefs
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

NAME = os.environ.get("FORKDIVE_PIPE") or "ForkdiveCore"


class Bridge(QObject):
    toggled = Signal()            # kısayol başka bir iş parçacığından gelebilir

    def __init__(self, app, core):
        super().__init__()
        self.app, self.core = app, core
        self.sock, self.buf, self.last, self.options = None, b"", None, None
        self.inbox = queue.Queue()
        core.emit = self.emit
        core.changed.connect(self.push)
        QLocalServer.removeServer(NAME)
        self.server = QLocalServer()
        if not self.server.listen(NAME):
            raise RuntimeError("ForkdiveCore borusu açılamadı: " + self.server.errorString())
        self.server.newConnection.connect(self.accept)
        self.timer = QTimer(); self.timer.timeout.connect(self.tick); self.timer.start(40)

    # --- bağlantı ---
    def accept(self):
        s = self.server.nextPendingConnection()
        if self.sock is not None: self.sock.disconnectFromServer()
        self.sock, self.buf, self.last = s, b"", None
        s.readyRead.connect(lambda: self.read(s))
        s.disconnected.connect(lambda: self.dropped(s))
        self.send_settings(); self.refresh_options(); self.push()

    def dropped(self, s):
        if self.sock is s:
            self.sock = None
            if not self.core.closing: self.core.stop()
        s.deleteLater()

    def emit(self, msg):
        if self.sock is None or self.sock.state() != QLocalSocket.ConnectedState: return
        self.sock.write(json.dumps(msg, ensure_ascii=False).encode("utf8") + b"\n"); self.sock.flush()

    def push(self):
        snap = self.core.snapshot()
        if self.sock is not None and snap != self.last:
            self.last = snap; self.emit(snap)

    def tick(self):
        while not self.inbox.empty():
            self.options = self.inbox.get_nowait(); self.send_settings()
        if self.core.live or self.core.hold:
            self.emit({"t": "level", "v": round(float(live.level), 3)})

    # --- ayarlar ---
    def refresh_options(self):
        def work():
            try: self.inbox.put(prefs.detect())
            except Exception as e: self.inbox.put({"error": str(e)[:200]})
        threading.Thread(target=work, daemon=True).start()

    def send_settings(self):
        v = prefs.load()
        v["ptt_label"] = "Bir tuşa veya fare tuşuna bas…" if self.core.capturing else prefs.key_label(v["ptt_vk"])
        self.emit({"t": "settings", "value": v, **({"options": self.options} if self.options is not None else {})})

    # --- komutlar ---
    def read(self, s):
        self.buf += bytes(s.readAll())
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            try: msg = json.loads(line.decode("utf8"))
            except ValueError: continue
            try: self.command(msg)
            except Exception as e:                       # tek bir kötü komut çekirdeği düşürmesin
                self.core.note("Komut hatası: " + str(e)[:200])

    def command(self, m):
        core, c = self.core, m.get("c")
        if c == "send": core.ask(str(m.get("text", "")))
        elif c == "voice": core.toggle_live()
        elif c == "abort": core.stop()
        elif c == "clear": core.clear()
        elif c == "settings":
            prefs.save(dict(m.get("value") or {})); self.send_settings(); core.settings_changed()
        elif c == "ptt_capture":
            core.capture_ptt(self.send_settings); self.send_settings()
        elif c == "refresh": self.refresh_options()
        elif c == "quit": self.quit()

    def quit(self):
        self.emit({"t": "quit"}); QTimer.singleShot(50, self.app.quit)
