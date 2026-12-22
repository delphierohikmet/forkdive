import contextlib, ctypes as ct, os, threading, time
from ctypes import wintypes as wt
from pathlib import Path

from PIL import Image

with contextlib.suppress(OSError):
    ct.windll.shcore.SetProcessDpiAwareness(2)
user = ct.WinDLL("user32", use_last_error=True)
kernel = ct.WinDLL("kernel32", use_last_error=True)
dwm = ct.WinDLL("dwmapi")
user.GetForegroundWindow.restype = wt.HWND
user.WindowFromPoint.restype = wt.HWND
user.WindowFromPoint.argtypes = [wt.POINT]
user.GetAncestor.restype = wt.HWND
user.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user.VkKeyScanW.restype = ct.c_short
kernel.OpenProcess.restype = wt.HANDLE

CORE = os.getppid()          # motoru başlatan çekirdek: baloncuk ve halka onun pencereleri


def displays():
    """Ekranların (x, y, w, h) listesi; soldan sağa."""
    out = []
    @ct.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ct.POINTER(wt.RECT), wt.LPARAM)
    def each(_m, _dc, r, _p):
        r = r.contents; out.append((r.left, r.top, r.right - r.left, r.bottom - r.top)); return True
    user.EnumDisplayMonitors(None, None, each, 0)
    return sorted(out) or [(0, 0, user.GetSystemMetrics(0), user.GetSystemMetrics(1))]


def ready():
    """Kilit ekranı ve yönetici onayı ayrı bir masaüstündedir: orada görüntü de tıklama da yoktur."""
    user.OpenInputDesktop.restype = wt.HANDLE
    h = user.OpenInputDesktop(0, False, 1)
    if not h: return False
    try:
        name = ct.create_unicode_buffer(64)
        return not user.GetUserObjectInformationW(wt.HANDLE(h), 2, name, 128, None) or name.value == "Default"
    finally:
        user.CloseDesktop(wt.HANDLE(h))


def awake(on):
    """Çağıran iş parçacığı yaşadıkça geçerlidir; süreç ölürse Windows kendisi geri alır."""
    kernel.SetThreadExecutionState(wt.DWORD(0x80000003 if on else 0x80000000))


def cursor():
    p = wt.POINT(); user.GetCursorPos(ct.byref(p)); return p.x, p.y


def proc_name(h):
    pid = wt.DWORD(); user.GetWindowThreadProcessId(wt.HWND(h), ct.byref(pid))
    hp = kernel.OpenProcess(0x1000, False, pid.value)
    if not hp:
        return ""
    try:
        buf = ct.create_unicode_buffer(1024); n = wt.DWORD(1024)
        return Path(buf.value).stem.lower() if kernel.QueryFullProcessImageNameW(wt.HANDLE(hp), 0, buf, ct.byref(n)) else ""
    finally:
        kernel.CloseHandle(wt.HANDLE(hp))


def is_own(h):
    """Forkdive'ın kendi penceresi mi? (arayüz ya da çekirdek; başka Python programları değil)"""
    pid = wt.DWORD(); user.GetWindowThreadProcessId(wt.HWND(h), ct.byref(pid))
    return pid.value == CORE or proc_name(h) == "forkdive-ui"


def title(h):
    buf = ct.create_unicode_buffer(256); user.GetWindowTextW(wt.HWND(h), buf, 256); return buf.value


def windows():
    """Kullanıcının açık pencereleri, önden arkaya (simge durumundakiler dahil, Forkdive hariç)."""
    found = []
    @ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def each(h, _):
        if not user.IsWindowVisible(h) or not title(h):
            return True
        if user.GetWindowLongW(h, -20) & 0x08000080:   # araç penceresi veya odak almayan pencere
            return True
        cloaked = wt.DWORD(); dwm.DwmGetWindowAttribute(h, 14, ct.byref(cloaked), 4)
        if not cloaked.value and not is_own(h) and title(h) != "Program Manager":
            found.append(h)
        return True
    user.EnumWindows(each, 0)
    return found


def front():
    """Kullanıcının çalıştığı en öndeki gerçek pencere (Forkdive'ın kendisi hariç)."""
    fg = user.GetForegroundWindow()
    if fg and not is_own(fg):
        return fg
    return next((h for h in windows() if not user.IsIconic(h)), None)


def bring(h):
    if user.IsIconic(h): user.ShowWindow(h, 9)
    user.keybd_event(0x12, 0, 0, 0); user.keybd_event(0x12, 0, 2, 0)   # arka plandan odak kısıtını aşar
    user.SetForegroundWindow(h)


def give_focus():
    """Klavye girdisi Forkdive'ın çubuğuna gitmesin: odak bizdeyse alttaki pencereye ver."""
    fg = user.GetForegroundWindow()
    if fg and not is_own(fg):
        return
    h = front()
    if h:
        bring(h); time.sleep(0.08)


@contextlib.contextmanager
def clear_way(*points):
    """Hedef nokta Forkdive'ın bir penceresinin altındaysa o pencereyi hareket süresince gizle."""
    hidden = []
    try:
        for x, y in points:
            for _ in range(3):
                h = user.GetAncestor(user.WindowFromPoint(wt.POINT(int(x), int(y))) or 0, 2)
                if not h or not is_own(h):
                    break
                user.ShowWindow(h, 0); hidden.append(h)
        yield
    finally:
        for h in hidden:
            user.ShowWindow(h, 8)   # odak almadan geri göster


def _raw(rect):
    try:
        import mss
    except ImportError as e:
        raise OSError("Screen capture requires mss") from e
    x, y, w, h = rect
    with (mss.MSS() if hasattr(mss, "MSS") else mss.mss()) as m:
        s = m.grab({"left": x, "top": y, "width": w, "height": h})
    return Image.frombytes("RGB", s.size, s.bgra, "raw", "BGRX")


class MOUSEINPUT(ct.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ct.c_size_t)]
class KEYBDINPUT(ct.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ct.c_size_t)]
class _U(ct.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]
class INPUT(ct.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def _send(*items):
    arr = (INPUT * len(items))(*items)
    if user.SendInput(len(items), arr, ct.sizeof(INPUT)) != len(items):
        raise OSError("Windows refused the input (the window may be running as administrator)")


def _mouse(flags, data=0):
    i = INPUT(type=0); i.u.mi = MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, 0); return i


BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}


def _jump(x, y):
    user.SetCursorPos(int(x), int(y))


EXTENDED = {0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x5B, 0x2C, 0xAF, 0xAE, 0xAD, 0xB3, 0xB0, 0xB1}


def key(vk, up):
    e = INPUT(type=1)
    e.u.ki = KEYBDINPUT(0 if vk < 0xA6 else vk, user.MapVirtualKeyW(vk, 0),
                        (0x0008 if vk < 0xA6 else 0) | (0x0001 if vk in EXTENDED else 0) | (0x0002 if up else 0), 0, 0)
    _send(e)


def button(name, down):
    _send(_mouse(BUTTONS[name][0 if down else 1]))


def wheel(horizontal, sign):
    _send(_mouse(0x1000 if horizontal else 0x0800, 120 * sign))


def moved():
    _send(_mouse(0x0001))


def permissions():
    return []


def request_permissions():
    return None


def write(text):
    from hands import pause
    home = user.GetForegroundWindow()
    for n, ch in enumerate(text[:4000]):
        raw = ch.encode("utf-16-le")
        for i in range(0, len(raw), 2):
            unit = int.from_bytes(raw[i:i + 2], "little")
            d = INPUT(type=1); d.u.ki = KEYBDINPUT(0, unit, 0x0004, 0, 0)
            u = INPUT(type=1); u.u.ki = KEYBDINPUT(0, unit, 0x0004 | 0x0002, 0, 0)
            try:
                _send(d, u)
            except OSError:
                _send(u)
                raise
        pause(0.006)
        if n % 8 == 7 and user.GetForegroundWindow() != home:
            raise ValueError("the focused window changed while typing; the rest was not typed")


class RAWINPUTDEVICE(ct.Structure):
    _fields_ = [("usUsagePage", wt.USHORT), ("usUsage", wt.USHORT), ("dwFlags", wt.DWORD), ("hwndTarget", wt.HWND)]


BUTTON_VK = {0x001: 1, 0x004: 2, 0x010: 4, 0x040: 5, 0x100: 6}
MODIFIERS = {0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C, 0x14}


class Watcher:
    """Görev sürerken gerçek fare ve klavyeyi dinler. on_user(): kullanıcı araya girdi; on_stop(): iki kez Esc."""
    MOVE, WINDOW, DOUBLE = 24, 0.25, 0.45

    def __init__(self, on_user, on_stop):
        self.on_user, self.on_stop = on_user, on_stop
        self.last = -1e9          # kullanıcının son hareketi
        self.ignore = {0x77}      # bas-konuş tuşu araya girme sayılmaz
        self.hwnd = None
        self.path = []; self.esc = -1e9; self.esc_down = False; self.abs = None
        self.ready = threading.Event()
        threading.Thread(target=self._loop, daemon=True, name="watcher").start()
        self.ready.wait(3)

    def quiet(self):
        return time.monotonic() - self.last

    def _register(self, flags, hwnd):
        devs = (RAWINPUTDEVICE * 2)(RAWINPUTDEVICE(1, 2, flags, hwnd), RAWINPUTDEVICE(1, 6, flags, hwnd))
        return bool(user.RegisterRawInputDevices(devs, 2, ct.sizeof(RAWINPUTDEVICE)))

    def on(self):
        self.path.clear(); self.esc = -1e9; self.last = -1e9
        return self._register(0x100, self.hwnd)      # RIDEV_INPUTSINK: arka plandayken de

    def off(self):
        return self._register(0x001, None)           # RIDEV_REMOVE: boştayken işlemciyi yorma

    def _loop(self):
        user.CreateWindowExW.restype = wt.HWND
        user.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD] + [ct.c_int] * 4 + [wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
        self.hwnd = user.CreateWindowExW(0, "STATIC", "ForkdiveWatcher", 0, 0, 0, 0, 0, wt.HWND(-3), None, None, None)
        self.ready.set()
        user.GetRawInputData.argtypes = [wt.HANDLE, wt.UINT, wt.LPVOID, ct.POINTER(wt.UINT), wt.UINT]
        user.GetMessageW.argtypes = [ct.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
        user.DispatchMessageW.argtypes = [ct.POINTER(wt.MSG)]
        msg = wt.MSG(); buf = ct.create_string_buffer(128)
        while user.GetMessageW(ct.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x00FF:
                n = wt.UINT(128)
                got = user.GetRawInputData(wt.HANDLE(msg.lParam), 0x10000003, buf, ct.byref(n), 24)
                if 0 < got <= 128:
                    with contextlib.suppress(Exception):
                        self.feed(buf.raw[:got])
            user.DispatchMessageW(ct.byref(msg))

    def feed(self, raw, now=None):
        now = time.monotonic() if now is None else now
        if len(raw) < 32: return
        kind = int.from_bytes(raw[0:4], "little")
        if not int.from_bytes(raw[8:16], "little"):
            return                                   # aygıtı olmayan olay: SendInput, yani biz
        d = raw[24:]
        if kind == 0:
            btn = int.from_bytes(d[4:6], "little")
            x, y = (int.from_bytes(d[i:i + 4], "little", signed=True) for i in (12, 16))
            if any(btn & f and vk not in self.ignore for f, vk in BUTTON_VK.items()) or btn & 0x0C00:
                return self._user(now)
            if d[0] & 1:                             # mutlak konum bildiren aygıt (tablet, sanal makine)
                x, y, self.abs = (0, 0, (x, y)) if self.abs is None else (x - self.abs[0], y - self.abs[1], (x, y))
            if x or y:
                self.path = [(t, m) for t, m in self.path if now - t < self.WINDOW] + [(now, abs(x) + abs(y))]
                if sum(m for _, m in self.path) >= self.MOVE:
                    self._user(now)
        elif kind == 1:
            up, vk = d[2] & 1, int.from_bytes(d[6:8], "little")
            if vk == 0x1B:
                if up:
                    self.esc_down = False; return
                if self.esc_down:
                    return                           # tuş tekrarı
                self.esc_down = True
                if now - self.esc < self.DOUBLE:
                    self.esc = -1e9; self.on_stop(); return
                self.esc = now; return
            if up or vk in MODIFIERS or vk in self.ignore or vk == 0xFF:
                return
            import hands
            if hands.is_own(user.GetForegroundWindow() or 0):
                return                               # Forkdive'a yazıyor: bu bir talimat, araya girme değil
            self._user(now)

    def _user(self, now):
        self.last = now; self.path.clear(); self.on_user()
