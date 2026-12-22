"""The Tandem daemon: a local HTTP API that the hotkey front end (Hammerspoon) drives.

POST /start {"mode": "dictate"|"ask"|"control"}   open the mic and the speech engine
POST /stop                                         close the mic, then act on the text
POST /cancel                                       stop listening, thinking and speaking
POST /text {"mode": ..., "text": ...}             test path: skip the mic and the speech engine
GET  /events?since=N                               long-poll; {"events": [{"id", "type", ...}]}
GET|POST /config    GET /settings    GET /canvas    POST /canvas/show|hide    GET /health

Event types: state {state: idle|listening|thinking|speaking}, partial {text}, final {text, mode},
insert {text} (dictation: the front end types it), status {text}, reply {text}, error {text},
question {text} (the brain needs a yes or no), canvas {show} (open or close the canvas panel).
"""
import time
import asyncio, json, os, re, traceback
from urllib.parse import quote
from pathlib import Path
from aiohttp import web
from . import config, plugins

STATIC = Path(__file__).parent / "static"
CANVAS = config.HOME / "canvas" / "index.html"
ROOT = config.HOME / "canvas" / "root"  # the folder of the shown page: its relative links, images and videos load from there
SHOWABLE = (".html", ".htm", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".mp4", ".mov", ".webm")
BOOT = str(time.time())  # names this run of the daemon
# Added to every canvas page: reload when the file changes, a close button, Esc, and the look of a floating card.
RELOAD = b"""<style>body{min-height:0!important}
html{padding-top:30px!important}  /* a strip for the window buttons and Back: they never cover the page */
#tandem-x{position:fixed;top:12px;right:12px;width:26px;height:26px;border-radius:50%;border:0;background:rgba(120,120,130,.18);
color:inherit;font:600 14px -apple-system,system-ui;cursor:pointer;z-index:99999}#tandem-x:hover{background:rgba(120,120,130,.35)}
#tandem-back{position:fixed;top:5px;left:76px;height:22px;padding:0 10px;border-radius:11px;border:0;background:rgba(120,120,130,.22);
color:inherit;font:600 12px -apple-system,system-ui;cursor:pointer;z-index:99999}#tandem-back:hover{background:rgba(120,120,130,.4)}</style>
<script>let m;setInterval(async()=>{const t=await(await fetch('/canvas/mtime')).text();if(m&&t!==m)location.reload();m=t},700);
addEventListener('keydown',e=>{if(e.key==='Escape')fetch('/canvas/hide',{method:'POST'})})
// Back: after a link opened another page in the panel. Next to the window buttons; also Cmd+[.
if(history.length>1){const k=document.createElement('button');k.id='tandem-back';k.textContent='\\u2039 Back';k.title='Back (Cmd+[)';k.onclick=()=>history.back();document.body.appendChild(k)}
addEventListener('keydown',e=>{if(e.metaKey&&e.key==='['){e.preventDefault();history.back()}})
// A link into the folder of the page opens in the panel; a local file outside it and a web link open in the browser.
addEventListener('click',e=>{const a=e.target.closest('a[href]');if(!a)return;const u=new URL(a.href),R=document.querySelector('base[data-tandem]');
if(a.getAttribute('href').startsWith('#'))return;  // an anchor on this page
e.preventDefault();if(R&&a.href.startsWith(R.href)){location.href=a.href;return}
const url=u.origin===location.origin&&u.pathname.startsWith('/canvas/f/')?'file://'+u.pathname.slice(9):a.href;
fetch('/open',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({url})})});
</script>"""
# Only on the card page itself: a page opened from a link gets no answer bar, so a key or click there never answers.
BAR = b"""<script>// The answer bar: buttons and a text box while a question is open. Keys 1 to 9 pick a button.
const bar=document.createElement('div');bar.id='tandem-bar';document.body.appendChild(bar);let shown='';
const give=(t,via)=>{if(t)fetch('/answer',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({text:t,via})})};
async function asking(){const q=await(await fetch('/asking')).json();const key=JSON.stringify(q);if(key===shown)return;const had=shown.length>2;shown=key;bar.innerHTML='';
if(!q.text){if(had)fetch('/canvas/hide',{method:'POST'});return}  // the question is gone: close the card
if(q.heard){const h=document.createElement('div');h.className='tb-heard';h.innerHTML='<small>Tandem heard</small><b></b><div class="tb-row2"><i><u></u></i><button>Cancel</button></div>';
h.querySelector('b').textContent='"'+q.heard+'"';h.querySelector('u').style.animationDuration=(q.confirm_s||3)+'s';
h.querySelector('button').onclick=()=>fetch('/heard/cancel',{method:'POST'});bar.appendChild(h)}
const row=document.createElement('div');row.className='tb-row';
q.options.forEach((o,i)=>{const b=document.createElement('button');b.textContent=o;b.title='Key '+(i+1);if(!i)b.className='tb-first';b.onclick=e=>give(o,e.detail?'click':'key');row.appendChild(b)});
const f=document.createElement('form');const inp=document.createElement('input');inp.placeholder='Or type an answer, then Enter';
f.onsubmit=e=>{e.preventDefault();give(inp.value.trim(),'typed')};f.appendChild(inp);bar.appendChild(row);bar.appendChild(f)}
asking();setInterval(asking,500);
addEventListener('keydown',e=>{if(e.target.tagName==='INPUT'||e.metaKey||e.ctrlKey||e.altKey||e.repeat)return;const b=bar.querySelectorAll('button')[+e.key-1];if(b)b.click()})</script>
<style>#tandem-bar{font:15px -apple-system,system-ui,sans-serif;padding:0 0 4px}#tandem-bar:empty{display:none}
#tandem-bar .tb-row{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 10px}
#tandem-bar button{font:600 15px -apple-system,system-ui;padding:8px 18px;border-radius:10px;border:1px solid #d0d2d9;background:#fff;color:#1a1c21;cursor:pointer}
#tandem-bar button.tb-first{background:#FF7A00;border-color:#FF7A00;color:#fff}#tandem-bar button:hover{filter:brightness(.95)}
#tandem-bar input{width:100%;box-sizing:border-box;font:15px -apple-system,system-ui;padding:9px 12px;border-radius:10px;border:1px solid #d0d2d9;background:#fff;color:#1a1c21;outline:none}
#tandem-bar input:focus{border-color:#FF7A00}
#tandem-bar .tb-heard{border:2px solid #FF7A00;border-radius:12px;padding:10px 14px;margin:14px 0 0;background:#fff;color:#1a1c21}
#tandem-bar .tb-heard small{display:block;font-size:12px;color:#888}#tandem-bar .tb-heard b{display:block;font-size:18px;margin:2px 0 8px}
#tandem-bar .tb-row2{display:flex;align-items:center;gap:12px}#tandem-bar .tb-row2 i{flex:1;height:6px;background:#eee;border-radius:3px;overflow:hidden}
#tandem-bar .tb-row2 u{display:block;height:100%;background:#FF7A00;animation:tbshrink linear forwards}@keyframes tbshrink{from{width:100%}to{width:0}}</style>"""


def with_base(html, tag):
    """Put the base tag first in the head: relative links of the page then resolve against its own folder."""
    m = re.search(rb"<head[^>]*>", html, re.I) or re.search(rb"<!doctype[^>]*>", html, re.I)
    return html[:m.end()] + tag + html[m.end():] if m else tag + html


CONFIRM_S = 3
RISKY = re.compile(r"\b(merge|deploy|delete|remove|send|pay|publish|push|drop|wipe|password|release)", re.I)


def risky(text, options):
    """A wrong answer here costs something: a spoken answer must show on the card first."""
    return bool(RISKY.search(" ".join([text, *(options or [])])))


class Tandem:
    def __init__(self):
        self.cfg = config.load()
        self.events, self.cond = [], asyncio.Condition()
        self.engines, self.session, self.job = {}, None, None
        self.gen = 0  # counts cancels
        self.notes = []  # what other sessions said to the person, and the answers: the brain reads them with the next command
        self.hands = {"name": None, "at": 0.0}  # which session controls the Mac now
        self.floor = asyncio.Lock()  # one session at a time speaks or asks; the next one waits its turn
        self.asking = None  # the open question: {text, options, from}; the card shows answer buttons for it
        self.early = None  # an answer clicked while the question was still spoken
        self.answer = None  # a future: another program asked the person a question and waits for the spoken answer
        self.heard = None  # a future: a spoken answer to a risky question waits CONFIRM_S on the card; Cancel ends it
        self.lock = asyncio.Lock()  # start, stop and cancel run one at a time: two quick key presses once opened two microphones
        self.live = None  # the mode of a running conversation: listen, answer after a pause, listen again

    def engine(self, kind):  # lazy, and kept warm until the config changes
        if kind not in self.engines:
            self.engines[kind] = plugins.load(kind, self.cfg)
        return self.engines[kind]

    def emit(self, type, **data):
        if type == "state":
            data["live"] = bool(self.live)
        self.events.append({"id": len(self.events) + 1, "type": type, **data})
        if type != "partial":  # partials are many and the final holds the same words
            config.log("events", self.events[-1])
        asyncio.ensure_future(self._wake())

    async def _wake(self):
        async with self.cond:
            self.cond.notify_all()

    async def start(self, mode, live=False):
        async with self.lock:
            await self._start(mode, live)

    async def _start(self, mode, live):
        if self.session and self.session[0] == mode:
            if live and not self.live:  # a double tap: the open session becomes a conversation
                self.live = mode
                self.emit("state", state="listening", mode=mode)
            return
        await self._cancel(quiet=True)  # a new command stops the old reply, and a new mode replaces the old one
        self.live = mode if live else None
        from . import audio  # imported here so /text works on a machine with no audio device
        loop = asyncio.get_running_loop()
        heard = {"text": "", "at": loop.time()}

        def on_partial(text):
            if text != heard["text"]:
                heard["text"], heard["at"] = text, loop.time()
            self.emit("partial", text=text)
        stt = plugins.load("stt", self.cfg)
        await stt.start(on_partial)
        def dead():
            self.emit("error", text="The microphone gives no sound. A closed lid turns the Mac microphone off: open it or connect a headset.")
            asyncio.create_task(self.cancel(quiet=True))

        mic = audio.Mic(stt.feed, dead) if self.cfg["stt"]["engine"] != "fake" else audio.Mic(stt.feed)
        await mic.start()
        self.session = session = (mode, stt, mic)
        self.emit("state", state="listening", mode=mode)

        async def watch():
            t0 = loop.time()
            while self.session is session:
                await asyncio.sleep(0.1)
                if self.session is not session:
                    return
                now = loop.time()
                # conversation: the person said something and is now quiet, so it is the turn of Tandem
                # An answer to a question gets more time. Words that do not end a sentence ("Um, and") get double: the person thinks.
                pause = self.cfg.get("answer_pause_s", 4) if mode == "answer" else self.cfg.get("live_pause_s", 2.5)
                if not heard["text"].rstrip().endswith((".", "?", "!")):
                    pause *= 2
                if self.live and heard["text"] and now - heard["at"] > pause:
                    return await self.stop()
                # a latched key that is never tapped again must not keep the microphone open
                if now - max(t0, heard["at"] if self.live else t0) > self.cfg.get("max_listen_s", 300):
                    self.live = None  # a conversation with nobody in it ends
                    return await self.stop()
        asyncio.create_task(watch())

    async def stop(self):
        async with self.lock:
            await self._stop()

    async def _stop(self):
        if not self.session:
            return
        (mode, stt, mic), self.session = self.session, None
        gen = self.gen
        await mic.stop()
        text = (await stt.finish()).strip()
        if gen != self.gen:  # a cancel came while the last words arrived: run nothing
            return
        self.emit("final", text=text, mode=mode)
        self.run(mode, text)

    def run(self, mode, text):
        self.job = asyncio.create_task(self._guard(mode, text))

    async def _guard(self, mode, text):
        try:
            await self.process(mode, text)
        except asyncio.CancelledError:
            return
        except Exception as e:
            traceback.print_exc()
            self.emit("error", text=str(e))
        if self.live and text:  # conversation: listen again after the reply
            self.job = None  # start() cancels the running job, and that job is this one
            try:
                return await self.start(self.live, live=True)
            except Exception as e:
                traceback.print_exc()
                self.live = None
                self.emit("error", text=str(e))
        self.live = None
        self.emit("state", state="idle")

    async def process(self, mode, text):
        if mode == "answer":  # the words go back to the program that asked, not to the brain
            self.live = None
            if self.answer and not self.answer.done():
                self.answer.set_result(text)
            return
        if not text:
            return
        if mode == "dictate":
            return self.emit("insert", text=text)
        self.emit("state", state="thinking", mode=mode)
        name, rest = self.line(text)
        if name:  # a direct line: the words go to that session as they are, with no model between
            p = await asyncio.create_subprocess_exec(*self.cfg["lines"][name], rest)
            hit, reply = None, f"Sent to {name}." if await p.wait() == 0 else f"I could not reach {name}."
            self.notes.append(f'The user said to {name} by voice: "{rest}"')
        else:
            hit = await self.engine("router").route(text, mode)
        if name:
            pass
        elif hit and hit.get("confidence", 0) >= self.cfg["router"]["threshold"]:
            self.emit("status", text=hit["id"].replace("_", " ").replace(":", " ").capitalize())  # "Open app System Settings"
            await (await asyncio.create_subprocess_exec(*hit["run"])).wait()
            reply = hit.get("say", "")
        else:
            if self.notes:  # the brain was not part of these voice exchanges, so it reads them now
                text = "[Earlier, outside this chat]\n" + "\n".join(self.notes[-10:]) + "\n[The user now says]\n" + text
                self.notes = []
            reply = await self.engine("brain").ask(text, mode, lambda e: self.emit(**e))
        if reply.startswith("CONFIRM:"):  # the brain asks before it sends, deletes or pays; the front end shows Yes and No
            reply = reply.removeprefix("CONFIRM:").strip()
            self.emit("question", text=reply, mode=mode)
        else:
            self.emit("reply", text=reply, mode=mode)
        if reply and self.cfg["tts"]["enabled"]:
            self.emit("state", state="speaking")
            await self.engine("tts").speak(reply)

    async def cancel(self, quiet=False):
        self.live = None
        self.gen += 1  # before the lock: a stop that waits for its last words sees it
        async with self.lock:
            await self._cancel(quiet)

    def line(self, text):
        """"Overwatch, pause the deploy" -> ("overwatch", "pause the deploy") when cfg lines has that name."""
        squeezed = lambda s: "".join(c for c in s.lower() if c.isalnum())  # speech to text also writes "Over watch,"
        words = text.split()
        for name in self.cfg.get("lines", {}):
            for n in (1, 2):
                if len(words) > n and squeezed("".join(words[:n])) == squeezed(name):
                    return name, " ".join(words[n:])
        return None, text

    def use_hands(self, name):
        """One session at a time controls the Mac. The hold ends after 60 s with no action. Returns the holder that blocks, or None."""
        now, h = time.time(), self.hands
        if now < h.get("blocked", 0):
            return "paused"  # the person uses the mouse: the caller waits and then looks again
        if h["name"] not in (None, name) and now - h["at"] < self.cfg.get("hands_idle_s", 60):
            return h["name"]
        self.hands = {"name": name, "at": now}
        self.emit("hands", holder=name)  # the front end watches the mouse for a few seconds
        return None

    async def took_over(self):
        """The person moved the mouse while a session acted on the Mac: pause all actions until the mouse is quiet for 3 s."""
        now, h = time.time(), self.hands
        if now - h["at"] > 10 and now > h.get("blocked", 0):
            return False
        if now > h.get("blocked", 0):
            self.emit("status", text="Paused: you are using the mouse")  # a status shows at once; a reply streams word by word
            if not (self.job and not self.job.done()) and not self.session:
                self.emit("state", state="idle")
        self.hands = {**h, "at": now, "blocked": now + 3}
        return True

    async def say(self, text, who="A session", keep=False):
        """Speak for another program (a Claude session). The pill shows the words."""
        if not self.cfg.get("sessions_may_speak", True):
            raise PermissionError("voice is off for sessions: use text")
        self.notes.append(f'{who} said to the user by voice: "{text}"')
        if who != "A session":
            text = f"{who} here. {text}"  # the person must know who speaks
        if not keep:
            await self.cancel(quiet=True)
        self.emit("reply", text=text, mode="say")
        if self.cfg["tts"]["enabled"]:
            self.emit("state", state="speaking")
            self.job = asyncio.current_task()  # so Esc stops the voice
            try:
                await self.engine("tts").speak(text)
            finally:
                self.job = None

    async def ask(self, text, who="A session", options=None):
        """Speak a question and return the answer: spoken, clicked or typed on the card (None after Esc)."""
        try:
            await self.cancel(quiet=True)  # also ends an older question
            self.early = None
            self.asking = {"text": text, "options": options or ["Yes", "No"], "from": who}
            await self.say(text, who, keep=True)
            if self.early is None and self.asking:
                if self.cfg.get("answer_by_voice", True):
                    await self.start("answer", live=True)
                else:  # quiet mode: no microphone, the card takes the answer
                    self.emit("state", state="idle")
                self.answer = asyncio.get_running_loop().create_future()
                if self.early is None:
                    await self.answer
            answer = self.early if self.early is not None else self.answer.result()
            while answer and self.early is None and risky(text, options):  # spoken: show what was heard, wait, then count
                self.heard = asyncio.get_running_loop().create_future()
                self.asking = {**self.asking, "heard": answer, "confirm_s": CONFIRM_S}
                self.emit("heard", text=answer)
                try:
                    why = await asyncio.wait_for(asyncio.shield(self.heard), CONFIRM_S)
                except asyncio.TimeoutError:
                    break  # no Cancel: the answer counts
                if why == "esc":
                    answer = None; break
                if self.early is not None:  # a button or typed answer during the wait wins at once
                    answer = self.early; break
                self.asking = {k: v for k, v in self.asking.items() if k not in ("heard", "confirm_s")}  # Cancel: listen again
                if self.cfg.get("answer_by_voice", True):
                    await self.start("answer", live=True)
                else:
                    self.emit("state", state="idle")
                self.answer = asyncio.get_running_loop().create_future()  # after start: a start cancels an open future
                await self.answer
                answer = self.early if self.early is not None else self.answer.result()
        finally:
            self.asking = self.early = self.heard = None
        self.notes.append(f'The user answered {who}: "{answer}"' if answer else f"The user gave {who} no answer.")
        return answer

    async def give(self, text, via="?"):
        """An answer from the card: a button or the text box."""
        if not self.asking:
            return False
        self.early = text
        if self.heard and not self.heard.done():
            self.heard.set_result("card")
        if self.answer and not self.answer.done():
            self.answer.set_result(text)
            await self.cancel()  # close the microphone
        elif "tts" in self.engines:
            self.engines["tts"].stop()  # still speaking the question: stop, the answer is here
            self.emit("state", state="idle")  # no other idle comes on this path: the bubble must stop too
        self.emit("answered", text=text, via=via)  # via: click, key or typed; it shows in the log  # after the idle: the bubble shows the answer, not the rest of the question
        return True

    async def _cancel(self, quiet=False):
        self.live = None
        if self.heard and not self.heard.done():
            self.heard.set_result("esc")
        if self.answer and not self.answer.done():
            self.answer.set_result(None)
        if self.session:
            (_, stt, mic), self.session = self.session, None
            await mic.stop()
            await stt.finish()
        if self.job and not self.job.done():
            self.job.cancel()
        if "tts" in self.engines:
            self.engines["tts"].stop()
        if not quiet:
            self.emit("state", state="idle")

    async def resume(self, now=None):
        due = [k for k, at in self.cfg.get("until", {}).items() if at <= (now or time.time())]
        if not due:
            return
        cfg = config.load()
        for k in due:
            del cfg["until"][k]
            if k == "speak":
                cfg["tts"]["enabled"] = True
            else:
                cfg["answer_by_voice"] = True
        await self.set_config(cfg)
        if self.cfg["tts"]["enabled"] and not self.session and not self.job:
            await self.say(" and ".join("speaking" if k == "speak" else "listening" for k in due).capitalize() + " is on again.", keep=True)
            self.emit("state", state="idle")

    async def set_config(self, cfg):
        config.save(cfg)
        old, self.cfg = self.cfg, config.load()
        # Keep the engines whose settings did not change: the brain itself flips a switch (`tandem speak off`), and closing it then killed its own reply.
        for kind in list(self.engines):
            if old.get(kind) != self.cfg.get(kind) or old.get("env_file") != self.cfg.get("env_file") or (kind == "brain" and old.get("user_name") != self.cfg.get("user_name")):
                if kind == "brain":
                    await self.engines[kind].close()
                del self.engines[kind]
        # Listen turned off while a question listens for its answer: close the microphone, the card still takes the answer.
        if old.get("answer_by_voice", True) and not self.cfg.get("answer_by_voice", True) and self.session and self.session[0] == "answer":
            async with self.lock:
                if self.session and self.session[0] == "answer":
                    (_, stt, mic), self.session, self.live = self.session, None, None
                    await mic.stop()
                    await stt.finish()
                    self.emit("state", state="idle")
        self.emit("config")


TYPEBOX = """<!doctype html><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:transparent;overflow:hidden}
form{box-sizing:border-box;height:100%;display:flex;align-items:center;gap:14px;padding:0 22px;background:#1c1c1e;border-radius:18px;border:1px solid #3a3a3e}
i{flex:none;width:12px;height:12px;border-radius:50%;background:#FF7A00;box-shadow:0 0 12px #FF7A00}
input{flex:1;border:0;outline:0;background:transparent;color:#f2f2f4;font:22px -apple-system,system-ui;caret-color:#FF7A00}
input::placeholder{color:#77777d}small{flex:none;color:#77777d;font:12px -apple-system,system-ui}</style>
<form><i></i><input autofocus placeholder="Type a command or a question"><small>Enter to send · Esc to close</small></form><script>
const hide=()=>fetch('/typebox/hide',{method:'POST'}),inp=document.querySelector('input');inp.focus();
document.querySelector('form').onsubmit=async e=>{e.preventDefault();const text=inp.value.trim();
if(text)await fetch('/text',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({mode:'control',text}),keepalive:true}).catch(()=>{});hide()};
addEventListener('keydown',e=>{if(e.key==='Escape')hide()})</script>"""


def app() -> web.Application:
    t, r = Tandem(), web.RouteTableDef()

    async def body(req):
        return await req.json() if req.can_read_body else {}

    @r.post("/start")
    async def _(req):
        b = await body(req)
        await t.start(b.get("mode", "ask"), live=bool(b.get("live"))); return web.json_response({"ok": True})

    @r.post("/stop")
    async def _(req):
        t.live = None  # a tap ends a conversation: what was said still runs, and Tandem does not listen again
        await t.stop(); return web.json_response({"ok": True})

    @r.post("/hands/use")
    async def _(req):
        holder = t.use_hands((await body(req)).get("name") or "unknown")
        return web.json_response({"ok": holder is None, "holder": holder or t.hands["name"]}, status={None: 200, "paused": 423}.get(holder, 409))

    @r.post("/hands/moved")
    async def _(req):
        return web.json_response({"stopped": await t.took_over()})

    @r.post("/hands/release")
    async def _(req):
        t.hands = {"name": None, "at": 0.0}; return web.json_response({"ok": True})

    @r.get("/hands")
    async def _(req):
        free = time.time() - t.hands["at"] >= t.cfg.get("hands_idle_s", 60)
        return web.json_response({"holder": None if free else t.hands["name"]})

    @r.post("/say")
    async def _(req):
        b = await body(req)
        if "?" in b.get("text", ""):  # a spoken question that nobody listens to: refuse it, the session must use ask
            return web.json_response({"ok": False, "reason": 'this text holds a question, and `tandem say` does not wait for an answer. Use: tandem ask "<the question>" --show <page.html>'}, status=403)
        try:
            async with t.floor:
                await t.say(b.get("text", ""), b.get("from") or "A session")
        except PermissionError as e:
            return web.json_response({"ok": False, "reason": str(e)}, status=403)
        except asyncio.CancelledError:
            pass
        t.emit("state", state="idle"); return web.json_response({"ok": True})

    @r.post("/ask")
    async def _(req):
        b = await body(req)

        async def gone():  # the asking program was stopped (the person answered it in its terminal): drop the question
            while not (req.transport is None or req.transport.is_closing()):
                await asyncio.sleep(0.5)
            await t.cancel()

        watch = asyncio.create_task(gone())
        ended = False
        try:
            async with t.floor:
                answer = await t.ask(b.get("text", ""), b.get("from") or "A session", b.get("options"))
            ended = True
        except PermissionError as e:
            ended = True
            return web.json_response({"ok": False, "reason": str(e)}, status=403)
        except asyncio.CancelledError:
            answer = None
        finally:
            watch.cancel()
            if not ended:  # the server can cancel this handler before gone() runs: the pill must still go to idle
                asyncio.get_running_loop().create_task(t.cancel())
        return web.json_response({"answer": answer})

    @r.get("/typebox")
    async def _(req):  # the bar for a typed command (menu bar, "Type a command")
        return web.Response(text=TYPEBOX, content_type="text/html", headers={"Cache-Control": "no-store"})

    @r.post("/typebox/hide")
    async def _(req):
        t.emit("typebox", show=False); return web.json_response({"ok": True})

    @r.post("/open")
    async def _(req):  # a link on the card opens in the default browser, not inside the card
        url = (await body(req)).get("url", "")
        local = url.startswith("file://") and url.lower().endswith(SHOWABLE)  # a page or a picture, never a program
        if not (url.startswith(("https://", "http://")) or local):
            return web.json_response({"ok": False}, status=400)
        await asyncio.create_subprocess_exec("open", url); return web.json_response({"ok": True})

    @r.get("/asking")
    async def _(req):
        return web.json_response(t.asking or {})

    @r.post("/heard/cancel")
    async def _(req):  # Cancel on the card: the spoken answer does not count, Tandem listens again
        ok = bool(t.heard and not t.heard.done())
        if ok:
            t.heard.set_result("cancel")
        return web.json_response({"ok": ok})

    @r.post("/answer")
    async def _(req):
        b = await body(req)
        return web.json_response({"ok": await t.give(b.get("text", "").strip(), b.get("via") or "?")})

    @r.post("/cancel")
    async def _(req):
        await t.cancel(); return web.json_response({"ok": True})

    @r.post("/text")
    async def _(req):
        b = await body(req)
        await t.cancel(quiet=True)
        t.emit("final", text=b["text"], mode=b.get("mode", "ask"))
        n = len(t.events)
        t.run(b.get("mode", "ask"), b["text"])
        if not b.get("wait"):
            return web.json_response({"ok": True})
        await asyncio.wait([t.job])  # a session waits for the result of its task
        said = [e for e in t.events[n:] if e["type"] in ("reply", "question", "error")]
        return web.json_response({"ok": True, "reply": said[-1].get("text", "") if said else "", "kind": said[-1]["type"] if said else "none"})

    @r.get("/events")
    async def _(req):
        since = int(req.query.get("since", 0))
        if req.query.get("boot") not in (None, BOOT):
            since = 0  # the caller counted events of an older daemon; all events of this one are new to it
        async with t.cond:
            if len(t.events) <= since:
                try:
                    await asyncio.wait_for(t.cond.wait(), 25)
                except asyncio.TimeoutError:
                    pass
        return web.json_response({"events": t.events[since:], "boot": BOOT})

    @r.get("/config")
    async def _(req):
        return web.json_response(t.cfg)

    @r.post("/config")
    async def _(req):
        await t.set_config(await req.json()); return web.json_response(t.cfg)

    @r.get("/settings")
    async def _(req):
        return web.FileResponse(STATIC / "settings.html", headers={"Cache-Control": "no-store"})  # a web view kept an old page

    @r.get("/canvas")
    async def _(req):
        html = CANVAS.read_bytes() if CANVAS.exists() else b"<p>Nothing to show yet.</p>"
        if ROOT.exists() and ROOT.read_text().strip():
            html = with_base(html, f'<base data-tandem href="/canvas/f{quote(ROOT.read_text().strip())}/">'.encode())
        return web.Response(body=html + RELOAD + BAR, content_type="text/html", headers={"Cache-Control": "no-store"})

    @r.get("/canvas/f/{path:.*}")
    async def _(req):  # a file next to the shown page; nothing outside its folder
        root = Path(ROOT.read_text().strip()).resolve() if ROOT.exists() and ROOT.read_text().strip() else None
        f = Path("/" + req.match_info["path"]).resolve()
        if not root or not f.is_relative_to(root) or not f.is_file():
            raise web.HTTPNotFound()
        if f.suffix.lower() in (".html", ".htm"):  # a page opened in the panel keeps the close button and the answer bar
            return web.Response(body=f.read_bytes() + RELOAD, content_type="text/html", headers={"Cache-Control": "no-store"})
        return web.FileResponse(f)  # serves ranges: a video can seek

    @r.post("/canvas/{what:show|hide}")
    async def _(req):
        size = (await body(req)).get("size")  # wide or full: a page that needs room (an animation, a video)
        t.emit("canvas", show=req.match_info["what"] == "show", size=size if size in ("wide", "full") else None)
        return web.json_response({"ok": True})

    @r.get("/canvas/mtime")
    async def _(req):
        return web.Response(text=str(CANVAS.stat().st_mtime_ns if CANVAS.exists() else 0))

    @r.get("/health")
    async def _(req):
        return web.json_response({"ok": True, "boot": BOOT, "listening": bool(t.session), "last_event": len(t.events)})

    async def timed(_app):  # "no listening until 5 pm": turn a switch on again when its time comes
        async def loop():
            while True:
                await asyncio.sleep(20)
                await t.resume()
        asyncio.create_task(loop())

    a = web.Application()
    a.add_routes(r)
    a.on_startup.append(timed)
    return a


def main():
    # a GUI launcher gives a bare PATH: add our helpers and Homebrew for the engines and the router commands
    os.environ["PATH"] = os.pathsep.join([str(Path(__file__).parents[1] / "bin"), str(Path.home() / ".local/bin"), "/opt/homebrew/bin", os.environ.get("PATH", "")])
    cfg = config.load()
    web.run_app(app(), host="127.0.0.1", port=cfg["port"], shutdown_timeout=1,  # an old daemon that lingered kept web view connections and they timed out
                 print=lambda *_: print(f"tandemd on http://127.0.0.1:{cfg['port']}", flush=True))


if __name__ == "__main__":
    main()
