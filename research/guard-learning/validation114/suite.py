"""One-shot, synthetic only. Split materialization, sealing, and independent review."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import io
import zipfile
import math
import shutil
import subprocess
from check import (BASE, POLICY, VERSION, MODEL, STATE, ZIP110, enc, sha, digest, pinned, decode,
                   check, snapshot, test, Reject, MAIN, RAW)
from fixtures import scripted, publish, corrupt, NAMES, FAULTS

ROOT=Path(__file__).resolve().parent
SOURCES=("check.py","fixtures.py","suite.py","review.py","README.md")
P113="policy113-synthetic-20261214-gGK2vhJt.zip"
ZIP113="68e77d503030be935cdd0db277eb09a7e07c2e031c7446426436ba26565ff34c"
ZIP112="22d047149230b7bd51adfa70c5926ac4bf926c6badfa4ba0208a0695b8487c31"
R113="b877b2a94185f343efb4b2f99b56f5f15fc0c07f7b2d413cc89df1326744ae91"
P112="probe112-partial-20261214-TXxn0ivh.zip"
REF="f2bc8a1a998b90941a5e358ab12324ec15fbefe0"
# n draw / multi / issued fresh / personal delivery / cache / reward / end
WANT={"joined":[5,3,3,1,1,1,30],"parallel":[5,3,3,1,1,1,30],
      "loss":[2,2,1,0,0,-1,30],"quiet":[0,0,0,0,0,-1,30]}


def put(p,obj):
    with p.open("xb") as f:
        f.write(enc(obj))


def read(p):
    return decode(p.read_bytes(),p.name)


def seal(out):
    pinned(BASE/P112,ZIP112)
    pinned(BASE/P113,ZIP113)
    test(read(out/"verified113.json")==dict(archive=ZIP113,verify=0,cmp=0,receipt=R113),"113","integrity")
    model=snapshot()
    (out/"code").mkdir()
    for name in SOURCES:
        shutil.copyfile(ROOT/name,out/"code"/name)
    cases={k:scripted(model,k) for k in NAMES}
    (out/"cases").mkdir()
    receipts={}
    for name in (*NAMES,*FAULTS):
        c=cases[name] if name in cases else corrupt(name,cases)
        test(len(c["record"]["requests"])<=16,name,"limit")
        receipts[name]=publish(out/"cases"/name,c)
    plan=dict(version=VERSION,base=REF,inputs={"110":ZIP110,"112-identity-only":ZIP112,"113":ZIP113},
              receipt113=R113,state=STATE,model=MODEL,cursor=160,seed=110,eligibility=0,
              limits=dict(positives=4,negatives=24,maxDraws=16,main=1,review=1,training=0),
              cases=receipts,expected=WANT,errors=FAULTS,contrast="loss",
              rules=["Read only seven named files with pinned hashes", "Death closes only after the ordered life_end",
                     "First 30-tick terminal, no backfill, horizon 5400", "One signed sum per episode, denominator one",
                     "All new draws, no replay on cache or receipt", "Fixed-action finite differences h=1e-5, error <1e-8",
                     "113 decoder only after writing independent result, abs error <=2e-12; no update"],
              sources={k:sha((ROOT/k).read_bytes()) for k in SOURCES})
    put(out/"design.json",plan)
    print(digest(plan))


def design(out,h):
    plan=decode(pinned(out/"design.json",h),"design")
    for k in SOURCES:
        pinned(ROOT/k,plan["sources"][k])
    return plan


def measures(result):
    req=result["requests"]
    fresh=[q["action"] for q in req if q["action"]]
    return [len(req),sum(len(q["mask"])>1 for q in req),sum(x["issued"] is not None for x in fresh),
            sum(x["receivedAt"] is not None for x in fresh),len(result["cache"]),result["teamReward"],
            result["verdict"]["ticks"]]


def run(out,h):
    plan=design(out,h)
    dest=out/"main"
    dest.mkdir()
    current="setup"
    try:
        model=snapshot()
        results={}
        for name in (*NAMES,*FAULTS):
            current=name
            p=out/"cases"/name
            try:
                result=check(p/"evidence",p/"manifest.json",plan["cases"][name],model)
            except Reject as ex:
                result=dict(at=ex.where,rejected=ex.reason)
            put(dest/(name+".json"),result)
            if name in FAULTS:
                test(result.get("rejected")==plan["errors"][name],name,"wrong-rejection")
                results[name]=result
                continue
            test("rejected" not in result,name,"positive-rejected")
            metrics=measures(result)
            test(metrics==plan["expected"][name] and result["denominator"]==1 and
                 result["nextCursor"]==160+metrics[0] and len(result["gradient"])==64,name,"expected-counts")
            if name=="quiet":
                test(not any(result["gradient"]) and result["feedback"]=="SKIP_NO_SIGNAL",name,"no-signal")
            else:
                a,=[q for q in result["requests"] if q["seat"]=="h0"]
                test(a["line"]<result["deaths"][0]["line"] and a["frame"]==4 and
                     a["action"]["issued"] is None and a["action"]["receivedAt"] is None
                     and any(a["gradient"]) and any(any(x["gradient"]) for x in result["requests"]
                         if x["frame"]>4 and x["seat"]=="h1" and len(x["mask"])>1),name,"death-signal")
            results[name]=dict(measures=metrics,sha=digest(result))
        put(out/"main.json",dict(design=h,results=results))
        print("main sealed",sha((out/"main.json").read_bytes()))
    except Exception as ex:
        put(out/"first-difference.json",dict(stage="main",case=current,reason=str(ex),
            expected=plan["errors"].get(current,plan["expected"].get(current))))
        raise


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="seal":
        seal(Path(sys.argv[2]))
    elif len(sys.argv)==4 and sys.argv[1]=="main":
        run(Path(sys.argv[2]),sys.argv[3])
    else:
        raise SystemExit("seal OUT | main OUT DESIGN_SHA")
