"""Chronological projections and exact first breaks. Never re-score a suffix."""
import math
import struct
from basis import (ROLES,SEATS,ALL,BEFORE,INSIDE,TOL,sha,enc,parse,need)


def streams(b):
    E,R,j,g=b["E"],b["R"],b["job"],b["meta"]
    layers={k:[] for k in ALL}
    fresh=[]
    ids=g["ids"]
    episode=j["episode"]
    staged=g["scope"]["stage"]
    start=E[min(E)]["worlds"]
    def put(k,x,s=None):
        layers[k+("/"+s if s else "")].append([ref,t,x])
    ref,t="J"+str(E[min(E)]["data"]["index"]+1),None
    put("layout",{k:v for k,v in j.items() if k!="episode"})
    count=0
    for n,x in E.items():
        k,d=x["kind"],x["data"]
        ref,t="E"+str(n),x["tick"] if n>=staged else None
        if k=="loaded":
            put("load",[d[u] for u in ("level","sub","entities","bodies","ways","round","difficulty")])
            put("engineSeed",d["random"])
        elif k=="placement":
            # Retain setup world ordinal, time and coordinates, replace proven roster aliases only.
            put("placement",[x["worlds"]-start,d["round"],d["bodies"],
                 [dict(p,id=ROLES[ids.index(p["id"])]) for p in d["positions"]]])
        elif k=="graph":
            graph=d
            put(k,d)
        elif k=="stage":
            put("profile",[dict(p,id=ROLES[ids.index(int(p["id"]))]) for p in d["profile"]])
            put("setup",[x["worlds"]-start,d["round"]])
            put("preClock",[d["global"],d["physics"],x["worlds"]])
        elif k=="life_motion":
            need(t==count,"motion-frame",n)
            count+=1
            for p in d["positions"]:
                s=ROLES[ids.index(p["id"])]
                put("xy",[p["x"],p["y"]],s)
                put("room",p["hull"],s)
                put("path",p["path"],s)
        elif k=="life_sample":
            put("clock",[d[u]-E[staged]["data"][u] for u in ("round","global","physics")])
    need(count==g["life"]["frames"],"motion-total")
    ticket={v["rank"]:(s,v) for s in SEATS for v in g["ledger"][s]["tickets"]}
    live={}
    previous={}
    for n,x in R.items():
        ref,t="R"+str(n),x["frame"]
        k,d=x["channel"],x["data"]
        s=d.get("seat",d.get("actor"))
        if k=="starts":
            need(d["ids"]==ids[:2] and d["episode"]==episode,"roster",n)
            put("spawn",d["initial"])
        elif k=="enter":
            put("calls",[d["call"],d["origin"]],s)
        elif k=="before":
            need(d["previous"]==previous.get(s),"previous",n)
            p=d["previous"]
            put("previous",None if p is None else {u:v for u,v in p.items() if u!="episode"},s)
        elif k=="route_inputs":
            wire=parse(d["wire"])
            bind=sha(d["wire"].encode())
            need(bind==d["binding"],"wire",n)
            c=wire["context"]
            rows=wire["packet"]["rows"]
            s=c["seat"]
            need(c["game"]==episode and c["frame"]==t and [r["id"] for r in rows]==c["legal"]
                 and all(len(r["values"])==6 for r in rows),"packet",n)
            put("legal",c["legal"],s)
            put("six",[r["values"] for r in rows],s)
        elif k=="ranks":
            actor,v=ticket[n]
            req=v["request"]
            seq=d["seq"]
            prop=E[req+1]["data"]
            p=E[req+2]["data"]
            scores=d["scores"]
            order=sorted(range(len(scores)),key=lambda i:-scores[i])
            idx=order[0]
            goal=d["legal"][idx]
            need(actor==s and ids[SEATS.index(s)]==d["id"] and d["episode"]==episode and
                 t==v["time"]==d["frame"]==E[req]["tick"] and v["seq"]==seq==c["seq"] and
                 d["legal"]==c["legal"] and c["origin"]==d["room"] and
                 p["ticket"]==prop["ticket"]==dict(game=episode,seat=s,call=c["call"],seq=seq,
                    frame=t,binding=bind) and prop["mask"]==[True]*len(scores) and
                 p["index"]==idx and goal==d["original"]==d["pick"]["actual"]==p["target"]==v["target"]
                 and R[n+1]["data"]["goal"]==R[n+2]["data"]["target"]==goal and
                 R[n-1]["channel"]=="route_inputs","join",n)
            put("requests",[s,seq,c["call"]])
            put("context",[seq,d["room"],d["x"],d["received"],d["previousSeq"]],s)
            if d["prefix"] is not None:put("firstContext",d["prefix"])
            for a,y in (("score",scores),("order",order),("index",idx),("goal",goal)):
                put(a,y,s)
            fresh.append(dict(t=t,s=s,n=n,req=req,seq=seq,id=d["id"],legal=c["legal"],
                              six=[u["values"] for u in rows],scores=scores,goal=goal,idx=idx))
        elif k=="execution":
            need(s not in live and v["execution"]==n and d["seq"]==seq,"execution",n)
            live[s]=[seq,d["goal"],False]
            put(k,d,s)
        elif k=="return":
            put("returns",d,s)
        elif k=="callback":
            need(live[s][:2]==[d["seq"],d["goal"]] and
                 R[n+1]["data"]==R[n+2]["data"]==d and R[n+1]["channel"]=="callback_return" and
                 R[n+2]["channel"]=="seek_return","movement",n)
            if not live[s][2]:
                put("sent",d,s)
                live[s][2]=True
            put("callbacks",d,s)
        elif k=="actions":
            need(d["episode"]==episode and live.pop(s)[:2]==[d["seq"],d["target"]],"close",n)
            previous[s]=d
            put("closed",{u:v for u,v in d.items() if u!="episode"},s)
        elif k=="switches":
            put(k,{u:v for u,v in d.items() if u!="episode"},s)
        elif k=="senses":
            for i,(t,v,cue,contact) in enumerate(d["observations"],1):
                ref=f"R{n}#{i}"
                put("senses",[cue,contact],SEATS[ids.index(v)])
        elif k=="positions":
            for i,p in enumerate(d["positions"],1):
                ref,t=f"R{n}#{i}",p[0]
                put("selfTrack",p[1:])
    need(not live and len(fresh)==len(ticket),"balance")
    return layers,fresh,graph


def delta(a,b):
    if type(a) in (int,float) and type(b) in (int,float):
        return abs(a-b)
    if type(a)==type(b)==list and len(a)==len(b):
        values=[delta(u,v) for u,v in zip(a,b)]
        if values and None not in values:return max(values)
    return None


def compare(a,b):
    out={}
    for k in ALL:
        x,y=a[k],b[k]
        m=0
        while m<min(len(x),len(y)) and enc(x[m][1:])==enc(y[m][1:]):
            m+=1
        l=x[m] if m<len(x) else None
        r=y[m] if m<len(y) else None
        kind=("missing" if not x or not y else "end" if l is None or r is None else
              "time" if l[1]!=r[1] else "value")
        if x and not l and not r:kind="same"
        out[k]=dict(prefix=m,total=[len(x),len(y)],kind=kind,left=l,right=r,
                    maxAbs=delta(l[2],r[2]) if l and r else None)
    return out


def decide(table,split):
    if not split:return dict(verdict="NO_MATCHED_FORK",counterexamples=[])
    witness=[]
    for k in sorted(table):
        item=table[k]
        layer=k.split("/")[0]
        if layer not in BEFORE|INSIDE or item["kind"] not in ("time","value"):continue
        u,v=item["left"],item["right"]
        if layer=="path" and (u[2] is None or v[2] is None):continue
        if max(u[1],v[1])<split[0]["t"] or (layer in INSIDE and all(
              int(r[0][1:])<=x["n"] for r,x in zip((u,v),split))):
            witness.append(k)
    # No positive certificate inferred from incomplete private state.
    return dict(verdict="REJECT_STRICT" if witness else "NOT_FALSIFIED_OBSERVED_ONLY",counterexamples=witness)


def f32(x):
    return struct.unpack("<f",struct.pack("<f",x))[0]


def break_scores(record,graph,weights):
    w=list(map(f32,weights))
    result=[]
    rooms=graph["ids"]
    for i,(room,v,score) in enumerate(zip(record["legal"],record["six"],record["scores"])):
        j=rooms.index(room)
        degree=min(5,len(graph["links"][j]))
        hops=round(1/v[3])
        need(v[3]==1/hops and v[5]==degree/5,"topology",i)
        components=[w[0]*v[0],w[1]*v[1],w[2]*v[2],f32(w[3]/hops),w[4]*v[4],f32(w[5]*degree)/5]
        base=sum(components)
        u=((j+1)*2654435761 ^ record["id"]*2246822519)&0xffffffff
        low=((u^(u>>16))*3266489917)&65535
        tie=low*1e-10
        residual=score-(base+tie)
        need(abs(residual)<=TOL,"native N",record["n"],room)
        result.append(dict(room=room,ix=i,graphIx=j,components=components,base=base,
                           code=low,tie=tie,score=score,residual=residual))
    order=sorted(result,key=lambda z:-z["score"])
    best,second=order[:2]
    exact=[r["room"] for r in order if r["score"]==best["score"]]
    return dict(rows=result,top=best["room"],runner=second["room"],margin=best["score"]-second["score"],
                exactTop=exact,baseTop=[r["room"] for r in result if r["base"]==max(x["base"] for x in result)])


def run(pair):
    (a,u,gu),(b,v,gv)=map(streams,pair)
    table=compare(a,b)
    # Occurrence within (seat,frame) is retained; never skip a call to improve the match.
    right={}
    for x in v:right.setdefault((x["s"],x["t"]),[]).append(x)
    split=None
    for x in u:
        q=right.get((x["s"],x["t"]),[])
        if q:
            y=q.pop(0)
            if y["goal"]!=x["goal"]:
                split=[x,y]
                break
    detail=None
    if split:
        x,y=split
        same=x["legal"]==y["legal"]
        equal=same and x["six"]==y["six"]
        scores=[break_scores(r,g,p["weights"]) for r,g,p in zip(split,(gu,gv),pair)]
        # Difference between the two observed goals, left minus right, in both native rankings.
        contests=[]
        if same:
            for result in scores:
                p,q=(result["rows"][x["legal"].index(a["goal"])] for a in split)
                contests.append(dict(base=p["base"]-q["base"],salt=p["tie"]-q["tie"],
                                     recorded=p["score"]-q["score"],unexplained=p["residual"]-q["residual"]))
        robust=bool(equal and gu==gv and all(
            c["base"]+contests[0]["salt"]>2*TOL and c["base"]+contests[1]["salt"] < -2*TOL
            for c in contests))
        detail=dict(split=split,sameLegal=same,sameSix=equal,scores=scores,contest=contests,
                    oppositeMarginsWithCommonBase=robust)
    return dict(layers=table,decision=decide(table,split),fork=detail)
