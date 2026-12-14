"""Only the externally pinned archive may reach the native reader."""
import hashlib
import io
import json
import os
import sys
from pathlib import Path
from zipfile import ZipFile

ARCH=Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives/probe122-partial-20261214-X4obQemM.zip"
ZIP="b74b41947fc56cfdcfc7c596178222274d44c657a4dbaae46eaf75735962da43"
FREEZE="e3c11729394566475fb2f0649c13c3cb63d7c473c7454b2e4463b6b86402c5b3"
RECEIPT="f350cecd1e5cb46b61a47e7707e503995a2a470bb44fbec4e01371a0a137cbfa"
BASE="7086c9477b38154ee93daf97a50d8c2a6e2cfd98"
GAMES=["p122-27255-01-N","p122-27255-02-N"]
SIDES="starts route_inputs ranks actions switches closure positions senses".split()
SEATS=["h0","h1"]
B="native/batch/"


class Difference(ValueError):
    def __init__(self,code,where):
        self.code=code
        super().__init__(f"{code} @ {where}")


def check(value,code,at="root"):
    if not value:
        raise Difference(code,at)


def encode(x):
    return (json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


def sha(x):
    return hashlib.sha256(x).hexdigest()


def pin(x):
    return sha(encode(x))


def parse(data):
    def pairs(items):
        d=dict(items)
        check(len(d)==len(items),"duplicate-key")
        return d
    def bad(x):
        raise Difference("nonfinite",x)
    return json.loads(data,object_pairs_hook=pairs,parse_constant=bad)


def eq(actual,expected,why,where="root"):
    check(encode(actual)==encode(expected),why,where)


def fields(row,why,where,**wanted):
    for k,v in wanted.items():
        check(k in row,why,f"{where}.{k}")
        eq(row[k],v,why,f"{where}.{k}")


def read_only(event,args):
    if event=="open" and args[2] & (3|os.O_TRUNC|os.O_APPEND|os.O_CREAT):
        raise PermissionError("read only")
    if event.startswith(("os.exec","os.posix_spawn","os.spawn","os.system","os.kill","os.fork","ctypes.",
                         "socket.","subprocess.","os.mkdir","os.rename","os.remove","os.chmod","os.link","os.truncate")):
        raise PermissionError("offline")


def envelope():
    blob=ARCH.read_bytes()
    check(sha(blob)==ZIP,"ZIP")
    with ZipFile(io.BytesIO(blob)) as z:
        check(len(set(z.namelist()))==len(z.namelist()),"members")
        def raw(k):
            return z.read("evidence/"+k)
        def get(k):
            return parse(raw(k))
        def channel(k):
            return raw(B+k+".jsonl").splitlines(keepends=True)
        check(sha(raw("native/freeze.json"))==FREEZE and sha(raw("receipt.json"))==RECEIPT,"anchors")
        fields(get("receipt.json"),"old-status","receipt",status="PARTIAL",trainable=False,authorized=False)
        freeze,plan,permit,jobs=[get("native/"+s+".json") for s in ("freeze","plan","permit","jobs")]
        build=get("build.json")
        engine=get("engine.json")
        dda=build["dda"]
        fields(freeze,"release","freeze",fixture=False,plan=pin(plan),permit=pin(permit),build=pin(build),
               deployment=sha(raw("native/jobs.json")),entry=build["entry"])
        check(dda==engine["LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll"]
              and engine["Probe.dll"]==build["entry"] and sha(raw("engine.json"))==build["engine"],"binary")
        for k in ("Cleanup.cs","Resident.cs","Life.cs","Entry.cs","RuntimeTap.cs","ChoiceBridge.cs",
                  "ActionExecutor.cs","PatrolBridge.cs","HunterPatrol.cs","spec122.py"):
            name="source/"+k
            check(sha(raw(name))==freeze["files"].get(name,build["inherited"].get(k)),"source",k)
        fields(plan,"scope","plan",engineRandomnessLocked=False,training=[],scope="native-residency-diagnostic")
        fields(permit,"policy","permit",plan=pin(plan),baseline=sha(raw("source/route-v6.json")),
               jobDigests=list(map(pin,plan["jobs"])),training=False,updates=0,maxGames=2)
        eq([j["episode"] for j in plan["jobs"]],GAMES,"games")
        deployed=[dict(plan["scenario"],episode=g,build=dda) for g in GAMES]
        eq(jobs,deployed,"deployment")
        check(pin(deployed)==freeze["deployment"],"array-hash")
        intent=get(B+"intent.json")
        fields(intent,"intent","batch",deployment=pin(deployed),job=plan["jobs"][0],fixture=False,
               entry=freeze["entry"],freeze=FREEZE,exe=freeze["exe"])
        w=get(B+"watch.json")
        pid=w["pid"]
        eb,rb=channel("events"),channel("runtime")
        # Preflight inspects metadata records only. Business rows remain bytes.
        scope={"boot","content","binding","ack","round_end"}
        meta={k:[] for k in scope}
        for n,line in enumerate(eb,1):
            for k in scope:
                if ('"kind":"'+k+'"').encode() in line:
                    obj=parse(line)
                    if obj["kind"]==k:
                        meta[k].append((n,obj))
        check(all(len(meta[k])==(1 if k in ("boot","content") else 2) for k in scope),"preamble")
        boot=meta["boot"][0][1]
        fields(boot,"boot","events",pid=pid,game="",tick=0,worlds=0)
        fields(boot["data"],"boot-module","boot",entry=freeze["entry"],exe=freeze["exe"],
               sha=engine["DedicatedServer.dll"],runtime="8.0.0")
        mods=meta["content"][0][1]["data"]
        loaded=[x["sha"] for x in mods["mods"] if Path(x["path"]).name=="Deep-Diving-ArmoryServer.dll"]
        check(not mods["errors"] and loaded==[dda] and
              all("BarotraumaMCP" not in m["path"] for m in mods["mods"]) and
              any("VanillaComponentsExpanded" in m["path"] for m in mods["mods"]),"actual-loaded")
        approvals=list(map(parse,channel("approvals")))
        check(len(approvals)==2,"approvals")
        ends=[n for n,x in enumerate(rb,1) if b'"channel":"positions"' in x]
        check(len(ends)==2 and ends[-1]==len(rb),"prefix-tail")
        gates=[]
        for i,g in enumerate(GAMES):
            j=plan["jobs"][i]
            fields(j,"job",i,authorized=False,trainable=False,arm="N",model=None,stream=None,
                   ordinal=i,opening=jobs[i]["opening"],geometry=jobs[i]["geometry"],source="native-route-v6")
            eq(get(B+g+".registration"),dict(game=g,opening=j["opening"],geometry=j["geometry"]),"registration",i)
            line,b=meta["binding"][i]
            fields(b,"binding",line,game=g,tick=0,pid=pid)
            eq(b["data"],dict(index=i,episode=g,job=pin(j),deployment=pin(deployed[i]),plan=pin(plan),
                  permit=pin(permit),baseline=permit["baseline"],cursor=0,authorized=False,source=j["source"]),
               "single-job",line)
            end=meta["round_end"][i][0]
            ack,t=meta["ack"][i]
            check(line<end and ack==end+1,"gate-order",i)
            gate=raw(B+f"gate{i}.ready")
            offer=dict(index=i,episode=g,pid=pid,nonce=w["nonce"],events=sha(b"".join(eb[:end])),
                       runtime=sha(b"".join(rb[:ends[i]])))
            eq(parse(gate),offer,"raw-prefix",i)
            a=approvals[i]["data"]
            fields(a,"gate-proof",i,digest=sha(gate),offer=offer,record=sha(raw(B+f"round{i+1}.json")))
            fields(t["data"],"raw-gate-hash",ack,offer=sha(gate),index=i)
            gates.append(dict(episode=g,job=pin(j),deployment=pin(deployed[i]),binding=line,
                              gateSHA=sha(gate),eventsEnd=end,runtimeEnd=ends[i],ack=ack,
                              eventsSHA=offer["events"],runtimeSHA=offer["runtime"]))
        proof=dict(archive=ZIP,freeze=FREEZE,oldReceipt=RECEIPT,base=BASE,permit=pin(permit),
                   pid=pid,entry=freeze["entry"],template=plan["scenario"]["build"],installed=dda,
                   deployment=pin(deployed),jobs=gates,events=sha(b"".join(eb)),runtime=sha(b"".join(rb)))
        payload=dict(events=eb,runtime=rb,jobs=jobs,side={k:channel(k) for k in SIDES},
                     external=dict(watch=w,finish=get(B+"finish.json"),approvals=approvals,
                                   handoff=list(map(parse,channel("handoff"))),boundary=list(map(parse,channel("boundary"))),
                                   guard=list(map(parse,channel("guard"))),exe=freeze["exe"]))
        return proof,payload


if __name__=="__main__":
    sys.addaudithook(read_only)
    print(encode(envelope()[0]).decode(),end="")


def load():
    proof,payload=envelope()
    es=[parse(x) for x in payload["events"]]
    rt=[parse(x) for x in payload["runtime"]]
    raw={k:list(map(parse,v)) for k,v in payload["side"].items()}
    return dict(pid=proof["pid"],scope="frozen-N",jobs=payload["jobs"],events=es,runtime=rt,
                side=raw),proof,payload["external"]


def host(proof,x):
    w=x["watch"]
    pid=proof["pid"]
    samples=w["samples"]
    check(w["exit"]==0 and w["waitPid"]==pid and w["gone"] and w["after"]["code"]==1 and w["deleted"]
          and not w["fault"] and w["elapsed"]<=w["limit"] and w["owner"]!=pid,"exit")
    fields(x["finish"],"exit","finish",pid=pid,deleted=True)
    check(w["started"]+w["elapsed"]<=w["reapedAt"]+1e-6 and
          w["reapedAt"]<=w["removedAt"]<=x["finish"]["end"]<=w["began"]+600,"watch-time")
    last=w["started"]
    for n,m in enumerate(samples,1):
        fields(m,"pid-sample",n,pid=pid,birth=w["birth"],parent=w["owner"],ip=0,children=0)
        check(last<m["at"]<=w["reapedAt"] and m["exe"] in (x["exe"],"/usr/bin/sandbox-exec"),"owner",n)
        last=m["at"]
    eq(x["boundary"],[dict(kind="spawn",data=dict(pid=pid,exe=x["exe"],started=w["started"]))]+
       [dict(kind="sample",data={k:v for k,v in a.items() if k!="kind"}) for a in samples]+
       [dict(kind="wait",data=dict(pid=pid,exit=0,elapsed=w["elapsed"])),dict(kind="gone",data=dict(pid=pid,gone=True))],
       "monitor-stream")
    eq(x["guard"],[dict(kind="ready",data=w["ready"]),dict(kind="staged",data=w["staged"]),
                   dict(kind="tail",data=dict(pid=pid,wait=pid,gone=True,fault=""))],"guard")
    eq([r["kind"] for r in x["handoff"]],"challenge offer validated last release ack".split(),"handoff")
    first,offer,ok,end,release,ack=[r["data"] for r in x["handoff"]]
    fields(first,"challenge","handoff",game=GAMES[0],nonce=w["nonce"],owner=w["owner"],exe=x["exe"])
    for packet in (offer,ack):
        eq(packet[:4],[str(pid),str(w["owner"]),GAMES[0],w["nonce"]],"challenge-id")
        eq(packet[7:],[proof["events"],proof["runtime"],"0"],"challenge-proof")
    fields(end,"observer","last",sample=samples[-1],index=len(samples))
    fields(release,"release","handoff",pid=pid,birth=w["birth"],nonce=w["nonce"])
    check(float(offer[4])<=ok["at"]<last<=release["at"]<=float(ack[4])<=w["started"]+w["elapsed"],"release-clock")
    previous=w["started"]
    for i,row in enumerate(x["approvals"]):
        a=row["data"]
        owner=samples[a["sample"]-1]
        fields(owner,"approval-owner",i,at=a["live"],exe=x["exe"],kind="live")
        check(row["kind"]=="verified" and previous<a["begin"]<=a["live"]<=a["sent"]<float(offer[4]),"approval-time",i)
        previous=a["sent"]
    return dict(samples=len(samples),elapsed=w["elapsed"],recoveryAfterReap=x["finish"]["end"]-w["reapedAt"],
                wholeWindow=x["finish"]["end"]-w["began"],peakRSS=w["maxRSSBytes"],
                verify=[v["data"]["sent"]-v["data"]["begin"] for v in x["approvals"]])


def shape(b):
    # Only field types and mandatory names, no counts, outcomes or branch diagnostics.
    for stream,tag in (("events","kind"),("runtime","channel")):
        for i,v in enumerate(b[stream],1):
            check(type(v[tag]) is str and type(v["data"]) is dict,"envelope",i)
            if tag=="kind":
                check(type(v["game"]) is str and type(v["wall"]) in (int,float) and
                      all(type(v[k]) is int for k in ("pid","tick","worlds")),"event-type",i)
            else:
                check(type(v["episode"]) is str and type(v["ordinal"]) is int and
                      type(v["frame"]) is int,"runtime-type",i)
            d=v["data"]
            for k in ("refs","old","ids","mask","observations","positions","rows","scores","raw","initial"):
                if k in d:
                    check(type(d[k]) is list,"list-type",f"{stream}:{i}.{k}")
            if v[tag] in ("proposal","choice"):
                check(set(d["ticket"])==set("seat game call seq frame binding".split()),"ticket-shape",i)
            if v[tag]=="route_inputs":
                check(type(d["wire"]) is str and set(parse(d["wire"]))=={"context","packet"},"wire-type",i)
    required={
        "life_end":"key same state killer cause","life_removed":"key","stage":"ids profile inactive global round physics",
        "life_sample":"positions refs raw bodies global physics round","life_motion":"positions refs",
        "life_endpoint":"states refs terminal win decisions sim load","eligibility":"declared sandbox member clients manager bots mode",
        "starts":"episode ids initial","closure":"episode counts end sampled lost fallbacks","enter":"call seat origin",
        "before":"previous seat","actions":"episode actor seq start end legal target origin issued previousSeq requests outcome reason",
        "ranks":"episode seat id frame seq room original pick scores legal previousSeq",
        "execution":"seat origin goal seq legal","callback":"seat goal seq","return":"seat target call",
        "loaded":"old level sub round","load":"seed sub global","unloaded":"unsubscribed pending",
        "drained":"n counters handles bindings labels","clear":"seconds old mem","scan":"paths nodes roots"}
    for x in b["events"]+b["runtime"]:
        k=x.get("kind",x.get("channel"))
        if k in required:
            check(set(required[k].split())<=set(x["data"]),"missing-field",k)
    return "shapes-only/1"
