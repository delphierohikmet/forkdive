"""Animated six-piece Forkdive mark, matching ``ui-winui/Mark.xaml.cs``."""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPolygonF
from PySide6.QtWidgets import QWidget

from . import platform

CYCLE = 1.7
STAGGER = 0.07
REACH = 16.0
SETTLE_S = 0.220

# Exact piece polygons from ui-winui/Mark.xaml (64x64 viewbox), from the tail up.
_PIECE_COORDS: tuple[tuple[tuple[float, float], ...], ...] = (
    (
        (28.76, 52.00), (29.51, 54.60), (30.40, 57.46), (31.09, 59.49),
        (32.00, 62.00), (33.14, 58.82), (34.27, 55.33), (35.35, 51.58),
        (36.18, 48.22),
    ),
    (
        (26.52, 41.14), (26.89, 43.53), (27.34, 46.00), (28.15, 49.61),
        (36.81, 45.20), (37.25, 42.70), (37.49, 41.03), (37.70, 39.36),
        (37.93, 36.81), (38.00, 36.47), (38.19, 35.98), (38.47, 35.55),
        (38.71, 35.29), (39.77, 34.39),
    ),
    (
        (20.12, 30.49), (22.48, 32.82), (24.03, 34.21), (25.29, 35.29),
        (25.53, 35.55), (25.72, 35.83), (25.88, 36.14), (26.04, 36.64),
        (26.23, 38.59), (45.43, 28.81), (46.25, 27.88), (47.82, 25.97),
        (49.35, 23.94), (50.85, 21.79), (52.29, 19.50), (53.66, 17.08),
        (54.94, 14.53), (56.14, 11.85), (56.69, 10.46), (57.23, 8.99),
        (34.27, 20.69), (33.82, 21.70), (33.02, 23.74), (32.31, 25.89),
        (32.00, 27.00), (31.35, 24.80), (30.55, 22.59), (18.50, 28.73),
    ),
    (
        (13.89, 22.88), (15.41, 24.97), (16.89, 26.85), (29.58, 20.38),
        (28.81, 18.84), (28.31, 17.94), (27.24, 16.21), (26.67, 15.39),
        (25.48, 13.82), (24.19, 12.33), (11.35, 18.87), (12.43, 20.66),
    ),
    (
        (7.86, 11.85), (9.06, 14.53), (10.18, 16.77), (22.40, 10.54),
        (21.50, 9.75), (20.78, 9.16), (20.05, 8.60), (18.54, 7.56),
        (16.98, 6.62), (16.18, 6.19), (14.55, 5.41), (12.88, 4.74),
        (12.03, 4.44), (10.31, 3.92), (9.44, 3.70), (7.68, 3.34),
        (6.79, 3.20), (5.00, 3.00), (5.39, 4.56), (5.82, 6.08),
        (6.29, 7.57), (6.78, 9.03),
    ),
    (
        (58.10, 3.09), (56.32, 3.34), (54.56, 3.70), (52.82, 4.17),
        (51.12, 4.74), (49.45, 5.41), (47.82, 6.19), (46.24, 7.08),
        (45.46, 7.56), (43.95, 8.60), (42.50, 9.75), (41.11, 11.00),
        (40.43, 11.67), (39.14, 13.08), (38.52, 13.82), (37.33, 15.39),
        (36.27, 16.98), (58.27, 5.77), (59.00, 3.00),
    ),
)

_POLYGONS: tuple[QPolygonF, ...] = tuple(
    QPolygonF([QPointF(x, y) for x, y in pts]) for pts in _PIECE_COORDS
)


def _cubic_bezier(t: float, x1: float, y1: float, x2: float, y2: float) -> float:
    """Evaluate a cubic Bezier easing curve at normalized time ``t``."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    if x1 == y1 and x2 == y2:
        return t

    u = t
    for _ in range(8):
        inv = 1.0 - u
        x = 3.0 * inv * inv * u * x1 + 3.0 * inv * u * u * x2 + u * u * u
        dx = 3.0 * inv * inv * x1 + 6.0 * inv * u * (x2 - x1) + 3.0 * u * u * (1.0 - x2)
        if abs(x - t) < 1e-5 or abs(dx) < 1e-6:
            break
        u = max(0.0, min(1.0, u - (x - t) / dx))
    inv = 1.0 - u
    return 3.0 * inv * inv * u * y1 + 3.0 * inv * u * u * y2 + u * u * u


def _sample_keyframe(elapsed: float, index: int, home: float, away: float) -> float:
    """Mirror of ``Mark.Keys`` in ``ui-winui/Mark.xaml.cs``."""
    start = index * STAGGER
    t = elapsed % CYCLE
    if t < start:
        return home
    if t < start + 0.28:
        frac = (t - start) / 0.28
        eased = _cubic_bezier(frac, 0.5, 0.0, 0.75, 0.0)
        return home + (away - home) * eased
    if t < start + 0.36:
        return away
    if t < start + 0.95:
        frac = (t - (start + 0.36)) / 0.59
        eased = _cubic_bezier(frac, 0.16, 1.0, 0.3, 1.0)
        return away + (home - away) * eased
    return home


class MarkWidget(QWidget):
    """The six-piece Forkdive mark.

    While ``assembling`` is True (and reduced motion is off), each piece slides
    apart along the cuts and locks back together.
    """

    def __init__(self, size: int = 24, color: QColor | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFixedSize(size, size)
        self._color = QColor(color) if color is not None else QColor("#E0301E")
        self._assembling = False
        self._breath_scale = 1.0
        self._mode = "idle"  # "idle" | "loop" | "settle"
        self._started = 0.0
        self._settle_from: list[tuple[float, float, float]] = [(0.0, 0.0, 1.0)] * 6
        self._state: list[tuple[float, float, float]] = [(0.0, 0.0, 1.0)] * 6
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    @property
    def assembling(self) -> bool:
        return self._assembling

    @assembling.setter
    def assembling(self, value: bool) -> None:
        value = bool(value)
        if self._assembling == value:
            return
        self._assembling = value
        self.update_motion()

    @property
    def is_animating(self) -> bool:
        return self._timer.isActive()

    def set_color(self, color: QColor) -> None:
        self._color = QColor(color)
        self.update()

    def set_breath_scale(self, scale: float) -> None:
        if abs(self._breath_scale - scale) > 1e-4:
            self._breath_scale = scale
            self.update()

    def update_motion(self) -> None:
        allow = platform.motion_allowed()
        run = self._assembling and allow
        if run:
            if self._mode != "loop":
                self._mode = "loop"
                self._started = time.monotonic()
                if not self._timer.isActive():
                    self._timer.start()
            return

        if not allow:
            self._mode = "idle"
            self._timer.stop()
            self._state = [(0.0, 0.0, 1.0)] * 6
            self.update()
            return

        if self._mode == "loop":
            self._settle_from = list(self._state)
            self._mode = "settle"
            self._started = time.monotonic()
            if not self._timer.isActive():
                self._timer.start()

    def _tick(self) -> None:
        now = time.monotonic()
        if self._mode == "loop":
            if not platform.motion_allowed():
                self.update_motion()
                return
            elapsed = now - self._started
            next_state: list[tuple[float, float, float]] = []
            for i in range(6):
                side = 1.0 if i % 2 == 0 else -1.0
                dx = _sample_keyframe(elapsed, i, 0.0, side * REACH)
                dy = _sample_keyframe(elapsed, i, 0.0, side * REACH * -0.51)
                op = _sample_keyframe(elapsed, i, 1.0, 0.0)
                next_state.append((dx, dy, op))
            self._state = next_state
            self.update()
        elif self._mode == "settle":
            t = min(1.0, (now - self._started) / SETTLE_S)
            eased = 1.0 - (1.0 - t) ** 3
            self._state = [
                (sx * (1.0 - eased), sy * (1.0 - eased), so + (1.0 - so) * eased)
                for sx, sy, so in self._settle_from
            ]
            if t >= 1.0:
                self._mode = "idle"
                self._state = [(0.0, 0.0, 1.0)] * 6
                self._timer.stop()
            self.update()
        else:
            self._timer.stop()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)

        w, h = self.width(), self.height()
        scale = min(w, h) / 64.0
        p.translate(w / 2.0, h / 2.0)
        if self._breath_scale != 1.0:
            p.scale(self._breath_scale, self._breath_scale)
        p.scale(scale, scale)
        p.translate(-32.0, -32.0)

        for poly, (dx, dy, op) in zip(_POLYGONS, self._state):
            if op <= 0.005:
                continue
            p.save()
            p.setOpacity(max(0.0, min(1.0, op)))
            if dx or dy:
                p.translate(dx, dy)
            p.setBrush(self._color)
            p.drawPolygon(poly)
            p.restore()
