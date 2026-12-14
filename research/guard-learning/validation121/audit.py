"""Sealed orchestration. The read-only verifier rederives the decimal side without execution code."""
from pathlib import Path
import math
import os
import sys
import subprocess
import traceback

CODE=Path(__file__).resolve().parent
sys.path.insert(0,str(CODE))
from sources import (BASE,PINS,MODELS,CLOCK,COUNTS,GAMES,EDGES,SIGN,EPS,OBS,Mismatch,
                     need,read,enc,sha,digest,same,guard)
import primary,reference

ROOT=CODE.parent
FILES=["README.md","audit.py","checks.py","sources.py","primary.py","reference.py"]
SHELL=b'#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\nexec python3 -I -B code/audit.py verify\n'
PLAN=dict(schema="fixed-distribution/121-V.1",base=BASE,pins=PINS,models=MODELS,
          games=GAMES,edges=EDGES,clock=CLOCK,seats=COUNTS,rewards=SIGN,
          epsilon=EPS,behaviorAbsolute=OBS,referenceDigits=50,fixtures=16,
          scope="69 consumed choices, including unreceived and censored; one vote each within episode or seat",
          rules=["log means natural log; KL=old||new; TV=half L1",
                 "old-point tangent along exact archived endpoint difference, unsigned archived per-term dot",
                 "B=chosen delta - old mean delta; remainder=B-L; change=B-KL",
                 "signed contributions R*L, R*(B-L), -R*KL. No pooled-return claims",
                 "primary p119 overall only: within epsilon of zero for L, B or change => borderline",
                 "if L>0 and change<0: B>0 => KL exceeds B; B<0 => score reversal before KL",
                 "cross table has only unweighted input-wise TV and KL means and maxima; first exact maximum",
                 "for ties require primary maximum row among reference maxima within epsilon",
                 "all row, group, and cross quantities agree within absolute epsilon or STOP"],
          limit=dict(main=1,reference=1,fixtures=20,updates=0,gameStarts=0,grants=0))


def put(path,data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def hashes(root):
    return {str(x.relative_to(root)):sha(x.read_bytes()) for x in sorted(root.rglob("*"))
            if x.is_file() and x!=root/"receipt.json"}


def verify_plan(root,pin):
    anchors=read((root/"design.json").read_bytes())
    need(sha((root/"design.json").read_bytes())==pin==digest(anchors),"design:pin")
    same(anchors["plan"],PLAN,"design:rules")
    checked=(root/"original-checks").read_text().splitlines()
    same(checked,[n+" "+r+"  receipt.json" for n,_,r in PINS],"original:cmp")
    test=read((root/"checks.json").read_bytes())
    need(test["total"]==len(set(test["passed"]))==16 and test["scope"]=="handwritten-only","tests")
    need((root/"verify.sh").read_bytes()==SHELL,"shell")
    names=["code/"+k for k in FILES]+["original-checks","verify.sh","checks.json"]
    same(anchors["members"],{k:sha((root/k).read_bytes()) for k in names},"design:files")


def seal(out,pre):
    need(not any(out.iterdir()) and out==out.resolve(),"seal:nonempty")
    (out/"code").mkdir()
    for name in FILES:
        raw=(CODE/name).read_bytes()
        need(raw==raw.rstrip()+b"\n",name+":newline")
        put(out/"code"/name,raw)
    for name in ("original-checks","checks.json"):
        put(out/name,(pre/name).read_bytes())
    put(out/"verify.sh",SHELL)
    seal=dict(plan=PLAN,members=hashes(out))
    put(out/"design.json",enc(seal))
    verify_plan(out,digest(seal))
    print(digest(seal))


def reconcile(a,b):
    peaks={"rows":0.,"groups":0.,"drift":0.,"pooling":0.}
    def close(x,y,loc,part):
        if type(x) is dict:
            need(type(y) is dict and set(x)==set(y),loc+":keys")
            for k in sorted(x):
                close(x[k],y[k],loc+"."+k,part)
        elif type(x) is list:
            need(type(y) is list and len(x)==len(y),loc+":size")
            for i,(r,s) in enumerate(zip(x,y)):
                close(r,s,loc+"/"+str(i),part)
        elif type(x) is float:
            need(type(y) is float and math.isfinite(x) and math.isfinite(y) and abs(x-y)<=EPS,
                 f"{loc}: {x} != {y}")
            peaks[part]=max(peaks[part],abs(x-y))
        else:
            same(x,y,loc)
    for k in ("rows","groups"):
        close(a[k],b[k],k,k)
    same(a["verdict"],b["verdict"],"outcome")
    for k,x in a["checks"].items():
        need(0<=x<=(OBS if k in ("scores","probabilities") else EPS),"primary:"+k)
    coverage={}
    for i,g in enumerate(GAMES):
        rows=a["rows"][g]
        same([x["counter"] for x in rows],list(range(CLOCK[i],CLOCK[i+1])),g+":order")
        group=a["groups"][g]
        need(len(rows)==group["all"]["n"]==sum(COUNTS[i]),g+":coverage")
        for key in ("raw","aligned"):
            for m,value in group["all"][key].items():
                joined=math.fsum(group[s][key][m]*group[s]["n"] for s in ("h0","h1"))/len(rows)
                close(value,joined,g+":"+m,"pooling")
        for step in EDGES:
            for metric in ("TV","KL"):
                x=a["drift"][g][step][metric]
                y=b["drift"][g][step][metric]
                need(x["at"] in y["withinTolerance"],g+step+metric+":maximum-row")
                for what in ("mean","maximum"):
                    close(x[what],y[what],g+step+metric+what,"drift")
            if step==EDGES[i]:
                close(a["drift"][g][step]["KL"]["mean"],group["all"]["raw"]["KL"],g+":diagonal","drift")
        coverage[g]=dict(multi=len(rows),bySeat=COUNTS[i],candidates=sum(x["K"] for x in rows),
                         undelivered=[x["counter"] for x in rows if x["receivedAt"] is None],
                         censored=[x["counter"] for x in rows if x["outcome"]=="censored"])
    return dict(coverage=coverage,maxAbsoluteDifference=peaks,checks=a["checks"],
                groups=a["groups"],drift=a["drift"],verdict=a["verdict"])


def receipt(root,pin,summary):
    files=hashes(root)
    need(set(files)==set(read((root/"design.json").read_bytes())["members"])|
         {"design.json","formal.lock","primary.json","reference.json","summary.json"},"members")
    same(read((root/"formal.lock").read_bytes()),dict(design=pin),"lock")
    return dict(schema="fixed-distribution/121-V.1",status="PASS",design=pin,files=files,
                primary=summary["verdict"],coverage=summary["coverage"],maxError=summary["maxAbsoluteDifference"],
                invocations=dict(originalReader=6,main=1,decimal=1,fixtures=16,updates=0,grants=0,starts=0),
                scope="frozen inputs only, no causal, strength or qualification inference")


def formal(pin):
    put(ROOT/"formal.lock",enc(dict(design=pin)))
    stage="design"
    try:
        verify_plan(ROOT,pin)
        stage="primary"
        a=primary.audit()
        put(ROOT/"primary.json",enc(a))
        stage="decimal"
        proc=subprocess.run([sys.executable,"-I","-B",str(CODE/"audit.py"),"reference",pin],
                            stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=ROOT)
        if proc.returncode or proc.stderr:
            detail=proc.stderr.decode(errors="replace").replace(str(Path.home()),"$HOME")
            put(ROOT/"reference-error.json",enc(dict(code=proc.returncode,last=detail.splitlines()[-10:])))
            raise Mismatch("reference-process")
        put(ROOT/"reference.json",proc.stdout)
        stage="reconcile"
        summary=reconcile(a,read(proc.stdout))
        put(ROOT/"summary.json",enc(summary))
        stage="receipt"
        r=receipt(ROOT,pin,summary)
    except Exception as exc:
        put(ROOT/"first-error.json",enc(dict(stage=stage,kind=type(exc).__name__,
            reason=str(exc).replace(str(Path.home()),"$HOME")[:450],
            frames=[[Path(x.filename).name,x.lineno,x.name] for x in traceback.extract_tb(exc.__traceback__)])))
        r=dict(status="STOP",stage=stage,design=pin,files=hashes(ROOT))
    put(ROOT/"receipt.json",enc(r))
    print(r["status"],digest(r))


def verify():
    r=read((ROOT/"receipt.json").read_bytes())
    pin=r["design"]
    verify_plan(ROOT,pin)
    same(hashes(ROOT),r["files"],"file-digests")
    if r["status"]=="PASS":
        b=reference.audit()
        same(b,read((ROOT/"reference.json").read_bytes()),"reference")
        result=reconcile(read((ROOT/"primary.json").read_bytes()),b)
        same(result,read((ROOT/"summary.json").read_bytes()),"summary")
        same(receipt(ROOT,pin,result),r,"receipt")
    else:
        need(r["status"]=="STOP" and "first-error.json" in r["files"],"negative")
    sys.stdout.buffer.write(enc(r))


if __name__=="__main__":
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,"flags")
    mode,*args=sys.argv[1:]
    if mode=="seal":
        seal(*map(Path,args))
    elif mode=="formal":
        formal(*args)
    elif mode=="reference":
        sys.addaudithook(guard)
        verify_plan(ROOT,args[0])
        sys.stdout.buffer.write(enc(reference.audit()))
    elif mode=="verify":
        sys.addaudithook(guard)
        verify()
    else:
        raise SystemExit(2)
