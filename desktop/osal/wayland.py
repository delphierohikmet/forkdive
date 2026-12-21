"""Wayland. One RemoteDesktop session owns both input and the monitor streams."""
import atexit
import asyncio
import logging
import os
import subprocess
import tempfile
import threading
import uuid
from contextlib import nullcontext, suppress
from PIL import Image

ROOT = "/org/freedesktop/portal/desktop"
PORTAL = "org.freedesktop.portal."
DEST = PORTAL + "Desktop"
RD, SC, GS = (PORTAL + x for x in ("RemoteDesktop", "ScreenCast", "GlobalShortcuts"))


def local(rects, x, y):
    for (l, t, w, h), node in rects.items():
        if l <= x < l+w and t <= y < t+h:
            return node, x-l, y-t
    raise ValueError("Seçilen ekranın dışında bir nokta.")


def shortcut(signal, args, session):
    if signal in ("Activated", "Deactivated") and len(args) >= 2 and args[0] == session:
        return args[1], signal == "Activated"


class Portal:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.pending, self.handles = {}, {}
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        try:
            self.run(self.connect())
        except Exception:
            self.loop.call_soon_threadsafe(self.loop.stop)
            raise

    def run(self, coroutine):
        job = asyncio.run_coroutine_threadsafe(coroutine, self.loop)
        try:
            return job.result(150)
        except Exception as exc:
            job.cancel()
            raise OSError(f"Wayland masaüstü portalı kullanılamıyor. İzinleri denetleyin ({exc}).") from exc

    async def connect(self):
        from dbus_next.aio import MessageBus
        from dbus_next import Message, Variant
        self.message, self.v = Message, Variant
        self.bus = await MessageBus(negotiate_unix_fd=True).connect()
        self.bus.add_message_handler(self.signal)
        db = "org.freedesktop.DBus"
        await self.call(db, "AddMatch", "s", [f"type='signal',sender='{DEST}'"],
                        path="/org/freedesktop/DBus", dest=db)
        try:
            await self.call("org.freedesktop.host.portal.Registry", "Register", "sa{sv}",
                            [os.getenv("FORKDIVE_APP_ID", "dev.zers.forkdive"), {}])
        except OSError:  # pre-Registry portals
            pass

    def signal(self, m):
        if m.message_type.name != "SIGNAL" or not m.sender:
            return
        if m.interface == PORTAL+"Request" and m.member == "Response":
            future = self.pending.get(m.path)
            if future and not future.done():
                future.set_result(m.body)
        elif m.interface == PORTAL+"Session" and m.member == "Closed":
            owner = self.handles.pop(m.path, None)
            if owner:
                owner.closed()
        elif m.interface == GS and m.body and m.member in ("Activated", "Deactivated"):
            owner = self.handles.get(m.body[0])
            if owner:
                owner.event(m.member, m.body)

    async def call(self, interface, member, signature, body, path=ROOT, dest=DEST):
        msg = self.message(destination=dest, path=path, interface=interface, member=member,
                           signature=signature, body=body)
        reply = await asyncio.wait_for(self.bus.call(msg), 10)
        if reply.error_name:
            raise OSError(str(reply.body))
        return reply

    async def request(self, interface, method, signature="", args=(), **opts):
        token = "f" + uuid.uuid4().hex
        sender = self.bus.unique_name[1:].replace(".", "_")
        path = f"{ROOT}/request/{sender}/{token}"
        future = self.pending[path] = self.loop.create_future()
        try:
            opts["handle_token"] = self.v("s", token)
            await self.call(interface, method, signature+"a{sv}", [*args, opts])
            code, result = await asyncio.wait_for(future, 120)
            if code:
                raise OSError("İzin verilmedi veya işlem iptal edildi.")
            return {k: v.value for k,v in result.items()}
        except (asyncio.CancelledError, asyncio.TimeoutError):
            with suppress(OSError, asyncio.TimeoutError):
                await self.call(PORTAL+"Request", "Close", "", [], path)
            raise
        finally:
            self.pending.pop(path, None)

    async def create(self, interface, owner):
        result = await self.request(interface, "CreateSession",
                                    session_handle_token=self.v("s", "s"+uuid.uuid4().hex))
        owner.handle = result["session_handle"]
        self.handles[owner.handle] = owner

    async def close(self, owner):
        if owner.handle:
            path = owner.handle
            self.handles.pop(path, None)
            owner.closed()
            await self.call(PORTAL+"Session", "Close", "", [], path)


_lock = threading.RLock()
_bus = None


def portal():
    global _bus
    with _lock:
        if _bus is None:
            _bus = Portal()
        return _bus


class Stream:
    def __init__(self, fd, node):
        self.lock = threading.Lock()
        self.fd, self.pipe = fd, None
        try:
            self.open(node)
            self.size = self.frame().size
        except Exception:
            self.close()
            raise

    def open(self, node):
        import gi
        gi.require_version("Gst", "1.0")
        gi.require_version("GstApp", "1.0")
        from gi.repository import Gst, GstApp
        Gst.init(None)
        self.gst = Gst
        self.pipe = Gst.parse_launch(
            f"pipewiresrc fd={self.fd} path={int(node)} do-timestamp=true ! "
            "videoconvert ! video/x-raw,format=RGBx ! "
            "appsink name=image max-buffers=1 drop=true sync=false")
        self.sink = self.pipe.get_by_name("image")
        if self.pipe.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            raise OSError("GStreamer PipeWire bağlantısı kurulamadı.")

    def frame(self):
        with self.lock:
            if self.fd is None:
                raise OSError("Ekran paylaşımı kapatıldı.")
            try:
                return self._frame()
            except Exception as exc:
                raise OSError(f"PipeWire görüntüsü alınamadı ({exc}).") from exc

    def _frame(self):
        error = self.pipe.get_bus().pop_filtered(self.gst.MessageType.ERROR)
        if error:
            raise OSError(str(error.parse_error()[0]))
        sample = self.sink.try_pull_sample(30_000_000)
        if self.sink.is_eos():
            raise OSError("PipeWire ekran akışı kapandı.")
        sample = sample or self.sink.get_property("last-sample") or self.sink.try_pull_sample(5_000_000_000)
        if not sample:
            raise OSError("PipeWire görüntüsü alınamadı. Ekran paylaşımını denetleyin.")
        caps = sample.get_caps().get_structure(0)
        w, h = (caps.get_value(k) for k in ("width", "height"))
        buf = sample.get_buffer()
        return Image.frombytes("RGB", (w,h), buf.extract_dup(0, buf.get_size()), "raw", "RGBX")

    def close(self):
        with self.lock:
            if self.fd is not None:
                if self.pipe is not None:
                    self.pipe.set_state(self.gst.State.NULL)
                with suppress(OSError):
                    os.close(self.fd)
                self.fd = None


class Desktop:
    handle = None

    def __init__(self):
        self.rects, self.streams = {}, {}

    async def start(self, p):
        import userdata
        path = userdata.DIR / "wayland.token"
        v = p.v
        await p.create(RD, self)
        try:
            version = await p.call("org.freedesktop.DBus.Properties", "Get", "ss", [RD, "version"])
            opts = {}
            if version.body[0].value >= 2:
                opts["persist_mode"] = v("u", 2)
                if path.exists() and path.stat().st_size:
                    opts["restore_token"] = v("s", path.read_text().strip())
            try:
                await p.request(RD, "SelectDevices", "o", [self.handle], types=v("u",3), **opts)
            except OSError:
                # A rejected restore token must not prevent a fresh grant next time.
                if "restore_token" in opts:
                    path.unlink(missing_ok=True)
                raise
            await p.request(SC, "SelectSources", "o", [self.handle], multiple=v("b",True), types=v("u",1))
            info = await p.request(RD, "Start", "os", [self.handle,""])
            if info.get("devices",0) & 3 != 3 or not info.get("streams"):
                raise OSError("Klavye, fare ve ekran paylaşımına izin verin.")
            if info.get("restore_token"):
                path.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
                    f.write(info["restore_token"])
                try:
                    os.replace(f.name, path)
                finally:
                    with suppress(FileNotFoundError):
                        os.unlink(f.name)
            elif "restore_token" in opts:
                path.unlink(missing_ok=True)
            right = 0
            for node, props in info["streams"]:
                reply = await p.call(SC, "OpenPipeWireRemote", "oa{sv}", [self.handle,{}])
                stream = self.streams[node] = Stream(reply.unix_fds[reply.body[0]], node)
                x,y = props["position"].value if "position" in props else (right,0)
                w,h = props["size"].value if "size" in props else stream.size
                self.rects[x,y,w,h] = node
                right = max(right,x+w)
            x,y,w,h = min(self.rects)
            self.point = x+w//2,y+h//2
        except BaseException:
            await p.close(self)
            raise

    def closed(self):
        self.handle = None
        for stream in self.streams.values():
            stream.close()
        self.streams.clear()

    def notify(self, method, signature, *args):
        if not self.handle:
            raise OSError("Uzak masaüstü oturumu kapatıldı.")
        p = portal()
        p.run(p.call(RD, "Notify"+method, "oa{sv}"+signature, [self.handle,{},*args]))


_desktop = None


def desktop():
    global _desktop
    with _lock:
        if _desktop and not _desktop.handle:
            _desktop = None
            raise OSError("Ekran paylaşımı kapatıldı. Yeniden izin verin.")
        if not _desktop:
            d = Desktop()
            portal().run(d.start(portal()))
            _desktop = d
        return _desktop


@atexit.register
def _shutdown():
    if _desktop and _desktop.handle:
        _desktop.closed()


def displays():
    return sorted(desktop().rects)


def cursor():
    return desktop().point


def _raw(rect):
    d = desktop()
    x,y,w,h = rect
    output = Image.new("RGB", (w,h))
    for (l,t,width,height),node in d.rects.items():
        if x+w > l and y+h > t and x < l+width and y < t+height:
            stream = d.streams.get(node)
            if not stream:
                raise OSError("Ekran paylaşımı kapatıldı.")
            img = stream.frame()
            output.paste(img.resize((width,height), Image.Resampling.LANCZOS), (l-x,t-y))
    return output


def _jump(x,y):
    d = desktop()
    # Interpolated motion may cross a gap between selected monitors.
    x,y = min(((min(max(x,l),l+w-1),min(max(y,t),t+h-1)) for l,t,w,h in d.rects),
              key=lambda point: (x-point[0])**2 + (y-point[1])**2)
    d.notify("PointerMotionAbsolute","udd",*local(d.rects,x,y))
    d.point = x,y


def button(name,down):
    if not down and not (_desktop and _desktop.handle):
        return
    desktop().notify("PointerButton","iu",{"left":272,"right":273,"middle":274}[name],int(down))


def wheel(horizontal,sign):
    desktop().notify("PointerAxisDiscrete","ui",int(horizontal),sign if horizontal else -sign)


def key(vk,up):
    from .keysyms import keysym
    if up and not (_desktop and _desktop.handle):
        return
    desktop().notify("KeyboardKeysym","iu",keysym(vk),int(not up))


def write(text):
    import hands
    # Keysyms outside the active layout are dropped by several compositors.
    try:
        subprocess.run(["wl-copy","--type","text/plain;charset=utf-8"], input=text[:4000].encode(),
                       check=True, timeout=4)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError("Metin için wl-clipboard kurun ve pano erişimine izin verin.") from exc
    hands.tap("ctrl+v")


def windows(): return []
def front(): return None
def title(h): return ""
def proc_name(h): return ""
def bring(h): return False
def give_focus(): return None
def clear_way(*points):
    for x,y in points:
        local(desktop().rects,x,y)
    return nullcontext()


def permissions():
    return [{"id":"portal","ok":bool(_desktop and _desktop.handle),
             "text":"Ekran paylaşımına, fare ve klavye denetimine izin verin."}]


def request_permissions():
    desktop()


class Watcher:
    # RemoteDesktop cannot observe physical input or read pointer position.
    def __init__(self,on_user,on_stop):
        self.ignore = {0x77}

    def on(self): return None
    def off(self): return None
    def quiet(self): return float("inf")

def trigger(vk):
    if 112 <= vk <= 135:
        return f"F{vk-111}"
    if 48 <= vk <= 57 or 65 <= vk <= 90:
        return chr(vk).lower()
    return {32:"space",13:"Return",9:"Tab",45:"Insert",36:"Home",35:"End",
            33:"Page_Up",34:"Page_Down",19:"Pause"}.get(vk)


class _Binding:
    name = ""
    handle = None
    down = False

    def __init__(self, on_toggle, on_ptt):
        self.toggle, self.ptt = on_toggle, on_ptt

    async def bind(self, p, vk):
        await p.create(GS, self)
        try:
            shortcuts = []
            for ident, label, keyname in (("toggle","Forkdive göster/gizle","CTRL+ALT+space"),
                                          ("ptt","Bas konuş",trigger(vk))):
                props = {"description":p.v("s",label)}
                if keyname:
                    props["preferred_trigger"] = p.v("s",keyname)
                shortcuts.append([ident,props])
            result = await p.request(GS,"BindShortcuts","oa(sa{sv})s",[self.handle,shortcuts,""])
            for ident, props in result.get("shortcuts",[]):
                if ident == "toggle" and "trigger_description" in props:
                    self.name = props["trigger_description"].value
        except BaseException:
            await p.close(self)
            raise

    def closed(self):
        self.name, self.handle = "", None
        if self.down:
            self.down = False
            self.ptt(False)

    def event(self, signal, args):
        action = shortcut(signal,args,self.handle)
        if action:
            ident, down = action
            if ident == "toggle" and down:
                self.toggle()
            elif ident == "ptt" and down != self.down:
                self.down = down
                self.ptt(down)


class Global:
    can_capture = False
    binding = None

    def __init__(self, on_toggle, on_ptt):
        self.callbacks = on_toggle, on_ptt

    @property
    def name(self):
        return self.binding.name if self.binding else ""

    def start(self, vk):
        self.stop()
        self.vk = vk
        p = portal()
        binding = self.binding = _Binding(*self.callbacks)
        # The compositor may open its own shortcut picker. Never block Qt on it.
        self.job = asyncio.run_coroutine_threadsafe(binding.bind(p, vk), p.loop)
        self.job.add_done_callback(self._report)

    def _report(self, job):
        if not job.cancelled() and job.exception():
            logging.warning("Wayland kısayollarına izin verin (%s).", job.exception())

    def set_ptt(self, vk):
        if not self.binding or vk != self.vk:
            self.start(vk)

    def stop(self):
        binding, self.binding = self.binding, None
        if binding:
            self.job.cancel()
            p = portal()
            asyncio.run_coroutine_threadsafe(p.close(binding), p.loop)

    def capture(self, done, seconds=10):
        done(None)
