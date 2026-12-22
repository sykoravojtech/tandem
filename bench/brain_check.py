"""Real calls against claude. Run: uv run python bench/brain_check.py"""
import asyncio, pathlib, subprocess, sys, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from tandemd import config
from tandemd.brain.claude_code import Engine


async def timed(e, text, mode):
    t = time.time()
    r = await e.ask(text, mode, lambda ev: print("   event:", ev["text"]))
    dt = time.time() - t
    print(f"[{mode}] {text!r} -> {r!r} ({dt:.1f}s)")
    return r, dt


def has(r, digits, words):  # the voice prompt makes the model spell numbers out
    return digits in r or all(w in r.lower() for w in words)


async def main():
    e, ok = Engine(config.load()), []
    q = "What is 17 times 3? Answer in one sentence."
    r, cold = await timed(e, q, "ask")
    ok.append(has(r, "51", ["fifty", "one"]))
    r, warm = await timed(e, q, "ask")
    ok.append(has(r, "51", ["fifty", "one"]))
    print(f"cold {cold:.1f}s, warm {warm:.1f}s")
    r, _ = await timed(e, "And times 2?", "ask")
    ok.append(has(r, "102", ["hundred", "two"]))
    await timed(e, "Open the Calculator app.", "control")
    ok.append(subprocess.run(["pgrep", "-x", "Calculator"], stdout=subprocess.DEVNULL).returncode == 0)
    subprocess.run(["osascript", "-e", 'quit app "Calculator"'])
    await e.close()
    print("checks (a, a2, b, c):", ok)
    sys.exit(0 if all(ok) else 1)


asyncio.run(main())
