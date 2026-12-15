"""Summarize two read-only experiments. The serial replay is never added to game time."""
import json
import math
from pathlib import Path
from statistics import mean
import sys

ORIGINAL = "8704c497fd9d7c8f1a42e04b0b20b46c0f8295e82b4f9e75bd7a4fdff692ef01"
# Full, pre-specified baseline in prefix_delta/PILOT.md (the prose seconds are rounded).
BASELINE = 144.60778344839838


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def replay(records):
    check([r["reader"] for r in records] == ["original", "delta", "delta", "original"], "order")
    check(len({r["python"] for r in records}) == 1, "interpreter")
    groups = {"original": [], "delta": []}
    for r in records:
        check(r["archive"] == ORIGINAL and
              [r[k] for k in ("decisions", "joins", "traces", "tails", "workers")] == [8, 8, 8, 2, 2],
              "replay scope")
        a, b = (r["gateSeconds"][k] for k in "ab")
        check(len(a) == len(b) == 5, "replay periods")
        row = dict(gates=sum(a[:-1]) + sum(b[:-1]), tail=a[-1] + b[-1],
                   receipts=sum(r["receiptSeconds"][k] for k in "ab"), joins=r["joinSeconds"])
        check(all(t >= 0 for t in row.values()) and math.isclose(sum(row.values()), r["sumSeconds"]),
              "replay time")
        groups[r["reader"]].append(dict(row, total=r["sumSeconds"]))
    times = {name: {k: mean(r[k] for r in rows) for k in rows[0]} for name, rows in groups.items()}
    return dict(seconds=times, fractionSaved=1 - times["delta"]["total"] / times["original"]["total"])


def summarize(r, clock):
    cap = r["cap"]
    w, e = r["rates"]["work"], r["rates"]["elapsed"]
    check(r["status"] == "TIMING_AND_BOUNDARIES_MATCH" and r["schema"] == "endurance/1" and
          r["sourceStatus"] == "PASS_PRIVATE_ENDURANCE" and r["deltaReceipts"] == 2 * cap and
          w["games"] == 2 * cap and w["privateUpdates"] == cap and r["head"]["step"] == 219 + cap,
          "incomplete experiment")
    check(w["seconds"] == clock["wall"]["workSeconds"] and e["seconds"] == clock["wall"]["elapsedSeconds"]
          and math.isclose(w["gamesPerHour"], 7200 * cap / w["seconds"]), "clock binding")
    rows = r["work"]["both"]
    check(rows["prefixRows"] == rows["deltaRows"] + rows["repeatedRows"], "repeated rows")
    # Split into non-overlapping five-pair windows, including the full map setup in each.
    sections = []
    for i in range(0, cap, 5):
        part = r["pairs"][i:i+5]
        spans = {k: sum(p["stages_s"][k] for p in part) for k in part[0]["stages_s"]}
        duration = sum(spans.values())
        frames = sum(p["rates"]["frames"] for p in part)
        sections.append(dict(first=i+1, last=i+len(part), frames=frames, seconds=duration,
                             framesPerSecond=frames/duration, stages=spans))
    check(math.isclose(sum(g["seconds"] for g in sections), r["cycles"]["seconds"], abs_tol=1e-5),
          "phase accounting")
    return dict(source=r["sha256"], clock=clock["wall"], rates=r["rates"], sections=sections,
                baselinePerHour=BASELINE, minimumPerHour=BASELINE * 1.1,
                clearsRateScreen=w["gamesPerHour"] >= 1.1 * BASELINE,
                relativeChange=w["gamesPerHour"] / BASELINE - 1,
                peakCombinedMiB=r["sampledCombinedPeak"] / 2**20, early=r["cycles"]["early"],
                fractionOfRowsSkipped=rows["repeatedRows"] / rows["prefixRows"], rows=rows,
                projectedHoursAtObservedRate={str(n): n / w["gamesPerHour"] for n in (1000, 10000)})


if __name__ == "__main__":
    base = Path(sys.argv[1])
    checks = replay([json.loads(s) for s in (base / "gate-abba.jsonl").read_text().splitlines()])
    result = summarize(json.loads((base / "audit.json").read_bytes()),
                       json.loads((base / "clock.json").read_bytes()))
    print(json.dumps(dict(replay=checks, live=result), sort_keys=True, indent=2, allow_nan=False))
