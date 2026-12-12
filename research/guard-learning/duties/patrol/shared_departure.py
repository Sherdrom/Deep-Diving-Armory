"""Check paired opening replies, freeze the selected policy and repeat all transfer gates."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import continuation, first_fork, keep, readiness, receipt_order, schedule

DIGESTS = {
    "train":"98cef2827e69a19aaf19631351fe501023db19c56de8dc83098f562761f45f53",
    "validation":"85016bc6c1ddd357f91103c94635ddcdedb370c0ff86d26e8d887515d373a5bd",
    "test":"e1683a9fb505ec5b68a5412b5ae1118c16ae2fb400af10ec3fc5afa04462d00f",
}


def read(split):
    raw = schedule.FILE.with_name("shared-"+split+".jsonl").read_bytes()
    if sha256(raw).hexdigest()!=DIGESTS[split]:
        raise ValueError("Changed departure archive")
    return raw


def check(rows,split,winner):
    ids = range(5) if split=="train" else [0,winner]
    receipt_order.check(rows,split,ids,set())
    by_id = {(r["name"],r["profile"],r["id"]):r for r in rows}
    for r in rows:
        v,n,counts = r["id"],r["n"],r["departures"]
        if (len(counts)!=2 or any(type(k)!=int or not 0<=k<=n for k in counts)
            or v==0 and counts!=[0,0] or v>=3 and counts!=[n,n]
            or v in (2,4) and counts[0]!=counts[1]):
            raise ValueError("Unexpected number of new exits")
        if split=="train" and v in (2,4):
            other = by_id[r["name"],r["profile"],v-1]
            if (any(r[k][1]!=other[k][1] for k in ("expected","changed","departures"))
                    or schedule.count(r["joint"],3)!=schedule.count(other["joint"],3)):
                raise ValueError("An unreported suffix changed the next-stop arm")
    return continuation.summarize(rows)


def screen(replay=None):
    _,old = keep.verified()
    screens = {}
    winner = None
    for split in DIGESTS:
        raw = read(split)
        if replay and replay(split,winner)!=raw:
            raise ValueError(f"Unable to reproduce departure on {split}")
        rows = list(map(json.loads,raw.splitlines()))
        if split=="test":
            reference = list(map(json.loads,keep.FILES["test"].read_bytes().splitlines()))
            transfer = keep.migration(rows,reference)
            break
        screens[split] = check(rows,split,winner)
        best = continuation.choose(screens[split])
        if best is None or winner is not None and best!=winner:
            raise ValueError("No eligible departure for transfer")
        winner = best
    gain = {p:100*(transfer[p]["radio"]["expected"][2]-old[p]["radio"]["expected"][2])
            for p in schedule.PROFILES}
    return dict(**screens,winner=winner,transfer=transfer,gain=gain,
                passed=all(r["passed"] for r in transfer.values()),departure=min(gain.values())>=1)


def verified(rebuild=False):
    if not rebuild:
        return screen()
    cal,_ = readiness.verified()
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        graph = first_fork.build_maps(work)
        def replay(split,winner):
            params = dict(continuation.settings(cal),Choice="shared-"+split,Variant=winner)
            return schedule.run(work,graph,params)
        return screen(replay)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    result = verified(parser.parse_args().rebuild)
    print("Training",[(r["id"],r["margin"]) for r in result["train"]])
    print("Selected",result["winner"],json.dumps(result["validation"][-1]))
    print(json.dumps(result["transfer"]))
    print("Transfer",result["passed"],"departure",result["departure"],"gain (pp)",result["gain"])
    print(f"Verified in {monotonic()-start:.2f}s")
