"""Read-only cross-check using indexed room rectangles, separate draws and set arithmetic."""
import json
import random
import sys
from collections import Counter,defaultdict
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
import isolation as p


def require(ok,label):
    if not ok:
        raise ValueError(label)


def reference(doc,name):
    rooms=[(int(h.attrib["ID"]),*map(int,h.attrib["rect"].split(","))) for h in doc.findall("Hull")]
    low=min(a for _,a,_,_,_ in rooms)
    high=max(a+w for _,a,_,w,_ in rooms)
    mirror={i:next((j for j,x,y,u,v in rooms if a+x+w==low+high and (b,w,h)==(y,u,v)),None)
            for i,a,b,w,h in rooms}

    def key(i,j):
        variants=[(i,j),(j,i)]
        if mirror[i] is not None and mirror[j] is not None:
            variants += [(mirror[i],mirror[j]),(mirror[j],mirror[i])]
        u,v=min(variants)
        return f"{p.DIGESTS[name]}/{u}/{v}"

    nodes={}
    links=set()
    for w in doc.findall("WayPoint"):
        attr={k.lower():v for k,v in w.attrib.items()}
        if attr.get("spawn","").lower()!="path" or attr.get("isdisabled","").lower()=="true":
            continue
        x,y=float(attr["x"]),float(attr["y"])
        for j,(_,l,t,a,b) in enumerate(rooms):
            if 0<=x-l<=a and 0<=t-y<=b:
                nodes[attr["id"]]=j
                break
        links.update((attr["id"],v) for k,v in attr.items() if k.startswith("linkedto"))
    graph=[set() for _ in rooms]
    for u,v in links:
        if u in nodes and v in nodes and nodes[u]!=nodes[v]:
            graph[nodes[u]].add(nodes[v])
            graph[nodes[v]].add(nodes[u])
    usable={i for i,(_,x,y,w,h) in enumerate(rooms) if w>=300 and h>=168}
    starts=[]
    for i in sorted(usable):
        if len(graph[i]) < 3:
            continue
        near=graph[i]
        adj=sorted(near & usable)
        second=sorted(({k for j in near for k in graph[j]} - near - {i}) & usable) if adj else []
        layers=([i],adj or [i],second or adj or [i])
        starts.append([[rooms[r][0] for r in layer] for layer in layers])

    def draw(s):
        rng=random.Random(s+34712)
        def index(n):
            k=n.bit_length()
            x=rng.getrandbits(k)
            while x>=n:
                x=rng.getrandbits(k)
            return x
        opts=starts[index(len(starts))]
        step={0:0,1:1,2:2,3:1}[(s>>2)&3]
        t=opts[step][index(len(opts[step]))]
        return dict(layout=name,home=opts[0][0],target=t,hunters=2 if s&2 else 1,
                    hunterKit=index(2),entrantKit=index(5),side=2*index(2)-1,hops=step)
    return key,draw


def audit(repo,folder):
    p.guard()
    plan=(folder/"plan.json").read_bytes()
    raw=(folder/"census.json").read_bytes()
    require(plan==p.dump(p.plan()),"plan or source drift")
    record=json.loads(raw)
    require(record["plan"]==p.sha(plan) and p.dump(record)==raw,"plan binding")
    data=record["data"]
    docs,metadata,source=p.frozen(repo)
    names=["deep_close_combat_4","deep_meet_on_the_battleground"]
    refs={name:reference(docs[name],name) for name in names}
    require(b"need(all(k in (27255,27262) for k in seeds)" in source["probe109/scheduler.py"] and
            b"==[27255,27262] and len(refs)==2" in source["probe109/receipt.py"] and
            b"job['profile']" in source["probe109/receipt.py"],"runner gate")
    require(len(metadata)==111 and len(set(r["seed"] for r in metadata))==107,"metadata inventory")
    n8={r["seed"] for r in metadata if r["tier"]==8 and r["fixture"].get("hunters")==2}
    require(n8=={27255,27262,27258,28526,27914,27251},"N8 schedule")
    addresses=defaultdict(list)
    reserved={r["seed"] for r in metadata}|set(range(17024,17056))|{6000,6001,6006}
    exclusions=[]
    def add(seed,tag,n,a,b):
        key=refs[n][0](a,b)
        reserved.add(seed)
        addresses[key].append(len(exclusions)+1)
        exclusions.append(dict(seed=seed,source=tag,layout=n,home=a,target=b,key=key))
    for j,o in enumerate(metadata,1):
        f=o["fixture"]
        if "hunters" in f:
            add(o["seed"],"archived-openings:"+str(j),f["layout"],f["home"],f["target"])
    def duo(start,end):
        return [s for s in range(start,end) if s%4 in (2,3)]
    for tag,seeds in [
            ("route_native:308-321:confirmation",range(3600,3696)),
            ("fit_squad:15-18,44:duo",duo(4608,4672)),
            ("door_probe:36-42",[5278,5286,5302,5318]),
            ("obstacle_transfer:23,62-65:duo",duo(11520,11648)),
            ("pair_budget:14:hunt-protected",range(17152,17168)),
            ("unseen_starts:145-147:aborted",[27911]),
            ("failure_timeline:17,28-36:N8",[27255,27262,27258,28526,27914,27251]),
            ("107+108+109:including-incomplete",[27255,27262])]:
        for s in seeds:
            n=names[s&1]
            g=refs[n][1](s)
            add(s,tag,n,g["home"],g["target"])
            if s in n8:
                old=next(x["fixture"] for x in metadata if x["seed"]==s and x["tier"]==8)
                require(all(g[k]==v for k,v in old.items()),"prior generator or N8 binding drift")
    require(data["history"]==exclusions and sorted(reserved)==data["reservedSeeds"],"history")
    require([r["seed"] for r in data["allSeeds"]]==list(range(110000,114096)),"contiguous interval")
    models={}
    proposals=[]
    segments={}
    for index,n in enumerate(names):
        make,draw=refs[n]
        all_by_key=defaultdict(list)
        accepted=defaultdict(list)
        status=Counter()
        for r in data["allSeeds"][index::2]:
            s=r["seed"]
            f=draw(s)
            key=make(f["target"],f["home"])
            level=8+((s%2 + s//2%2 + s//8%2)%2)
            require(r["key"]==key and f==r["raw"] and r["geometry"]==f"{n}:{f['home']}:{f['target']}"
                    and r["opening"]=="dda-duty-"+str(s) and r["tier"]==level,"geometry or seed drift")
            all_by_key[key].append(s)
            if s%16 in (3,7,10,14) and s not in reserved:
                accepted[key].append(s)
        fresh=sorted((min(seeds),key) for key,seeds in accepted.items() if key not in addresses)
        first=dict((k,s) for s,k in fresh[:8])
        for key,ss in all_by_key.items():
            models[key]=dict(layout=n,sourceRows=addresses.get(key,[]),seeds=ss,
                             duo8=accepted.get(key,[]),selected=first.get(key))
        chosen={s:("development" if i%2==0 else "evaluation-candidate") for i,(s,k) in enumerate(fresh[:8])}
        for r in data["allSeeds"][index::2]:
            s,key=r["seed"],r["key"]
            if s%4<2: reason="not-dual"
            elif s%16 not in (3,7,10,14): reason="not-N8"
            elif s in reserved: reason="prior-seed"
            elif key in addresses: reason="prior-geometry"
            elif s>min(accepted[key]): reason="repeat-geometry"
            elif s not in chosen: reason="beyond-cap"
            else:
                reason=chosen[s]
                f=dict(r["raw"],hunterKit=0)
                proposals.append(dict(seed=s,opening=r["opening"],geometry=r["geometry"],key=key,
                    layoutSha256=p.DIGESTS[n],split=reason,identity=p.ROLES,fixture=f,
                    rooms=[f["home"]]*2+[f["target"]],offsets=[f["side"]*x for x in (-70,-30,100)],
                    ready=False,status="pending-engine-integration"))
            require(r["status"]==reason,"wrong assignment")
            status[reason]+=1
        touched=set()
        trail=[]
        for r in exclusions:
            if r["layout"]!=n:
                continue
            tag=r["source"].split(":")[0]
            if not trail or trail[-1]["source"]!=tag:
                trail.append(dict(source=tag))
            touched.add(r["key"])
            trail[-1]["remaining"]=len(set(accepted)-touched)
        segments[n]=trail
        splits={k:list(chosen.values()).count(k) for k in ("development","evaluation-candidate")}
        expected=dict(total=2048,duo=1024,duo8=512,afterSeed=sum(map(len,accepted.values())),
                      afterGeometry=sum(len(accepted[k]) for _,k in fresh),allGroups=len(all_by_key),
                      dual8Groups=len(accepted),priorGroups=len(touched),priorInDual8=len(set(accepted)&touched),
                      staticUpper=len(fresh),splits=splits,gapToTwo={k:max(0,2-c) for k,c in splits.items()},
                      removedOrAssigned=dict(status),ready=0,confirmedIndependent=0)
        require(expected==record["summary"]["layouts"][n],"summary")
    require(data["groups"]==models and sorted(proposals,key=lambda r:r["seed"])==data["proposals"],"partition")
    require(not reserved.intersection(range(110000,114096)) and
            len({r["key"] for r in proposals})==len(proposals)<=16 and
            not any(r["key"] in addresses for r in proposals),"collision")
    require(record["summary"]==p.summary(data),"header")
    return dict(verified=True,plan=p.sha(plan),census=p.sha(raw),groups=len(models),priorGroups=len(addresses),
                metadataRows=len(metadata),reservedSeeds=len(reserved),checkedSeeds=4096,
                scheduled=len(proposals),allocations=[(q["seed"],q["split"]) for q in data["proposals"]],
                cumulative=segments,trainingAuthorized=False,ready=False,completeHistoricalCoverage=False)


if __name__=="__main__":
    sys.stdout.buffer.write(p.dump(audit(Path(sys.argv[1]),Path(sys.argv[2]))))
