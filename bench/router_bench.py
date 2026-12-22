"""Compare router engines on bench/router_cases.json. Decision only: no command is ever run.
Usage: TANDEM_CONFIG=<cfg with env_file> uv run python bench/router_bench.py"""
import asyncio, json, statistics, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tandemd import config, plugins

CASES = json.loads((Path(__file__).with_name("router_cases.json")).read_text())
ENGINES = [("local_match", None), ("jev", "OPENROUTER_API_KEY")]


async def run(eng):
    rows = []
    for c in CASES:
        t = time.perf_counter()
        hit = await eng.route(c["text"], "control")
        rows.append((c, hit, (time.perf_counter() - t) * 1000))
    return rows


def pct(xs, p):
    return sorted(xs)[min(len(xs) - 1, int(len(xs) * p))]


def score(rows, th):
    """a routed answer counts only when confidence >= th; returns (right, false_pos, miss, wrong_cmd)"""
    r = fp = miss = wrong = 0
    for c, hit, _ in rows:
        got = hit["id"] if hit and hit["confidence"] >= th else None
        if got == c["expect"]:
            r += 1
        elif got is None:
            miss += 1  # a known command sent to Claude
        elif c["expect"] is None:
            fp += 1
        else:
            fp += 1
            wrong += 1  # ran a different action than asked: also a false positive
    return r, fp, miss, wrong


async def main():
    cfg = config.load()
    th = cfg["router"]["threshold"]
    known = sum(1 for c in CASES if c["expect"]); n = len(CASES)
    print(f"{n} cases ({known} known, {n - known} must go to Claude), threshold {th}")
    for name, key in ENGINES:
        cfg["router"]["engine"] = name
        try:
            eng = plugins.load("router", cfg)
        except KeyError:
            print(f"{name}: SKIPPED: no key {key}")
            continue
        rows = await run(eng)
        lat = [x[2] for x in rows]
        r, fp, miss, wrong = score(rows, th)
        print(f"{name}: accuracy {r/n:.1%} | false positives {fp} ({fp/(n-known):.1%} of must-not-route; {wrong} wrong action) | miss {miss/known:.1%} of known | p50 {statistics.median(lat):.2f} ms | p95 {pct(lat, .95):.2f} ms")
        for c, hit, _ in rows:
            got = hit["id"] if hit and hit["confidence"] >= th else None
            if got and got != c["expect"]:
                print(f"  FALSE POSITIVE: {c['text']!r} -> {got} ({hit['confidence']}), wanted {c['expect']}")
        if name == "local_match":
            ok = [t for t in (x / 100 for x in range(50, 100)) if score(rows, t)[1] == 0]
            if ok:
                t0 = min(ok)  # lowest zero-FP threshold; its hit rate, then a margin
                best = max(score(rows, t)[0] for t in ok)
                print(f"  zero false positives from threshold {t0:.2f} up (accuracy {best/n:.1%} there); recommended {min(0.99, max(0.8, t0 + 0.05)):.2f} (lowest zero-FP point plus 0.05, floor 0.8 because the case set is small)")
            else:
                print("  no threshold gives zero false positives on these cases")
        if hasattr(eng, "close"):
            await eng.close()


asyncio.run(main())
