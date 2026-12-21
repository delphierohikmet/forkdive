"""Light and dark color tokens matching ``ui-winui/Theme.xaml``.

Uses solid panel surfaces where the OS does not provide a blur/glass backdrop.
"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette


@dataclass(frozen=True)
class ThemePalette:
    dark: bool
    mark: QColor
    edge: QColor
    focus: QColor
    surface: QColor
    hover: QColor
    caret: QColor
    selection: QColor
    selection_text: QColor
    stop_fill: QColor
    stop_fill_hover: QColor
    stop_glyph: QColor
    key_cap: QColor
    key_cap_text: QColor
    text_primary: QColor
    text_secondary: QColor
    subtle_hover: QColor
    subtle_pressed: QColor
    critical: QColor
    window_bg: QColor
    control_bg: QColor
    control_border: QColor
    accent: QColor
    accent_hover: QColor
    accent_text: QColor
    menu_bg: QColor


DARK_PALETTE = ThemePalette(
    dark=True,
    mark=QColor("#E0301E"),
    edge=QColor(255, 255, 255, 0x2E),
    focus=QColor(0xD9, 0xE2, 0xE6, 0xA0),
    surface=QColor("#0E1B2C"),
    hover=QColor(255, 255, 255, 0x0E),
    caret=QColor("#D9E2E6"),
    selection=QColor("#0B4A5C"),
    selection_text=QColor("#FFFFFF"),
    stop_fill=QColor("#F4F7F8"),
    stop_fill_hover=QColor("#D9E2E6"),
    stop_glyph=QColor("#0E1B2C"),
    key_cap=QColor("#D9E2E6"),
    key_cap_text=QColor("#0E1B2C"),
    text_primary=QColor("#F4F7F8"),
    text_secondary=QColor(244, 247, 248, 178),
    subtle_hover=QColor(255, 255, 255, 18),
    subtle_pressed=QColor(255, 255, 255, 12),
    critical=QColor("#FF99A4"),
    window_bg=QColor("#141923"),
    control_bg=QColor(255, 255, 255, 14),
    control_border=QColor(255, 255, 255, 36),
    accent=QColor("#0B4A5C"),
    accent_hover=QColor("#0E5D73"),
    accent_text=QColor("#FFFFFF"),
    menu_bg=QColor("#182232"),
)

LIGHT_PALETTE = ThemePalette(
    dark=False,
    mark=QColor("#E0301E"),
    edge=QColor(0, 0, 0, 0x26),
    focus=QColor(0x0B, 0x4A, 0x5C, 0xB0),
    surface=QColor("#F4F7F8"),
    hover=QColor(0, 0, 0, 0x08),
    caret=QColor("#0B4A5C"),
    selection=QColor("#0B4A5C"),
    selection_text=QColor("#FFFFFF"),
    stop_fill=QColor("#0E1B2C"),
    stop_fill_hover=QColor("#0B4A5C"),
    stop_glyph=QColor("#FFFFFF"),
    key_cap=QColor("#D9E2E6"),
    key_cap_text=QColor("#0E1B2C"),
    text_primary=QColor("#0E1B2C"),
    text_secondary=QColor(14, 27, 44, 165),
    subtle_hover=QColor(0, 0, 0, 12),
    subtle_pressed=QColor(0, 0, 0, 20),
    critical=QColor("#C42B1C"),
    window_bg=QColor("#F3F5F7"),
    control_bg=QColor("#FFFFFF"),
    control_border=QColor(14, 27, 44, 38),
    accent=QColor("#0B4A5C"),
    accent_hover=QColor("#0E5D73"),
    accent_text=QColor("#FFFFFF"),
    menu_bg=QColor("#FFFFFF"),
)


def is_dark_mode() -> bool:
    app = QGuiApplication.instance()
    if app is not None:
        try:
            hints = QGuiApplication.styleHints()
            if hasattr(hints, "colorScheme"):
                scheme = hints.colorScheme()
                if scheme == Qt.ColorScheme.Dark:
                    return True
                if scheme == Qt.ColorScheme.Light:
                    return False
        except Exception:
            pass
        try:
            return QGuiApplication.palette().color(QPalette.Window).lightness() < 128
        except Exception:
            pass
    return True


def current_palette() -> ThemePalette:
    return DARK_PALETTE if is_dark_mode() else LIGHT_PALETTE


def qcolor_css(color: QColor) -> str:
    if color.alpha() == 255:
        return color.name()
    return f"rgba({color.red()},{color.green()},{color.blue()},{color.alpha()})"
