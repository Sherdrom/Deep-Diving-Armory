"""Recheck native movement handovers and paired ten-second observation costs."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import groupby
import json
from math import isfinite
from statistics import median
from time import monotonic
from zipfile import ZipFile

from patrol import crossing, step_height
from station import contact_frames, height_regression as height, survey

ARCHIVE = step_height.ARCHIVE.with_name("movement-gaps-native.zip")
BUILD = "950ddd668e274b3eb28536761c629fca89db3ff0918687bbc3989b260e5f2c47"
DIGEST = "b73bee39b41d8c9babefe9bdbaf5f7f4677746d9cf7e17fdd3c9c8c0147f5cae"
SEEDS = (21606,22404,22406)
ACTIONS = ("Guard","Notice","Aim","Engage","Listen","Investigate","Search","Hold","Return","Patrol")
PATHS = ("none","open","unreachable","finished")
EXITS = ("other","earlier","urgent","route","seek")
PATROL = ACTIONS.index("Patrol")


def read(batch="steps",build=BUILD,digest=DIGEST):
    with ZipFile(ARCHIVE) as z:
        raw = z.read(batch+".jsonl")
        name = "observer" if batch=="steps" else batch
        if sha256(raw).hexdigest()!=digest or sha256(z.read("test/"+name+"-server.dll")).hexdigest()!=build:
            raise ValueError("Unverified movement data or build")
    return list(map(json.loads,raw.splitlines()))


def validate(row,reference,build,layout):
    if (row["arm"]!="patrol" or row["build"]!=build or row["layoutHash"]!=layout
            or row["fixture"]!=reference["fixture"] or row["receipts"]["ordinary"]!="DDADUTY off"
            or any(not isfinite(row[k]) or row[k]<=0 for k in ("wall","advance","readTime"))
            or row["advance"]+row["readTime"]>row["wall"]):
        raise ValueError("Wrong build, opening or duration")
    def initial(r):
        return ([r["trace"][0][1][str(i)]["hull"] for i in r["ids"]],
                [[p[v] for v in ("kit","mags","inGun","rounds")] for p in r["prepared"]])
    if initial(row)!=initial(reference):
        raise ValueError("Unexpected opening state")
    for n,role in enumerate(("resident","hunter")):
        i = row["ids"][n]
        if row["receipts"][role].splitlines()[:2]!=[f"DDATIME id={i} mode=0",f"DDALINE id={i} enabled=0"]:
            raise ValueError("Unexpected assignment")
    contact_frames.validate(dict(row,reader="begin"),observation_limit=row["limit"])
    list(survey.choices(row))
    return crossing.events(row)[0]


def tape(row,role=1):
    """Match each ordinary poll to controller calls by sequence, not assumed frame rate."""
    records = row["frames"]["movement"]
    actor = str(row["ids"][role])
    last = row["trace"][-1][0]
    stop = min(600,last) if role==1 else last
    prior = seeks = 0
    for i,m in enumerate(records,1):
        if (len(m)!=(10 if role==1 else 14) or any(type(k)!=int or k<0 for k in m)
                or not prior<m[0]<=min(last,601 if role==1 else last) or m[1]!=i
                or m[3]>=len(ACTIONS) or m[6]>=len(PATHS) or m[9]>=len(EXITS)
                or m[2]-seeks!=int(m[9]==4) or (m[3]!=PATROL and m[4])):
            raise ValueError("Invalid movement sequence or request count")
        prior,seeks = m[0],m[2]
    seen = 0
    for t,state,nav,_ in survey.samples(row):
        if t>stop:
            break
        while seen<len(records) and records[seen][0]<=t:
            seen += 1
        if actor not in nav:
            if (not (state[actor]["dead"] or state[actor]["removed"]) or
                    seen!=len(records) or not seen or records[seen-1][0]>=t):
                raise ValueError("Missing readings for an active controller")
            continue
        b = nav[actor]
        if b.ticks!=seen or b.seeks!=(records[seen-1][2] if seen else 0):
            raise ValueError("Mismatched update or seek at poll")
        if seen and records[seen-1][0]==t:
            m = records[seen-1]
            if ((ACTIONS[m[3]],m[4],m[5],PATHS[m[6]],m[7],m[8]) !=
                    (b.action,b.patrol,state[actor]["hull"],b.path,b.node,b.end_room)):
                raise ValueError("Movement state differs from independent poll")
    if not seen:
        raise ValueError("Empty movement data")
    return records[:seen]


def gap(row):
    trace = tape(row)
    ref = height.control(row)
    result = dict(status=ref["status"],request=ref.get("request"),silent=ref.get("silentTicks",0),
                  calls=len(trace),urgent=sum(m[9]==2 for m in trace),cause=None)
    if not result["request"]:
        return result
    start = ref["request"]//30
    polls = height.contact.timeline(row)["polls"]
    quiet = []
    for i,p in enumerate(polls[start+1:start+11],start+1):
        b = p[1]
        if b["room"] not in (0,155):
            break
        quiet.append((i,b["room"]==155 and b["path"]=="unreachable" and not b["attempts"]))
    run = max(([i for i,_ in group] for flag,group in groupby(quiet,lambda x:x[1]) if flag),key=len,default=[])
    if len(run)*30!=result["silent"]:
        raise ValueError("Inconsistent silent interval")
    if len(run)>=4:
        lo,hi = (run[0]-1)*30,run[-1]*30
        calls = [m for m in trace if lo<m[0]<=hi]
        exits = Counter(EXITS[m[9]] for m in calls)
        reason = "noUpdate"
        if calls:
            reason,count = exits.most_common(1)[0]
            if 5*count<4*len(calls):
                reason = "mixed"
        result.update(cause=reason,window=[lo,hi],exits=dict(exits),
                      kept=sum(m[3]==PATROL and m[4]==157 for m in calls))
    events = [a for a in crossing.events(row)[0] if a["actor"]==row["ids"][1] and
              a["room"]==155 and a["goal"]==157 and a["at"]<=600]
    if events:
        at = events[0]["at"]
        issued = [m for m in trace if m[0]>at and m[9]==4 and m[3]==PATROL and m[5]==155]
        result.update(expiry=at,next=issued[0][4] if issued else None)
    return result


def costs(rows):
    def stats(key):
        v = [r[key] for r in rows]
        return dict(total=round(sum(v),4),median=round(median(v),4))
    return dict(n=len(rows),wall=stats("wall"),advance=stats("advance"),read=stats("readTime"),
                early=sum(r["trace"][-1][0]<r["limit"] for r in rows),
                cutoff=sum(r["limit"]==600 and r["end"]=="draw" for r in rows))


def report(rows,reference):
    maps = step_height.verified_layouts()
    if [(r["worker"],r["slot"]) for r in rows]!=[(w,j) for w in range(4) for j in range(6)]:
        raise ValueError("Missing or repeated trial")
    pairs = {}
    detail = []
    for r in rows:
        i,j = r["worker"],r["slot"]
        key = "B" if i in (1,2) else "A"
        seed,limit = SEEDS[j%3],600 if (j+i//2)%2==0 else 1800
        if (r["seed"],r["limit"])!=(seed,limit):
            raise ValueError("Wrong observation schedule")
        validate(r,reference[seed],BUILD,maps[key])
        g = gap(r)
        detail.append(dict(map=key,seed=seed,slot=j,worker=i,limit=limit,**g))
        pairs.setdefault((key,j),{})[limit] = g["cause"],r["wall"]
    result = {}
    for key in "AB":
        runs = [a for a in detail if a["map"]==key]
        repeat = [s for s in SEEDS if all(a["cause"]=="urgent" for a in runs if a["seed"]==s)]
        result[key] = dict(causes=dict(Counter(a["cause"] or "absent" for a in runs)),repeated=repeat,
                           statuses=dict(Counter(a["status"] for a in runs)))
    equal = sum(p[600][0]==p[1800][0] for p in pairs.values())
    faster = sum(p[600][1]<p[1800][1] for p in pairs.values())
    short,full = [costs([r for r in rows if r["limit"]==stop]) for stop in (600,1800)]
    saved = 1-short["wall"]["total"]/full["wall"]["total"]
    exits = Counter()
    for d in detail:
        exits.update(d.get("exits",{}))
    return dict(**result,short=short,full=full,equal=equal,faster=faster,saved=saved,
                gapCalls=sum(exits.values()),gapExits=dict(exits),kept=sum(d.get("kept",0) for d in detail),
                stable=all(len(d["repeated"])>=2 for d in result.values()),
                screen=equal>=11 and saved>0,detail=detail)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--seed",type=int,choices=SEEDS)
    args = p.parse_args()
    start = monotonic()
    result = report(read(),height.read()[1])
    detail = result.pop("detail")
    print(json.dumps(result))
    for r in detail:
        if args.seed==r["seed"]:
            print(json.dumps(r))
    print(f"Verified in {monotonic()-start:.2f}s")


if __name__=="__main__":
    main()
