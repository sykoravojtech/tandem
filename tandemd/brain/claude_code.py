"""Brain engine: one warm `claude` process per mode, many turns over stream-json."""
import asyncio, json, os, re, shlex
from pathlib import Path

from tandemd import config

ROOT = Path(__file__).resolve().parents[2]
WORK = config.HOME / "workspace"
CANVAS = config.HOME / "canvas"
PEEK = {"see": "Looking at", "click": "Clicking", "type": "Typing", "press": "Pressing a key", "scroll": "Scrolling"}


def status_for(name, inp):
    """A short human phrase for one tool call."""
    if name == "Bash":
        words = shlex.split(inp.get("command", ""), posix=True) if inp.get("command") else []
        if words[:1] == ["peekaboo"] and len(words) > 1:
            what = PEEK.get(words[1], "Working on the Mac")
            app = words[words.index("--app") + 1] if "--app" in words[:-1] else ""
            return f"{what} {app}".strip() if words[1] == "see" else what
        return "Opening" if words[:1] == ["open"] else "Running a command"
    return {"WebSearch": "Searching the web", "WebFetch": "Reading a page", "Write": "Drawing the canvas"}.get(name, f"Using {name}")


def parse_line(line):
    """One stream-json line -> (status texts, final text or None)."""
    try:
        msg = json.loads(line)
    except ValueError:
        return [], None
    if msg.get("type") in ("assistant", "user", "result"):  # log what the brain ran and what came back (not the stream deltas)
        config.log("brain", msg)
    if msg.get("type") == "assistant":
        blocks = msg.get("message", {}).get("content", [])
        return [status_for(b["name"], b.get("input", {})) for b in blocks if b.get("type") == "tool_use"], None
    if msg.get("type") == "result":
        return [], msg.get("result") or ""
    return [], None


def system_prompt(mode, cfg):
    text = (ROOT / "prompts" / f"{mode}.md").read_text()
    esc = cfg["brain"].get("escalate_cmd", "")
    text = re.sub(r"\[\[escalate(.*?)\]\]", (lambda m: m.group(1).replace("{cmd}", esc)) if esc else "", text, flags=re.S)
    name = cfg.get("user_name", "")
    who = f"The user's name is {name}. Use the name now and then, for example in a greeting. " if name else ""
    return (who + text).replace("{port}", str(cfg["port"])).replace("{canvas}", str(CANVAS))


class Proc:
    def __init__(self, p):
        self.p, self.lock = p, asyncio.Lock()


class Engine:
    def __init__(self, cfg):
        self.cfg, self.procs = cfg, {}

    def argv(self, mode):
        b = self.cfg["brain"]
        canvas = f"/{CANVAS}/**"  # a leading // makes the path absolute; an Edit rule also covers Write
        tools = ["WebSearch", "WebFetch", "Write", "Read", "Bash"]
        # ask mode may only show the canvas panel; control mode may run peekaboo and open anything
        allowed = ["WebSearch", "WebFetch", f"Edit({canvas})", f"Read({canvas})", "Bash(tandem-canvas *)", "Bash(tandem listen *)", "Bash(tandem speak *)"]
        if mode == "control":
            allowed += ["Bash(tandem-see *)", "Bash(tandem-click *)", "Bash(peekaboo *)", "Bash(open *)", "Bash(tandem-brightness *)", "Bash(tandem-tab *)"]
            # read-only facts about the Mac: "what is my battery level" needs no screen reading
            allowed += ["Bash(pmset -g *)", "Bash(sw_vers *)", "Bash(sw_vers)", "Bash(uptime)", "Bash(date *)", "Bash(date)", "Bash(df -h *)", "Bash(df -h)",
                        "Bash(system_profiler *)", "Bash(networksetup -get*)", "Bash(ipconfig getifaddr *)"]
            if b.get("escalate_cmd"):
                allowed.append(f"Bash({shlex.split(b['escalate_cmd'])[0]} *)")
        return ["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                "--model", b["model"], "--effort", b["effort"],
                "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands",  # no user hooks, CLAUDE.md, MCP
                "--system-prompt", system_prompt(mode, self.cfg),
                "--tools", ",".join(tools), "--allowedTools", *allowed,
                "--permission-mode", "dontAsk", "--no-session-persistence"]

    async def start(self, mode):
        WORK.mkdir(parents=True, exist_ok=True)
        CANVAS.mkdir(parents=True, exist_ok=True)
        # a GUI launcher gives a bare PATH: add our helpers, the claude CLI and Homebrew
        path = os.pathsep.join([str(ROOT / "bin"), str(Path.home() / ".local/bin"), "/opt/homebrew/bin", os.environ.get("PATH", "")])
        p = await asyncio.create_subprocess_exec(*self.argv(mode), cwd=WORK, limit=2**24, env={**os.environ, "PATH": path, "TANDEM_HANDS": "tandem"},
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        return Proc(p)

    async def stop(self, mode):
        pr = self.procs.pop(mode, None)
        if pr and pr.p.returncode is None:
            pr.p.kill()
            await pr.p.wait()

    async def ask(self, text, mode, on_event):
        if mode not in ("ask", "control"):
            raise ValueError(f"unknown mode {mode}")
        pr = self.procs.get(mode)
        if not pr or pr.p.returncode is not None:
            pr = self.procs[mode] = await self.start(mode)
        async with pr.lock:
            try:
                msg = {"type": "user", "message": {"role": "user", "content": text}}
                pr.p.stdin.write((json.dumps(msg) + "\n").encode())
                await pr.p.stdin.drain()
                while True:
                    line = await pr.p.stdout.readline()
                    if not line:
                        raise RuntimeError("claude exited")
                    notes, final = parse_line(line)
                    for n in notes:
                        on_event({"type": "status", "text": n})
                    if final is not None:
                        return final
            except BaseException:  # cancelled or broken: the next call starts clean
                await asyncio.shield(self.stop(mode))
                raise

    async def close(self):
        for mode in list(self.procs):
            await self.stop(mode)
