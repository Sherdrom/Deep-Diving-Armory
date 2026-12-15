"""Second, post-verification evidence projection. No runtime execution or approval path."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from modules_reader import CHILD, PARENT, eq, fields, pinned, require, strict


def number(rows):
    return enumerate(rows,1)


def one(rows,kind):
    (result,) = [(i,r) for i,r in rows if r["kind"]==kind]
    return result


def lifecycle(ev,seed,index):
    loaded = one(ev,"loaded")[1]["data"]
    eq(loaded["level"],"dda-duty-"+str(seed),"layout")
    stage = one(ev,"stage")[1]["data"]
    end,t = one(ev,"life_endpoint")
    samples = [r["tick"] for _,r in ev if r["kind"]=="life_sample"]
    require(t["data"]["terminal"] and t["tick"]<=5400 and
            samples==list(range(0,t["tick"]+1,30)) and samples[-1]==t["tick"],"first endpoint")
    motion = {}
    for i,r in ev:
        if r["kind"]=="life_motion":
            for p in r["data"]["positions"]:
                key = p["id"],r["tick"]
                require(key not in motion,"duplicate position")
                motion[key] = i,p
    clear,c = one(ev,"clear")
    check,a = one(ev,"retention")
    require(end<clear<check and not any(c["data"]["old"]) and a["data"]["subscribers"]==0 and
            not any(a["data"]["after"]) and len(a["data"]["after"])==6*(index+1),"retention")
    detail = dict(seed=seed,layout=loaded["sub"],roundStartSeed=loaded["random"],ids=stage["ids"],
                  firstEnd=t["tick"],win=t["data"]["win"],samples=len(samples),endpointLine=end,
                  clearLine=clear,retentionLine=check,after=a["data"]["after"])
    return detail,motion


def custody(z,root):
    live = strict(z.read(root+"observed.json"))
    off = strict(z.read(root+"finish.json"))
    pid = live["pid"]
    fields(live,"reap",waitPid=pid,exit=0,gone=True,fault="")
    fields(off,"delete",pid=pid,deleted=True,first=None)
    require(off["absent"]["code"]==1 and live["samples"] and
            all(s["ip"]==s["children"]==0 and s["pid"]==pid for s in live["samples"]),"isolation")
    return dict(pid=pid,observations=len(live["samples"]),exit=live["exit"],waitPid=live["waitPid"],
                peakBytes=live["maxRSSBytes"],deleted=off["deleted"])


def movement(graph,points,ev,rt,motion):
    """A kept task must have a real dispatched point and independently visible movement."""
    g, e, m, physics = {}, {}, {}, {}
    starts, actions, returns = {}, {}, {}
    for i,r in rt:
        d = r["data"]
        if r["channel"]=="actions":
            actions[d["actor"],d["seq"]]=i,d
        elif r["channel"]=="callback":
            starts.setdefault((d["seat"],d["seq"]),(i,r["frame"]))
        elif r["channel"]=="callback_return":
            returns.setdefault((d["seat"],d["seq"]),i)
    for i,r in ev:
        if r["kind"]=="choice":
            e[r["data"]["ticket"]["binding"]]=i
    arrived = []
    for i,p in number(points):
        key = p["seat"],p["seq"]
        d = p["data"]
        if p["kind"]=="sent":
            m[key]=i,p
        if p["kind"]=="arrive":
            t = p["frame"]
            xy = (d["px"]-d["bx"],d["py"]-d["by"])
            for at in (t,t-1):
                if (p["actor"],at) in motion:
                    row,pos = motion[p["actor"],at]
                    gap = math.dist(xy,(pos["x"],pos["y"]))
                    if pos["hull"]==p["goal"] and gap<=70:
                        arrived.append(dict(seat=p["seat"],actor=p["actor"],frame=t,pointLine=i,
                                            positionLine=row,matchedFrame=at,distance=gap))
                        break
    chains = []
    bycall = defaultdict(dict)
    for i,r in number(graph):
        s,d = r["seat"],r["data"]
        kind = r["kind"]
        if kind=="commit":
            g[s,r["taskId"]]=(i,r)
        if kind=="seek" and d["sent"] and not d["final"]:
            physics.setdefault((s,r["seq"]),i)
        if kind in ("observation","proposal","keep","rank_bind","return"):
            bycall[s,r["call"]][kind]=(i,r)
    for (s,call),turn in bycall.items():
        if "observation" not in turn or "proposal" not in turn:
            continue
        line,obs = turn["observation"]
        d = obs["data"]
        if not d["canKeep"] or d["scene"][4]!=1 or not d["scene"][15]:
            continue
        key = s,obs["seq"]
        if key not in m or key not in physics or key not in actions or key not in starts:
            continue
        commit,c = g[s,obs["taskId"]]
        tid = c["data"]["task"]
        first = bycall[s,c["call"]]
        issued,send = m[key]
        callback,start = starts[key]
        finish,action = actions[key]
        fields(action,"delivery",issued=start,target=tid["goal"])
        eq([send["frame"],send["data"]["id"]],[start,tid["point"]],"selected point")
        if obs["frame"]<=start+1 or line<=physics[key]:
            continue
        sd = send["data"]
        target = sd["px"]-sd["bx"],sd["py"]-sd["by"]
        prevGap = d["task"]["gap"]
        gap = d["gap"][d["dest"]]
        progress = max(-1.,min(1.,(prevGap-gap)/375))
        require(abs(progress-d["scene"][5])<1e-10,"progress")
        at = obs["frame"]-1
        if (obs["actor"],at) not in motion:
            continue
        posLine,p = motion[obs["actor"],at]
        real = math.dist(target,(p["x"],p["y"]))
        # Reject ambiguous corroboration. Only the preceding completed frame is eligible.
        if abs(real-gap)>0.25 or abs(prevGap-gap)<=0.25:
            continue
        j,new = turn["proposal"]
        if s in {x["seat"] for x in chains}:
            continue
        chains.append(dict(seat=s,actor=obs["actor"],task=obs["taskId"],seq=obs["seq"],
            origin=first["observation"][1]["data"]["origin"],target=tid["goal"],point=tid["point"],
            xy=target,choiceLine=e[tid["binding"]],graphBind=first["rank_bind"][0],graphCommit=commit,
            decisionFrame=c["frame"],sentFrame=start,pointLine=issued,graphSeek=physics[key],
            runtimeCallback=callback,runtimeReturn=returns[key],runtimeClose=finish,
            positionFrame=at,positionLine=posLine,position=[p["x"],p["y"]],distance=real,
            priorGap=prevGap,previousCall=call-1,obsGap=gap,progress=progress,
            obsLine=line,obsFrame=obs["frame"],proposalLine=j,returnLine=turn["return"][0],
            decision=new["data"]["choice"],nextTarget=new["data"]["goal"],currentCall=call,
            memoryDelta=math.dist(d["before"],new["data"]["after"])))
    return chains,arrived


def receipts(graph,modules):
    """Match receipts to the first *later* observation in joint order (also within one frame)."""
    inbox = {}
    turns = defaultdict(list)
    for line,r in number(graph):
        if r["kind"]=="observation":
            turns[r["seat"]].append((line,r))
    for i,r in number(modules):
        d = r["data"]
        if r["kind"]=="request":
            inbox[d["message"]]=dict(requestLine=i,actor=r["actor"],frame=r["frame"],
                                     proposal=r["proposal"],task=r["taskId"],goal=d["outgoing"],updates=[])
        elif r["kind"]=="sent":
            inbox[d["message"]].update(sentLine=i,accepted=d["accepted"])
        elif r["kind"]=="receive":
            anchor=r["graphEvent"] or 0
            future=next(((j,x) for j,x in turns[r["seat"]] if x["event"]>anchor),None)
            result=dict(receiveLine=i,seat=r["seat"],actor=r["actor"],room=d["room"],claim=d["goal"])
            if future:
                j,obs=future
                data=obs["data"]
                checked=[]
                for field,room in (("peer",d["room"]),("claim",d["goal"])):
                    if room is None:
                        continue
                    newer=any(q["seat"]==r["seat"] and q["kind"]=="receive"
                              and (q["graphEvent"] or 0)<obs["event"]
                              and q["data"]["room" if field=="peer" else "goal"]==room for q in modules[i:])
                    age=data[field][data["ids"].index(room)]
                    if not newer and age is not None and abs(age-(data["now"]-d["now"]))<2e-6:
                        checked.append(field)
                result.update(observation=j,verified=checked)
            inbox[d["message"]]["updates"].append(result)
    return [x for x in inbox.values() if x["updates"]]


def describe(game,mode,graph,modules,points,ev,rt,meta,motion):
    c = Counter()
    for r in graph:
        k = r["kind"]
        c["g1."+k]+=1
        if k=="listen":
            c["listen.continued"]+=r["data"]["keep"]
        if k=="seek":
            c["seek.acknowledged"]+=r["data"]["sent"]
    chains,arrived=movement(graph,points,ev,rt,motion)
    c["space.frameArrival"]=len(arrived)
    for r in points:
        c["lease."+r["kind"]]+=1
    triggers = {}
    for r in modules:
        h,k,d = r["module"],r["kind"],r["data"]
        c[h+"."+k]+=1
        if k in ("query","result"):
            triggers[r["seat"],h,r["event"]]=d
        if k=="end" and d["unobserved"] is not None:
            c[h+".unobserved"]+=1
        if k=="point":
            c["space.multiple"]+=d["choice"] is not None
            c["space.applied"]+=d["applied"]
            c["space.changed"]+=d["index"]!=d["legacy"]
            c["space.fallback"]+=d["index"]<0
        elif k=="request":
            c["cooperation.eligible"]+=d["score"] is not None
            c["cooperation.want"]+=d["include"] is True
            c["cooperation.outgoing"]+=d["outgoing"] is not None
        elif k=="sent":
            c["cooperation.accepted"]+=d["accepted"]
        elif k=="receive":
            c["cooperation.receivedClaim"]+=d["goal"] is not None
        elif k=="query":
            c["state.eligible"]+=d["score"] is not None
            c["state.requested"]+=d["requested"]
            c["state.added"]+=d["added"]
        elif k=="ladder":
            c["interaction.requested"]+=d["requested"]
            c["interaction.applied"]+=d["apply"]
        elif k=="skip":
            c["skip."+d["reason"]]+=1
        elif k=="result":
            c["interaction.accepted"]+=d["accepted"]
        elif k=="successor":
            moved=math.hypot(d["x"]-d["x0"],d["y"]-d["y0"])>0.25
            c[h+".displaced"]+=moved
            decision=triggers[r["seat"],h,d["trigger"]]
            if h=="interaction":
                climbed=bool(d["climbing"] and d["selected"]==d["ladder"])
                c["interaction.climbing"]+=climbed
                c["interaction.acceptedThenClimbed"]+=decision["accepted"] and climbed
            elif h=="state" and decision["added"]:
                c["state.addedThenObserved"]+=1
                c["state.addedThenDisplaced"]+=moved
    msgs=receipts(graph,modules)
    for msg in msgs:
        for x in msg["updates"]:
            c["cooperation.reobserved"]+=bool(x.get("verified"))
    return dict(meta,game=game,mode=mode,counts=c,chains=chains,arrivals=arrived,deliveries=msgs)


def report(path,pin):
    pinned(path.read_bytes(),pin)
    results,guards = {},{}
    with zipfile.ZipFile(path) as z:
        require(z.testzip() is None and len(set(z.namelist()))==len(z.namelist()),"archive")
        receipt=strict(z.read("evidence/receipt.json"))
        fields(receipt,"development",trainingDraws=0,trainable=False,updates=0,authorized=False,holdout=False)
        fields(receipt["study"],"models",graph=PARENT,modules=CHILD,parentDraws=0)
        wave=strict(z.read("evidence/run/wave-a-b/signed.json"))
        require(wave["launchGap"]>=4 and len(wave["members"])==2,"workers")
        for slot in "ab":
            root="evidence/run/output/"+slot+"/"
            guards[slot]=custody(z,root)
            def load(k):
                file=k+".jsonl"
                blob=pinned(z.read(root+"capture/"+file),receipt["arms"][slot]["raw"][file])
                return list(map(strict,blob.splitlines()))
            events,raw=load("events"),load("runtime")
            for index in (0,1):
                tag=slot+str(index)
                seed=[27255,27262][index]
                mode="shadow" if tag in ("a0","b1") else "active"
                graph,modules,points=[load(k+str(index)) for k in ("graph","modules","spatial")]
                keys={r["episode"] for r in raw if r["episode"].endswith("-"+slot+"-"+str(index)+"-L")}
                game,=keys
                ev=[(i,r) for i,r in number(events) if r["game"]==game]
                rt=[(i,r) for i,r in number(raw) if r["episode"]==game]
                meta,motion=lifecycle(ev,seed,index)
                seal=one(ev,"intent_seal")[1]["data"]
                require(seal["modules"]["mode"]==mode and seal["graph"]["mode"]=="active" and
                        all(r["mode"]==mode for r in modules),"arm")
                results[tag]=describe(game,mode,graph,modules,points,ev,rt,meta,motion)
        require(len({r["pid"] for r in guards.values()})==2,"pid reuse")
        return dict(source=pin,receipt=sha256(z.read("evidence/receipt.json")).hexdigest(),guards=guards,
                    resource={k:wave[k] for k in ("launchGap","checks","warning","grace","diskMin","samplePeak")},
                    games=results,chainObserved=any(r["chains"] for r in results.values()))


if __name__=="__main__":
    print(json.dumps(report(Path(sys.argv[1]),sys.argv[2]),sort_keys=True,allow_nan=False,indent=2))
