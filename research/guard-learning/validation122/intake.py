"""Frozen-only archive adapters. Neither import nor launch archived software."""
import hashlib
import io
import json
import math
import os
from pathlib import Path
from zipfile import ZipFile

BASE="812c57e41eb2e2b0e12e3ed693df73cdd7d58847"
LIB=Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives"
PINS=[
 ("probe108-20261214-uj4IVRne","1330f381e6bd5c2a1ba0e744c3909a02eab2d702df1c34ce11aa6331cf0c9e46",
  "diagnostic.json","c1ee34d1856ab487ac7fed346b3824c5d569caf96270ff84afc382518194051e"),
 ("probe121-stop-20261214-EykU9Zht","d16cb8683f0000b6ddca24f3d37968f9af94ea8fbfb967b13750259bbcffe8f8",
  "receipt.json","44e59decc342d884f5b57d5b700a948700ea7ebe4ed7f29804224e7e7ad899a9")]
SIDES="starts ranks route_inputs switches actions closure senses positions".split()
SEATS=("h0","h1")
ZERO="entities items characters subs bodies coroutines events seats clients".split()


class Reject(ValueError):
    def __init__(self,code,loc):
        self.code=code
        super().__init__(f"{code} @ {loc}")


def need(test,code,loc="envelope"):
    if not test:
        raise Reject(code,loc)


def enc(obj):
    return (json.dumps(obj,sort_keys=True,allow_nan=False,separators=(",",":"))+"\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pin(obj):
    return sha(enc(obj))


def parse(data):
    def unique(pairs):
        d=dict(pairs)
        need(len(d)==len(pairs),"duplicate-field")
        return d
    def bad(_):
        raise Reject("nonfinite","json")
    return json.loads(data,object_pairs_hook=unique,parse_constant=bad)


def eq(a,b,code,loc):
    need(enc(a)==enc(b),code,loc)


def match(a,code,loc,**want):
    for k,v in want.items():
        need(k in a,code,str(loc)+"."+k)
        eq(a[k],v,code,str(loc)+"."+k)


def frozen(index):
    name,h,receipt,r=PINS[index]
    path=LIB/(name+".zip")
    need(path.is_file() and not path.is_symlink(),"source-path",name)
    data=path.read_bytes()
    need(sha(data)==h,"archive-pin",name)
    root=(name+"/") if index else ""
    journal="native/N/" if index else "formal/"
    hashes={}
    with ZipFile(io.BytesIO(data)) as z:
        need(len(z.namelist())==len(set(z.namelist())),"duplicate-member")
        def raw(n):
            b=z.read(root+n)
            hashes[n]=sha(b)
            return b
        def obj(n):
            return parse(raw(n))
        def lines(n):
            buf=raw(journal+n+".jsonl")
            need(buf.endswith(b"\n"),"truncated",n)
            return list(map(parse,buf.splitlines()))
        need(sha(raw(receipt))==r,"receipt-pin")
        watch=obj(journal+"watch.json")
        intent=obj(journal+"intent.json")
        events=lines("events")
        runtime=lines("runtime")
        sides={k:lines(k) for k in SIDES}
        pid=watch["pid"]
        need(watch["exit"]==0 and watch["elapsed"]>0 and watch["samples"],"watch-exit")
        if not index:
            freeze=obj("freeze.json")
            jobs=obj("jobs.json")
            need(sha(raw("jobs.json"))==freeze["jobs"] and intent["binding"]==freeze and
                 intent["key"]==intent["mode"]=="formal" and len(jobs)==2,"formal-freeze")
            eq([q["episode"] for q in jobs],["p108-27255","p108-27262"],"formal-only",name)
            need(watch["waited"] and watch["success"] and not watch["hard"] and
                 watch["worlds"]==events[-1]["worlds"],"old-watch")
            executable=intent["cmd"][3]
            last=-1
            for n,x in enumerate(watch["samples"]):
                need(x["ip"]==0 and x["children"]==[] and last<=x["t"]<=watch["elapsed"] and
                     x["exe"]==executable,"old-observer",n)
                last=x["t"]
            sources=["source/Probe.cs","source/run.py","source/CONTRACT.md"]
            tracking="six-per-game"
        else:
            freeze=obj("native/freeze.json")
            plan=obj("native/plan.json")
            job=intent["job"]
            need(intent["fixture"] is False and freeze["fixture"] is False and
                 intent["freeze"]==hashes["native/freeze.json"] and hashes["native/plan.json"]==freeze["plan"]
                 and job==plan["jobs"][0],"N-freeze")
            match(job,"wrong-arm",name,episode="p121-27255-01-N",arm="N",model=None,
                  stream=None,authorized=False,trainable=False)
            key=job["episode"]
            jobs=[dict(plan["scenario"],episode=key)]
            match(obj(journal+key+".registration"),"registration",name,
                  game=key,opening=job["opening"],geometry=job["geometry"])
            match(events[1]["data"],"binding",2,job=pin(job),episode=key,arm="N",source=job["source"],
                  deployment=intent["deployment"],plan=freeze["plan"],trainable=False,authorized=False,
                  model=None,stream=None)
            executable=freeze["arms"]["N"]["exe"]
            finish=obj(journal+"finish.json")
            need(intent["exe"]==executable and watch["gone"] and watch["deleted"] and
                 pid==watch["waitPid"]==finish["pid"] and not watch["fault"] and finish["deleted"]
                 and watch["after"]["code"]==finish["absent"]["code"]==1,"observer-exit")
            last=watch["started"]
            for n,x in enumerate(watch["samples"]):
                need(x["pid"]==pid and x["birth"]==watch["birth"] and x["parent"]==watch["owner"]
                     and not x["ip"] and not x["children"] and last<x["at"]<=watch["reapedAt"]
                     and x["exe"] in (executable,"/usr/bin/sandbox-exec"),"N-observer",n)
                last=x["at"]
            hand=lines("handoff")
            eq([x["kind"] for x in hand],"challenge offer validated last release ack".split(),"handoff",name)
            ch,offer,verified,final,release,ack=[x["data"] for x in hand]
            match(ch,"challenge",name,game=key,exe=executable,nonce=watch["nonce"],owner=watch["owner"])
            match(verified["summary"],"handoff-tail",name,events=hashes[journal+"events.jsonl"],
                  runtime=hashes[journal+"runtime.jsonl"],clear=len(events)-1,done=len(events),
                  rows=len(runtime),end=events[-1]["tick"])
            match(final,"last-owned",name,sample=watch["samples"][-1],index=len(watch["samples"]))
            match(release,"release",name,pid=pid,nonce=watch["nonce"],birth=watch["birth"])
            need(offer[:4]==ack[:4]==[str(pid),str(watch["owner"]),key,watch["nonce"]] and
                 float(offer[4])<=verified["at"]<last<=release["at"]<=float(ack[4])<=watch["reapedAt"],
                 "handoff-clock")
            for reply in (offer,ack):
                eq(reply[7:],[hashes[journal+"events.jsonl"],hashes[journal+"runtime.jsonl"],"0"],"stream-offer",key)
            need(pid!=watch["owner"] and watch["samples"][-1]["exe"]==executable and
                 watch["started"]+watch["elapsed"]<=watch["reapedAt"]+1e-6 and
                 watch["reapedAt"]<=watch["removedAt"]<=finish["end"],"wait-exit")
            eq(lines("boundary"),[dict(kind="spawn",data=dict(pid=pid,exe=executable,started=watch["started"]))]+
               [dict(kind="sample",data={k:v for k,v in x.items() if k!="kind"}) for x in watch["samples"]]+
               [dict(kind="wait",data=dict(pid=pid,exit=0,elapsed=watch["elapsed"])),
                dict(kind="gone",data=dict(pid=pid,gone=True))],"watch-ledger",key)
            sources=["source/Life.cs","source/watch.py","source/Entry.cs","source/ChoiceBridge.cs","seam/RuntimeTap.cs",
                     "seam/ActionExecutor.cs","seam/HunterPatrol.cs","seam/PatrolBridge.cs"]
            tracking="not-instrumented"
        for src in sources:
            raw(src)
        match(events[0]["data"],"entry",1,entry=freeze["entry"],exe=executable,runtime="8.0.0",
              sha="75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62")
        content,=[e["data"] for e in events if e["kind"]=="content"]
        need(not content["errors"] and all(j["build"] in [m["sha"] for m in content["mods"]] for j in jobs),
             "build")
        for j in jobs:
            commands={e["data"]["cmd"]:" ".join(e["data"]["answer"]) for e in events
                      if e["kind"]=="command" and e["game"]==j["episode"]}
            ids,=[e["data"]["ids"] for e in events if e["kind"]=="stage" and e["game"]==j["episode"]]
            for h in ids[:2]:
                status=commands[str(h)].split("|")[0]+" "+commands[f"duty {h}"]+" "
                need(all(t in status for t in (f"id={h} N8 "," station=Hunter "," route=6 ",
                     " executor=registered "," barrier=None ")),"role",h)
            need("ship=Team2 offensive=True" in commands[f"spararena {ids[2]} awayactive"],"entrant")
        need(events[-1]["wall"]<=watch["elapsed"],"external-duration")
        bundle=dict(schema="resident-boundary/1",source=["108-formal","121-N"][index],tracking=tracking,
                    pid=pid,jobs=jobs,events=events,runtime=runtime,sidecars=sides)
        receiptInfo=dict(files=hashes,watchSamples=len(watch["samples"]),elapsedExternal=watch["elapsed"],
                         processExit=watch["exit"],archive=h,originalReceipt=r)
        return bundle,receiptInfo


def guard(event,args):
    if event=="open" and args[2] & (os.O_WRONLY|os.O_RDWR|os.O_APPEND|os.O_CREAT|os.O_TRUNC):
        raise PermissionError("read only")
    if event.startswith(("socket.","subprocess.","ctypes.","os.system","os.exec","os.spawn","os.mkdir",
                         "os.remove","os.chmod","os.link","os.rename","os.truncate")):
        raise PermissionError("offline")
