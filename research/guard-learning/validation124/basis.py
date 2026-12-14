"""Archive loader and schema only. No replay or imports from source bundles."""
import hashlib
import json
import os
import sys
from pathlib import Path
from zipfile import ZipFile

BASE="63d55ffdbe6ad2155b9cdde40fa954e9e0a1600e"
ARCHIVE=Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives"
ORIGINALS=[
    ["probe122-partial-20261214-X4obQemM.zip","evidence/",
     "b74b41947fc56cfdcfc7c596178222274d44c657a4dbaae46eaf75735962da43",
     "f350cecd1e5cb46b61a47e7707e503995a2a470bb44fbec4e01371a0a137cbfa"],
    ["resident-life-123V-riq4aux3.zip","resident-life-123V-riq4aux3/",
     "72359272d861b981a6cc8f08e829d71b9d9233730becf46b893c76f74c3b65b4",
     "20e95ae46b1542b042911d4c8e9685c22d9072a31070caca0a0789b05fed64f7"]]
ROLES=("h0","h1","intruder")
SEATS=ROLES[:2]
VERSION="N-prefix/1"
CODES="Entry.cs HunterPatrol.cs PatrolRoute.cs RouteCapture.cs ChoiceBridge.cs RuntimeTap.cs Resident.cs PatrolBridge.cs ActionExecutor.cs Binding.cs route-v6.json".split()


class Fault(ValueError):
    pass


def need(ok,key,*where):
    if not ok:
        raise Fault(key,*where)


def enc(data):
    return (json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(data):
    return sha(enc(data))


def parse(data):
    def unique(items):
        need(len(dict(items))==len(items),"duplicate")
        return dict(items)
    def bad(x):
        raise Fault("nonfinite",x)
    return json.loads(data,object_pairs_hook=unique,parse_constant=bad)


def readonly(event,args):
    if event=="open" and args[2] & (3|os.O_CREAT|os.O_APPEND|os.O_TRUNC):
        raise PermissionError("read only")
    if event.startswith(("socket.","subprocess.","ctypes.","os.fork","os.spawn","os.system","os.exec",
                         "os.posix_spawn","os.kill","os.mkdir","os.remove","os.rename","os.chmod","os.link",
                         "os.truncate","os.rmdir","os.symlink")):
        raise PermissionError("offline")


def archive(spec,names):
    path,prefix,expected,receipt=spec
    raw=(ARCHIVE/path).read_bytes()
    need(sha(raw)==expected,"external archive",path)
    from io import BytesIO
    with ZipFile(BytesIO(raw)) as z:
        need(len(set(z.namelist()))==len(z.namelist()),"duplicate member")
        files={k:z.read(prefix+k) for k in ["receipt.json"]+names}
    need(sha(files["receipt.json"])==receipt,"receipt",path)
    return files


def load():
    a=archive(ORIGINALS[1],["forward.json","origin.json"])
    prev=parse(a["receipt.json"])
    proof=parse(a["origin.json"])
    need(prev["status"]=="AUDIT_MATCH" and prev["results"]==sha(a["forward.json"]) and
         prev["source"]==proof["archive"]==ORIGINALS[0][2] and prev["prior"]==ORIGINALS[0][3],"chain")
    prior=parse(a["forward.json"])["facts"]
    root="native/batch/"
    src=archive(ORIGINALS[0],["native/jobs.json","native/freeze.json","native/plan.json","build.json",
              root+"events.jsonl",root+"runtime.jsonl"]+["source/"+k for k in CODES])
    need(parse(src["receipt.json"])["status"]=="PARTIAL","old status")
    jobs=parse(src["native/jobs.json"])
    build=parse(src["build.json"])
    plan=parse(src["native/plan.json"])
    freeze=parse(src["native/freeze.json"])
    need(freeze["deployment"]==proof["deployment"]==sha(src["native/jobs.json"]) and
         proof["installed"]==build["dda"] and proof["freeze"]==sha(src["native/freeze.json"]),"install")
    raw={k:src[root+k+".jsonl"] for k in ("events","runtime")}
    need(all(sha(v)==proof[k] for k,v in raw.items()),"tapes")
    texts={k:sha(src["source/"+k]) for k in CODES}
    weights=parse(src["source/route-v6.json"])
    pid=prior["pid"]
    need(len(jobs)==len(prior["games"])==2 and jobs[0]["episode"]!=jobs[1]["episode"] and
         plan["engineRandomnessLocked"] is False,"pair")
    cameras={k:list(map(parse,v.splitlines())) for k,v in raw.items()}
    pair=[]
    for i,j in enumerate(jobs):
        g=prior["games"][i]
        game=g["episode"]
        need(j==dict(plan["scenario"],build=build["dda"],episode=game) and j["mode"]=="N" and
             proof["jobs"][i]["deployment"]==digest(j),"registration",i)
        def rows(k):
            lo,hi=g[k]
            return {n:cameras[k][n-1] for n in range(lo,hi+1)}
        E,R=rows("events"),rows("runtime")
        need(all(v["pid"]==pid and v["game"]==game for v in E.values()),"game",i)
        need(all(v["episode"]==game and v["ordinal"]==n-min(R)+1 for n,v in R.items()),"ordinal",i)
        binding=E[min(E)]["data"]
        need(binding["deployment"]==digest(j) and binding["episode"]==game and
             binding["baseline"]==texts["route-v6.json"] and binding["source"]=="native-route-v6","ticket")
        need(E[g["scope"]["stage"]]["data"]["ids"]==g["ids"] and
             E[g["scope"]["graph"]]["data"]["weights"]==texts["route-v6.json"],"actors")
        pair.append(dict(job=j,meta=g,E=E,R=R,weights=weights))
    return pair,dict(baseline=BASE,inputs=ORIGINALS,files=texts,process=pid,actual=build["dda"],
                     deployment=proof["deployment"],tapes={k:sha(v) for k,v in raw.items()},
                     episodes=[j["episode"] for j in jobs])


# Normalized row = [one-based source locator, local frame (None before stage), exact value].
# A composite key with /seat preserves each actor's own ordered stream.
SETUP=("layout","graph","load","engineSeed","profile","setup","placement","spawn")
TRACKS=("xy","room","path")
FRESH=("previous","legal","six","context","score","order","index","goal","execution")
RUNTIME=("calls","returns","sent","callbacks","closed","senses","switches")
COMMON=SETUP+("requests","clock","preClock","selfTrack","firstContext")
ALL=COMMON+tuple(k+"/"+s for k in TRACKS for s in ROLES)+tuple(
    k+"/"+s for k in FRESH+RUNTIME for s in SEATS)
# No setup-only fact, score, same-tick unsequenced sensory sample, or post-action
# motion is enough to deny the within-task pre-choice comparison on its own.
BEFORE={"spawn","xy","room","path","senses","selfTrack","firstContext"}
INSIDE={"previous","legal","six","context","calls"}
TOL=2e-12
