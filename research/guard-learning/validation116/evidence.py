"""Single, externally pinned N8 development grant. This module never imports an optimizer."""
import hashlib
import io
import math
import types
import zipfile
from collections import Counter
from pathlib import Path

BASE = "c8ff08d1b3e9fe2e7dde5999d25bc1bb660293be"
LIB = Path.home() / "Library/Application Support/Deep-Diving-Armory/ResearchArchives"
KEY = "p115-27255-01"
NAME = "probe115-pass-20261214-JN9StBSI"
VNAME = "admission-115V-8DYjfWVe"
SOURCE = "01ff56c8ddd7d17f8afac54f7c311026efbbe1daf4da46971f79e6b8bef1fa75"
VZIP = "9bfb139b2c3f8013aa757d9341695ba7fc269d74e190f95366a4184620964515"
READER = "44f83942ebabc7abdbf5a7e55cb792f7d2788efc520df594a59ca4a2e67cdfca"
GRANT = "ca04fd36d05cac088a2b94549017195e3beb6b42bb36623425f51eb0ff51af59"
RECORD = "7e053ba0ca67d35cc86c8e90a4a0ef8b815b7336520083c139c833736ed2f677"
RECEIPT = "0bbd807f1d25351f5da2b71dbf162ff1c937c56e48ea3093b6bf09e7fcea09cb"
FREEZE = "4c551d65f6cac9884794df4244908b2babe987838eacf3e1f3c074d1a5a2e3f9"
STATE = "46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9"
MODEL = "845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6"
FILES = {"bindings.json":GRANT, "episode.json":RECORD, "receipt.json":RECEIPT, "freeze.json":FREEZE,
         "state.json":STATE, "policy.json":MODEL,
         "SHA256SUMS":"cf964735776534f2c5faf82b5fd4dbb41bc05f32041f68533582c1f41763a43e",
         "27255/policy.sb":"45ea94e7f342e9ea5ce2430d92a0c0dcdc859f3a597c01d6e4129b29f91883d6",
         "policy110/head.py":"27093c09960c3752c25ca4fb93da0c83e94ce1d75f3412544e48d4b85eb0b2ba",
         "policy113/whole.py":"cefa9565df3c0fbe54d689f0f4ed1de028fead83990db67a968dd1401c091391",
         "policy113/admission.py":"c858956efc80bc8c42655ef0a763f2e93df2e9831cc45526235cf5ea97fc4221",
         "probe113/life.py":"62d3d89b96fee0f07c9f567f1778a7a88071bb7036c8efaab5aaa8dd2796133f"}
FIX = {"testflow":"9a9c9ac6237ff66f23747cc4d635340f0098a1a3ba4cc35060c02693a8296166",
       "testzero":"fb8382f728c04a3af68ed8f71763f033b18c6fc3c4056aefea3bf16b995e7fef"}
OPT = dict(momentum=0.5, name="momentum-ascent/1", outputOnly=2, rate=0.24)


def frozen():
    body = (LIB/(VNAME+".zip")).read_bytes()
    if hashlib.sha256(body).hexdigest() != VZIP:
        raise ValueError("reader archive")
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        src = z.read(VNAME+"/code/validate.py")
    if hashlib.sha256(src).hexdigest() != READER:
        raise ValueError("reader bytes")
    m = types.ModuleType("frozen115V")
    exec(compile(src, READER, "exec"), m.__dict__)
    return m


v = frozen()
c = v.core
sha, enc, digest, load = c.sha, c.enc, c.digest, c.decode
need, eq, fields, Reject = c.test, c.equal, c.fields, c.Reject


class Evidence(v.Files):
    def read(self, name):
        b = super().read(name)
        if Path(name).suffix == ".sb":
            return b.replace(b"$HOME/Library/", str(Path.home()).encode()+b"/Library/")
        return b


def archive(root=None):
    """Verify portable bytes first. Only the evidence reader uses the in-memory SB view."""
    z = v.read_zip(LIB/(NAME+".zip"), SOURCE)
    flat = v.Files(z,NAME)
    flat.hashes(FILES)
    pairs = [s.split("  ",1) for s in flat.read("SHA256SUMS").decode().splitlines()]
    names = {n for _,n in pairs}
    need(len(names)==len(pairs)==463 and set(z.namelist())=={NAME+"/"+n for n in names|{"SHA256SUMS"}},
         "archive","membership")
    for h,n in pairs:
        b = flat.read(n)
        need(sha(b)==h,n,"portable")
        if root is not None:
            p=root/n
            need(p.is_file() and not p.is_symlink() and p.resolve()==p and p.read_bytes()==b,n,"extraction")
    if root is not None:
        need(root.name==NAME and (root/"SHA256SUMS").read_bytes()==flat.read("SHA256SUMS") and
             {str(p.relative_to(root)) for p in root.rglob("*") if not p.is_dir()}==names|{"SHA256SUMS"},
             "extraction","extra")
    f=Evidence(z,NAME)
    need(sha(f.read("27255/policy.sb"))=="79a2fe255530528b89fce73046fb9915287e544e6428be3edc45350cc9b02e07",
         "policy.sb","machine")
    return z


def parent(cp):
    fields(cp,dict(schema="six-checkpoint/1",step=8,cursor=160,seed=110,optimizer=OPT,policy=MODEL),
           "state","anchor")
    need(len(cp["velocity"])==64 and all(map(c.finite,cp["velocity"])) and
         digest(cp["model"])==MODEL and digest(cp)==STATE,"state","parent")
    eq(cp["model"],c.snapshot(),"state","110-final")
    # Chain through the 110 primary snapshots only. No synthetic ninth step.
    with v.read_zip(c.POLICY,c.ZIP110) as z:
        last=None
        for i in range(9):
            sb=z.read(f"primary/state-{i}.json")
            mb=z.read(f"primary/model-{i}.json")
            obj=load(sb,"parent")
            fields(obj,dict(step=i,seed=110,optimizer=OPT,previous=last,policy=sha(mb),cursor=i*20),
                   f"state-{i}","lineage")
            eq(enc(obj["model"])==mb,True,"model","bytes")
            if i:
                need(obj["model"]["parent"]==prior,"policy","lineage")
            last,prior=sha(sb),sha(mb)
        need(last==STATE and prior==MODEL,"parent","end")


def grant(b):
    """Pure predicates, never grants training authority."""
    a,r,s,g,job=[b[k] for k in ("a","r","s","grant","job")]
    need(not b["fixture"] and a["source"]=="native-development" and g is not None,"source","non-native")
    need(a["episode"]==r["episode"]==s["episode"]==job["episode"]==KEY,"episode","wrong-id")
    need(s["authorized"] is False and type(s["updates"]) is int and not s["updates"],"receipt","spent")
    need(digest([job])==s["plan"] and digest(b["spec"])==FREEZE==s["freeze"],"job","plan")
    need(g["state"]==a["checkpoint"]==STATE and g["policy"]==a["model"]==MODEL,"grant","model")
    need(g["start"]==a["initialCursor"]==160 and a["nextCursor"]==204,"grant","cursor")
    need(len(g["entries"])==1 and g["entries"][0]["folder"]=="." and
         g["entries"][0]["journal"]=="27255","bindings","scope")
    v.gate(b)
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
        need(digest(s)==FIX[case] and job["episode"]=="fixture-only-115","case","fixture")
        v.gate(b)
    else:
        grant(b)
    need(a["source"]==("fixture-only" if fixture else "native-development") and
         spec["fixture"] is fixture and spec["entry"]==en["Probe.dll"] and spec["base"]==src["base"] and
         src["adapter"]==sha(f.read("ChoiceBridge.cs"))==src["bridge"]["generated"] and
         src["dda"]==job["build"] and src["baseCommit"]=="24d1545a8e0203e3566de185bb03d55b00d77f17",
         "source","build")
    fields(spec,dict(model=MODEL,state=STATE,cursor=160,seed=27255),"freeze","snapshot")
    f.hashes(spec["files"])
    f.hashes({"state.json":STATE,"policy.json":MODEL,"reference.json":v.REFERENCE,
              "original.json":"3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754"})
    ref,=f.obj("reference.json")
    eq(job,dict(ref["job"],episode=a["episode"],build=src["dda"],lifeRule=c.RULE),"job","reference")
    need(job["sub"]==en[job["start"]["sub_path"]] and job["mode"]=="N" and
         job["tier"]==8 and job["seed"]==27255,"job","mode")
    fields(s,{k:sha(f.read(n+".json")) for k,n in (("freeze","freeze"),("source","source"),
           ("plan","jobs"),("finish","finish"))},"receipt","commitments")
    raw={n+".jsonl" for n in v.SIDE+["runtime","events","guard","boundary","handoff"]}|{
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
    v.ownership(f,j,fixture,a["pid"],job,spec,src,s)
    return b,en


def handoff(f,b,ev,raw):
    j=b["j"]+"/"
    w=f.obj(j+"watch.json")
    seq=v.rows(f,j+"handoff.jsonl")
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
    ev,raw=[v.rows(f,b["j"]+"/"+name+".jsonl") for name in ("events","runtime")]
    v.no_extra(ev,"events")
    v.no_extra(raw,"runtime")
    for name in v.SIDE:
        eq([r["data"] for r in raw if r["channel"]==name],v.rows(f,b["j"]+"/"+name+".jsonl"),name,"sidecar")
    h=handoff(f,b,ev,raw)
    need(ev[0]["data"].get("fixture") is True if b["fixture"] else
         "fixture" not in ev[0]["data"] and ev[0]["data"]["runtime"]=="8.0.0","boot","class")
    ids=b["a"]["actors"]
    loc=[(i,e) for i,e in enumerate(ev) if e["kind"]=="placement"]
    need(len(loc)==(0 if b["fixture"] else 2),"placement","count")
    for i,e in loc:
        ps=e["data"]["positions"]
        need(e["game"]==b["job"]["episode"] and e["tick"]==0 and e["pid"]==b["a"]["pid"] and
             ev[i-1]["worlds"]<=e["worlds"]<=ev[i+1]["worlds"] and
             ev[i-1]["wall"]<=e["wall"]<=ev[i+1]["wall"] and
             [p["id"] for p in ps]==ids and [p["hull"] for p in ps]==b["job"]["rooms"] and
             all(p["dead"] is False and p["removed"] is False for p in ps) and
             i<next(j for j,x in enumerate(ev) if x["kind"]=="stage"),f"events:{i+1}","pre-stage")
    ref,=f.obj("reference.json")
    initial=raw[0]["data"]["initial"]
    need(len(initial)==len(ref["initial"])==3 and [x[3] for x in initial]==b["job"]["rooms"] and
         max(abs(x[k]-y[k]) for x,y in zip(initial,ref["initial"]) for k in (1,2))<=2,
         "starts","geometry")
    return ev,raw,h


def judge(ev,b,en):
    # The two pre-stage placement reports have already been checked separately.
    lines=[0]+[i for i,e in enumerate(ev,1) if e["kind"]!="placement"]
    a=b["a"]
    vs,deaths,uses,checks,strings=v.event_map([ev[i-1] for i in lines[1:]],b["job"],b["spec"],en,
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
    states=v.judge_copy(ev,a["actors"],vs,deaths)
    eq(states,b["s"]["result"]["states"],"states","polls")
    eq(checks,b["s"]["result"]["singleLife"],"eligibility","coverage")
    return vs,deaths,uses,v.reward_copy(b["s"],vs["win"]),dict(eligibility=checks,lossStrings=strings,
          endLine=vs["line"],ticks=vs["ticks"],polls=len(vs["samples"]),pollDigest=states["polls"],
          deathLines=[d["line"] for d in deaths],win=vs["win"])


def join(ev,raw,b,model,uses,deaths,end):
    a,s=b["a"],b["s"]
    ids=a["actors"]
    dec,actions,restored,reused=v.runtime(raw,b["job"],ids,uses,end,model)
    need(len(dec)==len(a["requests"]) and a["nextCursor"]==160+len(dec),"requests","coverage")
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
    eq(s["decoded"],dict(episode=a["episode"],start=160,next=160+len(dec),draws=len(dec),empty=counts["empty"],
       forced=counts["singleton"],multi=counts["pg"],cache=len(restored),issued=counts["issued"],
       unissued=len(acts)-counts["issued"],delivered=0),"decoded","clock")
    counts.pop("first")
    counts["restored"]=len(restored)
    counts["candidates"]=sum(q["count"] for q in dec)
    return dec,counts


def audit(z,case=None):
    f=Evidence(z,NAME+("/"+case if case else ""))
    b,en=identity(f,case)
    ev,raw,h=sessions(f,b)
    model=c.snapshot()
    vs,deaths,uses,reward,clocks=judge(ev,b,en)
    dec,counts=join(ev,raw,b,model,uses,deaths,vs["ticks"])
    if case:
        need((case=="testflow" and counts["beforeDeath"]==3 and counts["requests"]==10 and
             counts["deliveries"]==7 and counts["empty"]==counts["singleton"]==1) or
             (case=="testzero" and counts["requests"]==0),"fixtures","coverage")
    else:
        fields(counts,dict(requests=44,pg=44,valid=43,deliveries=42,closed=44,issued=44),
               "observed","native-count")
        need(reward==-1 and clocks["polls"]==181 and clocks["ticks"]==5400,"judge","reviewed-scope")
    summary=dict(episode=b["job"]["episode"],source=b["a"]["source"],record=b["s"]["record"],
                 receipt=digest(b["s"]),handoff=h,judge=clocks,stats=counts,teamReward=reward,
                 denominator=1,nextCursor=160+len(dec),authorizedByRecord=False)
    if case:
        return summary
    terms=[]
    for q in dec:
        xs=[x["values"] for x in q["packet"]["rows"]]
        g=c.grad(model,xs,q["index"])
        act=q["action"]
        terms.append(dict(counter=q["counter"],seat=q["seat"],frame=q["frame"],index=q["index"],
             binding=q["wire"],ticket=q["ticket"],probability=q["probability"],count=len(xs),
             matrix=digest(xs),mask=digest(q["mask"]),gradient=g,input=q["input"],choice=q["choice"],
             issued=act["issued"],close=act["close"],receivedAt=act["receivedAt"],outcome=act["outcome"]))
    grad=[reward*math.fsum(x["gradient"][i] for x in terms) for i in range(64)]
    need(all(map(c.finite,grad)) and any(grad),"gradient","signal")
    return dict(summary,terms=terms,gradient=grad,grant=GRANT,archive=SOURCE,model=MODEL,state=STATE)

