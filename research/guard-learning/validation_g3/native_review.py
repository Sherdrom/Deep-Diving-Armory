"""Future sealed evidence only. No game entry, approval issuer, optimizer or synthetic fallback."""
from hashlib import sha256
import shutil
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
from calculus import calculate_stream, compare_digest, pin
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


def digest_file(path):
    require(path.is_file() and path.resolve()==path,"untrusted file")
    with path.open("rb") as f:
        digest=sha256()
        for chunk in iter(lambda:f.read(1024*1024),b""):
            digest.update(chunk)
    return digest.hexdigest()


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
        with z.open(f) as src, target.open("xb") as stream:
            shutil.copyfileobj(src,stream,1024*1024)
        files[name[9:]]=digest_file(target)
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
           engineStarts=4,games=100,seeds=[27255]*25,delay=4,retries=0,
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
    eq(sorted(record["arms"]),list("abcd"),"arms")
    # Only the externally reviewed, request-bound, byte-identical readback can execute.
    script=read(root/"verify.py",reg["verifier"])
    require(script==read(t/"pending/source/verify.py"),"unreviewed unpacker")
    verified=subprocess.check_output([sys.executable,"-I","-B","-S","verify.py","native","run",
                                      reg["request"],reg["approval"]],cwd=root,timeout=5400)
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
    events,raw=ev,rt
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


def split_rows(path, key, ordered, expected):
    """Require monotone episode blocks. Empty runtime sections are permitted."""
    digest=sha256()
    it=iter(ordered)
    current=next(it)
    group=[]
    with path.open("rb") as stream:
        for raw in stream:
            digest.update(raw)
            row=strict(raw)
            name=row[key]
            if key=="game" and name=="":
                continue  # process records were checked by the signed reader
            while current!=name:
                yield group
                group=[]
                current=next(it,None)
                require(current is not None,"out-of-order or unknown episode")
            group.append(row)
    eq(digest.hexdigest(),expected,"complete stream")
    yield group
    for _ in it:
        yield []


def clocks(window,wave,lanes):
    """Queue time includes waiting for other slots. Post-exit replay has a separate budget."""
    begin,end=wave["begin"],wave["end"]
    require(window["begin"]<=begin<end==window["end"] and end-window["begin"]<6000
            and end-begin<5400 and 0<=window["reviewed"]-end<5400,"window deadlines")
    intervals=[]
    require(len(lanes)==4 and all(len(l)==25 for l in lanes),"gate count")
    for rows in lanes:
        last=begin
        for r in rows:
            a,b,c,d=(r[k] for k in ("begin","acquired","reviewed","sent"))
            require(last<=a<=b<=c<=d<=end and d-a<420 and c-b<180,"gate deadlines")
            intervals.append((b,c))
            last=d
    intervals.sort()
    require(all(x[1]<=y[0] for x,y in zip(intervals,intervals[1:])),"overlapping serial reviews")


def settled(z,t,record,reviewed):
    wave=strict(read(t/"wave-a-b-c-d/signed.json"))
    require(len(wave["members"])==4 and len(wave["launchGap"])==3,"workers")
    clocks(strict(read(t/"window.json")),wave,
           [[strict(read(t/"output"/lane/f"release{i}.json")) for i in range(25)] for lane in "abcd"])
    previous=None
    for idx,lane in enumerate("abcd"):
        data=t/"output"/lane
        check=trace.custody(z,"evidence/run/output/"+lane+"/")
        fields(strict(read(data/"result.json")),"worker",pid=check["pid"],exit=0,status="PASS",
               deleted=True,authorized=False,updates=0)
        rounds=record["arms"][lane]["rounds"]
        jobs=strict(read(data/"jobs.json"))
        eq([r["intent"]["game"] for r in rounds],[j["episode"] for j in jobs],"game order")
        created=strict(read(data/"created.json"))
        fields(created,"dispatch",pid=check["pid"],name=lane,job=jobs[0]["episode"],scope="wave-a-b-c-d")
        member=wave["members"][idx]
        fields(member,"wave member",pid=check["pid"],status="PASS",jobs=25)
        if previous is not None:
            peer=strict(read(t/f"wave-a-b-c-d/peer{idx}.json"))
            fields(peer,"preceding process",source=previous,recipient=created["job"])
            fields(peer["sample"],"peer isolation",pid=previous["pid"],code=0,ip=0,children=0)
            gap=created["at"]-previous["at"]
            require(previous["at"]+4<=peer["sample"]["at"]<=created["at"] and
                    abs(gap-wave["launchGap"][idx-1])<1e-7,"stagger")
        previous=created
        raw=record["arms"][lane]["raw"]
        order=[j["episode"] for j in jobs]
        require(len(order)==25 and len(set(order))==25,"incomplete or duplicate lane")
        ev,rt=[split_rows(data/"capture"/name,key,order,raw[name])
               for name,key in (("events.jsonl","game"),("runtime.jsonl","episode"))]
        details=[]
        for i,summary in enumerate(rounds):
            row,proof=game_rows(t,lane,i,summary,next(ev),next(rt))
            proof.update(behavior=summary["intent"]["review"]["behavior"])
            details.append(proof)
            if i%5==4:
                print("Reconstructed through",lane+str(i),file=sys.stderr,flush=True)
            yield row
        require(next(ev,None) is None and next(rt,None) is None,"trailing episode")
        eq(sum(v["firstEnd"] for v in details),member["frames"],"worker frames")
        reviewed[lane]=dict(check,rounds=details)
    require(len({item["pid"] for item in reviewed.values()})==4,"distinct workers")


def trainer_totals(path,digest,archive):
    # Pinned arithmetic only. This process has no step or publication request.
    command="""import sys
sys.path.insert(0,str(__import__('pathlib').Path.cwd()))
from g3_learning import learner as l
result=l.measure_file(sys.argv[1],sys.argv[2],archive_sha256=sys.argv[3])
sys.stdout.buffer.write(l.c.encode(result))
"""
    return strict(subprocess.check_output([sys.executable,"-I","-B","-S","-c",command,path,digest,archive],
                                          cwd=ROOT,timeout=5400))


def publish(out,files):
    # Single exclusive path. Interrupted publications stay blocked. review.json goes last.
    out.mkdir(mode=0o700)
    for name,value in files:
        with (out/name).open("xb") as f:
            if isinstance(value,Path):
                with value.open("rb") as source:
                    shutil.copyfileobj(source,f,1024*1024)
            else:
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
    eq(digest_file(archive),reg["archive"],"external archive")
    custody={}
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(archive) as z:
        root=extract(z,Path(tmp).resolve())
        record=acceptance(root,reg,inv)
        packet=Path(tmp).resolve()/"batch.json"
        header=dict(schema="intent-batch/1",batch=BATCH,contract=CONTRACT,graphModel=old.PARENT,
                    modulesModel=old.CHILD,source="native",archive=reg["archive"])
        with packet.open("xb") as f:
            reference=calculate_stream(header,settled(z,root/"run",record,custody),f)
        digest=digest_file(packet)
        totals=trainer_totals(packet,digest,reg["archive"])
        audit=compare_digest(digest,reference,totals)
        eq(audit["samples"],sum(r["behavior"]["draws"] for c in custody.values() for r in c["rounds"]),
           "sampled decisions")
        eq(programs(),inv,"implementation changed")
        eq(registration(registered,registration_pin),reg,"registration changed")
        eq(digest_file(archive),reg["archive"],"archive changed")
        return finish(packet,out,reference,audit,reg,registration_pin,custody)


def finish(packet,out,reference,audit,reg,registration_pin,custody):
    report=dict(schema="intent-native-review/1",status="PASS_NATIVE_REVIEW",source="native",
                batch=BATCH,contract=CONTRACT,graphModel=old.PARENT,modulesModel=old.CHILD,
                program=TRAINER,archive=reg["archive"],data=audit["data"],gradient=audit["independent"])
    proof=dict(registration=registration_pin,receipt=reg["receipt"],custody=custody,comparison=audit,
               authorized=False,updates=0)
    report.update(trainerGradient=audit["trainerVector"],comparison=pin(encode(proof)))
    publish(out,[("batch.json",packet),("gradient.json",reference[0]),("comparison.json",proof),
                 ("review.json",report)])
    return dict(status=report["status"],review=pin(encode(report)),comparison=pin(encode(proof)),
                bindings=report,authorized=False,steps=0)


if __name__=="__main__":
    z,p,h,o=sys.argv[1:]
    sys.stdout.buffer.write(encode(main(Path(z),Path(p),h,Path(o))))
