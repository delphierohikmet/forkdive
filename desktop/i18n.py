"""The interface's words: one JSON file per language in lang/. Standard library only, because every process uses it.

A new language needs only a new file with the same keys as en.json. Its "name" is how Settings lists it.
A key that is missing there is shown in English.
"""
import json, locale, os, subprocess, sys
from pathlib import Path

DIR = Path(__file__).resolve().parent / "lang"
FALLBACK = "en"
_cache = {}
_code = None


def read(code):
    if code not in _cache: _cache[code] = json.loads((DIR / f"{code}.json").read_text("utf8"))
    return _cache[code]


def available():
    """[(code, own name)], sorted by code."""
    return [(p.stem, read(p.stem)["name"]) for p in sorted(DIR.glob("*.json"))]


def system():
    """The language of the computer's own menus, such as "tr" or "en"; "" when unknown."""
    try:
        if sys.platform == "win32":
            import ctypes
            name = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
        elif sys.platform == "darwin":
            out = subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=5).stdout
            name = out.replace("(", " ").replace('"', " ").replace(",", " ").split()[0]
        else:
            name = next((os.environ[k] for k in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(k)), "")
    except (OSError, subprocess.SubprocessError, IndexError, AttributeError):
        name = ""
    return name.replace("-", "_").split("_")[0].split(".")[0].lower()


def resolve(choice):
    """The setting ("auto" or a code) -> a language that has a file."""
    codes = {p.stem for p in DIR.glob("*.json")}
    choice = os.environ.get("FORKDIVE_LANG") or choice
    if choice not in codes: choice = system()
    return choice if choice in codes else FALLBACK


def use(choice):
    """Switch this process to a language. True if it changed."""
    global _code
    old, _code = _code, resolve(choice)
    return old != _code


def code():
    if _code is None: use("auto")
    return _code


def t(key, /, **values):
    text = read(code()).get(key) or read(FALLBACK).get(key) or key
    return text.format(**values) if values else text


def shortcut(name):
    """A shortcut such as "Ctrl+Alt+Space" with the key named in the user's language."""
    return name.replace("Space", t("key.space"))
