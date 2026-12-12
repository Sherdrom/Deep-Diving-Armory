"""Replay personal patrol requests, task switches and observed room changes."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
import json
from statistics import mean, median
from time import monotonic

from patrol import hunt_choices
from station import path_wait as wait

POLL = wait.POLL
HORIZON = 120
WINDOW = HORIZON//POLL
COHORTS = (21000,21600,22400)


@dataclass(frozen=True)
class Sample:
    room: int
    action: str
    goal: int
    fresh: bool


def stream(frames, actor):
    for i,(tick,states,nav,prior) in enumerate(frames):
        if tick!=i*POLL:
            raise ValueError("A half-second poll is missing")
        s = states[actor]
        if not wait.mobile(s):
            yield Sample(0,"",0,False)
            continue
        a = nav[actor]
        issued = actor in prior and wait.request(a,prior[actor]) and a.patrol!=s["hull"]
        yield Sample(s["hull"],a.action,a.patrol,issued)


def entered(rooms,start,stop,goal):
    if goal in rooms[start:stop]:
        return "before"
    return "samePoll" if rooms[stop]==goal else "unseen"


def first_switch(series,native=None):
    """Track the last requested destination up to the actor's first task switch."""
    start = None
    for i,s in enumerate(series):
        if not s.room:
            start = None
        elif s.fresh:
            if start is None or s.goal!=series[start].goal:
                start = i
        elif start is not None and s.action!="Patrol":
            break
    else:
        return None
    goal = series[start].goal
    last = next((j for j in range(i+1,len(series)) if not series[j].room),len(series))
    def first(condition):
        return next((j for j in range(i+1,last) if condition(series[j])),None)
    patrol = first(lambda x:x.action=="Patrol")
    resumed = first(lambda x:x.fresh)
    moved = first(lambda x:x.room!=s.room)
    def delay(j):
        return None if j is None else (j-i)*POLL
    rooms = [x.room for x in series]
    result = dict(start=start*POLL, at=i*POLL, source=series[start].room, room=s.room,
                  goal=goal, action=s.action, entry=entered(rooms,start,i,goal),
                  patrol=delay(patrol), request=delay(resumed), change=delay(moved),
                  same=None if resumed is None else series[resumed].goal==goal,
                  remaining=(last-1-i)*POLL, lost=last<len(series))
    if native is not None:
        if native[::POLL]!=rooms or len(native)!=(len(series)-1)*POLL+1:
            raise ValueError("Per-frame switch clock mismatch")
        result["nativeEntry"] = entered(native,start*POLL,i*POLL,goal)
        result["nativeChange"] = next((t-i*POLL for t in range(i*POLL+1,(last-1)*POLL+1)
                                       if native[t] and native[t]!=s.room),None)
    return result


@dataclass(frozen=True)
class Observation:
    seed: int
    layout: str
    slot: int
    tick: int
    room: int
    goal: int
    degree: int
    age: int
    state: str

    @property
    def match(self):
        return self.layout,self.slot,self.room,self.goal,self.age


def at_risk(seed,layout,slot,series,graph,*,include_start=False):
    """Generate each observation online, without inspecting a later sample."""
    start = None
    for i,s in enumerate(series):
        if start is not None and (s.room!=origin or s.fresh and s.goal!=goal):
            start = None
        if start is None:
            if s.fresh and s.goal in graph.get(s.room,()):
                start,origin,goal = i,s.room,s.goal
                if include_start:
                    yield Observation(seed,layout,slot,i*POLL,origin,goal,len(graph[origin]),0,"request")
            continue
        age = (i-start)*POLL
        if age<=240:
            state = "request" if s.fresh else "idle" if s.action=="Patrol" else "switched"
            yield Observation(seed,layout,slot,i*POLL,origin,goal,len(graph[origin]),age,state)


def first_entry(rooms,tick,stride,horizon):
    """Labels belong only to the referee. Incomplete windows never become misses."""
    i,j = tick//stride,(tick+horizon)//stride
    if j>=len(rooms):
        return "short"
    future = rooms[i+1:j+1]
    if not all(future):
        return "lost"
    return next(((k*stride,v) for k,v in enumerate(future,1) if v!=rooms[i]),(None,0))


def outcome(rooms,tick,stride):
    event = first_entry(rooms,tick,stride,HORIZON)
    return event[1] if isinstance(event,tuple) else event


def inspect(row,frames,keys):
    layout = row["fixture"]["layout"]
    graph = wait.junction.neighbors(layout)
    native = row.get("frames",{}).get("rooms")
    changes, cases, starts, revised, origins, births = [], [], [], [], [], []
    for slot,k in enumerate(keys):
        series = list(stream(frames,str(k)))
        rooms = [s.room for s in series]
        exact = [x[slot] for x in native] if native is not None else None
        if exact is not None and (exact[::POLL]!=rooms or len(exact)!=frames[-1][0]+1):
            raise ValueError("Room samples do not share a clock")
        event = first_switch(series,exact)
        if event is not None:
            changes.append(dict(event,slot=slot,seed=row["seed"]))
        for obs in at_risk(row["seed"],layout,slot,series,graph,include_start=True):
            if not obs.age:
                index = obs.tick//POLL
                a = frames[index][2][str(k)]
                previous = next((rooms[j] for j in range(index-1,-1,-1)
                                 if rooms[j]!=obs.room),0)
                origins.append((previous,a.x,a.y))
                initial = frames[0][2].get(str(k))
                same = all(room==obs.room for room in rooms[:index+1])
                births.append((initial.x,initial.y) if initial and same else None)
                starts.append((obs,first_entry(rooms,obs.tick,POLL,3*HORIZON),
                               first_entry(exact,obs.tick,1,3*HORIZON) if exact is not None else None))
                continue
            label = outcome(rooms,obs.tick,POLL)
            truth = outcome(exact,obs.tick,1) if exact is not None else None
            if type(label)==type(truth)==int and label!=truth:
                arrival,_ = first_entry(exact,obs.tick,1,HORIZON)
                revised.append((slot,obs.tick+arrival,truth))
            cases.append((obs,label,truth))
    return dict(seed=row["seed"],actors=len(keys),changes=changes,cases=cases,starts=starts,
                origins=origins,births=births,revised=revised)


def station_sources():
    rows = [r for r in wait.second_contact.paired_rows() if r["arm"]=="patrol"]
    rows.extend(wait.contact_frames.archive()[0]["new"])
    if sorted(r["seed"] for r in rows)!=[s+i for s in COHORTS for i in range(16)]:
        raise ValueError("Missing or repeated opening")
    for r in sorted(rows,key=lambda r:r["seed"]):
        if (r["arm"]!="patrol" or r["end"] not in ("draw","wipe","withdraw")
                or (r["end"]=="draw" and r["trace"][-1][0]!=1800)):
            raise ValueError("Bad hand-control endpoint")
        wait.turns(r)
        yield r


def station_rows():
    for r in station_sources():
        yield inspect(r,list(wait.survey.samples(r)),r["ids"][:2])


def hunts():
    for r,old in hunt_choices.pairs():
        frames = hunt_choices.replay(r,old)
        row = inspect(r,frames,r["hunters"])
        graph = wait.junction.neighbors(r["fixture"]["layout"])
        decisions = [d for k in r["hunters"] for d in hunt_choices.trace(r,str(k),frames,graph)]
        row["arrivals"] = [d["arrival"] for d in decisions if d["arrival"]]
        yield row


def summary(rows):
    switches = [s for r in rows for s in r["changes"]]
    def group(events):
        complete = [s for s in events if s["remaining"]>=HORIZON]
        def times(field):
            valid = [s[field] for s in events if s[field] is not None]
            return dict(observed=len(valid),median=median(valid) if valid else None,
                        within=sum(s[field] is not None and s[field]<=HORIZON for s in complete))
        return dict(n=len(events), full=len(complete),
                    inactive=sum(s["lost"] and s["remaining"]<HORIZON for s in events),
                    patrol=times("patrol"),request=times("request"),change=times("change"),
                    same=sum(s["same"] is True for s in events),
                    sameWithin=sum(bool(s["same"]) and s["request"]<=HORIZON for s in complete))
    result = dict(actors=sum(r["actors"] for r in rows),all=group(switches),
                  actions=Counter(s["action"] for s in switches),
                  byEntry={k:group([s for s in switches if s["entry"]==k])
                           for k in ("before","samePoll","unseen")})
    exact = [s for s in switches if "nativeEntry" in s]
    if exact:
        result.update(nativeEntry=Counter(s["nativeEntry"] for s in exact),
                      revised=sum(s["entry"]!=s["nativeEntry"] for s in exact),
                      exactChange=sum(s["remaining"]>=HORIZON and s["nativeChange"] is not None
                                      and s["nativeChange"]<=HORIZON for s in exact))
    if any(r["revised"] for r in rows):
        result.update(revisedWindows=sum(len(r["revised"]) for r in rows),
                      uniqueEntries=sum(len(set(r["revised"])) for r in rows),
                      revisedOpenings=sum(bool(r["revised"]) for r in rows))
    if "arrivals" in rows[0]:
        arrivals = [a for r in rows for a in r["arrivals"]]
        result.update(arrived=len(arrivals),missed=sum(not a["sampled"] for a in arrivals))
    return result


def matched(rows):
    controls, switches = defaultdict(lambda:defaultdict(list)), []
    complete = 0
    for r in rows:
        first = {(s["slot"],s["at"]) for s in r["changes"] if s["remaining"]>=HORIZON}
        complete += len(first)
        for x,y,_ in r["cases"]:
            if type(y)!=int:
                continue
            if x.state=="request":
                controls[x.match][x.seed].append(int(bool(y)))
            elif x.state=="switched" and (x.slot,x.tick) in first:
                switches.append((x,int(bool(y))))
    contrasts = []
    for x,y in switches:
        peers = [mean(values) for seed,values in controls[x.match].items() if seed!=x.seed]
        if peers:
            contrasts.append(dict(seed=x.seed,slot=x.slot,tick=x.tick,n=len(peers),changed=y,control=mean(peers)))
    return dict(full=complete,eligible=len(switches),matched=len(contrasts),
                changed=sum(c["changed"] for c in contrasts),expected=sum(c["control"] for c in contrasts),
                openings=len({c["seed"] for c in contrasts}))


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--details",action="store_true")
    args = parser.parse_args()
    start = monotonic()
    data = list(station_rows())
    for name,rows in (("old",data[:32]),("check",data[32:]),("hunt",list(hunts()))):
        if args.details:
            for r in rows:
                print(json.dumps(r,default=asdict))
        print(name,json.dumps(summary(rows)))
        if name!="hunt":
            for i in range(0,len(rows),16):
                print(rows[i]["seed"],json.dumps(matched(rows[i:i+16])))
    print("seconds",round(monotonic()-start,3))
