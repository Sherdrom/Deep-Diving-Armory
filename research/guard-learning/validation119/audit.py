"""119-V. Only evidence from the two explicitly pinned personal journals."""
import sys
from pathlib import Path
from collections import Counter
from itertools import groupby
import subprocess
import traceback

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from source import BASE,SEATS,SOURCES,load,timeline,tickets,require,match,sha,enc,parse
import streams


def describe(frames,T,method):
    require(all(1<=x<=T for x in frames),"outside [1,T]")
    if method=="scan":
        spans=[]
        for t in range(1,T+1):
            if t in frames:
                if spans and spans[-1][1]+1==t:
                    spans[-1][1]=t
                else:
                    spans.append([t,t])
    else:
        spans=[]
        for _,group in groupby(enumerate(sorted(frames)),key=lambda p:p[1]-p[0]):
            run=[t for _,t in group]
            spans.append([run[0],run[-1]])
    require(sum(b-a+1 for a,b in spans)==len(frames),"span size")
    longest=max(spans,key=lambda p:p[1]-p[0],default=None)
    tail=spans[-1] if spans and spans[-1][1]==T else None
    return dict(n=len(frames),share=len(frames)/T,longest=longest,tail=tail,spans=spans)


def partition(sets,T,method):
    a,b=sets["h0"],sets["h1"]
    if method=="scan":
        cells={i:set() for i in range(4)}
        for t in range(1,T+1):
            cells[(t in a)+2*(t in b)].add(t)
        none,x,y,both=cells.values()
        anyseat=both|x|y
    else:
        anyseat,both,x,y=a|b,a&b,a-b,b-a
        none=set(range(1,T+1))-anyseat
    require(len(both)+len(x)+len(y)+len(none)==T and len(anyseat)+len(none)==T and
            len(a)+len(b)==len(anyseat)+len(both) and x|both==a and y|both==b,"frame partition")
    parts=dict(**sets,both=both,either=anyseat,h0only=x,h1only=y,neither=none)
    return {k:describe(v,T,method) for k,v in parts.items()}


def histogram(values):
    return dict(Counter("missing" if v is None else str(v) for v in values))


def sparse(gap,samples,switches):
    if not gap:
        return None
    a,b=gap
    points=[r for r in samples if a<=r["t"]<=b]
    require([r["t"] for r in points]==list(range((a+29)//30*30,b+1,30)),"sparse sample set")
    sw=[r for r in switches if a<=r["frame"]<=b]
    out=dict(interval=gap,length=b-a+1,sampleCount=len(points),nonSampleFrames=b-a+1-len(points),
             observations=points,switches=sw)
    for s in SEATS:
        out[s]={k:histogram(None if p[s] is None else p[s][k] for p in points)
                for k in ("field4","field5","down","captured")}
        out[s]["next"]=histogram(x["next"] for x in sw if x["actor"]==s)
        same=[x for x in switches if x["actor"]==s]
        out[s]["previousSwitch"]=next((x for x in reversed(same) if x["frame"]<a),None)
        out[s]["followingSwitch"]=next((x for x in same if x["frame"]>b),None)
    return out


def summarize(raw,qs,parts,T,samples,method):
    records,cache,switches,masks,windows=parts
    def frame(i):
        return raw[i-1]["frame"] if i else None
    def data(i):
        return raw[i-1]["data"]
    sw=[dict(line=i,**{k:data(i)[k] for k in ("actor","seq","frame","next","safety")}) for i in switches]
    issues=[]
    new={s:set() for s in SEATS}
    events=[]
    for n,q in sorted(qs.items()):
        new[q["seat"]].add(q["frame"])
        events.append(dict(input=n,seat=q["seat"],seq=q["seq"],frame=q["frame"],k=len(q["legal"]),
                           choice=q["choice"],counter=q["counter"],binding=q["wire"]))
    for (s,n),r in sorted(records.items()):
        c=r["callbacks"]
        d=data(r["close"])
        require(d["outcome"] in {"completed","failed","interrupted","censored"} and
                (d["outcome"]!="censored" or d["end"]==T),"outcome:"+str(r["close"]))
        inp=r["input"]
        valid=bool(inp and len(qs[inp]["legal"])>1 and c and d["outcome"]!="censored")
        issues.append(dict(seat=s,seq=n,execution=r["execution"],input=inp,cachedSource=r["source"],
            start=d["start"],issued=d["issued"],end=d["end"],outcome=d["outcome"],reason=d["reason"],
            close=r["close"],received=r["received"],receivedFrame=frame(r["received"]),
            valid=valid,calls=[[i,frame(i)] for i in c]))
    evidence=dict(tickets=events,executions=issues,cache=cache,switches=sw)
    times=dict(callback=partition(masks,T,method),window=partition(windows,T,method),
               fresh=partition(new,T,method))
    seats={}
    for s in SEATS:
        Q=[q for q in events if q["seat"]==s]
        E=[e for e in issues if e["seat"]==s]
        C=[e for e in E if e["input"]]
        N=[e for e in E if not e["input"]]
        ranked=[i for e in C for i,t in e["calls"]]
        restored=[i for e in N for i,t in e["calls"]]
        span=sum(e["end"]-e["issued"]+1 for e in C if e["calls"])
        require({frame(i) for i in ranked}==masks[s] and masks[s]<=windows[s] and
                len(C)==sum(q["k"]>0 for q in Q) and span>=len(windows[s]),"rank accounting "+s)
        memo=sum(qs[inp]["seat"]==s for ln,inp in cache)
        seats[s]=dict(requests=len(Q),nonempty=len(C),multi=sum(q["k"]>1 for q in Q),
            singleton=sum(q["k"]==1 for q in Q),empty=sum(q["k"]==0 for q in Q),
            outer=len(Q)+memo,cache=memo,restores=len(N),restoreCalls=len(restored),
            delayed=sum(e["issued"] is not None and e["issued"]>e["start"] for e in C),
            issued=sum(bool(e["calls"]) for e in C),unissued=sum(not e["calls"] for e in C),
            closed=len(E),rankedClosed=len(C),outcomes=histogram(e["outcome"] for e in E),
            received=sum(bool(e["received"]) for e in E),
            valid=sum(e["valid"] for e in C),switches=sum(e["actor"]==s for e in sw),
            sameFrameReceived=sum(e["receivedFrame"]==e["end"] for e in E),
            rawCalls=len(ranked)+len(restored),rankedCalls=len(ranked),
            repeatCalls=sum(max(0,len(e["calls"])-1) for e in C),
            duplicateFrameCalls=len(ranked)-len(masks[s]),windowOverlap=span-len(windows[s]),
            firstRequest=Q[0]["frame"] if Q else None,lastRequest=Q[-1]["frame"] if Q else None,
            lastClose=max((e["end"] for e in E),default=None),lastCallback=max(masks[s],default=None),
            lastSwitch=max((x["frame"] for x in sw if x["actor"]==s),default=None))
        times[s]=dict(noFresh=describe(set(range(1,T+1))-new[s],T,method),
            noCallback=describe(set(range(1,T+1))-masks[s],T,method),
            windowWithoutCallback=describe(windows[s]-masks[s],T,method),
            callbackWithoutFresh=describe(masks[s]-new[s],T,method))
    observed=Counter(r["channel"] for r in raw)
    def total(k):
        return sum(x[k] for x in seats.values())
    require(all(observed[k]==total("rawCalls") for k in ("callback","callback_return","seek_enter","seek_return"))
            and observed["execution"]==observed["actions"]==total("closed")
            and observed["before"]==observed["ranks"]==total("requests")
            and observed["enter"]==observed["return"]==total("outer") and
            total("received")==sum(r["channel"]=="before" and r["data"]["previous"] is not None for r in raw)
            and total("rankedCalls")==total("issued")+total("repeatCalls"),"channel conservation")
    return dict(seats=seats,times=times,evidence=evidence,channels=dict(observed),
                gap=sparse(times["callback"]["neither"]["longest"],samples,sw))


def evaluate(src,method):
    implementation={"scan":streams.scan,"index":streams.index}[method]
    _,rec,ep,job,ev,raw=load(src)
    T,samples,triplets=timeline(ev,ep,method)
    ids=ep["actors"]
    require([row["hull"] for row in next(x["data"] for x in ev if x["kind"]=="life_motion")["positions"]]
            ==job["rooms"],"initial rooms")
    deaths={SEATS[d["key"]["slot"]]:d["key"]["tick"] for d in ep["deaths"] if d["key"]["slot"]<2}
    for r in raw:
        if r["channel"] in ("enter","before","callback","execution","seek_enter"):
            require(r["frame"]<=deaths.get(r["data"]["seat"],T),"postmortem")
    qs=tickets(raw,ep,job,triplets,method)
    parts=implementation(raw,qs,ep["episode"],ep["actors"],T)
    result=summarize(raw,qs,parts,T,samples,method)
    if result["gap"]:
        gap=result["gap"]
        # Only directly recorded observations at the same tick, never nearest-neighbour filling.
        aligned={(p["t"],s):[] for p in gap["observations"] for s in SEATS}
        for n,(t,actor,cue,contact) in enumerate(raw[-2]["data"]["observations"],1):
            require(actor in ids[:2] and 0<=t<=deaths.get(SEATS[ids.index(actor)],T),"sense scope")
            slot=SEATS[ids.index(actor)]
            if (t,slot) in aligned:
                aligned[t,slot].append(dict(offset=n,cue=cue,contact=contact))
        for p in gap["observations"]:
            p["sameTickSenses"]={s:aligned[p["t"],s] for s in SEATS}
        for s in SEATS:
            gap[s]["sameTickSenses"]=sum(bool(aligned[t,s]) for t,a in aligned if a==s)
            gap[s]["sameTickCueNames"]=histogram(r["cue"] for (t,a),items in aligned.items() if a==s for r in items)
    # Compare to sealed derivatives only after reconstructing the raw paths.
    issued={e["input"]:e for e in result["evidence"]["executions"] if e["input"]}
    for q in ep["requests"]:
        i=q["input"]
        e=issued.get(i)
        match(q,"previous:"+str(i),previous=raw[i-2]["data"]["previous"])
        if e:
            cb=[ln for ln,f in e["calls"]]
            match(q,"derived:"+str(i),callbacks=cb,closure=raw[e["close"]-1]["data"])
            match(q["action"],"exec:"+str(i),requests=len(cb),receivedAt=e["received"],
                **{k:e[k] for k in ("execution","seat","seq","close","issued","valid","outcome","end","receivedFrame")})
        else:
            match(q,"empty",action=None,closure=None,callbacks=[],count=0)
    seats=result["seats"]
    def total(k):
        return sum(x[k] for x in seats.values())
    match(rec["stats"],"stats",cached=total("cache"),callbackRows=total("rankedCalls"),
          closed=total("rankedClosed"),deliveries=total("received"),issued=total("issued"),
          pg=total("multi"),valid=total("valid"),requests=total("requests"),
          singleton=total("singleton"),empty=total("empty"))
    match(rec["result"]["states"],"judge",ticks=T,win=ep["verdict"]["win"],frames=T+1,
          samples=len(samples))
    result.update(game=src["game"],ticks=T,won=ep["verdict"]["win"],endpoint=ep["verdict"]["line"],
        clock=dict(motions=T+1,samples=len(samples),lastEvent=len(ev),runtime=len(raw)),
        journal={k:v for k,v in rec["raw"].items() if k.endswith(".jsonl") and k not in
                 ("boundary.jsonl","handoff.jsonl","guard.jsonl")})
    return result

ROOT=HERE.parent
CODE=("audit.py","fixtures.py","source.py","streams.py","README.md")
COLUMNS=("scan","index")
DESIGN="design.json"


def store(name,value):
    with (ROOT/name).open("xb") as f:
        f.write(enc(value))


def plan():
    files=["code/"+n for n in CODE]+["verify.sh","checks.json"]
    return dict(protocol="119-V/route-callback-coverage/1",baseline=BASE,archives=SOURCES,
                frozen={name:sha((ROOT/name).read_bytes()) for name in files},
                originalReaders="sh verify.sh | cmp - receipt.json: both passed before seal",
                primary="unique returned ranked callback frames by (game,seat,seq), 1..first 107 endpoint",
                gap="earliest longest neither; no interpolation; no rank restoration separate",
                secondary="issued through end inclusive; new sampling on route_inputs frame",
                require="all row bindings, clocks, selections, receipts, disjoint counts, equal both methods",
                budget=dict(existing=2,main=1,index=1,handFixtures=20,newRuns=0,training=0))


def check_plan(digest):
    data=(ROOT/DESIGN).read_bytes()
    require(sha(data)==digest and data==enc(plan()),"seal")
    require((ROOT/"claimed").read_bytes()==enc(dict(seal=digest)),"single-use claim")
    require(len(parse((ROOT/"checks.json").read_bytes()))==20,"fixture count")


def filename(src,method):
    return src["game"]+"-"+method+".json"


def readonly():
    import os
    def guard(tag,args):
        if (tag=="open" and args[2] & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)) or (
                tag.startswith(("subprocess.","socket.","ctypes.","shutil.")) or tag in (
                    "os.system","os.spawn","os.exec","os.fork","os.posix_spawn","os.kill","os.mkdir",
                    "os.remove","os.rmdir","os.rename","os.chmod","os.symlink","os.truncate","os.link")):
            raise RuntimeError("offline read only")
    sys.addaudithook(guard)


def compact(obj):
    keys="game ticks won endpoint clock seats".split()
    out={k:obj[k] for k in keys}
    out["coverage"]={label:{name:{k:v for k,v in detail.items() if k!="spans"}
                            for name,detail in x.items()} for label,x in obj["times"].items()}
    out["gap"]=None if not obj["gap"] else {k:v for k,v in obj["gap"].items() if k!="observations"}
    return out


def difference(a,b,path="$"):
    if type(a)!=type(b):
        return path
    if isinstance(a,dict):
        if a.keys()!=b.keys():
            return path+".keys"
        return next((difference(a[k],b[k],path+"."+k) for k in a if enc(a[k])!=enc(b[k])),path)
    if isinstance(a,list):
        return next((difference(x,y,path+"["+str(j)+"]") for j,(x,y) in enumerate(zip(a,b))
                     if enc(x)!=enc(y)),path+".length")
    return path


def receipt(digest,verified):
    checks={}
    summaries=[]
    for src,obj in zip(SOURCES,verified):
        for col in COLUMNS:
            name=filename(src,col)
            b=(ROOT/name).read_bytes()
            if b!=enc(obj):
                raise ValueError(name+":"+difference(parse(b),obj))
            checks[name]=sha(b)
        summaries.append(compact(obj))
    require(len(summaries)==len(SOURCES),"archive count")
    return dict(status="PASS",design=digest,results=checks,summaries=summaries,
                handFixtures=20,seenGames=2,openingCount=1,main=1,readOnlyIndex=1,
                newGames=0,training=0,authorization=0,scope="evidence of route callbacks only")


def main(digest):
    store("claimed",dict(seal=digest))
    at="seal"
    try:
        check_plan(digest)
        for src in SOURCES:
            at=filename(src,"scan")
            store(at,evaluate(src,"scan"))
        at="independent index"
        reply=subprocess.run([sys.executable,"-I","-B",str(HERE/"audit.py"),"index",digest],
                             stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        if reply.returncode:
            store("index-error.json",dict(exit=reply.returncode,trace=reply.stderr.decode()[-1000:]))
            raise ValueError(at)
        verified=parse(reply.stdout)
        for src,obj in zip(SOURCES,verified):
            store(filename(src,"index"),obj)
        at="compare"
        r=receipt(digest,verified)
        store("receipt.json",r)
        print(r["status"],sha(enc(r)))
    except Exception as e:
        store("STOP.json",dict(stage=at,seal=digest,error=type(e).__name__,reason=str(e)[:140],
             stack=[(Path(f.filename).name,f.name,f.lineno) for f in traceback.extract_tb(e.__traceback__)],
             sources=SOURCES))
        raise


if __name__=="__main__":
    require(sys.flags.isolated and sys.dont_write_bytecode,"invoke python3 -I -B")
    mode=sys.argv[1]
    if mode=="seal":
        d=plan()
        store(DESIGN,d)
        print(sha(enc(d)))
    elif mode=="main":
        main(sys.argv[2])
    elif mode in ("verify","index"):
        readonly()
        if mode=="verify":
            claimed=(ROOT/"receipt.json").read_bytes()
            digest=parse(claimed)["design"]
        else:
            digest=sys.argv[2]
        check_plan(digest)
        independent=[evaluate(src,"index") for src in SOURCES]
        if mode=="index":
            sys.stdout.buffer.write(enc(independent))
        else:
            actual=enc(receipt(digest,independent))
            require(actual==claimed,"receipt")
            sys.stdout.buffer.write(actual)
    else:
        raise ValueError("command")
