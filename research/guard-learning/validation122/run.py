"""Resident boundary V1. No network, gameplay, simulator, optimizer or deployment."""
import sys
from pathlib import Path
import subprocess
import traceback
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from intake import BASE, PINS, Reject, guard, sha, pin, enc, parse, eq, need, frozen
from boundary import audit
from reverse import compare
from cases import exercise, BAD


FILES="README.md boundary.py cases.py intake.py phases.py reverse.py run.py verify.sh".split()


def write(path,value):
    with path.open("xb") as f:
        f.write(enc(value))


def plan():
    return dict(schema="resident-122V/1",baseline=BASE,archives=PINS,
        source={k:sha((HERE/k).read_bytes()) for k in FILES},
        limits=dict(archives=2,formalEpisodes=[2,1],fixtures=4+len(BAD),main=1,independent=1,
                    launches=0,newEpisodes=0,updates=0),
        oldStatus=["PARTIAL","STOP"],launch=False,training=False,
        main="Both chronologies, ownership, scoped clocks, endpoints, final residue evidence and ticket reverse joins must agree. All expected rejections by reason.",
        resource="Independent gate. 108 tracked survivors fail reclaim. 121 no tracking is unknown.",
        toleranceSeconds=dict(round=.015,physics=1e-5,globalClock=1e-7),
        fixtureRejects=dict(BAD),failure="first difference; never retry")


def suite():
    good,bad=exercise()
    return dict(good={k:dict(digest=pin(b),report=r) for k,(b,r) in good.items()},bad=bad)


def child(mode,obj=None):
    cmd=[sys.executable,"-I","-B",str(HERE/"run.py"),mode]
    p=subprocess.run(cmd,input=enc(obj) if obj is not None else b"",capture_output=True)
    if p.returncode:
        raise RuntimeError(p.stderr.decode()[-1000:])
    return parse(p.stdout)


def fixture_check(x):
    good,bad=exercise()
    eq(x["bad"],bad,"rejections","cases")
    eq(sorted(x["good"]),sorted(good),"positives","cases")
    for k,(b,r) in good.items():
        eq(x["good"][k],dict(digest=pin(b),report=r),"replayed-case",k)
        compare(b,x["good"][k]["report"])
    return dict(positive=len(good),negative=len(bad),digest=pin(x))


def receipt(root):
    design=parse((root/"plan.json").read_bytes())
    eq(design,plan(),"source","plan")
    tests=fixture_check(parse((root/"cases.json").read_bytes()))
    results=[]
    for i,s in enumerate(("108-formal","121-N")):
        b,src=frozen(i)
        result=parse((root/(s+".json")).read_bytes())
        eq(src,result["provenance"],"provenance",s)
        eq(result["binding"],pin(b),"binding",s)
        r=result["ledger"]
        h=compare(b,r)
        games=r["games"]
        need(len(games)==design["limits"]["formalEpisodes"][i],"episode-budget",s)
        summaries=[]
        for g in games:
            def total(k):
                return sum(q[k] for q in g["seats"].values())
            summaries.append(dict(episode=g["episode"],end=g["end"],fresh=total("fresh"),cached=total("cached"),
              callbacks=total("callbacks"),issued=total("issued"),closed=total("closed"),delivered=total("delivered"),
              openAtEnd=g["openAtEnd"],pendingBefore=g["pendingBefore"],postEvents=g["postEvents"],
              weakAlive=g["weakAlive"],weakTracked=g["weakTracked"]))
        gate="unknown"
        if b["tracking"]=="six-per-game":
            gate="retained" if any(q["weakAlive"] or any(q["weakAtLoaded"]) for q in games) else "not-observed"
        results.append(dict(source=s,original=design["oldStatus"][i],ledger=h,artifact=pin(result),resource=gate,
                         withinProcessBoundaries=len(games)-1,pid=b["pid"],games=summaries))
    return dict(schema="resident-audit-receipt/1",status="PASS_EVIDENCE_ONLY",plan=pin(design),
                results=results,fixtures=tests,acceptedEpisodes=0,engineering122=None)


def main(root):
    # Plan and lock predate any reading of the two recordings by the main algorithm.
    eq(parse((root/"plan.json").read_bytes()),plan(),"seal","source")
    write(root/"attempt.lock",dict(plan=pin(plan()),budget=1))
    stage="fixture-lock"
    try:
        tests=parse((root/"cases.json").read_bytes())
        eq(pin(tests),parse((root/"precheck.json").read_bytes())["digest"],"case-seal",stage)
        for i,s in enumerate(("108-formal","121-N")):
            stage=s+" source"
            b,src=frozen(i)
            stage=s+" ledger"
            h=pin(b)
            ledger=audit(b,h)
            write(root/(s+".json"),dict(provenance=src,binding=h,ledger=ledger))
        stage="reverse"
        outcome=child("independent")
        write(root/"receipt.json",outcome)
        print(enc(outcome).decode(),end="")
    except Exception as exc:
        report=dict(status="STOP",stage=stage,error=type(exc).__name__,
                    reason=str(exc).replace(str(HERE),"<code>").replace(str(Path.home()),"$HOME")[:1100],
                    stack=[[Path(z.filename).name,z.lineno,z.name] for z in traceback.extract_tb(exc.__traceback__)])
        write(root/"first-difference.json",report)
        print(enc(report).decode())
        raise


def run():
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,"use -I -B")
    mode,=sys.argv[1:]
    root=HERE.parent
    if mode in ("independent","fixture-reader"):
        sys.addaudithook(guard)
        if mode=="independent":
            eq(parse((root/"attempt.lock").read_bytes()),dict(plan=pin(plan()),budget=1),"lock","verify")
            value=receipt(root)
            eq(value["fixtures"],parse((root/"precheck.json").read_bytes()),"fixture-proof","precheck")
        else:
            value=fixture_check(parse(sys.stdin.buffer.read()))
        sys.stdout.buffer.write(enc(value))
    elif mode=="precheck":
        need(not (root/"plan.json").exists(),"already-sealed")
        record=suite()
        verdict=child("fixture-reader",record)
        write(root/"cases.json",record)
        write(root/"precheck.json",verdict)
        print(verdict)
    elif mode=="seal":
        need((root/"precheck.json").is_file() and HERE.name=="code","archive-only")
        for name in FILES:
            body=(HERE/name).read_bytes()
            need(body.endswith(b"\n") and not body.endswith(b"\n\n"),"line-end",name)
        write(root/"plan.json",plan())
        print(pin(plan()))
    elif mode=="main":
        need(HERE.name=="code","archive-only")
        main(root)
    else:
        need(False,"mode")


if __name__=="__main__":
    run()
