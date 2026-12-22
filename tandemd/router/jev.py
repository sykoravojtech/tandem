"""Router that asks Jev (TypeSafe decision model) through OpenRouter: POST /api/v1/decisions (docs checked 2026-12-18).
One request, two `choice` questions: which command, and which app (Jev cannot extract free text).
Confidence = the lowest probability of the answers that the command needs. Any error or doubt returns None.
STATUS: tested with a direct Jev endpoint (JEV_URL): 80 cases, 0 false positives, p50 155 ms. The OpenRouter path is NOT RUN."""
import aiohttp
from tandemd import config
from tandemd.router.local_match import fill, installed_apps, load_commands

URL = "https://openrouter.ai/api/v1/decisions"
KEY = "OPENROUTER_API_KEY"  # shortcut: no direct TypeSafe or Cloudflare path, add one when someone has that key


class Engine:
    def __init__(self, cfg):
        try:  # a direct key and address (JEV_API_KEY, JEV_URL in the keys file) win over OpenRouter
            self.key, self.url = config.secret("JEV_API_KEY", cfg), config.secret("JEV_URL", cfg)
        except KeyError:
            self.key, self.url = config.secret(KEY, cfg), URL  # KeyError when missing
        from tandemd.router import local_match
        self.cfg, self.local = cfg, local_match.Engine(cfg)
        self.model = cfg["router"].get("jev_model", "typesafe/jev-1.14")
        self.cmds = {c["id"]: c for c in load_commands()}
        apps = sorted(set(installed_apps().values()))
        self.questions = {
            "command": {
                "type": "choice",
                "instructions": "A user spoke this to a voice assistant. Is it exactly one of these simple commands? Choose other if it is a question, has several steps, sends, deletes or buys something, or is anything else.",
                "criteria": {**{i: "e.g. " + "; ".join(p.replace("{app}", "<app>") for p in c["phrases"][:4]) for i, c in self.cmds.items()}, "other": "anything that is not exactly one of the commands above"},
            },
            "app": {
                "type": "choice",
                "instructions": "Which installed app does the user name? Choose none if no installed app is named.",
                "criteria": {**{a: f"the app {a}" for a in apps}, "none": "no installed app is named"},
            },
        }
        self.http = None

    async def route(self, text, mode):
        if mode != "control" or not text.strip():
            return None
        hit = await self.local.route(text, mode)  # exact known phrases need no network call (0 ms, and Jev missed "open system settings")
        if hit and hit["confidence"] >= self.cfg["router"]["threshold"]:
            return hit
        self.http = self.http or aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=3))
        try:
            async with self.http.post(self.url, headers={"Authorization": f"Bearer {self.key}"}, json={"model": self.model, "state": text, "questions": self.questions}) as r:
                a = (await r.json())["answers"]
            cmd, app = a["command"], a["app"]
            cid = cmd["choice"]
            if cid == "other" or cid not in self.cmds:
                return None
            conf = cmd["probabilities"][cid]
            name = None
            if "{app}" in " ".join(self.cmds[cid]["argv"]):
                if app["choice"] == "none":
                    return None
                name, conf = app["choice"], min(conf, app["probabilities"][app["choice"]])
        except Exception:
            return None  # fail safe: the brain handles it
        c = self.cmds[cid]
        return {"id": cid + (f":{name}" if name else ""), "confidence": round(conf, 3), "run": fill(c["argv"], name), "say": c["say"]}

    async def close(self):
        if self.http:
            await self.http.close()
