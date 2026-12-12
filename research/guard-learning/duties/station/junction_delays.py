"""Audit which observed navigation delays actually affect a later choice at a junction."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from itertools import groupby
import json
from time import monotonic

from harness import maps
from patrol import crossing, step_height
from patrol.station_draws import mobile
from station import height_regression as height, movement_gaps as gaps, survey
from station.resume import request

SEEDS = (21600,21605,22401,21610,21607,21611)
GOALS = dict(zip(SEEDS,((154,114),(19,320),(19,320),(154,450),(97,42),(126,95))))
ROUTES = (22401,21605,21605,22401)
MAPS = {"deep_close_combat_4":step_height.ORIGINAL,
        "deep_meet_on_the_battleground":"5b55f2705c9aa28e77a5f9b5fe53b943c487fb5412a9a5d1397f55ece17336e8"}
BUILDS = {"credit":"1a449ec5e6e83182f02357eba4f7cedd5b3759f7c742966517c06fcb202faefd",
          "route":"caed6556e15d898298e5a0ca7027efb4b0eb06a01aa7e8937a9fd4a4befc7916"}
DIGESTS = {"credit":"632f48a7dd61ab746eab1eb9e05bb3db37c062db564ad8f428d851d6d0aeb77a",
           "route":"8475197635c93d756b4ec09423c232f6ffc44c287856a31ac0bf8f7e9408332d"}


@lru_cache(None)
def neighbors(layout):
    if sha256((maps.ROOT/(layout+".sub")).read_bytes()).hexdigest()!=MAPS[layout]:
        raise ValueError("Unexpected map revision")
    ids = maps.waypoints(layout,centered=True)[0]
    return {h:[ids[k] for k in links] for h,links in zip(ids,maps.rooms(layout,centered=True))}


def historical(rows):
    results = []
    for row in rows:
        if row["arm"]!="patrol" or "budgets" not in row:
            continue
        polls = list(survey.samples(row))
        events,_ = crossing.events(row)
        graph = neighbors(row["fixture"]["layout"])
        for actor in map(str,row["ids"][:2]):
            def key(i):
                _,s,n,p = polls[i]
                if (not mobile(s[actor]) or actor not in n or n[actor].seeks!=p[actor].seeks):
                    return None
                return s[actor]["hull"]
            for source,items in groupby(range(1,len(polls)),key=key):
                idx = list(items)
                if not source or len(idx)<4 or len(graph.get(source,[]))<2:
                    continue
                heads = [polls[i][2][actor].patrol for i in idx if polls[i][2][actor].patrol not in (0,source)]
                if not heads:
                    continue
                following = next((n[actor].patrol for _,_,n,p in polls[idx[-1]+1:]
                                  if actor in n and request(n[actor],p[actor])),None)
                begin,stop = idx[0]*30,idx[-1]*30
                expired = next((e["at"] for e in events if e["actor"]==int(actor) and e["room"]==source
                                and e["goal"]==heads[0] and begin<=e["at"]<=stop+30),None)
                results.append(dict(seed=row["seed"],actor=row["ids"].index(int(actor)),start=begin,stop=stop,
                                    source=source,goal=heads[0],later=following,expired=expired))
    return results


def check_history(reference):
    selected = [row for row in reference.values() if "budgets" in row]
    if sorted(r["seed"] for r in selected)!=[*range(21600,21616),*range(22400,22416)]:
        raise ValueError("Incomplete comparison set")
    all_runs = historical(selected)
    changed = [q for q in all_runs if q["later"] not in (None,q["goal"]) and q["expired"]]
    if sorted(q["seed"] for q in changed)!=sorted(SEEDS[:3]):
        raise ValueError("Unexpected expired turns")
    for seed in SEEDS:
        if not any(q["seed"]==seed and q["actor"]==0 and (q["source"],q["goal"])==GOALS[seed]
                   and (q in changed if seed in SEEDS[:3] else q["later"]==q["goal"]) for q in all_runs):
            raise ValueError("Unmatched reference segment")
    return dict(n=len(selected),pauses=len(all_runs),expiredChanges=changed)


def validate_timers(trace,mode,branch):
    previous = pause = delayed = 0
    last_seek = None
    for m in trace:
        leg,credit,count,active = m[10:]
        if (leg-previous not in (0,1) or active!=int(mode=="credit") or credit>240
                or count-delayed not in (0,1) or count>delayed and not (active and credit)):
            raise ValueError("Unexpected leg or deferred deadline")
        if leg!=previous:
            pause = 0
        eligible = (m[9]==branch and leg==last_seek and m[3]==gaps.PATROL and m[4]!=0
                    and m[6]==1 and m[7]!=0 and m[8]==m[4])
        if credit!=min(240,pause+int(eligible)):
            raise ValueError("Invalid per-leg pause")
        if m[9]==4:
            last_seek = leg if m[3]==gaps.PATROL else None
        previous,pause,delayed = leg,credit,count


def segment(row,batch):
    trace = gaps.tape(row,0)
    validate_timers(trace,row["mode"],2 if batch=="credit" else 3)
    source,goal = GOALS[row["seed"]]
    start = next((i for i,m in enumerate(trace) if m[9]==4 and m[3]==gaps.PATROL and
                  m[4]==goal and m[5]==source),None)
    result = dict(seed=row["seed"],worker=row["worker"],slot=row["slot"],mode=row["mode"],
                  win=row["end"] in ("wipe","withdraw"),anyDelay=bool(trace[-1][12]),
                  reached=False,deferred=False)
    if start is None:
        return dict(result,status="missing")
    first = trace[start]
    # Native occupancy is sampled on each simulation frame, including frames
    # where the controller never ran. A request from the target follows entry.
    changed = next((m[0] for m in trace[start+1:] if m[9]==4 and m[3]==gaps.PATROL
                    and m[4] not in (0,goal)),None)
    rooms = row["frames"]["rooms"]
    arrival = next((t for t in range(first[0],len(rooms)) if rooms[t][0]==goal),None)
    reached = arrival is not None and (changed is None or arrival<=changed)
    stop = min(x for x in (changed,arrival,len(rooms)-1) if x is not None)
    leg = [m for m in trace[start:] if m[10]==first[10] and m[0]<=stop]
    return dict(result,status="arrived" if reached else "turned" if changed else "ended",reached=reached,
                start=first[0],stop=stop,arrival=arrival,changed=changed,counts=dict(Counter(gaps.EXITS[m[9]] for m in leg)),
                paused=leg[-1][11],deferred=leg[-1][12]>first[12],inSource=sum(a[0]==source for a in rooms[first[0]:stop]))


def unseen(row):
    """Referee-only occupancy, never made available to a controller."""
    data = row["frames"]
    visitors = [i for i in (2,4) if not any(e[2]==i for e in data["visits"])]
    result = []
    for i in visitors:
        states = data["rooms"]
        route = [room for room,_ in groupby(p[i] for p in states)]
        task = dict(seed=row["seed"],slot=i,rooms=sorted(set(route)),changes=len(route)-1,
                    shared=sum(bool(p[i]) and p[i] in (p[0],p[1],p[3]) for p in states))
        if row["seed"]==22401:
            k = str(row["ids"][1])
            choices = [(t,goal) for t,a,_,room,_,_,goal,_ in survey.choices(row)
                       if a==int(k) and room==398]
            requests = [nav[k] for t,s,nav,prev in survey.samples(row) if 0<t<=300 and k in nav
                        and s[k]["hull"]==398 and nav[k].patrol==138 and request(nav[k],prev[k])]
            task.update(choices=choices,attempts=len(requests),
                        noPath=sum(r.path=="unreachable" and not r.node for r in requests))
        result.append(task)
    return result


def report(rows,batch,reference):
    seeds = SEEDS if batch=="credit" else ROUTES
    if [(r["worker"],r["slot"]) for r in rows]!=[(i,j) for i in range(4) for j in range(len(seeds))]:
        raise ValueError("Missing or repeated paired task")
    pairs = defaultdict(dict)
    detail = []
    for row in rows:
        i,j = row["worker"],row["slot"]
        expected = seeds[(j+(i//2)*(len(seeds)//2))%len(seeds)]
        mode = "credit" if (i+j)%2 else "begin"
        if (row["seed"],row["mode"],row["limit"])!=(expected,mode,1800):
            raise ValueError("Wrong paired schedule")
        ref = reference[expected]
        layout = ref["fixture"]["layout"]
        neighbors(layout)
        gaps.validate(row,ref,BUILDS[batch],MAPS[layout])
        part = segment(row,batch)
        pairs[i//2,j][mode] = part
        detail.append(part)
    summary = {}
    for seed in dict.fromkeys(seeds):
        group = summary[seed] = {}
        for mode in ("begin","credit"):
            a = [v for v in detail if v["seed"]==seed and v["mode"]==mode]
            group[mode] = dict(counts=dict(Counter(v["status"] for v in a)),arrivals=sum(v["reached"] for v in a),
                               anyDelay=sum(v["anyDelay"] for v in a),deferred=sum(v["deferred"] for v in a),
                               effective=sum(v["deferred"] and v["reached"] for v in a))
    def delta(k):
        return summary[k]["credit"]["arrivals"]-summary[k]["begin"]["arrivals"]
    if batch=="credit":
        passed = (sum(delta(k)>0 and summary[k]["credit"]["effective"]==2 for k in seeds[:3])>=2
                  and all(delta(k)>=0 for k in seeds[3:]))
    else:
        passed = (sum(delta(k) for k in summary)>=4 and
                  all(delta(k)>=0 and v["credit"]["effective"]>=2 for k,v in summary.items()))
    games = [sum(p[m]["win"] for p in pairs.values()) for m in ("begin","credit")]
    gained,lost = [sum(p[m]["win"] and not p[n]["win"] for p in pairs.values())
                   for m,n in (("credit","begin"),("begin","credit"))]
    result = dict(summary=summary,wins=games,gained=gained,lost=lost,passed=passed,detail=detail)
    if batch=="route":
        result["unseen"] = [unseen(r) for r in rows]
    return result


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--seed",type=int,choices=SEEDS)
    args = p.parse_args()
    start = monotonic()
    ref = height.read()[1]
    print(json.dumps(check_history(ref)))
    for batch,build in BUILDS.items():
        result = report(gaps.read(batch,build,DIGESTS[batch]),batch,ref)
        detail = result.pop("detail")
        missing = result.pop("unseen",[])
        print(batch,json.dumps(result))
        for i,r in enumerate(detail):
            if r["seed"]==args.seed:
                if missing:
                    r["unseen"] = missing[i]
                print(json.dumps(r))
    print(f"Verified in {monotonic()-start:.2f}s")


if __name__=="__main__":
    main()
