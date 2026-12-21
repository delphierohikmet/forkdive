"""Core shortcuts. Qt stays out of the engine and native bindings load on demand."""
import sys
import time

if sys.platform != "win32":
    from osal import backend
    Global = backend.Global
else:
    from osal.win import user

    class Global:
        can_capture = True
        name = ""
        timer = done = None
        down = blocked = False

        def __init__(self, on_toggle, on_ptt):
            self.toggle, self.ptt = on_toggle, on_ptt

        def start(self, vk):
            from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QTimer

            class Keys(QAbstractNativeEventFilter):
                """Çubuğu göster veya gizle. Kısayol başka programdaysa sıradaki denenir."""
                ID = 1701
                CHOICES = (("Ctrl+Alt+Boşluk", 0x4003, 0x20), ("Ctrl+Shift+Boşluk", 0x4006, 0x20), ("Ctrl+Alt+F", 0x4003, 0x46))

                def __init__(self, fire):
                    super().__init__(); self.fire = fire
                    self.name = next((n for n, mod, vk in self.CHOICES if user.RegisterHotKey(None, self.ID, mod, vk)), "")

                def nativeEventFilter(self, kind, msg):
                    from ctypes.wintypes import MSG
                    if bytes(kind).startswith(b"windows"):
                        m = MSG.from_address(int(msg))
                        if m.message == 0x0312 and m.wParam == self.ID:
                            QTimer.singleShot(0, self.fire); return True, 0
                    return False, 0


            self.stop()
            self.set_ptt(vk)
            self.app = QCoreApplication.instance()
            self.native = Keys(self.toggle)
            self.name = self.native.name
            self.app.installNativeEventFilter(self.native)
            self.timer = QTimer()
            self.timer.timeout.connect(self.poll)
            self.timer.start(20)

        def stop(self):
            if self.timer is None:
                return
            self.timer.stop()
            self.timer = None
            self.app.removeNativeEventFilter(self.native)
            if self.name:
                user.UnregisterHotKey(None, self.native.ID)
            self.name = ""
            self.set_ptt(None)
            if self.done:
                self.finish(None)

        def set_ptt(self, vk):
            if self.down:
                self.down = False
                self.ptt(False)
            self.vk = vk
            self.blocked = bool(vk and self.pressed(vk))

        @staticmethod
        def pressed(vk):
            return bool(user.GetAsyncKeyState(vk) & 0x8000)

        def held(self):
            return {v for v in range(3, 255) if self.pressed(v)}

        def capture(self, done, seconds=10):
            if self.timer is None or self.done:
                raise ValueError("Start shortcuts and finish any previous capture first")
            self.set_ptt(self.vk)
            self.initial = self.held()
            self.end = time.monotonic() + seconds
            self.done = done

        def finish(self, vk):
            done, self.done = self.done, None
            self.blocked = bool(self.vk and self.pressed(self.vk))
            done(vk)

        def poll(self):
            if self.done:
                held = self.held()
                new = held - self.initial - {16, 17, 18}
                self.initial &= held
                if 27 in new or time.monotonic() >= self.end:
                    self.finish(None)
                elif new:
                    self.finish(min(new))
                return
            down = bool(self.vk and self.pressed(self.vk))
            if not down:
                self.blocked = False
            if not self.blocked and self.down != down:
                self.down = down
                self.ptt(down)
