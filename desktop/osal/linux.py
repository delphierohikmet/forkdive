"""Linux session selection and XDG applications."""
import os
from .power import awake

if os.getenv("XDG_SESSION_TYPE") == "wayland" or (
        os.getenv("WAYLAND_DISPLAY") and os.getenv("XDG_SESSION_TYPE") != "x11"):
    from .wayland import *
    from .wayland import _jump, _raw
else:
    from .x11 import *
    from .x11 import _jump, _raw


def apps():
    try:
        from gi.repository import Gio
        return {a.get_display_name(): a.get_id() for a in Gio.AppInfo.get_all()
                if a.should_show() and a.get_id()}
    except Exception as exc:
        raise OSError(f"Cannot list applications with Gio: {exc}") from exc


def launch(path):
    try:
        from gi.repository import Gio
        app = Gio.DesktopAppInfo.new(path)
        if not app or not app.launch([], None):
            raise ValueError("application unavailable")
    except Exception as exc:
        raise OSError(f"Cannot launch {path}: {exc}") from exc
