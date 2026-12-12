"""Verify the archived 30/90 s hand controls and replay their native navigation decisions."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from math import isfinite
from struct import pack, unpack
from time import monotonic
from zipfile import ZipFile

from harness import pair_budget as budget
from station import first_choice, path_wait as wait

ARCHIVE = budget.ARCHIVE.with_name("hunt-choices-native.zip")
BUILD = "b4da0ec16b7fdfb36b45a015c221971f3b794f5ffff6373a1c416257bcf834a0"
WORKERS = (((17157,17158), "99f931b56c6d621ab527da3dc02d2b88444f575c1fb54929e885a9a08fcae93c"),
           ((17166,17165), "43e95e0051872ab44bd8d7b1802261574d7ee7a6af7904c56942974f586fad13"))


def checked(z, name, digest):
    data = z.read(name)
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected archive member {name}")
    return data


def pairs():
    with ZipFile(budget.ARCHIVE) as z:
        old = list(map(json.loads, checked(z, "hunt.jsonl", budget.COHORTS["hunt"][2]).splitlines()))
    list(budget.paired(old, "hunt"))
    reference = {r["seed"]:r for r in old if r["arm"]=="patrol"}
    with ZipFile(ARCHIVE) as z:
        checked(z, "fork-server.dll", BUILD)
        checked(z, "fork.patch", "08711ee96780029d6fc42758f18563508dff08ffc94befbd68bede2dc9a21944")
        for worker, (seeds, digest) in enumerate(WORKERS):
            rows = list(map(json.loads, checked(z, f"record-{worker}.jsonl", digest).splitlines()))
            if tuple(r["seed"] for r in rows) != seeds or any(r["worker"]!=worker for r in rows):
                raise ValueError("Wrong trial order")
            for r in rows:
                yield r, reference[r["seed"]]


def profile(r):
    return [{k:v for k,v in actor.items() if k!="id"} for actor in r["prepared"]]


def replay(r, old):
    """Reconstruct the original change-only movement and both first stopping times."""
    hunters = list(map(str,r["hunters"]))
    crew = str(r["entrant"])
    ids = hunters + [crew]
    if (r["arm"] != "patrol" or r["gates"] or r["build"] != BUILD
            or r["seed"] != old["seed"] or r["fixture"] != old["fixture"] or profile(r) != profile(old)
            or [a["id"] for a in r["prepared"]] != ids or len(set(ids)) != len(ids)
            or len(hunters) != r["fixture"]["hunters"] or len(r["actors"]) != len(hunters)
            or any(" DDADUTY role=hunter " not in a or " choice=Follow " not in a
                   or " station=" in a or " executor=registered " not in a for a in r["actors"])):
        raise ValueError("Mismatched hand control")
    movement, frames, before = [], [], {}
    stop = None
    for i,(states,raw) in enumerate(r["observations"]):
        tick = 30*i
        if stop is not None or tick > 5400 or set(states) != set(ids) or set(raw) != set(hunters):
            raise ValueError("Unpaired or extra poll")
        occupied = [states[k]["hull"] for k in ids]
        if not i and occupied != [r["fixture"]["home"]]*len(hunters)+[r["fixture"]["target"]]:
            raise ValueError("Unexpected start")
        if not movement or occupied != movement[-1][1:]:
            movement.append([tick,*occupied])
        nav = {k:wait.survey.decode(raw[k][0]) for k in hunters}
        frames.append((tick,states,nav,before))
        before = nav
        s = states[crew]
        win = (s["dead"] or s["down"]) and s["lastattacker"] in r["hunters"]
        if win or s["dead"] or all(states[k]["dead"] for k in hunters) or tick==5400:
            stop = tick
        for result, limit in ((r,1800),(r["at90"],5400)):
            if tick==limit or (tick<limit and stop is not None):
                if result["ticks"]!=tick or result["win"] is not win or result["final"]!=states:
                    raise ValueError("Wrong mission outcome or time")
    if stop is None or movement != r["movement"]:
        raise ValueError("Incomplete trial or inconsistent movements")
    return frames


def options(text, visited, attempted):
    result = {}
    for raw in text.split(".") if text else ():
        room, mark, bits = map(int,raw.split("-",2))
        value, = unpack("d",pack("q",bits))
        expected = 1 if room in visited else 2 if room in attempted else 0
        if (room <= 0 or room in result or expected!=mark or not isfinite(value)
                or (value != -1 if not mark else value < 0)):
            raise ValueError("Inconsistent visit or attempt")
        result[room] = (value,mark)
    return result


def trace(row, actor, frames, graph):
    """Events use the controller update index. Only the enclosing poll uses world frames."""
    room = goal = emitted = last = seeks = 0
    visited, attempted, entered = set(), set(), set()
    decisions = []
    stay = None
    if len(row["observations"]) != len(frames):
        raise ValueError("Unpaired observations")
    for (states,raw), (poll,_,nav,_) in zip(row["observations"],frames):
        sample = nav[actor]
        header, payload = raw[actor][1].split(":")
        tick = last
        if sample.ticks < last or sample.seeks < seeks:
            raise ValueError("Backwards controller counters")
        for event in payload.split(";") if payload else ():
            op, index, *fields = event.split(",")
            if not (last < int(index) <= sample.ticks and tick <= int(index)):
                raise ValueError("Unordered controller event")
            tick = int(index)
            emitted += 1
            if op=="r":
                current, = map(int,fields)
                if current==room:
                    raise ValueError("Repeated transition")
                if stay is not None:
                    stay["left"] = tick
                    stay = None
                room = current
                if room:
                    entered.add(room)
                    # This can precede the next decision in the very same controller update.
                    if room==goal and decisions[-1]["move"] and decisions[-1]["arrival"] is None:
                        stay = dict(tick=tick, left=None, sampled=False)
                        decisions[-1]["arrival"] = stay
            elif op=="v":
                if not room or room in visited or fields!=[str(room)]:
                    raise ValueError("Inconsistent first visit")
                visited.add(room)
            elif op=="d":
                seq, source, old, target = map(int,fields[:-1])
                if (seq!=len(decisions)+1 or source!=room or old!=goal or room not in visited):
                    raise ValueError("Unpaired decision")
                if old:
                    attempted.add(old)
                exits = options(fields[-1], visited, attempted)
                goal = min(exits, key=lambda k:(exits[k][0],k), default=0)
                if source in exits or target != goal:
                    raise ValueError("Choice disagrees with hand control")
                fresh = [k for k,(_,mark) in exits.items() if not mark]
                pending = [k for k,(_,mark) in exits.items() if mark==2]
                decisions.append(dict(actor=actor, seq=seq, tick=tick, poll=poll, source=room,
                                      goal=goal, options=fresh, attempted=pending,
                                      seen=goal in entered, known=goal in visited, retry=goal in pending,
                                      mapDiff=sorted(set(graph.get(room,())) ^ exits.keys()),
                                      move=None, arrival=None))
            elif op=="s":
                seq, source, target, number = map(int,fields)
                if (not goal or seq!=len(decisions) or room!=source or goal!=target
                        or decisions[-1]["move"] is not None or not seeks < number <= sample.seeks):
                    raise ValueError("Invalid first movement request")
                decisions[-1]["move"] = dict(tick=tick, poll=poll, number=number,
                                            matched=sample.patrol==sample.issued==goal
                                            and sample.action=="Patrol")
                seeks = number
            else:
                raise ValueError("Unknown controller event")
        if header != f"{len(decisions)},{emitted}":
            raise ValueError("Lost or duplicated event")
        if stay is not None and wait.mobile(states[actor]) and states[actor]["hull"]==room:
            stay["sampled"] = True
        last, seeks = sample.ticks, sample.seeks
    return decisions


def inspect(r, old):
    frames = replay(r, old)
    graph = wait.junction.neighbors(r["fixture"]["layout"])
    hunters = list(map(str,r["hunters"]))
    records = [d for k in hunters for d in trace(r,k,frames,graph)]
    decisions = {(d["poll"],d["actor"]):(d["source"],d["goal"],tuple(d["options"])) for d in records}
    streams = {k:list(wait.readings(frames,k,decisions)) for k in hunters}
    result = first_choice.opening(r["seed"],r["at90"]["win"],graph,streams,decisions)
    return dict(result, old=old["at90"]["win"], ticks=r["at90"]["ticks"], polls=len(frames),
                wall=r["wall"], advance=r["advance"], decisions=records)


def summarize(rows):
    decisions = [d for r in rows for d in r["decisions"]]
    moves = [d for d in decisions if d["move"]]
    arrivals = [d["arrival"] for d in moves if d["arrival"]]
    return dict(polls=sum(r["polls"] for r in rows), decisions=len(decisions), moved=len(moves),
                sameTick=sum(d["move"]["tick"]==d["tick"] for d in moves),
                matched=sum(d["move"]["matched"] for d in moves),
                arrived=len(arrivals), sampled=sum(a["sampled"] for a in arrivals),
                alternatives=sum(len(d["options"])>=2 for d in decisions),
                attempted=sum(bool(d["attempted"]) for d in decisions),
                retry=sum(d["retry"] for d in decisions), seen=sum(d["seen"] for d in decisions),
                known=sum(d["known"] for d in decisions), mapDiff=sum(bool(d["mapDiff"]) for d in decisions),
                windows=Counter(r["status"] for r in rows), changed=sum(r["old"]!=r["won"] for r in rows))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    start = monotonic()
    rows = [inspect(r,old) for r,old in pairs()]
    for r in rows:
        print(json.dumps(r if args.details else {k:v for k,v in r.items() if k!="decisions"}))
    print(json.dumps(summarize(rows)))
    print("seconds",round(monotonic()-start,3))
