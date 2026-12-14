"""Seal first, then invoke the public CLI once and the separate verifier once."""
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import shadow as s
import review

PLAN=dict(schema=s.VERSION,archive=s.ZIPS[s.NATIVE],root=s.NATIVE,journal="27255",episode="p115-27255-01",
    opening="dda-duty-27255",geometry="deep_meet_on_the_battleground:71:40",seed=110,
    behavior=8,model=s.MODELS[8],state=s.STATES[8],start=160,
    entry="4f3f5cdc1a2f994679a50668cb52c48ae15cf0f8ed83f1659dca040a15b250c8",
    files=dict(events="d5737f14de3ebb5c5dd72323f2428b3e24b9940c3febfcbb8185ef84560421ad",
               runtime="7bb40b33436ae0f7a115b8338b9aa7654c127b399656eea90613bba32d29774c",
               route_inputs="4f26922b49e66b9ce6209e978e7f8005d0a7b23755456516de6764a6fae22ce3",
               ranks="caf1bd796c0312009470d5ca7aadce56513b703a42311a007fcc9b14a5843df0"))


def save(f,b):
    with f.open("xb") as stream:
        stream.write(b)


def seal(root,tests):
    root.mkdir(mode=0o700)
    (root/"code").mkdir()
    for name in review.CODE:
        save(root/"code"/name,(HERE/name).read_bytes())
    save(root/"verify.sh",b'#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\nexec python3 -I -B code/review.py\n')
    save(root/"plan.json",s.encode(PLAN)+b"\n")
    save(root/"tests.json",tests.read_bytes())
    design=dict(base=review.BASE,schema=s.VERSION,sources=s.ZIPS,modelPins=list(s.MODELS.values()),
                statePins=list(s.STATES.values()),sourceReceipts=list(s.RECEIPT.values()),tolerance=s.TOL,
                rules=["one shared U[0,1) per ordered legal list, half-open intervals and last legal fallback",
                       "binary64 managed running sums, exact rational length of equal-index overlaps",
                       "multi-choice requests equal weight; empty/singleton advance only new-request clock",
                       "TV and independent draws are separate; independent within each model also reported",
                       "entropy gap ln(K)-H in nats; top-1, excess over uniform, original N directional diagnostics",
                       "actual draw fixed per request; joint prefix ends at first changed selection",
                       "no terminal fields, eligibility counts or training used for model or sample selection",
                       "second pass uses union cuts and interval midpoints, plus 46-digit probability check",
                       "STOP at first error; no repeats"],
                budget=dict(oldStreams=1,models=2,fixtures=20,primary=1,readonly=1,newGames=0,
                            network=0,engine=0,training=0,updates=0),
                files={str(p.relative_to(root)):review.filehash(p) for p in sorted(root.rglob("*")) if p.is_file()})
    save(root/"design.json",s.encode(design)+b"\n")
    review.sealed(root)
    print(review.filehash(root/"design.json"))


def run(pin):
    root=HERE.parent
    s.need(review.filehash(root/"design.json")==pin,"design-pin")
    d=review.sealed(root)
    s.need(not any((root/n).exists() for n in ("primary.json","receipt.json","first-error.json")),"closed")
    for name,cmd in [
        ("primary.json",[sys.executable,"-I","-B","code/shadow.py","--archive",str(s.LIB/(s.NATIVE+".zip")),
                         "--plan","plan.json","--pin",d["files"]["plan.json"]]),
        ("receipt.json",["sh","verify.sh"])]:
        proc=subprocess.run(cmd,cwd=root,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        if proc.returncode or proc.stderr:
            if proc.stdout:
                save(root/"partial.bin",proc.stdout)
            info=dict(code=proc.returncode,step=name,source=PLAN["archive"],design=pin,
                      stderr=s.sha(proc.stderr),detail=proc.stderr.decode(errors="replace").replace(
                          str(root),"$ROOT").replace(str(Path.home()),"$HOME").splitlines()[-12:])
            save(root/"first-error.json",s.encode(info)+b"\n")
            stop=dict(version=s.VERSION,status="STOP",files={str(p.relative_to(root)):review.filehash(p)
                       for p in sorted(root.rglob("*")) if p.is_file()})
            save(root/"receipt.json",s.encode(stop)+b"\n")
            print(stop["status"],info)
            return 1
        save(root/name,proc.stdout)
    print("PASS",review.filehash(root/"receipt.json"))
    return 0


if __name__=="__main__":
    s.need(sys.flags.isolated and sys.dont_write_bytecode,"flags")
    if sys.argv[1]=="seal":
        seal(Path(sys.argv[2]),Path(sys.argv[3]))
    elif sys.argv[1]=="run":
        raise SystemExit(run(sys.argv[2]))
    else:
        raise SystemExit(2)

