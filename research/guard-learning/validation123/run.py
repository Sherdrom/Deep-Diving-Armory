"""123-V offline entry. No game, native program, optimizer or training permission."""
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from origin import BASE,ZIP,FREEZE,RECEIPT,check,eq,encode,parse,pin,sha,read_only,load,host,shape
import subprocess
import traceback

ROOT=HERE.parent
FILES="origin.py life.py trace.py boundary.py cross.py cases.py run.py README.md verify.sh".split()
PIN="9f2705f2c18442f9ea9bb1863ee8d10704f27c4cbea11db5c8f1375ee523b7b0"


def put(name,data):
    with (ROOT/name).open("xb") as f:
        f.write(encode(data))


def get(name):
    return parse((ROOT/name).read_bytes())


def source():
    b,p,x=load()
    eq(pin(p),PIN,"origin")
    shape(b)
    return b,p,host(p,x)


def stream(b):
    import boundary
    return boundary.inspect(b,pin(b))


def inverse(b,report):
    import cross
    return cross.compare(b,report)


def child(kind,data=b""):
    run=subprocess.run([sys.executable,"-I","-B",str(HERE/"run.py"),kind],
                       input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False)
    if run.returncode!=0:
        err=run.stderr.decode().replace(str(HERE),"<code>").replace(str(Path.home()),"<home>")
        raise RuntimeError(err[-1600:])
    return parse(run.stdout)


def preflight():
    import cases
    _,proof,_=source()
    eq(proof,get("origin.json"),"preflight-origin")
    tested=cases.manual()
    negatives=cases.errors(tested[0]["tape"])
    hashes=child("cases-back",encode(tested))
    eq(hashes,[pin(x["report"]) for x in tested],"fixture-difference")
    check(len(negatives)+len(tested)<=32,"fixture-budget")
    return dict(positives=[dict(name=x["name"],tape=pin(x["tape"]),agreed=h) for h,x in zip(hashes,tested)],
                rejected=negatives,scope="handwritten only",shape="shapes-only/1",
                development=["switch-seat originally also violated death cutoff. Isolated the seat error in toy-A."],
                envelope=PIN)


def design():
    files={}
    for k in FILES:
        v=(HERE/k).read_bytes()
        check(v.endswith(b"\n") and not v.endswith(b"\n\n"),"trailing",k)
        files[k]=sha(v)
    test=get("precheck.json")
    check(len(test["positives"])==4 and len(test["rejected"])==28 and test["envelope"]==PIN,"tests")
    return dict(schema="two-epochs/123-V",base=BASE,source=ZIP,original=RECEIPT,freeze=FREEZE,
                inputs=PIN,files=files,precheck=pin(test),nativeRuns=0,records=2,fixtures=32,
                passes=["forward once","new process read-only reverse once"],updates=0,firstDifference="STOP",
                criteria=["deployed jobs and raw gates","episode-local active state and clocks",
                          "closure inversion and previous visibility","identity then death then references",
                          "107 first endpoint from live rows plus prior death events",
                          "zero active counts and detached bridge","weak survival only vetoes resource gate"],
                weakOrder=["session","world","mainSub","h0","h1","entrant"],
                artifacts=["origin.json","precheck.json","design.json","once.json","forward.json","receipt.json"])


def audit(plan):
    eq(plan,design(),"seal")
    eq(get("once.json"),dict(plan=pin(plan),max=1),"exclusive")
    b,p,w=source()
    eq(p,get("origin.json"),"provenance")
    a=get("forward.json")
    eq(a["record"],pin(b),"record")
    eq(a["host"],w,"watch")
    digest=inverse(b,a["facts"])
    facts=a["facts"]
    compact=[]
    for game in facts["games"]:
        life=game["life"]
        tally={s:{k:q[k] for k in "calls fresh candidates cached sent closed valid callbacks received".split()}
               for s,q in game["ledger"].items()}
        compact.append(dict(game=game["episode"],seats=tally,eligibility=life["eligibility"],
                            firstEnd=life["end"],polls=life["polls"],death=life["ends"],
                            direct=life["rawDirect"],refs=life["rawRefs"],
                            weakSurvivors=sum(game["cleanup"]["weakClear"])))
    return dict(version="123-V",plan=pin(plan),results=pin(a),independent=digest,
                source=ZIP,prior=RECEIPT,priorStatus="PARTIAL",status="AUDIT_MATCH",
                process=facts["pid"],games=compact,active="observed checks clear",
                resource="FAIL" if facts["retained"] else "no surviving weak witness",
                lifetime="single-life records checked",tests=[4,28],replayed=0,updates=0,
                authorized=False,trainable=False)


def run():
    plan=get("design.json")
    put("once.json",dict(plan=pin(plan),max=1))
    stage="origin"
    try:
        eq(design(),plan,"design")
        b,p,w=source()
        eq(get("origin.json"),p,"external")
        stage="forward"
        facts=stream(b)
        put("forward.json",dict(facts=facts,record=pin(b),host=w))
        stage="inverse"
        receipt=child("verify")
    except Exception as exc:
        lines=[(Path(r.filename).name,r.lineno,r.name) for r in traceback.extract_tb(exc.__traceback__)]
        receipt=dict(status="STOP",stage=stage,plan=pin(plan),source=ZIP,first=str(exc)[:1700],
                     error=type(exc).__name__,lines=lines,attempts=1,authorized=False,trainable=False)
    put("receipt.json",receipt)
    print(receipt["status"],pin(receipt))
    if receipt["status"]=="STOP":
        raise SystemExit(1)


def read():
    sys.addaudithook(read_only)
    if sys.argv[1]=="cases-back":
        result=[inverse(x["tape"],x["report"]) for x in parse(sys.stdin.buffer.read())]
    else:
        plan=get("design.json")
        if (ROOT/"receipt.json").exists() and get("receipt.json")["status"]=="STOP":
            stop=get("receipt.json")
            eq(plan,design(),"design")
            eq(pin(plan),stop["plan"],"failure-seal")
            eq(pin(source()[1]),PIN,"failure-origin")
            check(stop["source"]==ZIP and stop["attempts"]==1 and stop["first"],"failure")
            # On STOP only verify the failure packet, never retry either traversal.
            result=stop
        else:
            result=audit(plan)
    sys.stdout.buffer.write(encode(result))


if __name__=="__main__":
    op,=sys.argv[1:]
    if op in ("verify","cases-back"):
        read()
    elif op in ("precheck","seal","main"):
        check(HERE.name=="code" and ROOT.name.startswith("resident-life-123V-"),"out-of-tree")
        if op=="precheck":
            put("precheck.json",preflight())
        elif op=="seal":
            put("design.json",design())
        else:
            run()
    else:
        raise SystemExit("use verify")
