"""Native smoke checks are strictly opt-in. No real input in the regular suite."""
import contextlib
import ctypes
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[1] / "desktop"
sys.path.insert(0, str(ROOT))
import hands
import keys
from osal import wayland, x11


class PlatformTests(unittest.TestCase):
    def setUp(self):
        hands.resume()

    def test_combos(self):
        for platform in ("darwin", "win32", "linux"):
            with patch.object(sys, "platform", platform):
                self.assertEqual(hands.vks("ctrl+c"), [17, 67])
                self.assertEqual(hands.vks("cmd+c"), [91, 67])
                self.assertEqual(hands.vks("win+f8"), [91, 119])
                if platform != "win32":
                    self.assertEqual(hands.vks("ctrl++"), [17, 16, 187])

    def test_scaled_displays(self):
        screens = [(-1440, -100, 1440, 900), (0, 0, 1536, 864), (1536, 50, 800, 600)]
        for i, scale in enumerate((2, 1.25, 1)):
            x, y, w, h = screens[i]
            shot = hands.Shot(b"", int(w*scale), int(h*scale), screens[i])
            with patch.object(hands, "cursor", return_value=(x, y)):
                self.assertEqual(hands.current_display(screens), i)
            self.assertEqual(shot.to_picture(x+w/2, y+h/2), (shot.width//2, shot.height//2))
            self.assertEqual(shot.to_screen(0, 0), (x+.5/scale, y+.5/scale))
            self.assertLess(shot.to_screen(shot.width, 0)[0], x+w)
            with self.assertRaises(ValueError):
                shot.to_screen(-1, 0)
        self.assertEqual(wayland.local(dict(zip(screens, (7, 9, 11))), -1, 5), (7, 1439, 105))
        with self.assertRaises(ValueError):
            wayland.local({screens[0]: 7}, 0, 0)

    def test_failed_chord(self):
        calls = []
        def key(vk, up):
            calls.append((vk, up))
            if vk == 67:
                raise OSError("denied")
        with patch.object(hands, "give_focus"), patch.object(hands.native, "key", key):
            with self.assertRaises(OSError):
                hands.hold("ctrl+c")
        self.assertEqual(calls[-1], (17, True))
        self.assertFalse(hands._keys)

    def test_interrupted_drag(self):
        with patch.object(hands, "clear_way", return_value=contextlib.nullcontext()), \
                patch.object(hands, "move"), patch.object(hands.native, "button") as button, \
                patch.object(hands, "pause", side_effect=[None, hands.Interrupted("stop")]):
            with self.assertRaises(hands.Interrupted):
                hands.drag([(0, 0), (1, 1)])
            self.assertEqual([c.args for c in button.call_args_list], [("left", True), ("left", False)])
        self.assertFalse(hands._buttons)

    def test_wayland_signals(self):
        events = []
        g = wayland._Binding(lambda: events.append("toggle"), events.append)
        g.handle = "/mine"
        for session, ident in (("/other", "toggle"), ("/mine", "ptt"), ("/mine", "toggle")):
            for signal in ("Activated", "Activated" if ident == "ptt" else "Deactivated", "Deactivated"):
                g.event(signal, [session, ident, 0, {}])
        self.assertEqual(events, [True, False, "toggle"])
        self.assertEqual(wayland.trigger(119), "F8")

    def test_xi2(self):
        self.assertEqual(x11.keysym(119), 0xffc5)
        self.assertEqual(x11.keysym(67), ord("c"))
        for kind, expected in ((13, (119, True)), (14, (119, False)), (15, (4, True))):
            self.assertIsNone(x11.raw_event(kind, 2, 7, {7}, lambda _: 119))
            self.assertEqual(x11.raw_event(kind, 2, 8, {7}, lambda _: 119), expected)

    def test_quartz(self):
        q = NS(kCGEventSourceUserData="tag", kCGKeyboardEventAutorepeat="repeat",
               kCGKeyboardEventKeycode="code", CGEventGetIntegerValueField=lambda e,k: e.get(k, 0))
        with patch.dict(sys.modules, Quartz=q, ApplicationServices=Mock(), AppKit=Mock(), ScreenCaptureKit=Mock()):
            mac = NS(**runpy.run_path(str(ROOT / "osal/mac.py")))
        self.assertEqual(mac.CODES[17], 59)
        self.assertEqual(mac.CODES[91], 55)
        self.assertEqual(mac.decode(10, {"code":100}), (119, True))
        self.assertEqual(mac.decode(11, {"code":100}), (119, False))
        self.assertIsNone(mac.decode(10, {"tag":mac.TAG}))
        self.assertIsNone(mac.decode(10, {"repeat":1}))

    def test_win_raw(self):
        with patch.object(ctypes, "windll", Mock(), create=True), patch.object(ctypes, "WinDLL", Mock(), create=True):
            win = NS(**runpy.run_path(str(ROOT / "osal/win.py")))
        w = object.__new__(win.Watcher)
        w.ignore, w.path, w.on_user = set(), [], Mock()
        for dev in (0, 1):
            w.feed(bytes(8) + bytes([dev]) + bytes(19) + bytes([1]) + bytes(19))
        w.on_user.assert_called_once_with()

    @unittest.skipUnless(sys.platform == "win32", "Windows polling")
    def test_ptt(self):
        held, events = set(), []
        g = keys.Global(Mock(), events.append)
        g.timer = Mock()
        g.pressed = held.__contains__
        g.set_ptt(119)
        held.add(119)
        g.poll()
        g.poll()
        held.clear()
        g.poll()
        g.capture(events.append)
        held.update([1, 2, 5])
        g.poll()
        self.assertEqual(events, [True, False, 5])


class PortalTests(unittest.IsolatedAsyncioTestCase):
    async def test_single_session_restore(self):
        d = wayland.Desktop()
        p = Mock()
        p.v = lambda signature, value: NS(value=value)
        async def create(interface, owner):
            owner.handle = "/session"
        p.create = AsyncMock(side_effect=create)
        p.call = AsyncMock(side_effect=[NS(body=[NS(value=2)]), NS(body=[0], unix_fds=[42])])
        props = {"position": NS(value=(-800, 0)), "size": NS(value=(800, 600))}
        p.request = AsyncMock(side_effect=[{}, {}, {"devices": 3, "streams": [(5, props)],
                                                   "restore_token": "renewed"}])
        with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules, userdata=NS(DIR=Path(root))), \
                patch.object(wayland, "Stream") as stream:
            token = Path(root) / "wayland.token"
            token.write_text("old")
            await d.start(p)
            self.assertEqual(token.read_text(), "renewed")
            stream.assert_called_once_with(42, 5)
        p.create.assert_awaited_once_with(wayland.RD, d)
        calls = p.request.await_args_list
        self.assertEqual([c.args[1] for c in calls], ["SelectDevices", "SelectSources", "Start"])
        self.assertEqual(calls[0].kwargs["restore_token"].value, "old")
        self.assertTrue(all(c.args[3][0] == "/session" for c in calls))
        self.assertEqual(d.rects, {(-800, 0, 800, 600): 5})
        d.closed()
        stream.return_value.close.assert_called_once()


@unittest.skipUnless(os.getenv("FORKDIVE_REAL") == "1", "requires a dedicated desktop")
class DesktopSmoke(unittest.TestCase):
    def test_frame(self):
        screens = hands.displays()
        shot = hands.grab(screens[hands.current_display(screens)], 320)
        self.assertTrue(shot.jpeg.startswith(bytes([255, 216])))
        self.assertIsInstance(hands.windows(), list)

    def test_listener(self):
        w = hands.Watcher(lambda: None, lambda: None)
        try:
            w.on()
            self.assertGreaterEqual(w.quiet(), 0)
        finally:
            w.off()
