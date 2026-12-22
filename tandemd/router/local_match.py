"""Fast router: exact phrase match on a known command, plus a fuzzy match of the app-name slot.
Stdlib only. It routes only when the whole utterance is the command; anything extra goes to the brain."""
import json, re
from difflib import SequenceMatcher
from pathlib import Path

COMMANDS = Path(__file__).with_name("commands.json")
FILLER = re.compile(r"\b(um+|uh+|hm+|hey|ok|okay|so|please|tandem|just|now|the|a|an|can you|could you|would you|will you|for me)\b")
VENDOR = {"google", "microsoft", "apple", "adobe"}  # "chrome" for "Google Chrome"


def norm(t: str) -> str:
    t = re.sub(r"[^a-z0-9 ]", " ", t.lower())
    return " ".join(FILLER.sub(" ", t).split())


def installed_apps(dirs=("/Applications", "/System/Applications")) -> dict:
    """normalized name or alias -> real app name"""
    out = {}
    for d in dirs:
        for p in Path(d).glob("*.app"):
            n = norm(p.stem)
            out.setdefault(n, p.stem)
            w = n.split()
            if len(w) > 1 and w[0] in VENDOR:
                out.setdefault(" ".join(w[1:]), p.stem)
    return out


def load_commands() -> list:
    return json.loads(COMMANDS.read_text())


def fill(argv: list, app: str | None) -> list:
    return [a.replace("{app}", app) if app else a for a in argv]


class Engine:
    def __init__(self, cfg=None):
        self.apps = installed_apps()
        self.cmds = {c["id"]: c for c in load_commands()}
        self.exact, self.slotted = {}, []  # phrase -> id ; (regex, id)
        for c in self.cmds.values():
            for ph in c["phrases"]:
                if "{app}" in ph:
                    pat = re.escape(norm(ph.replace("{app}", "appslot"))).replace("appslot", "(?P<app>.+)").replace("\\ ", " ")
                    self.slotted.append((re.compile(f"^{pat}$"), c["id"]))
                else:
                    self.exact[norm(ph)] = c["id"]

    def resolve_app(self, slot: str):
        """-> (real app name, similarity 0..1) or None. Fuzzy only when no exact name, and never across first letters."""
        if slot in self.apps:
            return self.apps[slot], 1.0
        if len(slot) < 3:
            return None
        scored = sorted(((SequenceMatcher(None, slot, k).ratio(), k) for k in self.apps if k[0] == slot[0] and abs(len(k) - len(slot)) <= 3), reverse=True)
        if not scored or scored[0][0] < 0.8:
            return None
        if len(scored) > 1 and scored[1][0] > scored[0][0] - 0.05 and self.apps[scored[1][1]] != self.apps[scored[0][1]]:
            return None  # two apps almost equally close: do not guess
        return self.apps[scored[0][1]], scored[0][0]

    def match(self, text: str, mode: str = "control"):
        if mode != "control":
            return None
        t = norm(text)
        if t in self.exact:
            return self._hit(self.exact[t], None, 0.97)
        for rx, cid in self.slotted:
            m = rx.match(t)
            if m and (a := self.resolve_app(m["app"])):
                return self._hit(cid, a[0], 0.97 if a[1] == 1.0 else round(0.95 * a[1], 3))
        return None

    def _hit(self, cid, app, conf):
        c = self.cmds[cid]
        return {"id": cid + (f":{app}" if app else ""), "confidence": conf, "run": fill(c["argv"], app), "say": c["say"]}

    async def route(self, text, mode):
        return self.match(text, mode)
