"""Transfer only measured one-edge arrivals and audit the value of path availability."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import contact_history, contact_pair, duet, first_fork, message_routes, reach, schedule, transit
from station import contact_estimate, resume

FILE = schedule.FILE.with_name("readiness.jsonl")
CALIBRATION = FILE.with_suffix(".json")
DIGEST = "8ee6c1190f146bf392aaf820fa3ddd8d140da4f54196da133aaf17bda5be48f0"
FIT_DIGEST = "12bbae668158c561e005ceccfcfa1c0653d51d606c4277c2bc4c7fc2ffb8a85e"


def adjacent(group,links):
    result = []
    for seed,key,visited in message_routes.samples(group):
        layout,room,goal,repeat,ready,_ = key
        if (room,goal) in links[layout]:
            result.append((seed,repeat,ready,tuple(int(goal in hulls) for hulls in visited)))
    return result


def blocks(records):
    groups = defaultdict(list)
    for seed,_,_,v in records:
        groups[seed].append(v)
    return [list(map(mean,zip(*rows))) for rows in groups.values()]


def estimate(records,parent=None):
    rows = blocks(records)
    if parent is not None:
        rows.append(parent)
    if not rows:
        raise ValueError("No calibration data")
    return list(map(mean,zip(*rows)))


def fit(records):
    prior = estimate(records)
    parameters = {}
    for repeat,label in enumerate(("Fresh","Repeat")):
        sample = [r for r in records if r[1]==repeat]
        pooled = estimate(sample,prior)
        parameters[label] = [pooled]+[estimate([r for r in sample if r[2]==ready],pooled)
                                      for ready in (False,True)]
    return parameters


def assess(records,parameters):
    counts = []
    for repeat in (False,True):
        for ready in (False,True):
            g = [r for r in records if r[1:3]==(repeat,ready)]
            counts.append([len(blocks(g)),len(g),*[sum(r[3][t] for r in g) for t in range(3)]])
    losses = []
    for detailed in (False,True):
        errors = []
        for seed,repeat,ready,visits in records:
            table = parameters["Repeat" if repeat else "Fresh"]
            prediction = table[1+int(ready) if detailed else 0]
            errors.append((seed,repeat,ready,tuple((p-y)**2 for p,y in zip(prediction,visits))))
        losses.append(mean(map(mean,blocks(errors))))
    return dict(counts=counts,errors=losses,n=len(records),seeds=len(blocks(records)))


def calibration():
    edges = contact_estimate.connections()
    links = {duet.MAPS[k]:edges[v] for k,v in zip(("A","B"),reach.LAYOUTS)}
    cohorts = transit.cohorts(choices=True)
    groups = [adjacent(rows,links) for rows in cohorts]
    params = fit(groups[0])
    # The native recorder uses state 2 for CurrentPath.Unreachable. Cross-check
    # the raw messages separately, including the last unscored six seconds.
    details = []
    for batch,records in zip(cohorts,groups):
        reasons = Counter()
        for row in batch:
            for track in row["tracks"]:
                f = duet.frames_of(track)
                previous = {}
                for i,t,room,goal,path in duet.receipts(track,f):
                    prior = previous.get(i)
                    previous[i] = t,room,goal
                    if (prior and 0<t-prior[0]<=90 and prior[1:]==(room,goal) and
                            (room,goal) in links[row["layoutHash"]] and not path.changes(room,goal)):
                        reasons[track["arm"],room,goal,path.state,t+360<=len(f[i])] += 1
        if sum(n for k,n in reasons.items() if k[-1])!=sum(r[1] and not r[2] for r in records):
            raise ValueError("Missing path sample")
        details.append([[*k,n] for k,n in sorted(reasons.items())])
    return dict(parameters=params,groups=[assess(g,params) for g in groups],missingRepeats=details)


def generate(work,cal):
    graph = first_fork.build_maps(work)
    params = dict(schedule.settings(resume.verified()),Choice="ready",Delivery=cal["parameters"],
                  ContactCredit=contact_history.parameters()[0])
    return schedule.run(work,graph,params)


def check(data,previous):
    if len(data)!=len(previous):
        raise ValueError("Missing readiness layouts")
    for r,old in zip(data,previous):
        n,joint = r["n"],r["joint"]
        if (any(r[k]!=old[k] for k in ("name","profile","split","n"))
            or not schedule.valid_counts(joint,256,n)
            or [sum(joint[k::4]) for k in range(4)]!=[sum(old["joint"][k::4]) for k in range(4)]
            or r["scores"][:2]!=old["exact"][:2]):
            raise ValueError("Unpaired controls")
        values = r["scores"]
        if (len(values)!=8 or any(not 0<=x<=n for x in values)
                or not max(values[4],values[6])<=r["ceiling"]<=min(n,values[4]+values[6])):
            raise ValueError("Impossible expectation")
        for k in ("decisions","exits","tails"):
            if len(r[k])!=2 or any(type(x)!=int or x<0 for x in r[k]):
                raise ValueError("Invalid comparison counts")
        changed = sum(v for i,v in enumerate(joint) if ((i>>4)^(i>>6))&1)
        if (any(x+y>d for x,y,d in zip(r["exits"],r["tails"],r["decisions"]))
                or sum(r["decisions"])>n*17 or not 0<=r["affected"]<=min(n,sum(r["exits"]))
                or not changed<=r["changed"]<=n or r["ceiling"]-min(values[4],values[6])>r["changed"]+1e-8):
            raise ValueError("Unexplained change in path or outcome")


def summarize(data):
    out = []
    for split in ("train","validation"):
        for profile in schedule.PROFILES:
            g = [r for r in data if (r["split"],r["profile"])==(split,profile)]
            def totals(key):
                return list(map(sum,zip(*(r[key] for r in g))))
            joint = totals("joint")
            out.append(dict(split=split,profile=profile,n=sum(joint),hits=[schedule.count(joint,j) for j in range(8)],
                       union=sum(n for i,n in enumerate(joint) if i&((1<<4)|(1<<6))),
                       scores=totals("scores"),ceiling=sum(r["ceiling"] for r in g),
                       decisions=totals("decisions"),exits=totals("exits"),tails=totals("tails"),
                       affected=sum(r["affected"] for r in g),changed=sum(r["changed"] for r in g)))
    return out


def verified(rebuild=False):
    raw,base = FILE.read_bytes(),CALIBRATION.read_bytes()
    if sha256(raw).hexdigest()!=DIGEST or sha256(base).hexdigest()!=FIT_DIGEST:
        raise ValueError("Unexpected received-message tables")
    contact_pair.verified()
    rows = list(map(json.loads,raw.splitlines()))
    check(rows,list(map(json.loads,contact_pair.FILE.read_bytes().splitlines())))
    cal = json.loads(base)
    if rebuild:
        with TemporaryDirectory() as temp:
            fresh = calibration()
            if fresh!=cal or generate(Path(temp),fresh)!=raw:
                raise ValueError("Changed native forecasts or map outcomes")
    return cal,summarize(rows)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    cal,summary = verified(parser.parse_args().rebuild)
    print(json.dumps(cal))
    print("Original, repeat, missing, ready. Each pair shows full then next.")
    for g in summary:
        print(json.dumps(g))
    print(f"Verified in {monotonic()-start:.2f}s")
