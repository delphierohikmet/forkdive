"""Forkdive'ın kısa belleği: son istekler ve nasıl bittikleri. "Devam et", "onu kapat" gibi sözler bununla anlaşılır.

Dosya yalnızca bu bilgisayarda durur: %APPDATA%\\Forkdive\\session.json. "Yeni konuşma" siler. Ekran görüntüsü saklanmaz.
"""
import json, os, time
import userdata

FILE = userdata.DIR / "session.json"
KEEP, SHOW, STALE = 30, 8, 12 * 3600
STATES = {"done": "finished", "stopped": "stopped by the user", "failed": "failed", "active": "cut off when Forkdive closed", "waiting": "waiting for an answer"}


class Memory:
    def __init__(self, file=FILE):
        self.file, self.items, self.open = file, [], None
        try:
            data = json.loads(file.read_text("utf8"))
            self.items = [i for i in data if isinstance(i, dict) and isinstance(i.get("asked"), list)][-KEEP:]
        except (OSError, ValueError, TypeError):
            pass

    @property
    def waiting(self):
        return self.open is not None and self.open["state"] == "waiting"

    def begin(self, requests):
        if self.open:                                # cevap bekleyen ya da sürdürülen iş
            self.open.update(asked=list(requests), state="active")
        else:
            self.open = {"time": time.time(), "asked": list(requests), "state": "active", "result": ""}
            self.items = (self.items + [self.open])[-KEEP:]
        self.save()

    def track(self, asked, log, notes):
        """Süren işin son hali. Forkdive kapansa da "devam et" nerede kalındığını bilsin."""
        if not self.open: return
        self.open.update(asked=list(asked), last=[str(x)[:160] for x in list(log)[-6:]], notes=list(notes), time=time.time()); self.save()

    def unfinished(self):
        """Sonu yazılmamış son iş (Forkdive iş sürerken kapandı), yoksa None."""
        last = self.items[-1] if self.items else None
        return last if last and last is not self.open and last.get("state") == "active" and last["asked"] and time.time() - last.get("time", 0) < STALE else None

    def take(self, item):
        self.open = item

    def tell(self, item):
        """Yarım kalan iş kullanıcıya bir kez söylenir. İlk kez ise True."""
        if item.get("told"): return False
        item["told"] = True; self.save(); return True

    def end(self, state, result, log=()):
        if not self.open: return
        self.open.update(state=state, result=str(result)[:400])
        if state == "done": self.open.pop("last", None); self.open.pop("notes", None)
        elif log: self.open["last"] = [str(x)[:160] for x in list(log)[-6:]]
        if state != "waiting": self.open = None
        self.save()

    def text(self):
        """Modele verilecek özet (süren görev hariç, yalnızca son saatler)."""
        out = []
        for i in [i for i in self.items if i is not self.open and time.time() - i.get("time", 0) < STALE][-SHOW:]:
            line = f"- User: {' / '.join(i['asked'])[:300]} -> {STATES.get(i.get('state'), 'ended')}"
            if i.get("result"): line += f": {i['result'][:240]}"
            if i.get("notes"): line += f" (notes: {'; '.join(i['notes'])[-1500:]})"
            if i.get("last"): line += f" (last actions: {'; '.join(i['last'])[:300]})"
            out.append(line)
        return "\n".join(out)

    def clear(self):
        self.items, self.open = [], None; self.save()

    def save(self):
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.items, ensure_ascii=False), "utf8"); os.replace(tmp, self.file)
        except OSError:
            pass
