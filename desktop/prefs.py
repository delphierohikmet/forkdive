"""Forkdive ayarları: hangi CLI (kullanıcının kendi aboneliği) ve hangi model.

Dosya: userdata.DIR/settings.json. Hem çekirdek hem motor okur; yalnızca standart kütüphane kullanır.
"""
import json, os, shutil, subprocess, sys
from pathlib import Path
import userdata

FILE = userdata.DIR / "settings.json"

BRAINS = ("auto", "codex", "claude")
EFFORTS = ("low", "medium", "high")
CURSORS = ("fast", "balanced", "deliberate")
DEFAULTS = {"brain": "auto", "codex_model": "gpt-6.1-terra", "claude_model": "claude-haiku-5-5", "effort": "low", "ptt_vk": 0x77, "cursor": "balanced"}

# Claude Code CLI'da model listeleme komutu yok; güncel görsel destekli modeller.
CLAUDE_MODELS = [
    {"id": "claude-haiku-5-5", "label": "Claude Haiku 5.5 · en hızlı"},
    {"id": "claude-sonnet-5-6", "label": "Claude Sonnet 5.6 · dengeli"},
    {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5"},
    {"id": "claude-opus-5-6", "label": "Claude Opus 5.6 · daha akıllı"},
    {"id": "claude-fable-5-2", "label": "Claude Fable 5.2 · en yetenekli, yavaş"},
]


def load():
    try:
        data = json.loads(FILE.read_text("utf8"))
    except (OSError, ValueError):
        data = {}
    return clean({**DEFAULTS, **(data if isinstance(data, dict) else {})})


def clean(s):
    out = dict(DEFAULTS)
    if s.get("brain") in BRAINS: out["brain"] = s["brain"]
    if s.get("effort") in EFFORTS: out["effort"] = s["effort"]
    if s.get("cursor") in CURSORS: out["cursor"] = s["cursor"]
    v = s.get("ptt_vk")
    if isinstance(v, int) and 3 <= v <= 254: out["ptt_vk"] = v
    for k in ("codex_model", "claude_model"):
        v = str(s.get(k) or "").strip()
        if v and len(v) < 80 and all(ch.isalnum() or ch in "-._" for ch in v):
            out[k] = v
    return out


NAMES = {0x08: "Geri silme", 0x09: "Tab", 0x0D: "Enter", 0x10: "Shift", 0x11: "Ctrl", 0x12: "Alt", 0x13: "Pause", 0x14: "Caps Lock",
         0x20: "Boşluk", 0x21: "Page Up", 0x22: "Page Down", 0x23: "End", 0x24: "Home", 0x25: "Sol ok", 0x26: "Yukarı ok",
         0x27: "Sağ ok", 0x28: "Aşağı ok", 0x2C: "Print Screen", 0x2D: "Insert", 0x2E: "Delete", 0x5B: "Sol Super", 0x5C: "Sağ Super",
         0x90: "Num Lock", 0x91: "Scroll Lock", 0xA0: "Sol Shift", 0xA1: "Sağ Shift", 0xA2: "Sol Ctrl", 0xA3: "Sağ Ctrl",
         0xA4: "Sol Alt", 0xA5: "Sağ Alt"}
if sys.platform == "darwin": NAMES |= {0x5B: "Sol Command", 0x5C: "Sağ Command", 0xA4: "Sol Option", 0xA5: "Sağ Option"}
MOUSE = {4: "Fare orta tuşu", 5: "Fare yan tuşu (geri)", 6: "Fare yan tuşu (ileri)"}

def key_label(vk):
    """Sanal tuş kodunun okunur adı: F8, Fare yan tuşu (geri), Sağ Ctrl..."""
    if vk in MOUSE: return MOUSE[vk]
    if 0x70 <= vk <= 0x87: return f"F{vk - 0x6F}"
    if sys.platform != "win32":
        return NAMES.get(vk) or (chr(vk) if 0x30 <= vk <= 0x5A else f"Sayısal {vk - 0x60}" if 0x60 <= vk <= 0x69 else f"Tuş {vk}")
    try:
        import ctypes
        u = ctypes.windll.user32
        sc = u.MapVirtualKeyW(vk, 0)
        ext = vk in (0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0xA3, 0xA5, 0x5B, 0x5C)
        buf = ctypes.create_unicode_buffer(64)
        if sc and u.GetKeyNameTextW((sc << 16) | (ext << 24), buf, 64): return buf.value
    except Exception:
        pass
    return f"Tuş {vk}"


def save(s):
    s = clean({**load(), **s})
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=2), "utf8")
    os.replace(tmp, FILE)
    return s


def which(name):
    if sys.platform != "win32": return shutil.which(name)
    return shutil.which(name + ".cmd") or shutil.which(name + ".exe") or shutil.which(name)


def codex_native():
    """Codex CLI'nin doğrudan çalıştırılabilir codex.exe'si (npm kurulumunda .cmd yerine yerel ikili), yoksa None."""
    npm = Path(os.environ.get("APPDATA", "")) / "npm" / "node_modules" / "@openai" / "codex" / "node_modules" / "@openai"
    for arch, triple in (("x64", "x86_64-pc-windows-msvc"), ("arm64", "aarch64-pc-windows-msvc")):
        exe = npm / f"codex-win32-{arch}" / "vendor" / triple / "bin" / "codex.exe"
        if exe.is_file():
            return str(exe)
    found = shutil.which("codex.exe")
    return found


def codex_models(exe):
    """Kullanıcının Codex hesabında listelenen, görüntü kabul eden modeller."""
    try:
        r = subprocess.run([exe, "debug", "models"], capture_output=True, timeout=40,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        models = json.loads(r.stdout)["models"]
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return []
    return [{"id": m["slug"], "label": m.get("display_name") or m["slug"]} for m in models
            if m.get("visibility") == "list" and "image" in (m.get("input_modalities") or [])]


def detect():
    """Bu bilgisayardaki CLI'lar ve seçilebilir modeller. Birkaç saniye sürebilir (codex debug models)."""
    codex, claude = which("codex"), which("claude")
    return {
        "brains": [
            {"id": "auto", "label": "Otomatik · önce ChatGPT, kota dolunca Claude", "available": bool(codex or claude), "models": []},
            {"id": "codex", "label": "ChatGPT · Codex CLI", "available": bool(codex), "path": codex or "",
             "models": codex_models(codex) if codex else []},
            {"id": "claude", "label": "Claude · Claude Code CLI", "available": bool(claude), "path": claude or "",
             "models": CLAUDE_MODELS if claude else []},
        ],
        "efforts": [{"id": "low", "label": "Hızlı"}, {"id": "medium", "label": "Dengeli"}, {"id": "high", "label": "Derin"}],
        "cursors": [{"id": "fast", "label": "Anında"}, {"id": "balanced", "label": "Dengeli"}, {"id": "deliberate", "label": "Yavaş"}],
    }
