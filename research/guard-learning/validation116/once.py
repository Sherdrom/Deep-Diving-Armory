"""One fixed private workspace, one signed binding, one exclusive claim. Not a general trainer."""
import os
from pathlib import Path
import subprocess
import sys
import traceback

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import evidence as e
import review as r

# A copy of the result cannot be used as a new working directory.
RUN=Path("/private/tmp/team-feedback-116V-cQUVwmb9")
WORK=Path("/private/tmp/whole-native-116V-cQUVwmb9")
SRC=WORK/e.NAME
PHASE="init"


def put(name,value):
    with (RUN/name).open("xb") as stream:
        stream.write(e.enc(value))
        stream.flush()
        os.fsync(stream.fileno())


def prepare():
    RUN.mkdir(mode=0o700)
    (RUN/"code").mkdir()
    for k in r.NAMES:
        (RUN/"code"/k).write_bytes((HERE/k).read_bytes())
    (RUN/"checks.json").write_bytes((WORK/"checks.json").read_bytes())
    (RUN/"verify.sh").write_text('#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\nexec python3 -I -B code/review.py verify\n')
    with e.archive(SRC) as z:
        e.parent(e.Evidence(z,e.NAME).obj("state.json"))
    plan=dict(schema="native-step-plan/116-V.1",
        source=dict(base=e.BASE,archive=e.SOURCE,reader=e.VZIP,core=e.v.ZV,policy110=e.c.ZIP110,
                    grants=[e.GRANT],pins=e.FILES),
        code={n:r.filepin(RUN/"code"/n) for n in r.NAMES},shell=r.filepin(RUN/"verify.sh"),
        preflight=r.filepin(RUN/"checks.json"),episode=e.KEY,terminal="107/at90-single-life/1",
        rules=["pre-stage placement separately verified","in-memory SB home only","no self grants",
               "validate handoff, ids, streams, single life, first endpoint and all consumed tickets",
               "44 fresh multi-choice terms; 43 uncensored and 42 deliveries are diagnostics",
               "reward=-1 once times the sum, denominator=1, 52-digit Jacobian before update",
               "step 8 to 9; seed 110; momentum ascent, unchanged base; no other update",
               "reload and check each dimension against the locked gradient; stop on first mismatch",
               "fixed legal sets only for probability diagnostics, no resampling or new games"],
        budget=dict(nativeStored=1,preflightFixtures=2,negative=22,audit=1,update=1,
                    readOnlyReview=1,newGames=0),clock=[160,204],optimizer=e.OPT,
        tolerance=r.TOL,behaviorTolerance=2e-12,firstError="STOP",reuse="deny")
    put("design.json",plan)
    r.design(RUN,e.digest(plan))
    print(e.digest(plan))


def step(pin,lockpin):
    global PHASE
    PHASE="claim"
    # Exclusive per-workspace fence, consumed before any training modules load.
    try:
        put("claim.json",dict(design=pin,lock=lockpin,source=e.SOURCE,grant=e.GRANT,requested=1))
    except FileExistsError:
        return "ALREADY_CONSUMED"
    PHASE="load-approved"
    e.need(Path.cwd().resolve()==SRC and HERE==RUN/"code" and
           r.filepin(RUN/"audit-lock.json")==lockpin,"step","cwd-or-lock")
    audit=r.lockproof(RUN,pin)
    with e.archive(SRC) as z:
        f=e.Evidence(z,e.NAME)
        b,_=e.identity(f,None)
        e.need(e.digest(audit)==r.filepin(RUN/"independent.json") and
               audit["archive"]==e.SOURCE and audit["record"]==e.RECORD and audit["grant"]==e.GRANT
               and audit["state"]==e.STATE and audit["model"]==e.MODEL,"update","audit")
    sys.path.insert(0,str(SRC/"policy113"))
    import whole
    import admission
    for module,name in ((whole,"policy113/whole.py"),(admission,"policy113/admission.py"),
                        (whole.h,"policy110/head.py")):
        e.need(Path(module.__file__)==SRC/name and r.filepin(SRC/name)==e.FILES[name],name,"module")
    e.need(admission.AUTHORIZED==frozenset() and "life" not in sys.modules,"admission","not-empty")
    cp=r.read(SRC/"state.json")
    e.parent(cp)
    manifest=r.read(SRC/"bindings.json")
    e.eq(manifest,b["grant"],"manifest","bytes")
    anchor=whole.Anchor(state=e.STATE,policy=e.MODEL,start=160)
    PHASE="native-update"
    # External constant only, for this call in this isolated child only.
    admission.AUTHORIZED=frozenset({e.GRANT})
    try:
        result=whole.update(cp,anchor,manifest,source="native",expected=e.GRANT)
    finally:
        admission.AUTHORIZED=frozenset()
    PHASE="save"
    e.need(Path(sys.modules["life"].__file__)==SRC/"probe113/life.py","life","dependency")
    state=result.pop("state")
    put("model-9.json",state["model"])
    put("state-9.json",state)
    put("optimizer-proof.json",dict(result,binding=dict(archive=e.SOURCE,grant=e.GRANT,record=e.RECORD,
               receipt=e.RECEIPT,game=e.KEY,anchor=e.STATE,policy=e.MODEL,source="native",
               next=204,step=9,independent=e.digest(audit))))
    with e.archive(SRC):
        pass
    e.need(not admission.AUTHORIZED,"authorization","not-restored")
    put("once.json",dict(grant=e.GRANT,updates=1,source="native",policy=e.digest(state["model"]),
        checkpoint=e.digest(state),originalUnchanged=True,permissionRestored=True))
    return "UPDATED"


def reload_and_check(pin):
    # New process; use the pinned 110 serializer/restore only, no admission or update.
    sys.addaudithook(r.readonly)
    with e.archive(SRC):
        pass
    import types
    h=types.ModuleType("frozen110_restore")
    h.__file__=str(SRC/"policy110/head.py")
    body=Path(h.__file__).read_bytes()
    e.need(e.sha(body)==e.FILES["policy110/head.py"],"restore","head")
    exec(compile(body,"policy110/head.py","exec"),h.__dict__)
    state=h.restore(h.read(RUN/"state-9.json"),r.filepin(RUN/"state-9.json"))
    e.eq(h.read(RUN/"model-9.json"),state["model"],"reload","export")
    res=r.replay(RUN,pin)
    a=r.read(RUN/"independent.json")
    raw=r.read(SRC/"episode.json")["requests"]
    e.need(len(raw)==len(a["terms"])==len(res["behavior"]["rows"])==44,"reload","rows")
    for q,t,d in zip(raw,a["terms"],res["behavior"]["rows"]):
        xs=[x["values"] for x in q["packet"]["rows"]]
        e.need(e.digest(xs)==t["matrix"] and e.digest(q["mask"])==t["mask"],"reload","binding")
        _,pr,_,_=h.forward(state["model"],xs,q["mask"])
        e.need(h.digest(pr)==d["distribution"],"reload","probabilities")
    sys.stdout.buffer.write(e.enc(res))


def child(args):
    global PHASE
    proc=subprocess.run([sys.executable,"-I","-B",str(HERE/"once.py")]+args,
                        cwd=SRC,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if proc.returncode or proc.stderr:
        data=proc.stderr.decode(errors="replace").splitlines()
        # Store the first failure with anonymized source locations only.
        put("child-error.json",dict(phase=PHASE,exit=proc.returncode,stderrSha=e.sha(proc.stderr),
            lines=[s.replace(str(Path.home()),"$HOME").replace(str(WORK),"$WORK")[:400] for s in data[-12:]]))
        raise RuntimeError("child failed")
    return proc.stdout


def run(pin):
    global PHASE
    if (RUN/"receipt.json").exists() or (RUN/"audit-lock.json").exists():
        raise SystemExit("closed")
    with (WORK/"formal.lock").open("xb") as lock:
        lock.write(e.enc(dict(design=pin)))
    try:
        PHASE="precommit"
        r.design(RUN,pin)
        with e.archive(SRC) as z:
            PHASE="independent"
            e.parent(e.Evidence(z,e.NAME).obj("state.json"))
            audit=e.audit(z)
        put("independent.json",audit)
        put("audit-lock.json",dict(design=pin,grant=e.GRANT,independent=e.digest(audit),
               gradient=e.digest(audit["gradient"]),record=e.RECORD,eligible=True))
        r.lockproof(RUN,pin)
        lockpin=r.filepin(RUN/"audit-lock.json")
        PHASE="worker"
        e.need(child(["claimed-step",pin,lockpin])==b"UPDATED\n","step","return")
        PHASE="reentry"
        files=("model-9.json","state-9.json","claim.json","once.json","optimizer-proof.json")
        before=[r.filepin(RUN/k) for k in files]
        e.need(child(["claimed-step",pin,lockpin])==b"ALREADY_CONSUMED\n" and
               before==[r.filepin(RUN/k) for k in files],"claim","duplicate")
        put("reentry.json",dict(status="ALREADY_CONSUMED",calls=0,model=before[0],checkpoint=before[1]))
        PHASE="reload-and-readonly"
        report=e.load(child(["reload",pin]),"recheck")
        put("recheck.json",report)
        PHASE="sign"
        answer=r.receipt(RUN,pin,report)
    except Exception as err:
        detail=str(err).replace(str(Path.home()),"$HOME").replace(str(WORK),"$WORK")[:500]
        frames=[dict(file=Path(x.filename).name,line=x.lineno,method=x.name)
                for x in traceback.extract_tb(err.__traceback__)]
        put("first-error.json",dict(phase=PHASE,error=type(err).__name__,detail=detail,frames=frames,
            archive=e.SOURCE,reviewedGrant=e.GRANT))
        answer=dict(status="STOP",phase=PHASE,design=pin,source=e.SOURCE,
                    files={str(p.relative_to(RUN)):r.filepin(p) for p in sorted(RUN.rglob("*")) if p.is_file()})
    put("receipt.json",answer)
    print(answer["status"],r.filepin(RUN/"receipt.json"))


if __name__=="__main__":
    e.need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,"flags","isolation")
    mode,*args=sys.argv[1:]
    if mode=="seal":
        prepare()
    else:
        e.need(HERE==RUN/"code" and (WORK/"checks.json").exists(),"workspace","foreign")
        if mode=="formal":
            run(*args)
        elif mode=="claimed-step":
            e.need((WORK/"formal.lock").exists(),"step","no-preseal")
            print(step(*args))
        elif mode=="reload":
            reload_and_check(*args)
        else:
            raise SystemExit(2)

