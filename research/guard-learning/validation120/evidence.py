"""120-V offline chain, raw actor streams and signed precommit. No optimizer."""
import math
from collections import Counter
from pathlib import Path

import ledger as c
from ledger import (sha, enc, digest, decode as load, test as need, equal as eq, fields,
                    Reject, START, MODEL, STATE, S8, P8)

from chain import (LIB, KEY, NAME, SOURCE, GRANT, RECORD, RECEIPT, FREEZE, PLAN, LINEAGE, PR, SB,
                   FILES, FIX, OPT, P9, S9, sources, release, parent, carry_files)


class Evidence(c.Files):
    def read(self, name):
        b = super().read(name)
        if Path(name).suffix == ".sb":
            return b.replace(b"$HOME/Library/", str(Path.home()).encode()+b"/Library/")
        return b


def transport(z):
    flat=c.Files(z,NAME)
    restored=Evidence(z,NAME)
    pins=flat.obj("transport.json")
    names={k[len(flat.root):] for k in z.namelist() if k.endswith(".sb")}
    need(len(names)==28 and names==set(pins),"transport","coverage")
    for n in names:
        a,b=flat.read(n),restored.read(n)
        legacy=n.endswith("/isolation.sb") and "small" in Path(n).parts
        need((b"$HOME/Library/" in a) is not legacy and (a==b) is legacy and
             b"/Users/" not in a,n,"transfer")
        eq(pins[n],dict(transfer=sha(a),original=sha(b)),n,"restore")
    need(sha(restored.read("27255/policy.sb"))==SB,"sandbox","machine")
    return pins


def archive(root=None):
    z=c.read_zip(LIB/(NAME+".zip"), SOURCE)
    flat=c.Files(z,NAME)
    flat.hashes(FILES)
    pairs=[s.split("  ",1) for s in flat.read("SHA256SUMS").decode().splitlines()]
    names={n for _,n in pairs}
    need(len(names)==len(pairs)==516 and set(z.namelist())=={NAME+"/"+n for n in names|{"SHA256SUMS"}},
         "archive","membership")
    for h,n in pairs:
        b=flat.read(n)
        need(sha(b)==h,n,"portable")
        if root is not None:
            p=root/n
            need(p.is_file() and not p.is_symlink() and p.resolve()==p and p.read_bytes()==b,n,"extraction")
    if root is not None:
        need(root.name==NAME and (root/"SHA256SUMS").read_bytes()==flat.read("SHA256SUMS") and
             {str(p.relative_to(root)) for p in root.rglob("*") if not p.is_dir()}==names|{"SHA256SUMS"},
             "extraction","extra")
    transport(z)
    return z


def grant(b):
    """Pure predicates, never grants training authority."""
    a,r,s,g,job=[b[k] for k in ("a","r","s","grant","job")]
    need(not b["fixture"] and a["source"]=="native-development" and g is not None,"source","non-native")
    need(a["episode"]==r["episode"]==s["episode"]==job["episode"]==KEY,"episode","wrong-id")
    need(s["authorized"] is False and type(s["updates"]) is int and not s["updates"],"receipt","spent")
    need(digest([job])==s["plan"] and digest(b["spec"])==FREEZE==s["freeze"],"job","plan")
    need(g["state"]==a["checkpoint"]==STATE and g["policy"]==a["model"]==MODEL,"grant","model")
    need(g["start"]==a["initialCursor"]==START and a["nextCursor"]==229,"grant","cursor")
    need(len(g["entries"])==1 and g["entries"][0]["folder"]=="." and
         g["entries"][0]["journal"]=="27255","bindings","scope")
    c.gate(b)
    need(digest(r)==RECORD and digest(s)==RECEIPT and digest(g)==GRANT,"grant","external-pin")


def identity(f,case):
    fixture=bool(case)
    j="fixture" if fixture else "27255"
    a,r,s,spec,src,en=[f.obj(n+".json") for n in ("assembled","episode","receipt","freeze","source","engine")]
    job,=f.obj("jobs.json")
    for n,x in (("assembled",a),("episode",r),("receipt",s)):
        need(enc(x)==f.read(n+".json"),n,"canonical")
    need(not any(f.has(k) for k in ("STOP",j+"/errors.jsonl","stop-pins.json")) and
         f.has("bindings.json") is not fixture,"source","failure")
    b=dict(a=a,r=r,s=s,grant=None if fixture else f.obj("bindings.json"),job=job,spec=spec,j=j,fixture=fixture)
    if fixture:
        need(digest(s)==FIX[case] and job["episode"]=="fixture-only-119","case","fixture")
        c.gate(b)
    else:
        grant(b)
    need(a["source"]==("fixture-only" if fixture else "native-development") and
         spec["fixture"] is fixture and spec["entry"]==en["Probe.dll"] and spec["base"]==src["base"] and
         src["adapter"]==sha(f.read("ChoiceBridge.cs"))==src["bridge"]["generated"] and
         src["dda"]==job["build"] and src["baseCommit"]=="83cf881936fc35afe776c4001a2362f686cb4b8d",
         "source","build")
    release(f,src,fixture,job)
    fields(spec,dict(model=MODEL,state=STATE,cursor=START,seed=27255),"freeze","snapshot")
    pin="4bc6e6615c6a3e2ec2df0ed2bcdf860f5d0a70c5fab957372567bb1ec8f558a8" if fixture else PLAN
    plan=f.obj("plan.json")
    eq(plan,dict(schema="probe-plan/118",depth=2,lineage=LINEAGE,seed=110,step=10,state=STATE,model=MODEL,cursor=START,
                 parent=P9,previous=S9,episode=a["episode"],job=digest([job]),
                 scope="fixture" if fixture else "native",source="fixture-handwritten" if fixture else "native-reviewed"),
       "plan","frozen")
    need(pin==sha(f.read("plan.json"))==s["behaviorPlan"]==spec["behaviorPlan"] and
         s["behaviorStep"]==spec["behaviorStep"]==10,"plan","step")
    f.hashes(spec["files"])
    f.hashes({"state.json":STATE,"policy.json":MODEL,"reference.json":c.REFERENCE,
              "original.json":"3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754"})
    ref,=f.obj("reference.json")
    eq(job,dict(ref["job"],episode=a["episode"],build=src["dda"],lifeRule=c.RULE),"job","reference")
    need(job["sub"]==en[job["start"]["sub_path"]] and job["mode"]=="N" and
         job["tier"]==8 and job["seed"]==27255,"job","mode")
    fields(s,{k:sha(f.read(n+".json")) for k,n in (("freeze","freeze"),("source","source"),
           ("plan","jobs"),("finish","finish"))},"receipt","commitments")
    raw={n+".jsonl" for n in c.SIDE+["runtime","events","guard","boundary","handoff"]}|{
        "policy.sb","watch.json","intent.json"}
    need({k[len(f.root+j+"/"):] for k in f.z.NameToInfo if k.startswith(f.root+j+"/")}==
         set(s["raw"])==raw,"raw","coverage")
    f.hashes(s["raw"],j+"/")
    eq(a["evidence"],{k:s["raw"][k] for k in ("events.jsonl","runtime.jsonl","boundary.jsonl")},
       "assembled","raw")
    if not fixture:
        pre=f.obj("precheck.json")
        need(pre["verified"] is True and pre["negative"] and pre["groups"]<=40 and pre["children"]<=10
             and pre["entry"]==spec["entry"] and pre["receipts"]==list(FIX.values())
             and pre["fixtureAssembly"]!=spec["entry"] and "precheck.json" in spec["files"],"precheck","identity")
        f.hashes(pre["source"])
    c.ownership(f,j,fixture,a["pid"],job,spec,src,s)
    return b,en


def handoff(f,b,ev,raw):
    j=b["j"]+"/"
    w=f.obj(j+"watch.json")
    seq=c.rows(f,j+"handoff.jsonl")
    eq([x["kind"] for x in seq],"challenge offer validated last release ack".split(),"handoff","order")
    ch,offer,val,last,rel,ack=[x["data"] for x in seq]
    game=b["job"]["episode"]
    pid=w["pid"]
    need(pid!=w["owner"] and w["stageSend"]>=float(w["ready"][1]) and
         w["stageSend"]<=w["started"]+w["staged"]<w["cold"]<w["hard"],"watch","phase")
    eq(ch,dict(game=game,nonce=w["nonce"],owner=w["owner"],started=w["started"],
               exe=b["spec"]["exe"],cold=w["cold"],hard=w["hard"]),"handoff","challenge")
    end=ev[-1]["tick"]
    eq([e["kind"] for e in ev[-2:]],["clear","done"],"tail","phase")
    eq([e["channel"] for e in raw[-3:]],["closure","senses","positions"],"tail","complete")
    need(ev[-2]["tick"]==end and ev[-1]["data"]["worlds"]==ev[-1]["worlds"] and
         ev[-1]["data"]["cursor"]==b["a"]["nextCursor"],"tail","scope")
    tail=dict(boot=b["spec"]["entry"],cursor=b["a"]["nextCursor"],clear=len(ev)-1,done=len(ev),
              end=end,rows=len(raw),events=b["s"]["raw"]["events.jsonl"],runtime=b["s"]["raw"]["runtime.jsonl"])
    eq(val["summary"],tail,"handoff","summary")
    sample=w["samples"][-1]
    eq(last,dict(index=len(w["samples"]),sample=sample),"handoff","last")
    need(sample["kind"]=="live" and sample["exe"]==ch["exe"] and sample["pid"]==pid,"handoff","ownership")
    fields(rel,dict(birth=w["birth"],pid=pid,nonce=w["nonce"],index=last["index"]),"handoff","release")
    for row in (offer,ack):
        need(len(row)==10 and row[:4]==[str(pid),str(w["owner"]),game,w["nonce"]] and
             row[7:]==[tail["events"],tail["runtime"],"0"] and
             abs(float(row[5])-w["cold"])<1e-6 and abs(float(row[6])-w["hard"])<1e-6,"handoff","attest")
    need(w["stageSend"]<=float(offer[4])<=val["at"]<sample["at"]<=rel["at"]<=float(ack[4])
         <=w["started"]+w["elapsed"]<w["hard"],"handoff","sequence")
    return dict(liveSamples=last["index"],tail=tail,confirmed=True)


def sessions(f,b):
    ev,raw=[c.rows(f,b["j"]+"/"+name+".jsonl") for name in ("events","runtime")]
    c.no_extra(ev,"events")
    c.no_extra(raw,"runtime")
    for name in c.SIDE:
        eq([r["data"] for r in raw if r["channel"]==name],c.rows(f,b["j"]+"/"+name+".jsonl"),name,"sidecar")
    h=handoff(f,b,ev,raw)
    need(ev[0]["data"].get("fixture") is True if b["fixture"] else
         "fixture" not in ev[0]["data"] and ev[0]["data"]["runtime"]=="8.0.0","boot","class")
    ids=b["a"]["actors"]
    loc=[(i,e) for i,e in enumerate(ev) if e["kind"]=="placement"]
    # Stage.Ready may wait up to eleven single steps before the two affirmative
    # placement checks, which bracket at least 180 setup steps.
    need(not loc if b["fixture"] else 2<=len(loc)<=13,"placement","count")
    if loc:
        need(loc[-1][1]["worlds"]-loc[-2][1]["worlds"]>=180,"placement","setup")
    for n,(i,e) in enumerate(loc):
        ps=e["data"]["positions"]
        need(e["game"]==b["job"]["episode"] and e["tick"]==0 and e["pid"]==b["a"]["pid"] and
             ev[i-1]["worlds"]<=e["worlds"]<=ev[i+1]["worlds"] and
             ev[i-1]["wall"]<=e["wall"]<=ev[i+1]["wall"] and
             [p["id"] for p in ps]==ids and
             ([p["hull"] for p in ps]==b["job"]["rooms"])==(n>=len(loc)-2) and
             all(p["dead"] is False and p["removed"] is False for p in ps) and
             i<next(j for j,x in enumerate(ev) if x["kind"]=="stage"),f"events:{i+1}","pre-stage")
    ref,=f.obj("reference.json")
    initial=raw[0]["data"]["initial"]
    need(len(initial)==len(ref["initial"])==3 and [x[3] for x in initial]==b["job"]["rooms"] and
         max(abs(x[k]-y[k]) for x,y in zip(initial,ref["initial"]) for k in (1,2))<=2,
         "starts","geometry")
    return ev,raw,h


def judge(ev,b,en):
    # Pre-stage placement reports are checked separately and retain raw line numbers.
    lines=[0]+[i for i,e in enumerate(ev,1) if e["kind"]!="placement"]
    a=b["a"]
    vs,deaths,uses,checks,strings=c.event_map([ev[i-1] for i in lines[1:]],b["job"],b["spec"],en,
                                             a["pid"],a["actors"],b["fixture"])
    vs["samples"]=[lines[j] for j in vs["samples"]]
    vs["line"]=lines[vs["line"]]
    for death in deaths:
        death["line"]=lines[death["line"]]
    uses=[(lines[i],x,y) for i,x,y in uses]
    end=ev[vs["line"]-1]
    need(end["tick"]==vs["ticks"]==ev[-1]["tick"] and 0<vs["ticks"]<=5400 and
         0<end["data"]["load"]<=180 and end["data"]["sim"]>0,"judge","clock")
    eq(vs,a["verdict"],"verdict","first-terminal")
    eq(deaths,a["deaths"],"deaths","end")
    states=c.judge_copy(ev,a["actors"],vs,deaths)
    eq(states,b["s"]["result"]["states"],"states","polls")
    eq(checks,b["s"]["result"]["singleLife"],"eligibility","coverage")
    return vs,deaths,uses,c.reward_copy(b["s"],vs["win"]),dict(eligibility=checks,lossStrings=strings,
          endLine=vs["line"],ticks=vs["ticks"],polls=len(vs["samples"]),pollDigest=states["polls"],
          deathLines=[d["line"] for d in deaths],win=vs["win"])


def join(ev,raw,b,model,uses,deaths,end):
    a,s=b["a"],b["s"]
    ids=a["actors"]
    dec,actions,restored,reused=c.runtime(raw,b["job"],ids,uses,end,model)
    need(len(dec)==len(a["requests"]) and a["nextCursor"]==START+len(dec),"requests","coverage")
    need(len({q["ticket"] for q in dec})==len(dec)==len({q["wire"] for q in dec}),"tickets","duplicate")
    dead={d["key"]["slot"]:d["key"]["tick"] for d in deaths}
    motion={e["tick"]:(i,{p["id"]:p for p in e["data"]["positions"]})
            for i,e in enumerate(ev,1) if e["kind"]=="life_motion"}
    for i,row in enumerate(raw,1):
        k,x=row["channel"],row["data"]
        if k in ("enter","before","callback","execution","seek_enter"):
            need(row["frame"]<=dead.get(c.SEATS.index(x["seat"]),5400),f"runtime:{i}","dead")
        if k=="senses":
            need(all(r[1] in ids[:2] and r[0]<=dead.get(ids.index(r[1]),5400)
                     for r in x.get("observations",[])),"senses","dead")
        if k=="positions":
            need(all(r[0]<=dead.get(0,5400) for r in x.get("positions",[])),"positions","dead")
    for n,(q,record) in enumerate(zip(dec,a["requests"])):
        loc=f"requests:{n}"
        act=q["action"]
        q["feedbackChain"]=False
        if act is not None:
            sent=act["issued"]
            valid=sent is not None and q["pg"] and act["outcome"]!="censored"
            success=None
            if sent is not None:
                # Original probe109 successor uses motion[first-1] and motion[t].
                actor=ids[c.SEATS.index(q["seat"])]
                before,start=motion[sent-1]
                p=start.get(actor)
                for t in range(sent+1,act["end"]+1):
                    after,pos=motion[t]
                    z=pos.get(actor)
                    if p and z and (math.hypot(z["x"]-p["x"],z["y"]-p["y"])>1 or
                                   (z.get("path") or 0)>0 and q["closure"]["openPath"]>0):
                        success=dict(before=before,after=after,tick=t)
                        if z["hull"]==q["target"]:
                            break
            q["feedbackChain"]=bool(valid and act["receivedAt"] and success)
            act.update(valid=valid,original=q["original"],reason=q["closure"]["reason"],successor=success,
                       full=q["feedbackChain"] and q["original"]!=q["target"])
        need(set(record)==set(q)|{"errors"},loc,"fields")
        fields(record,q,loc,"raw-join")
        need(set(record["errors"])=={"scores","probabilities"} and all(c.finite(y) and
             0<=y<=2e-12 for y in record["errors"].values()),loc,"errors")
    acts=[q["action"] for q in dec if q["action"]]
    multi={k:sum(q["seat"]==k and q["pg"] for q in dec) for k in c.SEATS}
    counts=dict(episodes=1,requests=len(dec),seats=dict(Counter(q["seat"] for q in dec)),
          pg=sum(multi.values()),multi=multi,singleton=sum(q["count"]==1 for q in dec),empty=len(dec)-len(acts),
          cached=len(reused),valid=sum(x["valid"] for x in acts),chains=sum(q["feedbackChain"] for q in dec),
          callbackRows=sum(len(q["callbacks"]) for q in dec),issued=sum(bool(q["callbacks"]) for q in dec),
          closed=len(acts),deliveries=sum(q["previous"] is not None for q in dec),
          successors=sum(bool(x["successor"]) for x in acts),beforeDeath=sum(q["pg"] and
          c.SEATS.index(q["seat"]) in dead for q in dec),zeroDifferent=sum(q["different"] for q in dec))
    for seat in c.SEATS:
        counts["seats"].setdefault(seat,0)
    first=next((q for q in dec if q["feedbackChain"]),next(iter(dec),None))
    firstkeys="seat seq counter input neural choice rank returnLine callbacks action nextInput feedbackChain".split()
    counts["first"]={k:first.get(k) for k in firstkeys} if first else None
    counts["maxError"]={k:max([q["errors"][k] for q in a["requests"]]+[0.]) for k in ("scores","probabilities")}
    eq(counts,s["stats"],"stats","layout")
    eq(acts,s["result"]["choices"]["rows"],"actions","ledger")
    # 113 does not emit a separate delivery event in the optimizer's stream.
    eq(s["decoded"],dict(episode=a["episode"],start=START,next=START+len(dec),draws=len(dec),empty=counts["empty"],
       forced=counts["singleton"],multi=counts["pg"],cache=len(restored),issued=counts["issued"],
       unissued=len(acts)-counts["issued"],delivered=0),"decoded","clock")
    counts.pop("first")
    counts["restored"]=len(restored)
    counts["candidates"]=sum(q["count"] for q in dec)
    counts["cachedBySeat"]={s:sum(x["seat"]==s for x in reused) for s in c.SEATS}
    return dec,counts


def audit(z,case=None):
    f=Evidence(z,NAME+("/"+case if case else ""))
    b,en=identity(f,case)
    ev,raw,h=sessions(f,b)
    model=f.obj("policy.json")
    vs,deaths,uses,reward,clocks=judge(ev,b,en)
    dec,counts=join(ev,raw,b,model,uses,deaths,vs["ticks"])
    summary=dict(episode=b["job"]["episode"],source=b["a"]["source"],record=b["s"]["record"],
                 receipt=digest(b["s"]),handoff=h,judge=clocks,stats=counts,teamReward=reward,
                 denominator=1,nextCursor=START+len(dec),authorizedByRecord=False)
    if case:
        need((case=="testflow" and counts["requests"]==4 and counts["pg"]==2 and
             counts["deliveries"]==1 and counts["empty"]==counts["singleton"]==1) or
             (case=="testzero" and counts["requests"]==0),"fixtures","coverage")
        return summary
    fields(counts,dict(requests=17,pg=17,valid=16,deliveries=15,closed=17,issued=17,chains=15,candidates=569,callbackRows=4124,
                       multi=dict(h0=8,h1=9),cached=263,restored=0),"observed","native-count")
    need(reward==1 and clocks["polls"]==133 and clocks["ticks"]==3960 and clocks["eligibility"]["checks"]==3961 and not deaths,
         "judge","reviewed-scope")
    terms=[]
    for q,(line,out,_) in zip(dec,uses):
        xs=[x["values"] for x in q["packet"]["rows"]]
        # Report errors from the raw neural payload, separately from the producer's stats.
        w=model["theta"]
        scores=[c.dot(model["base"],x)+c.dot(w[56:],
            [math.tanh(c.dot(w[j:j+6],x)+w[j+6]) for j in range(0,56,7)]) for x in xs]
        ps,_,_=c.choose(scores,out["draw"])
        errors={k:max(abs(a-b) for a,b in zip(out["evaluation"][k],vals))
                for k,vals in (("scores",scores),("probabilities",ps))}
        need(max(errors.values())<=2e-12 and line+1==q["neural"],str(line),"forward")
        need(q["pg"] and q["mask"]==[True]*len(xs),"gradient","domain")
        act=q["action"]
        terms.append(dict(counter=q["counter"],seat=q["seat"],frame=q["frame"],index=q["index"],
             binding=q["wire"],ticket=q["ticket"],probability=q["probability"],count=len(xs),
             matrix=digest(xs),mask=digest(q["mask"]),gradient=c.grad(model,xs,q["index"]),
             seq=q["seq"],input=q["input"],neural=q["neural"],choice=q["choice"],forwardError=errors,
             execution=act["execution"],firstCallback=act["firstCallback"],lastCallback=act["lastCallback"],
             callbacks=act["requests"],issued=act["issued"],close=act["close"],
             end=act["end"],receivedAt=act["receivedAt"],outcome=act["outcome"]))
    need([q["counter"] for q in terms]==list(range(212,229)) and
         [q["counter"] for q in terms if q["receivedAt"] is None]==[227,228] and
         [x["counter"] for x in terms if x["outcome"]=="censored"]==[228],
         "precommit","counter-or-receipts")
    counts["independentMaxError"]={k:max(q["forwardError"][k] for q in terms)
                                   for k in ("scores","probabilities")}
    gaps={}
    for s in c.SEATS:
        local=[t for t in terms if t["seat"]==s]
        last=local[-1]
        fields(last,dict(receivedAt=None),s,"final")
        lastEnd=max(q["end"] for q in local)
        gaps[s]=dict(counter=last["counter"],lastRequest=last["frame"],lastClose=lastEnd,
                     requestGap=vs["ticks"]-last["frame"],closeGap=vs["ticks"]-lastEnd,
                     received=sum(q["receivedAt"] is not None for q in local))
    g=[reward*math.fsum(x["gradient"][i] for x in terms) for i in range(64)]
    need(all(map(c.finite,g)) and any(g),"gradient","signal")
    cp=f.obj("state.json")
    v=[.5*x+y for x,y in zip(cp["velocity"],g)]
    delta=[.24*x for x in v]
    need(all(math.isfinite(x+d) and abs(x+d)<=4 for x,d in zip(model["theta"],delta)),
         "expected","range")
    expected=dict(velocity=v,delta=delta,theta=[x+y for x,y in zip(model["theta"],delta)],
                  cursor=229,step=11,policyParent=MODEL,previous=STATE,
                  seed=110,optimizer=OPT,base=model["base"])
    return dict(summary,terms=terms,gradient=g,expected=expected,grant=GRANT,archive=SOURCE,
                model=MODEL,state=STATE,plan=PLAN,gaps=gaps,transport=transport(z))
