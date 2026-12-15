"""Portable replay of pinned, non-updating rehearsal evidence. No native interface."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from calculus import calculate, compare, pin
from export_batch import export_batch, parse, frozen, encode, ROOT, VECTOR_PIN
from g3_reader import TAGS, CONTRACT, distribution, check_evidence, review_game, fields, eq as same_json, require
from readiness import PROGRAM, READER, TRAINER, DLL, programs, fresh, read, inside
from native_review import journal
from reference import strict

HOST="a62a36050c3eb516a9ff825e224ee9bfaba99f4d998c8d4130f48a3b1534b234"
LEARN="e73cace47839a5be32c9fb028cd6c2dadf717b42a965a59ba9b6b02e81baf92b"
BCL="57a044b2df96fb1a915f7e9f65f94639897ebd37fbf317b5285a92cd7fea8fff"
SUMS="c154cf05ada857d20691fcdb756f733daa9c4b9c39c4362e65a9c147b380af34"
HOST_CHECK="fa5d18c3c46c26a81fca03f542d4b5b72f12b227a6811c8c40000db2b4c9395e"
DATA="df9d2257d44d75ab6f3b6649f9c8f0a38da04a415c7a19eaa1962544c246c24e"
ZERO="f06f1d716bcaf7b87ed2c9b233e61179ff905ebcfb70fed0ac41413c63cc8ef1"


def eq(a,b,label):
    if type(a) is bytes or type(b) is bytes:
        require(a==b,label)
    else:
        same_json(a,b,label)


def unpack(src,digest,where,prefix):
    read(src,digest)
    with zipfile.ZipFile(src) as z:
        sums=prefix+"SHA256SUMS"
        if digest==HOST:
            eq(pin(z.read(sums)),SUMS,"host manifest")
        files={}
        for line in z.read(sums).decode().splitlines():
            h,key=line.split("  ",1)
            path=where/inside(key)
            require(key not in files,"duplicate checksum")
            files[key]=h
            path.parent.mkdir(parents=True,exist_ok=True)
            raw=z.read(prefix+key)
            eq(pin(raw),h,"bytes "+key)
            with path.open("xb") as f:
                f.write(raw)
            if key.startswith("dependencies/"):
                eq(read(ROOT/inside(key.split("/",1)[1])),raw,"projected dependency "+key)
            if key.startswith(("g3_learning/","g3_host/")):
                eq(read(ROOT/key),raw,"delivered source "+key)
        eq(sorted(z.namelist()),sorted([prefix+k for k in files]+[sums]),"archive inventory")
    return len(files)


def cli(*args,data=None):
    return subprocess.check_output([sys.executable,"-I","-B","-S",*args],input=data,cwd=ROOT,timeout=180)


def vectors(folder):
    original=cli("intent_batch/vectors.py")
    eq(pin(original),VECTOR_PIN,"public vectors")
    tests=strict(original)["cases"]
    observed=strict(read(folder/"vectors.json"))
    eq(sorted(observed),sorted(tests),"C# coverage")
    errors=[]
    for key,case in tests.items():
        inputs=case["inputs"]
        if "reject" in case:
            try:
                distribution(**inputs)
            except ValueError as exc:
                eq([str(exc),observed[key]["reject"]],[case["reject"]]*2,"rejection reason")
                continue
            raise ValueError("nonempty domain silently accepted")
        expected=distribution(**inputs)
        b=expected.pop("g3")
        for actual in (case,observed[key]):
            fields(actual,"independent action",**expected)
            errors.append(check_evidence(actual["g3"],b))
    return dict(cases=len(tests),error=max(errors))


def recheck(folder,h,stats):
    files=frozen(folder,BCL)
    counts=Counter()
    for case,summary in stats.items():
        args=parse(files,case)
        recs=journal(args["graph"],args["runtime"],args["events"])
        eq(recs,args["records"],"independent ticket lines")
        counts.update(summary["behavior"]["reasons"])
        if case.startswith("samples/"):
            args["records"]=h["fullRecords"][args["tag"]]
            eq(review_game(**args),summary,"full journal")
    eq(dict(counts),dict(open=93,cue=26,greedy=507,forced=190,empty=27),"reason totals")
    eq(dict(counts),h["reasons"],"engineering counts")
    return dict(counts)


def compare_build(host,kit,folder):
    # Optional extended check of a fresh, disabled kit. Build time and polling vary.
    for item in ("draft.json","modules.json","pe-measured.json","live-image/image.json"):
        other=kit/item
        eq(read(host/item),read(other),"rebuild "+item)
    for bundle,local in (("kit",kit/"kit"),("bcl",folder)):
        for path in (host/bundle).rglob("*"):
            if path.is_file():
                eq(read(path),read(local/path.relative_to(host/bundle)),"recreated "+path.name)
    frozen_report=strict(read(host/"check.json"))
    new=strict(read(kit/"check.json"))
    for report in (new,frozen_report):
        report.pop("timing")
        monitor=report.pop("monitor")
        require(monitor["final"]==1 and monitor["polls"]>=1 and monitor["rejections"]==2,"monitor")
    eq(new,frozen_report,"cold build comparison")


def exercise(batch,folder):
    values=[]
    for flags in ((True,False),(False,True),(True,True),(False,False)):
        sample=deepcopy(batch)
        for g in sample["games"]:
            template=int(g["tag"][1:])%4
            if template<2:
                g["terminal"]["win"]=flags[template]
        raw=encode(sample)
        reference=calculate(sample)
        out=cli("g3_learning/learner.py","preflight","-","--sha256",pin(raw),"--detail",data=raw)
        if not values:
            eq(read(folder/"preflight-detail.json"),out,"detail replay")
        measured=strict(out)
        fields(measured,"synthetic rehearsal",status="SYNTHETIC_PREFLIGHT_ONLY",authorized=False,
               trainable=False,source="synthetic",samples=99,denominator=200)
        fields(measured["checkpoint"],"zero",step=0,cursor=None,authorized=False,outputs=[],
               optimizerState=None,program=TRAINER,committed=False)
        audit=compare(sample,reference,measured)
        eq(audit["trainerVector"],measured["gradientSha256"],"exact vector digest")
        eq(audit["trainerClipped"],measured["clippedSha256"],"exact clipped digest")
        values.append(dict(audit,winMultiStall=flags,norm=measured["norm"],clipped=measured["clipFactor"]<1))
    require(0<sum(v["clipped"] for v in values)<4,"clipping coverage")
    return values


def audit(a,b,kit=None,folder=None):
    inv=programs()
    with TemporaryDirectory() as tmp:
        host=Path(tmp).resolve()/"host"
        learning=Path(tmp).resolve()/"learning"
        entries=[unpack(a,HOST,host,"evidence/"),unpack(b,LEARN,learning,"")]
        if kit is not None:
            compare_build(host,kit,folder)
        h=strict(read(host/"check.json",HOST_CHECK))
        transport=h["transport"]
        eq(transport,dict(guards=dict(heldLimit=180,waitLimit=420,lanes=4,resourceReplay=6),
                          package=dict(signed=False,zip=True),
                          transport=dict(acks=25,handRounds=25,sidecars=150,tamper=7,worldProof=False)),
           "long-window rehearsal")
        eq(read(host/"kit/g3-program.json",PROGRAM),encode(inv),"collector program")
        eq(pin(read(host/"live-image/image.json")),inv["image"],"compiled image")
        fields(h,"disabled build",program=PROGRAM,reader=READER,contract=CONTRACT,
               source="synthetic",draft=pin(read(host/"draft.json")),schema="g3-host-offline/1",
               trained=False,grants=0,nativeStarts=0,updates=0,parentDraws=0,approval=None,kitReview=None)
        fields(strict(read(host/"draft.json"))["study"],"draft stays inert",kitReview=None,reader=READER)
        folder=host/"bcl"
        batch,stats=export_batch(folder,BCL)
        raw=encode(batch)
        evidence=learning/"evidence"
        eq(raw,read(evidence/"batch.json",DATA),"frozen BCL projection")
        eq(cli("g3_learning/bcl.py",folder,"--export"),raw,"trainer projection")
        eq(cli("g3_learning/learner.py","identity"),read(evidence/"identity.json"),"identity")
        counts=recheck(folder,h,stats)
        cmd=["g3_learning/learner.py","preflight",evidence/"batch.json","--sha256",DATA]
        first=cli(*cmd)
        eq(first,read(evidence/"preflight.json",ZERO),"zero step")
        eq(first,cli(*cmd,"--resume-report",evidence/"preflight.json","--report-sha256",ZERO),"restore")
        eq(first,read(evidence/"zero-resume.json"),"archived restore")
        return dict(status="OFFLINE_READY_ONLY",contract=CONTRACT,reader=READER,program=PROGRAM,
                    trainer=TRAINER,host=HOST,learning=LEARN,checksums=entries,vectors=vectors(folder),
                    reasons=counts,transport=transport,allGroups=h["bcl"],data=DATA,zero=ZERO,
                    primaryDecisions=sum(stats["samples/"+k]["behavior"]["decisions"] for k in TAGS),
                    comparisons=exercise(batch,evidence),approved=False,nativeStarts=0,updates=0)


if __name__=="__main__":
    require(len(sys.argv) in (3,5),"HOST_ZIP LEARNING_ZIP [DISABLED_KIT BCL_DIR]")
    sys.stdout.buffer.write(encode(audit(*(Path(x).resolve() for x in sys.argv[1:]))))
