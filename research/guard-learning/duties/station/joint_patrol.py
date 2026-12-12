"""Referee-only overlap of fresh adjacent patrol requests, with actual junction alternatives."""
from argparse import ArgumentParser
from collections import Counter
import json
from time import monotonic

from station import path_wait as wait


def follow(streams,index):
    """Measure outcomes only after a decision. Keep incomplete five-second windows visible."""
    visits = [{s.tick for s in stream[index+1:index+11] if s.room==stream[index].goal}
              for stream in streams]
    return dict(first=[min(v,default=None) for v in visits],shared=bool(visits[0]&visits[1]),
                complete=len(streams[0])>index+10)


def observe(row):
    frames = list(wait.survey.samples(row))
    choices = wait.turns(row)
    actors = list(map(str,row["ids"][:2]))
    streams = [list(wait.readings(frames,key,choices)) for key in actors]
    graph = wait.junction.neighbors(row["fixture"]["layout"])
    active = 0
    decisions = []
    seen = set()
    for i,(a,b) in enumerate(zip(*streams)):
        seen.update((a.room,b.room))
        if not all(x.fresh and x.goal in graph.get(x.room,()) for x in (a,b)):
            continue
        active += 1
        # No carry-over of earlier alternatives. The decision must be in the same poll.
        forks = [j for j,(key,x) in enumerate(zip(actors,(a,b))) if (a.tick,key) in choices
                 and len(set(x.options)&set(graph[x.room]))>1]
        if not forks:
            continue
        result = follow(streams,i)
        decisions.append(dict(tick=a.tick,source=[a.room,b.room],goals=[a.goal,b.goal],
                              forks=forks,same=a.goal==b.goal,new=a.goal not in seen and b.goal not in seen,
                              **result))
    return dict(seed=row["seed"],arm=row["arm"],end=row["end"],last=frames[-1][0],
                polls=len(frames)-1,active=active,decisions=decisions)


def summarize(rows):
    turns = [t for r in rows for t in r["decisions"]]
    same = [t for t in turns if t["same"]]
    different = [t for t in turns if not t["same"]]
    new = [t for t in different if t["new"]]
    entries = Counter(sum(v is not None for v in t["first"]) for t in new if t["complete"])
    def reached(t):
        return all(v is not None for v in t["first"])
    def outcomes(horizon):
        return dict(Counter(r["end"] for r in rows if any(
            t["same"] and t["tick"]<=horizon for t in r["decisions"])))
    return dict(n=len(rows),seeds=len({r["seed"] for r in rows}),ends=dict(Counter(r["end"] for r in rows)),
                polls=sum(r["polls"] for r in rows),active=sum(r["active"] for r in rows),
                activeRounds=sum(bool(r["active"]) for r in rows),forks=len(turns),
                forkRounds=sum(bool(r["decisions"]) for r in rows),same=len(same),
                sameRounds=outcomes(1800),byTen=outcomes(600),complete=sum(t["complete"] for t in same),
                together=sum(t["shared"] for t in same),apart=sum(reached(t) and not t["shared"] for t in same),
                different=len(different),bothEntered=sum(reached(t) for t in different),
                bothNew=sum(reached(t) for t in new),newShort=sum(not t["complete"] for t in new),
                newCompleteByEntries=[entries[i] for i in range(3)])


def groups(repeat=False):
    old = [observe(r) for r in wait.second_contact.paired_rows()]
    yield "original",[r for r in old if r["arm"]=="patrol"]
    yield "variants",[r for r in old if r["arm"]!="patrol"]
    yield "check",[observe(r) for r in wait.contact_frames.archive()[0]["new"]]
    if repeat:
        yield "repeats",[observe(r) for r,_ in wait.repeated()]


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--repeat",action="store_true")
    parser.add_argument("--seed",type=int)
    args = parser.parse_args()
    start = monotonic()
    for name,rows in groups(args.repeat):
        print(name,json.dumps(summarize(rows)))
        for r in rows:
            if r["seed"]==args.seed:
                print(json.dumps(r))
    print(f"Verified in {monotonic()-start:.2f}s")
