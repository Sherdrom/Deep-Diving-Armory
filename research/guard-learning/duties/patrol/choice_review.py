"""Blind to episode outcome until after the action-level checks. No label for a later visit."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from patrol import action_smoke as smoke, patrol_choice as trial


def tie(i, salt):
    t=(((i+1)*2654435761) ^ (salt*2246822519)) & 0xffffffff
    return (((t ^ (t >> 16))*3266489917) & 65535)*1e-10


def initial_scores(g, ref, rank):
    # Compare native input across repeats separately from the offline waypoint approximation.
    def without_tie(record,salt):
        return {room:round(s-tie(g["rooms"].index(room),salt),10)
                for room,s in zip(record["legal"],record["scores"])}
    actual=without_tie(rank,rank["id"])
    archived=without_tie(ref,ref["Salt"])
    return actual,{k:round(v-archived[k],8) for k,v in actual.items()
                   if k in archived and abs(v-archived[k])>1e-8}


def within(rect, sample):
    x,y,w,h=rect
    return sample[4]==1 and x<=sample[1]<=x+w and y-h<=sample[2]<=y


def witness(action, trace, rect):
    if action["issued"] is None:
        return None
    return next((s for s in trace if action["issued"]<=s[0]<=action["end"] and within(rect,s)),None)


def order_check(ranks, rows, ids, resumed=None):
    by={(r["actor"],r["seq"]):r for r in rows}
    keys=set()
    for j in ranks:
        key=(j["seat"],j["seq"])
        assert j["id"]==ids[int(j["seat"][1])]
        if not j["legal"]:
            assert not j["original"] and not j["pick"]["actual"]
            continue
        assert key not in keys and len(j["scores"])==len(j["legal"])
        keys.add(key)
        r=by[key]
        assert j["original"]==j["legal"][j["scores"].index(max(j["scores"]))]
        actual=resumed if resumed is not None and key==("h0",2) else j["pick"]["actual"]
        assert (j["frame"],j["room"],actual,j["legal"],j["previousSeq"])==(
            r["start"],r["origin"],r["target"],r["legal"],r["previousSeq"])
        if j["prefix"] is None or j["pick"]["status"]!="assigned":
            assert j["pick"]["actual"]==j["original"]
    assert keys=={k for k,v in by.items() if v["legal"] is not None}


def assess(job,g,offline,ref,team,start,positions,rows,ranks,switches,resumed=None):
    name=team["episode"]
    f=g["fixture"]
    assert ref["fixture"]==f and name.endswith("-"+job["tag"]) and start["ids"]==ref["hunters"]
    assert [int(p["id"]) for p in ref["prepared"]]==ref["hunters"]+[ref["entrant"]]
    assert ref["arm"]=="station" and team["layout"]==f"{f['layout']}:{f['home']}:{f['target']}"
    assert len(ref["actors"])==2 and start["ids"]==sorted(set(start["ids"]))
    assert all(f"id={actor} N9 " in s and " station=Hunter " in s and " route=6 " in s
               for actor,s in zip(start["ids"],ref["actors"]))
    ready=all(" Guard visible=0 cue=None " in s and " decisions=0 " in s and " received=0 " in s
              for s in ref["actors"])
    order_check(ranks,rows,start["ids"],resumed)
    assert all(x[0]<=y[0] for x,y in zip(positions,positions[1:]))
    assert set(x[0] for x in positions)==set(range(1,team["end"]+1))
    config=[{k:v for k,v in c.items() if k!="id"} for c in ref["prepared"]]
    peer=next((r for r in ranks if r["seat"]=="h1"),None)
    row=dict(**job,episode=name,ids=start["ids"],initial=start["initial"],ready=ready,
             peerFirst=peer and [peer["frame"],peer["received"],peer["original"]],
             config=sha256(json.dumps(config,sort_keys=True).encode()).hexdigest(),
             won=team["won"],terminal=team["end"],truncated=team["truncated"],
             decisions=len(ranks),actions=len(rows),valid=False,hit=False,probability=None)
    first=next((r for r in ranks if r["seat"]=="h0"),None)
    if not first:
        # A physical visit without a ranked patrol request is not an assigned action.
        return dict(row,stop="not_triggered",firstMovePoll=ref["movement"][1:2])
    j=first
    p=j["prefix"]
    pick=j["pick"]
    assert p and all(r["prefix"] is None for r in ranks if r is not j)
    trigger=pick["status"]=="assigned"
    assert job["mode"]!="N" or not trigger
    row.update(cue=p["cue"],prior=p["prior"],pos=p["position"],frame=j["frame"],
               original=j["original"],target=pick["actual"],legalCount=len(j["legal"]),
               status=pick["status"],received=j["received"],firstSeat=ranks[0]["seat"],
               probability=job["conditional"] if trigger else 1)
    initial=start["initial"]
    ok=(ready and not team["truncated"] and j is ranks[0] and j["seq"]==1 and 1<=j["frame"]<=30 and
        p["cue"]=="None" and p["prior"]=="Guard" and not p["urgent"] and not p["contact"]
        and not j["received"] and j["previousSeq"] is None and j["room"]==f["home"]
        and p["position"][3:]==[f["home"],1] and all(s[4]==1 for s in initial)
        and [s[3] for s in initial]==[f["home"],f["home"],f["target"]])
    a=next((r for r in rows if r["actor"]=="h0" and r["seq"]==1),None)
    if a:
        row.update(issued=a["issued"],end=a["end"],reason=a["reason"],outcome=a["outcome"],
                   requests=a["requests"],open=a["openPath"],unreachable=a["unreachable"],
                   last=a["lastRoom"],successor=next((s["next"] for s in switches if s["actor"]=="h0"
                       and s["seq"]==1 and s["frame"]==a["end"]),None))
    if not ok:
        return dict(row,stop="prefix")
    pair=trial.TARGETS[job["seed"]]
    expected=pair["AB".index(job["mode"])] if job["group"] else j["original"]
    actual,delta=initial_scores(g,offline,j)
    row.update(scoreDrift=delta,inputScores=actual)
    if (j["legal"]!=offline["legal"] or not set(g["neighbors"])<=set(j["legal"]) or
            (pick["left"],pick["right"])!=pair or pick["status"]!=("assigned" if job["group"] else "sham")):
        return dict(row,stop="candidate_or_rank")
    if not a or a["target"]!=expected or a["start"]!=j["frame"] or a["legal"]!=g["legal"]:
        return dict(row,stop="selection")
    if a["issued"] is None:
        return dict(row,stop="unissued")
    if a["outcome"]=="censored":
        return dict(row,stop="censored")
    row["valid"]=True
    rect=g["rects"][a["target"]]
    where=witness(a,positions,rect)
    poll=(a["end"]+29)//30*30
    after=next(x[1] for x in reversed(ref["movement"]) if x[0]<=poll)
    row.update(witness=where,nextPoll=[poll,after],laterPoll=next((x[0] for x in ref["movement"]
               if x[0]>a["end"] and x[1]==a["target"]),None))
    row["atEnd"]=[s for s in positions if s[0]==a["end"]]
    if a["outcome"]!="completed":
        return dict(row,stop=a["reason"])
    assert a["lastRoom"]==a["target"] and a["reason"]=="entered"
    if not where:
        return dict(row,stop="position")
    return dict(row,stop=None,hit=True)


def panel(games):
    seen=[g for g in games if "initial" in g]
    def span(points):
        return [round(max(a)-min(a),4) for a in zip(*[x[1:3] for x in points])]
    delta=[span([g["initial"][i] for g in seen]) for i in range(3)]
    delta.append(span([g["pos"] for g in seen if "pos" in g]))
    sameScores=all(g.get("inputScores")==games[0].get("inputScores") for g in games)
    aligned=(len(seen)==4 and sameScores and len({g["config"] for g in seen})==1 and
             len({g.get("frame") for g in seen})==1 and all(len(d)==2 and max(d)<=16 for d in delta))
    valid=aligned and all(g["valid"] for g in games)
    hits={label:[g["target"] for g in games if g["label"]==label and g["hit"]] for label in "AB"}
    split=valid and all(len(t)==2 and len(set(t))==1 for t in hits.values()) and hits["A"][0]!=hits["B"][0]
    return dict(group=games[0]["group"],positionRanges=delta,aligned=aligned,valid=valid,
                sameScores=sameScores,strictOfflineSplit=split and not any(g.get("scoreDrift") for g in games),
                offlineScoreMismatch=sum(bool(g.get("scoreDrift")) for g in games),
                reached=hits,split=split,stops=dict(Counter(g["stop"] for g in games if g["stop"])))


def verdict(panels):
    control=panels[-1]
    assert [p["group"] for p in panels]==list(trial.GROUPS)
    n=sum(p["split"] for p in panels[:-1])
    return n,n>=2 and control["valid"] and not control["split"]


def review(out):
    design=json.loads((out/"design.json").read_bytes())
    assert design["protocol"]==trial.DESIGN==sha256((out/"protocol.md").read_bytes()).hexdigest()
    jobs=list(trial.schedule())
    assert jobs==design["jobs"]
    def read(name):
        file=out/(name+".jsonl")
        return smoke.lines(file) if file.exists() else []
    teams,refs=read("episodes"),read("referee")
    if teams:
        smoke.check(out)
    assert len(refs)==len(teams)<=len(jobs)
    source=trial.geography()
    evidence={x["Seed"]:x for x in design["ranked"]}
    def grouped(kind):
        by={}
        for r in read(kind):
            by.setdefault(r["episode"],[]).append(r)
        return by
    groups=[grouped(k) for k in ("starts","positions","actions","ranks","switches")]
    games=[]
    for i,job in enumerate(jobs):
        if i>=len(teams):
            games.append(dict(**job,hit=False,valid=False,stop="no_endpoint"))
            continue
        t=teams[i]
        (start,),(position,),rows,ranks,switches=[v.get(t["episode"],[]) for v in groups]
        assert refs[i]["build"]==design["build"] and refs[i]["seed"]==job["seed"]
        assert refs[i]["at90"]["ticks"]==t["end"] and (t["truncated"] or t["won"]==refs[i]["at90"]["win"])
        games.append(assess(job,source[job["seed"]],evidence[job["seed"]],refs[i],t,
                            start,position["positions"],rows,ranks,switches))
    panels=[panel([g for g in games if g["group"]==group]) for group in trial.GROUPS]
    qualified,passed=verdict(panels)
    return dict(panels=panels,qualified=qualified,passed=passed,
                endpoints=len(teams),wall=read("wall"),games=games)


if __name__=="__main__":
    if not __debug__: raise ValueError("Checks must be enabled")
    report=review(Path(sys.argv[1]))
    print(json.dumps(report,sort_keys=True,indent=2,allow_nan=False))
