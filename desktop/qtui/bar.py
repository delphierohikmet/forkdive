"""Forkdive floating bar window and accompanying output bubble.

Mirrors ``ui-winui/BarWindow.xaml(.cs)`` and ``ui-winui/BubbleWindow.cs`` with
solid rounded panels where the OS provides no blur/glass backdrop.
"""
from __future__ import annotations

import math
from typing import Callable

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QTextOption,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QSizePolicy,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from i18n import t

from . import platform, theme
from .mark import MarkWidget
from .protocol import UiState, cmd_send, cmd_simple

BAR_WIDTH = 420
BAR_HEIGHT = 36
MAX_INPUT_HEIGHT = 124
BAR_RADIUS = 18
BUBBLE_MAX_W = 380
BUBBLE_MAX_H = 360
BUBBLE_GAP = 8
BUBBLE_RADIUS = 14


class _BubbleCanvas(QWidget):
    """Shared painter for both the floating ``BarBubble`` and Wayland inline bubble."""

    def __init__(self, palette: theme.ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._text = ""
        self._font = platform.system_font(pixel_size=13)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    @property
    def text(self) -> str:
        return self._text

    def set_palette(self, palette: theme.ThemePalette) -> None:
        self._palette = palette
        self.update()

    def measure(self, text: str) -> tuple[int, int]:
        max_inner_w = BUBBLE_MAX_W - 28
        fm = QFontMetrics(self._font)
        br = fm.boundingRect(
            0, 0, max_inner_w, 10000, Qt.TextWordWrap | Qt.AlignLeft, text
        )
        w = min(BUBBLE_MAX_W, max(48, br.width() + 28 + 2))
        h = min(BUBBLE_MAX_H, max(36, br.height() + 21 + 2))
        return w, h

    def set_text(self, text: str) -> tuple[int, int]:
        self._text = text.strip()
        w, h = self.measure(self._text) if self._text else (0, 0)
        self.update()
        return w, h

    def paintEvent(self, _event) -> None:
        if not self._text:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, BUBBLE_RADIUS, BUBBLE_RADIUS)
        p.fillPath(path, self._palette.surface)
        p.setPen(QPen(self._palette.edge, 1.0))
        p.drawPath(path)

        p.setPen(self._palette.text_primary)
        p.setFont(self._font)
        text_rect = r.adjusted(14.0, 10.0, -14.0, -11.0)
        p.drawText(text_rect, Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, self._text)


class BarBubble(QWidget):
    """Floating non-focusing text bubble anchored above the bar (non-Wayland)."""

    def __init__(self, palette: theme.ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            Qt.FramelessWindowHint
            | Qt.Tool
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus
            | Qt.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._canvas = _BubbleCanvas(palette, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._canvas)
        self._anchor = QRect()
        self._shown = False
        self._configured = False
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)
        self._fade.finished.connect(self._on_fade_finished)

    @property
    def text(self) -> str:
        return self._canvas.text

    def set_palette(self, palette: theme.ThemePalette) -> None:
        self._canvas.set_palette(palette)

    def place_above(self, bar_rect: QRect) -> None:
        self._anchor = QRect(bar_rect)
        if self._shown:
            self._layout_to_anchor()

    def _layout_to_anchor(self) -> None:
        w, h = self._canvas.measure(self._canvas.text)
        if w <= 0 or h <= 0 or self._anchor.isNull():
            return
        x = self._anchor.x() + (self._anchor.width() - w) // 2
        y = self._anchor.y() - h - BUBBLE_GAP
        screen = QGuiApplication.screenAt(self._anchor.center()) or QGuiApplication.primaryScreen()
        if screen is not None:
            g = screen.availableGeometry()
            x = max(g.left() + 8, min(x, g.right() - w - 8))
            if y < g.top() + 8:
                y = self._anchor.bottom() + BUBBLE_GAP
        self.setGeometry(x, y, w, h)

    def show_text(self, text: str) -> None:
        cleaned = (text or "").strip()
        if not cleaned:
            self.hide_text()
            return
        self._canvas.set_text(cleaned)
        self._shown = True
        self._layout_to_anchor()
        self._fade.stop()
        if not self.isVisible():
            if platform.motion_allowed():
                self.setWindowOpacity(0.0)
                self.show()
                if not self._configured:
                    platform.configure_overlay(self, click_through=True)
                    self._configured = True
                self._fade.setDuration(180)
                self._fade.setStartValue(0.0)
                self._fade.setEndValue(1.0)
                self._fade.start()
            else:
                self.setWindowOpacity(1.0)
                self.show()
                if not self._configured:
                    platform.configure_overlay(self, click_through=True)
                    self._configured = True
        else:
            self.setWindowOpacity(1.0)
        self._canvas.update()

    def hide_text(self) -> None:
        if not self._shown and not self.isVisible():
            return
        self._shown = False
        self._fade.stop()
        if not platform.motion_allowed() or not self.isVisible():
            self.hide()
            return
        self._fade.setDuration(180)
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _on_fade_finished(self) -> None:
        if not self._shown:
            self.hide()

    def close_for_good(self) -> None:
        self._fade.stop()
        self._shown = False
        self.close()


class _InlineBubble(QWidget):
    """Embedded bubble above the bar pill for Wayland where windows cannot self-place."""

    def __init__(self, palette: theme.ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._canvas = _BubbleCanvas(palette, self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addStretch(1)
        layout.addWidget(self._canvas)
        layout.addStretch(1)
        self.setVisible(False)

    @property
    def text(self) -> str:
        return self._canvas.text

    def set_palette(self, palette: theme.ThemePalette) -> None:
        self._canvas.set_palette(palette)

    def show_text(self, text: str) -> None:
        w, h = self._canvas.set_text(text)
        if not self._canvas.text:
            self.hide_text()
            return
        self._canvas.setFixedSize(w, h)
        self.setFixedHeight(h)
        self.setVisible(True)

    def hide_text(self) -> None:
        self._canvas.set_text("")
        self.setVisible(False)


class _RoundIconButton(QAbstractButton):
    """24x24 borderless circular icon button matching ``FdRoundButton``."""

    def __init__(
        self,
        kind: str,
        palette: theme.ThemePalette,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._kind = kind  # "mic" | "settings" | "clear"
        self._palette = palette
        self._hovered = False
        self._pressed = False
        self._listening = False
        self._bars = [0.2, 0.2, 0.2, 0.2]
        self.setFixedSize(24, 24)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.retranslate()

    def retranslate(self) -> None:
        key = {"clear": "bar.new", "settings": "bar.settings", "mic": "bar.listen"}[self._kind]
        self.setAccessibleName(t(key))
        self.setToolTip(t("bar.unlisten" if self._listening else key))

    def set_palette(self, palette: theme.ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_listening(self, listening: bool) -> None:
        listening = bool(listening)
        if self._listening != listening:
            self._listening = listening
            self.retranslate()
            self.update()

    def set_bars(self, values: list[float]) -> None:
        self._bars = list(values[:4])
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._pressed = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.4)

        if self._pressed:
            p.setPen(Qt.NoPen)
            p.setBrush(self._palette.subtle_pressed)
            p.drawEllipse(QRectF(0, 0, self.width(), self.height()))
        elif self._hovered:
            p.setPen(Qt.NoPen)
            p.setBrush(self._palette.subtle_hover)
            p.drawEllipse(QRectF(0, 0, self.width(), self.height()))

        fg = self._palette.text_primary
        if self._kind == "mic":
            if self._listening:
                p.setPen(Qt.NoPen)
                p.setBrush(fg)
                bar_w = 1.5
                gap = 2.5
                max_h = 16.0
                total_w = 4 * bar_w + 3 * gap
                start_x = (self.width() - total_w) / 2.0
                cy = self.height() / 2.0
                for i, scale in enumerate(self._bars):
                    h = max(2.4, max_h * max(0.2, min(1.0, scale)))
                    rect = QRectF(start_x + i * (bar_w + gap), cy - h / 2.0, bar_w, h)
                    p.drawRoundedRect(rect, 0.75, 0.75)
            else:
                p.setPen(QPen(fg, 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(QRectF(9.5, 5.5, 5.0, 8.0), 2.5, 2.5)
                p.drawArc(QRectF(7.2, 8.2, 9.6, 8.0), 0 * 16, -180 * 16)
                p.drawLine(QPointF(12.0, 16.2), QPointF(12.0, 18.6))
                p.drawLine(QPointF(9.6, 18.6), QPointF(14.4, 18.6))
        elif self._kind == "clear":
            p.setPen(QPen(fg, 1.4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(12.0, 6.8), QPointF(12.0, 17.2))
            p.drawLine(QPointF(6.8, 12.0), QPointF(17.2, 12.0))
        elif self._kind == "settings":
            p.setPen(QPen(fg, 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            cx, cy = 12.0, 12.0
            for i in range(6):
                ang = math.radians(i * 60)
                p.drawLine(
                    QPointF(cx + math.cos(ang) * 4.9, cy + math.sin(ang) * 4.9),
                    QPointF(cx + math.cos(ang) * 6.9, cy + math.sin(ang) * 6.9),
                )
            p.drawEllipse(QPointF(cx, cy), 4.6, 4.6)
            p.drawEllipse(QPointF(cx, cy), 1.9, 1.9)


class _ActionDiscButton(QAbstractButton):
    """24x24 solid disc button for Send / Stop matching ``FdStopButton``."""

    def __init__(self, kind: str, palette: theme.ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._kind = kind  # "send" | "stop"
        self._palette = palette
        self._hovered = False
        self._pressed = False
        self.setFixedSize(24, 24)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.retranslate()

    def retranslate(self) -> None:
        name, key = (t("bar.stop"), "Esc") if self._kind == "stop" else (t("bar.send"), "Enter")
        self.setAccessibleName(name)
        self.setToolTip(f"{name} · {key}")

    def set_palette(self, palette: theme.ThemePalette) -> None:
        self._palette = palette
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._pressed = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self._pressed:
            p.setOpacity(0.85)
        elif not self.isEnabled():
            p.setOpacity(0.35)

        fill = self._palette.stop_fill_hover if (self._hovered or self._pressed) else self._palette.stop_fill
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawEllipse(QRectF(0, 0, self.width(), self.height()))

        glyph = self._palette.stop_glyph
        if self._kind == "stop":
            p.setBrush(glyph)
            p.drawRoundedRect(QRectF(7.5, 7.5, 9.0, 9.0), 2.0, 2.0)
        else:
            p.setPen(QPen(glyph, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawLine(QPointF(12.0, 16.5), QPointF(12.0, 7.5))
            p.drawLine(QPointF(8.3, 11.2), QPointF(12.0, 7.5))
            p.drawLine(QPointF(15.7, 11.2), QPointF(12.0, 7.5))


class _BarInput(QPlainTextEdit):
    """Borderless multiline input matching the WinUI composer box."""

    submitted = Signal()
    escape_pressed = Signal()
    settings_requested = Signal()
    context_menu_requested = Signal(QPoint)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QPlainTextEdit.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setFont(platform.system_font(pixel_size=13))
        self.document().setDocumentMargin(0)
        self.setViewportMargins(2, 8, 2, 8)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def apply_theme(self, palette: theme.ThemePalette) -> None:
        self.setStyleSheet(
            f"""
            QPlainTextEdit {{
                background: transparent;
                border: none;
                color: {theme.qcolor_css(palette.text_primary)};
                selection-background-color: {theme.qcolor_css(palette.selection)};
                selection-color: {theme.qcolor_css(palette.selection_text)};
                padding: 0px;
            }}
            """
        )

    def keyPressEvent(self, event) -> None:
        key = event.key()
        mods = event.modifiers()
        if key in (Qt.Key_Return, Qt.Key_Enter) and not (mods & Qt.ShiftModifier):
            event.accept()
            self.submitted.emit()
            return
        if key == Qt.Key_Escape:
            event.accept()
            self.escape_pressed.emit()
            return
        if key == Qt.Key_Comma and (mods & Qt.ControlModifier):
            event.accept()
            self.settings_requested.emit()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event) -> None:
        self.context_menu_requested.emit(event.globalPos())


class _BarPill(QWidget):
    """The 420px rounded bar surface with solid fill, hairline edge, focus ring, and send glow."""

    context_menu_requested = Signal(QPoint)

    def __init__(self, palette: theme.ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._hovered = False
        self._focused = False
        self._glow = 0.0
        self.setMouseTracking(True)

    def set_palette(self, palette: theme.ThemePalette) -> None:
        self._palette = palette
        self.update()

    def set_focused(self, focused: bool) -> None:
        focused = bool(focused)
        if self._focused != focused:
            self._focused = focused
            self.update()

    def set_glow(self, opacity: float) -> None:
        self._glow = max(0.0, min(1.0, opacity))
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def contextMenuEvent(self, event) -> None:
        self.context_menu_requested.emit(event.globalPos())

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, BAR_RADIUS, BAR_RADIUS)

        p.fillPath(path, self._palette.surface)
        if self._hovered:
            p.fillPath(path, self._palette.hover)

        if self._glow > 0.01:
            p.save()
            p.setOpacity(self._glow)
            gw = min(120.0, r.width() - 24.0)
            gx = r.center().x() - gw / 2.0
            gy = r.bottom() - 2.5
            grad = QLinearGradient(gx, gy, gx + gw, gy)
            transparent = QColor(0xE0, 0x30, 0x1E, 0)
            solid = QColor(0xE0, 0x30, 0x1E, 255)
            grad.setColorAt(0.0, transparent)
            grad.setColorAt(0.5, solid)
            grad.setColorAt(1.0, transparent)
            p.setPen(Qt.NoPen)
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(gx, gy, gw, 2.0), 1.0, 1.0)
            p.restore()

        p.setPen(QPen(self._palette.edge, 1.0))
        p.drawPath(path)

        if self._focused:
            fr = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
            fpath = QPainterPath()
            fpath.addRoundedRect(fr, BAR_RADIUS, BAR_RADIUS)
            p.setPen(QPen(self._palette.focus, 1.5))
            p.drawPath(fpath)


class _DragHandle(QWidget):
    """Logo host on the left edge; dragging moves the bar window."""

    def __init__(self, bar: "BarWindow", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bar = bar
        self._drag_offset: QPoint | None = None
        self.setFixedWidth(38)
        self.setCursor(Qt.OpenHandCursor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            handle = self._bar.windowHandle()
            if platform.is_wayland() and handle is not None and handle.startSystemMove():
                event.accept()  # only the compositor may move windows there
                return
            gp = event.globalPosition().toPoint()
            self._drag_offset = gp - self._bar.pos()
            self.setCursor(Qt.ClosedHandCursor)
            self.grabMouse()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None:
            gp = event.globalPosition().toPoint()
            self._bar.drag_to(gp - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_offset is not None and event.button() == Qt.LeftButton:
            self._drag_offset = None
            self.setCursor(Qt.OpenHandCursor)
            self.releaseMouse()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class BarWindow(QWidget):
    """The Forkdive floating bar at the bottom centre of the screen."""

    def __init__(
        self,
        send: Callable[[str], bool],
        open_settings: Callable[[], None],
        quit_app: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowTitle("Forkdive")
        self.setWindowIcon(platform.load_mark_icon())

        self._send = send
        self._open_settings = open_settings
        self._quit_app = quit_app
        self._palette = theme.current_palette()
        self._state = UiState()
        self._connected = False
        self._shown = False
        self._peeking = False
        self._active = False
        self._user_moved = False
        self._exiting = False
        self._configured = False
        self._level = 0.0
        self._phase = 0.0
        self._bar_levels = [0.2, 0.2, 0.2, 0.2]
        self._use_inline_bubble = platform.is_wayland()

        self._outer_layout = QVBoxLayout(self)
        self._outer_layout.setContentsMargins(0, 0, 0, 0)
        self._outer_layout.setSpacing(BUBBLE_GAP)

        if self._use_inline_bubble:
            self._inline_bubble = _InlineBubble(self._palette, self)
            self._outer_layout.addWidget(self._inline_bubble)
            self.bubble: BarBubble | None = None
        else:
            self._inline_bubble = None
            self.bubble = BarBubble(self._palette)

        self._pill = _BarPill(self._palette, self)
        self._pill.setFixedWidth(BAR_WIDTH)
        self._pill.setFixedHeight(BAR_HEIGHT)
        self._pill.context_menu_requested.connect(self._show_context_menu)
        self._outer_layout.addWidget(self._pill)

        row = QHBoxLayout(self._pill)
        row.setContentsMargins(0, 0, 6, 0)
        row.setSpacing(0)

        # Left logo + drag handle
        self.logo_host = _DragHandle(self, self._pill)
        logo_layout = QHBoxLayout(self.logo_host)
        logo_layout.setContentsMargins(0, 0, 0, 0)
        logo_layout.setAlignment(Qt.AlignCenter)
        self.logo = MarkWidget(24, self._palette.mark, self.logo_host)
        logo_layout.addWidget(self.logo)
        row.addWidget(self.logo_host)

        # Center composer stack: input + hint + stop hint
        center = QWidget(self._pill)
        center.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        center_stack = QStackedLayout(center)
        center_stack.setStackingMode(QStackedLayout.StackAll)
        center_stack.setContentsMargins(0, 0, 4, 0)

        self.input = _BarInput(center)
        self.input.submitted.connect(self.submit)
        self.input.escape_pressed.connect(self.handle_escape)
        self.input.settings_requested.connect(self._open_settings)
        self.input.context_menu_requested.connect(self._show_context_menu)
        self.input.textChanged.connect(self._on_input_changed)
        center_stack.addWidget(self.input)

        hint_layer = QWidget(center)
        hint_layer.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        hint_hbox = QHBoxLayout(hint_layer)
        hint_hbox.setContentsMargins(4, 0, 0, 1)
        hint_hbox.setSpacing(0)

        self.hint = QLabel(hint_layer)
        self.hint.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.hint.setFont(platform.system_font(pixel_size=13, weight=QFont.Medium))
        self.hint.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hint_hbox.addWidget(self.hint, 1)

        self.stop_hint = QWidget(hint_layer)
        self.stop_hint.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        sh_layout = QHBoxLayout(self.stop_hint)
        sh_layout.setContentsMargins(0, 0, 0, 0)
        sh_layout.setSpacing(5)
        self.stop_key = QLabel("Esc", self.stop_hint)
        self.stop_key.setFont(platform.system_font(pixel_size=10, weight=QFont.DemiBold))
        self.stop_key.setAlignment(Qt.AlignCenter)
        self.stop_hint_text = QLabel("", self.stop_hint)
        self.stop_hint_text.setFont(platform.system_font(pixel_size=13, weight=QFont.DemiBold))
        sh_layout.addWidget(self.stop_key, 0, Qt.AlignVCenter)
        sh_layout.addWidget(self.stop_hint_text, 0, Qt.AlignVCenter)
        sh_layout.addStretch(1)
        hint_hbox.addWidget(self.stop_hint, 1)
        center_stack.addWidget(hint_layer)
        hint_layer.raise_()

        row.addWidget(center, 1)

        # Right toolbar
        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(4)
        self.clear_button = _RoundIconButton(
            "clear",
            self._palette,
            parent=self._pill,
        )
        self.clear_button.clicked.connect(lambda: self._send(cmd_simple("clear")))
        self.settings_button = _RoundIconButton(
            "settings",
            self._palette,
            parent=self._pill,
        )
        self.settings_button.clicked.connect(self._open_settings)
        self.mic_button = _RoundIconButton(
            "mic",
            self._palette,
            parent=self._pill,
        )
        self.mic_button.clicked.connect(lambda: self._send(cmd_simple("voice")))
        self.send_button = _ActionDiscButton("send", self._palette, self._pill)
        self.send_button.clicked.connect(self.submit)
        self.stop_button = _ActionDiscButton("stop", self._palette, self._pill)
        self.stop_button.clicked.connect(lambda: self._send(cmd_simple("abort")))

        toolbar.addWidget(self.clear_button, 0, Qt.AlignVCenter)
        toolbar.addWidget(self.settings_button, 0, Qt.AlignVCenter)
        toolbar.addWidget(self.mic_button, 0, Qt.AlignVCenter)
        toolbar.addWidget(self.send_button, 0, Qt.AlignVCenter)
        toolbar.addWidget(self.stop_button, 0, Qt.AlignVCenter)
        row.addLayout(toolbar)

        # Context menu
        self._menu = QMenu(self)
        self.action_settings = QAction("", self._menu)
        self.action_settings.triggered.connect(self._open_settings)
        self.action_clear = QAction("", self._menu)
        self.action_clear.triggered.connect(lambda: self._send(cmd_simple("clear")))
        self.action_quit = QAction("", self._menu)
        self.action_quit.triggered.connect(self._quit_app)
        self._menu.addAction(self.action_settings)
        self._menu.addAction(self.action_clear)
        self._menu.addSeparator()
        self._menu.addAction(self.action_quit)

        # Timers
        self._anim = QTimer(self)
        self._anim.setInterval(16)
        self._anim.timeout.connect(self._animate)

        self._peek_timer = QTimer(self)
        self._peek_timer.setSingleShot(True)
        self._peek_timer.setInterval(4000)
        self._peek_timer.timeout.connect(self._on_peek_timeout)

        self._glow_timer = QTimer(self)
        self._glow_timer.setSingleShot(True)
        self._glow_timer.setInterval(260)
        self._glow_timer.timeout.connect(lambda: self._pill.set_glow(0.0))

        self.apply_theme(self._palette)
        self.retranslate()
        self.place()

    # --- Properties ---

    @property
    def is_shown(self) -> bool:
        return self._shown

    @property
    def is_peeking(self) -> bool:
        return self._peeking

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def state(self) -> UiState:
        return self._state

    @property
    def level(self) -> float:
        return self._level

    @property
    def bubble_text(self) -> str:
        if self._inline_bubble is not None:
            return self._inline_bubble.text
        return self.bubble.text if self.bubble is not None else ""

    @property
    def _occupied(self) -> bool:
        s = self._state
        return s.busy or s.live or s.note or s.question or bool(s.text)

    # --- Theme ---

    def apply_theme(self, palette: theme.ThemePalette) -> None:
        self._palette = palette
        self._pill.set_palette(palette)
        self.logo.set_color(palette.mark)
        self.input.apply_theme(palette)
        self.hint.setStyleSheet(f"color: {theme.qcolor_css(palette.text_secondary)};")
        self.stop_key.setStyleSheet(
            f"""
            QLabel {{
                background: {theme.qcolor_css(palette.key_cap)};
                color: {theme.qcolor_css(palette.key_cap_text)};
                border-radius: 4px;
                padding: 0px 4px 1px 4px;
            }}
            """
        )
        self.stop_hint_text.setStyleSheet(f"color: {theme.qcolor_css(palette.text_secondary)};")
        self.clear_button.set_palette(palette)
        self.settings_button.set_palette(palette)
        self.mic_button.set_palette(palette)
        self.send_button.set_palette(palette)
        self.stop_button.set_palette(palette)
        self._menu.setStyleSheet(
            f"""
            QMenu {{
                background: {theme.qcolor_css(palette.menu_bg)};
                color: {theme.qcolor_css(palette.text_primary)};
                border: 1px solid {theme.qcolor_css(palette.edge)};
                border-radius: 8px;
                padding: 4px;
            }}
            QMenu::item {{
                padding: 6px 16px;
                border-radius: 5px;
            }}
            QMenu::item:selected {{
                background: {theme.qcolor_css(palette.subtle_hover)};
            }}
            QMenu::separator {{
                height: 1px;
                background: {theme.qcolor_css(palette.edge)};
                margin: 4px 8px;
            }}
            """
        )
        if self.bubble is not None:
            self.bubble.set_palette(palette)
        if self._inline_bubble is not None:
            self._inline_bubble.set_palette(palette)

    # --- Geometry ---

    def _desired_pill_height(self) -> int:
        text = self.input.toPlainText()
        if not text:
            return BAR_HEIGHT
        doc = self.input.document()
        width = max(100, self.input.viewport().width() - 6)
        doc.setTextWidth(width)
        h = math.ceil(doc.size().height()) + 18
        return max(BAR_HEIGHT, min(MAX_INPUT_HEIGHT, h))

    def _pill_screen_rect(self) -> QRect:
        top_left = self._pill.mapToGlobal(QPoint(0, 0))
        return QRect(top_left, self._pill.size())

    def place(self) -> None:
        pill_h = self._desired_pill_height()
        self._pill.setFixedHeight(pill_h)

        total_h = pill_h
        if self._inline_bubble is not None and self._inline_bubble.isVisible():
            total_h += self._inline_bubble.height() + BUBBLE_GAP

        if self._user_moved:
            old_bottom = self.y() + self.height()
            self.setFixedSize(BAR_WIDTH, total_h)
            self.move(self.x(), old_bottom - total_h)
        else:
            self.setFixedSize(BAR_WIDTH, total_h)
            screen = QGuiApplication.primaryScreen()
            if screen is not None:
                wa = screen.availableGeometry()
                x = wa.left() + (wa.width() - BAR_WIDTH) // 2
                y = wa.bottom() - total_h - 24
                self.move(x, y)

        self._place_bubble()

    def _place_bubble(self) -> None:
        if self.bubble is not None:
            self.bubble.place_above(self._pill_screen_rect())

    def drag_to(self, pos: QPoint) -> None:
        self._user_moved = True
        self.move(pos)
        self._place_bubble()

    # --- Visibility ---

    def show_bar(self) -> None:
        self._peeking = False
        self._peek_timer.stop()
        self.setAttribute(Qt.WA_ShowWithoutActivating, False)
        self.place()
        self.show()
        if not self._configured:
            platform.configure_overlay(self)
            self._configured = True
        self.raise_()
        self.activateWindow()
        self._shown = True
        self._active = True
        self._pill.set_focused(True)
        self.sync()
        self.input.setFocus(Qt.OtherFocusReason)
        if self._state.text.strip():
            self._show_bubble(self._state.text)

    def peek(self) -> None:
        """Show the bar without taking focus; leaves by itself once idle."""
        if self._shown:
            return
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.place()
        self.show()
        if not self._configured:
            platform.configure_overlay(self)
            self._configured = True
        self._shown = True
        self._peeking = True
        self._active = False
        self._pill.set_focused(False)
        self.sync()
        if self._state.text.strip():
            self._show_bubble(self._state.text)
        if not self._occupied:
            self._peek_timer.start()

    def _on_peek_timeout(self) -> None:
        if self._peeking and not self._occupied:
            self.hide_bar(notify=False)

    def hide_bar(self, notify: bool = False) -> None:
        if not self._shown:
            return
        self._shown = False
        self._peeking = False
        self._active = False
        self._peek_timer.stop()
        self._anim.stop()
        self._reset_animation()
        self._pill.set_focused(False)
        self.sync()
        self._hide_bubble()
        self.hide()
        if notify and (self._state.busy or self._state.live):
            self._send(cmd_simple("abort"))

    def _show_bubble(self, text: str) -> None:
        if self._inline_bubble is not None:
            self._inline_bubble.show_text(text)
            self.place()
        elif self.bubble is not None:
            self.bubble.show_text(text)
            self._place_bubble()

    def _hide_bubble(self) -> None:
        if self._inline_bubble is not None:
            self._inline_bubble.hide_text()
            self.place()
        elif self.bubble is not None:
            self.bubble.hide_text()

    def close_all(self) -> None:
        self._anim.stop()
        self._peek_timer.stop()
        self._glow_timer.stop()
        self.logo.assembling = False
        if self.bubble is not None:
            self.bubble.close_for_good()
        self._exiting = True
        self.close()

    # --- State updates ---

    def set_connected(self, up: bool) -> None:
        self._connected = bool(up)
        self.sync()

    def apply(self, state: UiState) -> None:
        text_changed = state.text != self._state.text
        self._state = state
        self.sync()
        if text_changed and self._shown:
            if not state.text.strip():
                self._hide_bubble()
            else:
                self._show_bubble(state.text)
        if self._peeking:
            if self._occupied:
                self._peek_timer.stop()
            else:
                self._peek_timer.start()

    def set_level(self, value: float) -> None:
        self._level = max(0.0, min(1.0, float(value)))

    def retranslate(self) -> None:
        """Put every text in the current language."""
        self.input.setAccessibleName(t("bar.input"))
        self.logo_host.setToolTip(t("bar.drag"))
        for button in (self.clear_button, self.settings_button, self.mic_button, self.send_button, self.stop_button):
            button.retranslate()
        self.action_settings.setText(t("bar.settings"))
        self.action_clear.setText(t("bar.new"))
        self.action_quit.setText(t("bar.quit"))
        self.sync()

    def sync(self) -> None:
        busy = self._state.busy
        listening = self._state.live
        raw_hint = self._state.placeholder if self._connected else t("bar.starting")
        avail_w = max(80, self.hint.width() - 4) if self.hint.width() > 0 else 240
        elided = QFontMetrics(self.hint.font()).elidedText(raw_hint, Qt.ElideRight, avail_w)
        self.hint.setText(elided)
        self.hint.setProperty("fullText", raw_hint)

        empty = len(self.input.toPlainText()) == 0
        stop_hint = busy and not self._state.note
        self.hint.setVisible(empty and not stop_hint)
        self.stop_hint.setVisible(empty and stop_hint)
        # Wayland gives no global keys: away from the bar only the button stops the work.
        keyless = self._use_inline_bubble and not self._active
        self.stop_key.setVisible(not keyless)
        self.stop_key.setText("Esc" if self._active else "Esc Esc")
        self.stop_hint_text.setText(t("bar.stop_button_hint" if keyless else "bar.stop_hint"))
        self.stop_button.setVisible(busy)
        self.send_button.setVisible(not busy)
        self.send_button.setEnabled(not empty)
        self.mic_button.set_listening(listening)

        self.logo.assembling = self._shown and (
            (not self._connected) or (busy and (listening or not self._state.note))
        )
        if listening and self._shown:
            if not self._anim.isActive():
                self._anim.start()
        else:
            self._anim.stop()
            self._reset_animation()

    def _reset_animation(self) -> None:
        self.logo.set_breath_scale(1.0)
        self._bar_levels = [0.2, 0.2, 0.2, 0.2]
        self.mic_button.set_bars(self._bar_levels)
        self._level = 0.0

    def _animate(self) -> None:
        self._phase += 0.016
        for i in range(4):
            wobble = 0.55 + 0.45 * math.sin(self._phase * (7.0 + i * 1.7) + i * 1.3)
            target = max(0.2, min(1.0, 0.2 + self._level * 0.95 * wobble))
            self._bar_levels[i] += (target - self._bar_levels[i]) * 0.35
        self.mic_button.set_bars(self._bar_levels)
        if self.logo.assembling or not platform.motion_allowed():
            self.logo.set_breath_scale(1.0)
        else:
            scale = 1.0 + 0.06 * math.sin(self._phase * 5.0) + self._level * 0.08
            self.logo.set_breath_scale(scale)

    # --- Actions ---

    def _on_input_changed(self) -> None:
        self.sync()
        self.place()

    def submit(self) -> None:
        text = self.input.toPlainText().strip()
        if not text:
            return
        self._send(cmd_send(text))
        self.input.clear()
        self._pill.set_glow(1.0)
        self._glow_timer.start()

    def handle_escape(self) -> None:
        if self.input.toPlainText():
            self.input.clear()
        elif self._state.busy or self._state.live:
            self._send(cmd_simple("abort"))
        else:
            self.hide_bar(notify=True)

    def _show_context_menu(self, global_pos: QPoint) -> None:
        self._menu.exec(global_pos)

    # --- Events ---

    def changeEvent(self, event) -> None:
        if event.type() == event.Type.ActivationChange:
            self._active = self.isActiveWindow()
            if self._active:
                self._peeking = False
                self._peek_timer.stop()
            self._pill.set_focused(self._active)
            self.sync()
        super().changeEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        raw_hint = self._state.placeholder if self._connected else t("bar.starting")
        avail_w = max(80, self.hint.width() - 4) if self.hint.width() > 0 else 240
        self.hint.setText(QFontMetrics(self.hint.font()).elidedText(raw_hint, Qt.ElideRight, avail_w))

    def closeEvent(self, event) -> None:
        if self._exiting:
            super().closeEvent(event)
            return
        event.ignore()
        self.hide_bar(notify=True)
