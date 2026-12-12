"""Replay a local patrol timeout against archived trajectories, without a server."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from time import monotonic

from patrol.station_draws import mobile
from station import contact_frames, height_regression, junction_delays as junction
from station import movement_gaps, second_contact, survey
from station.resume import request

LIMITS = range(1,7)
WINDOW = 10
POLL = 30


@dataclass(frozen=True)
class Reading:
    tick: int
    room: int
    goal: int
    fresh: bool
    path: str
    node: int
    end: int
    options: tuple = ()

    @property
    def failed(self):
        return self.fresh and self.path=="unreachable" and not self.node

    @property
    def ready(self):
        return self.path=="open" and self.node and self.end==self.goal


def turns(row):
    """Time-budget arms make the same direction decision as patrol. Verify that here."""
    enabled = int(row["arm"]=="progress")
    if row["arm"] not in ("patrol","progress","distance","uniform"):
        raise ValueError("Unknown movement arm")
    for i,role in enumerate(second_contact.ROLES[:2]):
        if row["receipts"][role].splitlines()[1]!=f"DDALINE id={row['ids'][i]} enabled={enabled}":
            raise ValueError("Unexpected direction mode")
    decisions = {}
    for t,actor,_,room,_,_,goal,links in survey.choices(row if enabled else dict(row,arm="patrol")):
        # Only the last choice in a half-second bin can match the final request.
        decisions[t,str(actor)] = room,goal,tuple(k for k,_,_ in links)
    return decisions


def readings(frames,actor,decisions):
    pending = None
    for t,state,nav,before in frames:
        room = state[actor]["hull"] if mobile(state[actor]) else 0
        a = nav.get(actor)
        # A Patrol decision can already have yielded to another action by the poll.
        # Carry its unvisited options only to the first matching observed command.
        choice = decisions.get((t,actor))
        if choice:
            pending = t,choice
        if pending and (room!=pending[1][0] or t-pending[0]>=WINDOW*POLL):
            pending = None
        if not room or not a or a.action!="Patrol" or not a.patrol or a.patrol==room:
            yield Reading(t,room,0,False,"none",0,0)
            continue
        options = pending[1][2] if pending and pending[1][1]==a.patrol else ()
        pending = None
        fresh = actor in before and request(a,before[actor])
        yield Reading(t,room,a.patrol,fresh,a.path,a.node,a.end_room,options)


def windows(stream):
    """One window per continuous command. A later request cannot restart the clock."""
    active = []
    options = ()
    prev = None
    for r in stream:
        if prev and r.tick!=prev.tick+POLL:
            raise ValueError("Gap in the polling clock")
        if not prev or (prev.room,prev.goal)!=(r.room,r.goal) or r.options:
            if active:
                yield active,options,len(active)<WINDOW and r.room==prev.goal
            active,options = [],r.options
        if r.goal and len(active)<WINDOW and (active or r.fresh):
            active.append(r)
        prev = r
    if active:
        yield active,options,False


def triggers(series,arrived):
    """The prefix selects the trigger. The remaining readings label it only afterwards."""
    run = 0
    fired = set()
    for i,r in enumerate(series):
        run = run+1 if r.failed else 0
        if run not in LIMITS or run in fired:
            continue
        fired.add(run)
        later = series[i+1:]
        ready = any(s.ready for s in later)
        node = any(s.node for s in later)
        if arrived or ready:
            label = "early"
        elif node:
            label = "node"
        elif len(series)==WINDOW:
            label = "wait"
        else:
            label = "short"
        yield dict(count=run,at=r.tick,label=label,ready=ready,arrived=arrived,node=node,
                   left=series[-1].tick-r.tick,prior=any(s.ready for s in series[:i]))


def inspect(row):
    rooms = junction.neighbors(row["fixture"]["layout"])
    frames = list(survey.samples(row))
    decisions = turns(row)
    for role,actor in enumerate(map(str,row["ids"][:2])):
        for series,opts,arrived in windows(readings(frames,actor,decisions)):
            first = series[0]
            exits = rooms.get(first.room,())
            kind = "indirect" if first.goal not in exits else "multi" if len(exits)>1 else "single"
            yield dict(seed=row["seed"],arm=row["arm"],role=role,start=first.tick,
                       layout=row["fixture"]["layout"],source=first.room,goal=first.goal,
                       kind=kind,options=opts,readings=len(series),hits=list(triggers(series,arrived)))


def hits(legs,count,kind=None):
    for leg in legs:
        if kind and kind!=leg["kind"] and not (kind=="choice" and leg["kind"]=="multi"
                                               and len(leg["options"])>1):
            continue
        for hit in leg["hits"]:
            if hit["count"]==count:
                yield {k:v for k,v in leg.items() if k!="hits"} | hit


def edge(r):
    return r["layout"],min(r["source"],r["goal"]),max(r["source"],r["goal"])


def score(records):
    records = list(records)
    labels = Counter(r["label"] for r in records)
    wait = [r for r in records if r["label"]=="wait"]
    return dict(n=len(records),early=labels["early"],wait=len(wait),short=labels["short"],
                nodeOnly=labels["node"],arrived=sum(r["arrived"] for r in records),
                anyNode=sum(r["node"] for r in records),prior=sum(r["prior"] for r in records),
                seeds=sorted({r["seed"] for r in wait}),edges=len({edge(r) for r in wait}),
                ticks=sum(r["left"] for r in wait))


def select(legs):
    for k in LIMITS[1:]:
        s = score(hits(legs,k,"choice"))
        if not s["early"] and len(s["seeds"])>=2:
            return k


def choices_at_turn(row):
    """Sensitivity check from the decision poll, including interruptions of the same leg."""
    frames = list(survey.samples(row))
    decisions = turns(row)
    for role,actor in enumerate(map(str,row["ids"][:2])):
        stream = list(readings(frames,actor,decisions))
        for (tick,key),(source,goal,opts) in decisions.items():
            if key!=actor or len(opts)<2:
                continue
            samples = []
            arrived = False
            for r in stream[tick//POLL:tick//POLL+WINDOW]:
                if r.room==goal:
                    arrived = True
                    break
                if (r.room!=source or r.goal not in (0,goal)
                        or r.tick!=tick and (r.tick,key) in decisions):
                    break
                samples.append(r)
            exits = junction.neighbors(row["fixture"]["layout"]).get(source,())
            yield dict(seed=row["seed"],arm=row["arm"],role=role,start=tick,
                       layout=row["fixture"]["layout"],source=source,goal=goal,
                       options=opts,native=goal in exits and len(set(opts)&set(exits))>=2,
                       readings=len(samples),hits=list(triggers(samples,arrived)))


def verify_frames(row,role,legs):
    """Can we verify the failed requests between successive polls on this actor's tape?"""
    records = movement_gaps.tape(row,role)
    bins = defaultdict(list)
    for m in records:
        bins[(m[0]+POLL-1)//POLL*POLL].append(m)
    stop = min(600,row["trace"][-1][0]) if role==1 else row["trace"][-1][0]
    for leg in legs:
        if leg["role"]!=role:
            continue
        for hit in leg["hits"]:
            t = hit["at"]
            if t>stop:
                continue
            lo = t-(hit["count"]-1)*POLL
            def matches(m):
                return (m[3]==movement_gaps.PATROL and m[5]==leg["source"] and
                        m[4]==leg["goal"] and m[9]==4)
            def failed(m):
                return m[6]==2 and not m[7]
            matched = [[m for m in bins[u] if matches(m)] for u in range(lo,t+1,POLL)]
            interval = [m for u in range(lo+POLL,t+1,POLL) for m in bins[u]]
            yield dict(count=hit["count"],verified=all(v and failed(v[-1]) for v in matched),
                       changed=any(not matches(m) for m in interval),
                       recovered=any(matches(m) and m[6]==1 and m[7] and m[8]==leg["goal"]
                                     for m in interval))


def repeated():
    """Original layouts only. Never include the modified-height controls in replication."""
    height,reference,_ = height_regression.read()
    height_regression.evaluate(height,reference)
    steps = movement_gaps.read()
    movement_gaps.report(steps,reference)
    for rows,role in ((height,None),(steps,1)):
        for r in rows:
            if r["worker"] in (0,3):
                yield r,role
    for batch,build in junction.BUILDS.items():
        rows = movement_gaps.read(batch,build,junction.DIGESTS[batch])
        junction.report(rows,batch,reference)
        for r in rows:
            yield r,0


def audit(rows):
    commands,decisions,checks = [],[],[]
    rounds = 0
    for row,role in rows:
        legs = list(inspect(row))
        commands.extend(legs)
        decisions.extend(choices_at_turn(row))
        if role is not None:
            checks.extend(verify_frames(row,role,legs))
        rounds += 1
    return rounds,commands,decisions,checks


def summarize(data):
    rounds,legs,turns,checks = data
    counts = {kind:[score(hits(legs,k,kind)) for k in LIMITS]
              for kind in ("multi","single","indirect","choice")}
    both = [r for r in turns if r["native"]]
    frames = []
    for k in LIMITS:
        group = [r for r in checks if r["count"]==k]
        frames.append(dict(n=len(group),**{key:sum(r[key] for r in group)
                                            for key in ("verified","changed","recovered")}))
    return dict(rounds=rounds,commands=dict(Counter(r["kind"] for r in legs)),
                counts=counts,decisions=len(turns),adjacent=len(both),
                fromChoice=[score(hits(both,k)) for k in LIMITS],frames=frames)


def scope():
    """Count possible junctions, keeping old transfer scores separate from path evidence."""
    from zipfile import ZipFile
    from patrol import first_fork, shared_departure
    from station.connectivity import snapshot_maps
    with ZipFile(second_contact.STATION) as archive:
        graphs = snapshot_maps([json.loads(line) for key in ("network","calibration")
                                for line in archive.read(key+".jsonl").splitlines()])
    groups = {}
    for name,layouts in first_fork.SETS.items():
        rooms = [r for layout in layouts for r in graphs[layout]]
        groups[name] = dict(maps=len(layouts),rooms=len(rooms),multi=sum(len(r)>1 for r in rooms))
    transfer = shared_departure.verified()["transfer"]
    radio = {k:dict(n=t["radio"]["n"],full=t["radio"]["hits"][2],next=t["radio"]["hits"][3],
                    passed=t["passed"]) for k,t in transfer.items()}
    return dict(topology=groups,previousSharedDeparture=radio)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int)
    parser.add_argument("--old",action="store_true",help="Only screen the original 80 rounds")
    parser.add_argument("--repeat",action="store_true",help="Also verify original-layout repeats")
    parser.add_argument("--maps",action="store_true",help="Check map coverage and prior transfer controls")
    parser.add_argument("--json",action="store_true")
    args = parser.parse_args()
    if args.old and args.repeat:
        parser.error("Cannot include repeats in the development screen")
    start = monotonic()
    old = audit((r,None) for r in second_contact.paired_rows())
    k = select(old[1])
    print("Selected",k)
    groups = {"old":old}
    if not args.old:
        groups["check"] = audit((r,None) for r in contact_frames.archive()[0]["new"])
    if args.repeat:
        groups["repeat"] = audit(repeated())
    for name,data in groups.items():
        report = summarize(data)
        if args.json:
            print(name,json.dumps(report))
        else:
            print(name,report["rounds"],report["commands"],"choices",report["adjacent"],"/",report["decisions"])
            print("polls 1..6 (triggers, early, waited, censored, node only, waiting seeds, ticks left)")
            for label,rows in list(report["counts"].items())+[("from choice",report["fromChoice"])]:
                print(label,[(r["n"],r["early"],r["wait"],r["short"],r["nodeOnly"],
                              len(r["seeds"]),r["ticks"]) for r in rows])
            if data[3]:
                print("Frame checks",report["frames"])
        if args.seed is not None:
            for source,legs in zip(("command","choice"),data[1:3]):
                for leg in legs:
                    if leg["seed"]==args.seed and leg["hits"]:
                        print(source,json.dumps(leg))
    if args.maps:
        print("Existing graphs and reference scores only",json.dumps(scope()))
    print(f"Verified in {monotonic()-start:.2f}s")


if __name__=="__main__":
    main()
