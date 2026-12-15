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

HOST="69c5545854380fef59eb3df06b1dbf97cc56c351be9a480002e367bb20add377"
LEARN="b06add0de12ff28643e47e5286f42b4ace23367de949043f12024395fec10613"
BCL="8122346219f3d172660a4b13530c7e4f8a735dc19b90c0e09837ed0058bbd39a"
H_RECEIPT="ec8305a2d63a6ee6a682a4b3a724569597903a40ce9637f23e5ab7ef8c489736"
DATA="53a1a6e2110557927b72ff5ad98fa0e0615cba7fcf389b72ab9f37d05e5c9054"
ZERO="d99c15e929d0930c74dfb600d7698e2914d8c4e2fa8a851a4272e7489caece9f"


def eq(a,b,label):
    if type(a) is bytes or type(b) is bytes:
        require(a==b,label)
    else:
        same_json(a,b,label)


def unpack(src,digest,where,prefix):
    read(src,digest)
    with zipfile.ZipFile(src) as z:
        sums=prefix+"SHA256SUMS"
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
    eq(dict(counts),dict(open=16,cue=8,greedy=72,forced=52,empty=4),"reason totals")
    eq(dict(counts),h["reasons"],"engineering counts")
    return dict(counts)


def compare_build(host,kit,folder):
    # Optional extended check of a fresh, disabled kit. Build time and polling vary.
    for item in ("draft.json","modules.json","pe-measured.json","image.json"):
        other=kit/("live-image/image.json" if item=="image.json" else item)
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
        for g,b in zip(sample["games"],flags):
            g["terminal"]["win"]=b
        raw=encode(sample)
        reference=calculate(sample)
        out=cli("g3_learning/learner.py","preflight","-","--sha256",pin(raw),"--detail",data=raw)
        if not values:
            eq(read(folder/"preflight-detail.json"),out,"detail replay")
        measured=strict(out)
        fields(measured,"synthetic rehearsal",status="SYNTHETIC_PREFLIGHT_ONLY",authorized=False,
               trainable=False,source="synthetic",samples=4,denominator=8)
        fields(measured["checkpoint"],"zero",step=0,cursor=None,authorized=False,outputs=[],
               optimizerState=None,program=TRAINER,committed=False)
        audit=compare(sample,reference,measured)
        eq(audit["trainerVector"],measured["gradientSha256"],"exact vector digest")
        eq(audit["trainerClipped"],measured["clippedSha256"],"exact clipped digest")
        values.append(dict(audit,winFirstTwo=flags,norm=measured["norm"],clipped=measured["clipFactor"]<1))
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
        h=strict(read(host/"check.json"))
        eq(read(host/"program.json",PROGRAM),encode(inv),"collector program")
        r=strict(read(host/"receipt.json",H_RECEIPT))
        fields(r,"disabled build",program=PROGRAM,reader=READER,contract=CONTRACT,dda=DLL,
               source="synthetic",check=pin(read(host/"check.json")),status="PASS_OFFLINE_ONLY",
               exporter=pin(read(ROOT/"validation_g3/export_batch.py")),syntheticExport=DATA,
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
                    reasons=counts,allGroups=h["bcl"],data=DATA,zero=ZERO,
                    primaryDecisions=sum(stats["samples/"+k]["behavior"]["decisions"] for k in TAGS),
                    comparisons=exercise(batch,evidence),approved=False,nativeStarts=0,updates=0)


if __name__=="__main__":
    require(len(sys.argv) in (3,5),"HOST_ZIP LEARNING_ZIP [DISABLED_KIT BCL_DIR]")
    sys.stdout.buffer.write(encode(audit(*(Path(x).resolve() for x in sys.argv[1:]))))
