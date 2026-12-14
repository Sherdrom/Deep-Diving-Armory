"""One in-memory quality contract. Never output a native packet or an approval."""
from copy import deepcopy
from validate import (FIXTURES, Reject, core, digest, evidence, fields, gate, no_extra,
                      provenance, reject_old, reward_copy, test, validate_quality)

FAULTS={
    "assembled-already-true":"original-quality",
    "quality-half-record":"quality",
    "quality-half-receipt":"quality",
    "status-only":"quality",
    "changed-request":"quality-only",
    "changed-terminal":"quality-only",
    "auth-missing":"authority",
    "authorize":"authority",
    "updates":"authority",
    "wrong-return":"reward-copy",
    "boolean-return":"reward-copy",
    "action-reward":"duplicate-reward",
    "extra-reward":"duplicate-reward",
    "wrong-source":"outer-binding",
    "wrong-freeze":"outer-binding",
    "wrong-game":"record-binding",
    "wrong-assembled":"record-binding",
    "binding-digest":"binding",
    "binding-journal":"binding",
    "binding-model":"binding",
    "binding-clock":"binding",
    "second-entry":"binding",
    "fixture-as-native":"origin-class",
    "relabel-stop":"legacy-stop",
}


def contract(f):
    b=evidence(f,"testflow")
    # This is deliberately still the fixture's own source, boot, PID, episode and journal.
    a=b["a"]
    r=dict(a,trainable=True)
    s=dict(b["s"],status="PASS",record=digest(r),trainingEligible=True)
    entry={k:s[k] for k in ("episode","plan","source","freeze","record","verdict")}
    entry.update(folder=".",journal="fixture",receipt=digest(s))
    binding=dict(schema="native-grant/1",state=core.STATE,policy=core.MODEL,start=160,entries=[entry])
    return dict(syntheticOnly=True,assembled=a,record=r,receipt=s,bindings=binding,
                phase="quality-contract-only")


def parts(c):
    test(c["syntheticOnly"] is True and c["phase"]=="quality-contract-only" and
         c["assembled"]["source"]=="fixture-only","contract","synthetic-scope")
    return [c[k] for k in ("assembled","record","receipt","bindings")]


def exercise(f,stop,result,pin,note):
    example=contract(f)
    test(digest(example)==pin,"contract","preseal")
    a,r,s,b=parts(example)
    validate_quality(a,r,s,b,"fixture",True)
    reward_copy(s,result["teamReward"]==1)
    test(s["assembled"]==result["original"] and a["trainable"] is False,"contract","origin")
    note("shape",dict(only="synthetic",source=a["source"],recordBit=r["trainable"],
                      receiptBit=s["trainingEligible"],authorized=False,release=False,
                      updates=0,contractHash=pin,origin=FIXTURES["testflow"]))
    for label,reason in FAULTS.items():
        a,r,s,b=parts(deepcopy(example))
        first=b["entries"][0]
        try:
            if label=="assembled-already-true":
                a["trainable"]=True
            elif label=="quality-half-record":
                r["trainable"]=False
            elif label=="quality-half-receipt":
                s["trainingEligible"]=False
            elif label=="status-only":
                s["trainingEligible"]=r["trainable"]=False
            elif label=="changed-request":
                r["requests"]=deepcopy(r["requests"])
                r["requests"][-1]["index"]=-1
            elif label=="changed-terminal":
                r["verdict"]=dict(r["verdict"],ticks=60)
            elif label=="auth-missing":
                del s["authorized"]
            elif label=="authorize":
                s["authorized"]=True
            elif label=="updates":
                s["updates"]=1
            elif label=="wrong-return":
                reward_copy(dict(s,reward=-result["teamReward"]),result["teamReward"]==1)
            elif label=="boolean-return":
                reward_copy(dict(s,reward=True),result["teamReward"]==1)
            elif label=="action-reward":
                a["requests"][-1]["reward"]=s["reward"]
                no_extra(a,"assembled")
            elif label=="extra-reward":
                s["result"]["teamReward"]=s["reward"]
                reward_copy(s,result["teamReward"]==1)
            elif label in ("wrong-source","wrong-freeze","fixture-as-native"):
                spec,job=f.obj("freeze.json"),f.obj("jobs.json")[0]
                if label!="fixture-as-native":
                    s[label[6:]]="1"*64
                provenance(f,label!="fixture-as-native",a,s,job,spec,"fixture")
            elif label=="wrong-game":
                s["episode"]="fixture-different"
            elif label=="wrong-assembled":
                s["assembled"]=s["record"]
            elif label=="binding-digest":
                first["receipt"]="f"*64
            elif label=="binding-journal":
                first["journal"]="27255"
            elif label=="binding-model":
                b["policy"]=core.STATE
            elif label=="binding-clock":
                b["start"]=161
            elif label=="second-entry":
                b["entries"].append(dict(first))
            elif label=="relabel-stop":
                # No read of its verdict or requests. A different label cannot erase pinned streams.
                reject_old("renamed-candidate",stop["evidence"].values())
            else:
                raise AssertionError(label)
            validate_quality(a,r,s,b,"fixture",True)
        except Reject as err:
            note(label,dict(expected=reason,rejected=err.reason,at=err.where))
            test(err.reason==reason,label,"unexpected-reason")
        else:
            note(label,dict(expected=reason,rejected=None))
            raise Reject(label,"unexpected-accept")
