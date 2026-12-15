"""Future sealed evidence only. No game entry, approval issuer, optimizer or synthetic fallback."""
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from readiness import (REG,APPROVAL,CLAIM,CONTRACT,BATCH,RUN,PROGRAM,READER,TRAINER,old,
                       check_kit,programs,stage,external,inside,read,fields,strict,require,eq)
from export_batch import ROOT, KINDS, TAGS, encode, review_game
from calculus import calculate, compare, pin
read(ROOT/"validation_modules/native_report.py","d60cbef131caa75bad826da65a58c71958436be95a2422f0e89fb31a054671e3")
import native_report as trace


def registration(path,digest):
    require(path==REG/"capture-review.json" and REG.resolve()==REG,"external capture review")
    d=external(path,digest)
    fields(d,"registered evidence",schema="intent-capture-review/1",batch=BATCH,run=RUN,
           contract=CONTRACT,program=PROGRAM,trainer=TRAINER,reader=READER,
           graphModel=old.PARENT,modulesModel=old.CHILD)
    for k in ("archive","kitReview","request","approval","receipt","verifier"):
        require(re.fullmatch("[0-9a-f]{64}",d[k]),k)
    check_kit(external(REG/"kit-review.json",d["kitReview"]))
    return d


def extract(z,home):
    seen=set()
    files={}
    for f in z.infolist():
        name=inside(f.filename)
        require(name.startswith("evidence/") and not f.is_dir() and name.casefold() not in seen
                and (f.external_attr>>16)&0o170000 in (0,0o100000),"ZIP member")
        seen.add(name.casefold())
        target=home/name
        target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        raw=z.read(f)
        with target.open("xb") as stream:
            stream.write(raw)
        files[name[9:]]=pin(raw)
    files.pop("SHA256SUMS")
    manifest={}
    for row in read(home/"evidence/SHA256SUMS").decode().splitlines():
        digest,name=row.split("  ",1)
        require(name not in manifest,"duplicate manifest name")
        manifest[name]=digest
    eq(files,manifest,"ZIP inventory")
    return home/"evidence"


def acceptance(root,reg,inv):
    t=root/"run"
    report=stage(t,reg["request"],reg["kitReview"],inv,archived=True)
    apt=strict(read(APPROVAL,reg["approval"]))
    fields(apt,"capture approval",schema="patrol-g3-approval/1",run=RUN,request=reg["request"],
           evaluation=report["draft"],observation=report["observer"],collector=report["collector"],
           engineStarts=2,games=4,seeds=[27255,27255],delay=4,retries=0,
           training=False,holdout=False,updates=0)
    token=read(t/"ig3-claim.json")
    require(read(CLAIM)==token,"external claim")
    claim=strict(token)
    fields(claim,"consumption",schema="patrol-g3-consumption/1",run=RUN,request=reg["request"],
           approval=reg["approval"],expires=apt["expires"])
    require(0<claim["at"]<claim["expires"],"late capture")
    receipt=read(root/"receipt.json",reg["receipt"])
    record=strict(receipt)
    fields(record,"full capture only",schema="patrol-g3-audit/1",status="G3_CAPTURE_ONLY",
           request=reg["request"],collector=report["collector"],observation=report["observer"],
           evaluation=report["draft"],authorized=False,holdout=False,trainingDraws=0,
           trainable=False,trainingEligible=False,updates=0)
    eq(sorted(record["arms"]),["a","b"],"arms")
    # Only the externally reviewed, request-bound, byte-identical readback can execute.
    script=read(root/"verify.py",reg["verifier"])
    require(script==read(t/"pending/source/verify.py"),"unreviewed unpacker")
    verified=subprocess.check_output([sys.executable,"-I","-B","-S","verify.py","native","run",
                                      reg["request"],reg["approval"]],cwd=root,timeout=1200)
    require(verified==receipt,"clean verification mismatch")
    return record


def journal(graph,rt,events):
    """Rebuild the required projection from independent wire and response line positions."""
    inputs=[idx for idx,row in enumerate(rt,1) if row["channel"]=="route_inputs"]
    calls=[(idx,row["data"]) for idx,row in enumerate(events,1) if row["kind"]=="proposal"]
    choices=[(idx,row["data"]) for idx,row in enumerate(events,1) if row["kind"]=="choice"]
    ranks=[r["data"] for r in graph if r["kind"]=="rank_bind"]
    require(len(inputs)==len(calls)==len(choices)==len(ranks),"rank count")
    out=[]
    for line,(p,a),(q,b),d in zip(inputs,calls,choices,ranks):
        eq(a["ticket"],b["ticket"],"host ticket")
        out.append(dict(input=line,proposal=p,choice=q,ticket=a["ticket"],source=b["source"],
                        sample=a["sample"],counter=None,actual=b["target"],legal=d["legal"]))
    return out


def game_rows(t,lane,i,summary,ev,rt):
    folder=t/"output"/lane/"capture"
    episode=summary["intent"]["game"]
    tag=lane+str(i)
    events=[r for r in ev if r["game"]==episode]
    raw=[r for r in rt if r["episode"]==episode]
    detail,_=trace.lifecycle(list(trace.number(events)),27255,i)
    actors=detail["ids"][:2]
    require(len(set(actors))==2 and type(detail["win"]) is bool,"roster/terminal")
    _,seal=trace.one(list(trace.number(events)),"intent_seal")
    fields(seal["data"],"detached",actors=actors,episode=episode,index=i,detached=True,parentDraws=0)
    tapes={}
    for key in ("intent","point","graph","modules","joint"):
        role="spatial" if key=="point" else key
        name=role+str(i)+".jsonl"
        data=read(folder/name,seal["data"][role]["sha"])
        tapes[key]=list(map(strict,data.splitlines()))
        fields(seal["data"][role],"capture",rows=len(tapes[key]),name=name,
               mode={"intent":"resume","joint":"ordered"}.get(key,"active"))
    # 'records' only needs the ticket projection here. The complete journal, including
    # execution.successor and the absence of parent draws, was checked by verify.py.
    verified=review_game(tag=tag,game=episode,mode="active",actors=actors,**tapes,
                         g1=read(t/"pending/graph.json",old.PARENT),g2=read(t/"pending/modules.json",old.CHILD),
                         events=events,runtime=raw,records=journal(tapes["graph"],raw,events))
    eq(verified,summary["intent"]["review"],"fresh review")
    fields(summary,"zero parent",trainingDraws=0,updates=0,authorized=False,trainable=False)
    rows=[r for r in tapes["graph"] if r["kind"] in KINDS]
    terminal=dict(frame=detail["firstEnd"],win=detail["win"])
    return dict(tag=tag,game=episode,actors=actors,seed=27255,terminal=terminal,graph=rows),detail


def settled(z,t,record,reg):
    wave=strict(read(t/"wave-a-b/signed.json"))
    require(wave["launchGap"]>=4 and len(wave["members"])==2,"workers")
    reviewed={}
    games=[]
    for lane in "ab":
        data=t/"output"/lane
        check=trace.custody(z,"evidence/run/output/"+lane+"/")
        fields(strict(read(data/"result.json")),"worker",pid=check["pid"],exit=0,status="PASS",
               deleted=True,authorized=False,updates=0)
        rounds=record["arms"][lane]["rounds"]
        jobs=strict(read(data/"jobs.json"))
        eq([r["intent"]["game"] for r in rounds],[j["episode"] for j in jobs],"game order")
        raw=record["arms"][lane]["raw"]
        ev,rt=[list(map(strict,read(data/"capture"/name,raw[name]).splitlines()))
               for name in ("events.jsonl","runtime.jsonl")]
        details=[]
        for i,summary in enumerate(rounds):
            row,proof=game_rows(t,lane,i,summary,ev,rt)
            games.append(row)
            details.append(proof)
        reviewed[lane]=dict(check,rounds=details)
    require(reviewed["a"]["pid"]!=reviewed["b"]["pid"],"two processes")
    eq([g["tag"] for g in games],list(TAGS),"complete batch")
    return dict(schema="intent-batch/1",batch=BATCH,contract=CONTRACT,graphModel=old.PARENT,
                modulesModel=old.CHILD,source="native",archive=reg["archive"],games=games),reviewed


def trainer_totals(batch):
    # Only the pinned arithmetic path. Do not import native.py or turn a native
    # batch into a synthetic fixture to invoke the preflight CLI.
    command="""import sys
sys.path.insert(0,'g3_learning')
import learner as l
c=l.c
cfg,w=c.parents()
raw=sys.stdin.buffer.read()
archive=sys.argv[1]
games=l.check_batch(raw,sys.argv[2],cfg,native_archive=archive)
result=l.measure(cfg,w,games)[2]
sys.stdout.buffer.write(c.encode(result))
"""
    raw=encode(batch)
    return strict(subprocess.check_output([sys.executable,"-I","-B","-S","-c",command,
                                            batch["archive"],pin(raw)],input=raw,cwd=ROOT,timeout=900))


def publish(out,files):
    # Single exclusive path. Interrupted publications stay blocked. review.json goes last.
    out.mkdir(mode=0o700)
    for name,value in files:
        with (out/name).open("xb") as f:
            f.write(encode(value))
            f.flush()
            os.fsync(f.fileno())
    for path in (out,out.parent):
        fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def main(archive,registered,registration_pin,out):
    os.umask(0o077)
    require(out==REG/"review" and not any(os.path.lexists(p) for p in
            (out,REG/"step-0001",REG/"approval.json")),"already reviewed or approved")
    reg=registration(registered,registration_pin)
    inv=programs()
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(io.BytesIO(read(archive,reg["archive"]))) as z:
        root=extract(z,Path(tmp).resolve())
        record=acceptance(root,reg,inv)
        batch,custody=settled(z,root/"run",record,reg)
    reference=calculate(batch)
    audit=compare(batch,reference,trainer_totals(batch))
    eq(programs(),inv,"implementation changed")
    eq(registration(registered,registration_pin),reg,"registration changed")
    report=dict(schema="intent-native-review/1",status="PASS_NATIVE_REVIEW",source="native",
                batch=BATCH,contract=CONTRACT,graphModel=old.PARENT,modulesModel=old.CHILD,
                program=TRAINER,archive=reg["archive"],data=audit["data"],gradient=audit["independent"])
    proof=dict(registration=registration_pin,receipt=reg["receipt"],custody=custody,comparison=audit,
               authorized=False,updates=0)
    report.update(trainerGradient=audit["trainerVector"],comparison=pin(encode(proof)))
    publish(out,[("batch.json",batch),("gradient.json",reference[0]),("comparison.json",proof),
                 ("review.json",report)])
    return dict(status=report["status"],review=pin(encode(report)),comparison=pin(encode(proof)),
                bindings=report,authorized=False,steps=0)


if __name__=="__main__":
    z,p,h,o=sys.argv[1:]
    sys.stdout.buffer.write(encode(main(Path(z),Path(p),h,Path(o))))
