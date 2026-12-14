"""Read-only reconstruction. Neither admission nor the optimizer is imported here."""
import math
from pathlib import Path
import sys

CODE=Path(__file__).resolve().parent
sys.path.insert(0,str(CODE))
import evidence as e

ROOT=CODE.parent
NAMES=("chain.py","ledger.py","evidence.py","checks.py","review.py","once.py","README.md")
TOL=1e-11


def read(file):
    return e.load(file.read_bytes(),file.name)


def filepin(file):
    return e.sha(file.read_bytes())


def norm(xs):
    return math.sqrt(math.fsum(x*x for x in xs))


def error(actual,expect,where):
    e.need(len(actual)==len(expect)==64 and all(e.c.finite(x) for x in actual+expect),where,"shape-finite")
    v=[abs(x-y) for x,y in zip(actual,expect)]
    e.need(max(v)<=TOL,where+":"+str(v.index(max(v))),"number")
    return max(v)


def same_input(model,xs):
    # Re-score the already consumed, legal matrix only. No action is sampled here.
    w=model["theta"]
    scores=[]
    for x in xs:
        h=[math.tanh(e.c.dot(w[i:i+6],x)+w[i+6]) for i in range(0,56,7)]
        scores.append(e.c.dot(model["base"],x)+e.c.dot(w[56:],h))
    ratios=[math.exp(a-max(scores)) for a in scores]
    return [x/math.fsum(ratios) for x in ratios]


def describe(p,idx,draw):
    e.need(len(p)>1 and all(0<x<1 for x in p) and abs(math.fsum(p)-1)<=1e-12,
           "forward","probability")
    j=next((j for j in range(len(p)) if math.fsum(p[:j+1])>draw),len(p)-1)
    return dict(chosen=p[idx],chosenLog=math.log(p[idx]),top=max(p),
                entropyNats=-math.fsum(x*math.log(x) for x in p),
                entropyGapNats=math.fsum(x*math.log(len(p)*x) for x in p),
                greedy=p.index(max(p)),coupled=j)


def probabilities(f,locked,old,new,carry):
    # Only the observed matrices. No alternate continuation or alternative checkpoint.
    seq=[x for x in e.c.rows(f,"27255/runtime.jsonl") if x["channel"]=="route_inputs"]
    e.need(len(seq)==len(locked["terms"])==17,"forward","count")
    drift=dict(old,theta=[x+d for x,d in zip(old["theta"],carry)])
    versions=dict(parent=old,carryOnly=drift,child=new)
    rows=[]
    for q,source in zip(locked["terms"],seq):
        wire=source["data"]["wire"]
        xs=[x["values"] for x in e.load(wire,"input")["packet"]["rows"]]
        e.need(e.sha(wire.encode())==q["binding"] and e.digest(xs)==q["matrix"] and
               source["ordinal"]==q["input"] and q["mask"]==e.digest([True]*len(xs)),
               str(q["counter"]),"matrix")
        nd=q["counter"]
        u=(int(e.sha(f"sample/110/{nd}".encode())[:13],16)+.5)/2**52
        idx=q["index"]
        distributions={k:same_input(m,xs) for k,m in versions.items()}
        scores={k:describe(p,idx,u) for k,p in distributions.items()}
        e.need(scores["parent"]["coupled"]==idx and
               abs(scores["parent"]["chosen"]-q["probability"])<=2e-12,"forward","old-selection")
        rows.append(dict(counter=nd,seat=q["seat"],frame=q["frame"],input=q["input"],K=len(xs),
                         oldIndex=idx,draw=u,recorded=q["probability"],choice=q["choice"],
                         close=q["close"],received=q["receivedAt"],outcome=q["outcome"],
                         distribution=e.digest(distributions["child"]),
                         **scores))

    contrasts={"full":("parent","child"),"carry":("parent","carryOnly"),
               "newGivenCarry":("carryOnly","child")}
    for row in rows:
        row["change"]={}
        for axis,(a,b) in contrasts.items():
            row["change"][axis]=dict(log=row[b]["chosenLog"]-row[a]["chosenLog"],
                                    probability=row[b]["chosen"]-row[a]["chosen"])
        e.need(abs(row["change"]["full"]["log"]-row["change"]["carry"]["log"]
                   -row["change"]["newGivenCarry"]["log"])<1e-12,"log","accounting")

    def summarize(group):
        def mean(seq):
            return math.fsum(seq)/len(group)
        def ref(row):
            keys=("counter","seat","input","choice","frame","oldIndex","outcome")
            return {k:row[k] for k in keys}
        def compare(axis,a,b):
            values=[row["change"][axis] for row in group]
            up=sum(v["probability"]>0 for v in values)
            down=sum(v["probability"]<0 for v in values)
            ends={}
            for metric in ("log","probability"):
                for direction,sign in (("gain",1),("loss",-1)):
                    best=max(group,key=lambda x:sign*x["change"][axis][metric])
                    val=best["change"][axis][metric]
                    ends[metric+"_"+direction]=dict(ref(best),delta=val) if val*sign>0 else None
            return dict(greedy=sum(q[a]["greedy"]!=q[b]["greedy"] for q in group),
                        sameDraw=sum(q[a]["coupled"]!=q[b]["coupled"] for q in group),
                        up=up,down=down,equal=len(group)-up-down,extremes=ends,
                        meanLogChange=mean(x["log"] for x in values),
                        meanPChange=mean(x["probability"] for x in values),
                        meanEntropyChange=mean(q[b]["entropyNats"]-q[a]["entropyNats"] for q in group))
        means={k:{metric:mean(x[k][metric] for x in group)
                  for metric in ("chosen","chosenLog","top","entropyGapNats","entropyNats")} for k in versions}
        return dict(n=len(group),mean=means,**{axis:compare(axis,a,b) for axis,(a,b) in contrasts.items()})
    return dict(all=summarize(rows),bySeat={seat:summarize([x for x in rows if x["seat"]==seat])
                                          for seat in e.c.SEATS},rows=rows)


def components(prior,feedback,actual):
    # Vectors are increments in parameter space (both already include rate).
    e.need(all(len(x)==64 and all(map(math.isfinite,x)) for x in (prior,feedback,actual)),
           "components","finite")
    dot=math.fsum(a*b for a,b in zip(prior,feedback))
    a,b,total=map(norm,(prior,feedback,actual))
    cosine=dot/a/b if a*b else None
    check=error(actual,[x+y for x,y in zip(prior,feedback)],"sum-delta")
    angle=None if cosine is None else math.degrees(math.acos(max(-1,min(1,cosine))))
    return dict(inheritedL2=a,feedbackL2=b,dot=dot,cosine=cosine,angleDegrees=angle,
                totalL2=total,additionMaxError=check)


def mathematical(f,lock,output):
    cp=f.obj("state.json")
    ancestor,priorMetrics=e.parent(cp)
    old=cp["model"]
    st=read(output/"state-11.json")
    m=read(output/"model-11.json")
    step=read(output/"optimizer-proof.json")
    proof={k:v for k,v in step.items() if k!="binding"}
    e.eq(read(output/"optimizer-return.json"),dict(grant=e.GRANT,calls=1,permissionRestored=True,
         resultDigest=e.digest(dict(proof,state=st))),"return","unchanged")
    e.eq(st["model"],m,"restore","model")
    e.eq(st,dict(cp,cursor=229,previous=e.STATE,step=11,model=m,policy=e.digest(m),
                 velocity=st["velocity"]),"restore","state")
    e.eq(m,dict(old,step=11,parent=e.MODEL,theta=m["theta"]),"restore","lineage")
    e.need(e.digest(m)==filepin(output/"model-11.json")==st["policy"] and
           e.digest(st)==filepin(output/"state-11.json") and max(map(abs,m["theta"]))<=4,
           "model-11","identity")
    g=lock["gradient"]
    full=step["full"]
    e.eq(full,dict(denominator=1,feedback="SIGNAL",start=212,next=229,gradient=full["gradient"]),
         "optimizer","scope")
    e.eq(step["perEpisode"],[dict(f.obj("receipt.json")["decoded"],signed=full["gradient"],
         opposite=[-x for x in full["gradient"]])],"optimizer","return-once")
    terms=step["terms"]
    e.need(len(terms)==len(lock["terms"])==17,"optimizer","count")
    err=[]
    for i,(term,q) in enumerate(zip(terms,lock["terms"])):
        e.need(term["counter"]==q["counter"]==212+i and term["binding"]==q["binding"],f"term:{i}","ticket")
        err.append(error(term["gradient"],q["gradient"],f"term:{i}"))
    e.eq([math.fsum(t["gradient"][i] for t in terms) for i in range(64)],
         full["gradient"],"gradient","one-return")
    gerr=error(full["gradient"],g,"feedback")
    expected=lock["expected"]
    e.fields(expected,dict(cursor=229,step=11,seed=110,policyParent=e.MODEL,previous=e.STATE,
                           optimizer=e.OPT,base=m["base"]),"precommit","lineage")
    carry=[.12*x for x in cp["velocity"]]
    feedback=[.24*x for x in g]
    actual=[x-y for x,y in zip(m["theta"],old["theta"])]
    predicted=[x+d for x,d in zip(old["theta"],expected["delta"])]
    e.eq(predicted,expected["theta"],"expected","theta-lock")
    current=components(carry,feedback,actual)
    base=ancestor["model"]["theta"]
    prior=components([.12*x for x in ancestor["velocity"]],
                     [.24*(x-.5*y) for x,y in zip(cp["velocity"],ancestor["velocity"])],
                     [x-y for x,y in zip(old["theta"],base)])
    for k in ("totalL2","inheritedL2","feedbackL2","dot"):
        e.need(abs(prior[k]-priorMetrics[k])<=TOL,"previous",k)
    metrics=dict(termMax=max(err),gradientMax=gerr,velocityMax=error(st["velocity"],expected["velocity"],"velocity"),
       parameterMax=error(m["theta"],predicted,"theta"),deltaMax=error(actual,expected["delta"],"delta"),
       feedbackMax=error([x-d for x,d in zip(actual,carry)],feedback,"feedback-increment"),
       gradientL2=norm(g),previous=prior,current=current,maxAbsDelta=max(map(abs,actual)),
       changed=sum(x!=0 for x in actual),hiddenL2=norm(actual[:56]),readoutL2=norm(actual[56:]),
       nonzeroTerms=sum(any(t["gradient"]) for t in lock["terms"]))
    e.need(current["feedbackL2"]>TOL and current["totalL2"]>TOL,"feedback","zero")
    e.eq(step["binding"],dict(archive=e.SOURCE,grant=e.GRANT,record=e.RECORD,receipt=e.RECEIPT,
            game=e.KEY,anchor=e.STATE,policy=e.MODEL,source="native",next=229,step=11,independent=e.digest(lock)),
         "update","inputs")
    behavior=probabilities(f,lock,old,m,carry)
    return dict(numbers=metrics,behavior=behavior,
                parameterIncrements=dict(inherited=carry,feedback=feedback,actual=actual),checkpoint=e.digest(st),model=e.digest(m),
                previous=e.STATE,parent=e.MODEL,source="native-development",step=11,cursor=229)


def design(out,pin):
    d=read(out/"design.json")
    e.need(filepin(out/"design.json")==pin==e.digest(d),"design","pin")
    e.eq(d["code"],{name:filepin(out/"code"/name) for name in NAMES},"code","seal")
    e.eq(d["source"],e.sources(),"design","source")
    e.need(d["preflight"]==filepin(out/"checks.json") and d["tolerance"]==TOL,"design","preflight")
    check=read(out/"checks.json")
    e.need(len(check["negative"])==19 and set(check["synthetic"])==set(e.FIX)
           and check["updates"]==0 and not check["authorized"],"checks","count")
    e.need(filepin(out/"verify.sh")==d["shell"],"design","shell")
    return d


def lockproof(out,pin):
    design(out,pin)
    a=read(out/"independent.json")
    e.need(e.digest(a)==filepin(out/"independent.json"),"independent","canonical")
    e.eq(read(out/"audit-lock.json"),dict(design=pin,grant=e.GRANT,independent=e.digest(a),
         gradient=e.digest(a["gradient"]),expected=e.digest(a["expected"]),record=e.RECORD,eligible=True),"lock","audit")
    e.need(a["episode"]==e.KEY and a["nextCursor"]==229 and a["denominator"]==1
           and a["teamReward"]==1 and a["stats"]["pg"]==len(a["terms"])==17 and
           [x["counter"] for x in a["terms"]]==list(range(212,229)),"lock","condition")
    e.need(a["judge"]["eligibility"]["checks"]==3961 and a["judge"]["polls"]==133
           and a["judge"]["ticks"]==3960 and a["judge"]["win"] is True
           and [t["counter"] for t in a["terms"] if t["receivedAt"] is None]==[227,228]
           and a["terms"][-1]["outcome"]=="censored" and a["expected"]["previous"]==e.STATE
           and a["expected"]["policyParent"]==e.MODEL and a["expected"]["cursor"]==229
           and all(len(v)==64 and all(map(e.c.finite,v)) for v in
                   [a["gradient"], a["expected"]["theta"],a["expected"]["velocity"]]),"lock","scope")
    return a


def replay(out,pin):
    lock=lockproof(out,pin)
    with e.archive() as z:
        f=e.Evidence(z,e.NAME)
        e.parent(f.obj("state.json"))
        e.eq(e.audit(z),lock,"audit","replay")
        res=mathematical(f,lock,out)
    e.eq(read(out/"claim.json"),dict(design=pin,lock=filepin(out/"audit-lock.json"),
            source=e.SOURCE,grant=e.GRANT,requested=1),"claim","identity")
    e.eq(read(out/"spent.json"),dict(phase="native-update",grant=e.GRANT,design=pin,
         lock=filepin(out/"audit-lock.json"),source=e.SOURCE),"spent","one")
    e.eq(read(out/"reentry.json"),dict(status="ALREADY_CONSUMED",calls=0,
         model=res["model"],checkpoint=res["checkpoint"]),"reentry","fence")
    return res


def receipt(out,pin,report):
    a=read(out/"independent.json")
    names=["design.json","checks.json","claim.json","independent.json","audit-lock.json",
           "reentry.json","model-11.json","state-11.json","optimizer-proof.json","recheck.json",
           "once.json","spent.json","optimizer-return.json","verify.sh"]+["code/"+n for n in NAMES]
    with e.archive() as z:
        for name,data in e.carry_files(z).items():
            e.need((out/name).read_bytes()==data,name,"raw-copy")
            names.append(name)
    e.need({str(x.relative_to(out)) for x in out.rglob("*") if x.is_file() and x!=out/"receipt.json"}==
           set(names),"receipt","unexpected-member")
    e.eq(read(out/"once.json"),dict(grant=e.GRANT,updates=1,source="native",
        policy=report["model"],checkpoint=report["checkpoint"],originalUnchanged=True,
        permissionRestored=True),"once","result")
    return dict(schema="native-step/120-V.1",status="PASS",design=pin,scope="seen-development-only",
            starts=0,games=0,priorEpisodes=1,updates=1,negative=19,fixtures=2,activeAuthorization=False,
            promotion=False,step=[10,11],cursor=[212,229],episode=e.KEY,source=e.SOURCE,grant=e.GRANT,
            reward=a["teamReward"],denominator=1,stats=a["stats"],judge=a["judge"],gaps=a["gaps"],
            parent=e.MODEL,previous=e.STATE,sourceReceipt=e.RECEIPT,priorReceipt=e.PR,
            gradient=e.digest(a["gradient"]),expected=e.digest(a["expected"]),
            model=report["model"],checkpoint=report["checkpoint"],metrics=report["numbers"],
            probabilities={k:v for k,v in report["behavior"].items() if k!="rows"},
            files={n:filepin(out/n) for n in names})


def readonly(event,args):
    if event=="open":
        import os
        if args[2] & (os.O_CREAT|os.O_TRUNC|os.O_WRONLY|os.O_RDWR|os.O_APPEND):
            raise RuntimeError("read only")
    if event.startswith(("socket.","subprocess.","os.system","os.exec","os.spawn","ctypes.",
                         "os.remove","os.rename","os.mkdir","os.link","os.chmod")):
        raise RuntimeError("offline")
    if event=="import" and args[0] in ("whole","head","admission","life"):
        raise RuntimeError("no training modules")


if __name__=="__main__":
    e.need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,"verify","flags")
    sys.addaudithook(readonly)
    if sys.argv[1:] == ["verify"]:
        r=read(ROOT/"receipt.json")
        if r["status"]=="PASS":
            res=replay(ROOT,r["design"])
            e.eq(res,read(ROOT/"recheck.json"),"review","result")
            answer=receipt(ROOT,r["design"],res)
        else:
            design(ROOT,r["design"])
            e.need(r["status"]=="STOP" and "first-error.json" in r["files"],"negative","stop")
            answer=dict(r,files={n:filepin(ROOT/n) for n in r["files"]})
        e.eq(answer,r,"receipt","mismatch")
        sys.stdout.buffer.write(e.enc(answer))
    else:
        raise SystemExit(2)
