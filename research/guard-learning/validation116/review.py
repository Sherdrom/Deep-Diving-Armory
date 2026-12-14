"""Read-only reconstruction. Neither admission nor the optimizer is imported here."""
import math
from pathlib import Path
import sys

CODE=Path(__file__).resolve().parent
sys.path.insert(0,str(CODE))
import evidence as e

ROOT=CODE.parent
NAMES=("evidence.py","checks.py","review.py","once.py","README.md")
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


def probabilities(f,locked,m0,m1):
    seq=[x for x in e.v.rows(f,"27255/runtime.jsonl") if x["channel"]=="route_inputs"]
    e.need(len(seq)==len(locked["terms"])==44,"forward","count")
    rows=[]
    for pos,(q,source) in enumerate(zip(locked["terms"],seq)):
        wire=source["data"]["wire"]
        candidates=[x["values"] for x in e.load(wire,"input")["packet"]["rows"]]
        e.need(e.sha(wire.encode())==q["binding"] and e.digest(candidates)==q["matrix"] and
               source["ordinal"]==q["input"] and q["mask"]==e.digest([True]*len(candidates)),
               f"input:{pos}","changed")
        before,after=[same_input(m,candidates) for m in (m0,m1)]
        idx=q["index"]
        e.need(all(0<=p<=1 for p in after+before) and abs(math.fsum(after)-1)<1e-12
               and abs(before[idx]-q["probability"])<=2e-12,"forward","probability")
        rows.append(dict(counter=q["counter"],seat=q["seat"],input=q["input"],oldIndex=idx,
                old=before[idx],new=after[idx],delta=after[idx]-before[idx],
                tv=.5*math.fsum(abs(x-y) for x,y in zip(after,before)),
                changedGreedy=before.index(max(before))!=after.index(max(after)),
                distribution=e.digest(after)))
    return dict(n=len(rows),up=sum(x["delta"]>0 for x in rows),down=sum(x["delta"]<0 for x in rows),
        greedy=sum(x["changedGreedy"] for x in rows),meanDelta=math.fsum(r["delta"] for r in rows)/len(rows),
        meanTV=math.fsum(x["tv"] for x in rows)/len(rows),maxTV=max(x["tv"] for x in rows),rows=rows)


def mathematical(f,lock,output):
    cp=f.obj("state.json")
    old=cp["model"]
    st=read(output/"state-9.json")
    m=read(output/"model-9.json")
    step=read(output/"optimizer-proof.json")
    e.eq(st["model"],m,"restore","model")
    e.eq(st,dict(cp,cursor=204,previous=e.STATE,step=9,model=m,policy=e.digest(m),
                 velocity=st["velocity"]),"restore","state")
    e.eq(m,dict(old,step=9,parent=e.MODEL,theta=m["theta"]),"restore","lineage")
    e.need(e.digest(m)==filepin(output/"model-9.json")==st["policy"] and
           e.digest(st)==filepin(output/"state-9.json") and max(map(abs,m["theta"]))<=4,
           "model-9","identity")
    g=lock["gradient"]
    full=step["full"]
    e.eq(full,dict(denominator=1,feedback="SIGNAL",start=160,next=204,gradient=full["gradient"]),
         "optimizer","scope")
    e.eq(step["perEpisode"],[dict(f.obj("receipt.json")["decoded"],signed=full["gradient"],
         opposite=[-x for x in full["gradient"]])],"optimizer","return-once")
    terms=step["terms"]
    e.need(len(terms)==len(lock["terms"])==44,"optimizer","count")
    err=[]
    for i,(term,q) in enumerate(zip(terms,lock["terms"])):
        e.need(term["counter"]==q["counter"]==160+i and term["binding"]==q["binding"],f"term:{i}","ticket")
        err.append(error(term["gradient"],q["gradient"],f"term:{i}"))
    e.eq([-math.fsum(t["gradient"][i] for t in terms) for i in range(64)],
         full["gradient"],"gradient","one-return")
    gerr=error(full["gradient"],g,"feedback")
    # Audit the saved values against the signed precommit. No call to update.
    carry=[0.5*x for x in cp["velocity"]]
    velocity=[a+b for a,b in zip(carry,g)]
    oldw,neww=old["theta"],m["theta"]
    actual=[x-y for x,y in zip(neww,oldw)]
    incr=[x-.24*d for x,d in zip(actual,carry)]
    metrics=dict(termMax=max(err),gradientMax=gerr,velocityMax=error(st["velocity"],velocity,"velocity"),
       parameterMax=error(neww,[x+.24*d for x,d in zip(oldw,velocity)],"theta"),
       feedbackMax=error(incr,[.24*x for x in g],"feedback-increment"),
       gradientL2=norm(g),deltaL2=norm(actual),maxAbsDelta=max(map(abs,actual)),
       retainedMomentumL2=.24*norm(carry),feedbackL2=norm(incr),
       changed=sum(x!=0 for x in actual),hiddenL2=norm(actual[:56]),readoutL2=norm(actual[56:]),
       nonzeroTerms=sum(any(t["gradient"]) for t in lock["terms"]))
    e.need(metrics["feedbackL2"]>TOL and metrics["deltaL2"]>TOL,"feedback","zero")
    e.eq(step["binding"],dict(archive=e.SOURCE,grant=e.GRANT,record=e.RECORD,receipt=e.RECEIPT,
            game=e.KEY,anchor=e.STATE,policy=e.MODEL,source="native",next=204,step=9,independent=e.digest(lock)),
         "update","inputs")
    behavior=probabilities(f,lock,old,m)
    return dict(numbers=metrics,behavior=behavior,checkpoint=e.digest(st),model=e.digest(m),
                previous=e.STATE,parent=e.MODEL,source="native-development",step=9,cursor=204)


def design(out,pin):
    d=read(out/"design.json")
    e.need(filepin(out/"design.json")==pin==e.digest(d),"design","pin")
    e.eq(d["code"],{name:filepin(out/"code"/name) for name in NAMES},"code","seal")
    e.eq(d["source"],dict(base=e.BASE,archive=e.SOURCE,reader=e.VZIP,core=e.v.ZV,policy110=e.c.ZIP110,
         grants=[e.GRANT],pins=e.FILES),"design","source")
    e.need(d["preflight"]==filepin(out/"checks.json") and d["tolerance"]==TOL,"design","preflight")
    check=read(out/"checks.json")
    e.need(len(check["negative"])==22 and set(check["synthetic"])==set(e.FIX)
           and check["training"]==0,"checks","count")
    e.need(filepin(out/"verify.sh")==d["shell"],"design","shell")
    return d


def lockproof(out,pin):
    design(out,pin)
    a=read(out/"independent.json")
    e.need(e.digest(a)==filepin(out/"independent.json"),"independent","canonical")
    e.eq(read(out/"audit-lock.json"),dict(design=pin,grant=e.GRANT,independent=e.digest(a),
         gradient=e.digest(a["gradient"]),record=e.RECORD,eligible=True),"lock","audit")
    e.need(a["episode"]==e.KEY and a["nextCursor"]==204 and a["denominator"]==1
           and a["teamReward"]==-1 and a["stats"]["pg"]==len(a["terms"])==44 and
           [x["counter"] for x in a["terms"]]==list(range(160,204)),"lock","condition")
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
    e.eq(read(out/"reentry.json"),dict(status="ALREADY_CONSUMED",calls=0,
         model=res["model"],checkpoint=res["checkpoint"]),"reentry","fence")
    return res


def receipt(out,pin,report):
    a=read(out/"independent.json")
    names=["design.json","checks.json","claim.json","independent.json","audit-lock.json",
           "reentry.json","model-9.json","state-9.json","optimizer-proof.json","recheck.json",
           "once.json","verify.sh"]+["code/"+n for n in NAMES]
    e.eq(read(out/"once.json"),dict(grant=e.GRANT,updates=1,source="native",
        policy=report["model"],checkpoint=report["checkpoint"],originalUnchanged=True,
        permissionRestored=True),"once","result")
    return dict(schema="native-step/116-V.1",status="PASS",design=pin,scope="seen-development-only",
            starts=0,games=0,priorEpisodes=1,updates=1,negative=22,fixtures=2,activeAuthorization=False,
            promotion=False,step=[8,9],cursor=[160,204],episode=e.KEY,source=e.SOURCE,grant=e.GRANT,
            reward=a["teamReward"],denominator=1,stats=a["stats"],judge=a["judge"],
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
    if sys.argv[1]=="check":
        pin=sys.argv[2]
        sys.stdout.buffer.write(e.enc(replay(ROOT,pin)))
    elif sys.argv[1:] == ["verify"]:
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

