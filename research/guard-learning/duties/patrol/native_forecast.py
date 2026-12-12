"""Feed recorded personal observations to the one-stop planner without starting a server."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import continuation, duet, first_fork, onset, reach, readiness, schedule, transit, waypoint_clock

FILE = schedule.FILE.with_name("native-forecast.jsonl")
DIGEST = "ebdc8fad9b6eda4f92d5c2f8b32800cc3fe63f417c0a8e5cdd82d3f07b62463e"
TICKS = (1,120,240,360,480,600,720)


def snapshot(frames,messages,links,ids,actor):
    """Use each latest receipt once. Never fill in a missing message from the other actor."""
    previous = 0
    for tick in TICKS:
        here = ids.index(frames[tick-1].room)
        accepted = [r for r in messages if previous<r[0]<=tick]
        sender = goal = -1
        if accepted:
            _,room,destination = accepted[-1]
            sender = ids.index(room)
            if destination in links[room]:
                goal = ids.index(destination)
        yield [actor,here,sender,goal]
        previous = tick


def inputs():
    graphs = waypoint_clock.graphs()
    panels = {}
    counts = Counter()
    for key,name in zip("AB",reach.LAYOUTS):
        links = onset.links(graphs[name][0])
        ids = sorted(links)
        panels[key] = links,ids,dict(Links=[[ids.index(j) for j in links[i]] for i in ids],Actors=[])
    for batch in transit.cohorts(choices=True):
        for row in batch:
            if row["layoutHash"]!=duet.MAPS[row["key"]]:
                raise ValueError("Different recorded boat")
            links,ids,panel = panels[row["key"]]
            for track in row["tracks"]:
                counts["tracks"]+=1
                frames = duet.frames_of(track)
                inbox = [[],[]]
                for sender,t,room,goal,_ in duet.receipts(track,frames):
                    inbox[1-sender].append((t,room,goal))
                    counts["adjacent" if goal in links[room] else "remote" if goal else "idle"]+=1
                for i,actor in enumerate(frames):
                    values = list(snapshot(actor,inbox[i],links,ids,track["ids"][i]))
                    panel["Actors"].append(values)
    if counts["tracks"]!=96:
        raise ValueError("Expected all 96 paired native segments")
    return [panel for _,_,panel in panels.values()],counts


def review(panels,counts,rows):
    actors = [(p["Links"],a) for p in panels for a in p["Actors"]]
    if len(rows)!=len(actors) or len(rows)!=2*counts["tracks"]:
        raise ValueError("Incomplete native replay")
    counts = counts.copy()
    for (links,samples),outcomes in zip(actors,rows):
        if len(samples)!=len(TICKS) or len(outcomes)!=len(TICKS):
            raise ValueError("Missing poll")
        report = last = -100
        previous = None
        skipped = changed = active = False
        for t,((_,here,source,goal),(old,new,eligible,gap)) in enumerate(zip(samples,outcomes)):
            if previous is not None and here!=previous:
                counts["moves"]+=1
                if here not in links[previous]:
                    skipped = True
                    counts["jumps"]+=1
            if source!=-1:
                report = t
                last = t if goal!=-1 else -100
                counts["used"]+=1
                counts["usedHead"]+=int(goal!=-1)
            fresh = t-last<=2 and len(links[here])>1
            if (old not in links[here] or new not in links[here] or eligible!=int(fresh)
                    or gap!=int(skipped) or not (active or fresh) and old!=new):
                raise ValueError("Invalid exit, hidden message or unusable history")
            active |= fresh
            changed |= old!=new
            counts["samples"]+=1
            counts["eligible"]+=int(fresh)
            counts["different"]+=int(old!=new)
            counts["differentFresh"]+=int(old!=new and fresh)
            counts["fallback"]+=int(skipped and report<0 and len(links[here])>1)
            previous = here
        counts["actorsWithJump"]+=int(skipped)
        counts["actorsWithChange"]+=int(changed)
    return counts


def run(work,panels):
    graph = first_fork.build_maps(work)
    params = continuation.settings(readiness.verified()[0])
    return schedule.run(work,graph,dict(params,Choice="native-forecast",Variant=2,Observations=panels))


def verified(rebuild=False):
    panels,counts = inputs()
    raw = FILE.read_bytes()
    if sha256(json.dumps(panels,separators=(",",":")).encode()+raw).hexdigest()!=DIGEST:
        raise ValueError("Changed native inputs or selected exits")
    if rebuild:
        with TemporaryDirectory() as tmp:
            if run(Path(tmp),panels)!=raw:
                raise ValueError("Changed frozen native replay")
    return review(panels,counts,list(map(json.loads,raw.splitlines())))


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    print(json.dumps(verified(parser.parse_args().rebuild)))
    print("seconds",round(monotonic()-start,3))
