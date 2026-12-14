"""Pre-seal only. Two existing synthetic inputs, copied metadata mutations, no optimizer."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from copy import deepcopy
import evidence as e


def run():
    denied=[]
    def block(name,expected,check):
        try:
            check()
        except e.Reject as failure:
            e.need(failure.reason==expected,name,"unexpected:"+failure.reason)
            denied.append(dict(case=name,rejected=failure.reason,location=failure.where))
        else:
            raise AssertionError(name)
    def edit(name,reason,keys,x):
        m=deepcopy(b)
        o=m
        for k in keys[:-1]:
            o=o[k]
        o[keys[-1]]=x
        block(name,reason,lambda:e.grant(m))

    with e.archive() as z:
        f=e.Evidence(z,e.NAME)
        e.parent(f.obj("state.json"))
        check={name:e.audit(z,name) for name in e.FIX}
        for name in e.FIX:
            fixture,_=e.identity(e.Evidence(z,e.NAME+"/"+name),name)
            block(name,"non-native",lambda:e.grant(fixture))
        b,_=e.identity(f,None)
        edit("plan","plan",["job","mode"],"X")
        edit("wrong-case","wrong-id",["a","episode"],"p112-27255-01")
        edit("authority","spent",["s","authorized"],True)
        edit("update","spent",["s","updates"],1)
        edit("old-quality","quality",["s","trainingEligible"],False)
        edit("new-quality","original-quality",["a","trainable"],True)
        edit("model","model",["a","model"],"0"*64)
        edit("wrong-state","model",["grant","state"],"f"*64)
        edit("clock","cursor",["a","nextCursor"],203)
        edit("foreign","scope",["grant","entries",0,"folder"],"testflow")
        edit("duplicate","scope",["grant","entries"],b["grant"]["entries"]*2)
        edit("unsigned","binding",["grant","entries",0,"record"],"f"*64)
        edit("wrong-seat","quality-only",["r","requests",0,"seat"],"h1")
        edit("wrong-p","quality-only",["r","requests",0,"probability"],1.)
        block("extra-credit","duplicate-reward",lambda:e.v.reward_copy(
              dict(b["s"],labels=[-1]),False))
        block("wrong-sign","reward-copy",lambda:e.v.reward_copy(dict(b["s"],reward=1),False))
        cp=f.obj("state.json")
        block("parent-chain","parent",lambda:e.parent(dict(cp,previous="a"*64)))
        block("old-stop","legacy-stop",lambda:e.v.reject_old("p114-27255-01",[]))
        # Both inner and signed copies agree. No self-signed successor can change the external digest.
        forged=deepcopy(b)
        forged["s"]["total"]+=1
        forged["grant"]["entries"][0]["receipt"]=e.digest(forged["s"])
        block("self-signed","external-pin",lambda:e.grant(forged))
        ev=e.v.rows(f,"testflow/fixture/events.jsonl")
        raw=e.v.rows(f,"testflow/fixture/runtime.jsonl")
        idx=next(i for i,x in enumerate(raw) if x["channel"]=="before" and x["data"]["previous"])
        raw[idx]["data"]["previous"]=None
        fx,_=e.identity(e.Evidence(z,e.NAME+"/testflow"),"testflow")
        uses=[(i,x["data"],ev[i+1]["data"]) for i,x in enumerate(ev) if x["kind"]=="neural"]
        block("undelivered","previous",lambda:e.v.runtime(raw,fx["job"],fx["a"]["actors"],
              uses,30,cp["model"]))
    e.need(len(denied)==22,"tests","budget")
    return dict(kind="PRESEAL",training=0,synthetic=check,negative=denied,
         differences=["jobs.json is a one-element array (object digest 182186c0, array ecd9741c)",
                      "portable SB bytes and in-memory evidence digest are distinct",
                      "handoff.jsonl and live observer add one sidecar and a release sequence",
                      "two pre-stage placement events preserve source indices",
                      "successor origin is motion[issued-1], not motion[issued]",
                      "fixture mutation initially paired neural with itself, corrected to the next choice before seal",
                      "preflight metadata only, no native gradient or optimizer call"])


if __name__=="__main__":
    sys.stdout.buffer.write(e.enc(run()))

