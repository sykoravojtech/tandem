"""The daemon's plumbing, with fake engines: no mic, no network, no Claude."""
import asyncio, sys, types
from aiohttp.test_utils import TestClient, TestServer
from tandemd import config, server


def fake(kind, name, cls):
    mod = types.ModuleType(f"tandemd.{kind}.{name}")
    mod.Engine = cls
    sys.modules[mod.__name__] = mod


class Brain:
    def __init__(self, cfg): pass
    async def ask(self, text, mode, on_event):
        on_event({"type": "status", "text": "working"})
        return f"{mode}:{text}"
    async def close(self): pass


class Router:
    def __init__(self, cfg): pass
    async def route(self, text, mode):
        return {"id": "t", "confidence": 0.99, "run": ["true"], "say": "fast"} if text == "open slack" else None


async def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "PATH", tmp_path / "config.json")
    fake("brain", "fake", Brain); fake("router", "fake", Router)
    cfg = config.load()
    cfg["brain"]["engine"] = cfg["router"]["engine"] = "fake"
    cfg["tts"]["enabled"] = False
    config.save(cfg)
    c = TestClient(TestServer(server.app()))
    await c.start_server()
    return c


async def events(c, want):
    seen = []
    while not any(e["type"] == "state" and e.get("state") == "idle" for e in seen):
        seen = (await (await c.get(f"/events?since=0")).json())["events"]
    return [e for e in seen if e["type"] == want]


async def test_dictate_inserts_text_and_skips_the_brain(monkeypatch, tmp_path):
    c = await client(monkeypatch, tmp_path)
    await c.post("/text", json={"mode": "dictate", "text": "hello there"})
    assert (await events(c, "insert"))[0]["text"] == "hello there"
    assert not await events(c, "reply")
    await c.close()


async def test_ask_goes_to_the_brain(monkeypatch, tmp_path):
    c = await client(monkeypatch, tmp_path)
    await c.post("/text", json={"mode": "ask", "text": "what time is it"})
    assert (await events(c, "reply"))[0]["text"] == "ask:what time is it"
    await c.close()


async def test_router_hit_skips_the_brain(monkeypatch, tmp_path):
    c = await client(monkeypatch, tmp_path)
    await c.post("/text", json={"mode": "control", "text": "open slack"})
    assert (await events(c, "reply"))[0]["text"] == "fast"
    await c.close()


async def test_conversation_answers_after_a_pause_and_listens_again(monkeypatch, tmp_path):
    from tandemd import audio

    class Stt:
        def __init__(self, cfg): pass
        async def start(self, on_partial): on_partial("hello")
        async def feed(self, pcm): pass
        async def finish(self): return "hello"

    class Mic:
        def __init__(self, feed): pass
        async def start(self): pass
        async def stop(self): pass

    c = await client(monkeypatch, tmp_path)
    fake("stt", "fake", Stt); monkeypatch.setattr(audio, "Mic", Mic)
    cfg = config.load(); cfg["stt"]["engine"] = "fake"; cfg["live_pause_s"] = 0.05
    await c.post("/config", json=cfg)
    await c.post("/start", json={"mode": "ask", "live": True})
    for _ in range(100):  # wait for two turns
        seen = (await (await c.get("/events?since=0")).json())["events"]
        if len([e for e in seen if e["type"] == "reply"]) >= 2:
            break
        await asyncio.sleep(0.02)
    assert [e["text"] for e in seen if e["type"] == "reply"][:2] == ["ask:hello", "ask:hello"]
    assert all(e["live"] for e in seen if e["type"] == "state" and e["state"] == "listening")
    await c.post("/cancel")  # Esc ends the conversation
    n = len((await (await c.get("/events?since=0")).json())["events"])
    await asyncio.sleep(0.3)
    after = (await (await c.get("/events?since=0")).json())["events"]
    assert after[-1] == {**after[-1], "type": "state", "state": "idle", "live": False} and len(after) == n
    await c.close()


async def test_cancel_during_the_end_of_a_turn_runs_nothing(monkeypatch, tmp_path):
    from tandemd import audio

    class Stt:
        def __init__(self, cfg): pass
        async def start(self, on_partial): pass
        async def feed(self, pcm): pass
        async def finish(self):
            await asyncio.sleep(0.2); return "delete everything"

    class Mic:
        def __init__(self, feed): pass
        async def start(self): pass
        async def stop(self): pass

    c = await client(monkeypatch, tmp_path)
    fake("stt", "fake", Stt); monkeypatch.setattr(audio, "Mic", Mic)
    cfg = config.load(); cfg["stt"]["engine"] = "fake"
    await c.post("/config", json=cfg)
    await c.post("/start", json={"mode": "control"})
    stop = asyncio.create_task(c.post("/stop"))
    await asyncio.sleep(0.05)
    await c.post("/cancel")
    await stop
    await asyncio.sleep(0.1)
    seen = (await (await c.get("/events?since=0")).json())["events"]
    assert not [e for e in seen if e["type"] in ("final", "reply")]
    await c.close()


async def test_two_quick_starts_open_one_microphone(monkeypatch, tmp_path):
    from tandemd import audio
    opened = []

    class Stt:
        def __init__(self, cfg): pass
        async def start(self, on_partial): await asyncio.sleep(0.1)  # the connect takes time
        async def feed(self, pcm): pass
        async def finish(self): return ""

    class Mic:
        def __init__(self, feed): opened.append(self)
        async def start(self): pass
        async def stop(self): opened.remove(self)

    c = await client(monkeypatch, tmp_path)
    fake("stt", "fake", Stt); monkeypatch.setattr(audio, "Mic", Mic)
    cfg = config.load(); cfg["stt"]["engine"] = "fake"
    await c.post("/config", json=cfg)
    await asyncio.gather(c.post("/start", json={"mode": "control"}), c.post("/start", json={"mode": "control", "live": True}))
    assert len(opened) == 1
    await c.post("/cancel")
    assert not opened
    await c.close()


async def test_ask_returns_the_spoken_answer(monkeypatch, tmp_path):
    from tandemd import audio

    class Stt:
        def __init__(self, cfg): pass
        async def start(self, on_partial): on_partial("yes approve it")
        async def feed(self, pcm): pass
        async def finish(self): return "yes approve it"

    class Mic:
        def __init__(self, feed): pass
        async def start(self): pass
        async def stop(self): pass

    c = await client(monkeypatch, tmp_path)
    fake("stt", "fake", Stt); monkeypatch.setattr(audio, "Mic", Mic)
    cfg = config.load(); cfg["stt"]["engine"] = "fake"; cfg["live_pause_s"] = 0.05
    await c.post("/config", json=cfg)
    r = await (await c.post("/ask", json={"text": "do you approve?"})).json()
    assert r == {"answer": "yes approve it"}
    seen = (await (await c.get("/events?since=0")).json())["events"]
    assert not [e for e in seen if e["type"] == "reply" and e.get("mode") != "say"]  # the answer did not go to the brain
    await c.close()


async def test_hands_one_session_at_a_time_and_voice_switch(monkeypatch, tmp_path):
    c = await client(monkeypatch, tmp_path)
    assert (await c.post("/hands/use", json={"name": "a"})).status == 200
    assert (await c.post("/hands/use", json={"name": "a"})).status == 200  # the holder goes on
    r = await c.post("/hands/use", json={"name": "b"})
    assert r.status == 409 and (await r.json())["holder"] == "a"
    await c.post("/hands/release")
    assert (await c.post("/hands/use", json={"name": "b"})).status == 200
    cfg = config.load(); cfg["sessions_may_speak"] = False
    await c.post("/config", json=cfg)
    assert (await c.post("/say", json={"text": "hi"})).status == 403
    assert (await c.post("/ask", json={"text": "hi?"})).status == 403
    await c.close()


async def test_the_brain_reads_what_a_session_said(monkeypatch, tmp_path):
    c = await client(monkeypatch, tmp_path)
    await c.post("/say", json={"text": "I named it Answer delay", "from": "Overwatch"})
    await c.post("/text", json={"mode": "ask", "text": "I do not like that name"})
    reply = (await events(c, "reply"))[-1]["text"]
    assert "Overwatch said to the user by voice" in reply and "I named it Answer delay" in reply and reply.endswith("I do not like that name")
    await c.close()


async def test_direct_line_sends_the_words_unchanged(monkeypatch, tmp_path):
    c = await client(monkeypatch, tmp_path)
    out = tmp_path / "got.txt"
    cfg = config.load(); cfg["lines"] = {"overwatch": ["sh", "-c", f'printf %s "$0" > {out}']}
    await c.post("/config", json=cfg)
    await c.post("/text", json={"mode": "control", "text": "Over watch, pause the deploy work."})
    assert (await events(c, "reply"))[-1]["text"] == "Sent to overwatch."
    assert out.read_text() == "pause the deploy work."
    await c.post("/say", json={"text": "Done.", "from": "Overwatch"})
    assert (await events(c, "reply"))[-1]["text"] == "Overwatch here. Done."
    await c.close()


async def test_a_click_on_the_card_answers_in_quiet_mode(monkeypatch, tmp_path):
    c = await client(monkeypatch, tmp_path)
    cfg = config.load(); cfg["answer_by_voice"] = False  # no microphone is opened: the fake has none
    await c.post("/config", json=cfg)
    ask = asyncio.create_task(c.post("/ask", json={"text": "merge it?", "options": ["Yes", "No", "Wait"]}))
    for _ in range(50):
        await asyncio.sleep(0.02)
        q = await (await c.get("/asking")).json()
        if q: break
    assert q["options"] == ["Yes", "No", "Wait"]
    assert (await (await c.post("/answer", json={"text": "Wait"})).json())["ok"]
    assert (await (await ask).json()) == {"answer": "Wait"}
    assert await (await c.get("/asking")).json() == {}
    assert not (await (await c.post("/answer", json={"text": "late"})).json())["ok"]
    await c.close()


async def test_a_stopped_asker_drops_the_question(monkeypatch, tmp_path):
    c = await client(monkeypatch, tmp_path)
    cfg = config.load(); cfg["answer_by_voice"] = False
    await c.post("/config", json=cfg)
    ask = asyncio.create_task(c.post("/ask", json={"text": "merge it?"}))
    for _ in range(50):
        await asyncio.sleep(0.02)
        if await (await c.get("/asking")).json(): break
    ask.cancel()  # the program that asked goes away
    for _ in range(100):
        await asyncio.sleep(0.02)
        if not await (await c.get("/asking")).json(): break
    assert await (await c.get("/asking")).json() == {}
    await c.close()


async def test_a_timed_switch_turns_on_again(monkeypatch, tmp_path):
    import time
    c = await client(monkeypatch, tmp_path)
    cfg = config.load(); cfg["answer_by_voice"] = False; cfg["until"] = {"listen": time.time() + 3600}
    await c.post("/config", json=cfg)
    from tandemd import server
    tandem = next(o for o in __import__("gc").get_objects() if isinstance(o, server.Tandem) and o.cfg.get("until"))
    await tandem.resume(); assert tandem.cfg["answer_by_voice"] is False  # not yet
    await tandem.resume(now=time.time() + 7200)
    assert tandem.cfg["answer_by_voice"] is True and tandem.cfg["until"] == {}
    await c.close()


async def test_the_persons_mouse_stops_the_hands(monkeypatch, tmp_path):
    c = await client(monkeypatch, tmp_path)
    assert not (await (await c.post("/hands/moved")).json())["stopped"]  # nobody acts: a mouse move means nothing
    await c.post("/hands/use", json={"name": "a"})
    assert (await (await c.post("/hands/moved")).json())["stopped"]
    assert (await c.post("/hands/use", json={"name": "a"})).status == 423  # paused, not refused
    for o in __import__("gc").get_objects():
        if isinstance(o, __import__("tandemd.server").server.Tandem) and o.hands.get("blocked"):
            o.hands["blocked"] = 0  # the mouse is quiet again
    assert (await c.post("/hands/use", json={"name": "a"})).status == 200
    await c.close()


async def test_two_sessions_ask_one_after_the_other(monkeypatch, tmp_path):
    c = await client(monkeypatch, tmp_path)
    cfg = config.load(); cfg["answer_by_voice"] = False
    await c.post("/config", json=cfg)
    a = asyncio.create_task(c.post("/ask", json={"text": "first?", "from": "A"}))
    await asyncio.sleep(0.1)
    b = asyncio.create_task(c.post("/ask", json={"text": "second?", "from": "B"}))
    await asyncio.sleep(0.2)
    assert (await (await c.get("/asking")).json())["text"] == "first?"  # the second one waits; it does not replace the first
    await c.post("/answer", json={"text": "one"})
    assert (await (await a).json()) == {"answer": "one"}
    for _ in range(50):
        await asyncio.sleep(0.02)
        if (await (await c.get("/asking")).json()).get("text") == "second?": break
    await c.post("/answer", json={"text": "two"})
    assert (await (await b).json()) == {"answer": "two"}
    await c.close()


async def test_say_refuses_a_question(monkeypatch, tmp_path):
    c = await client(monkeypatch, tmp_path)
    r = await c.post("/say", json={"text": "All done. May I close the tabs?"})
    assert r.status == 403 and "tandem ask" in (await r.json())["reason"]
    await c.close()


async def test_do_waits_and_returns_the_reply(monkeypatch, tmp_path):
    c = await client(monkeypatch, tmp_path)
    r = await (await c.post("/text", json={"mode": "control", "text": "close the settings", "wait": True})).json()
    assert r["kind"] == "reply" and r["reply"]
    await c.close()


async def test_answer_bar_only_on_the_card_page(monkeypatch, tmp_path):
    """A page opened from a link in the panel has no answer bar: a key or click there never answers the question."""
    c = await client(monkeypatch, tmp_path)
    (tmp_path / "sample.html").write_text("<p>sample</p>")
    monkeypatch.setattr(server, "ROOT", tmp_path / "root")
    monkeypatch.setattr(server, "CANVAS", tmp_path / "index.html")
    (tmp_path / "root").write_text(str(tmp_path))
    (tmp_path / "index.html").write_text("<head></head><p>card</p>")
    card = await (await c.get("/canvas")).text()
    sub = await (await c.get(f"/canvas/f{tmp_path}/sample.html")).text()
    assert "tandem-bar" in card and "<base data-tandem" in card
    assert "tandem-bar" not in sub and "tandem-back" in sub
    assert (await c.get("/canvas/f/etc/hosts")).status == 404
    await c.close()


async def test_listen_off_closes_the_microphone_of_an_open_question(monkeypatch, tmp_path):
    from tandemd import audio
    stopped = []

    class Stt:
        def __init__(self, cfg): pass
        async def start(self, on_partial): pass
        async def feed(self, pcm): pass
        async def finish(self): return ""

    class Mic:
        def __init__(self, feed): pass
        async def start(self): pass
        async def stop(self): stopped.append(1)

    c = await client(monkeypatch, tmp_path)
    fake("stt", "fake", Stt); monkeypatch.setattr(audio, "Mic", Mic)
    cfg = config.load(); cfg["stt"]["engine"] = "fake"; cfg["answer_pause_s"] = 60
    await c.post("/config", json=cfg)
    a = asyncio.create_task(c.post("/ask", json={"text": "ready?"}))
    for _ in range(50):
        await asyncio.sleep(0.02)
        if (await (await c.get("/health")).json())["listening"]: break
    cfg["answer_by_voice"] = False
    await c.post("/config", json=cfg)
    assert stopped and not (await (await c.get("/health")).json())["listening"]  # the microphone is closed
    assert (await (await c.get("/asking")).json())["text"] == "ready?"  # the question stays: the card takes the answer
    await c.post("/answer", json={"text": "Yes"})
    assert (await (await a).json()) == {"answer": "Yes"}
    await c.close()


def test_until_that_is_not_a_dict_reads_as_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "PATH", tmp_path / "config.json")
    (tmp_path / "config.json").write_text('{"until": []}')
    assert config.load()["until"] == {}


async def test_a_spoken_answer_to_a_risky_question_waits_and_cancel_listens_again(monkeypatch, tmp_path):
    from tandemd import audio
    said = iter(["yes merge it", "no wait"])

    class Stt:
        def __init__(self, cfg): pass
        async def start(self, on_partial): self.t = next(said); on_partial(self.t)
        async def feed(self, pcm): pass
        async def finish(self): return self.t

    class Mic:
        def __init__(self, feed): pass
        async def start(self): pass
        async def stop(self): pass

    monkeypatch.setattr(server, "CONFIRM_S", 0.5)
    c = await client(monkeypatch, tmp_path)
    fake("stt", "fake", Stt); monkeypatch.setattr(audio, "Mic", Mic)
    cfg = config.load(); cfg["stt"]["engine"] = "fake"; cfg["live_pause_s"] = cfg["answer_pause_s"] = 0.05
    await c.post("/config", json=cfg)
    a = asyncio.create_task(c.post("/ask", json={"text": "Merge pull request 12?"}))
    for _ in range(100):
        await asyncio.sleep(0.02)
        if (await (await c.get("/asking")).json()).get("heard"): break
    assert (await (await c.get("/asking")).json())["heard"] == "yes merge it"  # shown on the card, not counted yet
    assert (await (await c.post("/heard/cancel")).json())["ok"]
    assert (await (await a).json()) == {"answer": "no wait"}  # Tandem listened again; the second answer counted after the wait
    assert server.risky("Ready to go?", ["Merge", "Wait"]) and not server.risky("Which format do you like?", None)
    await c.close()
