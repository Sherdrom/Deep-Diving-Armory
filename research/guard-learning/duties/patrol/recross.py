"""Causal, per-actor ladder failure signals scored against archived movement only."""
from collections import Counter
import json
from pathlib import Path
from statistics import median
from zipfile import ZipFile

from patrol.ladder import repeat_onsets


ARCHIVES = Path(__file__).resolve().parents[1] / "archives"


def warnings(track, *, wait_for_climb=False):
    """Warn on the second fall or wait until the actor retries that same ascent."""
    previous = None
    climb = None
    last_fall = {}
    armed = {}
    for tick, frame in enumerate(track, 1):
        room = frame[0]
        if climb is not None:
            entered, key = climb
            lower, upper, ladder = key
            if room == upper and frame[13]:
                last_fall.pop(key, None)
                armed.pop(key, None)
                climb = None
            elif room != upper:
                if room == lower and tick - entered <= 90 and not previous[7]:
                    if key in last_fall and tick - last_fall[key] < 600:
                        if wait_for_climb:
                            armed[key] = tick
                        else:
                            yield tick, lower, upper, ladder
                    last_fall[key] = tick
                climb = None
        if (previous and previous[0] and room and previous[0] != room and
                previous[7] and previous[8] and frame[2] > previous[2]):
            key = previous[0], room, previous[8]
            if frame[13]:
                last_fall.pop(key, None)
                armed.pop(key, None)
            else:
                climb = tick, key
                if key in armed and tick - armed.pop(key) < 600:
                    yield tick, *key
        previous = frame


def score(track, *, wait_for_climb=False):
    """Compare first warning and onset on exactly the same actor and room pair."""
    first = {}
    for tick, lower, upper, _ in warnings(track, wait_for_climb=wait_for_climb):
        first.setdefault(tuple(sorted((lower, upper))), tick)
    onsets = dict(repeat_onsets(frame[0] for frame in track))
    return first, onsets


def review(records, width, *, wait_for_climb=False):
    counts = Counter()
    lead = []
    for row in records:
        counts["rounds"] += 1
        for part in row.get("tracks", [row]):
            frames = part["frames"]
            n = len(frames[0]) // width
            if n not in (1, 2) or any(len(frame) != n * width for frame in frames):
                raise ValueError("Invalid actor frame layout")
            for offset in range(0, width * n, width):
                counts["actors"] += 1
                track = [frame[offset:offset+width] for frame in frames]
                first, onsets = score(track, wait_for_climb=wait_for_climb)
                counts["flagged"] += len(first)
                counts["false"] += len(first.keys() - onsets.keys())
                counts["loops"] += len(onsets)
                for pair, onset in onsets.items():
                    if pair in first and first[pair] < onset:
                        lead.append(onset - first[pair])
                    elif pair in first:
                        counts["late"] += 1
                    else:
                        counts["missed"] += 1
    return {k: counts[k] for k in ("rounds", "actors", "loops", "flagged", "false", "late", "missed")} | {
        "early": len(lead), "median_lead_frames": median(lead) if lead else None}


def report():
    for archive, names in (("ladder", ["diagnose", "finish", "contact", "quiet", "phases"]),
                           ("platform", ["platform", "reset", "floor", "floor-missions"])):
        with ZipFile(ARCHIVES / f"patrol-{archive}-native.zip") as bundle:
            for name in names:
                with bundle.open(name + ".jsonl") as stream:
                    records = [json.loads(line) for line in stream]
                    width = 16 if name == "diagnose" else 18
                    yield name, dict(fall=review(records, width),
                                     retry=review(records, width, wait_for_climb=True))


if __name__ == "__main__":
    print(json.dumps(dict(report()), indent=2))
