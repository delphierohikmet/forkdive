"""JSON-line protocol between the Qt UI and ``forkdive --core``.

Mirrors ``ui-winui/Protocol.cs`` and ``desktop/PROTOCOL.md``.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from typing import Any, Union


@dataclass(frozen=True)
class UiState:
    placeholder: str = ""
    text: str = ""
    mode: str = ""
    live: bool = False
    busy: bool = False
    note: bool = False
    question: bool = False


@dataclass(frozen=True)
class ModelOption:
    id: str
    label: str


@dataclass(frozen=True)
class BrainOption:
    id: str
    label: str
    available: bool
    path: str | None
    models: tuple[ModelOption, ...]


@dataclass(frozen=True)
class ChoiceOption:
    id: str
    label: str


@dataclass(frozen=True)
class SettingsOptions:
    brains: tuple[BrainOption, ...]
    efforts: tuple[ChoiceOption, ...]
    cursors: tuple[ChoiceOption, ...]
    error: str | None


@dataclass(frozen=True)
class SettingsValue:
    brain: str = ""
    codex_model: str = ""
    claude_model: str = ""
    effort: str = ""
    ptt_label: str = ""
    cursor: str = ""
    language: str = "auto"
    lang: str = ""  # the language "auto" stands for
    capturing: bool = False


@dataclass(frozen=True)
class SettingsState:
    value: SettingsValue
    options: SettingsOptions | None
    languages: tuple[ChoiceOption, ...] = ()


@dataclass(frozen=True)
class UiEvent:
    state: UiState


@dataclass(frozen=True)
class LevelEvent:
    value: float


@dataclass(frozen=True)
class ShowEvent:
    pass


@dataclass(frozen=True)
class HideEvent:
    pass


@dataclass(frozen=True)
class ToggleEvent:
    pass


@dataclass(frozen=True)
class PeekEvent:
    pass


@dataclass(frozen=True)
class QuitEvent:
    pass


@dataclass(frozen=True)
class SettingsEvent:
    state: SettingsState


CoreEvent = Union[
    UiEvent,
    LevelEvent,
    ShowEvent,
    HideEvent,
    ToggleEvent,
    PeekEvent,
    QuitEvent,
    SettingsEvent,
]


def _str(obj: dict[str, Any], key: str, fallback: str = "") -> str:
    val = obj.get(key)
    return val if isinstance(val, str) else fallback


def _bool(obj: dict[str, Any], key: str, fallback: bool = False) -> bool:
    val = obj.get(key)
    return val if isinstance(val, bool) else fallback


def _float(obj: dict[str, Any], key: str, fallback: float = 0.0) -> float:
    val = obj.get(key)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        fval = float(val)
        if math.isfinite(fval):
            return fval
    return fallback


def _parse_choices(raw: Any) -> tuple[ChoiceOption, ...]:
    if not isinstance(raw, list):
        return ()
    return tuple(
        ChoiceOption(_str(item, "id"), _str(item, "label"))
        for item in raw
        if isinstance(item, dict)
    )


def _parse_options(raw: Any) -> SettingsOptions | None:
    if not isinstance(raw, dict):
        return None
    brains_raw = raw.get("brains")
    brains: list[BrainOption] = []
    if isinstance(brains_raw, list):
        for item in brains_raw:
            if not isinstance(item, dict):
                continue
            path_val = item.get("path")
            path = path_val if isinstance(path_val, str) else None
            models_raw = item.get("models")
            models: tuple[ModelOption, ...] = ()
            if isinstance(models_raw, list):
                models = tuple(
                    ModelOption(_str(m, "id"), _str(m, "label"))
                    for m in models_raw
                    if isinstance(m, dict)
                )
            brains.append(
                BrainOption(
                    id=_str(item, "id"),
                    label=_str(item, "label"),
                    available=_bool(item, "available", True),
                    path=path,
                    models=models,
                )
            )
    err_val = raw.get("error")
    error = err_val if isinstance(err_val, str) else None
    return SettingsOptions(
        brains=tuple(brains),
        efforts=_parse_choices(raw.get("efforts")),
        cursors=_parse_choices(raw.get("cursors")),
        error=error,
    )


def parse_event(line: str) -> CoreEvent | None:
    """Parse a single JSON line from the core. Unknown or malformed lines return ``None``."""
    if not line or not line.strip():
        return None
    try:
        obj = json.loads(line)
    except (ValueError, TypeError):
        return None
    if not isinstance(obj, dict):
        return None
    kind = _str(obj, "t")
    if kind == "ui":
        mode = _str(obj, "mode")
        return UiEvent(
            UiState(
                placeholder=_str(obj, "placeholder"),
                text=_str(obj, "text"),
                mode=mode,
                live=_bool(obj, "live", False),
                busy=_bool(obj, "busy", mode != ""),
                note=_bool(obj, "note", False),
                question=_bool(obj, "question", False),
            )
        )
    if kind == "level":
        val = _float(obj, "v", 0.0)
        return LevelEvent(max(0.0, min(1.0, val)))
    if kind == "show":
        return ShowEvent()
    if kind == "hide":
        return HideEvent()
    if kind == "toggle":
        return ToggleEvent()
    if kind == "peek":
        return PeekEvent()
    if kind == "quit":
        return QuitEvent()
    if kind == "settings":
        val_raw = obj.get("value")
        if not isinstance(val_raw, dict):
            return None
        value = SettingsValue(
            brain=_str(val_raw, "brain"),
            codex_model=_str(val_raw, "codex_model"),
            claude_model=_str(val_raw, "claude_model"),
            effort=_str(val_raw, "effort"),
            ptt_label=_str(val_raw, "ptt_label"),
            cursor=_str(val_raw, "cursor"),
            language=_str(val_raw, "language", "auto"),
            lang=_str(val_raw, "lang"),
            capturing=_bool(val_raw, "capturing"),
        )
        return SettingsEvent(SettingsState(value, _parse_options(obj.get("options")), _parse_choices(obj.get("languages"))))
    return None


def _encode(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"


def cmd_send(text: str) -> str:
    return _encode({"c": "send", "text": text})


def cmd_simple(command: str) -> str:
    return _encode({"c": command})


def cmd_setting(key: str, value: str) -> str:
    return _encode({"c": "settings", "value": {key: value}})
