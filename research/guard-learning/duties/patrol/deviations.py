"""First departure during an adjacent patrol instruction, from quiet native traces."""
from collections import Counter
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys

from patrol import clock
from patrol.itinerary_native import adjacent


def departure_ticks(trace, links):
    for seat in range(2):
        origin = goal = since = None
        for tick, pair in trace:
            actor = pair[seat]
            room = actor["room"]
            dest = actor["dest"] if actor["action"] == "Patrol" else 0
            if goal and (room != origin or dest != goal or tick == trace[-1][0]):
                if room == goal:
                    outcome = "arrive"
                elif room != origin:
                    outcome = "divert" if (origin,room) in links else "unlinked"
                elif dest == goal:
                    outcome = "censored"
                else:
                    outcome = "stay"
                yield outcome, tick - since
                goal = None
            if not goal and tick != trace[-1][0] and (room,dest) in links:
                origin,goal,since = room,dest,tick


def departures(trace, links):
    for outcome, ticks in departure_ticks(trace, links):
        yield outcome, (ticks+119)//120


def timings(rows):
    return Counter(event for r in rows for event in departures(r["trace"], adjacent(r["layout"])))


def distribution(counts):
    # Do not ascribe an observed outcome to an unfinished final move. The game can
    # skip through more than one hull in a half-second sample, unlike this graph.
    return [{"outcome":k,"steps":n} for (k,n), count in sorted(counts.items())
            if k in {"arrive", "divert", "stay"} for _ in range(count)]


def generate(folder):
    root = Path(__file__).resolve().parents[1]/"results/patrol"
    groups = {}
    for name in ("itinerary-native", "patrol-ordered-check", "patrol-clock-validation"):
        with redirect_stdout(io.StringIO()):
            rows = clock.load(root/(name+".jsonl.gz"), name != "itinerary-native")
        groups[name] = timings(rows)
        print(name, dict(sorted(groups[name].items())))
    regular = groups["itinerary-native"] + groups["patrol-ordered-check"]
    slow = groups["patrol-clock-validation"]
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/"patrol-moves.json").open("x") as f:
        print(json.dumps(dict(regular=distribution(regular),slow=distribution(slow)),separators=(",",":")),file=f)


if __name__ == "__main__":
    if not __debug__: raise RuntimeError("Keep trace assertions enabled")
    generate(Path(sys.argv[1]))
