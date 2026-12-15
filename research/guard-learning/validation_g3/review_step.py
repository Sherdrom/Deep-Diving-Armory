"""Read back a committed single step using the independently measured gradient. No optimizer."""
import math
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from readiness import REG, BATCH, TRAINER, CONTRACT, old, external, read, strict, programs, require, eq, fields
from calculus import pin, encode, ROOT, reference, match
from native_review import digest_file


def deltas(parent,grad,values):
    require(len(parent)==len(grad)==len(values)==65,"step width")
    scale=max(1.,math.sqrt(math.fsum(x*x for x in grad)))
    error=match([v-p for v,p in zip(values,parent)],[-.003*x/scale for x in grad],
                "published delta",2e-14)
    return dict(changed=sum(a!=b for a,b in zip(values,parent)),gradientNorm=math.hypot(*grad),
                deltaNorm=math.dist(parent,values),error=error)


def audit(archive,review_sha,approval_sha):
    programs()
    src=REG/"review"
    out=REG/"step-0001"
    review=external(src/"review.json",review_sha)
    fields(review,"specific review",schema="intent-native-review/1",status="PASS_NATIVE_REVIEW",
           source="native",batch=BATCH,program=TRAINER,contract=CONTRACT,graphModel=old.PARENT,
           modulesModel=old.CHILD,archive=digest_file(archive),data=digest_file(src/"batch.json"))
    checks=strict(read(src/"comparison.json",review["comparison"]))
    eq(checks["comparison"]["trainerVector"],review["trainerGradient"],"trainer hash")
    g=strict(read(src/"gradient.json",review["gradient"]))
    fields(g,"independent gradient",schema="intent-gradient/1",denominator=200,data=review["data"],
           samples=checks["comparison"]["samples"])
    require(g["samples"]>0,"no samples")
    eq(pin(encode(g["gradient"])),checks["comparison"]["independentVector"],"gradient hash")
    keys="archive data contract graphModel modulesModel program gradient".split()
    binding=dict({k:review[k] for k in keys},review=review_sha)
    doc=external(REG/"approval.json",approval_sha)
    eq(doc,dict(binding,schema="intent-update-approval/1",batch=BATCH,scope="readouts-only",
                initialStep=0,steps=1,output="readouts.json"),"one approved step")
    binding.update(approval=approval_sha)
    eq(sorted(p.name for p in out.iterdir()),["readouts.json","receipt.json","reservation.json"],"publication")
    require(read(out/"reservation.json")==encode(binding),"reservation")
    receipt=read(out/"receipt.json")
    r=strict(receipt)
    fields(r,"result",schema="intent-step/1",status="COMMITTED",step=1,steps=1,momentum=0,lr=.003,
           batch=BATCH,bindings=binding,denominator=200,samples=g["samples"],output="readouts.json",
           checkedGradient=review["trainerGradient"],clippedSha256=checks["comparison"]["trainerClipped"])
    match(r["loss"],g["loss"],"loss")
    eq([v["tag"] for v in r["games"]],[s+str(i) for s in "abcd" for i in range(25)],"accepted games")
    for v in r["games"]:
        row=checks["custody"][v["tag"][0]]["rounds"][int(v["tag"][1:])]
        eq(v["terminal"],dict(frame=row["firstEnd"],win=row["win"]),"end")
        for seat in ("h0","h1"):
            eq(v["seats"][seat]["samples"],row["behavior"]["bySeat"][seat]["draws"],"seat draws")
    child=strict(read(out/"readouts.json",r["readouts"]))
    fields(child,"readouts",schema="intent-readouts/1",step=1,batch=BATCH,bindings=binding)
    require(set(child)=={"schema","batch","step","bindings","score","value"} and
            len(child["score"])==32 and len(child["value"])==33 and
            all(reference.finite(v) for v in child["score"]+child["value"]),"readout fields")
    w=reference.model(read(ROOT/"intent_graph/model.json"),old.PARENT)
    audit=deltas(w["score"][0][:32]+w["value"][0],g["gradient"],child["score"]+child["value"])
    return dict(status="STEP_VERIFIED",receipt=pin(receipt),readouts=r["readouts"],samples=g["samples"],
                wins=sum(v["terminal"]["win"] for v in r["games"]),**audit)


if __name__=="__main__":
    archive,r,a=sys.argv[1:]
    sys.stdout.buffer.write(encode(audit(Path(archive),r,a)))
