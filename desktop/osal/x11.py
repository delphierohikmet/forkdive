"""X11 via XTest, EWMH and non-consuming XI2 raw events."""
from contextlib import nullcontext
import ctypes as c
import os
import select
import threading
import time
from i18n import t
from .keysyms import _SYMS, keysym

_local = threading.local()


def clear_way(*points):
    db = _db()
    # Refuse clicks through our own visible overlays. Unmapping a managed
    # window from a different X client can withdraw it from the WM.
    for h in _prop(None, "_NET_CLIENT_LIST_STACKING"):
        if not _own(h):
            continue
        window = db.create_resource_object("window", h)
        try:
            if window.get_attributes().map_state != 2:
                continue
            origin = db.screen().root.translate_coords(window, 0, 0)
            size = window.get_geometry()
        except Exception as exc:
            raise OSError("X11 window changed, retry the action") from exc
        if any(0 <= x-origin.x < size.width and 0 <= y-origin.y < size.height for x,y in points):
            raise ValueError("Move the Forkdive window away from the target")
    return nullcontext()


def _db():
    if not hasattr(_local, "db"):
        try:
            from Xlib.display import Display
            _local.db = Display()
        except Exception as exc:
            raise OSError(f"Cannot connect to X11: {exc}") from exc
    return _local.db


def displays():
    try:
        import mss
        with mss.mss() as s:
            return sorted(tuple(m[k] for k in ("left", "top", "width", "height"))
                          for m in s.monitors[1:] or s.monitors)
    except Exception as exc:
        raise OSError(f"Cannot list X11 screens: {exc}") from exc


def _raw(rect):
    try:
        import mss
        from PIL import Image
        with mss.mss() as s:
            shot = s.grab(dict(zip(("left", "top", "width", "height"), rect)))
            return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
    except Exception as exc:
        raise OSError(f"X11 screen capture failed: {exc}") from exc


def cursor():
    p = _db().screen().root.query_pointer()
    return p.root_x, p.root_y


def _prop(h, name):
    db = _db()
    window = db.create_resource_object("window", h) if h else db.screen().root
    try:
        prop = window.get_full_property(db.intern_atom(name), 0)
        if prop and len(prop.value):
            return prop.value
    except Exception:
        pass
    return ()


def title(h):
    return bytes(_prop(h, "_NET_WM_NAME") or _prop(h, "WM_NAME")).decode("utf8", "replace")


def proc_name(h):
    return bytes(_prop(h, "WM_CLASS")).rstrip(b"\0").split(b"\0")[-1].decode("utf8", "replace").lower()


def _own(h):
    return (_prop(h, "_NET_WM_PID") or [0])[0] in (os.getpid(), os.getppid()) or proc_name(h).startswith("forkdive")


def windows():
    ids = _prop(None, "_NET_CLIENT_LIST_STACKING") or _prop(None, "_NET_CLIENT_LIST")
    return [h for h in reversed(ids) if title(h) and not _own(h)]


def _active():
    return (_prop(None, "_NET_ACTIVE_WINDOW") or [None])[0]


def front():
    h = _active()
    return h if h and not _own(h) else next(iter(windows()), None)


def bring(h):
    db = _db()
    from Xlib.protocol.event import ClientMessage
    msg = ClientMessage(window=h, client_type=db.intern_atom("_NET_ACTIVE_WINDOW"),
                        data=(32, [2, 0, _active() or 0, 0, 0]))
    db.screen().root.send_event(msg, event_mask=(1 << 19) | (1 << 20))
    db.sync()


def give_focus():
    h = _active()
    if h and _own(h):
        target = front()
        if target:
            bring(target)
            time.sleep(.08)
        if not target or _active() != target:
            raise ValueError("Focus a target window first")


def _send(event, detail=0, **kw):
    db = _db()
    try:
        db.xtest_fake_input(event, detail, **kw)
        db.sync()
    except Exception as exc:
        raise OSError(f"XTest input failed: {exc}") from exc


def _jump(x, y):
    _send(6, x=int(x), y=int(y))


def button(name, down):
    code = {"left": 1, "middle": 2, "right": 3}.get(name)
    if not code:
        raise ValueError(f"Unknown mouse button: {name}")
    _send(4 if down else 5, code)


def wheel(horizontal, sign):
    code = (7 if sign > 0 else 6) if horizontal else (4 if sign > 0 else 5)
    try:
        _send(4, code)
    finally:
        _send(5, code)


def key(vk, up):
    code = _db().keysym_to_keycode(keysym(vk))
    if not code:
        raise ValueError(f"No X11 mapping for VK {vk}")
    _send(3 if up else 2, code)


def _sym(ch):
    return {"\n": 0xff0d, "\r": 0xff0d, "\t": 0xff09}.get(ch) or (ord(ch) if ord(ch) < 256 else ord(ch) | 0x1000000)


def _layout(rows, first):
    """What the current layout can type by itself: keysym -> (keycode, needs Shift). Later keys do not replace earlier ones."""
    out = {}
    for level in (0, 1):
        for n, row in enumerate(rows):
            if len(row) > level and row[level]:
                out.setdefault(row[level], (first + n, bool(level)))
        if level == 0:                                    # a letter key may list only its small form
            for n, row in enumerate(rows):
                if len(row) > 1 and not row[1] and 97 <= row[0] <= 122:
                    out.setdefault(row[0] - 32, (first + n, True))
    return out


def write(text):
    """Type text. Characters the layout lacks are lent to unused keycodes.

    Programs read the changed layout some time after the server has it. So a keycode never changes its meaning
    between two key presses: characters are lent in groups, with a pause before and after each group.
    """
    import hands
    db = _db()
    first, limit = db.display.info.min_keycode, db.display.info.max_keycode
    rows = db.get_keyboard_mapping(first, limit - first + 1)
    spare = [first + n for n, row in enumerate(rows) if not any(row)]
    if not spare:
        raise ValueError("X11 has no spare keycode for text input")
    state = db.screen().root.query_pointer().mask
    known = {} if state & 0x6002 else _layout(rows, first)      # Caps Lock or a second layout is active: lend everything
    shift = db.keysym_to_keycode(0xffe1)
    text = text[:4000]; home = _active(); at = 0; lent = set()
    try:
        while at < len(text):
            keys, end = {}, at
            while end < len(text):
                sym = _sym(text[end])
                if sym not in known and sym not in keys:
                    if len(keys) == len(spare): break
                    keys[sym] = spare[len(keys)]
                end += 1
            if keys:
                if lent: time.sleep(.15)
                for sym, code in keys.items():
                    db.change_keyboard_mapping(code, [(sym, sym)]); lent.add(code)
                db.sync(); time.sleep(.15)
            for ch in text[at:end]:
                hands.check()
                if _active() != home:
                    raise ValueError("Focus changed while typing")
                while db.pending_events(): db.next_event()      # layout notices would pile up
                sym = _sym(ch)
                code, upper = (keys[sym], False) if sym in keys else known[sym]
                if upper: _send(2, shift)
                try:
                    _send(2, code)
                finally:
                    _send(3, code)
                    if upper: _send(3, shift)
                hands.pause(.012)
            at = end
    finally:
        if lent:
            time.sleep(.15)
            for code in lent: db.change_keyboard_mapping(code, [tuple(rows[code - first])])
            db.sync()


def permissions():
    return [] if os.getenv("DISPLAY") else [dict(id="x11", ok=False, text=t("allow.x11"))]


def request_permissions():
    _db()


def raw_event(kind, detail, source, xtest, translate):
    if source in xtest or kind not in range(13, 18):
        return None
    if kind == 17:
        return 0, True
    vk = translate(detail) if kind < 15 else {1:1, 2:4, 3:2, 8:5, 9:6}.get(detail, -1)
    return vk, kind in (13, 15)


I, P, L = c.c_int, c.c_void_p, c.c_ulong


class _Mask(c.Structure):
    _fields_ = [("device", I), ("length", I), ("mask", P)]


class _Device(c.Structure):
    _fields_ = [("id", I), ("name", c.c_char_p), ("use", I), ("attachment", I),
                ("enabled", I), ("count", I), ("classes", P)]


class _Cookie(c.Structure):
    _fields_ = [("type", I), ("serial", L), ("send", I), ("display", P),
                ("extension", I), ("kind", I), ("cookie", I), ("data", P)]


class _Raw(c.Structure):
    _fields_ = _Cookie._fields_[:6] + [("time", L), ("device", I), ("source", I),
                                      ("detail", I), ("flags", I)]


def _events(stop, ready, feed):
    x, xi = c.CDLL("libX11.so.6"), c.CDLL("libXi.so.6")
    x.XOpenDisplay.restype = P
    x.XDefaultRootWindow.restype = L
    xi.XIQueryDevice.restype = c.POINTER(_Device)
    d = P(x.XOpenDisplay(None))
    if not d:
        raise OSError("Cannot open DISPLAY")
    try:
        ref = c.byref
        opcode, event, err = I(), I(), I()
        major, minor = I(2), I(1)
        if (not x.XQueryExtension(d, b"XInputExtension", ref(opcode), ref(event), ref(err))
                or xi.XIQueryVersion(d, ref(major), ref(minor))
                or (major.value, minor.value) < (2, 1)):
            raise OSError("XInput2 unavailable")
        count = I()
        devices = xi.XIQueryDevice(d, 0, ref(count))
        if not devices:
            raise OSError("Cannot query XInput2 devices")
        try:
            xtest = {dev.id for dev in devices[:count.value] if b"XTEST" in dev.name}
        finally:
            xi.XIFreeDeviceInfo(devices)
        bits = c.c_uint(sum(1 << i for i in range(13, 18)))
        mask = _Mask(1, 4, c.addressof(bits))
        if xi.XISelectEvents(d, L(x.XDefaultRootWindow(d)), ref(mask), 1):
            raise OSError("Cannot enable XInput2")
        x.XSync(d, 0)
        fd, buf = x.XConnectionNumber(d), (L*24)()
        cookie = _Cookie.from_buffer(buf)
        syms = {v:k for k,v in reversed(list(_SYMS.items()))}
        ready.set()
        while not stop.is_set():
            if not x.XPending(d) and not select.select([fd], [], [], .1)[0]:
                continue
            if not x.XPending(d):
                continue
            x.XNextEvent(d, ref(buf))
            if cookie.type != 35 or cookie.extension != opcode.value or not x.XGetEventData(d, ref(cookie)):
                continue
            try:
                ev = _Raw.from_address(cookie.data)
                if ev.kind == 13 and ev.flags & (1 << 16):
                    continue
                item = raw_event(ev.kind, ev.detail, ev.source, xtest,
                                 lambda n: syms.get(x.XkbKeycodeToKeysym(d, n, 0, 0), -1))
                if item:
                    feed(*item)
            finally:
                x.XFreeEventData(d, ref(cookie))
    finally:
        x.XCloseDisplay(d)


class _Listener:
    def _start(self):
        self._stop()
        ready, stop, errors = threading.Event(), threading.Event(), []
        self.stop_event = stop

        def run():
            try:
                _events(stop, ready, self.feed)
            except Exception as exc:
                errors.append(exc)
                if ready.is_set() and hasattr(self, "on_stop"):
                    self.on_stop()
            finally:
                ready.set()

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        if not ready.wait(3) or errors:
            stop.set()
            raise OSError(f"XInput2 listener failed: {errors[0] if errors else 'timeout'}")
        return True

    def _stop(self):
        if hasattr(self, "stop_event"):
            self.stop_event.set()
            if threading.current_thread() != self.thread:
                self.thread.join(.5)


class Watcher(_Listener):
    def __init__(self, on_user, on_stop):
        self.on_user, self.on_stop = on_user, on_stop
        self.ignore = {119}
        self.last = -1e9

    def on(self):
        self.last = self.esc = -1e9
        self.anchor = None
        return self._start()

    off = _Listener._stop

    def quiet(self):
        return time.monotonic() - self.last

    def feed(self, vk, down):
        if not down or vk in self.ignore or vk in (16,17,18,20,91,92,161,163,165):
            return
        now = time.monotonic()
        if vk == 27:
            if now - self.esc < .45:
                self.esc = -1e9
                self.on_stop()
            else:
                self.esc = now
            return
        if vk == 0:
            x, y = cursor()
            if not self.anchor or now - self.anchor[0] > .25:
                self.anchor = now, x, y
                return
            if abs(x-self.anchor[1]) + abs(y-self.anchor[2]) < 24:
                return
            self.anchor = None
        elif vk > 6 and _active() and _own(_active()):
            return
        self.last = now
        self.on_user()


class Global(_Listener):
    can_capture = True
    name = "Ctrl+Alt+Space"

    def __init__(self, on_toggle, on_ptt):
        self.toggle, self.ptt = on_toggle, on_ptt
        self.down = set()
        self.pressed = False
        self.lock = threading.RLock()
        self.done = None

    def start(self, vk):
        self.stop()
        self.set_ptt(vk)
        self._start()

    def set_ptt(self, vk):
        with self.lock:
            if self.pressed:
                self.pressed = False
                self.ptt(False)
            self.vk = vk

    def stop(self):
        self._stop()
        self.set_ptt(None)
        self.down.clear()
        self._finish(None)

    def _finish(self, vk, timer=None):
        with self.lock:
            if self.done and (timer is None or timer is self.timer):
                self.timer.cancel()
                callback, self.done = self.done, None
                callback(vk)

    def capture(self, done, seconds=10):
        with self.lock:
            self._finish(None)
            self.set_ptt(self.vk)
            self.done = done
            timer = threading.Timer(seconds, lambda: self._finish(None, timer))
            timer.daemon = True
            self.timer = timer
            timer.start()

    def feed(self, vk, down):
        if vk <= 0:
            return
        with self.lock:
            if down == (vk in self.down):
                return
            (self.down.add if down else self.down.discard)(vk)
            if self.done:
                if down and vk not in (1, 2):
                    self._finish(None if vk == 27 else vk)
                return
            if down and vk == 32 and self.down & {17,163} and self.down & {18,165}:
                self.toggle()
            elif vk == self.vk and self.pressed != down:
                self.pressed = down
                self.ptt(down)
