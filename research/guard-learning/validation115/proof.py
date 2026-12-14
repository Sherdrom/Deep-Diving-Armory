"""Independent fixture-only reread. Uses no code from engineering or the first receiver."""
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import sys
import zipfile


def key(x):
    return sha256(x).hexdigest()


def norm(obj):
    return (json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


def require(ok,location):
    if not ok:
        raise ValueError(location)


def calculate(z,folder,model):
    def file(k):
        return z.read(folder+"/"+k)
    def stream(k):
        return list(map(json.loads,file("fixture/"+k+".jsonl").splitlines()))
    ev,rt=stream("events"),stream("runtime")
    name=json.loads(file("jobs.json"))[0]["episode"]
    def kind(k):
        return [(i,e["tick"],e["data"]) for i,e in enumerate(ev,1) if e["kind"]==k]
    def channel(k):
        return [(x["ordinal"],x["frame"],x["data"]) for x in rt if x["channel"]==k]
    stage=kind("stage")[0][2]
    ids=stage["ids"]
    require(ids==channel("starts")[0][2]["ids"]+[ids[-1]] and
            [x["ordinal"] for x in rt]==list(range(1,len(rt)+1)) and
            all(x["episode"]==name for x in rt),"identity")
    end=kind("life_end")
    require(all(d["state"]["dead"] and d["same"] and d["key"]["id"]==d["state"]["id"]
                for _,_,d in end),"death")
    first=None
    for n,(ln,t,d) in enumerate(kind("life_sample")):
        require(t==n*30 and first is None,"clock/terminal")
        values={x["key"]["id"]:(True,x["state"]["down"],x["state"]["lastattacker"])
                for i,_,x in end if i<ln}
        for text in d["raw"]:
            cols=dict(k.split("=") for k in text.split()[1:])
            who=int(cols["id"])
            require(who not in values and cols["removed"]=="False","state")
            values[who]=(cols["dead"]=="True",cols["down"]=="True",int(cols["lastattacker"]))
        require(set(values)==set(ids),"roster")
        left,right,target=[values[k] for k in ids]
        win=(target[0] or target[1]) and target[2] in ids[:2]
        if target[0] or win or left[0] and right[0] or t==5400:
            first=t
    require(first and len(kind("life_endpoint"))==1 and first==kind("life_endpoint")[0][1],"end")
    sign=1 if win else -1
    require([t for _,t,_ in kind("eligibility")]==[t for _,t,_ in kind("life_motion")]==
            list(range(first+1)),"coverage")
    motions={t:{x["id"] for x in d["positions"]} for _,t,d in kind("life_motion")}
    for l,t,d in end:
        who=d["key"]["id"]
        require(all((who in members)==(frame<t) for frame,members in motions.items()),"personal-stop")
    req=kind("life_request")
    out=kind("neural")
    picks=kind("choice")
    vectors=channel("route_inputs")
    require(len(req)==len(out)==len(picks)==len(vectors)==len(channel("ranks")),"n")
    weights=model["theta"]
    derivatives=[]
    tickets=[]
    for n,((l,t,a),(line,tn,b),(ch,tc,c),(row,tv,x)) in enumerate(zip(req,out,picks,vectors)):
        w=json.loads(x["wire"])
        ctx=w["context"]
        seat="h%d"%a["slot"]
        cnt=160+n
        ticket=dict(game=name,seat=seat,seq=a["seq"],call=ctx["call"],frame=t,binding=key(x["wire"].encode()))
        require(l+1==line==ch-1 and tn==t==tc==tv and ctx["seat"]==seat and a["id"]==ids[a["slot"]]
                and b["ticket"]==ticket==c["ticket"] and b["counter"]==cnt and
                not any(i<l and q["key"]["id"]==a["id"] for i,_,q in end),"triplet")
        mat=[item["values"] for item in w["packet"]["rows"]]
        require([item["id"] for item in w["packet"]["rows"]]==ctx["legal"],"candidates")
        draw=(int(key(f"sample/110/{cnt}".encode())[:13],16)+.5)/2**52
        hidden=[[math.tanh(math.fsum(weights[7*i+j]*a for j,a in enumerate(x+[1.])))
                 for i in range(8)] for x in mat]
        mass=[math.exp(x[0]+4*x[3]+x[4]+.5*x[5]+math.fsum(a*b for a,b in zip(weights[56:],h)))
              for x,h in zip(mat,hidden)]
        prob=[v/sum(mass) for v in mass]
        selected=next((i for i in range(len(prob)) if sum(prob[:i+1])>draw),len(prob)-1)
        require(b["draw"]==draw and b["index"]==c["index"]==selected
                and c["target"]==(ctx["legal"][selected] if mat else 0)
                and len(b["evaluation"]["probabilities"])==len(prob) and
                all(abs(p-q)<2e-12 for p,q in zip(b["evaluation"]["probabilities"],prob)),"behavior")
        # Vector-Jacobian product in binary64, separate from the receiver's decimal pair differences.
        g=[0.]*64
        for i,(h,x,p) in enumerate(zip(hidden,mat,prob)):
            factor=(i==selected)-p
            for j,y in enumerate(h):
                g[56+j]+=factor*y
                for col,num in enumerate(x+[1.]):
                    g[7*j+col]+=weights[56+j]*(1-y*y)*num*factor
        derivatives.append(g)
        tickets.append([cnt,row,ch,selected,key(norm(ticket)),len(set(map(tuple,mat)))])
    sends=channel("callback")
    closes=channel("actions")
    deliveries=[(i,d) for i,_,d in channel("before") if d["previous"] is not None]
    require(len(closes)==len(channel("execution")) and len(sends)==len(channel("callback_return")),"lifecycle")
    for i,d in deliveries:
        require(any(c==d["previous"] and c["actor"]==d["seat"] and j<i for j,_,c in closes),"delivery")
    for i,frame,a in closes:
        cb=[t for j,t,v in sends if j<i and v["seat"]==a["actor"] and v["seq"]==a["seq"]]
        require(a["end"]==frame and a["requests"]==len(cb) and a["issued"]==(cb[0] if cb else None),"callback")
    # Only now read the frozen copies of the verdict.
    receipt=json.loads(file("receipt.json"))
    require(receipt["reward"]==sign and receipt["result"]["states"]["ticks"]==first and
            file("assembled.json")==file("episode.json") and receipt["authorized"] is False and
            receipt["trainingEligible"] is False and receipt["updates"]==0,"receipt")
    return dict(first=first,reward=sign,denominator=1,draws=len(tickets),nextCursor=160+len(tickets),
                closed=len(closes),callbacks=len(sends),delivered=len(deliveries),index=tickets,
                gradient=[sign*math.fsum(g[j] for g in derivatives) for j in range(64)],partials=derivatives)


def compare(other,main):
    require(other["first"]==main["first"] and other["reward"]==main["teamReward"]
            and other["nextCursor"]==main["nextCursor"] and main["denominator"]==other["denominator"]==1,
            "outcome")
    require(other["index"]==[[t[k] for k in ("counter","input","choice","index","ticket","distinct")]
                            for t in main["terms"]],"ticket-order")
    for k,to in (("closed","closed"),("callbacks","callbackRows"),("delivered","deliveries")):
        require(other[k]==main["summary"][to],k)
    pairs=[(other["gradient"],main["gradient"])]+list(zip(other["partials"],[q["gradient"] for q in main["terms"]]))
    require(all(len(a)==len(b)==64 for a,b in pairs),"width")
    err=max(abs(x-y) for a,b in pairs for x,y in zip(a,b))
    require(err<=2e-12,"gradient")
    return err


def review(out,h):
    plan=json.loads((out/"design.json").read_bytes())
    require(key(norm(plan))==h,"design")
    for name,hash_ in plan["files"].items():
        require(key((out/"code"/name).read_bytes())==hash_,name)
    dest=out/"independent"
    dest.mkdir()
    stage="pinned source"
    try:
        archive=Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives"
        blob=(archive/(plan["name"]+".zip")).read_bytes()
        require(key(blob)==plan["engineering"],"source")
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            root=plan["name"]+"/"
            model=z.read(root+"policy.json")
            require(key(model)==plan["model"],"policy")
            for stage in ("testflow","testzero"):
                b=calculate(z,root+stage,json.loads(model))
                (dest/(stage+".json")).write_bytes(norm(b))
            s=json.loads(z.read(root+"receipt.json"))
            require(s["status"]=="STOP" and "reward" not in s and
                    key(norm(s))==plan["stop"] and root+"bindings.json" not in z.namelist(),"stop")
        stage="comparison"
        report=json.loads((out/"main.json").read_bytes())
        require(report["design"]==h and report["shape"]["only"]=="synthetic" and
                report["shape"]["recordBit"] is report["shape"]["receiptBit"] is True
                and report["shape"]["authorized"] is report["shape"]["release"] is False
                and not report["stop"]["gradientComputed"],"scope")
        errors={}
        for stage in ("testflow","testzero"):
            first=json.loads((out/(stage+".json")).read_bytes())
            require(key(norm(first))==report[stage],stage)
            errors[stage]=compare(json.loads((dest/(stage+".json")).read_bytes()),first)
        require(len(report["faults"])==len(plan["faults"])<=24 and all(
            report["faults"][k]["rejected"]==v and report["faults"][k]["at"] for k,v in plan["faults"].items()),
            "failure-witnesses")
        receipt=dict(schema=plan["version"],decision="FIXTURES_AND_SHAPE_ONLY",design=h,
                     main=key(norm(report)),independent={k:key((dest/(k+".json")).read_bytes())
                     for k in ("testflow","testzero")},maxAbs=errors,mutations=len(plan["faults"]),
                     trials=dict(main=1,review=1,engineeringFixtures=2,syntheticShapes=1,negativeArchives=1),
                     actualPassVerified=False,authorized=False,updates=0,released=0)
        with (out/"receipt.json").open("xb") as stream:
            stream.write(norm(receipt))
        print(norm(receipt).decode(),end="")
    except Exception as ex:
        (out/"first-difference.json").write_bytes(norm(dict(stage=stage,where="independent",type=type(ex).__name__,
                                                            reason=str(ex)[:100])))
        raise


def verify(out,pin):
    def check(file,h):
        b=(out/file).read_bytes()
        require(key(b)==h,file)
        return json.loads(b)
    r=check("receipt.json",pin)
    d=check("design.json",r["design"])
    m=check("main.json",r["main"])
    require(m["design"]==r["design"] and not (out/"first-difference.json").exists(),"status")
    for k,h in r["independent"].items():
        require(compare(check("independent/"+k+".json",h),check(k+".json",m[k]))==r["maxAbs"][k],k)
    require(all(m["faults"][k]["rejected"]==v for k,v in d["faults"].items()) and not r["authorized"],"reject")
    print(norm(r).decode(),end="")


if __name__=="__main__":
    if len(sys.argv)!=4 or sys.argv[1] not in ("review","verify"):
        raise SystemExit("review ROOT DESIGN_SHA | verify ROOT RECEIPT_SHA")
    (review if sys.argv[1]=="review" else verify)(Path(sys.argv[2]),sys.argv[3])
