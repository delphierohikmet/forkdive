"""Ses modeli: ilk açılışta bir kez iner, SHA-256 ile doğrulanır. Ekran kartı olan bilgisayarda büyük, olmayanda küçük model."""
import hashlib, os, ssl, subprocess, sys, threading, urllib.request
import runtime, userdata
from i18n import t

URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/"
MODELS = {
    "gpu": ("ggml-large-v3-turbo-q5_0.bin", 574041195, "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2"),
    "cpu": ("ggml-small-q5_1.bin", 190085487, "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb"),
}
_kind = None


def kind():
    """"gpu" ya da "cpu". Ekran kartı sürücüsü sorgusu yarım saniye sürebilir, bir kez yapılır."""
    global _kind
    if _kind is None:
        flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
        exe = runtime.speech_bin()
        try: out = subprocess.run([str(exe), "--probe"], cwd=exe.parent, capture_output=True, timeout=30, **flags).stdout
        except (OSError, subprocess.TimeoutExpired): out = b""
        _kind = "gpu" if out.strip() == b"gpu" else "cpu"
    return _kind


def ready():
    """İnmiş modelin yolu ya da None."""
    name, size, _ = MODELS[kind()]
    path = userdata.MODELS / name
    try: return path if path.stat().st_size == size else None
    except OSError: return None


def _context():
    import certifi
    return ssl.create_default_context(cafile=certifi.where())


def fetch(progress, cancelled=threading.Event()):
    """Modeli indir; yarım kalan yerden sürer. progress(0..100). Ağ ya da disk sorununda OSError."""
    if ready(): return
    name, size, digest = MODELS[kind()]
    userdata.MODELS.mkdir(parents=True, exist_ok=True)
    path = userdata.MODELS / name
    part = path.with_suffix(".part")
    have = part.stat().st_size if part.exists() else 0
    if have > size: part.unlink(); have = 0
    if have < size:
        req = urllib.request.Request(URL + name, headers={"Range": f"bytes={have}-", "User-Agent": "Forkdive"})
        with urllib.request.urlopen(req, timeout=30, context=_context()) as r:
            if r.status != 206: have = 0                       # sunucu kaldığı yerden vermedi: baştan
            with open(part, "ab" if have else "wb") as f:
                shown = -1
                while block := r.read(1 << 18):
                    if cancelled.is_set(): return
                    f.write(block); have += len(block)
                    if have * 100 // size != shown: shown = have * 100 // size; progress(shown)
    if have != size: raise OSError(t("speech.cut"))
    sha = hashlib.sha256()
    with open(part, "rb") as f:
        while block := f.read(1 << 20): sha.update(block)
    if sha.hexdigest() != digest:
        part.unlink(); raise OSError(t("speech.corrupt"))
    os.replace(part, path)
