"""Local socket client for ``forkdive --core`` and single-instance lock."""
from __future__ import annotations

import os
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from .protocol import parse_event

DEFAULT_PIPE = "ForkdiveCore"


def pipe_name_from_env() -> str:
    return os.environ.get("FORKDIVE_PIPE") or DEFAULT_PIPE


class SingleInstance(QObject):
    """Ensures a single Qt UI instance per pipe name.

    A second launch connects to the first instance's local server, sends ``show\\n``,
    and exits immediately. The first instance emits ``wake_requested``.
    """

    wake_requested = Signal()

    def __init__(self, pipe_name: str | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.lock_name = f"{pipe_name or pipe_name_from_env()}UiSingle"
        self._server: QLocalServer | None = None

    def _wake_existing(self) -> bool:
        probe = QLocalSocket(self)
        probe.connectToServer(self.lock_name)
        if probe.waitForConnected(200):
            probe.write(b"show\n")
            probe.flush()
            probe.waitForBytesWritten(200)
            probe.disconnectFromServer()
            probe.deleteLater()
            return True
        probe.abort()
        probe.deleteLater()
        return False

    def acquire(self) -> bool:
        if self._wake_existing():
            return False
        QLocalServer.removeServer(self.lock_name)
        server = QLocalServer(self)
        if not server.listen(self.lock_name):
            server.deleteLater()
            self._wake_existing()
            return False
        server.newConnection.connect(self._on_new_connection)
        self._server = server
        return True

    def _on_new_connection(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            if sock is None:
                continue
            sock.readyRead.connect(lambda s=sock: s.readAll())
            sock.disconnected.connect(sock.deleteLater)
            self.wake_requested.emit()

    def release(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.close()
            server.deleteLater()
            QLocalServer.removeServer(self.lock_name)


class CorePipe(QObject):
    """Connects to the core's ``QLocalServer``, spawns it once when absent, and reconnects."""

    received = Signal(object)
    connection_changed = Signal(bool)

    def __init__(
        self,
        pipe_name: str | None = None,
        spawn_core: Callable[[], None] | None = None,
        *,
        retry_ms: int = 100,
        max_retries: int = 100,
        reconnect_ms: int = 300,
        slow_retry_ms: int = 1000,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.pipe_name = pipe_name or pipe_name_from_env()
        self._spawn_core = spawn_core
        self._retry_ms = retry_ms
        self._max_retries = max_retries
        self._reconnect_ms = reconnect_ms
        self._slow_retry_ms = slow_retry_ms

        self._sock: QLocalSocket | None = None
        self._buf = bytearray()
        self._connected = False
        self._stopped = True
        self._spawned = False
        self._retries_left = 0

        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._attempt_connect)

        self._connect_guard = QTimer(self)
        self._connect_guard.setSingleShot(True)
        self._connect_guard.timeout.connect(self._on_connect_timeout)

    @property
    def is_connected(self) -> bool:
        return self._connected

    def start(self) -> None:
        if not self._stopped:
            return
        self._stopped = False
        self._spawned = False
        self._retries_left = 0
        self._attempt_connect()

    def stop(self, *, graceful: bool = False) -> None:
        self._stopped = True
        self._retry_timer.stop()
        self._connect_guard.stop()
        sock, self._sock = self._sock, None
        was_connected = self._connected
        self._connected = False
        self._buf.clear()
        if sock is not None:
            self._detach_socket(sock)
            if graceful and sock.state() == QLocalSocket.ConnectedState:
                sock.waitForBytesWritten(150)
                sock.disconnectFromServer()
            else:
                sock.abort()
            sock.deleteLater()
        if was_connected:
            self.connection_changed.emit(False)

    def send(self, line: str) -> bool:
        sock = self._sock
        if not self._connected or sock is None or sock.state() != QLocalSocket.ConnectedState:
            return False
        data = line.encode("utf-8")
        written = sock.write(data)
        sock.flush()
        return written >= 0

    def _detach_socket(self, sock: QLocalSocket) -> None:
        for sig in (sock.connected, sock.disconnected, sock.readyRead, sock.errorOccurred):
            try:
                sig.disconnect()
            except (RuntimeError, TypeError):
                pass

    def _attempt_connect(self) -> None:
        if self._stopped:
            return
        self._connect_guard.stop()
        old, self._sock = self._sock, None
        if old is not None:
            self._detach_socket(old)
            old.abort()
            old.deleteLater()

        sock = QLocalSocket(self)
        self._sock = sock
        sock.connected.connect(lambda s=sock: self._on_connected(s))
        sock.disconnected.connect(lambda s=sock: self._on_disconnected(s))
        sock.readyRead.connect(lambda s=sock: self._on_ready_read(s))
        sock.errorOccurred.connect(lambda err, s=sock: self._on_error(s, err))
        self._connect_guard.start(500)
        sock.connectToServer(self.pipe_name)

    def _on_connect_timeout(self) -> None:
        if self._stopped or self._connected:
            return
        sock = self._sock
        if sock is not None and sock.state() != QLocalSocket.ConnectedState:
            self._detach_socket(sock)
            self._sock = None
            sock.abort()
            sock.deleteLater()
            self._schedule_retry()

    def _on_connected(self, sock: QLocalSocket) -> None:
        if sock is not self._sock or self._stopped:
            return
        self._connect_guard.stop()
        self._retry_timer.stop()
        self._connected = True
        self._buf.clear()
        self._retries_left = 0
        self.connection_changed.emit(True)

    def _on_ready_read(self, sock: QLocalSocket) -> None:
        if sock is not self._sock:
            return
        chunk = bytes(sock.readAll().data())
        if not chunk:
            return
        self._buf.extend(chunk)
        while b"\n" in self._buf:
            idx = self._buf.index(b"\n")
            raw_line = bytes(self._buf[:idx])
            del self._buf[: idx + 1]
            line = raw_line.decode("utf-8", errors="replace").rstrip("\r")
            ev = parse_event(line)
            if ev is not None:
                self.received.emit(ev)

    def _on_disconnected(self, sock: QLocalSocket) -> None:
        if sock is not self._sock:
            return
        self._on_ready_read(sock)
        self._connect_guard.stop()
        was_connected = self._connected
        self._connected = False
        self._buf.clear()
        if was_connected:
            self._spawned = False
            self._retries_left = 0
            self.connection_changed.emit(False)
            if not self._stopped:
                self._retry_timer.start(self._reconnect_ms)
        elif not self._stopped:
            self._schedule_retry()

    def _on_error(self, sock: QLocalSocket, _err) -> None:
        if sock is not self._sock or self._stopped:
            return
        self._connect_guard.stop()
        if self._connected:
            if sock.state() == QLocalSocket.UnconnectedState:
                self._on_disconnected(sock)
            return
        self._schedule_retry()

    def _schedule_retry(self) -> None:
        if self._stopped or self._retry_timer.isActive():
            return
        if not self._spawned:
            self._spawned = True
            if self._spawn_core is not None and os.environ.get("FORKDIVE_NO_SPAWN") != "1":
                try:
                    self._spawn_core()
                except Exception:
                    pass
            self._retries_left = self._max_retries
            self._retry_timer.start(self._retry_ms)
        elif self._retries_left > 0:
            self._retries_left -= 1
            self._retry_timer.start(self._retry_ms)
        else:
            self._retry_timer.start(self._slow_retry_ms)
