"""Estimate how long repeated position reports remain relevant on archived handwritten patrols."""
from collections import Counter
from dataclasses import dataclass
import json
from zipfile import ZipFile

from patrol.crossing import ARCHIVE, ROOT, report_conflicts
from patrol.station_draws import mobile
from station.survey import samples


@dataclass(frozen=True)
class Request:
    tick: int
    actor: str
    source: int
    room: int
    goal: int
    span: int

    @property
    def diverted(self):
        return self.room not in (self.source, self.goal)


def requests(frames, actors):
    """Use the receiver's own observations only. Neither visitor appears in the trigger."""
    accepted, previous = {}, {}
    for t, state, nav, before in frames:
        for actor in actors:
            if actor not in nav:
                continue
            a = nav[actor]
            if a.accepted > accepted.get(actor, 0):
                accepted[actor] = a.accepted
                room = a.last_report
                prior = previous.get(actor)
                repeat = prior and room and prior[0] == room and 0 < t-prior[1] <= 120
                previous[actor] = room, t, prior[2] if repeat else t
            if actor not in previous:
                continue
            room, last, start = previous[actor]
            if (room and t-last <= 120 and a.cue == "Report" and a.age < 120 and room == a.clue
                    and a.action == "Patrol" and a.patrol and a.issued == a.patrol
                    and actor in before and a.seeks > before[actor].seeks and mobile(state[actor])):
                yield Request(t, actor, state[actor]["hull"], room, a.patrol, last-start)


def first_repeat(frames, actors):
    return next(((r.tick, r.actor, r.room) for r in requests(frames, actors) if r.diverted and r.span), None)


def check(row):
    frames = list(samples(row))
    opportunity = first_repeat(frames, tuple(map(str, row["ids"][:2])))
    record = dict(seed=row["seed"], win=row["end"] in ("withdraw", "wipe"),
                  both=len(report_conflicts(row)), delay=None)
    if opportunity is None:
        return record
    t, actor, room = opportunity
    # The referee joins visitor histories only after fixing the time and room.
    states = {tick: current for tick, current, _, _ in frames}
    def occupants(tick):
        return {visitor for visitor in map(str, row["entrants"]) if mobile(states[tick][visitor])
                and states[tick][visitor]["hull"] == room}
    first = occupants(t)
    delay = {}
    for seconds in (0, 2, 4, 6):
        tick = t+60*seconds
        delay[seconds] = None if tick not in states else bool(first & occupants(tick))
    two = states.get(t+120)
    if two is None:
        status = "ended"
    elif not first:
        status = "empty"
    elif delay[2]:
        status = "present"
    elif any(mobile(two[visitor]) for visitor in first):
        status = "moved"
    else:
        status = "inactive"
    record.update(at=t, actor=actor, room=room, delay=delay, afterTwo=status)
    return record


def analyze(rows, start):
    patrol = [check(row) for row in rows if row["arm"] == "patrol"]
    if sorted(r["seed"] for r in patrol) != list(range(start, start+16)):
        raise ValueError("Expected one original patrol per archived opening")
    selected = [r for r in patrol if r["delay"] is not None]
    counts = {}
    for seconds in (0, 2, 4, 6):
        outcomes = Counter(r["delay"][seconds] for r in selected)
        counts[seconds] = dict(present=outcomes[True], absent=outcomes[False], ended=outcomes[None])
    return dict(openings=len(patrol), repeated=len(selected), both=sum(bool(r["both"]) for r in patrol),
                losses=[r["seed"] for r in selected if not r["win"]], counts=counts,
                afterTwo=dict(Counter(r["afterTwo"] for r in selected)), cases=patrol)


def review():
    with ZipFile(ROOT/"archives/station-survey-native.zip") as old, ZipFile(ARCHIVE) as new:
        return [analyze(map(json.loads, z.open(filename)), seed) for z, filename, seed in
                ((old, "validation.jsonl", 21000), (new, "budget.jsonl", 21600))]


if __name__ == "__main__":
    for group in review():
        print(json.dumps({k: v for k, v in group.items() if k != "cases"}, sort_keys=True))
