"""Çekirdek ile arayüz arasındaki boru. Protokol PROTOCOL.md içinde.

Sunucu adı ForkdiveCore (\\\\.\\pipe\\ForkdiveCore), birden çok istemci olabilir, UTF-8 JSON satırları.
"""
import json, os, queue, threading
import i18n, live, prefs
from i18n import t
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

NAME = os.environ.get("FORKDIVE_PIPE") or "ForkdiveCore"


class Bridge(QObject):
    toggled = Signal()            # kısayol başka bir iş parçacığından gelebilir

    def __init__(self, app, core):
        super().__init__()
        self.app, self.core = app, core
        self.socks, self.last, self.options = {}, None, None      # socket -> unfinished line
        self.inbox = queue.Queue()
        core.emit = self.emit
        core.changed.connect(self.push)
        QLocalServer.removeServer(NAME)
        self.server = QLocalServer()
        if not self.server.listen(NAME):
            raise RuntimeError("Cannot open the ForkdiveCore pipe: " + self.server.errorString())
        self.server.newConnection.connect(self.accept)
        self.timer = QTimer(); self.timer.timeout.connect(self.tick); self.timer.start(40)

    # --- bağlantı ---
    def accept(self):
        s = self.server.nextPendingConnection()
        self.socks[s], self.last = b"", None
        s.readyRead.connect(lambda: self.read(s))
        s.disconnected.connect(lambda: self.dropped(s))
        self.send_settings(); self.refresh_options(); self.push()

    def dropped(self, s):
        """The last interface is gone: nobody could stop the work any more, so stop it. A short drop is not the end."""
        if self.socks.pop(s, None) is None: return
        if not self.socks: QTimer.singleShot(5000, lambda: self.socks or self.core.closing or self.core.stop())
        s.deleteLater()

    def emit(self, msg):
        line = json.dumps(msg, ensure_ascii=False).encode("utf8") + b"\n"
        for s in list(self.socks):
            if s.state() == QLocalSocket.ConnectedState: s.write(line); s.flush()

    def push(self):
        snap = self.core.snapshot()
        if self.socks and snap != self.last:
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
        v["ptt_label"] = t("settings.ptt_press") if self.core.capturing else prefs.key_label(v["ptt_vk"])
        v |= {"capturing": self.core.capturing, "lang": i18n.code()}
        self.emit({"t": "settings", "value": v, "languages": prefs.languages(),
                   **({"options": prefs.options(self.options)} if self.options is not None else {})})

    # --- komutlar ---
    def read(self, s):
        *lines, self.socks[s] = (self.socks.get(s, b"") + bytes(s.readAll())).split(b"\n")
        for line in lines:
            try: msg = json.loads(line.decode("utf8"))
            except ValueError: continue
            try: self.command(msg)
            except Exception as e:                       # tek bir kötü komut çekirdeği düşürmesin
                self.core.note(t("note.command_failed", error=str(e)[:200]))

    def command(self, m):
        core, c = self.core, m.get("c")
        if c == "send": core.ask(str(m.get("text", "")))
        elif c == "voice": core.toggle_live()
        elif c == "abort": core.stop()
        elif c == "clear": core.clear()
        elif c == "settings":
            core.speak_language(prefs.save(dict(m.get("value") or {}))["language"]); self.send_settings(); core.settings_changed()
        elif c == "ptt_capture":
            core.capture_ptt(self.send_settings); self.send_settings()
        elif c == "refresh": self.refresh_options()
        elif c == "quit": self.quit()

    def quit(self):
        self.emit({"t": "quit"}); QTimer.singleShot(50, self.leave)

    def leave(self):
        for s in list(self.socks): self.socks.pop(s); s.disconnectFromServer()
        self.server.close(); self.app.quit()
