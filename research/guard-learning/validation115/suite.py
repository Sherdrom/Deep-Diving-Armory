"""Pin the verification inputs once. The first discrepancy terminates the run."""
from pathlib import Path
import shutil
import sys
import traceback
sys.path.insert(0,str(Path(__file__).resolve().parent))
import validate as v
import cases

FILES=("validate.py","cases.py","proof.py","suite.py","README.md")
HERE=Path(__file__).resolve().parent


def put(file,obj):
    with file.open("xb") as f:
        f.write(v.enc(obj))


def seal(out):
    root=out/"code"
    root.mkdir()
    for k in FILES:
        shutil.copyfile(HERE/k,root/k)
    originals=v.decode((out/"originals.json").read_bytes(),"originals")
    for name,z,h in ((v.E,v.ZE,v.STOP),(v.V,v.ZV,v.V_RECEIPT)):
        v.equal(originals[name],dict(archive=z,verify=0,cmp=0,receipt=h),name,"originals")
    with v.read_zip(v.LIB/(v.E+".zip"),v.ZE) as z:
        contract=cases.contract(v.Files(z,v.E+"/testflow"))
        shape=v.digest(contract)
        template=v.sha(z.read(v.E+"/source/reader114.py"))
    assert len(cases.FAULTS)<=24
    design=dict(version=v.VERSION,base=v.BASE,name=v.E,engineering=v.ZE,independent=v.ZV,stop=v.STOP,
        receipt114v=v.V_RECEIPT,core=v.CORE,reader=template,model=v.core.MODEL,state=v.core.STATE,cursor=160,
        files={k:v.sha((root/k).read_bytes()) for k in FILES},fixtures=v.FIXTURES,shape=shape,
        faults=cases.FAULTS,limit=dict(main=1,review=1,mutations=24,shapes=1,training=0,release=0),
        rules=["STOP only refusal and no gradient","exact engineering flow and zero only",
               "all original stream lines and 30-tick first terminal, positional death references",
               "issued, closed and personally received separate; all fresh consumption exactly once",
               "original assembled false, quality-only delta, optional boot key only under trusted native identity",
               "one receipt copy strictly equals signed first outcome; authorization false and updates integer zero",
               "one denominator even when quiet; per-term and whole gradient error <= 2e-12",
               "all candidate hashes must be supplied out of band; no grant writer"],
        expected={"testflow":[10,8,9,8,7,3,170],"testzero":[0,0,0,0,0,0,160]})
    put(out/"design.json",design)
    print(v.digest(design))


def main(out,pin):
    design=v.decode(v.core.pinned(out/"design.json",pin),"design")
    for k in FILES:
        v.core.pinned(HERE/k,design["files"][k])
    put(out/"started.json",dict(design=pin))
    stage="stop"
    report=dict(design=pin,faults={})
    def note(k,o):
        nonlocal stage
        stage=k
        if k=="shape":
            report[k]=o
        else:
            report["faults"][k]=o
    try:
        with v.read_zip(v.LIB/(v.E+".zip"),v.ZE) as z:
            report["stop"]=v.negative(v.Files(z,v.E))
            for stage in ("testflow","testzero"):
                r=v.inspect(v.Files(z,v.E+"/"+stage),stage)
                put(out/(stage+".json"),r)
                report[stage]=v.digest(r)
                q=r["summary"]
                values=[q[x] for x in ("requests","pg","closed","issued","deliveries","beforeDeath")]+[r["nextCursor"]]
                v.equal(values,design["expected"][stage],stage,"coverage")
                v.test(not r["release"] and not r["authorized"] and not r["quality"] and r["denominator"]==1
                       and r["updates"]==0 and all(not any(x["gradient"]) for x in r["terms"])
                       and not r["signal"],stage,"signal-or-permission")
            stage="shape"
            result=v.decode((out/"testflow.json").read_bytes(),"testflow")
            cases.exercise(v.Files(z,v.E+"/testflow"),report["stop"],result,design["shape"],note)
        put(out/"main.json",report)
        print(v.digest(report))
    except Exception as err:
        last=traceback.extract_tb(sys.exc_info()[-1])[-1]
        put(out/"first-difference.json",dict(stage=stage,source=v.ZE,original=design["fixtures"].get(stage),
            outputs=report,at=getattr(err,"where",f"{Path(last.filename).name}:{last.lineno}"),
            reason=getattr(err,"reason",type(err).__name__)))
        raise


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="seal":
        seal(Path(sys.argv[2]))
    elif len(sys.argv)==4 and sys.argv[1]=="main":
        main(Path(sys.argv[2]),sys.argv[3])
    else:
        raise SystemExit("seal OUT | main OUT DESIGN_SHA")
