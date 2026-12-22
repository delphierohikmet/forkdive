"""Application controller and entry point for the Forkdive Qt interface."""
from __future__ import annotations

import sys
from typing import Callable

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication

import i18n

from . import platform, theme
from .bar import BarWindow
from .pipe import CorePipe, SingleInstance, pipe_name_from_env
from .protocol import (
    CoreEvent,
    HideEvent,
    LevelEvent,
    PeekEvent,
    QuitEvent,
    SettingsEvent,
    SettingsState,
    ShowEvent,
    ToggleEvent,
    UiEvent,
    cmd_simple,
)
from .settings import SettingsWindow


class UiApp(QObject):
    """Wires ``CorePipe``, ``BarWindow``, ``SettingsWindow``, and ``SingleInstance``."""

    quit_requested = Signal()

    def __init__(
        self,
        pipe_name: str | None = None,
        spawn_core: Callable[[], None] | None = None,
        *,
        single: SingleInstance | None = None,
        quit_app: bool = False,
        retry_ms: int = 100,
        max_retries: int = 100,
        reconnect_ms: int = 300,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._quit_app = quit_app
        self._quitting = False
        self.single = single
        self.last_settings: SettingsState | None = None
        self.settings: SettingsWindow | None = None

        self.pipe = CorePipe(
            pipe_name=pipe_name,
            spawn_core=spawn_core,
            retry_ms=retry_ms,
            max_retries=max_retries,
            reconnect_ms=reconnect_ms,
            parent=self,
        )
        self.bar = BarWindow(self.pipe.send, self.open_settings, self.quit)

        self.pipe.received.connect(self.handle)
        self.pipe.connection_changed.connect(self.bar.set_connected)
        if self.single is not None:
            self.single.wake_requested.connect(self.bar.show_bar)

        self._connect_theme_changes()

    def _connect_theme_changes(self) -> None:
        try:
            hints = QGuiApplication.styleHints()
            if hasattr(hints, "colorSchemeChanged"):
                hints.colorSchemeChanged.connect(lambda *_: self.refresh_theme())
        except Exception:
            pass

    def refresh_theme(self) -> None:
        palette = theme.current_palette()
        self.bar.apply_theme(palette)
        if self.settings is not None:
            self.settings.apply_theme(palette)

    def start(self) -> None:
        self.pipe.start()
        self.bar.show_bar()

    def handle(self, event: CoreEvent) -> None:
        if isinstance(event, UiEvent):
            self.bar.apply(event.state)
        elif isinstance(event, LevelEvent):
            self.bar.set_level(event.value)
        elif isinstance(event, ShowEvent):
            self.bar.show_bar()
        elif isinstance(event, HideEvent):
            self.bar.hide_bar(notify=False)
        elif isinstance(event, ToggleEvent):
            if self.bar.is_shown:
                self.bar.hide_bar(notify=False)
            else:
                self.bar.show_bar()
        elif isinstance(event, PeekEvent):
            self.bar.peek()
        elif isinstance(event, SettingsEvent):
            self.last_settings = event.state
            if event.state.value.lang and i18n.use(event.state.value.lang):
                self.bar.retranslate()
                if self.settings is not None:
                    self.settings.retranslate()
            if self.settings is not None:
                self.settings.apply(event.state)
        elif isinstance(event, QuitEvent):
            self.quit(notify_core=False)

    def open_settings(self) -> None:
        if self.settings is None:
            self.settings = SettingsWindow(self.pipe.send)
            self.settings.closed.connect(self._on_settings_closed)
        if self.last_settings is not None:
            self.settings.apply(self.last_settings)
        self.settings.show()
        self.settings.raise_()
        self.settings.activateWindow()

    def _on_settings_closed(self) -> None:
        self.settings = None

    def cleanup(self, *, graceful: bool = False) -> None:
        self.pipe.stop(graceful=graceful)
        if self.settings is not None:
            win, self.settings = self.settings, None
            win.close()
        self.bar.close_all()
        if self.single is not None:
            self.single.release()

    def quit(self, notify_core: bool = True) -> None:
        if self._quitting:
            return
        self._quitting = True
        if notify_core:
            self.pipe.send(cmd_simple("quit"))
        self.cleanup(graceful=notify_core)
        self.quit_requested.emit()
        if self._quit_app:
            app = QApplication.instance()
            if app is not None:
                app.quit()


def main(spawn_core: Callable[[], None] | None = None) -> int:
    """Run the Forkdive Qt UI process.

    Connects to ``os.environ.get("FORKDIVE_PIPE") or "ForkdiveCore"`` using
    ``QLocalSocket``. If nothing listens, calls ``spawn_core()`` once and
    retries every 100 ms for 10 s.
    """
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    app.setApplicationName("Forkdive")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(platform.load_mark_icon())

    import prefs

    i18n.use(prefs.load()["language"])
    pipe_name = pipe_name_from_env()
    single = SingleInstance(pipe_name)
    if not single.acquire():
        return 0

    ui = UiApp(pipe_name=pipe_name, spawn_core=spawn_core, single=single, quit_app=True)
    ui.start()
    try:
        return int(app.exec())
    finally:
        ui.cleanup()
