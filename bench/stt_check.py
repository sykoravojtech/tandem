"""Feed spoken test sentences to each STT engine at real-time pace. Usage: uv run python bench/stt_check.py [engine ...]"""
import asyncio, re, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tandemd import config, plugins

SENTENCES = [
    "Open Slack and go to my direct messages",
    "What is the weather like in Paris today",
    "Schedule a meeting with a friend for Thursday at three in the afternoon",
]
CHUNK = 3200  # 100 ms of 16 kHz s16le


def audio(text):
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["say", "-o", f"{d}/a.aiff", text], check=True)
        return subprocess.run(["ffmpeg", "-loglevel", "error", "-i", f"{d}/a.aiff", "-ar", "16000", "-ac", "1", "-f", "s16le", "-"],
                              check=True, capture_output=True).stdout


norm = lambda s: re.sub(r"[^a-z0-9 ]", "", s.lower()).split()


async def run(name, sentence, pcm):
    cfg = config.load()
    cfg["stt"]["engine"] = name
    stt, first, t0 = plugins.load("stt", cfg), [], time.monotonic()
    await stt.start(lambda t: first or first.append(time.monotonic()))
    t0 = time.monotonic()
    for i in range(0, len(pcm), CHUNK):
        await stt.feed(pcm[i:i + CHUNK])
        await asyncio.sleep(0.1)
    t1 = time.monotonic()
    text = await stt.finish()
    return text, norm(text) == norm(sentence), (first[0] - t0 if first else None), time.monotonic() - t1


async def main():
    engines = sys.argv[1:] or ["gemini_live", "whisper_local"]
    for s in SENTENCES:
        pcm = audio(s)
        for e in engines:
            try:
                text, ok, tp, tf = await run(e, s, pcm)
                print(f"{e:14} match={ok!s:5} first_partial={'none' if tp is None else f'{tp:.2f}s'} final_after_last_chunk={tf:.2f}s | {text!r}")
            except Exception as ex:
                print(f"{e:14} ERROR {type(ex).__name__}: {str(ex)[:200]}")

asyncio.run(main())
