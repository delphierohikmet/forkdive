"""macOS 14+. Quartz points throughout; ScreenCaptureKit returns backing pixels."""
import contextlib
import os
from pathlib import Path
import subprocess
import threading
import time
from collections import deque

import AppKit as A
import ApplicationServices as AX
import Quartz as Q
import ScreenCaptureKit as SC
from PIL import Image
from i18n import t
from osal.power import awake


def ready():
    """False on the lock screen."""
    return not (Q.CGSessionCopyCurrentDictionary() or {}).get("CGSSessionScreenIsLocked", False)


def permissions():
    return [dict(id=k, ok=bool(test()), text=text) for k, test, text in (
        ("accessibility", AX.AXIsProcessTrusted, t("allow.accessibility")),
        ("screen", Q.CGPreflightScreenCaptureAccess, t("allow.screen")),
        ("input", Q.CGPreflightListenEventAccess, t("allow.input")))]


def request_permissions():
    AX.AXIsProcessTrustedWithOptions({AX.kAXTrustedCheckOptionPrompt: True})
    Q.CGRequestScreenCaptureAccess()
    Q.CGRequestListenEventAccess()


def _rect(r):
    return tuple(round(n) for n in (r.origin.x, r.origin.y, r.size.width, r.size.height))


def _screens():
    err, ids, count = Q.CGGetActiveDisplayList(64, None, None)
    if err or not count:
        raise OSError("No active display was found")
    return {_rect(Q.CGDisplayBounds(i)): i for i in ids[:count]}


def displays():
    return sorted(_screens())


def cursor():
    p = Q.CGEventGetLocation(Q.CGEventCreate(None))
    return p.x, p.y


def _own(pid, name):
    return pid in (os.getpid(), os.getppid()) or str(name).casefold() in {
        "forkdive", "forkdive-ui", "forkdive core"}


def _wait(start, *args):
    ready, result = threading.Event(), []
    def done(value, error):
        result.extend((value, error))
        ready.set()
    start(*args, done)
    if not ready.wait(5):
        raise OSError("Screen capture timed out")
    if result[0] is None:
        raise OSError(f"{t('allow.screen')} {result[1]}")
    return result[0]


def _raw(rect):
    display = _screens().get(tuple(rect))
    content = _wait(SC.SCShareableContent.getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_,
                    False, True)
    screen = next((d for d in content.displays() if d.displayID() == display), None)
    if screen is None:
        raise OSError("The display changed, retry the action")
    exclude = [a for a in content.applications() if _own(a.processID(), a.applicationName())]
    filt = SC.SCContentFilter.alloc().initWithDisplay_excludingApplications_exceptingWindows_(screen, exclude, [])
    cfg = SC.SCStreamConfiguration.alloc().init()
    scale = filt.pointPixelScale()
    cfg.setWidth_(round(rect[2] * scale))
    cfg.setHeight_(round(rect[3] * scale))
    cfg.setShowsCursor_(False)
    img = _wait(SC.SCScreenshotManager.captureImageWithFilter_configuration_completionHandler_, filt, cfg)
    data = Q.CGDataProviderCopyData(Q.CGImageGetDataProvider(img))
    size = Q.CGImageGetWidth(img), Q.CGImageGetHeight(img)
    return Image.frombytes("RGB", size, bytes(data), "raw", "BGRX", Q.CGImageGetBytesPerRow(img))


def _rows():
    return Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly |
                                        Q.kCGWindowListExcludeDesktopElements, 0) or []


def windows():
    return [(r["kCGWindowOwnerPID"], r["kCGWindowNumber"]) for r in _rows()
            if not r["kCGWindowLayer"] and not _own(r["kCGWindowOwnerPID"], r.get("kCGWindowOwnerName"))]


def _app(pid):
    return A.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)


def proc_name(h):
    app = _app(h[0])
    return (app.localizedName() or "").lower() if app else ""


def title(h):
    return next((r.get("kCGWindowName") or r.get("kCGWindowOwnerName", "")
                 for r in _rows() if r["kCGWindowNumber"] == h[1]), "")


def front():
    return next(iter(windows()), None)


def _get(el, attr):
    err, val = AX.AXUIElementCopyAttributeValue(el, "AX" + attr, None)
    return None if err else val


def _window(h):
    app = AX.AXUIElementCreateApplication(h[0])
    AX.AXUIElementSetMessagingTimeout(app, 0.1)
    wins = _get(app, "Windows") or []
    if len(wins) == 1:
        return wins[0]
    name = title(h)
    return next((w for w in wins if _get(w, "Title") == name), None)


def bring(h):
    app = _app(h[0])
    win = _window(h)
    if not app or not win or not app.activateWithOptions_(A.NSApplicationActivateIgnoringOtherApps):
        raise ValueError("Window not found, or the Accessibility permission is missing")
    if AX.AXUIElementPerformAction(win, "AXRaise"):
        raise OSError("Could not bring the window to the front")


def give_focus():
    app = A.NSWorkspace.sharedWorkspace().frontmostApplication()
    if app and _own(app.processIdentifier(), app.localizedName()):
        h = front()
        if not h:
            raise ValueError("Open the target window first")
        bring(h)
        time.sleep(.08)


@contextlib.contextmanager
def clear_way(*points):
    hidden = []
    try:
        for r in _rows():
            pid = r["kCGWindowOwnerPID"]
            if _own(pid, r.get("kCGWindowOwnerName")):
                b = r["kCGWindowBounds"]
                if any(0 <= x-b["X"] < b["Width"] and 0 <= y-b["Y"] < b["Height"] for x, y in points):
                    app = _app(pid)
                    if app and not app.isHidden() and app.hide():
                        hidden.append(app)
        if hidden:
            time.sleep(.1)
        yield
    finally:
        for app in hidden:
            app.unhide()


def apps():
    out = {}
    for root in (Path("/System/Applications"), Path("/Applications"), Path.home() / "Applications"):
        for pattern in ("*.app", "Utilities/*.app"):
            for path in root.glob(pattern):
                out[path.stem] = str(path)
    return out


def launch(path):
    if not Path(path).is_absolute() or not path.endswith(".app"):
        raise ValueError("Invalid application path")
    if subprocess.run(["/usr/bin/open", path], capture_output=True).returncode:
        raise OSError(f"Cannot launch {path}")


def read(hwnds, timeout=.4):
    from tabs import Tab
    until, out = time.monotonic() + timeout, []
    for h in hwnds:
        if time.monotonic() >= until:
            break
        win = _window(h)
        queue = deque([win] if win else [])
        while queue and time.monotonic() < until:
            node = queue.popleft()
            role = _get(node, "Role")
            if role in ("AXWebArea", "AXMenuBar", "AXTable", "AXOutline"):
                continue
            if role == "AXTabGroup":
                for el in _get(node, "Tabs") or _get(node, "Children") or []:
                    if time.monotonic() >= until:
                        break
                    if _get(el, "Role") in ("AXRadioButton", "AXTab", "AXButton"):
                        name = _get(el, "Title") or _get(el, "Description")
                        if name:
                            out.append(Tab(h, str(name), bool(_get(el, "Value")), el))
                break
            queue.extend(_get(node, "Children") or [])
    return out


def select(tab, timeout=1.5):
    if AX.AXUIElementPerformAction(tab.el, "AXPress"):
        raise ValueError("Tab not found")
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if _get(tab.el, "Value") or _get(tab.el, "Selected"):
            return
        time.sleep(.03)
    raise ValueError("Could not confirm the tab change")

# Windows VK -> Carbon virtual keycode
CODES = {**dict(zip(range(65, 91), (0,11,8,2,14,3,5,4,34,38,40,37,46,45,31,35,12,15,1,17,32,9,13,7,16,6))),
         **dict(zip(range(48, 58), (29,18,19,20,21,23,22,26,28,25))),
         **dict(zip(range(112, 132), (122,120,99,118,96,97,98,100,101,109,103,111,105,107,113,106,64,79,80,90))),
         8:51, 9:48, 13:36, 16:56, 17:59, 18:58, 20:57, 27:53, 32:49, 33:116,
         34:121, 35:119, 36:115, 37:123, 38:126, 39:124, 40:125, 45:114, 46:117,
         91:55, 92:54, 186:41, 187:24, 188:43, 189:27, 190:47, 191:44, 192:50,
         219:33, 220:42, 221:30, 222:39}
VKS = {v:k for k,v in CODES.items()} | {60:16, 61:18, 62:17}
FLAGS = {16:1<<17, 17:1<<18, 18:1<<19, 91:1<<20, 92:1<<20}
TAG = 0x464F524B
_flags = 0
_drag = None
_click = (None, 0, 0)


def _post(event):
    if event is None or not AX.AXIsProcessTrusted():
        raise OSError(t("allow.accessibility"))
    Q.CGEventSetIntegerValueField(event, Q.kCGEventSourceUserData, TAG)
    Q.CGEventSetFlags(event, _flags)
    Q.CGEventPost(Q.kCGHIDEventTap, event)


def key(vk, up):
    global _flags
    if vk not in CODES:
        raise ValueError(f"Unsupported macOS key {vk}")
    mask = FLAGS.get(vk, 0)
    _flags = _flags & ~mask if up else _flags | mask
    try:
        _post(Q.CGEventCreateKeyboardEvent(None, CODES[vk], not up))
    except BaseException:
        _flags &= ~mask
        raise


def write(text):
    import hands
    target = front()
    if not target:
        raise ValueError("Open the target window first")
    for ch in text:
        hands.check()
        if front() != target:
            raise ValueError("Focus changed while typing")
        def send(down):
            event = Q.CGEventCreateKeyboardEvent(None, 0, down)
            Q.CGEventKeyboardSetUnicodeString(event, len(ch.encode("utf-16-le")) // 2, ch)
            _post(event)
        try:
            send(True)
        finally:
            send(False)
        hands.pause(.006)


def _jump(x, y):
    kind = 5 if _drag is None else (6, 7, 27)[_drag]
    _post(Q.CGEventCreateMouseEvent(None, kind, (x,y), _drag or 0))


def button(name, down):
    global _drag, _click
    i = ("left", "right", "middle").index(name)
    p = cursor()
    if down:
        last, when, count = _click
        now = time.monotonic()
        _click = ((i,p), now, count+1 if last == (i,p) and now-when < .4 else 1)
    event = Q.CGEventCreateMouseEvent(None, (1,3,25)[i] + int(not down), p, i)
    Q.CGEventSetIntegerValueField(event, Q.kCGMouseEventClickState, _click[2])
    _post(event)
    _drag = i if down else None


def wheel(horizontal, sign):
    _post(Q.CGEventCreateScrollWheelEvent(None, Q.kCGScrollEventUnitLine, 2,
                                          0 if horizontal else sign, -sign if horizontal else 0))


def decode(kind, event):
    field = lambda k: Q.CGEventGetIntegerValueField(event, k)
    if field(Q.kCGEventSourceUserData) == TAG:
        return None
    if kind in (10, 11, 12):
        if field(Q.kCGKeyboardEventAutorepeat):
            return None
        vk = VKS.get(field(Q.kCGKeyboardEventKeycode), 0)
        return vk, bool(Q.CGEventGetFlags(event) & FLAGS.get(vk, 0)) if kind == 12 else kind == 10
    if kind in (1,2,3,4,25,26):
        return {0:1,1:2,2:4,3:5,4:6}.get(field(Q.kCGMouseEventButtonNumber), 0), kind in (1,3,25)
    return 0, True


class _Tap:
    loop = None

    def _start(self, kinds):
        if self.loop:
            return
        ready = threading.Event()
        def run():
            def callback(proxy, kind, event, ref):
                if kind in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
                    Q.CGEventTapEnable(tap, True)
                else:
                    msg = decode(kind, event)
                    if msg:
                        self.feed(*msg, kind, event)
                return event
            tap = Q.CGEventTapCreate(Q.kCGSessionEventTap, Q.kCGHeadInsertEventTap,
                                     Q.kCGEventTapOptionListenOnly, sum(1<<k for k in kinds), callback, None)
            if tap:
                source = Q.CFMachPortCreateRunLoopSource(None, tap, 0)
                self.loop = Q.CFRunLoopGetCurrent()
                Q.CFRunLoopAddSource(self.loop, source, Q.kCFRunLoopCommonModes)
                Q.CGEventTapEnable(tap, True)
            ready.set()
            if tap:
                Q.CFRunLoopRun()
                Q.CFMachPortInvalidate(tap)
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        if not ready.wait(3) or not self.loop:
            raise OSError(t("allow.input"))

    def off(self):
        if self.loop:
            Q.CFRunLoopStop(self.loop)
            if threading.current_thread() != self.thread:
                self.thread.join(1)
            self.loop = None


class Watcher(_Tap):
    def __init__(self, on_user, on_stop):
        self.on_user, self.on_stop = on_user, on_stop
        self.ignore = {119}
        self.last = -1e9

    def quiet(self):
        return time.monotonic() - self.last

    def on(self):
        self.esc = self.last = -1e9
        self.path = deque()
        self._start((1,3,5,6,7,10,22,25,27))

    def feed(self, vk, down, kind, event):
        now = time.monotonic()
        if vk == 27:
            if now - self.esc < .45:
                self.esc = -1e9
                self.on_stop()
            else:
                self.esc = now
            return
        if vk in self.ignore:
            return
        if kind in (5,6,7,27):
            delta = sum(abs(Q.CGEventGetIntegerValueField(event, k))
                        for k in (Q.kCGMouseEventDeltaX, Q.kCGMouseEventDeltaY))
            self.path.append((now, delta))
            while self.path and now-self.path[0][0] > .25:
                self.path.popleft()
            if sum(d for _,d in self.path) < 24:
                return
            self.path.clear()
        if kind == 10:
            app = A.NSWorkspace.sharedWorkspace().frontmostApplication()
            if app and _own(app.processIdentifier(), app.localizedName()):
                return
        self.last = now
        self.on_user()


class Global(_Tap):
    name = ""
    can_capture = True
    pending = None
    down = False

    def __init__(self, on_toggle, on_ptt):
        self.toggle, self.ptt = on_toggle, on_ptt
        self.lock = threading.RLock()

    def start(self, vk):
        self.set_ptt(vk)
        self._start((1,2,3,4,10,11,12,25,26))
        self.name = "Ctrl+Option+Space"

    def set_ptt(self, vk):
        if self.down:
            self.down = False
            self.ptt(False)
        self.vk = vk

    def stop(self):
        self.off()
        self.name = ""
        self.set_ptt(None)
        self._finish(None)

    def capture(self, done, seconds=10):
        self._finish(None)
        self.set_ptt(self.vk)
        with self.lock:
            self.timer = threading.Timer(seconds, self._finish, (None,))
            self.timer.daemon = True
            self.pending = done
            self.timer.start()

    def _finish(self, vk):
        with self.lock:
            if self.pending:
                done, self.pending = self.pending, None
                self.timer.cancel()
                done(vk)

    def feed(self, vk, down, kind, event):
        if self.pending:
            if down and vk not in (0,1,2):
                self._finish(None if vk == 27 else vk)
        elif down and vk == 32 and Q.CGEventGetFlags(event) & 0x1e0000 == 0xc0000:
            self.toggle()
        elif vk == self.vk and self.down != down:
            self.down = down
            self.ptt(down)
