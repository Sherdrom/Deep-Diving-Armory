"""Screen and replay message-based arrival forecasts and time-dependent overlap."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from harness.maps import SPLITS
from patrol import continuation, first_fork, readiness, receipt_history, schedule

DIGESTS = {
    "receipt-train":"d3566847c3c166e0b88ad7f4d32c727a090c89003c5a1f731c45985822f42fb0",
    "receipt-validation":"e71b768c994041e8a962f278e47570186305cc9cf2d942ddc0d60415e7f3fa0a",
    "lag-train":"df1f2ac985e720939dea7b9adf56b19fdbe7783ac274e8868b5abbaf477b5c12",
    "lag-validation":"e1215039be0c0d9314c1823609cf282c70d65bb94f56e191ede36fd6411397fd",
}


def check(rows,split,ids,fixed_next):
    pending = {(name,p,v) for name in SPLITS[split] for p in schedule.PROFILES for v in ids}
    controls = {(r["name"],r["profile"]):r for r in rows if r["id"]==0}
    for r in rows:
        key = r["name"],r["profile"],r["id"]
        old = controls.get(key[:2])
        n,joint = r["n"],r["joint"]
        if (old is None or key not in pending or r["split"]!=split or n!=1638
                or not schedule.valid_counts(joint,16,n)):
            raise ValueError("Missing or unpaired map")
        pending.remove(key)
        if ([sum(joint[i::4]) for i in range(4)]!=continuation.marginal(old["joint"])
            or len(r["expected"])!=2 or not all(0<=v<=n for v in r["expected"])
            or len(r["changed"])!=2):
            raise ValueError("Original arms changed")
        for i,num in enumerate(r["changed"]):
            diff = sum(c for m,c in enumerate(joint) if ((m>>i)^(m>>(i+2)))&1)
            if type(num)!=int or not diff<=num<=n or abs(r["expected"][i]-old["expected"][i])>num+1e-8:
                raise ValueError("Change without matching route")
            if num and (key[-1]==0 or i==1 and key[-1] in fixed_next):
                raise ValueError("An unavailable stop changed a decision")
    if pending:
        raise ValueError("Incomplete paired grid")


def read(name):
    data = schedule.FILE.with_name(name+".jsonl").read_bytes()
    if sha256(data).hexdigest()!=DIGESTS[name]:
        raise ValueError("Changed receipt screen")
    return data


def screen(family,rebuild=None):
    ids = list(range(10)) if family=="receipt" else [0,*range(10,16)]
    fixed = set(range(4,10)) | set(range(12,16))
    results = {}
    winner = None
    for split in ("train","validation"):
        name = family+"-"+split
        raw = read(name)
        rows = list(map(json.loads,raw.splitlines()))
        check(rows,split,ids if split=="train" else [0,winner],fixed)
        if rebuild and rebuild(name,winner)!=raw:
            raise ValueError("Changed paired discovery outcomes")
        results[split] = continuation.summarize(rows)
        if split=="train":
            winner = continuation.choose(results[split])
            if winner is None:
                raise ValueError("Nothing qualified on training maps")
    return dict(**results,winner=winner,passed=continuation.choose(results["validation"])==winner)


def parameters():
    tables,checks = receipt_history.verified()
    if not all(r["passed"] for r in checks.values()):
        raise ValueError("Did not pass held-out arrival forecasts")
    cal,_ = readiness.verified()
    return dict(continuation.settings(cal),Curves=tables)


def verified(rebuild=False):
    params = parameters()
    families = ("receipt","lag")
    if not rebuild:
        return {k:screen(k) for k in families}
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        graph = first_fork.build_maps(work)
        def run(name,winner):
            return schedule.run(work,graph,dict(params,Choice=name,Variant=winner))
        return {k:screen(k,run) for k in families}


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    for family,out in verified(parser.parse_args().rebuild).items():
        print(family,[(r["id"],r["margin"]) for r in out["train"]])
        print("Selected",out["winner"],"passed",out["passed"],json.dumps(out["validation"][-1]))
    print(f"Verified in {monotonic()-start:.2f}s")
