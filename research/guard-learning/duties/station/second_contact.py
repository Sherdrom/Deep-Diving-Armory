"""Offline five-person station audit. Visitor identities are visible to the judge only."""
from argparse import ArgumentParser
from collections import Counter, deque
from fractions import Fraction
import json
from math import ceil
from statistics import median
from zipfile import ZipFile

from patrol import reach
from patrol.crossing import TASK_ARMS, TASK_BUILD
from patrol.station_draws import mobile
from station.survey import choices, samples


STATION = reach.ROOT / "archives/station-survey-native.zip"
RESULT = reach.ROOT / "results/station/second-contact.jsonl"
VALIDATION_BUILD = "930007e49de3e9ab89d69aa9b116fcb11f9312015bc1db85b7802b6e32b534f4"
ROLES = ("resident", "hunter", "ordinary")


def openings(rows, start, arms, build):
    """Pair by scenario and roster slots. Entity numbers are local to a round."""
    paired, scenarios = {}, {}
    for row in rows:
        seed, arm, ids = row["seed"], row["arm"], row["ids"]
        if (row["build"] != build or arm in paired.setdefault(seed, {})
                or len(set(ids)) != 5 or row["entrants"] != [ids[2], ids[4]]
                or row["fixture"]["layout"] not in reach.LAYOUTS
                or row["end"] not in ("wipe", "withdraw", "draw")
                or (row["end"] == "draw" and row["trace"][-1][0] != 1800)):
            raise ValueError("Unexpected build, round or roster")
        start_rooms = [row["trace"][0][1][str(k)]["hull"] for k in ids]
        equipment = [[p[k] for k in ("kit", "mags", "inGun", "rounds")] for p in row["prepared"]]
        key = row["fixture"], row["exit"], start_rooms, equipment
        if key != scenarios.setdefault(seed, key):
            raise ValueError("Different starting conditions")
        paired[seed][arm] = row
    if (set(paired) != set(range(start, start+16)) or any(set(p) != set(arms) for p in paired.values())
            or Counter(k[0]["layout"] for k in scenarios.values()) != {m: 8 for m in reach.LAYOUTS}):
        raise ValueError("Missing paired openings")
    for seed in sorted(paired):
        for arm in arms:
            yield paired[seed][arm]


def switch(readings):
    """One officer's own polls only. Never use a teammate or visitor to select a turn."""
    visited, last, prior = set(), 0, None
    for t, actor, a in readings:
        if mobile(actor):
            visited.add(actor["hull"])
        if a.accepted > (prior.accepted if prior else 0):
            previous, last = last, a.last_report
            if (prior and previous and last and previous != last and last not in visited
                    and mobile(actor) and a.cue == "Report" and a.age < 120 and a.clue == last
                    and a.action == "Patrol" and a.patrol and a.issued == a.patrol != last
                    and a.seeks > prior.seeks):
                return dict(tick=t, previous=previous, room=last, source=actor["hull"], goal=a.patrol)
        prior = a


def stay(frames, tick, eta, visitor, other, room):
    """Require the same individual on every poll, even when a different one replaces them."""
    for t, state, _, _ in frames[tick//30:]:
        if not mobile(state[visitor]):
            return "inactive"
        if state[visitor]["hull"] != room:
            return "elsewhere" if t == tick else "moved"
        if t == tick and state[other]["hull"] == room:
            return "shared"
        if t == eta:
            return "present"
    return "ended"


def judge_switch(frames, graph, officers, second, first):
    options = {}
    for role, k in officers.items():
        decision = switch((t, state[k], nav[k]) for t, state, nav, _ in frames)
        if decision:
            options[role] = decision
    if not options:
        return {}
    t = min(d["tick"] for d in options.values())
    chosen = {role: d for role, d in options.items() if d["tick"] == t}
    for role, d in chosen.items():
        a = frames[t//30][2][officers[role]]
        length = reach.distance(graph, d["source"], (a.x, a.y), d["room"])
        for model, (speed, extra) in reach.TIMES.items():
            eta = None if length is None else t + 30*ceil(2*(length/speed + extra))
            result = ("tie" if second is None else "unmapped" if eta is None else
                      stay(frames, t, eta, second, first, d["room"]))
            d[model] = dict(eta=eta, result=result)
    return chosen


def follow(frames, tick, guard, visitor, room):
    """Follow one recipient until entry, departure of the visitor or the last poll."""
    previous = frames[tick//30][3][guard]
    result = dict(tick=tick, room=room, priorGoal=previous.issued)
    for t, state, nav, before in frames[tick//30:]:
        if not mobile(state[visitor]):
            end = "inactive"
        elif state[visitor]["hull"] != room:
            end = "moved"
        elif not mobile(state[guard]):
            end = "unavailable"
        elif state[guard]["hull"] == room:
            end = "entered"
        else:
            a = nav[guard]
            if a.seeks > before[guard].seeks:
                if a.issued == room:
                    result.setdefault("requested", t)
                    if a.path == "open" and a.end_room == room:
                        result.setdefault("path", t)
                elif "requested" in result:
                    result.setdefault("interrupted", t)
                else:
                    result.setdefault("otherGoal", t)
            continue
        break
    else:
        end = "ended"
    return dict(result, until=t, end=end)


def fork(row, graph, frames, visitor, both):
    """Score only the first offered tie. Never look for another if it cannot be judged."""
    turns = [event for event in choices(row) if len(event[-1]) > 1]
    if not turns or (both is not None and turns[0][0] >= both):
        return dict(status="none")
    t, _, _, room, base, _, _, links = turns[0]
    if len(turns) > 1 and turns[1][0] == t:
        return dict(status="multiple", tick=t)
    if t == 0:
        return dict(status="initial", tick=t)
    then, now = (frames[i][1][visitor] for i in (t//30-1, t//30))
    if not (mobile(then) and mobile(now) and then["hull"] == now["hull"]):
        return dict(status="unstable", tick=t)
    neighbours = {}
    for source, _, peers in graph.values():
        neighbours.setdefault(source, set()).update(graph[j][0] for j in peers if graph[j][0] != source)
    options = sorted(k for k, _, _ in links)
    if not set(options) <= neighbours.get(room, set()):
        return dict(status="unmapped", tick=t)
    target = now["hull"]
    hops, queue = {target: 0}, deque([target])
    while queue:
        here = queue.popleft()
        for other in neighbours.get(here, ()):
            if other not in hops:
                hops[other] = hops[here]+1
                queue.append(other)
    if not set(options) <= hops.keys():
        return dict(status="disconnected", tick=t)
    return dict(status="scored", tick=t, source=room, target=target, options=options,
                chosen=base, steps=[hops[k] for k in options])


def advantage(branch):
    steps = branch["steps"]
    return steps[branch["options"].index(branch["chosen"])] - Fraction(sum(steps), len(steps))


def patrol_starts(frames, guards):
    """Record the first two observed transitions, including unplanned ones."""
    starting, overlap = {}, {}
    for t, state, nav, before in frames:
        goals = []
        for role in ROLES[:2]:
            k = guards[role]
            a, room = nav[k], state[k]["hull"]
            if not mobile(state[k]):
                if role in starting:
                    starting[role].setdefault("off", t)
                continue
            if (k in before and a.action == "Patrol" and a.patrol and a.patrol == a.issued != room
                    and a.seeks > before[k].seeks):
                starting.setdefault(role, dict(tick=t, source=room, goal=a.patrol, changes=[]))
                goals.append((room, a.patrol))
            leg = starting.get(role)
            if not leg or "off" in leg or len(leg["changes"]) == 2:
                continue
            last_room = leg["changes"][-1][1] if leg["changes"] else leg["source"]
            if room != last_room:
                leg["changes"].append([t, room])
            elif not leg["changes"] and (a.action != "Patrol" or a.patrol != leg["goal"]):
                leg.setdefault("interrupted", dict(tick=t, action=a.action, cue=a.cue))
        if len(goals) == 2 and goals[0][0] == goals[1][0]:
            overlap.setdefault("together", t)
            if goals[0] == goals[1]:
                overlap.setdefault("sameGoal", t)
    if len(starting) != 2:
        raise ValueError("Incomplete patrol onset in reference set")
    return dict(legs=starting, overlap=overlap)


def audit(row, graph):
    ids = row["ids"]
    guards = dict(zip(ROLES, map(str, (ids[0], ids[1], ids[3]))))
    guests = list(map(str, row["entrants"]))
    frames = list(samples(row))
    first_seen = {}
    for t, _, nav, _ in frames:
        if set(nav) != set(guards.values()):
            raise ValueError("Missing resident poll")
        for k in guests:
            seen = [role for role, actor in guards.items() if int(k) in nav[actor].observed]
            if seen:
                first_seen.setdefault(k, dict(tick=t, by=seen))
    order = sorted(first_seen, key=lambda k: first_seen[k]["tick"])
    if not order:
        raise ValueError("No first contact in this cohort")
    first = order[0]
    latter = next(k for k in guests if k != first)
    start = first_seen[first]["tick"]
    both = first_seen[latter]["tick"] if latter in first_seen else None
    tied = start == both
    origin = [frames[0][1][guards[k]]["hull"] for k in ROLES[:2]]
    result = dict(seed=row["seed"], arm=row["arm"], layout=row["fixture"]["layout"], origins=origin,
                  outcome=row["end"], last=frames[-1][0], contacts=[first_seen.get(k) for k in guests],
                  first=None if tied else guests.index(first), both=both,
                  gap=(frames[-1][0] if both is None else both)-start,
                  switch=judge_switch(frames, graph, {r: guards[r] for r in ROLES[:2]},
                                      None if tied else latter, first))
    pre, received = {}, {}
    if not tied:
        for t, state, nav, before in frames:
            if t < start or not mobile(state[latter]):
                continue
            room = state[latter]["hull"]
            shared = room == state[first]["hull"]
            for role, k in guards.items():
                if not mobile(state[k]) or k not in before:
                    continue
                a = nav[k]
                accepted = a.accepted > before[k].accepted and a.last_report == room
                at_room = state[k]["hull"] == room
                if both is None or t < both:
                    if accepted:
                        pre.setdefault("sharedReport" if shared else "report", t)
                    if not shared:
                        if a.cue != "None" and a.age < 240 and a.clue == room:
                            pre.setdefault("clue", t)
                        if a.seeks > before[k].seeks and a.issued == room:
                            pre.setdefault("requested", t)
                        if at_room:
                            pre.setdefault("entered", t)
                elif accepted and not shared and not at_room and role not in received:
                    received[role] = follow(frames, t, k, latter, room)
    if row["arm"] == "patrol":
        result["fork"] = fork(row, graph, frames, latter, both)
        result.update(patrol_starts(frames, guards))
    return dict(result, before=pre, received=received)


def paired_rows():
    with ZipFile(STATION) as station, ZipFile(reach.ARCHIVE) as crossing:
        yield from openings(reach.read(station, "validation"), 21000, ("patrol", "progress"), VALIDATION_BUILD)
        yield from openings(reach.read(crossing, "budget"), 21600, TASK_ARMS, TASK_BUILD)


def replay():
    with ZipFile(STATION) as station:
        graphs = reach.networks(reach.read(station, "network"))
    for row in paired_rows():
        yield audit(row, graphs[row["fixture"]["layout"]])


def summary(rows):
    groups = {}
    for r in rows:
        groups.setdefault((r["seed"]//100, r["arm"]), []).append(r)
    for (batch, arm), group in groups.items():
        draws = [r for r in group if r["outcome"] == "draw"]
        def retained(model):
            return [r["seed"] for r in draws if any(o[model]["result"] == "present"
                                                    for o in r["switch"].values())]
        extra = {}
        if arm == "patrol":
            branches = [r["fork"] for r in group]
            changes = [advantage(b) for b in branches if b["status"] == "scored"]
            legs = [leg for r in group for leg in r["legs"].values()]
            gaps = [abs(r["legs"]["resident"]["tick"]-r["legs"]["hunter"]["tick"]) for r in group]
            extra = dict(forks=dict(Counter(b["status"] for b in branches)),
                         gapMedian=median(gaps), simultaneous=gaps.count(0),
                         transitions=dict(Counter(len(g["changes"]) for g in legs)),
                         firstMatched=sum(g["changes"][0][1] == g["goal"] for g in legs if g["changes"]),
                         sameGoal=[r["seed"] for r in group if "sameGoal" in r["overlap"]],
                         meanHopsSaved=str(sum(changes)/len(changes)) if changes else None)
        else:
            reference = {r["seed"]: r for r in groups[batch, "patrol"]}
            for r in group:
                original = reference[r["seed"]]
                if original["outcome"] != r["outcome"]:
                    key = "lost" if r["outcome"] == "draw" else "gained"
                    extra.setdefault(key, []).append([r["seed"], original["both"], r["both"]])
        yield dict(start=batch*100, arm=arm, wins=len(group)-len(draws),
                   sameStart=sum(a == b for a, b in (r["origins"] for r in group)),
                   noContact=[r["seed"] for r in group if r["both"] is None],
                   beforeReports=sum("report" in r["before"] for r in group),
                   triggers=sum(bool(r["switch"]) for r in group),
                   triggeredDraws=[r["seed"] for r in draws if r["switch"]],
                   retained={m: retained(m) for m in reach.TIMES}, **extra)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, help="Print one opening and all matched arms in game ticks")
    args = parser.parse_args()
    rows = list(replay())
    if rows != [json.loads(line) for line in RESULT.read_text().splitlines()]:
        raise ValueError("Contact audit differs from saved results")
    selected = list(summary(rows)) if args.seed is None else [r for r in rows if r["seed"] == args.seed]
    if not selected:
        parser.error("No such opening in either archive")
    for row in selected:
        print(json.dumps(row, sort_keys=True))


if __name__ == "__main__":
    main()
