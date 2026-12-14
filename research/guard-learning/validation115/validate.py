"""Read-only 115-V receiver. The evidence ZIP is always treated as data."""
import argparse
from collections import Counter
from hashlib import sha256
import io
import json
import math
from pathlib import Path, PurePosixPath
import re
import sys
import types
import zipfile

VERSION = "pretrain-evidence/115-V.1"
BASE = "24d1545a8e0203e3566de185bb03d55b00d77f17"
LIB = Path.home() / "Library/Application Support/Deep-Diving-Armory/ResearchArchives"
E = "probe114-stop-20261214-oggExltJ"
V = "whole-audit-114V-C7g4GB8Y"
ZE = "2ba88d3c034c16e5c275d28bf6f63486ccfcec4f2930a2f693b0df4f42f476b5"
ZV = "9e882b1984653a091208c6de5d05036cd36342f984a92b083f9c9acb5b78f6b9"
STOP = "42c68c66cb53d7fa16b02fd12293bc55b63f8ba367de2cc198928fe7e0934cbc"
V_RECEIPT = "575eed93ebdc18222bca674571c9be20ee7cb69e4db9d6d5a694d0652dd68fb2"
CORE = "41383991b6df7cf05d5183683d3e687ff9b3d10a77b2b4cd59e35d0b70bcb226"
FIXTURES = {"testflow":"bf3e0f3799716e6b37bac5f862aac225fbdee8dce0b06a0d56226de2a638f37c",
            "testzero":"38549ea24f0438ff1702f758c2a93ff374e1fc4574b0f4b2ac9b14b65e60410d"}
DENIED = {
    STOP, "f58595197b64b5eacd46cec0162cb5c6888af13c741380ecdebca50c0278b53e",
    "167344effa84c5da3d0ea018119993dd22d56ead6db948a94f2cbce0a500630d",
    "20568fecf44c990f34ad77732138ce4e3fbc801c63eb34ae6ca10b841f5b7793",
    "6c98b7ec2041403500176cab8558d5efcc7850f49af4056e31d0312049761976",
    "5d8c1ee11b42b0a24974ad9ed87b412cee51e61a41549277946e0cfdfca0fc16",
    "754f03c3527b485d4a5acca469c18cc60196327788bbf059c26a1921f5a2df23"}
FIXTURE_STREAMS = {
    "ba191389982e04a1c6494a87309a390e472adfa17bd46cbfe130f333530042ae",
    "60d5d016ae22c41b8f74d4159d7c1856a4206ec515bc06fd8b0e41e1561a8a43",
    "c0b54639617ea8f64a52d575c354c220d9c506cf7edda4738b5cd332823d7e07",
    "cae943a3fdf20c50a2ecf5b5a0033e4adc2f77e6d41a916f6434f7b44b83bf80"}
SIDE = "starts closure senses positions ranks route_inputs actions switches".split()
ORDER = "boot binding content ready load loaded stage life_start life_endpoint clear done".split()
GAME = "75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62"
REFERENCE = "631c93ce9f3c64d4be3df7d50c6542009c7c5b7bde6128a1a2cd7821afd2dbec"


def sha(b):
    return sha256(b).hexdigest()


def read_zip(file, pin):
    b = file.read_bytes()
    if sha(b) != pin:
        raise ValueError("archive pin")
    f = zipfile.ZipFile(io.BytesIO(b))
    if len(f.namelist()) != len(set(f.namelist())):
        raise ValueError("duplicate ZIP entries")
    return f


def load_core():
    # No code from the supplied candidate, including its verifier, is executed.
    with read_zip(LIB/(V+".zip"), ZV) as lib:
        b = lib.read(V+"/code/check.py")
    if sha(b) != CORE:
        raise ValueError("114-V code identity")
    m = types.ModuleType("trusted_114v")
    exec(compile(b, CORE, "exec"), m.__dict__)
    return m


core = load_core()
test, equal, fields, Reject = core.test, core.equal, core.fields, core.Reject
enc, digest, decode = core.enc, core.digest, core.decode


class Files:
    def __init__(self, z, prefix):
        test(re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?",prefix)
             and all(s not in (".","..") for s in prefix.split("/")), "prefix", "unsafe")
        self.z, self.root = z, prefix+"/"

    def read(self, name):
        p = PurePosixPath(name)
        test(not p.is_absolute() and str(p)==name and ".." not in p.parts and
             re.fullmatch(r"[A-Za-z0-9_./-]+", name), "member", "unsafe")
        test(self.root+name in self.z.NameToInfo, name, "missing")
        item = self.z.getinfo(self.root+name)
        test((item.external_attr >> 28) != 10 and not item.is_dir(),name,"link")
        return self.z.read(item)

    def has(self, name):
        return self.root+name in self.z.NameToInfo

    def obj(self, name):
        return decode(self.read(name),name)

    def hashes(self, mapping, sub=""):
        for name,h in mapping.items():
            test(sha(self.read(sub+name))==h,sub+name,"file-binding")


def rows(f, name):
    return [decode(b, f"{name}:{i}") for i,b in enumerate(f.read(name).splitlines(),1)]


def reject_old(game, pointers):
    test(type(game) is str and game and not game.startswith(("p111-","p112-","p114-"))
         and not DENIED.intersection(pointers), "provenance", "legacy-stop")


def negative(f):
    """STOP evidence is never passed through behavior, judgment or gradient code."""
    s=f.obj("receipt.json")
    test(sha(f.read("receipt.json"))==STOP and f.has("STOP") and not f.has("bindings.json")
         and "reward" not in s and s["status"]=="STOP" and not s["authorized"]
         and not s["trainingEligible"] and s["updates"]==0,"STOP","negative-scope")
    test(f.read("assembled.json")==f.read("episode.json") and sha(f.read("episode.json"))==s["record"]
         and not f.obj("assembled.json")["trainable"],"STOP","original")
    f.hashes(s["raw"],"27255/")
    test(sha(f.read("freeze.json"))==s["freeze"],"STOP","freeze")
    boot=decode(f.read("27255/events.jsonl").splitlines()[0],"boot")
    return dict(archive=ZE,receipt=STOP,status="STOP",bindings=False,hasReward=False,
                rawCount=len(s["raw"]),bootFixtureKey="fixture" in boot["data"],
                evidence={k:s["raw"][k] for k in ("events.jsonl","runtime.jsonl")},
                gradientComputed=False,authorized=False,updates=0)


def validate_quality(a,r,s,bindings,j,positive):
    # Checked identically for the terminal candidate and a marked in-memory shape test.
    fields(s,dict(authorized=False,updates=0),"receipt","authority")
    test(a["trainable"] is False,"assembled.trainable","original-quality")
    test(type(positive) is bool and r["trainable"] is positive and s["trainingEligible"] is positive
         and s["status"]==("PASS" if positive else "FIXTURE_ONLY"),"receipt","quality")
    equal(r,dict(a,trainable=positive),"episode","quality-only")
    fields(s,dict(episode=a["episode"],record=digest(r),assembled=digest(a),verdict=digest(a["verdict"])),
           "receipt","record-binding")
    if positive:
        one=dict(folder=".",journal=j,episode=a["episode"],receipt=digest(s),
                 **{k:s[k] for k in ("plan","source","freeze","record","verdict")})
        equal(bindings,dict(schema="native-grant/1",state=core.STATE,policy=core.MODEL,start=160,
                            entries=[one]),"bindings","binding")
    else:
        test(bindings is None,"bindings","fixture-grant")


def no_extra(obj,path):
    if type(obj) is dict:
        for k,v in obj.items():
            test(k.lower() not in ("reward","rewards","returns","teamreward","labels","payoff"),
                 path+"."+k,"duplicate-reward")
            no_extra(v,path+"."+k)
    elif type(obj) is list:
        for i,v in enumerate(obj):
            no_extra(v,f"{path}[{i}]")


def reward_copy(s,win):
    value=1 if win else -1
    test("reward" in s and type(s["reward"]) is int and s["reward"]==value,
         "receipt.reward","reward-copy")
    no_extra({k:v for k,v in s.items() if k!="reward"},"receipt")
    return value


def provenance(f, fixture, a, s, job, spec, journal):
    src=f.obj("source.json")
    engine=f.obj("engine.json")
    game=job["episode"]
    test(a["source"]==("fixture-only" if fixture else "native-development") and
         game.startswith("fixture-")==fixture and spec["fixture"] is fixture,
         "source","origin-class")
    fields(spec,dict(model=core.MODEL,state=core.STATE,cursor=160,seed=27255),"freeze","behavior")
    test(spec["entry"]==engine["Probe.dll"] and spec["base"]==src["base"] and
         src["adapter"]==sha(f.read("ChoiceBridge.cs"))==src["bridge"]["generated"] and
         src["dda"]==job["build"],"source","source-binding")
    test(sha(f.read("reference.json"))==REFERENCE and job["sub"]==engine[job["start"]["sub_path"]],
         "reference","layout")
    ref,=f.obj("reference.json")
    equal(job,dict(ref["job"],episode=game,build=src["dda"],lifeRule=core.RULE),"jobs","opening")
    test(job["mode"]=="N" and job["tier"]==8 and job["seed"]==27255 and
         re.fullmatch("[a-f0-9]{40}",src["baseCommit"]), "jobs","mode")
    test(set("source.json engine.json jobs.json reference.json policy.json state.json ChoiceBridge.cs".split())
         <= spec["files"].keys(),"freeze","incomplete")
    f.hashes(spec["files"])
    test(sha(f.read("policy.json"))==core.MODEL and sha(f.read("state.json"))==core.STATE,
         "behavior","snapshot")
    for name,h in {
        "initial.json":"46fc217cf5767035ccaa8b15d95645df32f81625eeba078ab434aa91bd66c85f",
        "original.json":"3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754",
        "policy113/admission.py":"c858956efc80bc8c42655ef0a763f2e93df2e9831cc45526235cf5ea97fc4221",
        "policy110/head.py":"27093c09960c3752c25ca4fb93da0c83e94ce1d75f3412544e48d4b85eb0b2ba",
        "probe113/life.py":"62d3d89b96fee0f07c9f567f1778a7a88071bb7036c8efaab5aaa8dd2796133f"}.items():
        test(sha(f.read(name))==h,name,"dependency")
    fields(s,{k:sha(f.read(n+".json")) for k,n in (("freeze","freeze"),("plan","jobs"),
            ("source","source"),("finish","finish"))},"receipt","outer-binding")
    needed={k+".jsonl" for k in SIDE+["runtime","events","guard","boundary"]}|{"policy.sb","watch.json","intent.json"}
    test({"events.jsonl","runtime.jsonl","boundary.jsonl"}<=s["raw"].keys(),"receipt","streams")
    test({k[len(f.root+journal+"/"):] for k in f.z.NameToInfo if k.startswith(f.root+journal+"/") and not k.endswith("/")}==set(s["raw"]),"receipt.raw","unbound-member")
    test(set(s["raw"])==needed,"receipt.raw","raw-set")
    f.hashes(s["raw"],journal+"/")
    equal(a["evidence"],{k:s["raw"][k] for k in ("events.jsonl","runtime.jsonl","boundary.jsonl")},
          "assembled.evidence","raw-binding")
    if not fixture:
        test(not FIXTURE_STREAMS.intersection(s["raw"].values()) and not f.has("script.json"),
             "journal","fixture-reuse")
        pre=f.obj("precheck.json")
        test("precheck.json" in spec["files"] and pre["verified"] is True and pre["negative"]
             and pre["groups"]<=40 and pre["children"]<=10 and pre["entry"]==spec["entry"],
             "precheck","missing")
        f.hashes(pre["source"])
        equal(pre["receipts"],[sha(f.read(k+"/receipt.json")) for k in FIXTURES],"precheck","receipts")
    return src,engine


def ownership(f,j,fixture,pid,job,spec,src,s):
    d=j+"/"
    intent,w,finish=f.obj(d+"intent.json"),f.obj(d+"watch.json"),f.obj("finish.json")
    exe=spec["exe"]
    fields(intent,dict(job=job,fixture=fixture,dev=False,policy=core.MODEL,entry=spec["entry"],
            freeze=s["freeze"],exe=exe,profile=spec["sandbox"],key=j,began=w["began"]),"intent","launch-binding")
    profile=f.read(d+"policy.sb").decode()
    test(sha(profile.encode())==spec["sandbox"] and all(k in profile for k in (
        "(deny network*)","(deny process-fork)","(deny process-exec)","(deny file-write*)","(deny file-read*",
        "/ResearchArchives",'/evidence"',f'(allow process-exec (literal "{exe}"))'))
        and "(allow network" not in profile and "(allow process-fork" not in profile,"profile","boundary")
    test(w.get("fixture",False) is fixture and w["trust"]==src["base"]["trust"] and
         w["pid"]==pid==w["waitPid"]==finish["pid"] and not w["fault"] and not w.get("storageFault")
         and w["exit"]==0 and w["gone"] and w["deleted"] and finish["deleted"]
         and w["after"]["code"]==finish["absent"]["code"]==1 and finish["baseline"]==src["base"]
         and w["started"]+w["elapsed"]<=w["reapedAt"]+1e-6 and w["reapedAt"]<=w["removedAt"]
         <=finish["end"]<=w["began"]+600 and s["total"]==finish["end"]-w["began"]
         and 0<w["staged"]<180 and w["elapsed"]<=w["limit"]<=900 and w["maxRSSBytes"]>0,
         "watch","ownership")
    ready=w["ready"]
    test(int(ready[0])==pid and w["started"]<=float(ready[1])<w["cold"] and
         w["started"]+w["staged"]<w["cold"]<=w["started"]+180 and w["hard"]<w["began"]+600 and
         abs(float(ready[2])-w["cold"])<1e-6 and abs(float(ready[3])-w["hard"])<1e-6,
         "watch","time")
    prev=w["started"]
    seen=False
    boundary=[dict(kind="spawn",data=dict(pid=pid,exe=exe,started=prev))]
    for n,x in enumerate(w["samples"]):
        test(x["pid"]==pid and x["parent"]==w["owner"] and x["birth"]==w["birth"]>0 and
             prev<x["at"]<=w["reapedAt"] and not x["ip"] and not x["children"],f"watch:{n}","sample")
        if x["kind"]=="reaped":
            test(n+1==len(w["samples"]) and x["code"]==2 and x["state"]==5,"watch","reap")
        else:
            test(x["kind"]=="live" and x["code"]==0 and x["state"] in (2,3)
                 and x["exe"] in (exe,"/usr/bin/sandbox-exec") and x["fds"]>0,"watch","live")
            seen |= x["exe"]==exe
        prev=x["at"]
        boundary.append(dict(kind="sample",data={k:v for k,v in x.items() if k!="kind"}))
    test(seen,"watch","absent")
    boundary.extend([dict(kind="wait",data=dict(pid=pid,elapsed=w["elapsed"],exit=0)),
                     dict(kind="gone",data=dict(pid=pid,gone=True))])
    equal(rows(f,d+"boundary.jsonl"),boundary,"boundary","watch-order")
    equal(rows(f,d+"guard.jsonl"),[dict(kind="ready",data=ready),dict(kind="staged",data=w["staged"]),
        dict(kind="tail",data=dict(pid=pid,wait=pid,gone=True,fault=""))],"guard","cleanup")


def event_map(ev,job,spec,engine,pid,ids,fixture):
    """Validate added rows in place. Map the 114-V reader's projected lines back to raw indices."""
    kinds=[e["kind"] for e in ev]
    equal([k for k in kinds if k in ORDER], ORDER, "events","phase")
    def one(k):
        return ev[kinds.index(k)]["data"]
    stage=kinds.index("stage")
    load=kinds.index("load")
    boot=one("boot")
    test(boot.get("fixture",False) is fixture and
         (fixture or "fixture-only" not in boot["exe"]),"boot","origin-class")
    exe=spec["exe"]
    fields(boot,dict(entry=spec["entry"],exe=exe,version="1.15.38.1",sha=GAME,
                     engine=str(PurePosixPath(exe).with_name("DedicatedServer.dll"))),"boot","image")
    test(engine["DedicatedServer.dll"]==GAME and not any(one("ready")[k] for k in
         ("clients","errors","peer","steam","started")),"ready","engine")
    content=one("content")
    test(not content["errors"] and job["build"] in [x["sha"] for x in content["mods"]] and
         all(engine[str(PurePosixPath(x["path"]).relative_to(PurePosixPath(exe).parent))]==x["sha"]
             for x in content["mods"]) and any(e["kind"]=="hook" and
             e["data"]["method"]=="DDA.EnemyAI.GuardSystem.Update" for e in ev),"content","plugins")
    equal(content["packages"],["Vanilla","LuaCsForBarotrauma","Deep-Diving-Armory","GunsmithFramework",
          "Press-R-to-Reload","Vanilla_Components_Expanded"],"content","packages")
    fields(one("load"),dict(seed=job["opening"]),"load","opening")
    world=one("loaded")
    test(world["level"]==job["opening"] and world["sub"]==job["fixture"]["layout"] and
         world["round"]==world["difficulty"]==0 and min(world[k] for k in ("bodies","entities","ways"))>0,
         "loaded","world")
    profile=one("stage")["profile"]
    equal([int(x["id"]) for x in profile],ids,"stage","actor")
    equal([{k:v for k,v in x.items() if k!="id"} for x in profile],job["profile"],"stage","profile")
    test(not any(one("clear")[k] for k in
         "entities items characters subs level bodies coroutines events seats errors started peer clients".split()),
         "clear","residue")
    test(kinds[stage+1:stage+3]==["eligibility","life_start"] and ev[stage]["worlds"]>=180,
         "stage","eligibility-start")
    fields(one("done"),dict(policy=core.MODEL,dev=False),"done","behavior")
    mode=one("life_start")["mode"]
    checks=0
    line_map=[0]
    projection=[]
    strings=0
    for i,e in enumerate(ev):
        path=f"events:{i+1}"
        k,t,d=e["kind"],e["tick"],e["data"]
        fields(e,dict(pid=pid,game="" if i<load else job["episode"]),path,"event-owner")
        test(type(t) is int and type(e["worlds"]) is int and core.finite(e["wall"]) and
             (i==0 or all(e[n]>=ev[i-1][n] for n in ("tick","wall","worlds"))),path,"clock")
        if k=="eligibility":
            test(set(d)==set("declared sandbox clients manager bots member mode".split()) and
                 d["sandbox"] is True and d["declared"] is True and type(d["member"]) is bool and
                 type(d["manager"]) is bool and type(d["bots"]) is str and type(d["clients"]) is int
                 and d["clients"]==0 and d["mode"]==mode and t==checks and
                 e["worlds"]==ev[stage]["worlds"]+t and
                 ((not d["manager"] and mode=="no-manager") or
                  (d["manager"] and d["bots"]=="Normal" and not d["member"] and mode=="outside-crew"))
                 and (kinds[i+1] in ("life_removed","life_motion") if t else i==stage+1),
                 path,"eligibility")
            checks+=1
            continue
        if k=="life_sample":
            cells=[]
            for l,cell in enumerate(d["positions"]):
                loss=cell["loss"]
                if type(loss) is str:
                    match=[v[20:] for v in d["raw"][l].split() if v.startswith("entrantVitalityLoss=")]
                    test(re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?",loss) and match==[loss],path,"loss-string")
                    loss=float(loss)
                    strings+=1
                cells.append(dict(cell,loss=loss))
            e=dict(e,data=dict(d,positions=cells))
        line_map.append(i+1)
        projection.append(e)
    test(checks==ev[-1]["tick"]+1 and ev[0]["worlds"]==ev[1]["worlds"]==0,"events","eligibility-coverage")
    try:
        verdict,deaths,consumed,gone=core.life(projection,job["episode"],pid,ids)
    except Reject as err:
        def original(match):
            n=int(match[1])
            return "events:"+str(line_map[n] if n<len(line_map) else n)
        raise Reject(re.sub(r"events:([0-9]+)",original,err.where),err.reason) from None
    verdict["samples"]=[line_map[l] for l in verdict["samples"]]
    verdict["line"]=line_map[verdict["line"]]
    for death in deaths:
        death["line"]=line_map[death["line"]]
    for i,o,c in consumed:
        test(line_map[i+2]==line_map[i]+2,"events","split-ticket")
    consumed=[(line_map[i],o,c) for i,o,c in consumed]
    return verdict,deaths,consumed,dict(checks=checks,mode=mode),strings


def judge_copy(ev, ids, verdict, deaths):
    """Derive 114-E poll checksum with explicit death references, using original line numbers."""
    stage=next(e for e in ev if e["kind"]=="stage")
    polls=[]
    removed=[]
    total=0
    for line,e in enumerate(ev,1):
        d=e["data"]
        if e["kind"]=="life_removed":
            removed.append(dict(line=line,tick=e["tick"],key=d["key"],delay=e["tick"]-d["key"]["tick"]))
        if e["kind"]!="life_sample":
            continue
        states={}
        for pos in d["positions"]:
            st=pos["state"]
            test(all(0<=st[k]<=65535 for k in ("hull","lastattacker")),"sample","range")
            states[str(st["id"])]={k:st[k] for k in ("dead","down","lastattacker","hull")}
            total+=1
        for x in deaths:
            if x["line"]>=line:
                continue
            state=x["state"]
            value=dict(dead=True,deathLine=x["line"])
            if state["id"]==ids[2]:
                value.update(down=state["down"],lastattacker=state["lastattacker"])
            states[str(state["id"])]=value
        polls.append(dict(episode=e["game"],pid=e["pid"],ticks=e["tick"],
                          seconds=d["round"]-stage["data"]["round"],states=states))
    return dict(ticks=verdict["ticks"],win=verdict["win"],quality="complete",terminal=True,
                samples=len(polls),complete=len(polls),setup=stage["worlds"],frames=verdict["ticks"]+1,
                rawRows=total,referenceRows=3*len(polls)-total,missing=0,gaps=[],deaths=deaths,
                removed=removed,polls=digest(polls),seconds=polls[-1]["seconds"])


def align(raw, ev, job, model, a, s, v, deaths, consumed):
    ids=a["actors"]
    test([x[3] for x in raw[0]["data"]["initial"]]==job["rooms"]==
         [p["state"]["hull"] for p in ev[v["samples"][0]-1]["data"]["positions"]],"opening","rooms")
    dec,actions,cache,reused=runtime(raw,job,ids,consumed,v["ticks"],model)
    test(len(a["requests"])==len(dec),"episode.requests","request-coverage")
    equal(a["nextCursor"],160+len(dec),"episode","cursor")
    motion={e["tick"]:(i,{p["id"]:p for p in e["data"]["positions"]})
            for i,e in enumerate(ev,1) if e["kind"]=="life_motion"}
    dead={x["key"]["slot"]:x["key"]["tick"] for x in deaths}
    for i,x in enumerate(raw,1):
        if x["channel"] in ("enter","before","callback","execution","seek_enter"):
            test(x["frame"]<=dead.get(core.SEATS.index(x["data"]["seat"]),5400),f"runtime:{i}","dead-seat")
        if x["channel"]=="senses":
            for t,who,*_ in x["data"].get("observations",[]):
                test(who in ids[:2] and t<=dead.get(ids.index(who),5400),f"runtime:{i}","dead-sense")
        if x["channel"]=="positions":
            test(all(x[0]<=dead.get(0,5400) for x in x["data"].get("positions",[])),f"runtime:{i}","dead-position")
    for n,(q,record) in enumerate(zip(dec,a["requests"])):
        loc=f"assembled.requests[{n}]"
        act=q["action"]
        q["feedbackChain"]=False
        if act is not None:
            sent=act["issued"]
            valid=sent is not None and q["pg"] and act["outcome"]!="censored"
            successor=None
            if sent is not None:
                actor=ids[core.SEATS.index(q["seat"])]
                before,start=motion[sent]
                p=start.get(actor)
                for t in range(sent+1,act["end"]+1):
                    after,pos=motion[t]
                    z=pos.get(actor)
                    if p and z and (math.hypot(z["x"]-p["x"],z["y"]-p["y"])>1 or
                                   (z.get("path") or 0)>0 and q["closure"]["openPath"]>0):
                        successor=dict(before=before,after=after,tick=t)
                        if z["hull"]==q["target"]:
                            break
            q["feedbackChain"]=bool(valid and act["receivedAt"] and successor)
            act.update(valid=valid,original=q["original"],reason=q["closure"]["reason"],successor=successor,
                       full=q["feedbackChain"] and q["original"]!=q["target"])
        test(set(record)==set(q)|{"errors"},loc,"request-fields")
        fields(record,q,loc,"request-binding")
        errors=record["errors"]
        test(set(errors)=={"scores","probabilities"} and all(core.finite(x) and 0<=x<=2e-12
             for x in errors.values()),loc,"old-error")
    issued=sum(bool(q["callbacks"]) for q in dec)
    multi={seat:sum(q["seat"]==seat and q["pg"] for q in dec) for seat in core.SEATS}
    acts=[q["action"] for q in dec if q["action"] is not None]
    counts=dict(episodes=1,requests=len(dec),seats={k:sum(q["seat"]==k for q in dec) for k in core.SEATS},
        pg=sum(multi.values()),multi=multi,singleton=sum(q["count"]==1 for q in dec),empty=len(dec)-len(acts),
        cached=len(reused),valid=sum(x["valid"] for x in acts),chains=sum(q["feedbackChain"] for q in dec),
        callbackRows=sum(len(q["callbacks"]) for q in dec),issued=issued,closed=len(acts),
        deliveries=sum(q["previous"] is not None for q in dec),successors=sum(bool(x["successor"]) for x in acts),
        beforeDeath=sum(q["pg"] and core.SEATS.index(q["seat"]) in dead for q in dec),
        zeroDifferent=sum(q["different"] for q in dec))
    first=next((q for q in dec if q["feedbackChain"]),next(iter(dec),None))
    counts["first"]={k:first.get(k) for k in ("seat","seq","counter","input","neural","choice","rank",
                       "returnLine","callbacks","action","nextInput","feedbackChain")} if first else None
    counts["maxError"]={key:max([q["errors"][key] for q in a["requests"]]+[0.])
                        for key in ("scores","probabilities")}
    fields(s["stats"],counts,"receipt.stats","counts")
    equal(s["result"]["choices"]["rows"],acts,"receipt.result.choices","action-copy")
    # Frozen 113 does not emit a delivery event in the gradient stream.
    equal(s["decoded"],dict(episode=a["episode"],start=160,next=160+len(dec),draws=len(dec),empty=counts["empty"],
        forced=counts["singleton"],multi=counts["pg"],cache=len(cache),issued=issued,unissued=len(acts)-issued,
        delivered=0),"receipt.decoded","decoded")
    return dec,actions,dict(restored=cache,reused=reused),counts


def derive(dec,actions,cache,counts,v,deaths,reward,model):
    terms=[]
    for q in dec:
        rows6=[x["values"] for x in q["packet"]["rows"]]
        act=q["action"]
        slot=core.SEATS.index(q["seat"])
        end=next((x for x in deaths if x["key"]["slot"]==slot),None)
        terms.append(dict(counter=q["counter"],seat=q["seat"],frame=q["frame"],ticket=q["ticket"],
            input=q["input"],choice=q["choice"],index=q["index"],probability=q["probability"],mask=q["mask"],
            distinct=len({tuple(row) for row in rows6}),preDeath=bool(end and q["choice"]<end["line"]),
            issued=act and act["issued"],close=act and act["close"],received=act and act["receivedAt"],
            gradient=core.grad(model,rows6,q["index"])))
    vec=[reward*math.fsum(q["gradient"][k] for q in terms) for k in range(64)]
    return dict(terms=terms,actions=actions,cache=cache,summary=counts,nextCursor=160+len(dec),
                denominator=1,teamReward=reward,first=v["ticks"],deathLines=[d["line"] for d in deaths],
                gradient=vec,signal=any(vec),nonzeroTerms=sum(any(q["gradient"]) for q in terms))


def runtime(raw,job,ids,consumed,until,model):
    # Outer calls include cached returns. Only a rank consumes a new global sample.
    seq=dict.fromkeys(core.SEATS,0)
    outer=seq.copy()
    ranks=seq.copy()
    last=dict.fromkeys(core.SEATS,None)
    actions={}
    pending={s:[] for s in seq}
    restored=[]
    reused=[]
    picked=[]
    ptr=0
    t=0

    def take(*tags,new=False):
        nonlocal ptr,t
        loc=f"runtime:{ptr+1}"
        test(ptr<len(raw),loc,"short")
        x=raw[ptr]
        ptr+=1
        fields(x,dict(episode=job["episode"],ordinal=ptr),loc,"journal-owner")
        test(set(x)=={"episode","ordinal","frame","channel","data"} and x["channel"] in tags
             and type(x["frame"]) is int and t<=x["frame"]<=until and (new or x["frame"]==t),loc,"order")
        t=x["frame"]
        return x["channel"],x["data"]

    def peek(tag):
        return ptr<len(raw) and raw[ptr]["channel"]==tag

    def start(s,room,g,legal,prev):
        seq[s]+=1
        n=seq[s]
        _,x=take("execution")
        test(type(room) is int and room>0 and g>0 and g!=room,f"runtime:{ptr}","origin")
        equal(x,dict(seat=s,seq=n,origin=room,goal=g,legal=legal),f"runtime:{ptr}","execution")
        actions[s,n]=dict(seat=s,seq=n,target=g,origin=room,execution=ptr,frame=t,legal=legal,
                           previousSeq=prev,callbacks=[],returned=[],receivedAt=None,receivedFrame=None)
        pending[s].append(n)
        return n

    def close(x,owner=None):
        s=x["actor"]
        loc=f"runtime:{ptr}"
        test(s in pending and owner in (None,s) and pending[s],loc,"orphan-close")
        n=pending[s].pop(0)
        a=actions[s,n]
        cb=a["callbacks"]
        first=raw[cb[0]-1]["frame"] if cb else None
        fields(x,dict(episode=job["episode"],seq=n,origin=a["origin"],target=a["target"],start=a["frame"],
                      end=t,legal=a["legal"],previousSeq=a["previousSeq"],requests=len(cb),issued=first),loc,"closure")
        test(x["outcome"] in ("interrupted","completed","failed","censored") and
             type(x["reason"]) is str,loc,"outcome")
        a.update(close=ptr,issued=first,end=t,requests=len(cb),outcome=x["outcome"],reason=x["reason"])

    _,startrow=take("starts")
    fields(startrow,dict(episode=job["episode"],ids=ids[:2]),"runtime:1","start")
    while True:
        tag,x=take("enter","seek_enter","actions","switches","closure",new=True)
        loc=f"runtime:{ptr}"
        if tag=="closure":
            fields(x,dict(episode=job["episode"],counts=seq,sampled=until,end=until,lost=False,fallbacks=0),loc,"coverage")
            test(t==until and not any(pending.values()),loc,"pending")
            break
        if tag=="switches":
            s=x["actor"]
            test(s in pending and pending[s] and x["episode"]==job["episode"] and
                 x["seq"]==seq[s] and x["frame"]==t,loc,"switch")
            continue
        if tag=="actions":
            close(x)
            continue
        s=x["seat"]
        test(s in seq and type(x["origin"]) is int and x["origin"]>0,loc,"seat-origin")
        if tag=="seek_enter":
            test(last[s] and x["goal"]==last[s][0] and x["active"]==(seq[s] if pending[s] else 0),
                 loc,"seek")
            if not pending[s]:
                goal,source,binding=last[s]
                test(not any(c["binding"]==binding for c in restored),loc,"duplicate-cache")
                n=start(s,x["origin"],goal,None,None)
                restored.append(dict(seat=s,frame=t,sourceSeq=source,executionSeq=n,binding=binding))
            a=actions[s,seq[s]]
            test(not a["callbacks"] or raw[a["callbacks"][-1]-1]["frame"]<t,loc,"retry")
            for c in ("callback","callback_return","seek_return"):
                _,d=take(c)
                equal(d,dict(seat=s,seq=seq[s],goal=a["target"]),f"runtime:{ptr}","callback")
                if c=="callback":
                    a["callbacks"].append(ptr)
                elif c=="callback_return":
                    a["returned"].append(ptr)
            continue
        outer[s]+=1
        fields(x,dict(call=outer[s]),loc,"outer-call")
        if peek("return"):
            _,d=take("return")
            test(last[s] is not None,loc,"cache-target")
            equal(d,dict(call=outer[s],seat=s,target=last[s][0]),loc,"cached-return")
            reused.append(dict(frame=t,seat=s,binding=last[s][2],outer=outer[s]))
            continue
        if peek("actions"):
            close(take("actions")[1],s)
        _,before=take("before")
        prev=None
        if seq[s] and not pending[s]:
            older=actions[s,seq[s]]
            prev=raw[older["close"]-1]["data"]
            test(prev["end"]<=t and prev["outcome"]!="censored" and older["receivedAt"] is None,loc,"delivery")
            older.update(receivedAt=ptr,receivedFrame=t)
        equal(before,dict(seat=s,previous=prev),f"runtime:{ptr}","previous")
        _,obs=take("route_inputs")
        inp=ptr
        ranks[s]+=1
        call,n=ranks[s],seq[s]+1
        h=sha(obs["wire"].encode())
        test(h==obs["binding"],loc,"wire")
        wire=decode(obs["wire"],loc)
        legal=wire["context"]["legal"]
        test(type(legal) is list and all(type(k) is int and k>0 and k!=x["origin"] for k in legal)
             and len(set(legal))==len(legal),loc,"legal")
        ctx=dict(game=job["episode"],opening=job["opening"],geometry=job["geometry"],seat=s,call=call,
                 frame=t,seq=n,origin=x["origin"],legal=legal)
        rows6=[v["values"] for v in wire["packet"]["rows"]]
        test(len(rows6)==len(legal),loc,"rows")
        packet=dict(version="route-descriptor/1",rows=[dict(id=k,values=v) for k,v in zip(legal,rows6)])
        equal(wire,dict(context=ctx,packet=packet),loc,"ordered-six")
        idx=len(picked)
        test(idx<len(consumed),loc,"request-count")
        line,out,ch=consumed[idx]
        place=f"events:{line+1}/runtime:{ptr}"
        tk=dict(game=job["episode"],seat=s,seq=n,frame=t,call=call,binding=h)
        equal(out["ticket"],tk,place,"join")
        test(set(out)==set("ticket policy maskHash counter draw legacy index target probability evaluation".split())
             and set(out["evaluation"])==set("scores probabilities greedy index probability".split()),place,"fields")
        pick,best,legacy,zero=core.behavior(model,rows6,160+idx,out,place)
        goal=legal[pick] if legal else 0
        fields(out,dict(target=goal),place,"goal")
        _,rank=take("ranks")
        scores=rank["scores"]
        test(len(scores)==len(legal) and all(map(core.finite,scores)),loc,"scores")
        ni=scores.index(max(scores)) if scores else -1
        original=legal[ni] if legal else 0
        prevseq=prev["seq"] if prev else None
        fields(rank,dict(episode=job["episode"],seat=s,frame=t,id=ids[core.SEATS.index(s)],seq=n,
                         room=x["origin"],legal=legal,original=original,previousSeq=prevseq),loc,"ranks")
        fields(rank["pick"],dict(actual=goal,status="external"),loc,"rank-choice")
        equal(ch,dict(n=idx+1,count=len(legal),nIndex=ni,index=pick,original=original,policy=core.MODEL,
                      target=goal,ticket=tk),place,"consumption")
        last[s]=(goal,n,h) if legal else None
        if legal:
            start(s,x["origin"],goal,legal,prevseq)
            if len(pending[s])>1:
                close(take("actions")[1],s)
        _,ret=take("return")
        equal(ret,dict(seat=s,call=outer[s],target=goal or None),loc,"return")
        picked.append(dict(seat=s,seq=n,call=call,frame=t,context=ctx,packet=packet,previous=prev,wire=h,
            ticket=digest(tk),ticketData=tk,choice=line+2,neural=line+1,input=inp,rank=inp+1,before=inp-1,
            returnLine=ptr,counter=idx+160,draw=out["draw"],probability=out["probability"],index=pick,
            consumed=pick,target=goal,legacy=legacy,greedy=best,original=original,zeroIndex=zero,
            zeroTarget=legal[zero] if legal else 0,different=pick!=zero,count=len(legal),mask=[True]*len(legal),
            pg=len(legal)>1,closure=None,action=None,callbacks=[]))
    for tag in ("senses","positions"):
        fields(take(tag)[1],dict(episode=job["episode"]),tag,"scope")
    test(len(picked)==len(consumed) and ptr==len(raw),"runtime","coverage")
    for q in picked:
        if q["count"]:
            a=actions[q["seat"],q["seq"]]
            cb=q["callbacks"]=a["callbacks"]
            q["closure"]=raw[a["close"]-1]["data"]
            act={k:a[k] for k in ("seat","seq","frame","target","execution","close","requests","issued",
                                  "end","outcome","receivedAt","receivedFrame")}
            act.update(firstCallback=cb[0] if cb else None,lastCallback=cb[-1] if cb else None,
                       index=q["index"],count=q["count"],input=q["input"],rank=q["rank"],choice=q["choice"])
            q["action"]=act
            if a["receivedAt"]:
                q["nextInput"]=a["receivedAt"]+1
    return picked,list(actions.values()),restored,reused


def evidence(f,fixture_name=None):
    fixture=fixture_name is not None
    journal="fixture" if fixture else "27255"
    s=f.obj("receipt.json")
    test(not any(f.has(k) for k in ("STOP","stop-pins.json",journal+"/errors.jsonl")),
         "archive","stop-marker")
    test(f.has("bindings.json") is (not fixture),"bindings","presence")
    if fixture:
        test(digest(s)==FIXTURES[fixture_name],"fixture","frozen-receipt")
    a,r=f.obj("assembled.json"),f.obj("episode.json")
    spec=f.obj("freeze.json")
    job,=f.obj("jobs.json")
    for k,obj in (("assembled",a),("episode",r),("receipt",s)):
        test(enc(obj)==f.read(k+".json"),k,"canonical-bytes")
    grant=None if fixture else f.obj("bindings.json")
    if not fixture:
        test(f.read("bindings.json")==enc(grant),"bindings","canonical-bytes")
    return dict(a=a,r=r,s=s,grant=grant,spec=spec,job=job,j=journal,fixture=fixture)


def gate(bundle):
    a,r,s,j=bundle["a"],bundle["r"],bundle["s"],bundle["j"]
    reject_old(a["episode"],[digest(a),digest(r),digest(s),s["freeze"],*s["raw"].values()])
    validate_quality(a,r,s,bundle["grant"],j,not bundle["fixture"])
    test(set(s)==set("assembled authorized decoded episode finish freeze plan raw record result reward source stats status total trainingEligible updates verdict".split()),
         "receipt","receipt-fields")
    no_extra(a,"assembled")
    test(set(a)==set("schema episode pid actors seed columns model checkpoint initialCursor nextCursor requests source trainable evidence verdict deaths".split()),
         "assembled","record-fields")
    job=bundle["job"]
    fields(a,dict(episode=job["episode"],schema="ordered-six-episode/2",model=core.MODEL,
                  checkpoint=core.STATE,columns=core.COLS,seed=110,initialCursor=160),"assembled","anchor")
    ids=a["actors"]
    test(len(ids)==3 and len(set(ids))==3 and all(type(i) is int and i>0 for i in ids)
         and type(a["pid"]) is int and a["pid"]>0,"assembled","actors")
    fields(s["result"],dict(pid=a["pid"],ids=ids,seed=job["seed"]),"result","identity")


def inspect(f,fixture_name=None):
    bundle=evidence(f,fixture_name)
    gate(bundle)
    a,s,job,spec,fixture,j=[bundle[k] for k in ("a","s","job","spec","fixture","j")]
    src,engine=provenance(f,fixture,a,s,job,spec,j)
    ownership(f,j,fixture,a["pid"],job,spec,src,s)
    model=core.snapshot()
    ev,raw=[rows(f,j+"/"+k+".jsonl") for k in ("events","runtime")]
    no_extra(ev,"events")
    no_extra(raw,"runtime")
    for tag in SIDE:
        equal([x["data"] for x in raw if x["channel"]==tag],rows(f,j+"/"+tag+".jsonl"),tag,"sidecar")
    v,deaths,consumed,checks,nstrings=event_map(ev,job,spec,engine,a["pid"],a["actors"],fixture)
    test(0<v["ticks"]<=5400 and 0<ev[v["line"]-1]["data"]["load"]<=180 and
         ev[v["line"]-1]["data"]["sim"]>0,"endpoint","budget")
    ref=f.obj("reference.json")[0]["initial"]
    actual=raw[0]["data"]["initial"]
    test(len(actual)==len(ref)==3 and max(abs(x[i]-y[i]) for x,y in zip(actual,ref) for i in (1,2))<=2,
         "opening","coordinates")
    equal(v,a["verdict"],"assembled.verdict","first-terminal")
    equal(deaths,a["deaths"],"assembled.deaths","deaths")
    states=judge_copy(ev,a["actors"],v,deaths)
    equal(states,s["result"]["states"],"receipt.result.states","state-copy")
    equal(s["result"]["singleLife"],checks,"receipt.singleLife","eligibility-copy")
    reward=reward_copy(s,v["win"])
    dec,actions,cache,counts=align(raw,ev,job,model,a,s,v,deaths,consumed)
    result=derive(dec,actions,cache,counts,v,deaths,reward,model)
    result.update(version=VERSION,kind=s["status"],source=a["source"],quality=s["trainingEligible"],
                  authorized=False,release=False,updates=0,episode=a["episode"],original=s["assembled"],
                  record=s["record"],receipt=digest(s),binding=digest(bundle["grant"]) if not fixture else None,
                  freeze=s["freeze"],sourceHash=s["source"],plan=s["plan"],model=core.MODEL,checkpoint=core.STATE,
                  bootFixturePresent="fixture" in ev[0]["data"],eligibility=checks,lossStrings=nstrings,
                  originalJournal=a["evidence"],decoderDeliveries=s["decoded"]["delivered"])
    return result


def run(path,pin,root,case):
    with read_zip(path,pin) as z:
        if case in FIXTURES or case=="stop":
            test(pin==ZE and root==E,"archive","frozen-source")
            if case=="stop":
                return negative(Files(z,E))
            return inspect(Files(z,E+"/"+case),case)
        test(case=="candidate" and pin!=ZE,"archive","legacy-stop")
        return inspect(Files(z,root))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--archive",type=Path,required=True)
    parser.add_argument("--sha256",required=True)
    parser.add_argument("--root",required=True,help="explicit inner folder, not the installation")
    parser.add_argument("--case",choices=("candidate","testflow","testzero","stop"),required=True)
    a=parser.parse_args()
    try:
        answer=run(a.archive,a.sha256,a.root,a.case)
    except Reject as err:
        print(enc(dict(error=err.reason,at=err.where,authorized=False)).decode(),end="")
        raise SystemExit(1)
    except (TypeError,ValueError,KeyError,OSError,IndexError,zipfile.BadZipFile) as err:
        print(enc(dict(error=type(err).__name__,at="archive-or-schema",authorized=False)).decode(),end="")
        raise SystemExit(1)
    print(enc(answer).decode(),end="")
