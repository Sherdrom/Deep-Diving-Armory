"""Build immutable offline audit or read it back via the inverse projection."""
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from basis import BASE,ORIGINALS,VERSION,need,sha,digest,enc,parse,load,readonly,TOL
import subprocess
import traceback

FILES="README.md basis.py prefix.py reverse.py cases.py audit.py verify.sh".split()
ROOT=HERE.parent


def get(name):
    return parse((ROOT/name).read_bytes())


def put(name,value):
    with (ROOT/name).open("xb") as f:f.write(enc(value))


def child(op,payload=b""):
    result=subprocess.run([sys.executable,"-I","-B",str(HERE/"audit.py"),op],
                          input=payload,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.decode()[-1200:].replace(str(HERE),"<code>").replace(str(Path.home()),"<home>"))
    return parse(result.stdout)


def fixtures():
    from cases import manual
    a,b=manual()
    independent=child("check-examples",enc(a))
    need(len(a)+len(b)<=24 and independent=={k:r["decision"]["verdict"] for k,r in a.items()},"examples")
    return dict(positive={k:dict(verified=independent[k],result=digest(r)) for k,r in a.items()},
                rejected=b,handwritten=True)


def plan():
    code={}
    for name in FILES:
        v=(HERE/name).read_bytes()
        need(v.endswith(b"\n") and not v.endswith(b"\n\n"),"newline",name)
        code[name]=sha(v)
    return dict(version=VERSION,base=BASE,inputs=ORIGINALS,code=code,tests=digest(get("fixtures.json")),
                budget=dict(pairs=1,examples=20,primary=1,inverse=1,engine=0,training=0),
                policy="first same-frame same-seat native goal difference in observed call order",
                stop="first validation discrepancy",scoreError=TOL,prefix="exact serialized local frames and values",
                limits="recorded equality cannot certify engine RNG equivalence")


def review():
    seal=get("design.json")
    need(plan()==seal and get("once.json")==dict(seal=digest(seal)),"seal")
    if (ROOT/"receipt.json").exists() and get("receipt.json")["status"]=="STOP":
        saved=get("receipt.json")
        need(saved["seal"]==digest(seal) and saved["first"],"failure")
        return saved
    from reverse import verify
    need("prefix" not in sys.modules,"independent")
    pair,evidence=load()
    body=get("prefix.json")
    need(evidence==body["bindings"],"identity")
    r=body["comparison"]
    verdict=verify(pair,r)
    event=r["fork"]
    first=None if not event else dict(keys=[[x["s"],x["t"],x["n"],x["req"],x["idx"],x["goal"]]
                                 for x in event["split"]],legal=event["sameLegal"],six=event["sameSix"],
                                 saltOrder=event["oppositeMarginsWithCommonBase"])
    return dict(status="AUDIT_MATCH",version=VERSION,seal=digest(seal),result=digest(body),
                strict=verdict,first=first,layers=len(r["layers"]),observedPairs=1,
                previous=["PARTIAL","AUDIT_MATCH"],training=False,replay=False,authorized=False)


def once():
    seal=get("design.json")
    put("once.json",dict(seal=digest(seal)))
    stage="binding"
    try:
        need(plan()==seal,"source")
        pair,evidence=load()
        stage="direct"
        from prefix import run
        put("prefix.json",dict(bindings=evidence,comparison=run(pair)))
        stage="independent"
        receipt=child("verify")
    except Exception as ex:
        receipt=dict(status="STOP",seal=digest(seal),first=str(ex)[:1450],stage=stage,
                     reason=type(ex).__name__,where=[[Path(f.filename).name,f.lineno] for f in
                        traceback.extract_tb(ex.__traceback__)])
    put("receipt.json",receipt)
    print(receipt["status"],digest(receipt))
    if receipt["status"]=="STOP":raise SystemExit(1)


if __name__=="__main__":
    op,=sys.argv[1:]
    if op in ("verify","check-examples"):
        sys.addaudithook(readonly)
        if op=="check-examples":
            from cases import inputs
            from reverse import verify
            ans={k:verify(inputs(k),v) for k,v in parse(sys.stdin.buffer.read()).items()}
        else:
            ans=review()
        sys.stdout.buffer.write(enc(ans))
    else:
        need(HERE.name=="code" and ROOT.name.startswith("prefix-124V-"),"out-of-tree")
        if op=="examples":put("fixtures.json",fixtures())
        elif op=="seal":put("design.json",plan())
        elif op=="main":once()
        else:raise SystemExit("use verify")
