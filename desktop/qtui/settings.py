"""Forkdive settings window, matching ``ui-winui/SettingsWindow.xaml(.cs)``."""
from __future__ import annotations

from typing import Callable, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from i18n import t

from . import platform, theme
from .mark import MarkWidget
from .protocol import BrainOption, ChoiceOption, SettingsState, cmd_setting, cmd_simple


class _ChoiceBar(QWidget):
    """Segmented selector bar mirroring WinUI ``SelectorBar``."""

    choice_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._group.buttonClicked.connect(self._on_clicked)
        self._buttons: list[tuple[str, QPushButton]] = []
        self._layout.addStretch(1)

    def _on_clicked(self, button: QPushButton) -> None:
        choice_id = button.property("choiceId")
        if isinstance(choice_id, str):
            self.choice_selected.emit(choice_id)

    def set_choices(self, choices: Sequence[ChoiceOption], current_id: str) -> None:
        self._group.blockSignals(True)
        try:
            for _, btn in self._buttons:
                self._group.removeButton(btn)
                self._layout.removeWidget(btn)
                btn.deleteLater()
            self._buttons.clear()

            for idx, choice in enumerate(choices):
                btn = QPushButton(choice.label, self)
                btn.setCheckable(True)
                btn.setProperty("choiceId", choice.id)
                btn.setProperty("segmented", True)
                btn.setCursor(Qt.PointingHandCursor)
                btn.setChecked(choice.id == current_id)
                self._group.addButton(btn)
                self._layout.insertWidget(idx, btn)
                self._buttons.append((choice.id, btn))
        finally:
            self._group.blockSignals(False)

    def selected_id(self) -> str | None:
        checked = self._group.checkedButton()
        if checked is None:
            return None
        val = checked.property("choiceId")
        return val if isinstance(val, str) else None

    def buttons(self) -> list[tuple[str, QPushButton]]:
        return list(self._buttons)


class SettingsWindow(QWidget):
    """Brain, model, effort, cursor speed, and push-to-talk settings.

    Every change is sent live to the core, which saves it and replies with a
    fresh settings snapshot.
    """

    closed = Signal()

    def __init__(
        self,
        send: Callable[[str], bool],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self._send = send
        self._applying = False
        self._state: SettingsState | None = None
        self._palette = theme.current_palette()
        self._brain_buttons: list[tuple[str, QRadioButton]] = []
        self._texts: list[tuple[Callable[[str], None], str]] = []

        self._text(self.setWindowTitle, "settings.window")
        self.setWindowIcon(platform.load_mark_icon())
        self.resize(460, 640)
        self._center_on_screen()

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(18)

        # Header
        header = QHBoxLayout()
        header.setSpacing(10)
        self.mark = MarkWidget(26, self._palette.mark, self)
        title = QLabel(self)
        self._text(title.setText, "settings.title")
        title.setFont(platform.system_font(pixel_size=20, weight=QFont.DemiBold))
        header.addWidget(self.mark)
        header.addWidget(title, 0, Qt.AlignVCenter)
        header.addStretch(1)
        root.addLayout(header)

        # Scroll area
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget(scroll)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 12, 0)
        body_layout.setSpacing(18)

        self.scanning_label = QLabel(body)
        self._text(self.scanning_label.setText, "settings.scanning")
        self.scanning_label.setProperty("role", "secondary")
        body_layout.addWidget(self.scanning_label)

        self.error_label = QLabel("", body)
        self.error_label.setWordWrap(True)
        self.error_label.setProperty("role", "critical")
        self.error_label.setVisible(False)
        body_layout.addWidget(self.error_label)

        # Language section
        self.language_section = QWidget(body)
        language_l = QVBoxLayout(self.language_section)
        language_l.setContentsMargins(0, 0, 0, 0)
        language_l.setSpacing(6)
        language_title = QLabel(self.language_section)
        self._text(language_title.setText, "settings.language")
        language_title.setFont(platform.system_font(pixel_size=14, weight=QFont.DemiBold))
        self.languages = QComboBox(self.language_section)
        self.languages.setMinimumWidth(280)
        self.languages.currentIndexChanged.connect(self._on_language_changed)
        language_l.addWidget(language_title)
        language_l.addWidget(self.languages, 0, Qt.AlignLeft)
        self.language_section.setVisible(False)
        body_layout.addWidget(self.language_section)

        # Brain section
        self.brain_section = QWidget(body)
        brain_l = QVBoxLayout(self.brain_section)
        brain_l.setContentsMargins(0, 0, 0, 0)
        brain_l.setSpacing(6)
        brain_title = QLabel(self.brain_section)
        self._text(brain_title.setText, "settings.brain")
        brain_title.setFont(platform.system_font(pixel_size=14, weight=QFont.DemiBold))
        brain_desc = QLabel(self.brain_section)
        self._text(brain_desc.setText, "settings.brain_help")
        brain_desc.setWordWrap(True)
        brain_desc.setProperty("role", "secondary")
        brain_desc.setFont(platform.system_font(pixel_size=12))
        self._brain_group = QButtonGroup(self.brain_section)
        self._brain_group.setExclusive(True)
        self._brain_group.buttonClicked.connect(self._on_brain_changed)
        self._brain_radios_layout = QVBoxLayout()
        self._brain_radios_layout.setContentsMargins(0, 2, 0, 0)
        self._brain_radios_layout.setSpacing(6)
        brain_l.addWidget(brain_title)
        brain_l.addWidget(brain_desc)
        brain_l.addLayout(self._brain_radios_layout)
        self.brain_section.setVisible(False)
        body_layout.addWidget(self.brain_section)

        # Codex model section
        self.codex_section = QWidget(body)
        codex_l = QVBoxLayout(self.codex_section)
        codex_l.setContentsMargins(0, 0, 0, 0)
        codex_l.setSpacing(6)
        codex_title = QLabel(self.codex_section)
        self._text(codex_title.setText, "settings.codex_model")
        codex_title.setFont(platform.system_font(pixel_size=14, weight=QFont.DemiBold))
        self.codex_models = QComboBox(self.codex_section)
        self.codex_models.setMinimumWidth(280)
        self.codex_models.currentIndexChanged.connect(self._on_codex_changed)
        codex_l.addWidget(codex_title)
        codex_l.addWidget(self.codex_models, 0, Qt.AlignLeft)
        self.codex_section.setVisible(False)
        body_layout.addWidget(self.codex_section)

        # Claude model section
        self.claude_section = QWidget(body)
        claude_l = QVBoxLayout(self.claude_section)
        claude_l.setContentsMargins(0, 0, 0, 0)
        claude_l.setSpacing(6)
        claude_title = QLabel(self.claude_section)
        self._text(claude_title.setText, "settings.claude_model")
        claude_title.setFont(platform.system_font(pixel_size=14, weight=QFont.DemiBold))
        self.claude_models = QComboBox(self.claude_section)
        self.claude_models.setMinimumWidth(280)
        self.claude_models.currentIndexChanged.connect(self._on_claude_changed)
        claude_l.addWidget(claude_title)
        claude_l.addWidget(self.claude_models, 0, Qt.AlignLeft)
        self.claude_section.setVisible(False)
        body_layout.addWidget(self.claude_section)

        # Effort section
        self.effort_section = QWidget(body)
        effort_l = QVBoxLayout(self.effort_section)
        effort_l.setContentsMargins(0, 0, 0, 0)
        effort_l.setSpacing(6)
        effort_title = QLabel(self.effort_section)
        self._text(effort_title.setText, "settings.effort")
        effort_title.setFont(platform.system_font(pixel_size=14, weight=QFont.DemiBold))
        self.efforts = _ChoiceBar(self.effort_section)
        self.efforts.choice_selected.connect(self._on_effort_changed)
        effort_l.addWidget(effort_title)
        effort_l.addWidget(self.efforts)
        self.effort_section.setVisible(False)
        body_layout.addWidget(self.effort_section)

        # Cursor speed section
        self.cursor_section = QWidget(body)
        cursor_l = QVBoxLayout(self.cursor_section)
        cursor_l.setContentsMargins(0, 0, 0, 0)
        cursor_l.setSpacing(6)
        cursor_title = QLabel(self.cursor_section)
        self._text(cursor_title.setText, "settings.cursor")
        cursor_title.setFont(platform.system_font(pixel_size=14, weight=QFont.DemiBold))
        self.cursors = _ChoiceBar(self.cursor_section)
        self.cursors.choice_selected.connect(self._on_cursor_changed)
        cursor_l.addWidget(cursor_title)
        cursor_l.addWidget(self.cursors)
        self.cursor_section.setVisible(False)
        body_layout.addWidget(self.cursor_section)

        # Push-to-talk section (always visible)
        ptt_section = QWidget(body)
        ptt_l = QVBoxLayout(ptt_section)
        ptt_l.setContentsMargins(0, 0, 0, 0)
        ptt_l.setSpacing(6)
        ptt_title = QLabel(ptt_section)
        self._text(ptt_title.setText, "settings.ptt")
        ptt_title.setFont(platform.system_font(pixel_size=14, weight=QFont.DemiBold))
        ptt_desc = QLabel(ptt_section)
        self._text(ptt_desc.setText, "settings.ptt_help")
        ptt_desc.setWordWrap(True)
        ptt_desc.setProperty("role", "secondary")
        ptt_desc.setFont(platform.system_font(pixel_size=12))
        ptt_row = QHBoxLayout()
        ptt_row.setSpacing(10)
        self.ptt_label = QLabel("F8", ptt_section)
        self.ptt_label.setMinimumWidth(120)
        self.ptt_label.setObjectName("pttBadge")
        self.ptt_label.setFont(platform.system_font(pixel_size=13, weight=QFont.DemiBold))
        self.ptt_change = QPushButton(ptt_section)
        self._text(self.ptt_change.setText, "settings.ptt_change")
        self.ptt_change.setCursor(Qt.PointingHandCursor)
        self.ptt_change.clicked.connect(self._on_ptt_change)
        ptt_row.addWidget(self.ptt_label)
        ptt_row.addWidget(self.ptt_change)
        ptt_row.addStretch(1)
        ptt_l.addWidget(ptt_title)
        ptt_l.addWidget(ptt_desc)
        ptt_l.addLayout(ptt_row)
        body_layout.addWidget(ptt_section)

        body_layout.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        # Footer
        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addStretch(1)
        self.refresh_button = QPushButton(self)
        self._text(self.refresh_button.setText, "settings.rescan")
        self.refresh_button.setCursor(Qt.PointingHandCursor)
        self.refresh_button.clicked.connect(self._on_refresh)
        self.close_button = QPushButton(self)
        self._text(self.close_button.setText, "settings.close")
        self.close_button.setObjectName("accentButton")
        self.close_button.setCursor(Qt.PointingHandCursor)
        self.close_button.clicked.connect(self.close)
        footer.addWidget(self.refresh_button)
        footer.addWidget(self.close_button)
        root.addLayout(footer)

        self.apply_theme(self._palette)

    def _text(self, setter: Callable[[str], None], key: str) -> None:
        """Show ``key`` in the current language, now and after every language change."""
        self._texts.append((setter, key))
        setter(t(key))

    def retranslate(self) -> None:
        for setter, key in self._texts:
            setter(t(key))

    def _center_on_screen(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        wa = screen.availableGeometry()
        self.move(
            wa.left() + (wa.width() - self.width()) // 2,
            wa.top() + (wa.height() - self.height()) // 2,
        )

    def brain_buttons(self) -> list[tuple[str, QRadioButton]]:
        return list(self._brain_buttons)

    def apply_theme(self, palette: theme.ThemePalette) -> None:
        self._palette = palette
        self.mark.set_color(palette.mark)
        c = theme.qcolor_css
        self.setStyleSheet(
            f"""
            SettingsWindow, QScrollArea, QScrollArea > QWidget > QWidget {{
                background: {c(palette.window_bg)};
                color: {c(palette.text_primary)};
            }}
            QLabel {{
                background: transparent;
                color: {c(palette.text_primary)};
            }}
            QLabel[role="secondary"] {{
                color: {c(palette.text_secondary)};
            }}
            QLabel[role="critical"] {{
                color: {c(palette.critical)};
            }}
            QLabel#pttBadge {{
                background: {c(palette.control_bg)};
                border: 1px solid {c(palette.control_border)};
                border-radius: 6px;
                padding: 6px 12px;
            }}
            QRadioButton {{
                background: transparent;
                color: {c(palette.text_primary)};
                spacing: 8px;
                padding: 2px 0px;
            }}
            QRadioButton:disabled {{
                color: {c(palette.text_secondary)};
            }}
            QRadioButton::indicator {{
                width: 12px;
                height: 12px;
                border: 2px solid {c(palette.text_secondary)};
                border-radius: 8px;
                background: transparent;
            }}
            QRadioButton::indicator:checked {{
                width: 6px;
                height: 6px;
                border: 5px solid {c(palette.mark)};
            }}
            QRadioButton::indicator:disabled {{
                border-color: {c(palette.control_border)};
            }}
            QRadioButton:focus, QPushButton[segmented="true"]:checked:focus, QPushButton#accentButton:focus {{
                text-decoration: underline;
            }}
            QPushButton:focus, QComboBox:focus {{
                border-color: {c(palette.focus)};
            }}
            QComboBox::down-arrow {{
                image: url("{(platform.ASSETS_DIR / "chevron.svg").as_posix()}");
                width: 12px;
                height: 12px;
            }}
            QComboBox::drop-down {{
                border: none;
                width: 26px;
            }}
            QComboBox {{
                background: {c(palette.control_bg)};
                color: {c(palette.text_primary)};
                border: 1px solid {c(palette.control_border)};
                border-radius: 6px;
                padding: 6px 10px;
            }}
            QPushButton {{
                background: {c(palette.control_bg)};
                color: {c(palette.text_primary)};
                border: 1px solid {c(palette.control_border)};
                border-radius: 6px;
                padding: 6px 14px;
            }}
            QPushButton:hover {{
                background: {c(palette.subtle_hover)};
            }}
            QPushButton:disabled {{
                color: {c(palette.text_secondary)};
            }}
            QPushButton[segmented="true"] {{
                padding: 6px 14px;
                border-radius: 6px;
            }}
            QPushButton[segmented="true"]:checked {{
                background: {c(palette.accent)};
                color: {c(palette.accent_text)};
                border-color: {c(palette.accent)};
            }}
            QPushButton#accentButton {{
                background: {c(palette.accent)};
                color: {c(palette.accent_text)};
                border: none;
                font-weight: 600;
            }}
            QPushButton#accentButton:hover {{
                background: {c(palette.accent_hover)};
            }}
            """
        )

    def apply(self, state: SettingsState) -> None:
        self._state = state
        self._applying = True
        try:
            v = state.value
            ptt = v.ptt_label or "F8"
            self.ptt_label.setText(ptt)
            self.ptt_change.setEnabled(not v.capturing)

            self.languages.clear()
            for choice in state.languages:
                self.languages.addItem(choice.label, choice.id)
            self.languages.setCurrentIndex(self.languages.findData(v.language))
            self.language_section.setVisible(bool(state.languages))

            o = state.options
            self.scanning_label.setVisible(o is None)
            err = (o.error or "") if o is not None else ""
            self.error_label.setText(err)
            self.error_label.setVisible(bool(err))
            show_sections = o is not None
            self.brain_section.setVisible(show_sections)
            self.effort_section.setVisible(show_sections)
            self.cursor_section.setVisible(show_sections)
            if o is None:
                self.codex_section.setVisible(False)
                self.claude_section.setVisible(False)
                return

            # Brains
            self._brain_group.blockSignals(True)
            try:
                for _, rb in self._brain_buttons:
                    self._brain_group.removeButton(rb)
                    self._brain_radios_layout.removeWidget(rb)
                    rb.deleteLater()
                self._brain_buttons.clear()
                for b in o.brains:
                    label = b.label if b.available else f"{b.label} · {t('settings.missing')}"
                    rb = QRadioButton(label, self.brain_section)
                    rb.setProperty("brainId", b.id)
                    rb.setEnabled(b.available)
                    rb.setChecked(b.id == v.brain)
                    self._brain_group.addButton(rb)
                    self._brain_radios_layout.addWidget(rb)
                    self._brain_buttons.append((b.id, rb))
            finally:
                self._brain_group.blockSignals(False)

            codex = next((b for b in o.brains if b.id == "codex"), None)
            claude = next((b for b in o.brains if b.id == "claude"), None)
            self._fill_models(self.codex_models, self.codex_section, codex, v.codex_model)
            self._fill_models(self.claude_models, self.claude_section, claude, v.claude_model)

            self.efforts.set_choices(o.efforts, v.effort)
            self.cursors.set_choices(o.cursors, v.cursor)
        finally:
            self._applying = False

    def _fill_models(
        self,
        combo: QComboBox,
        section: QWidget,
        brain: BrainOption | None,
        current: str,
    ) -> None:
        combo.clear()
        if brain is None or not brain.available or not brain.models:
            section.setVisible(False)
            return
        section.setVisible(True)
        selected = -1
        for idx, m in enumerate(brain.models):
            combo.addItem(m.label, m.id)
            if m.id == current:
                selected = idx
        combo.setCurrentIndex(selected)

    def _on_brain_changed(self, button: QRadioButton) -> None:
        if self._applying:
            return
        brain_id = button.property("brainId")
        if not isinstance(brain_id, str):
            return
        if self._state is not None and brain_id == self._state.value.brain:
            return
        self._send(cmd_setting("brain", brain_id))

    def _on_language_changed(self, index: int) -> None:
        if self._applying or index < 0:
            return
        self._send(cmd_setting("language", self.languages.itemData(index)))

    def _on_codex_changed(self, index: int) -> None:
        if self._applying or index < 0:
            return
        model_id = self.codex_models.itemData(index)
        if isinstance(model_id, str):
            self._send(cmd_setting("codex_model", model_id))

    def _on_claude_changed(self, index: int) -> None:
        if self._applying or index < 0:
            return
        model_id = self.claude_models.itemData(index)
        if isinstance(model_id, str):
            self._send(cmd_setting("claude_model", model_id))

    def _on_effort_changed(self, effort_id: str) -> None:
        if self._applying:
            return
        self._send(cmd_setting("effort", effort_id))

    def _on_cursor_changed(self, cursor_id: str) -> None:
        if self._applying:
            return
        self._send(cmd_setting("cursor", cursor_id))

    def _on_ptt_change(self) -> None:
        self.ptt_label.setText(t("settings.ptt_press"))
        self.ptt_change.setEnabled(False)
        self._send(cmd_simple("ptt_capture"))

    def _on_refresh(self) -> None:
        self.scanning_label.setVisible(True)
        self._send(cmd_simple("refresh"))

    def closeEvent(self, event) -> None:
        super().closeEvent(event)
        self.closed.emit()
