"""Audit the two-actor native exit choices, their arrivals and the cost of collecting them."""
from argparse import ArgumentParser
from collections import Counter
import json
from math import isfinite
import re
from statistics import median
from time import monotonic
from zipfile import ZipFile

from patrol import dawn, duet

ARCHIVE = duet.ROOT/"archives/patrol-projection-native.zip"
BUILD = "905020c2391dd7e5b9c25ddd2d439dd24a2715bd8a4c4851c1cee7cb98cd7e4a"
ARMS = ("base","repeat","project","fast")
PHASES = ("load","empty","ready","initial","release","run","final","returnData","ending")


def protocol():
    for i in range(4):
        for j in range(4):
            rotation = (4*i+j)%3
            order = ARMS[1:]
            for k,mode in enumerate(("base",*order[rotation:],*order[:rotation])):
                yield i,4*j+k,23700+4*i+j,(i+j)%4,mode


def delays(track,home,reference):
    raw = track["timing"]
    initial = dawn.TIMING.fullmatch(raw.partition(" sort=")[0])
    sort = re.fullmatch(r"(\d+),(\d+) applied=(\d+),(\d+)",raw.partition(" sort=")[2])
    if not initial or not sort:
        raise ValueError("Missing release timers")
    first,second,x,y,a,b,location = map(int,initial.groups())
    s,t,u,v = map(int,sort.groups())
    for bits in (x,y,a,b,s,t,u,v):
        dawn.delay(bits)
    if ([first,second]!=track["ids"] or location!=home or
            (a,b,u,v)!=((x,y,s,t) if reference is None else reference)):
        raise ValueError("Different initial delays or actor pair")
    return a,b,u,v


def phases(row,track):
    timing = dict(track["phase"],wall=row["wall"],load=row["load"],empty=row["empty"],ending=row["ending"])
    if (set(timing)!=set(PHASES)|{"step","reads","wall"} or
            any(not isfinite(v) or v<=0 for v in timing.values()) or
            abs(timing["returnData"]-track["packed"])>1e-8 or
            not 0<=timing["run"]-timing["step"]-timing["reads"]<.05 or
            not 0<=timing["wall"]-sum(timing[k] for k in PHASES)<.1):
        raise ValueError("Missing or duplicated phase time")
    return timing


def decisions(track,frames,actor,graph):
    ident = track["ids"][actor]
    received = [r for r in track["messages"] if r[2]==ident and r[7]>r[6]]
    choices = track["decisions"][actor]
    if not choices or choices[0][0]!=2:
        raise ValueError("Delayed release or missing first choice")
    prior = skipped = 0
    for record in choices:
        tick,t,here,at,source,goal,n,eligible,old,projected,selected,gap,degree = record
        if not (prior<tick<=720 and t==tick//120 and here in graph and
                gap in (0,1) and gap>=skipped and degree==len(graph[here])):
            raise ValueError("Unexpected personal decision clock or graph")
        frame = frames[actor][tick-1]
        if (frame.room!=here or not frame.patrol or frame.goal!=selected or
                selected!=(projected if track["arm"]=="project" else old) or
                old not in graph[here] or projected not in graph[here]):
            raise ValueError("Choice did not become the recorded adjacent goal")
        # A message accepted in this frame can follow the receiver's decision.
        if not frames[actor][tick-2].received<=n<=frame.received:
            raise ValueError("Decision used a future or missing receipt")
        expected = (-1,0,0)
        if n:
            message = received[n-1]
            room,target = message[3:5]
            expected = (message[0],room,target if target in graph[room] else 0)
        if (at,source,goal)!=expected:
            raise ValueError("Report does not match the last acceptance")
        if (eligible!=int(degree>1 and goal!=0 and 0<=t-at//120<=2) or
                old!=projected and not eligible):
            raise ValueError("Changed without a recent usable next stop")
        skipped,prior = gap,tick


def outcomes(frames,choices,i):
    """Separate reaching the room before the next choice from uninterrupted arrival."""
    actor = frames[i]
    for k,entry in enumerate(choices):
        tick,goal = entry[0],entry[10]
        if entry[8]==entry[9]:
            continue
        until = choices[k+1][0] if k+1<len(choices) else len(actor)
        reached = interruption = via = None
        for f in actor[tick-1:until]:
            if f.goal!=goal or not f.patrol:
                break
            path = f.path.changes(f.room,goal)
            if path:
                via = path
                break
        reason = "replanned" if k+1<len(choices) else "censored"
        for t in range(tick+1,until+1):
            f = actor[t-1]
            if f.room==goal:
                reached = t
                reason = "arrived" if interruption is None else "afterInterruption"
                break
            if interruption is None and t<until and (not f.patrol or f.goal!=goal):
                reason = "interrupted"
                interruption = t
        new = bool(reached and all(f.room!=goal for a in frames for f in a[:reached-1]))
        yield dict(actor=i,tick=tick,source=entry[2],old=entry[8],proposed=entry[9],
                   selected=goal,result=reason,arrived=reached,new=new,until=until,via=via,
                   interrupted=interruption)


def track_result(track,home,mode,reference):
    arm = "project" if mode=="project" else "head"
    stride = 60 if mode=="fast" else 30
    a,b = track["ids"]
    if (a==b or track["arm"]!=arm or track["rooms"]!=[home,home] or track["stride"]!=stride
            or track["assignment"]!=f"DDASPLIT receiver={a} sender={b} mode={arm}"
            or track["offband"] or track["changes"]!=["none","none"] or track["pages"]<1
            or abs(track["stop"]-track["start"]-12)>=.004 or len(track["decisions"])!=2):
        raise ValueError("Wrong experiment arm, length or spawn")
    timers = delays(track,home,reference)
    frames = duet.frames_of(track,stride=stride)
    messages = duet.receipts(track,frames)
    graph = {r[0]:set(r[1:]) for r in track["graph"]}
    if (len(graph)!=len(track["graph"]) or any(len(r)!=len(graph[r[0]])+1 for r in track["graph"]) or
            any(i==j or i not in graph[j] for i in graph for j in graph[i])):
        raise ValueError("Invalid native hull links")
    for state in ("initial","final"):
        if len(track[state])!=2 or len({r["channel"] for r in track[state]})!=1:
            raise ValueError("Changed radio channels")
    for i,actor in enumerate(frames):
        start,first = track["initial"][i],actor[0]
        if (start["room"]!=home or start["received"] or start["sent"] or start["route"]!=6
                or f"after={home} " not in track["spawns"][i] or "role=hunter " not in track["duties"][i]
                or first.room!=home or first.patrol or first.goal or first.received or first.path.state):
            raise ValueError("Unverified initial placement or activity")
        decisions(track,frames,i,graph)
    events = [v for i,choices in enumerate(track["decisions"]) for v in outcomes(frames,choices,i)]
    covered = set().union(*(duet.covered(duet.visits(a,home)) for a in frames))
    choices = [x for actor in track["decisions"] for x in actor]
    return dict(home=home,covered=sorted(covered),first=[a[0][10] for a in track["decisions"]],
                messages=len(messages),decisions=len(choices),eligible=sum(x[7] for x in choices),
                skipped=sum(x[11] for x in choices),events=sorted(events,key=lambda e:(e["tick"],e["actor"]))),timers


def check(row,job,reference):
    worker,slot,seed,k,mode = job
    if ([row[p] for p in ("worker","slot","seed","mode")]!=[worker,slot,seed,mode] or
            bool(row["resets"]) or len(row["tracks"])!=1):
        raise ValueError("Incomplete or reordered loading sequence")
    duet.check_scene(row,BUILD,k)
    track = row["tracks"][0]
    result,timers = track_result(track,duet.STARTS[k][1],mode,reference)
    result.update(seed=seed,mode=mode,key=row["key"],times=phases(row,track))
    return result,timers


def summarize(cases):
    by_arm = {arm:[g[arm] for g in cases] for arm in ARMS}
    report = {}
    for arm,group in by_arm.items():
        events = [e for r in group for e in r["events"]]
        counts = Counter(e["result"] for e in events)
        first = [r["events"][0] for r in group if r["events"]]
        scores = [len(r["covered"]) for r in group]
        gains = [s-len(r["covered"]) for r,s in zip(by_arm["base"],scores)]
        times = {key:[r["times"][key] for r in group] for key in group[0]["times"]}
        report[arm] = dict(coverage=sum(scores),cases=scores,
            sameFirst=sum(r["first"]==s["first"] for r,s in zip(by_arm["base"],group)),
            sameSet=sum(r["covered"]==s["covered"] for r,s in zip(by_arm["base"],group)),
            totalDeviation=sum(map(abs,gains)),
            mapGain={key:sum(d for d,r in zip(gains,group) if r["key"]==key) for key in "AB"},
            better=sum(d>0 for d in gains),worse=sum(d<0 for d in gains),
            activeGain=sum(d>0 and bool(r["events"]) for d,r in zip(gains,group)),
            decisions=sum(r["decisions"] for r in group),eligible=sum(r["eligible"] for r in group),
            changed=len(events),changedCases=len(first),outcomes=dict(counts),fresh=sum(e["new"] for e in events),
            firstOutcomes=dict(Counter(e["result"] for e in first)),firstFresh=sum(e["new"] for e in first),
            median={k:median(v) for k,v in times.items()},seconds={k:sum(v) for k,v in times.items()})
    project,base,repeat,fast = (report[k] for k in ("project","base","repeat","fast"))
    passed = (project["coverage"]>=base["coverage"]+8 and project["coverage"]>repeat["coverage"]
              and min(project["mapGain"].values())>=0 and project["activeGain"]>=4
              and project["outcomes"].get("arrived",0)>0)
    speed = {}
    for key in ("run","reads","step","wall"):
        gains = [g["repeat"]["times"][key]-g["fast"]["times"][key] for g in cases]
        speed[key] = dict(total=sum(gains),median=median(gains),better=sum(v>0 for v in gains))
    speed["usable"] = (speed["run"]["total"]>0 and speed["wall"]["total"]>0
                       and fast["totalDeviation"]<=repeat["totalDeviation"]
                       and fast["sameSet"]>=repeat["sameSet"])
    phases = {k:sum(r["seconds"][k] for r in report.values()) for k in (*PHASES,"wall")}
    blocks = []
    for offset in range(4):
        sample = [v["times"] for group in cases[offset::4] for v in group.values()]
        blocks.append({k:median(r[k] for r in sample) for k in ("load","ending","wall")})
    return dict(passed=passed,arms=report,phases=phases,speed=speed,blocks=blocks)


def analyze(rows):
    jobs = list(protocol())
    if len(rows)!=len(jobs):
        raise ValueError("Missing paired round")
    cases = {}
    reference = {}
    graphs = {}
    for row,job in zip(rows,jobs):
        _,_,seed,_,mode = job
        result,timers = check(row,job,reference.get(seed))
        graph = row["tracks"][0]["graph"]
        if graphs.setdefault(seed,graph)!=graph:
            raise ValueError("Different native graph within a paired opening")
        reference[seed] = timers
        cases.setdefault(seed,{})[mode] = result
    return summarize(list(cases.values())),cases


def paths(cases):
    """Compare with the stable ship graph only after the run, never to pick an exit."""
    from patrol import onset, reach, waypoint_clock
    common = waypoint_clock.graphs()
    result = {}
    for key,name in zip("AB",reach.LAYOUTS):
        links = onset.links(common[name][0])
        stats = Counter()
        indirect = []
        for seed,group in cases.items():
            row = group["project"]
            if row["key"]!=key:
                continue
            for e in row["events"]:
                path = e["via"]
                kind = "none" if not path else "direct" if len(path)==1 else "indirect"
                stats[kind]+=1
                stats[kind+"Arrived"]+=int(e["arrived"] is not None)
                if kind=="indirect":
                    stable = e["selected"] in links[e["source"]]
                    indirect.append(dict(seed=seed,tick=e["tick"],source=e["source"],path=path,
                                         fixedEdge=stable,result=e["result"]))
        result[key] = dict(counts=dict(stats),indirect=indirect)
    return result


def replay():
    with ZipFile(ARCHIVE) as z:
        duet.verify_archive(z,{"forecast":BUILD})
        summary,cases = analyze(list(map(json.loads,z.open("forecast.jsonl"))))
        if json.loads(z.read("forecast-report.json"))!=summary:
            raise ValueError("Changed projection report")
        return summary,cases


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--seed",type=int,choices=range(23700,23716))
    options.add_argument("--paths",action="store_true")
    args = parser.parse_args()
    start = monotonic()
    report,cases = replay()
    print(json.dumps(paths(cases) if args.paths else cases[args.seed] if args.seed is not None else report))
    print("seconds",round(monotonic()-start,3))
