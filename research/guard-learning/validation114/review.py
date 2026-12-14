"""Read-only second derivation, plus one isolated contrast with frozen 113."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import math
from suite import (design, read, put, NAMES, FAULTS, BASE, P113, ZIP113, POLICY, ZIP110,
                   R113, MAIN, RAW, enc, digest, sha, pinned, test, decode, VERSION)
import io
import zipfile


def model8():
    with zipfile.ZipFile(io.BytesIO(pinned(POLICY,ZIP110))) as z:
        return decode(z.read("primary/model-8.json"),"model")


def risk(theta, pairs, sign):
    # Log likelihood of the already consumed options. Never re-sample when perturbing.
    def logit(x):
        base=x[0]+4*x[3]+x[4]+x[5]/2
        return base+math.fsum(theta[56+j]*math.tanh(math.fsum(
            theta[7*j+i]*a for i,a in enumerate(x+[1.]))) for j in range(8))
    terms=[]
    for rows,k in pairs:
        if len(rows)>1:
            z=[logit(x) for x in rows]
            terms.append(z[k]-math.log(math.fsum(map(math.exp,z))))
    return sign*math.fsum(terms)


def numeric(theta,pairs,sign):
    out=[]
    for j in range(64):
        left,right=theta[:],theta[:]
        left[j]-=1e-5
        right[j]+=1e-5
        out.append((risk(right,pairs,sign)-risk(left,pairs,sign))/2e-5)
    return out


def diff(x,y):
    test(len(x)==len(y)==64,"gradient","width")
    return max(abs(a-b) for a,b in zip(x,y))


def records(folder, pin):
    m=decode(pinned(folder/"manifest.json",pin),"review-pin")
    root=folder/"evidence"
    files={k:pinned(root/k,m["files"][k]) for k in list(MAIN)+["journal/"+s for s in RAW]}
    ev,rt=([decode(b,n) for b in files["journal/"+n].splitlines()] for n in RAW)
    return m,ev,rt,decode(files["episode.json"],"r"),decode(files["receipt.json"],"s")


def second(name, bundle, theta):
    meta,ev,rt,record,receipt=bundle
    ids=meta["actors"]
    def grab(key):
        return [(n,x["tick"],x["data"]) for n,x in enumerate(ev,1) if x["kind"]==key]
    def select(key):
        return [(v["ordinal"],v["frame"],v["data"]) for v in rt if v["channel"]==key]
    deaths=grab("life_end")
    test(all(v["state"]["dead"] and v["same"] and ids[v["key"]["slot"]]==v["state"]["id"]
             for _,_,v in deaths),name,"death")
    test([t for _,t,_ in grab("life_motion")]==list(range(31)),name,"motion")
    for i,t,s in grab("life_sample"):
        active={d["state"]["id"]:d["state"] for j,_,d in deaths if j<i}
        for line in s["raw"]:
            kv=dict(p.split("=") for p in line.split()[1:])
            a=int(kv["id"])
            test(a not in active,name,"duplicated identity")
            active[a]=dict(dead=kv["dead"]=="True",down=kv["down"]=="True",lastattacker=int(kv["lastattacker"]))
        test(set(active)==set(ids),name,"roster")
        h0,h1,e=map(active.get,ids)
        success=e["lastattacker"] in ids[:2] and (e["down"] or e["dead"])
        if success or e["dead"] or (h0["dead"] and h1["dead"]) or t>=5400:
            break
    test(t==30 and [u for _,u,_ in grab("life_sample")]==[0,30] and
         success==(name in ("joined","parallel")),name,"fixture-first-terminal")
    first=t
    sign=1 if success else -1
    req=grab("life_request")
    obs=select("route_inputs")
    used=grab("choice")
    outs=grab("neural")
    test(len(req)==len(obs)==len(used)==len(outs)<=16,name,"coverage")
    pairs,lines=[],[]
    for n,((i,t,a),(j,u,x),(k,v,c),(l,w,y)) in enumerate(zip(req,obs,used,outs)):
        wire=decode(x["wire"],name)
        ctx=wire["context"]
        owner=ctx["seat"]
        key=sha(x["wire"].encode())
        sample=(int(sha(f"sample/110/{n+160}".encode())[:13],16)+.5)/2**52
        test(i+2==k==l+1 and t==u==v==w and owner=="h"+str(a["slot"]) and
             y["ticket"]==c["ticket"] and key==x["binding"]==y["ticket"]["binding"] and
             ctx["seq"]==a["seq"] and ids[a["slot"]]==a["id"] and
             sample==y["draw"] and y["counter"]==n+160 and
             not any(line<i and d["key"]["id"]==a["id"] for line,_,d in deaths),name,"raw-join")
        rows=[q["values"] for q in wire["packet"]["rows"]]
        z=[r[0]+4*r[3]+r[4]+r[5]/2+sum(theta[56+h]*math.tanh(
            sum(theta[7*h+u]*s for u,s in enumerate(r+[1.]))) for h in range(8)) for r in rows]
        mass=list(map(math.exp,z))
        idx=next((a for a in range(len(rows)) if sum(mass[:a+1])>sample*sum(mass)),-1)
        test(idx==c["index"]==y["index"] and c["target"]==(ctx["legal"][idx] if rows else 0),
             name,"independent-action")
        pairs.append((rows,idx))
        lines.append([i,j,owner,n+160,idx,key])
    callbacks=select("callback")
    closures=select("actions")
    dispatch=select("execution")
    delivery=[d["previous"] for _,_,d in select("before") if d["previous"] is not None]
    test(len(closures)==len(dispatch) and len(callbacks)==len(select("callback_return")) and
         all(any(d==c for _,_,c in closures) for d in delivery),name,"execution")
    for n,t,a in dispatch:
        c,=[x for j,_,x in closures if j>n and (x["actor"],x["seq"])==(a["seat"],a["seq"])]
        times=[v for j,v,d in callbacks if j>n and d["seat"]==a["seat"] and d["seq"]==a["seq"]]
        test(c["target"]==a["goal"] and c["start"]==t and c["requests"]==len(times)
             and c["issued"]==(times[0] if times else None),name,"close")
    if req:
        old,=[(i,q) for i,q in enumerate(lines) if q[2]=="h0"]
        dead_line=deaths[0][0]
        test(old[1][0]<dead_line and len(pairs[old[0]][0])>1 and
             any(q[0]>dead_line and q[2]=="h1" for q in lines) and
             not any(d["actor"]=="h0" for d in delivery),name,"retained")
        omitted=numeric(theta,pairs[:old[0]]+pairs[old[0]+1:],sign)
    else:
        omitted=None
    g=numeric(theta,pairs,sign)
    return dict(episode=meta["episode"],bindings=lines,draws=len(pairs),cursor=160+len(pairs),
                counters=dict(executions=len(dispatch),closed=len(closures),callbacks=len(callbacks),
                              received=len(delivery),cache=sum(a["legal"] is None for _,_,a in dispatch)),
                first=first,reward=sign,denominator=1,
                fixedActionDifference=g,dropDeathMaxError=diff(g,omitted) if omitted is not None else None)


def witness(name,bundle,base):
    """Independent witnesses on resealed sources, separate from the reason classifier."""
    meta,e,r,rec,receipt=bundle
    original,ev,rt,doc,rs=base
    q=rec["requests"]
    death=next(i for i,d in enumerate(e) if d["kind"]=="life_end")
    h0=next(i for i,d in enumerate(e) if d["kind"]=="life_request" and d["tick"]==4)
    # No use of the primary checker's control flow or error strings.
    if name=="two-valid-streams":
        return r!=rt and e==ev
    if name=="wrong-episode":
        return r[1]["episode"]!=meta["episode"]
    if name=="wrong-seat":
        return e[h0]["data"]["id"]==meta["actors"][1] and e[h0+1]["data"]["ticket"]["seat"]=="h0"
    if name=="lost-before-death":
        return len(q)+1==sum(x["kind"]=="choice" for x in e) and all(z["seat"]!="h0" for z in q)
    if name=="death-first-same-tick":
        return death<h0 and e[h0]["tick"]==e[death]["tick"]
    if name=="forged-delivery":
        return r[q[2]["action"]["receivedAt"]-1]["data"]["seat"]!="h0"
    if name=="receipt-from-peer":
        return r[q[3]["before"]-1]["data"]["previous"]["actor"]!="h1"
    if name=="cache-as-draw":
        return e[q[-1]["neural"]-1]["data"]["counter"]==160+len(q)
    if name=="early-win-declared-late":
        return rec["verdict"]["ticks"]>e[-3]["tick"] and rec["verdict"]["win"]==e[-3]["data"]["win"]
    if name=="skip-first-win":
        return e[-3]["tick"]!=e[-4]["tick"]
    if name=="double-return":
        return rec["rewards"]==[1,1]
    if name=="action-return":
        return q[2]["reward"]==1
    if name=="model-mismatch":
        return rec["model"]!=e[1]["data"]["policy"]
    if name=="fake-native":
        return meta["origin"]=="native-development" and e[0]["data"]["fixture"]
    if name=="down-as-death":
        return not e[death]["data"]["state"]["dead"]
    if name=="wrong-mask":
        return not all(q[1]["mask"])
    if name=="illegal-choice":
        return e[h0+2]["data"]["index"]>=len(q[2]["mask"])
    if name=="wrong-probability":
        return abs(sum(e[h0+1]["data"]["evaluation"]["probabilities"])-1)>.009
    if name=="missing-callback-return":
        n=q[1]["callbacks"][0]
        return r[n]["data"]["seq"]!=r[n-1]["data"]["seq"]
    if name=="wrong-closure":
        return r[q[2]["action"]["close"]-1]["data"]["requests"]>len(q[2]["callbacks"])
    if name=="second-terminal":
        return sum(x["kind"]=="life_endpoint" for x in e)==2
    if name=="clock-gap":
        return e[5]["worlds"]!=e[4]["worlds"]
    if name=="wrong-cursor-end":
        return rec["nextCursor"]!=160+len(q)
    if name=="forged-eligibility":
        return receipt["trainingEligible"] and not rec["trainable"]
    return False


def frozen_contrast(path, m, bundle):
    """Only decode/score one synthetic loss after the independent files are durable."""
    package=BASE/P113
    pinned(package,ZIP113)
    inner=str(package)+"/"+P113[:-4]
    sys.path[:0]=[inner+"/"+x for x in ("policy113","policy110","probe113")]
    import admission
    import whole
    import head
    meta,ev,rt,r,s=bundle
    info,samples,reward,last=admission.decode(path/"evidence/journal",r,s,m,160,"n8-single-life/1")
    import life
    for module in (admission,whole,head,life):
        test(module.__file__.startswith(inner+"/"),"contrast","foreign-code")
    terms=[head.log_gradient(m,*step) if sum(step[1])>1 else [0.]*64 for _,_,step in samples]
    g=[reward*math.fsum(v[i] for v in terms) for i in range(64)]
    return dict(decoder=ZIP113,info=info,reward=reward,last=last,gradient=g,
                bindings=[[cnt,key,step[2]] for cnt,key,step in samples])


def review(out,h):
    plan=design(out,h)
    path=out/"independent"
    path.mkdir()
    here="identity"
    try:
        m=model8()
        rows={}
        inputs={}
        # Seal second derivation before reading the first implementation's numbers.
        for name in NAMES:
            here=name
            inputs[name]=records(out/"cases"/name,plan["cases"][name])
            rows[name]=second(name,inputs[name],m["theta"])
            put(path/(name+".json"),rows[name])
        main=read(out/"main.json")
        test(main["design"]==h,"main","design")
        errors={}
        for name,b in rows.items():
            here=name
            a=read(out/"main"/(name+".json"))
            test(digest(a)==main["results"][name]["sha"],name,"main-sha")
            test([a["nextCursor"],a["denominator"],a["teamReward"],a["verdict"]["ticks"]]==
                 [b["cursor"],b["denominator"],b["reward"],b["first"]],name,"terminal")
            test([[x["line"],x["input"],x["seat"],x["counter"],x["index"],
                   x["action"] and x["action"]["index"]] for x in a["requests"]]==
                 [[i,j,s,c,idx,idx if idx>=0 else None] for i,j,s,c,idx,_ in b["bindings"]],name,"index")
            test(len(a["actions"])==b["counters"]["executions"] and len(a["cache"])==b["counters"]["cache"]
                 and sum(len(x["callbacks"]) for x in a["actions"])==b["counters"]["callbacks"]
                 and sum(x["receivedAt"] is not None for x in a["actions"])==b["counters"]["received"],name,"dispatch")
            errors[name]=diff(a["gradient"],b["fixedActionDifference"])
            test(errors[name]<1e-8 and (not b["draws"] or b["dropDeathMaxError"]>1e-8),name,"gradient")
        for name,expect in FAULTS.items():
            here=name
            negative=records(out/"cases"/name,plan["cases"][name])
            test(witness(name,negative,inputs["joined"]),name,"missing-witness")
            got=read(out/"main"/(name+".json"))
            test(got==main["results"][name] and got["rejected"]==expect and got["at"],name,"mutant")
            if name=="two-valid-streams":
                test(negative[1]==inputs["joined"][1] and negative[2]==inputs["parallel"][2]
                     and negative[2]!=inputs["joined"][2],name,"splice")
        here="frozen-113"
        comp=frozen_contrast(out/"cases/loss",m,inputs["loss"])
        put(path/"contrast.json",comp)
        a=read(out/"main/loss.json")
        err=diff(a["gradient"],comp["gradient"])
        test(err<=2e-12 and comp["reward"]==a["teamReward"] and comp["info"]["next"]==a["nextCursor"]
             and comp["bindings"]==[[n,key,idx] for _,_,_,n,idx,key in rows["loss"]["bindings"]]
             and comp["info"]["unissued"]==1 and comp["info"]["issued"]==1,here,"decoder")
        receipt=dict(schema=VERSION,decision="SYNTHETIC_ONLY",design=h,main=digest(main),base=plan["base"],
                     fixtureAlternatives=["joined","parallel"],counts=plan["expected"],rejected=len(FAULTS),
                     numericalErrors=errors,contrastMaxAbs=err,contrast=digest(comp),receipt113=R113,
                     independent={name:digest(row) for name,row in rows.items()},
                     reviews=1,mainRuns=1,authorization=0,training=0,native=0)
        put(out/"receipt.json",receipt)
        print(enc(receipt).decode(),end="")
    except Exception as err:
        put(out/"first-difference.json",dict(stage="review",case=here,reason=str(err)))
        raise


def verify(out,pin):
    # Archive-only integrity verification. No recomputation, decoding imports, or writes.
    receipt=decode(pinned(out/"receipt.json",pin),"receipt")
    plan=design(out,receipt["design"])
    main=decode(pinned(out/"main.json",receipt["main"]),"main")
    test(main["design"]==receipt["design"] and not (out/"first-difference.json").exists(),"design","status")
    for name,p in plan["cases"].items():
        records(out/"cases"/name,p)
        a=read(out/"main"/(name+".json"))
        if name in FAULTS:
            test(a==main["results"][name] and a["rejected"]==plan["errors"][name],name,"failure")
        else:
            b=decode(pinned(out/"independent"/(name+".json"),receipt["independent"][name]),name)
            test(digest(a)==main["results"][name]["sha"] and
                 diff(a["gradient"],b["fixedActionDifference"])==receipt["numericalErrors"][name]<1e-8
                 and b["cursor"]==a["nextCursor"] and b["reward"]==a["teamReward"] and
                 a["authorized"] is False and a["trainable"] is False,name,"independent")
    pinned(out/"independent/contrast.json",receipt["contrast"])
    print(enc(receipt).decode(),end="")


if __name__=="__main__":
    if len(sys.argv)!=4 or sys.argv[1] not in ("review","verify"):
        raise SystemExit("review OUT DESIGN_SHA | verify OUT RECEIPT_SHA")
    (review if sys.argv[1]=="review" else verify)(Path(sys.argv[2]),sys.argv[3])
