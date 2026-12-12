"""Check real opportunities to react to a new destination before a sender moves."""
from argparse import ArgumentParser
from collections import Counter
import json
from time import monotonic

from patrol import detours, duet

BATCHES = ("forecast", "reuse", "empty", "roster", "reference")


def legs(choices, other, frames, inbox):
    # Decision records contain the receipt count *at choice time*. A message
    # later in the same frame cannot supply an earlier decision.
    for j, choice in enumerate(choices[1:], 1):
        start, room, goal = choice[0], choice[2], choice[10]
        if not frames[start-1].patrol or (room, goal) != (frames[start-1].room, frames[start-1].goal):
            raise ValueError("Unobserved native choice")
        end = choices[j+1][0] if j+1 < len(choices) else len(frames)+1
        for tick in range(start+1, end):
            frame = frames[tick-1]
            if not frame.patrol or (frame.room, frame.goal) != (room, goal):
                end = tick
                break
        offered = [r for r in inbox if start <= r[1] < end and r[2:4] == (room, goal)]
        previous = choices[j-1]
        changed = previous[2] == room and previous[10] != goal and all(
            f.room == room for f in frames[previous[0]-1:start])
        possible = [r for r in other if start <= r[0] < end and r[12] > 1]
        used = []
        for r in possible:
            if not r[7] or r[3] < start:
                continue
            if (not r[6] or r[6] > len(inbox) or inbox[r[6]-1][1:4] != (r[3], room, goal)
                    or (r[4], r[5]) != (room, goal) or r[3] > r[0]):
                raise ValueError("Wrong destination or order in a recipient decision")
            used.append(r)
        yield dict(start=start, end=end, ticks=tuple(r[0] for r in used),
                   revised=changed, accepted=bool(offered), window=bool(possible), available=bool(used),
                   sameTick=any(r[3] == r[0] for r in used), choices=len(used),
                   incomplete=end > len(frames) and not used)


def analyze(track):
    frames = duet.frames_of(track, stride=track["stride"])
    offers = duet.receipts(track, frames)
    for i, choices in enumerate(track["decisions"]):
        inbox = [r for r in offers if r[0] == i]
        yield from legs(choices, track["decisions"][1-i], frames[i], inbox)


def replay():
    records = []
    traces = 0
    for batch in BATCHES:
        for row in detours.load(batch):
            for track in row["tracks"]:
                traces += 1
                for e in analyze(track):
                    records.append(dict(e, seed=row["seed"], key=row["key"], batch=batch, trace=traces))
    return traces, records


def summarize(events):
    counts = Counter(k for r in events for k in ("accepted", "window", "available", "sameTick", "incomplete") if r[k])
    return dict(legs=len(events), **counts, decisions=sum(r["choices"] for r in events),
                traces=len({r["trace"] for r in events if r["available"]}),
                seeds=len({r["seed"] for r in events if r["available"]}))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    start = monotonic()
    n, records = replay()
    print("tracks", n)
    for key in (("all", "A", "B") if args.details else ("all",)):
        selected = [r for r in records if key == "all" or key == r["key"]]
        print(key, json.dumps(summarize(selected)))
        print(key, "same-room revisions", json.dumps(summarize([r for r in selected if r["revised"]])))
    print("seconds", round(monotonic()-start, 3))
