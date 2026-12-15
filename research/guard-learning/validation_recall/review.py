"""Cold replay of the two sealed offline bundles. No optimizer, game, or training import."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parent))
from oracle import (ROOT, parents, strict, pinned, require, history, Observation, restrict,
                    scalar, score, projection)
from reference import match, same, domain

PROJ="f0f2230c4ffe9fcbf96063cf0ffbb09a560bbe155300b692a95dd6ec87b66b9f"
SYN="497d981cc646e5b5448dc7565f2a3c1f21bc69b7db1a06187c9597fb67adb7d9"
ENG="0434d79e1b2a81ba6b6e1a0f27e2cc368195e61b2bb4461d46b4b75a8615d259"


def read(path,pin):
    pinned(path.read_bytes(),pin)
    with zipfile.ZipFile(path) as z:
        files={}
        for line in z.read("evidence/SHA256SUMS").decode().splitlines():
            h,n=line.split("  ",1)
            require(n not in files and ".." not in Path(n).parts and not Path(n).is_absolute(),"member")
            files[n]=pinned(z.read("evidence/"+n),h)
            if n.split("/")[0] in ("intent_recall","intent_graph","intent_modules","intent_port","recall_host"):
                require((ROOT/n).read_bytes()==files[n],"source "+n)
        require(len(files)+1==len(z.namelist()),"inventory")
    return files


def convert(a):
    # Reconstruct legal IDs and six-hop reachability independently of the stored x.
    ids=a["ids"]
    here=a["at"]
    _,legal=domain(ids,a["links"],here)
    require(legal==a["legal"],"domain")
    v,vk,ox,ok,_,_=a["extra"]
    o=dict(a,goal=a["keep"],legal=[ids[i] for i in legal],vitality=v if vk else None,
           maximum=1.,oxygen=100*ox if ok else None)
    sig=a["signal"]
    view=Observation(a["now"],tuple(ids),ids[here],tuple(a["own"]),
        None if sig is None else tuple(sig[k] for k in ("goal","age","confirmed","covered")))
    return o,view


def audit(syn,eng):
    g1,g2=parents()
    for name,h in (("read_policy.json","b5fe40d3678c3f74889c2bb6574478b25f733666eba883d9a7a04d0663b588d1"),
                   ("READ.md","f419a5e611d8e6ec8a23cd718dec7b6117a83bd9f7043934cc5b08750d03c938")):
        pinned((ROOT/"intent_recall"/name).read_bytes(),h)
    m=projection(syn["intent_recall/model.json"],PROJ)
    def raw(k):
        return list(map(strict,eng["sample/"+k+".jsonl"].splitlines()))
    inputs,vectors=raw("input"),raw("vectors")
    require(len(inputs)==len(vectors)==234,"trace count")
    sessions={}
    dead=set()
    errors=defaultdict(float)
    zero=commits=observations=0
    probes=Counter()
    for no,(a,b) in enumerate(zip(inputs,vectors),1):
        scope=tuple(a["scope"])
        require(scope not in dead and b["scope"]==a["scope"],"lifecycle")
        if a.get("op")=="release":
            require(scope in sessions and b["released"] is True,"termination")
            del sessions[scope]
            dead.add(scope)
            continue
        observations+=1
        prefix,h=sessions.setdefault(scope,([], [0.]*64))
        o,v=convert(a)
        rows=history(prefix,v)
        mode=a["mode"]
        require(a["old"] is None and mode==b["mode"] and b["commit"] is a["commit"],"trace")
        readable=([mode=="raw"]*len(rows) if mode!="guarded" else
                  [u>0 for u,_ in restrict(o,[(1.,0.)]*len(rows))])
        used=[r if allow else (0.,0.) for r,allow in zip(rows,readable)]
        require(readable==b["readable"],"read mask")
        y=scalar(g1,o,h,m,used)
        expected=dict(rows=list(map(list,rows)),used=list(map(list,used)),encoded=y["encoded"],u=y["u"],
                addition=y["offsets"],first=y["first"],nodes=y["nodes"],after=y["after"],fused=y["fused"],
                scores=y["allScores"],value=y["value"])
        for k,out in expected.items():
            errors[k]=max(errors[k],match(b[k],out,k))
        require(a["ids"][b["choice"]]==y["goal"],"selection")
        require(len(a["probes"])==len(b["modules"])==2,"G2 probes")
        for test,res in zip(a["probes"],b["modules"]):
            i=test["node"]
            require(res["node"]==i,"probe node")
            for k,x in zip(("space","cooperation","state","interaction"),test["local"]):
                val=score(g2[k],y["fused"],y["nodes"][i],x)
                errors[k]=max(errors[k],match(res[k],val,k))
                probes[k]+=1
        if mode=="off":
            base=b
        else:
            require(base["scope"]==b["scope"] and base["after"]==b["after"],"GRU")
            if not any(any(row) for row in used):
                for k in ("encoded","u","first","nodes","after","fused","scores","value","choice","modules"):
                    require(same(base[k],b[k]),"nonzero effect "+k)
                zero+=1
        if a["commit"]:
            prefix.append(v)
            sessions[scope]=prefix,y["after"]
            commits+=1
    require(not sessions and len(dead)==6,"release")
    i,j=41,84
    require(all(inputs[i][k]==inputs[j][k] for k in inputs[i] if k!="scope") and
            inputs[i]["signal"] is None and vectors[i]["after"]==vectors[j]["after"],"matched view")
    def picked(index):
        r=vectors[index]
        return r["ids"][r["choice"]]
    choices=[[picked(n-2),picked(n-1),picked(n)] for n in (i,j)]
    require(choices==[[202,202,202],[202,303,303]],"history separation")
    pairs=strict(syn["results/three-way.json"])["records"]
    counts=Counter()
    for row in pairs:
        name=row["case"]
        counts[name]+=1
        if name!="old_only":
            require(row["off"]==row["guarded"] and row["equal"] and row["equalG2"],"guard failed")
        else:
            require(row["guarded"]=="old","forgot the location")
    require(len(counts)==8 and set(counts.values())=={128},"synthetic coverage")
    conflict=sum(x["raw"]=="old" and x["off"]=="new" for x in pairs if x["case"]=="new_confirmed")
    return dict(source=[SYN,ENG],observations=observations,releases=len(dead),commits=commits,
            unchanged=zero,g2=probes,errors=dict(errors),options=choices,series=counts,
            rawConflicts=conflict,accepted="guarded_offline_only",engine=False,updates=0)


if __name__=="__main__":
    print(json.dumps(audit(read(Path(sys.argv[1]),SYN),read(Path(sys.argv[2]),ENG)),
                     sort_keys=True,separators=(",",":"),allow_nan=False))
