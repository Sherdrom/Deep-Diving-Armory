"""Time the exact signed readers of 25 completed production waves under two interpreters."""
from pathlib import Path
import hashlib
import json
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capacity import LIBRARY, N, PIN, SOURCE, ledger, require


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compare(other, library):
    source = library / SOURCE
    require(digest(source.read_bytes()) == PIN, "base run")
    _, _, clearance, _, progress = ledger(source)
    commands = {"system":Path("/usr/bin/python3"), "other":other.resolve()}
    versions = {k:subprocess.check_output([cmd,"-IBS","--version"]).decode().strip()
                for k,cmd in commands.items()}
    rows = []
    for i,(wave,ref) in enumerate(zip(progress["history"],clearance["archives"])):
        require(wave["archive"]==dict(file=ref["name"],sha256=ref["sha256"]), "index")
        path = library / ref["name"]
        require(not path.is_symlink() and digest(path.read_bytes()) == ref["sha256"], "archive")
        with tempfile.TemporaryDirectory(prefix="bench-published-") as d:
            with zipfile.ZipFile(path) as z:
                z.extractall(d)
            root = Path(d).resolve()/"evidence"
            receipt = (root/"receipt.json").read_bytes()
            pin = digest((root/"run/pending/request.json").read_bytes())
            r = json.loads(receipt)
            require(digest(receipt)==ref["receipt"] and r["request"]==pin
                    and r["status"]=="PASS_RESIDENT_TRAINING" and r["officialUpdates"]==2
                    and r["distinctGames"]==4, "original verdict")
            order = ["system","other"] if i%2 == 0 else ["other","system"]
            times = {}
            for name in order:
                start = time.monotonic_ns()
                out = subprocess.check_output(
                    [commands[name],"-I","-B","-S","code/hotcheck/review.py","run",pin],
                    cwd=root,timeout=120)
                times[name] = (time.monotonic_ns()-start)/1e9
                require(out==receipt, "changed receipt "+name+" "+ref["name"])
            rows.append(dict(wave=i+1,archive=ref["sha256"],receipt=ref["receipt"],
                             order=order,seconds=times))
        if (i+1)%5 == 0:
            print(f"compared {i+1}/{N}",file=sys.stderr,flush=True)
    require(len(rows)==N==25, "incomplete comparison")
    times = {k:[r["seconds"][k] for r in rows] for k in commands}
    total = {k:sum(v) for k,v in times.items()}
    delta = [s-a for s,a in zip(times["system"],times["other"])]
    return dict(schema="published-reader-cost/1",source=PIN,diagnosticOnly=True,versions=versions,
                results=rows,total_s=total,median_s={k:statistics.median(v) for k,v in times.items()},
                medianSaving_s=statistics.median(delta),wins=sum(v>0 for v in delta),
                saved_s=total["system"]-total["other"])


if __name__=="__main__":
    if len(sys.argv)!=2:
        raise SystemExit("usage: compare_published.py OTHER_PYTHON")
    print(json.dumps(compare(Path(sys.argv[1]),LIBRARY),sort_keys=True,separators=(",",":")))
