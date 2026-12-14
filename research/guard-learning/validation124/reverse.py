"""Read per-actor/projection indexes. No imports of the forward implementation."""
from collections import defaultdict
from math import isclose
import struct
from basis import ROLES,SEATS,ALL,TOL,need,sha,parse,enc


def projections(b):
    ev=b["E"]
    rt=b["R"]
    ep=b["job"]["episode"]
    events=defaultdict(list)
    for n,x in ev.items():events[x["kind"]].append(n)
    def ed(n):return ev[n]["data"]
    def rd(n):return rt[n]["data"]
    def when(n):return rt[n]["frame"]
    def event(k):
        line,=events[k]
        return line
    stage=event("stage")
    people=ed(stage)["ids"]
    first=ev[event("binding")]["worlds"]
    out={k:[] for k in ALL}
    def log(k,n,val,time=None,rtag=False,sub=None):
        label=("R" if rtag else "E")+str(n)
        out[k].append([label+(f"#{sub}" if sub else ""),time,val])
    out["layout"]=[["J"+str(ed(event("binding"))["index"]+1),None,
                    {k:b["job"][k] for k in b["job"] if k!="episode"}]]
    graph=ed(event("graph"))
    log("graph",event("graph"),graph)
    u=event("loaded")
    l=ed(u)
    log("load",u,[l["level"],l["sub"],l["entities"],l["bodies"],l["ways"],l["round"],l["difficulty"]])
    log("engineSeed",u,l["random"])
    s=ed(stage)
    log("setup",stage,[ev[stage]["worlds"]-first,s["round"]],0)
    log("preClock",stage,[s["global"],s["physics"],ev[stage]["worlds"]],0)
    log("profile",stage,[dict(v,id=name) for v,name in zip(s["profile"],ROLES)],0)
    for n in events["placement"]:
        p=ed(n)
        need([x["id"] for x in p["positions"]]==people,"placement",n)
        log("placement",n,[ev[n]["worlds"]-first,p["round"],p["bodies"],
                           [dict(x,id=role) for x,role in zip(p["positions"],ROLES)]])
    for n in events["life_sample"]:
        log("clock",n,[ed(n)[k]-s[k] for k in ("round","global","physics")],ev[n]["tick"])
    for i,role in enumerate(ROLES):
        for n in events["life_motion"]:
            t=ev[n]["tick"]
            r=[v for v in ed(n)["positions"] if v["id"]==people[i]]
            if r:
                x,=r
                log("xy/"+role,n,[x["x"],x["y"]],t)
                log("room/"+role,n,x["hull"],t)
                log("path/"+role,n,x["path"],t)
            else:
                need(any(v["slot"]==i for v in ed(n)["refs"]),"absence",n)
    kinds=defaultdict(list)
    for n in sorted(rt):kinds[rt[n]["channel"]].append(n)
    head,=kinds["starts"]
    need(rd(head)["ids"]==people[:2],"spawn roster")
    log("spawn",head,rd(head)["initial"],when(head),True)
    for n in kinds["positions"]:
        for i,x in enumerate(rd(n)["positions"],1):
            log("selfTrack",n,x[1:],x[0],True,i)
    decisions=[]
    for n in kinds["ranks"]:
        a=rd(n)
        seat=a["seat"]
        suffix="/"+seat
        tm=when(n)
        env=rd(n-1)
        wire=parse(env["wire"])
        c=wire["context"]
        decision=events["choice"][len(decisions)]
        req=decision-2
        row=ed(decision)
        need(a["id"]==people[SEATS.index(seat)] and ep==a["episode"]==c["game"] and
             sha(env["wire"].encode())==row["ticket"]["binding"]==env["binding"] and
             row["ticket"]["seat"]==seat==c["seat"] and tm==ev[req]["tick"]==c["frame"],"ticket",n)
        legal=[u["id"] for u in wire["packet"]["rows"]]
        vals=[u["values"] for u in wire["packet"]["rows"]]
        i=row["index"]
        goal=rd(n+2)["target"]
        need(legal==a["legal"] and goal==rd(n+1)["goal"]==row["target"]==legal[i] and
             a["scores"].index(max(a["scores"]))==i,"winner",n)
        log("requests",n,[seat,a["seq"],c["call"]],tm,True)
        log("legal"+suffix,n-1,legal,tm,True)
        log("six"+suffix,n-1,vals,tm,True)
        log("context"+suffix,n,[a[k] for k in ("seq","room","x","received","previousSeq")],tm,True)
        if a["prefix"] is not None:log("firstContext",n,a["prefix"],tm,True)
        rank=[k for val,k in sorted((-x,j) for j,x in enumerate(a["scores"]))]
        for key,v in zip(("score","order","index","goal"),(a["scores"],rank,i,goal)):
            log(key+suffix,n,v,tm,True)
        decisions.append(dict(t=tm,s=seat,n=n,req=req,seq=a["seq"],id=a["id"],legal=legal,six=vals,
                              scores=a["scores"],idx=i,goal=goal))
    for i,seat in enumerate(SEATS):
        def own(k):
            return [n for n in kinds[k] if rd(n).get("actor",rd(n).get("seat"))==seat]
        def push(k,n,x):
            log(k+"/"+seat,n,x,when(n),True)
        for n in own("enter"):push("calls",n,[rd(n)["call"],rd(n)["origin"]])
        for n in own("before"):
            closed=[m for m in own("actions") if m<n]
            val=rd(closed[-1]) if closed else None
            need(rd(n)["previous"]==val,"reply",n)
            push("previous",n,None if val is None else {k:v for k,v in val.items() if k!="episode"})
        for k,name in (("execution","execution"),("return","returns"),("actions","closed"),("switches","switches")):
            for n in own(k):
                push(name,n,{k:v for k,v in rd(n).items() if k!="episode"})
        for n in own("callback"):push("callbacks",n,rd(n))
        for n in own("actions"):
            a=rd(n)
            if a["issued"] is not None:
                m=min(m for m in own("callback") if rd(m)["seq"]==a["seq"])
                need(when(m)==a["issued"],"issued",n)
                push("sent",m,rd(m))
        for n in kinds["senses"]:
            for h,x in enumerate(rd(n)["observations"],1):
                if x[1]==people[i]:
                    log("senses/"+seat,n,x[2:],x[0],True,h)
    return out,decisions,graph


def prove_scores(snapshot,graph,weights,reference):
    def single(f):return struct.unpack("f",struct.pack("f",f))[0]
    w=list(map(single,weights))
    keys=[]
    bases=[]
    for i,(room,feat,num) in enumerate(zip(snapshot["legal"],snapshot["six"],snapshot["scores"])):
        g=graph["ids"].index(room)
        d=min(len(graph["links"][g]),5)
        z=(2654435761*(g+1))%(2**32) ^ (2246822519*snapshot["id"])%(2**32)
        code=((z ^ (z//65536))*3266489917)%65536
        parts=[a*v for a,v in zip(w,feat)]
        parts[3]=single(w[3]/int(1/feat[3]+.5))
        parts[5]=single(w[5]*d)/5.0
        base=sum(parts)
        vals=reference["rows"][i]
        need((vals["room"],vals["ix"],vals["graphIx"],vals["code"],vals["score"])==(room,i,g,code,num)
             and abs(vals["tie"]-code/1e10)<1e-20 and abs(base-vals["base"])<=TOL and
             all(abs(x-y)<=TOL for x,y in zip(parts,vals["components"])) and
             abs((num-code/1e10)-base)<=TOL and abs(vals["residual"])<=TOL,"score",room)
        keys.append((num,-i,room))
        bases.append(base)
    keys.sort(reverse=True)
    need(reference["top"]==keys[0][2] and reference["runner"]==keys[1][2] and
         reference["margin"]==keys[0][0]-keys[1][0] and
         reference["exactTop"]==[room for z,_,room in keys if z==keys[0][0]] and
         reference["baseTop"]==[r for r,c in zip(snapshot["legal"],bases) if c==max(bases)],"margins")


def verify(pair,report):
    (a,f,left),(b,g,right)=map(projections,pair)
    need(set(report["layers"])==set(ALL),"inventory")
    def key(rows):
        table={}
        for u in rows:
            k=(u["t"],u["s"])
            p=1
            while (k,p) in table:p+=1
            table[k,p]=u
        return table
    fk,gk=key(f),key(g)
    conflicts=[(row,gk[k]) for k,row in fk.items() if k in gk and gk[k]["goal"]!=row["goal"]]
    cut=min(conflicts,key=lambda xy:xy[0]["n"]) if conflicts else None
    fork=report["fork"]
    if cut:
        x,y=cut
        need(list(cut)==fork["split"] and (x["legal"]==y["legal"])==fork["sameLegal"] and
             ((x["six"],x["legal"])==(y["six"],y["legal"]))==fork["sameSix"],"fork")
        for i,m in enumerate((left,right)):prove_scores(cut[i],m,pair[i]["weights"],fork["scores"][i])
        margins=[]
        if x["legal"]==y["legal"]:
            for entry,record in zip(fork["scores"],cut):
                u,v=entry["rows"][x["idx"]],entry["rows"][y["idx"]]
                margins.append([u[k]-v[k] for k in ("base","tie","score","residual")])
        need(margins==[[o[k] for k in ("base","salt","recorded","unexplained")]
                       for o in fork["contest"]],"contrast")
        robust=bool(fork["sameSix"] and left==right and
                    min(d[0] for d in margins)>2*TOL-margins[0][1] and
                    max(d[0] for d in margins)<-2*TOL-margins[1][1])
        need(fork["oppositeMarginsWithCommonBase"]==robust,"contrast sign")
    else:need(fork is None,"extra fork")
    witness=[]
    def differences(l,r):
        if type(l) in (float,int) and type(r) in (float,int):return [abs(l-r)]
        if isinstance(l,list) and isinstance(r,list) and len(l)==len(r) and l:
            return [v for x,y in zip(l,r) for v in differences(x,y)]
        return [None]
    for k,record in report["layers"].items():
        l,r=a[k],b[k]
        i=next((j for j,(x,y) in enumerate(zip(l,r)) if enc(x[1:])!=enc(y[1:])),min(len(l),len(r)))
        p=l[i] if i<len(l) else None
        q=r[i] if i<len(r) else None
        kind="missing" if min(len(l),len(r))==0 else ("same" if i==len(l)==len(r)
             else ("end" if not p or not q else "time" if p[1]!=q[1] else "value"))
        dv=differences(p[2],q[2]) if p and q else [None]
        want=dict(prefix=i,total=[len(l),len(r)],left=p,right=q,kind=kind,maxAbs=None if None in dv else max(dv))
        need(enc(want)==enc(record),"first difference",k,i)
        if cut and kind in ("time","value"):
            ch=k.split("/")[0]
            if ch=="path" and (p[2] is None or q[2] is None):continue
            if ch in ("spawn","xy","room","path","senses","selfTrack","previous","legal","six",
                      "context","firstContext","calls") and p[1]<cut[0]["t"] and q[1]<cut[1]["t"]:
                witness.append(k)
            elif ch in ("previous","legal","six","context","calls") and (
                    int(p[0][1:])<=cut[0]["n"] and int(q[0][1:])<=cut[1]["n"]):
                witness.append(k)
    decision="NO_MATCHED_FORK" if cut is None else ("REJECT_STRICT" if witness else "NOT_FALSIFIED_OBSERVED_ONLY")
    need(report["decision"]==dict(verdict=decision,counterexamples=sorted(witness)),"verdict")
    return decision
