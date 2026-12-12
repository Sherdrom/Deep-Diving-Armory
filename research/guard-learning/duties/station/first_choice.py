"""Opening-level follow-up of the first observed patrol fork. No simulation."""
from argparse import ArgumentParser
from collections import Counter
from itertools import groupby
import json
from time import monotonic

from harness.pair_budget import ceiling
from station import path_wait as wait

FOLLOW = 300
POLL = wait.POLL


def reachable(graph, source, goal, omit=None):
    todo, seen = [source], {omit}
    while todo:
        here = todo.pop()
        if here in seen:
            continue
        if here == goal:
            return True
        seen.add(here)
        todo.extend(graph[here])
    return False


def reason(graph, departure, room, decision):
    """Attribute only the interval immediately after a matching new request."""
    source, goal = departure.room, departure.goal
    if not departure.fresh or not goal:
        return "unknown"
    if goal == room:
        if (decision and decision[:2] == (source, goal)
                and (set(decision[2]) & set(graph.get(source, ()))) - {goal}):
            return "directWithAlternative"
        return "directUnconfirmed"
    if not {source, room, goal} <= graph.keys() or not reachable(graph, source, goal):
        return "unknown"
    return "bypass" if reachable(graph, source, goal, room) else "required"


def trajectory(rooms, start, goal, stride):
    """Track visits across gaps, but never infer a crossing across a gap."""
    stop = start + FOLLOW
    if start % stride or stop // stride >= len(rooms) or not rooms[start // stride]:
        raise ValueError("Missing observation window")
    seen, returns = set(), []
    last = prev = last_duration = 0
    tick = 0
    first = None
    for room, run in groupby(rooms[:stop // stride + 1]):
        duration = stride * sum(1 for _ in run)
        if not room:
            prev = last = 0
        else:
            if tick > start:
                if room == goal and first is None:
                    first = tick
                if last and room in seen:
                    returns.append(dict(tick=tick, source=last, room=room, reverse=room==prev,
                                        via=last_duration, dwell=duration,
                                        after=first is not None and first < tick))
            seen.add(room)
            prev, last = last, room
            last_duration = duration
        tick += duration
    return dict(first=first, known=goal in rooms[:start // stride + 1], returns=returns)


def redirect(stream, i, first):
    return next((s.tick for s in stream[i+1:i+1+FOLLOW//POLL]
                 if s.fresh and s.goal != stream[i].goal
                 and (first is None or s.tick < first)), None)


def follow(stream, i, choices, graph, native=None):
    entry = stream[i]
    start = entry.tick
    if any(r.tick != n*POLL for n,r in enumerate(stream)):
        raise ValueError("Unexpected sample clock")
    walk = trajectory([s.room for s in stream], start, entry.goal, POLL)
    changed = redirect(stream, i, walk["first"])
    for event in walk["returns"]:
        departure = stream[event["tick"]//POLL - 1]
        event["reason"] = reason(graph, departure, event["room"], choices.get(departure.tick))
    if native is not None:
        if len(native) != stream[-1].tick + 1 or native[::POLL] != [s.room for s in stream]:
            raise ValueError("Per-frame and sampled rooms disagree")
        walk["native"] = trajectory(native, start, entry.goal, 1)
        walk["native"]["changed"] = redirect(stream, i, walk["native"]["first"])
    return dict(walk, changed=changed, source=entry.room, goal=entry.goal)


def opening(seed, won, graph, streams, decisions, frames=None):
    """The same opening can have two first actors, and still only one endpoint."""
    candidates = [(r.tick, key) for key, stream in streams.items() for r in stream
                  if r.fresh and (r.tick, key) in decisions and r.goal in graph.get(r.room, ())
                  and len(set(r.options) & set(graph[r.room])) >= 2]
    start = min((t for t,_ in candidates), default=None)
    ends = {stream[-1].tick for stream in streams.values()}
    if len(ends) != 1:
        raise ValueError("Actors have different endpoints")
    status = "absent" if start is None else "short" if start+FOLLOW > ends.pop() else "full"
    walks = []
    if status == "full":
        for t, key in candidates:
            if t == start:
                choices = {s:v for (s,k),v in decisions.items() if k==key}
                result = follow(streams[key], t//POLL, choices, graph, frames[key] if frames else None)
                window = streams[key][t//POLL:(t+FOLLOW)//POLL+1]
                samples = [(s.room,s.goal,s.fresh) for s in window]
                walks.append(dict(actor=key, slot=list(streams).index(key), samples=samples, **result))
    return dict(seed=seed, won=won, start=start, status=status, walks=walks)


def evidence(polls, walk, start, tape=None):
    """Only information available through each poll. The timer tape is optional."""
    actor = walk["actor"]
    readings = []
    for tick,_,nav,before in polls[start//POLL:(start+FOLLOW)//POLL+1]:
        now, old = nav.get(actor), before.get(actor)
        def entered(trail):
            return trail["first"] is not None and trail["first"]<=tick
        info = dict(action=now.action if now else None, entered=entered(walk),
                    requests=now.seeks-old.seeks if now and old else None,
                    native=entered(walk["native"]) if "native" in walk else None)
        if tape is not None and (walk["slot"]!=1 or tick<=600):
            counts = Counter(wait.movement_gaps.EXITS[m[9]] for m in tape if tick-POLL<m[0]<=tick)
            if now and old and tick>0 and counts["seek"]!=info["requests"]:
                raise ValueError("Movement requests disagree with recorded updates")
            info["updates"] = counts
        readings.append(info)
    return readings


def inspect(row, recorded=None):
    if (row["arm"] != "patrol" or row["end"] not in ("draw","wipe","withdraw")
            or row.get("mode","begin")!="begin" or row.get("limit",1800)!=1800):
        raise ValueError("Expected a completed hand control")
    keys = list(map(str, row["ids"][:2]))
    polls = list(wait.survey.samples(row))
    if row["end"]=="draw" and polls[-1][0]!=1800:
        raise ValueError("Truncated control")
    decisions = wait.turns(row)
    graph = wait.junction.neighbors(row["fixture"]["layout"])
    streams = {k:list(wait.readings(polls, k, decisions)) for k in keys}
    frames = None
    if "frames" in row:
        frames = {k:[r[i] for r in row["frames"]["rooms"]] for i,k in enumerate(keys)}
    result = opening(row["seed"], row["end"]!="draw", graph, streams, decisions, frames)
    for w in result["walks"]:
        tape = wait.movement_gaps.tape(row,recorded) if recorded==w["slot"] else None
        w["evidence"] = evidence(polls,w,result["start"],tape)
    return dict(result, end=polls[-1][0], setup=[row[k] for k in ("fixture","kit","entrantRoom","exit")])


def flags(trial, native=False):
    result = set()
    for w in trial["walks"]:
        if native:
            w = w["native"]
        if w["changed"] is not None:
            result.add("changed")
        if w["first"] is not None:
            result.add("arrived")
        if w["known"]:
            result.add("known")
        for event in w["returns"]:
            result.add("repeat")
            if native:
                result.add("via15" if event["via"] >= 15 else "briefVia")
            else:
                result.add(event["reason"])
            if event["reverse"]:
                result.add("reverse")
            if event["after"]:
                result.add("after")
    if result & {"changed","repeat"}:
        result.add("either")
    return result


def summarize(rows, native=False):
    total = len(rows)
    results = {}
    for won, name in ((True, "won"), (False, "lost")):
        group = [r for r in rows if r["won"] == won]
        events = Counter(k for r in group for k in flags(r, native))
        results[name] = dict(n=len(group), windows=Counter(r["status"] for r in group),
                             events=events, actors=sum(len(r["walks"]) for r in group))
    results["possible"] = sorted(k for k,n in results["lost"]["events"].items()
                                 if ceiling(total,total,n,0)["status"]=="review")
    return results


def batches():
    yield "old", [inspect(r) for r in wait.second_contact.paired_rows() if r["arm"]=="patrol"]
    yield "check", [inspect(r) for r in wait.contact_frames.archive()[0]["new"]]


def matches(reference, trial):
    """Increasingly strict matches. Never read a result when forming the key."""
    if trial["seed"]!=reference["seed"] or trial["setup"]!=reference["setup"]:
        raise ValueError("Different opening")
    yield "all"
    if trial["status"]!="full" or reference["status"]!="full":
        return
    yield "full"
    def key(r):
        return [(a["slot"],a["source"],a["goal"]) for a in r["walks"]]
    if key(trial)!=key(reference):
        return
    yield "route"
    if [a["samples"] for a in trial["walks"]]!=[a["samples"] for a in reference["walks"]]:
        return
    yield "sequence"
    if trial["start"]==reference["start"]:
        yield "timed"


def first_difference(before, after):
    for i in range(FOLLOW//POLL+1):
        for a,b in zip(before["walks"], after["walks"]):
            x,y = a["samples"][i],b["samples"][i]
            if x!=y:
                field = next(k for k,u,v in zip(("room","goal","fresh"),x,y) if u!=v)
                return dict(offset=i*POLL, slot=a["slot"], field=field, original=x, replay=y,
                            before=a["evidence"][i], after=b["evidence"][i])
    return None


def replication(reference, repeats, details=False):
    original = {r["seed"]:r for r in reference}
    if len(original)!=len(reference):
        raise ValueError("Ambiguous opening")
    groups = {k:[] for k in ("all","full","route","sequence","timed")}
    for trial in repeats:
        for group in matches(original[trial["seed"]],trial):
            groups[group].append(trial)
    report = {}
    for key,rows in groups.items():
        flips = [r["seed"] for r in rows if r["won"]!=original[r["seed"]]["won"]]
        report[key] = dict(n=len(rows), seeds=len({r["seed"] for r in rows}),
                           flips=len(flips), changedSeeds=sorted(set(flips)),
                           ticks=sum(r["end"] for r in rows))
        if key!="all":
            report[key]["remaining"] = sum(r["end"]-r["start"]-FOLLOW for r in rows)
    routes = [dict(seed=r["seed"],run=r["run"],start=r["start"],
                   originalStart=original[r["seed"]]["start"],
                   flipped=r["won"]!=original[r["seed"]]["won"],
                   difference=first_difference(original[r["seed"]],r))
              for r in groups["route"]]
    differences = [r["difference"] for r in routes if r["difference"]]
    report["fields"] = Counter(d["field"] for d in differences)
    report["actions"] = Counter("/".join(sorted(d[k]["action"] or "absent" for k in ("before","after")))
                                for d in differences if d["field"]=="goal")
    if details:
        report["routes"] = routes
    return report


def repeat_check(reference, details=False):
    eligible, skipped = [], Counter()
    for r,role in wait.repeated():
        if r.get("limit",1800)==600:
            skipped["tenSeconds"] += 1
        elif r.get("mode")=="credit":
            skipped["experimentalTimer"] += 1
        else:
            eligible.append(dict(inspect(r,role),run=(r["build"][:8],r["worker"],r.get("slot"))))
    return dict(replication(reference,eligible,details), skipped=skipped)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--repeat", action="store_true")
    args = parser.parse_args()
    then = monotonic()
    reference = []
    for name, rows in batches():
        reference.extend(rows)
        if args.details:
            print(json.dumps(rows))
        print(name, json.dumps(summarize(rows)))
        if name == "check":
            print("native", json.dumps(summarize(rows, True)))
    if args.repeat:
        print("replication",json.dumps(repeat_check(reference,args.details)))
    print("seconds", round(monotonic()-then,3))
