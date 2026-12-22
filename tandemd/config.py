"""Settings: defaults merged with ~/.config/tandem/config.json. Secrets are never stored here."""
import json, os
from pathlib import Path

PATH = Path(os.environ.get("TANDEM_CONFIG", "~/.config/tandem/config.json")).expanduser()
HOME = Path("~/.tandem").expanduser()  # runtime files: canvas, brain workspace, models

DEFAULTS = {
    "port": 7411,
    "user_name": "",  # how the assistant addresses the person
    "env_file": "",  # optional path to a .env file that holds API keys (names in each engine's docs)
    "stt": {"engine": "gemini_live", "language": "en"},
    "tts": {"engine": "macos_say", "enabled": True, "voice": "", "style": ""},
    "router": {"engine": "none", "threshold": 0.8, "jev_model": "typesafe/jev-1.14"},
    "brain": {"engine": "claude_code", "model": "sonnet", "effort": "medium", "escalate_cmd": ""},
    "hotkeys": {"dictate": "rightalt", "control": "rightcmd"},  # control also answers questions; add "ask" for a key that never touches the Mac
    "tap_ms": 300,
    "max_listen_s": 300,
    "lines": {},  # direct lines by voice: {"overwatch": ["hc", "send", "<terminal>"]}; the words after the name are added as the last argument
    "debug_stt": False,  # log every raw message of the speech service (it holds every word): only to find a fault
    "sounds": True,  # soft cues: listening starts, listening ends, still working
    "until": {},  # {"listen": epoch, "speak": epoch}: when a switch that is off turns on again
    "answer_by_voice": True,  # off = quiet mode: questions are still spoken, the answer comes from the card
    "sessions_may_speak": True,  # other sessions may use `tandem say` and `tandem ask`
    "hands_idle_s": 60,  # a session keeps the control of the Mac this long after its last action
    "answer_pause_s": 4,  # the quiet time that ends a spoken answer to a question
    "live_pause_s": 2.5,  # conversation: seconds of quiet before Tandem answers  # a press shorter than this toggles listening; a longer one is hold-to-talk
}


def _merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def load() -> dict:
    over = json.loads(PATH.read_text()) if PATH.exists() else {}
    cfg = _merge(DEFAULTS, over)
    if not isinstance(cfg.get("until"), dict):  # a client wrote [] once: `tandem listen off --for` then crashed
        cfg["until"] = {}
    return cfg


def save(cfg: dict) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(cfg, indent=2) + "\n")


def secret(name: str, cfg: dict) -> str:
    """Read an API key by NAME from the environment, then from cfg['env_file']. Never log the value."""
    if os.environ.get(name):
        return os.environ[name]
    f = Path(cfg.get("env_file") or "").expanduser()
    if cfg.get("env_file") and f.is_file():
        for line in f.read_text().splitlines():
            k, sep, v = line.partition("=")
            if sep and k.strip().removeprefix("export ").strip() == name:
                return v.strip().strip("'\"")
    raise KeyError(f"missing secret {name}: set it in the environment or in env_file")


_db = None


def log(kind, record):
    """Append one row to ~/.tandem/tandem.db (table log). Local only; it holds what the user said.
    Read it with: sqlite3 ~/.tandem/tandem.db "select ts, kind, data from log order by id desc limit 20"
    """
    global _db
    import datetime, sqlite3
    if _db is None or _db[0] != HOME:  # one open connection per home folder (tests use a temp folder)
        HOME.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(HOME / "tandem.db")
        con.execute("create table if not exists log (id integer primary key, ts text, kind text, type text, data text)")
        con.execute("delete from log where ts < ?", ((datetime.datetime.now() - datetime.timedelta(days=14)).isoformat(),))  # keep two weeks
        _db = (HOME, con)
    ts = datetime.datetime.now().isoformat(timespec="milliseconds")
    _db[1].execute("insert into log (ts, kind, type, data) values (?, ?, ?, ?)",
                   (ts, kind, str(record.get("type", "")), json.dumps(record, default=str)))
    _db[1].commit()
