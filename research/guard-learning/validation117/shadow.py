"""117-V. Ordered two-policy shadow reader, deliberately independent of outcome and optimizer."""
import argparse
from collections import Counter
from fractions import Fraction as F
import hashlib
import io
import json
import math
from pathlib import Path, PurePosixPath
import sys
import zipfile

VERSION = "ordered-shadow/117-V.1"
LIB = Path.home() / "Library/Application Support/Deep-Diving-Armory/ResearchArchives"
PARENT = "policy110-20261214-8FdRtjJx"
NATIVE = "probe115-pass-20261214-JN9StBSI"
CHILD = "team-feedback-116V-cQUVwmb9"
ZIPS = {PARENT:"0db9e89df6bbcd409c725f043dbf2bb243964b6686278937e2584d7c5e7c7996",
        NATIVE:"01ff56c8ddd7d17f8afac54f7c311026efbbe1daf4da46971f79e6b8bef1fa75",
        CHILD:"0e0a62e3e99a5cfb9701c70acf82b7c61992f59ed5ec10a4cd45fc085025489c"}
MODELS = {8:"845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6",
          9:"3b626f7894531c7d4d31b93c3c377ff345af57bbda36d4ca95b6623d03bc4d8e"}
STATES = {8:"46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9",
          9:"5dba222310088ce86ce2d8a0d840c9e650e07599bfa2b2d6fb86803d0d4d9749"}
RECEIPT = {8:"0bbd807f1d25351f5da2b71dbf162ff1c937c56e48ea3093b6bf09e7fcea09cb",
           9:"74f278aaba54ed3baf6dcc1d7f93980853a5d1675a87b55b7eab34c91a9d7068"}
SEATS = ("h0","h1")
TOL = 2e-12


def need(ok, at):
    if not ok:
        raise ValueError(at)


def encode(x):
    return json.dumps(x,allow_nan=False,separators=(",",":"),sort_keys=True).encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def parse(x):
    def unique(pairs):
        d=dict(pairs)
        need(len(d)==len(pairs),"duplicate-key")
        return d
    def bad(_):
        raise ValueError("nonfinite")
    return json.loads(x,object_pairs_hook=unique,parse_constant=bad)


def exact(x,y,at):
    need(encode(x)==encode(y),at)


def finite(x):
    return type(x) in (float,int) and math.isfinite(x)


def pinned(p,h):
    need(not p.is_symlink() and p.is_file(),"file")
    data=p.read_bytes()
    need(sha(data)==h,"external-pin")
    return data


def opened(path,h):
    z=zipfile.ZipFile(io.BytesIO(pinned(path,h)))
    need(len(z.namelist())==len(set(z.namelist())),"duplicate-zip")
    return z


def member(z,name,h):
    f=z.getinfo(name)
    need(not f.is_dir() and (f.external_attr>>28)!=10,"member")
    data=z.read(f)
    need(sha(data)==h,"member:"+name)
    return data


def models(lib):
    with opened(lib/(PARENT+".zip"),ZIPS[PARENT]) as z:
        m8=member(z,"primary/model-8.json",MODELS[8])
        s8=member(z,"primary/state-8.json",STATES[8])
        need(parse(z.read("finish.json"))["final"]==STATES[8],"110-final")
    with opened(lib/(NATIVE+".zip"),ZIPS[NATIVE]) as z:
        need(member(z,NATIVE+"/policy.json",MODELS[8])==m8 and
             member(z,NATIVE+"/state.json",STATES[8])==s8,"behavior-ancestry")
        old=parse(member(z,NATIVE+"/receipt.json",RECEIPT[8]))
        need(old["episode"]=="p115-27255-01" and old["status"]=="PASS" and old["authorized"] is False,
             "native-source")
    with opened(lib/(CHILD+".zip"),ZIPS[CHILD]) as z:
        m9=member(z,CHILD+"/model-9.json",MODELS[9])
        s9=member(z,CHILD+"/state-9.json",STATES[9])
        r=parse(member(z,CHILD+"/receipt.json",RECEIPT[9]))
        need(r["source"]==ZIPS[NATIVE] and r["episode"]==old["episode"] and r["status"]=="PASS"
             and r["updates"]==1 and r["activeAuthorization"] is False and r["step"]==[8,9]
             and r["cursor"]==[160,204] and r["model"]==MODELS[9] and r["checkpoint"]==STATES[9],
             "native-step")
    out={}
    for step,m,s in ((8,m8,s8),(9,m9,s9)):
        obj,state=parse(m),parse(s)
        need(obj["step"]==state["step"]==step and state["seed"]==110 and
             state["cursor"]=={8:160,9:204}[step] and state["policy"]==MODELS[step]
             and obj["schema"]=="ordered-six-residual/1" and obj["base"]==[1,0,0,4,1,.5]
             and len(obj["theta"])==64 and all(map(finite,obj["theta"])),"model")
        exact(state["model"],obj,"snapshot")
        if step==9:
            need(state["previous"]==STATES[8] and obj["parent"]==MODELS[8],"parent")
        out[step]=obj
    return out


def manifest(m):
    need(set(m)==set("schema archive root journal episode opening geometry behavior model state seed start entry files".split())
         and m["schema"]==VERSION and m["seed"]==110 and type(m["behavior"]) is int
         and m["behavior"] in MODELS and m["model"]==MODELS[m["behavior"]]
         and m["state"]==STATES[m["behavior"]],"manifest-model")
    for key in ("root","journal","episode","opening","geometry","entry"):
        need(type(m[key]) is str and m[key],"manifest-key")
    for k in ("root","journal"):
        p=PurePosixPath(m[k])
        need(str(p)==m[k] and len(p.parts)==1 and not p.is_absolute() and m[k]!="..","scope")
    need(not m["episode"].startswith("fixture") and type(m["start"]) is int and
         0<=m["start"]<2**63 and set(m["files"])=={"events","runtime","route_inputs","ranks"},"manifest-stream")
    return m


def streams(archive,m):
    manifest(m)
    step=m["behavior"]
    with opened(archive,m["archive"]) as z:
        p=m["root"]+"/"
        member(z,p+"policy.json",MODELS[step])
        member(z,p+"state.json",STATES[step])
        result={}
        for name,h in m["files"].items():
            data=member(z,p+m["journal"]+"/"+name+".jsonl",h)
            need(not data or data.endswith(b"\n"),"truncated:"+name)
            result[name]=[parse(l) for l in data.splitlines()]
    return result


def uniform(counter):
    return (int(sha(f"sample/110/{counter}".encode())[:13],16)+.5)/2**52


def dot(w,x):
    a=0.
    for v,y in zip(w,x):
        a+=v*y
    return a


def forward(model,xs,mask):
    """Only the six columns and legality enter the scorer."""
    need(len(xs)==len(mask)<=64 and all(type(y) is bool for y in mask) and
         (not xs or any(mask)),"mask")
    w=model["theta"]
    scores=[]
    for x in xs:
        need(type(x) is list and len(x)==6 and all(finite(a) and 0<=a<=1 for a in x) and
             x[3] in [1/i for i in range(1,7)] and x[5] in [.2,.4,.6,.8,1.],"features")
        h=[math.tanh(dot(w[i:i+6],x)+w[i+6]) for i in range(0,56,7)]
        scores.append(dot(model["base"],x)+dot(w[56:],h))
    active=[i for i,b in enumerate(mask) if b]
    best=max(active,key=scores.__getitem__,default=-1)
    masses=[math.exp(y-scores[best]) if f else 0. for f,y in zip(mask,scores)]
    # Mirror managed binary64 accumulation, including older Python versions.
    total=0.
    for y in masses:
        total+=y
    return scores,[y/total for y in masses],best


def cdf(prob):
    if not prob:
        return []
    need(all(finite(v) and 0<=v<=1 for v in prob) and abs(math.fsum(prob)-1)<TOL,"distribution")
    last=max(i for i,x in enumerate(prob) if x>0)
    mass=0.
    edges=[]
    for i,x in enumerate(prob):
        mass+=x
        edges.append(1. if i>=last else min(1.,mass))
    return edges


def select(prob,u):
    need(finite(u) and 0<=u<1,"uniform")
    return next((i for i,x in enumerate(cdf(prob)) if u<x),-1)


def overlap(p,q):
    """Exact measure for the binary64 cumulative thresholds, not an MC estimate."""
    need(len(p)==len(q)>0,"pair")
    a=b=F(0)
    match=F(0)
    for x,y in zip(map(F,cdf(p)),map(F,cdf(q))):
        match+=max(0,min(x,y)-max(a,b))
        a,b=x,y
    return 1-match


def outer(m,env):
    ev,raw=env["events"],env["runtime"]
    need(ev and raw and ev[0]["kind"]=="boot" and ev[1]["kind"]=="binding" and
         ev[-1]["kind"]=="done" and ev[0]["data"]["entry"]==m["entry"] and
         "fixture" not in ev[0]["data"],"envelope")
    pid=ev[0]["pid"]
    need(type(pid) is int and pid>0,"pid")
    stage=None
    active=False
    life=False
    uses=[]
    t=0
    pending=[]
    for i,x in enumerate(ev,1):
        k=x["kind"]
        if k=="load":
            need(not active and x["data"]["seed"]==m["opening"],"load")
            active=True
        need(x["game"]==(m["episode"] if active else "") and x["pid"]==pid and
             type(x["tick"]) is int and x["tick"]>=t,f"event-scope:{i}")
        t=x["tick"]
        if k=="binding":
            need(i==2,"rebind")
            exact(x["data"],dict(episode=m["episode"],cursor=m["start"],policy=m["model"],state=m["state"]),
                  "binding")
        if k=="stage":
            need(active and stage is None,"stage")
            stage=x["data"]["ids"]
            need(len(set(stage))==len(stage)==3 and all(type(v) is int and v>0 for v in stage),"stage-ids")
        if k=="life_start":
            need(stage and not life and x["data"]["ids"]==stage and
                 x["data"]["episode"]==m["episode"],"life")
            life=True
        if k=="life_request":
            need(life and not pending and t>0,"request")
            pending=[i,t,x["data"]]
        elif k=="neural":
            need(len(pending)==3 and i==pending[0]+1 and t==pending[1],"neural")
            pending.append(x["data"])
        elif k=="choice":
            need(len(pending)==4 and i==pending[0]+2 and t==pending[1],"choice")
            uses.append((*pending,x["data"]))
            pending=[]
        elif k in ("fault","done","boot"):
            need((k=="done" and i==len(ev)) or (k=="boot" and i==1),"fault")
    need(life and not pending and raw[0]["channel"]=="starts" and raw[0]["data"]["ids"]==stage[:2]
         and raw[0]["data"]["episode"]==m["episode"],"identities")
    exact([ev[-1]["data"]["policy"],ev[-1]["data"]["cursor"]],
          [m["model"],m["start"]+len(uses)],"end-clock")
    for tag in ("route_inputs","ranks"):
        exact([r["data"] for r in raw if r["channel"]==tag],env[tag],tag+"-copy")
    return stage,uses


def input_rows(m,env):
    """New requests follow the global journal. Outer cache hits never advance it."""
    stage,uses=outer(m,env)
    raw=env["runtime"]
    t=0
    totals=Counter()
    calls=Counter()
    outercalls=Counter()
    seq=Counter()
    last={}
    bindings=set()
    rows=[]
    i=0

    def take(k):
        nonlocal i
        need(i<len(raw) and raw[i]["channel"]==k and raw[i]["frame"]==t,f"expected:{i+1}:{k}")
        i+=1
        return raw[i-1]["data"]

    for j,r in enumerate(raw,1):
        need(type(r["ordinal"]) is int and r["ordinal"]==j and r["episode"]==m["episode"] and
             type(r["frame"]) is int and r["frame"]>=t,f"runtime:{j}")
        t=r["frame"]
    while i<len(raw):
        k,t=raw[i]["channel"],raw[i]["frame"]
        if k=="execution" and raw[i]["data"]["legal"] is None:
            data=take(k)
            seat=data["seat"]
            need(seat in last and last[seat]==data["goal"] and data["seq"]==seq[seat]+1,"restore")
            seq[seat]+=1
            totals["restored"]+=1
            continue
        if k!="enter":
            need(k in ("starts","actions","switches","seek_enter","callback","callback_return",
                       "seek_return","closure","senses","positions"),f"orphan:{i+1}")
            if k=="starts":
                need(i==0,"duplicate-start")
            i+=1
            continue
        enter=take("enter")
        seat=enter["seat"]
        outercalls[seat]+=1
        need(seat in SEATS and enter["call"]==outercalls[seat],"seat-call")
        if raw[i]["channel"]=="return":
            need(seat in last,"cache-empty")
            exact(take("return"),dict(seat=seat,call=outercalls[seat],target=last[seat]),"cache")
            totals["cached"]+=1
            continue
        if raw[i]["channel"]=="actions":
            take("actions")
        need(take("before")["seat"]==seat,"before")
        loc=i+1
        req=take("route_inputs")
        rank=take("ranks")
        wire=req["wire"]
        bind=sha(wire.encode())
        need(bind==req["binding"] and bind not in bindings,f"wire:{loc}")
        bindings.add(bind)
        obj=parse(wire)
        ctx,packet=obj["context"],obj["packet"]
        legal=ctx["legal"]
        need(type(legal) is list and len(legal)==len(set(legal)) and
             all(type(x) is int and x>0 and x!=enter["origin"] for x in legal),"legal")
        calls[seat]+=1
        expected=dict(game=m["episode"],opening=m["opening"],geometry=m["geometry"],frame=t,seat=seat,
                      seq=seq[seat]+1,call=calls[seat],origin=enter["origin"],legal=legal)
        xs=[r["values"] for r in packet["rows"]]
        exact(obj,dict(context=expected,packet=dict(version="route-descriptor/1",
              rows=[dict(id=j,values=x) for j,x in zip(legal,xs)])),f"packet:{loc}")
        need(len(xs)==len(legal) and len(rows)<len(uses),"count")
        # In this protocol legal[] is the complete unpadded list. Any explicit mask must be bound.
        mask=req.get("mask",[True]*len(xs))
        need(set(req) in ({"binding","wire"},{"binding","wire","mask"}),"request-fields")
        line,frame,actor,out,ch=uses[len(rows)]
        need(frame==t,"request-clock")
        slot=SEATS.index(seat)
        exact(actor,dict(id=stage[slot],seq=ctx["seq"],slot=slot),f"actor:{loc}")
        tk={k:ctx[k] for k in ("game","seat","seq","call","frame")}
        tk["binding"]=bind
        exact(out["ticket"],tk,f"ticket:{loc}")
        exact([rank[x] for x in ("episode","seat","seq","frame","id","room","legal")],
              [m["episode"],seat,ctx["seq"],t,stage[slot],enter["origin"],legal],f"rank:{loc}")
        scores=rank["scores"]
        need(len(scores)==len(legal) and all(map(finite,scores)),"N-scores")
        n=scores.index(max(scores)) if scores else -1
        original=legal[n] if n>=0 else 0
        need(rank["original"]==original and rank["pick"]["status"]=="external","N")
        chosen=out["index"]
        need(type(chosen) is int and ((not legal and chosen==-1) or
             (0<=chosen<len(legal) and len(mask)==len(legal) and mask[chosen] is True)),"illegal")
        goal=legal[chosen] if legal else 0
        exact([rank["pick"]["actual"],out["target"]],[goal,goal],"target")
        exact(ch,dict(n=len(rows)+1,count=len(legal),ticket=tk,index=chosen,target=goal,nIndex=n,
                        original=original,policy=m["model"]),"consumption")
        if legal:
            seq[seat]+=1
            last[seat]=goal
            exact(take("execution"),dict(seat=seat,seq=seq[seat],origin=ctx["origin"],goal=goal,
                                         legal=legal),"execution")
            if raw[i]["channel"]=="actions":
                take("actions")
        exact(take("return"),dict(seat=seat,call=outercalls[seat],target=goal or None),"returned")
        rows.append((loc,line,seat,t,bind,xs,mask,n,out))
    need(len(rows)==len(uses) and raw[-1]["channel"]=="positions" and
         [r["channel"] for r in raw[-3:]]==["closure","senses","positions"],"coverage")
    return rows,dict(cached=totals["cached"],restored=totals["restored"])


def model_result(net,xs,mask,u,n):
    scores,p,g=forward(net,xs,mask)
    count=sum(mask)
    a=select(p,u)
    summary=dict(greedy=g,pick=a,top=max(p,default=None),distribution=sha(encode(p)))
    if count:
        kl=math.log(count)+math.fsum(x*math.log(x) for x in p if x)
        summary.update(entropyGap=kl,excess=max(p)-1/count,
                       sameModelIndependent=1-math.fsum(x*x for x in p),
                       greedyN=g==n,drawN=a==n,massN=p[n])
    return summary,scores,p


def check_receipt(out,net,mask,xs,count,u,ev,scores,p,info,at):
    need(out["policy"]==MODELS[net] and out["maskHash"]==sha(encode(mask)),f"policy-mask:{at}")
    exact([out["counter"],out["draw"]],[count,u],f"clock:{at}")
    legacy=max([i for i,b in enumerate(mask) if b],key=lambda i:dot([1,0,0,4,1,.5],xs[i]),default=-1)
    exact([out["legacy"],ev["greedy"],ev["index"],out["index"]],
          [legacy,info["greedy"],info["pick"],info["pick"]],f"index:{at}")
    errors={}
    for k,vals in (("scores",scores),("probabilities",p)):
        a=ev[k]
        need(len(a)==len(vals) and all(map(finite,a)),f"shape:{at}")
        errors[k]=max([abs(x-y) for x,y in zip(a,vals)]+[0.])
        need(errors[k]<=TOL,f"{k}:{at}")
    vec=ev["probabilities"]
    need(all((0<x<=1 if b else x==0) for x,b in zip(vec,mask)) and
         (not vec or abs(math.fsum(vec)-1)<=TOL) and select(vec,u)==out["index"],f"sampling:{at}")
    need(out["probability"]==ev["probability"]==(vec[out["index"]] if vec else 0),f"p:{at}")
    return errors


def compare(m,env,nets):
    manifest(m)
    data,cache=input_rows(m,env)
    rows=[]
    divergent=False
    for offset,(loc,line,seat,frame,bind,xs,mask,n,out) in enumerate(data):
        count=m["start"]+offset
        need(count<2**63,"overflow")
        u=uniform(count)
        pair={i:model_result(nets[i],xs,mask,u,n) for i in (8,9)}
        me=pair[m["behavior"]]
        err=check_receipt(out,m["behavior"],mask,xs,count,u,out["evaluation"],me[1],me[2],me[0],loc)
        a,_,p=pair[8]
        b,_,q=pair[9]
        change=a["pick"]!=b["pick"]
        row=dict(seat=seat,frame=frame,input=loc,request=line,binding=bind,counter=count,draw=u,
                 k=sum(mask),columns=sha(encode([xs,mask])),hand=n,parent=a,child=b,error=err,
                 different=change,prefix="conditional" if divergent else ("first" if change else "shared"))
        if sum(mask)>1:
            delta=overlap(p,q)
            row.update(common=float(delta),fraction=[delta.numerator,delta.denominator],
                       tv=math.fsum(abs(x-y) for x,y in zip(p,q))/2,
                       independent=1-math.fsum(x*y for x,y in zip(p,q)))
        rows.append(row)
        divergent|=change
    return dict(schema=VERSION,source=m["archive"],episode=m["episode"],behavior=m["behavior"],
                anchor={str(k):dict(model=MODELS[k],state=STATES[k]) for k in (8,9)},
                start=m["start"],next=m["start"]+len(rows),cache=cache,rows=rows,summary=summarize(rows))


def stratum(rows):
    multi=[x for x in rows if x["k"]>1]
    def mean(xs):
        return math.fsum(xs)/len(multi) if multi else None
    s=dict(requests=len(rows),empty=sum(r["k"]==0 for r in rows),forced=sum(r["k"]==1 for r in rows),
           multi=len(multi),legal=sum(r["k"] for r in rows),
           changed=sum(r["different"] for r in multi),greedyChanges=sum(
               r["parent"]["greedy"]!=r["child"]["greedy"] for r in multi))
    for k in ("common","tv","independent"):
        s[k]=mean(r[k] for r in multi)
    s["drawRate"]=mean(r["different"] for r in multi)
    s["uniformTop"]=mean(1/r["k"] for r in multi)
    for side in ("parent","child"):
        s[side]={k:mean(r[side][k] for r in multi)
                 for k in ("top","entropyGap","excess","sameModelIndependent","massN")}
        s[side].update({k:sum(r[side][k] for r in multi) for k in ("greedyN","drawN")})
    return s


def summarize(rows):
    first=next((i for i,r in enumerate(rows) if r["different"]),None)
    return dict(all=stratum(rows),seats={s:stratum([r for r in rows if r["seat"]==s]) for s in SEATS},
        shared=len(rows) if first is None else first,
        first=None if first is None else {k:rows[first][k] for k in ("counter","seat","frame","input","request")},
        conditional=0 if first is None else len(rows)-first-1,
        maxError={k:max((r["error"][k] for r in rows),default=None) for k in ("scores","probabilities")})


def guard(event,args):
    if event=="open":
        import os
        need(not args[2] & (os.O_CREAT|os.O_TRUNC|os.O_WRONLY|os.O_RDWR|os.O_APPEND),"read-only")
    if event.startswith(("socket.","subprocess.","os.system","os.exec","os.spawn","ctypes.",
                         "os.remove","os.rename","os.mkdir","os.link","os.chmod")):
        raise RuntimeError("offline")


def run(archive,plan,pin,lib=LIB):
    m=manifest(parse(pinned(plan,pin)))
    return compare(m,streams(archive,m),models(lib))


if __name__=="__main__":
    need(sys.flags.isolated and sys.dont_write_bytecode,"flags")
    ap=argparse.ArgumentParser()
    ap.add_argument("--archive",type=Path,required=True)
    ap.add_argument("--plan",type=Path,required=True)
    ap.add_argument("--pin",required=True)
    ap.add_argument("--library",type=Path,default=LIB)
    args=ap.parse_args()
    sys.addaudithook(guard)
    sys.stdout.buffer.write(encode(run(args.archive,args.plan,args.pin,args.library))+b"\n")

