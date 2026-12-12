"""Reconcile paired patrol choices with subsequent requests, deadlines and actual entries."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from time import monotonic

from patrol import crossing
from station import joint_patrol, path_wait as wait


def state(sample,key,goal):
    _,actors,nav,previous = sample
    if not wait.mobile(actors[key]):
        return "inactive"
    if key not in nav or key not in previous:
        raise ValueError("Missing active patrol sample")
    a = nav[key]
    if a.action!="Patrol":
        return "other"
    if a.patrol and a.patrol!=goal:
        return "changed"
    if a.seeks==previous[key].seeks:
        return "silent"
    if not wait.request(a,previous[key]):
        return "unmatched"
    if a.path=="open" and a.node and a.end_room==goal:
        return "ready"
    if a.path=="unreachable" and not a.node:
        return "unreachable"
    return "pending"


MATCHED = ("ready","unreachable","pending")


def follow(frames,key,goal,start):
    """Do not stop measuring visits when control changes. The command history is separate."""
    i = start//30
    samples = frames[i:i+21]
    if not samples or any(p[0]!=start+30*j for j,p in enumerate(samples)):
        raise ValueError("Missing follow-up poll")
    def room(s):
        a = s[1][key]
        return a["hull"] if wait.mobile(a) else 0
    first = next((p[0] for p in samples[1:] if room(p)==goal),None)
    through = [p for p in samples[:11] if first is None or p[0]<first]
    values = [state(p,key,goal) for p in through]
    if not values or values[0] not in MATCHED:
        raise ValueError("Not an active request at the joint decision")
    change = next((j for j,v in enumerate(values) if v not in MATCHED),None)
    if change is None:
        reason = "open" if "ready" in values else "noPath" if "unreachable" in values else "unresolved"
    else:
        reason = values[change]
    stop = through[change][0] if change is not None else None
    actions = {p[0]:p[2][key].action for p,v in zip(through,values) if v=="other"}
    previous = frames[i-1][2].get(key) if i else None
    ongoing = bool(previous and previous.action=="Patrol" and previous.patrol==goal
                   and room(frames[i-1])==room(samples[0]))
    return dict(first=first,ten=len(samples)==21,initial=values[0],ongoing=ongoing,reason=reason,breakAt=stop,
                action=actions.get(stop),counts=dict(Counter(values)),
                changed=next((p[0] for p,v in zip(through,values) if v=="changed"),None),
                silent=[p[0] for p,v in zip(through,values) if v=="silent"],
                otherRoom=next((room(p) for p in through if room(p) not in (0,room(samples[0]))),None))


def frame_check(rooms,frames,start,goals):
    if rooms is None:
        return None
    stop = min(start+600,frames[-1][0])
    if len(rooms)!=frames[-1][0]+1:
        raise ValueError("Wrong number of observed frames")
    first = [next((t for t in range(start+1,stop+1) if rooms[t][role]==goal),None)
             for role,goal in enumerate(goals)]
    return dict(first=first,new=not any(goal in r[:2] for r in rooms[:start+1] for goal in goals))


def team_visits(rooms,stride,start,role,goal):
    """Count the other patrol and the ordinary resident separately. Exclude both visitor slots."""
    i = start//stride
    def first(slot):
        return next((t*stride for t in range(i+1,min(len(rooms),i+600//stride+1))
                     if rooms[t][slot]==goal),None)
    return dict(peer=first(1-role),ordinary=first(3),prior=any(r[3]==goal for r in rooms[:i+1]))


def inspect(row,recorded=None):
    polls = list(wait.survey.samples(row))
    ids = list(map(str,row["ids"]))
    sampled = [wait.contact_frames.active_rooms(ids,p[1]) for p in polls]
    rooms = row.get("frames",{}).get("rooms")
    deadlines = crossing.events(row)[0] if "budgets" in row else None
    tape = wait.movement_gaps.tape(row,recorded) if recorded is not None else None
    for d in joint_patrol.observe(row)["decisions"]:
        if d["same"] or not d["new"]:
            continue
        start = d["tick"]
        if (start+300<=polls[-1][0])!=d["complete"]:
            raise ValueError("Lost follow-up")
        exact = frame_check(rooms,polls,start,d["goals"])
        legs = []
        for role,goal in enumerate(d["goals"]):
            actor = row["ids"][role]
            key = str(actor)
            r = follow(polls,key,goal,start)
            hit = r["first"] is not None and r["first"]<=start+300
            if (r["first"] if hit else None)!=d["first"][role]:
                raise ValueError("Different arrival from original survey")
            native = exact["first"][role] if exact else None
            if exact and r["first"] is not None and (native is None or native>r["first"]):
                raise ValueError("First sampled entry missing from native clock")
            due = None if deadlines is None else [
                e for e in deadlines if e["actor"]==actor and e["goal"]==goal and
                start<e["at"]<=start+300 and (r["first"] is None or e["at"]<r["first"])]
            handover = None
            if role==recorded:
                stop = min(600,polls[-1][0]) if role==1 else polls[-1][0]
                handover = {t:dict(Counter(wait.movement_gaps.EXITS[m[9]] for m in tape if t-30<m[0]<=t))
                            for t in r["silent"] if t<=stop}
            team = team_visits(sampled,30,start,role,goal)
            actual = team_visits(rooms,1,start,role,goal) if exact else None
            legs.append(dict(role=role,source=d["source"][role],goal=goal,fork=role in d["forks"],
                             team=team,actualTeam=actual,
                             hit=hit,native=native,due=due,handover=handover,**r))
        yield dict(seed=row["seed"],arm=row["arm"],end=row["end"],worker=row["worker"],slot=row.get("slot"),build=row["build"],
                   mode=row.get("mode"),layout=row["fixture"]["layout"],tick=start,
                   complete=d["complete"],exact=exact,legs=legs)


def failed(events):
    for d in events:
        if d["complete"]:
            for r in d["legs"]:
                if not r["hit"]:
                    yield d,r


def trial(d):
    return d["seed"],d["arm"],d["build"],d["worker"],d["slot"],d["mode"],d["layout"]


def route(d,r):
    return d["seed"],r["role"],r["source"],r["goal"]


def team_summary(missed,key):
    def during(d,r,member,limit):
        t = r[key][member]
        return t is not None and t<=d["tick"]+limit
    def any_visit(d,r,limit):
        return any(during(d,r,who,limit) for who in ("peer","ordinary"))
    return dict(prior=sum(r[key]["prior"] for d,r in missed),
                peer=sum(during(d,r,"peer",300) for d,r in missed),
                ordinary=sum(during(d,r,"ordinary",300) for d,r in missed),
                covered=sum(any_visit(d,r,300) for d,r in missed),
                byTen=sum(r["ten"] and any_visit(d,r,600) for d,r in missed),
                ten=sum(r["ten"] for d,r in missed))


def summarize(events):
    full = [d for d in events if d["complete"]]
    missed = list(failed(full))
    legs = [r for d in full for r in d["legs"]]
    exact = [d for d in full if d["exact"]]
    def group(rows):
        return [sum(r["hit"] for r in rows),len(rows)]
    def exact_hits(d):
        return sum(t is not None and t<=d["tick"]+300 for t in d["exact"]["first"])
    exact_new = [d for d in exact if d["exact"]["new"]]
    native_missed = [(d,r) for d,r in failed(exact_new) if r["native"] is None or r["native"]>d["tick"]+300]
    by_route = defaultdict(list)
    for d in full:
        for r in d["legs"]:
            by_route[trial(d),route(d,r)].append(r["hit"])
    route_misses = sum(not any(hits) for hits in by_route.values())
    silent = [counts for _,r in missed for counts in (r["handover"] or {}).values()]
    return dict(full=len(full),short=len(events)-len(full),
                entries=[sum(sum(r["hit"] for r in d["legs"])==n for d in full) for n in range(3)],
                failed=sum(not all(r["hit"] for r in d["legs"]) for d in full),
                rounds=len({trial(d) for d in full}),failedRounds=len({trial(d) for d,_ in missed}),
                routes=len(by_route),never=route_misses,mixed=sum(any(v) and not all(v) for v in by_route.values()),
                seeds=sorted({d["seed"] for d,_ in missed}),misses=len(missed),
                reason=dict(Counter(r["reason"] for _,r in missed)),
                listen=sum(r["action"]=="Listen" for _,r in missed),
                present=dict(Counter(k for _,r in missed for k in r["counts"])),
                bothPaths=sum({"ready","unreachable"}<=r["counts"].keys() for _,r in missed),
                late=sum(r["first"] is not None for _,r in missed),ten=sum(r["ten"] for _,r in missed),
                lateTen=sum(r["ten"] and r["first"] is not None for _,r in missed),
                rerouted=sum(bool(r["changed"]) for _,r in missed if r["due"] is not None),
                timed=sum(any(e["at"]==r["changed"] for e in r["due"] or []) for _,r in missed),
                byFork=[group([r for r in legs if r["fork"]==f]) for f in (False,True)],
                byOngoing=[group([r for r in legs if r["ongoing"]==f]) for f in (False,True)],
                byPath={p:group([r for r in legs if r["initial"]==p]) for p in MATCHED},
                exact=len(exact),prior=len(exact)-len(exact_new),
                missedEntries=sum(exact_hits(d)-sum(r["hit"] for r in d["legs"]) for d in exact),
                nativeBoth=sum(exact_hits(d)==2 for d in exact_new),
                nativeMisses=dict(Counter(r["reason"] for _,r in native_missed)),
                team=team_summary(missed,"team"),nativeTeam=team_summary(native_missed,"actualTeam") if exact else None,
                handover=len(silent),calls=dict(sum((Counter(c) for c in silent),Counter())))


def recurrence(reference,repeats,available):
    original = defaultdict(set)
    for d,r in failed(reference):
        original[route(d,r)].add(r["reason"])
    matched = defaultdict(list)
    for d in repeats:
        if not d["complete"]:
            continue
        for r in d["legs"]:
            if route(d,r) in original:
                matched[route(d,r)].append((trial(d),r))
    results = []
    for k,group in sorted(matched.items()):
        results.append(dict(key=k,previous=sorted(original[k]),rounds=len({t for t,r in group}),
                            enteredRounds=len({t for t,r in group if r["hit"]}),
                            success=sum(r["hit"] for t,r in group),
                            reasons=dict(Counter(r["reason"] for t,r in group if not r["hit"]))))
    return dict(routes=len(original),available=sorted(available),eligible=sum(k[0] in available for k in original),
                noDecision=sorted(set(available)-{d["seed"] for d in repeats if d["complete"]}),matched=results)


def batches():
    rows = list(wait.second_contact.paired_rows())
    for name,group in (("old",[r for r in rows if r["arm"]=="patrol"]),
                       ("check",wait.contact_frames.archive()[0]["new"]),
                       ("variants",[r for r in rows if r["arm"]!="patrol"])):
        yield name,[d for r in group for d in inspect(r)]


def repeat_check(groups):
    rows = list(wait.repeated())
    events = [d for r,role in rows for d in inspect(r,role)]
    check = recurrence(groups["old"]+groups["check"],events,{r["seed"] for r,_ in rows})
    return events,check


def last_forks(rows):
    """Count openings with an actual logged alternative, regardless of the other patrol."""
    counts = defaultdict(Counter)
    for row in rows:
        p = list(wait.survey.samples(row))
        choices = wait.turns(row)
        graph = wait.junction.neighbors(row["fixture"]["layout"])
        ticks = [s.tick for actor in map(str,row["ids"][:2]) for s in wait.readings(p,actor,choices)
                 if s.fresh and (s.tick,actor) in choices and s.goal in graph.get(s.room,())
                 and len(set(s.options)&set(graph[s.room]))>=2]
        result = counts[row["end"]]
        result["rounds"] += 1
        result["observed"] += bool(ticks)
        result["someFive"] += bool(ticks) and min(ticks)+300<=p[-1][0]
        result["lastFive"] += bool(ticks) and max(ticks)+300<=p[-1][0]
    return dict(counts)


def comparisons(groups):
    """Pair the same original start, time and both directed requests, before reading outcomes."""
    def key(d):
        return d["seed"],d["tick"],tuple((r["source"],r["goal"]) for r in d["legs"])
    def hits(d):
        return sum(r["hit"] for r in d["legs"])
    old = {key(d):d for d in groups["old"] if d["complete"]}
    for arm in ("progress","distance","uniform"):
        pairs = [(old[key(v)],v) for v in groups["variants"]
                 if v["arm"]==arm and v["complete"] and key(v) in old]
        if len({key(a) for a,_ in pairs})!=len(pairs):
            raise ValueError("Duplicate paired decision")
        changed = sorted((a["seed"],a["tick"],hits(a),hits(b),a["end"],b["end"])
                         for a,b in pairs if hits(a)!=hits(b))
        yield dict(arm=arm,pairs=len(pairs),openings=len({a["seed"] for a,b in pairs}),changed=changed)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int)
    parser.add_argument("--repeat",action="store_true")
    parser.add_argument("--forks",action="store_true",help="Also check individual end-of-round choice coverage")
    args = parser.parse_args()
    start = monotonic()
    groups = dict(batches())
    if args.repeat:
        groups["repeats"],check = repeat_check(groups)
    for name,events in groups.items():
        print(name,json.dumps(summarize(events)))
        for d in events:
            if d["seed"]==args.seed:
                print(json.dumps(d))
    if args.repeat:
        print("Matching routes",json.dumps(check))
    print("Paired choices",json.dumps(list(comparisons(groups))))
    if args.forks:
        print("Last choice, old",json.dumps(last_forks(r for r in wait.second_contact.paired_rows() if r["arm"]=="patrol")))
        print("Last choice, check",json.dumps(last_forks(wait.contact_frames.archive()[0]["new"])))
    print(f"Verified in {monotonic()-start:.2f}s")
