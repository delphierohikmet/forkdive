"""Yerel uygulama dizini: Başlat menüsündeki her uygulamayı adıyla anında açar (model yok).

Get-StartApps listesi bir kez çıkarılıp %APPDATA%\\Forkdive\\apps.json'a yazılır; sonraki açılışlarda
önce önbellek kullanılır, arka planda tazelenir. Açma, Windows kabuğunun shell:AppsFolder yolu ile yapılır.
"""
import difflib, json, re, subprocess, sys, threading
import userdata

CACHE = userdata.DIR / "apps.json"
APPS = []          # [(norm_name, name, app_id)]
_lock = threading.Lock()

VERBS = r"(?:aç|açar mısın|açabilir misin|açsana|açın|başlat|başlatır mısın|çalıştır|open|launch|start)"
# Türkçe belirtme ekleri: Paint'i, Spotify'ı, hesap makinesini, notepadi
SUFFIX = re.compile(r"(?:'?(?:sını|sini|sunu|sünü|yı|yi|yu|yü|nı|ni|nu|nü|ı|i|u|ü))$")


def norm(s):
    s = s.replace("İ", "i").replace("I", "ı").lower()
    s = re.sub(r"[^a-zçğıöşü0-9 ]", " ", s.replace("'", "").replace("’", ""))
    return " ".join(s.split())


def _set(items):
    global APPS
    rows = [(norm(i["Name"]), i["Name"], i["AppID"]) for i in items if i.get("Name") and i.get("AppID")]
    with _lock:
        APPS = rows


def refresh():
    try:
        if sys.platform != "win32":
            from osal import backend
            items = [{"Name": n, "AppID": p} for n, p in backend.apps().items()]
        else:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
                capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
            items = json.loads(out.stdout.decode("utf8") or "[]")
            if isinstance(items, dict):
                items = [items]
        if items:
            _set(items)
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(json.dumps(items, ensure_ascii=False), encoding="utf8")
    except Exception:
        pass


def load():
    try:
        _set(json.loads(CACHE.read_text(encoding="utf8")))
    except Exception:
        pass
    threading.Thread(target=refresh, daemon=True).start()


ALIASES = {"vs code": "visual studio code", "vscode": "visual studio code", "code": "visual studio code",
           "hesap makinası": "hesap makinesi", "notepad": "not defteri", "calculator": "hesap makinesi",
           "tft": "teamfight tactics", "lol": "league of legends", "ayarlar": "ayarlar", "dosyalar": "dosya gezgini",
           "explorer": "dosya gezgini", "cmd": "komut istemi", "terminal": "terminal", "paint": "paint"}

def _candidates(phrase):
    p = norm(phrase)
    p = ALIASES.get(p, p)
    out = [p] if sys.platform == "win32" else [norm(phrase), p]
    q = SUFFIX.sub("", p.replace(" ", " "))
    if q and q != p:
        out.append(q)
    # son kelimedeki eki at: "hesap makinesini" -> "hesap makinesi"
    words = p.split()
    if words:
        last = SUFFIX.sub("", words[-1])
        if last and last != words[-1]:
            out.append(" ".join(words[:-1] + [last]))
            if last.endswith("s"):
                out.append(" ".join(words[:-1] + [last[:-1]]))
    return [c for c in dict.fromkeys(out) if c]


def find(phrase):
    """En iyi eşleşen (ad, app_id) ya da None."""
    with _lock:
        apps = list(APPS)
    if not apps:
        return None
    best, score = None, 0.0
    for cand in _candidates(phrase):
        for n, name, aid in apps:
            if n == cand:
                return name, aid
            s = difflib.SequenceMatcher(None, cand, n).ratio()
            if n.startswith(cand + " ") or cand.startswith(n + " ") or (len(cand) >= 4 and cand in n.split()):
                s = max(s, 0.86)
            if s > score:
                best, score = (name, aid), s
    return best if score >= 0.84 else None


def parse(text):
    """'Paint'i aç' -> ('Paint', app_id, kalan). Komut bir uygulama açma değilse None."""
    t = text.strip().rstrip(".!?")
    m = re.match(rf"(?i)^(.+?)\s+{VERBS}\b(.*)$", t) or re.match(rf"(?i)^{VERBS}\s+(.+?)()$", t)
    if not m:
        return None
    hit = find(m.group(1))
    if not hit:
        return None
    rest = re.sub(r"(?i)^[\s,]*(?:ve sonra|ve|sonra|ardından)\s+", "", m.group(2).strip(" ,."))
    return hit[0], hit[1], rest


def launch(app_id):
    if sys.platform != "win32":
        from osal import backend
        return backend.launch(app_id)
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app_id], creationflags=subprocess.CREATE_NO_WINDOW)
