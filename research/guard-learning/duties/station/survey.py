"""Referee-only diagnosis of five-person station trials. No policy imports this module."""
from collections import Counter, defaultdict
from dataclasses import dataclass

from patrol.station_draws import mobile


@dataclass(frozen=True)
class Navigation:
    ticks: int
    x: int
    y: int
    action: str
    cue: str
    age: int
    clue: int
    reports: int
    accepted: int
    last_report: int
    visible: int
    observed: frozenset
    patrol: int
    seeks: int
    issued: int
    path: str
    node: int
    node_room: int
    end_room: int
    busy: int


def decode(raw):
    fields = raw.split(",")
    if len(fields) != 20:
        raise ValueError("Incomplete navigation sample")
    fields[11] = frozenset(map(int, fields[11].split("."))) if fields[11] else frozenset()
    nav = Navigation(*(f if i in (3, 4, 11, 15) else int(f) for i, f in enumerate(fields)))
    if not (0 <= nav.accepted <= nav.reports and nav.busy in (0, 1) and nav.path in
            ("none", "open", "unreachable", "finished")):
        raise ValueError("Bad station counters or path")
    return nav


def samples(row):
    """Restore the state at each 30-tick poll, respecting change-only recording."""
    survey, trace = row["survey"], row["trace"]
    ticks = [tick for tick, _ in trace]
    roster = set(map(str, row["ids"]))
    if (not ticks or ticks[0] != 0 or ticks != sorted(set(ticks)) or any(t % 30 for t in ticks)
            or (len(survey)-1)*30 != ticks[-1] or len(roster) != 5):
        raise ValueError("Inconsistent trace or roster")
    changed = dict(trace)
    previous = {}
    for n, raw in enumerate(survey):
        if n*30 in changed:
            states = changed[n*30]
        if set(states) != roster or not set(raw) <= roster:
            raise ValueError("Unpaired state and navigation readings")
        nav = {actor: decode(value) for actor, value in raw.items()}
        for actor, reading in nav.items():
            before = previous.get(actor)
            if before and (reading.ticks < before.ticks or reading.seeks < before.seeks
                           or reading.reports < before.reports or reading.accepted < before.accepted
                           or not before.observed <= reading.observed):
                raise ValueError("A cumulative reading went backwards")
        yield n*30, states, nav, previous
        previous = {**previous, **nav}


def describe(row, index=1):
    """Observed contacts are cumulative. Other comparisons use only simultaneous samples."""
    guest = row["entrants"][index]
    guards = set(map(str, row["ids"])) - set(map(str, row["entrants"]))
    first = {}
    visited = set()
    rooms = set()
    for tick, state, nav, previous in samples(row):
        target = state[str(guest)]
        if mobile(target):
            rooms.add(target["hull"])
        for actor in guards:
            g = state[actor]
            if mobile(g):
                visited.add(g["hull"])
            reading = nav.get(actor)
            if reading and guest in reading.observed:
                first.setdefault("tracked", tick)
            if not mobile(g) or not mobile(target):
                continue
            room = target["hull"]
            if room == g["hull"]:
                first.setdefault("shared", tick)
            if not reading:
                continue
            before = previous.get(actor)
            if room == reading.clue and reading.cue != "None" and reading.age < 240:
                first.setdefault("clueHere", tick)
            if room == reading.last_report and reading.accepted > (before.accepted if before else 0):
                first.setdefault("reportHere", tick)
            if reading.action == "Patrol" and reading.patrol == room:
                first.setdefault("patrolHere", tick)
            if before and reading.seeks > before.seeks and reading.issued == room:
                first.setdefault("seekHere", tick)
                if reading.path == "open" and reading.end_room == room:
                    first.setdefault("pathHere", tick)
    return dict(first=first, visited=len(visited), mobileRooms=sorted(rooms),
                remaining=bool(mobile(target) and target["hull"] != row["exit"]))


def report(rows):
    by_seed = defaultdict(list)
    for row in rows:
        by_seed[row["seed"]].append(row)
    result = {}
    for seed, group in sorted(by_seed.items()):
        observations = [describe(row) for row in group]
        result[seed] = dict(
            rounds=len(group), outcomes=dict(Counter(r["end"] for r in group)),
            byArm={arm: dict(Counter(r["end"] for r in group if r["arm"] == arm))
                   for arm in sorted({r["arm"] for r in group})},
            second=dict(Counter(k for obs in observations for k in obs["first"])),
            secondRemaining=sum(obs["remaining"] for obs in observations),
            firstTracked=sum("tracked" in describe(r, 0)["first"] for r in group),
            stationaryRoom=sum(len(obs["mobileRooms"]) == 1 for obs in observations))
    return result


def choices(row):
    """Check the actual switch against the unvisited neighbours offered at each decision."""
    if row["arm"] not in ("patrol", "bearing", "progress") or len(row["turns"]) != len(row["survey"]):
        raise ValueError("Unexpected direction run")
    duo = set(map(str, row["ids"][:2]))
    counts = {}
    for tick, readings in enumerate(row["turns"]):
        if set(readings) != (duo & set(row["survey"][tick])):
            raise ValueError("Direction readings missing or attached to another actor")
        for actor, raw in readings.items():
            count, batch = raw.split(":")
            events = batch.split(";") if batch else []
            if int(count) != counts.get(actor, 0) + len(events):
                raise ValueError("Dropped or duplicated a decision")
            counts[actor] = int(count)
            for event in events:
                *fields, connections = event.split(",")
                previous, room, base, alternate, actual = map(int, fields)
                links = [tuple(map(int, link.split("-"))) for link in connections.split(".")]
                exits = {dest for dest, start, end in links if start and end}
                expected = base if row["arm"] == "patrol" else alternate
                if (not exits or room in exits or len(links) != len(exits) or base != min(exits)
                        or alternate not in exits or actual != expected
                        or (not previous and base != alternate)):
                    raise ValueError("Inconsistent direction choice")
                yield tick*30, int(actor), previous, room, base, alternate, actual, links
    if set(counts) != duo:
        raise ValueError("Both elite officers must be present")


def directions(rows):
    """Report paired changes; repeated runs of the same opening are not independent."""
    pairs = defaultdict(dict)
    for row in rows:
        group = pairs[row["seed"], row["worker"]]
        if row["arm"] in group:
            raise ValueError("Duplicate condition")
        group[row["arm"]] = row
    results = []
    for (seed, worker), group in sorted(pairs.items()):
        if set(group) != {"patrol", "bearing"}:
            raise ValueError("Unpaired direction trial")
        pair = dict(seed=seed, worker=worker)
        for arm in ("patrol", "bearing"):
            r = group[arm]
            seen = describe(r)
            turns = list(choices(r))
            corrections = [e for e in turns if e[4] != e[6]]
            pair[arm] = dict(end=r["end"], win=int(r["end"] in ("wipe", "withdraw")),
                             tracked=int("tracked" in seen["first"]), first=seen["first"],
                             distinct=seen["visited"], decisions=len(turns),
                             options=sum(e[4] != e[5] for e in turns), changed=len(corrections),
                             firstChange=corrections[0][:7] if corrections else None)
        results.append(pair)
    summary = {}
    for seed in sorted({r["seed"] for r in results}):
        group = [r for r in results if r["seed"] == seed]
        totals = {arm: {k: sum(r[arm][k] for r in group) for k in
                        ("win", "tracked", "decisions", "options", "changed", "distinct")}
                  for arm in ("patrol", "bearing")}
        for key in ("win", "tracked"):
            totals[key+"Gained"] = [r["worker"] for r in group if r["bearing"][key] > r["patrol"][key]]
            totals[key+"Lost"] = [r["worker"] for r in group if r["bearing"][key] < r["patrol"][key]]
        totals["winGainedOnChange"] = [r["worker"] for r in group if
                                       r["worker"] in totals["winGained"] and r["bearing"]["changed"]]
        summary[seed] = totals
    return dict(summary=summary, pairs=results)


def extensions(row):
    """Report deadline checks. Arrival is observed only on the 30-frame sampling grid."""
    if len(row["extensions"]) != len(row["survey"]):
        raise ValueError("Incomplete deadline history")
    frames = list(samples(row))
    counts = {}
    for slot, readings in enumerate(row["extensions"]):
        if set(readings) != set(row["turns"][slot]):
            raise ValueError("Missing timeout readings")
        for actor, raw in readings.items():
            count, batch = raw.split(":")
            events = batch.split(";") if batch else []
            if int(count) != counts.get(actor, 0) + len(events):
                raise ValueError("Nonconsecutive deadline counter")
            counts[actor] = int(count)
            for event in events:
                room, goal, extra, age, since, distance, node = map(int, event.split(","))
                if (not room or room == goal or not goal or extra not in (0, 2)
                        or (extra and row["arm"] != "progress") or since not in range(61)
                        or age < (5+extra)*60 or distance < 0):
                    raise ValueError("Invalid extension evidence")
                arrival = next((t for t, state, _, _ in frames[slot:slot+5]
                                if state[actor]["hull"] == goal and mobile(state[actor])), None)
                yield dict(sample=slot*30, actor=int(actor), room=room, goal=goal, addedBefore=extra,
                           age=age, since=since, distance=distance, node=node,
                           arrival=arrival, truncated=arrival is None and slot+4 >= len(frames))


def progress_report(rows):
    groups = defaultdict(dict)
    for r in rows:
        turns = list(choices(r))
        attempts = list(extensions(r))
        observation = describe(r)
        group = groups[r["seed"], r["worker"]]
        arm = r["arm"]
        if arm in group:
            raise ValueError("Repeated timeout condition")
        group[arm] = dict(end=r["end"], win=int(r["end"] in ("withdraw", "wipe")),
                          tracked=int("tracked" in observation["first"]), first=observation["first"],
                          changed=sum(e[6] != e[4] for e in turns), eligible=len(attempts),
                          arrived=sum(e["arrival"] is not None for e in attempts),
                          truncated=sum(e["truncated"] for e in attempts), events=attempts)
    result = {}
    for seed in sorted({s for s, _ in groups}):
        pairs = {i: pair for (s, i), pair in sorted(groups.items()) if s == seed}
        if any(set(pair) not in ({"bearing", "progress"}, {"patrol", "progress"}) for pair in pairs.values()):
            raise ValueError("Unmatched extension pair")
        ref = next(a for a in next(iter(pairs.values())) if a != "progress")
        totals = {arm: {k: sum(pair[arm][k] for pair in pairs.values()) for k in
                        ("win", "tracked", "changed", "eligible", "arrived", "truncated")}
                  for arm in (ref, "progress")}
        for metric in ("win", "tracked"):
            totals[metric+"Gained"] = [i for i, p in pairs.items() if p["progress"][metric] > p[ref][metric]]
            totals[metric+"Lost"] = [i for i, p in pairs.items() if p["progress"][metric] < p[ref][metric]]
        totals["winGainedOnExtension"] = [i for i in totals["winGained"] if pairs[i]["progress"]["eligible"]]
        result[seed] = dict(totals=totals, pairs=pairs)
    return result


def validation_report(rows):
    """Check 2x4 strata and retain each discordant pair, including untriggered ones."""
    from math import comb
    sets = progress_report(rows)
    by_map = defaultdict(list)
    for row in rows:
        if row["arm"] == "progress":
            by_map[row["fixture"]["layout"]].append(row["seed"])
    if len(by_map) != 2 or len(sets) != 16 or any(len(set(group)) != 8 for group in by_map.values()):
        raise ValueError("Unbalanced map openings")
    aggregate = {}
    activated = []
    for name, seeds in by_map.items():
        data = {}
        for s in sorted(seeds):
            if len(sets[s]["pairs"]) != 1:
                raise ValueError("Validation needs distinct openings")
            data[s] = next(iter(sets[s]["pairs"].values()))
        plus = [s for s, p in data.items() if p["progress"]["win"] > p["patrol"]["win"]]
        minus = [s for s, p in data.items() if p["progress"]["win"] < p["patrol"]["win"]]
        changed = [s for s, p in data.items() if p["progress"]["changed"]]
        extended = [s for s, p in data.items() if p["progress"]["eligible"]]
        activated.extend(s for s in plus if s in changed or s in extended)
        aggregate[name] = dict(
            wins={arm: sum(p[arm]["win"] for p in data.values()) for arm in ("patrol", "progress")},
            changes=changed, extensions=extended, gained=plus, lost=minus,
            discordantWithoutChange=sorted(s for s in plus+minus if s not in changed and s not in extended))
    gained = sum(len(v["gained"]) for v in aggregate.values())
    lost = sum(len(v["lost"]) for v in aggregate.values())
    n = gained + lost
    passed = bool(activated) and gained-lost >= 2 and all(
        len(v["gained"]) >= len(v["lost"]) for v in aggregate.values())
    return dict(maps=aggregate, gainsWithChange=sorted(activated), passed=passed,
                pairedP=min(1, 2*sum(comb(n, k) for k in range(min(gained, lost)+1))/2**n), detail=sets)


def ownership(row):
    """Check both alternatives for the same decision, before trajectories diverge."""
    if row["arm"] not in ("patrol", "owned") or len(row["vessel"]) != len(row["survey"]):
        raise ValueError("Missing ownership audit")
    actors = set(map(str, row["ids"][:2]))
    counts = {}
    events = []
    for n, readings in enumerate(row["vessel"]):
        if set(readings) != actors & set(row["survey"][n]):
            raise ValueError("Missing ownership reading")
        for actor, raw in readings.items():
            count, batch = raw.split(":")
            differences = batch.split(";") if batch else []
            if int(count) != counts.get(actor, 0) + len(differences):
                raise ValueError("Inconsistent comparison count")
            counts[actor] = int(count)
            for entry in differences:
                room, base, local, chosen, a, b, owner_a, owner_b, ship = map(int, entry.split(","))
                if (not ship or not room or not base or not a or not b or base == local or room in (base, local)
                        or owner_a == owner_b == ship or chosen != (base if row["arm"] == "patrol" else local)):
                    raise ValueError("Choice or source does not match the treatment")
                events.append((n*30, int(actor), room, base, local, chosen, a, b, owner_a, owner_b, ship))
    if set(counts) != actors:
        raise ValueError("Missing an elite")
    return events


def vessel_report(rows):
    detail = defaultdict(dict)
    for row in rows:
        record = detail[row["seed"]].setdefault(row["worker"], {})
        events = ownership(row)
        blocked = sum(reading.path == "unreachable" and reading.action == "Patrol"
                      for _, _, nav, _ in samples(row) for actor, reading in nav.items()
                      if int(actor) in row["ids"][:2])
        if row["arm"] in record:
            raise ValueError("Duplicate condition")
        record[row["arm"]] = dict(win=int(row["end"] in ("wipe", "withdraw")), end=row["end"],
                                  tracked=int("tracked" in describe(row)["first"]), unreachable=blocked,
                                  affected=int(bool(events)), differences=len(events), events=events)
    totals = {}
    for seed, group in sorted(detail.items()):
        if any(set(pair) != {"patrol", "owned"} for pair in group.values()):
            raise ValueError("Unpaired ownership trial")
        totals[seed] = {arm: {k: sum(pair[arm][k] for pair in group.values()) for k in
                              ("win", "tracked", "unreachable", "affected", "differences")}
                        for arm in ("patrol", "owned")}
    return dict(totals=totals, detail=dict(detail))
