"""Post-signature scalar replay. Never feed a counterfactual state into a later row."""
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "validation_graph"))
from reference import ZERO, forward, match, model, require, same, strict

PACKAGE = "92b38012bb4eb9d58d98c7584700ea2d2b97d2262108ebb7ae68bbd2b95e48f7"
PARENT = "2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688"


def pick(rows, condition):
    (found,) = ((i,r) for i,r in enumerate(rows,1) if condition(r))
    return found


def observed(rows, actor, frame):
    i,ev = pick(rows,lambda x:x["kind"]=="life_motion" and x["tick"]==frame)
    pos, = (p for p in ev["data"]["positions"] if p["id"]==actor)
    return i, pos


def actual(g, rows, case):
    """Locate only the executed target. No movement is inferred for the other score."""
    seat, actor, call = case["seat"],case["actor"],case["call"]
    def turn(k):
        return pick(g,lambda x:x["seat"]==seat and x["call"]==call and x["kind"]==k)
    if not case["viaRank"]:
        return None
    bound,b = turn("rank_bind")
    commit,c = turn("commit")
    task = c["data"]["task"]
    n,goal = task["seq"],task["goal"]
    binding = task["binding"]
    require(b["data"]["binding"]==binding and goal==case["actual"] and n==b["data"]["rankSeq"],"binding")
    events,raw,points,modules = rows
    # The two rounds reuse execution numbers. Keep original file offsets, including the other round.
    game = c["game"]
    events = [x if x["game"]==game else {"kind":None} for x in events]
    raw = [x if x["episode"]==game else {"channel":None} for x in raw]
    choice,e = pick(events,lambda x:x["kind"]=="choice" and x["data"]["ticket"]["binding"]==binding)
    require(e["data"]["target"]==goal and e["data"]["source"]=="graph","choice")
    wire,_ = pick(raw,lambda x:x["channel"]=="route_inputs" and x["data"]["binding"]==binding)
    close,a = pick(raw,lambda x:x["channel"]=="actions" and x["data"]["actor"]==seat and x["data"]["seq"]==n)
    d = a["data"]
    callbacks = [i for i,x in enumerate(raw,1) if x["channel"]=="callback" and
                 x["data"]["seat"]==seat and x["data"]["seq"]==n and x["data"]["goal"]==goal]
    seq = lambda x:x["actor"]==actor and x["seq"]==n
    issued,p = pick(points,lambda x:seq(x) and x["kind"]=="sent")
    ml,m = pick(modules,lambda x:x["actor"]==actor and x["kind"]=="point" and x["data"]["binding"]==binding)
    require(d["target"]==goal and d["issued"]==p["frame"]==raw[callbacks[0]-1]["frame"] and
            p["data"]["id"]==task["point"]==m["data"]["point"],"actual dispatch")
    xy = [p["data"][k]-p["data"][l] for k,l in (("px","bx"),("py","by"))]
    out = dict(task=task["id"],seq=n,bind=bound,commit=commit,point=task["point"],xy=xy,
               originalGap=task["gap"],wire=wire,choice=choice,pointLine=ml,issuedLine=issued,
               callbacks=len(callbacks),firstCallback=callbacks[0],issuedFrame=d["issued"],close=close,
               closeFrame=d["end"],closeStatus=d["outcome"],updates=[],arrived=None)
    for i,r in enumerate(g,1):
        if not seq(r):
            continue
        k = r["kind"]
        if k=="enter_room":
            out.update(entered=i,entryFrame=r["frame"])
        if k=="end":
            out.update(end=i,endReason=r["data"]["reason"],endFrame=r["frame"])
        if k!="observation" or len(out["updates"])==2:
            continue
        v = r["data"]
        if not v["canKeep"] or not v["scene"][4]:
            continue
        j,pos = observed(events,actor,r["frame"]-1)
        gap,old = v["gap"][v["dest"]],v["task"]["gap"]
        measured = math.dist(xy,[pos["x"],pos["y"]])
        prog = max(-1.,min(1.,(old-gap)/375))
        require(abs(prog-v["scene"][5])<1e-10 and goal==v["task"]["goal"],"progress replay")
        q,new = pick(g,lambda x:x["seat"]==seat and x["call"]==r["call"] and x["kind"]=="proposal")
        out["updates"].append(dict(call=r["call"],observation=i,proposal=q,frame=r["frame"],positionLine=j,
                measured=measured,corroborated=abs(gap-measured)<=.25,gap=gap,progress=prog,
                choice=new["data"]["choice"],target=new["data"]["goal"]))
    for i,r in enumerate(points,1):
        if not seq(r) or r["kind"]!="arrive":
            continue
        j,pos = observed(events,actor,r["frame"])
        gap = math.dist(xy,[pos["x"],pos["y"]])
        require(r["data"]["id"]==task["point"] and r["goal"]==goal,"arrival identity")
        out["arrived"] = dict(line=i,frame=r["frame"],motion=j,hull=pos["hull"],distance=gap,
                              corroborated=pos["hull"]==goal and gap<=70)
    return out


def replay(path):
    require(sha256(path.read_bytes()).hexdigest()==PACKAGE,"requires the reviewed native archive")
    games = {}
    with ZipFile(path) as z:
        w = model(z.read("evidence/run/pending/graph.json"),PARENT)
        for slot in "ab":
            def read(k):
                return list(map(strict,z.read("evidence/run/output/"+slot+"/capture/"+k+".jsonl").splitlines()))
            ev,raw = read("events"),read("runtime")
            for i in "01":
                g = read("graph"+i)
                obs,changes,switches = {},[],[]
                counted = ranked = ongoing = alternatives = 0
                worst = 0.
                for line,r in enumerate(g,1):
                    d,s = r["data"],r["seat"]
                    if r["kind"]=="observation":
                        require(s not in obs,"unmatched observation")
                        obs[s] = (line, r["call"], dict(d,goal=d["dest"] if d["canKeep"] else None))
                    if r["kind"]!="proposal":
                        continue
                    prev,call,x = obs.pop(s)
                    require(r["call"]==call,"turn")
                    before = forward(w,x,x["before"])
                    cleared = forward(w,x,ZERO)
                    for name in ("choice","index","goal"):
                        require(same(before[name],d[name]),"actual actor")
                    for name in ("scores","after","fused","value","keepScore"):
                        if before[name] is not None:
                            worst = max(worst,match(d[name],before[name],name))
                    counted += 1
                    ranked += int(d["viaRank"])
                    ongoing += int(x["canKeep"])
                    alternatives += int(x["canKeep"] and any(x["mask"]))
                    if x["canKeep"] and d["viaRank"]:
                        neutral = dict(x,scene=x["scene"][:6]+[0.,0.]+x["scene"][8:])
                        replayed = forward(w,neutral,x["before"])
                        dest = d["index"]
                        require(x["mask"][dest] and x["path"] is False and x["scene"][6:8]==[1,1],"blocked")
                        switch = dict(seat=s,actor=r["actor"],frame=r["frame"],call=call,
                                      observation=prev,proposal=line,origin=x["origin"],
                                      oldGoal=x["task"]["goal"],oldTask=x["task"]["id"],
                                      signal=x["signal"],viaRank=True,actual=d["goal"],index=dest,
                                      score=before["scores"][dest],keep=before["keepScore"],
                                      hiddenPathGoal=replayed["goal"],hiddenPathAction=replayed["choice"],
                                      hiddenPathScore=replayed["scores"][dest],hiddenPathKeep=replayed["keepScore"])
                        switch["execution"]=actual(g,(ev,raw,read("spatial"+i),read("modules"+i)),switch)
                        switches.append(switch)
                    if before["goal"]==cleared["goal"] and before["index"]==cleared["index"]:
                        continue
                    def score(output,index):
                        return output["keepScore"] if index is None else output["scores"][index]
                    a,b = before["index"],cleared["index"]
                    case = dict(seat=s,actor=r["actor"],frame=r["frame"],call=call,
                                observation=prev,proposal=line,origin=x["origin"],viaRank=d["viaRank"],
                                actual=d["goal"],zero=cleared["goal"],index=a,zeroIndex=b,
                                actualGap=score(before,a)-score(before,b),
                                zeroGap=score(cleared,a)-score(cleared,b))
                    case["execution"]=actual(g,(ev,raw,read("spatial"+i),read("modules"+i)),case)
                    changes.append(case)
                require(not obs,"leftover observation")
                games[slot+i] = dict(observations=counted,ranked=ranked,canKeep=ongoing,alternatives=alternatives,
                                     maxResidual=worst,changes=changes,reassignments=switches)
    return dict(archive=PACKAGE,model=PARENT,games=games)


if __name__=="__main__":
    print(json.dumps(replay(Path(sys.argv[1])),sort_keys=True,indent=2,allow_nan=False))
