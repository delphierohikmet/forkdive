"""Forkdive çekirdeği: tuşlar, mikrofon, motor süreci ve ekrandaki işaretler. Arayüz ayrı süreçtir (ui-winui, qtui).

forkdive            arayüzü açar (çekirdeği arayüz başlatır)
forkdive --core     çekirdek
forkdive --engine   motor (eyes.py)
forkdive --check    kurulum denetimi: her parça yükleniyor mu
"""
import json, subprocess, sys, threading, time
from pathlib import Path

R = Path(__file__).resolve().parent
if str(R) not in sys.path: sys.path.insert(0, str(R))
import runtime

if "--engine" in sys.argv:                               # arayüz kütüphanesi yüklenmeden motora geç
    if __name__ == "__main__":
        runtime.prepare()
        import eyes
        eyes.run()

from PySide6.QtCore import QLockFile, QObject, QProcess, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
import apps_index, bubble, halo, keys, live, models, prefs


class Core(QObject):
    """Tek doğru durum. Arayüz bunu snapshot() ile görür, komutları core_bridge üzerinden gelir."""
    heard = Signal(object)
    said = Signal(object)
    ptt = Signal(bool)
    captured = Signal(object)
    fetched = Signal(object)
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.emit = lambda msg: None      # core_bridge bağlar
        self.busy = False                 # motor bir görevde
        self.paused = False               # kullanıcı bilgisayarı kullanırken bekliyor
        self.question = False             # motor bir cevap bekliyor
        self.stopping = False             # "stop" gönderildi, "stopped" bekleniyor
        self.again = False                # o arada yeni istek verildi
        self.live = None                  # sürekli dinleme oturumu
        self.hold = None                  # basılı tutulan bas-konuş kaydı
        self.decoding = False
        self.capturing = False
        self.text = ""                    # çubuğun üstündeki bilgi satırı (hata, ayar)
        self.engine = None; self.engine_ready = False; self.engine_key = None
        self.queue = []; self.crashes = []; self.closing = False
        self.bubble = bubble.Bubble(); self.halo = halo.Halo()
        self.heard.connect(self.on_live); self.said.connect(self.on_hold)
        self.note_timer = QTimer(self); self.note_timer.setSingleShot(True); self.note_timer.timeout.connect(lambda: self.note(""))
        self.stop_timer = QTimer(self); self.stop_timer.setSingleShot(True); self.stop_timer.timeout.connect(self.restart_engine)
        self.vk = prefs.load()["ptt_vk"]; self.keys = None; self.keys_told = self.keys_on = False
        self.stale = False                # izin verildi ya da değişti: motor yeniden başlamalı
        self.model = "ok" if models.ready() else "none"      # none, loading, ok
        self.cancel = threading.Event()
        self.ptt.connect(self.on_ptt); self.captured.connect(self.on_captured); self.fetched.connect(self.on_fetched)

    # --- durum ---
    def snapshot(self):
        listening = self.live is not None or self.hold is not None
        if self.capturing: hint = "Bas-konuş için bir tuşa bas…"
        elif listening: hint = "Dinliyorum…"
        elif self.decoding: hint = "Anlıyorum…"
        elif self.paused: hint = "Sen kullanırken bekliyorum"
        elif self.question: hint = "Cevabını söyle ya da yaz"
        elif not self.keys_on: hint = "Yaz ya da mikrofona bas"
        else: hint = f"Yaz ya da {prefs.key_label(self.vk)} basılı tut, söyle"
        return {"t": "ui", "placeholder": hint, "text": self.text, "mode": "agent" if self.busy else "", "live": listening,
                "busy": self.busy, "note": self.capturing or listening or self.decoding or self.paused, "question": self.question}

    def note(self, text, seconds=6):
        self.text = text
        self.note_timer.stop()
        if text and seconds: self.note_timer.start(int(seconds * 1000))
        self.changed.emit()

    def set(self, **kw):
        for k, v in kw.items(): setattr(self, k, v)
        self.halo.on(self.busy and not self.paused)
        self.changed.emit()

    # --- motor ---
    def key(self):
        s = prefs.load(); return s["brain"], s["claude_model"], s["codex_model"], s["effort"]

    def start_engine(self):
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.SeparateChannels)
        p.setStandardErrorFile(str(prefs.FILE.parent / "engine.log"))
        self.engine, self.engine_ready, self.engine_key = p, False, self.key()
        p.readyReadStandardOutput.connect(lambda: self.read(p))
        p.finished.connect(lambda *_: self.gone(p))
        p.errorOccurred.connect(lambda e: self.gone(p) if e == QProcess.FailedToStart else None)
        exe, *args = runtime.command("--engine")
        self.stale = False
        p.start(exe, args)

    def tell(self, **msg):
        if self.engine and self.engine.state() != QProcess.NotRunning:
            self.engine.write((json.dumps(msg) + "\n").encode())

    def read(self, p):
        while p.canReadLine():
            kind, _, rest = bytes(p.readLine()).decode("utf8", "replace").strip().partition(" ")
            if p is self.engine: self.on_engine(kind, rest)

    def on_engine(self, kind, rest):
        if self.stopping and kind not in ("ready", "stopped", "error"): return     # durdurulan işten kalanlar
        if kind == "ready":
            self.engine_ready = True
        elif kind == "act":
            if rest.split(" ")[0] in ("click", "double", "right", "middle"): self.halo.pulse()
        elif kind == "say":
            self.speak(rest)
        elif kind == "paused": self.set(paused=True)
        elif kind == "resumed": self.set(paused=False)
        elif kind == "ask":
            self.set(busy=False, paused=False, question=True); self.speak(rest, 20)
        elif kind == "done":
            self.set(busy=False, paused=False)
            if rest: self.speak(rest)
        elif kind == "stopped":
            asked = not self.stopping                    # hayır ise: kullanıcı iki kez Esc'e bastı
            self.stop_timer.stop(); self.stopping = False
            if asked: self.quiet()
            self.set(busy=self.again, paused=False); self.again = False
        elif kind == "error":
            self.set(busy=False, paused=False); self.note(rest or "Bir sorun oldu.", 12)
        elif kind == "need":                                 # sistem izni eksik; yeni izni ancak yeni süreç görür
            self.stale = True
            self.set(busy=False, paused=False); self.note(rest + " Sonra isteğini tekrar söyle.", 0); self.emit({"t": "peek"})

    def speak(self, text, seconds=None):
        """Cevabı imlecin yanında göster; pencerenin yer seçemediği masaüstlerinde çubukta."""
        if self.bubble.available: self.bubble.show(text, seconds)
        else: self.note(text, seconds or min(15, max(5, len(text.split()) * 0.5))); self.emit({"t": "peek"})

    def gone(self, p):
        if p is not self.engine: return
        self.engine = None
        self.stop_timer.stop(); self.stopping = self.again = False
        was = self.busy
        if self.closing: return
        now = time.monotonic(); self.crashes = [t for t in self.crashes if now - t < 60] + [now]
        self.set(busy=False, paused=False, question=False)
        if len(self.crashes) > 3:
            if not self.text: self.note("Motor açılamadı. Ayarlar'dan beyin seçimini kontrol et.", 0)
            return                                       # sıradaki istekte yeniden denenir
        if was and not self.text: self.note("Motor durdu, yeniden başlattım. İsteğini tekrar söyle.")
        QTimer.singleShot(500 * len(self.crashes), lambda: self.engine or self.closing or self.start_engine())

    def restart_engine(self):
        p, self.engine = self.engine, None
        self.stopping = self.again = False
        if p:
            p.closeWriteChannel()
            QTimer.singleShot(3000, lambda: p.kill() if p.state() != QProcess.NotRunning else None)
            p.finished.connect(p.deleteLater)
        self.set(busy=False, paused=False, question=False)
        self.start_engine()

    def settings_changed(self):
        if not self.busy and self.engine_key != self.key():
            self.crashes.clear(); self.note(""); self.restart_engine()

    # --- istekler ---
    def ask(self, text):
        text = text.strip()
        if not text: return
        if not self.busy: self.settings_changed()
        if self.stale and not self.busy: self.restart_engine()
        if not self.engine: self.start_engine()
        self.note("")
        self.again = self.stopping
        self.set(busy=True, paused=False, question=False)
        self.tell(c="goal", text=text)

    def quiet(self):
        """Dinlemeyi bırak, baloncuğu kapat."""
        if self.live: self.live.stop.set(); self.live = None
        if self.hold: self.hold.cancel(); self.hold = None
        self.decoding = False; live.level = 0.0
        self.bubble.hide()

    def stop(self):
        """Dur: elini çek, dinlemeyi bırak."""
        self.quiet(); self.again = False
        if self.busy or self.question:
            self.stopping = True; self.tell(c="stop"); self.stop_timer.start(2500)    # cevap gelmezse yeniden başlat
        self.note("")
        self.set(busy=False, paused=False, question=False)

    def clear(self):
        self.stop(); self.tell(c="clear"); self.note("Yeni konuşma. Öncekileri unuttum.", 3)

    # --- ses ---
    def toggle_live(self):
        if self.live:
            self.live.stop.set(); self.live = None; live.level = 0.0
        else:
            if not self.voice_ready(): return
            self.live = live.Live(self.heard.emit); self.live.start()
        self.changed.emit()

    def on_live(self, ev):
        session, kind, _, text = ev
        if session is not self.live: return
        if kind == "error": self.toggle_live(); self.note("Mikrofon açılamadı: " + text[:200], 12)
        elif kind == "end": self.ask(text)

    def voice_ready(self):
        if self.model == "ok": return True
        if self.model == "none": self.fetch_model()
        else: self.note("Ses modeli iniyor, bitince konuşabilirsin. Şimdilik yazabilirsin.")
        return False

    def fetch_model(self):
        """Ses modelini arka planda indir; ilerlemeyi çubukta göster."""
        self.model = "loading"; self.note("Ses modeli hazırlanıyor…", 0)
        def work():
            try: models.fetch(lambda n: self.fetched.emit(n), self.cancel); self.fetched.emit("ok")
            except OSError as e: self.fetched.emit(e)
        threading.Thread(target=work, daemon=True).start()

    def on_fetched(self, ev):
        if self.closing: return
        if ev == "ok": self.model = "ok"; self.note("Ses hazır. " + self.snapshot()["placeholder"] + ".", 8)
        elif isinstance(ev, int): self.note(f"Ses modeli iniyor · %{ev}. Bu bir kez olur.", 0)
        else: self.model = "none"; self.note(f"Ses modeli inemedi ({str(ev)[:120]}). Yeniden denemek için mikrofona bas.", 0)

    def on_ptt(self, down):
        if self.capturing: return
        if down and not self.hold and not self.live and not self.decoding:
            self.emit({"t": "peek"})                     # çubuk odağı almadan görünsün
            if not self.voice_ready(): return
            self.hold = live.Hold(self.said.emit); self.hold.start(); self.changed.emit()
        elif not down and self.hold:
            self.hold.finish(); self.hold = None; self.decoding = True; self.changed.emit()

    def on_hold(self, ev):
        job, kind, text = ev
        if job.dropped: return
        self.hold = None; self.decoding = False; live.level = 0.0
        if kind == "error": self.note("Mikrofon açılamadı: " + text[:200], 12)
        self.changed.emit()
        if kind == "text": self.ask(text)

    def listen_keys(self):
        """Kısayolları dinle. macOS izni ya da Wayland portalı hazır değilse söyle ve ara ara yeniden dene."""
        if self.closing: return
        try: self.keys.start(self.vk); self.keys_on = True; self.changed.emit(); return
        except OSError as e:
            if not self.keys_told:
                self.keys_told = True
                if sys.platform == "darwin":             # izin pencerelerini bir kez aç
                    import hands; hands.request_permissions()
                self.note(f"Kısayol tuşları kapalı: {e} Yazarak ya da mikrofona basarak kullanabilirsin.", 20)
        QTimer.singleShot(5000, self.listen_keys)

    def capture_ptt(self, done):
        """Bas-konuş tuşunu seç: basılan bir sonraki tuş ya da fare tuşu (sol, sağ tık ve Esc hariç)."""
        if self.capturing: return
        if not self.keys or not self.keys.can_capture:
            self.note("Bu masaüstünde kısayolu sistem ayarlarının klavye bölümünden değiştirebilirsin.", 10); done(); return
        self.capture_done = done
        self.set(capturing=True); self.keys.capture(self.captured.emit, 10)

    def on_captured(self, vk):
        if vk:
            self.vk = prefs.save({"ptt_vk": vk})["ptt_vk"]; self.keys.set_ptt(self.vk)
        self.set(capturing=False); self.capture_done()

    def shutdown(self):
        self.closing = True; self.cancel.set(); self.stop(); self.stop_timer.stop()
        if self.keys: self.keys.stop()
        p, self.engine = self.engine, None
        if p and p.state() != QProcess.NotRunning:
            p.write(b'{"c":"quit"}\n'); p.closeWriteChannel()
            if not p.waitForFinished(3500): p.kill()


def spawn_core():
    flags = {} if sys.platform == "win32" else {"start_new_session": True}
    subprocess.Popen(runtime.command("--core"), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)


def check():
    """Paketin her parçası bu bilgisayarda yükleniyor mu? Ekrana, fareye ve ağa dokunmaz."""
    import eyes, hands, tabs                             # noqa: F401
    import certifi, sounddevice
    assert Path(certifi.where()).is_file()
    print("forkdive", runtime.VERSION, sys.platform, "speech:", models.kind(), "audio:", sounddevice.get_portaudio_version()[1])
    if runtime.FROZEN and not runtime.speech_bin().is_file(): print("speech worker missing"); return 1
    if sys.platform != "win32":
        import qtui                                      # noqa: F401
    if sys.platform.startswith("linux"):                 # Wayland screen capture
        import gi
        gi.require_version("Gst", "1.0"); gi.require_version("GstApp", "1.0")
        from gi.repository import Gst, GstApp            # noqa: F401
        Gst.init(None)
        lost = [n for n in ("pipewiresrc", "videoconvert", "appsink") if not Gst.ElementFactory.find(n)]
        if lost: print("GStreamer elements missing:", *lost); return 1
    return 0


def core_main():
    prefs.FILE.parent.mkdir(parents=True, exist_ok=True)
    import core_bridge
    lock = QLockFile(str(prefs.FILE.parent / f"{core_bridge.NAME}.lock")); lock.setStaleLockTime(0)
    if not lock.tryLock(0): return 0                     # çekirdek zaten çalışıyor
    app = QApplication([]); app.setApplicationName("Forkdive"); app.setDesktopFileName("dev.zers.forkdive")
    app.setQuitOnLastWindowClosed(False)
    icon = R / "assets" / ("Forkdive.ico" if sys.platform == "win32" else "forkdive.png")
    app.setWindowIcon(QIcon(str(icon)))
    core = Core()
    bridge = core_bridge.Bridge(app, core)
    tray = QSystemTrayIcon(app.windowIcon()); tray.setToolTip("Forkdive")
    menu = QMenu()
    menu.addAction("Göster", lambda: bridge.emit({"t": "show"}))
    menu.addAction("Yeni konuşma", core.clear)
    menu.addSeparator(); menu.addAction("Forkdive'dan çık", lambda: bridge.quit())
    tray.setContextMenu(menu)
    tray.activated.connect(lambda r: bridge.emit({"t": "toggle"}) if r == QSystemTrayIcon.Trigger else None)
    tray.show()
    bridge.toggled.connect(lambda: bridge.emit({"t": "toggle"}))
    core.keys = keys.Global(bridge.toggled.emit, core.ptt.emit); core.listen_keys()
    if core.keys.name: tray.setToolTip("Forkdive · " + core.keys.name)
    if sys.platform == "win32" and core.keys.name != "Ctrl+Alt+Boşluk":
        core.note(f"Ctrl+Alt+Boşluk başka bir programda. {core.keys.name + ' çubuğu açar.' if core.keys.name else 'Çubuğu tepsi simgesinden aç.'}")
    apps_index.load(); core.start_engine()
    if core.model == "none": core.fetch_model()
    app.aboutToQuit.connect(core.shutdown)
    return app.exec()


def main():
    runtime.prepare()
    if "--version" in sys.argv: print(runtime.VERSION); return 0
    if "--check" in sys.argv: return check()
    if "--core" in sys.argv: return core_main()
    if sys.platform != "win32":
        import qtui
        return qtui.main(spawn_core)
    exe = (Path(sys.executable).parent.parent if runtime.FROZEN else R) / "ui" / "forkdive-ui.exe"
    if not exe.is_file(): return 1
    subprocess.Popen([str(exe)], cwd=exe.parent); return 0


if __name__ == "__main__":
    sys.exit(main())
