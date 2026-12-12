"""Screen received neighborhood coverage against the old plan and a one-stop message."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from harness.maps import SPLITS
from patrol import contact_history, first_fork, schedule
from station import resume

FILE = schedule.FILE.with_name("contact-pair.jsonl")
DIGEST = "7cd02f9ae72f6d34ff5da81d4b159eb0e7b9c462a762472e6c8a3f49abb34b2d"


def screen(groups,params):
    pending = {(s,name,p) for s,p in product(("train","validation"),schedule.PROFILES) for name in SPLITS[s]}
    for r in groups:
        key = r["split"],r["name"],r["profile"]
        if (key not in pending or r["n"]!=1638 or not schedule.valid_counts(r["joint"],16,r["n"])
                or len(r["exact"])!=4 or len(r["wide"])!=4 or len(r["changed"])!=2
                or not all(0<=a<=b<=r["n"]+1e-8 for a,b in zip(r["exact"],r["wide"]))):
            raise ValueError("Incomplete or impossible room exposure")
        pending.remove(key)
        for i,n in enumerate(r["changed"]):
            discordant = sum(c for k,c in enumerate(r["joint"]) if ((k>>i)^(k>>(i+2)))&1)
            if not discordant<=n<=r["n"]:
                raise ValueError("Different contacts without different routes")
    if pending:
        raise ValueError("Incomplete opening set")
    weight,exact,other = params
    results = []
    for s,p in product(("train","validation"),schedule.PROFILES):
        data = [r for r in groups if r["split"]==s and r["profile"]==p]
        n = sum(r["n"] for r in data)
        hits = [sum(schedule.count(r["joint"],i) for r in data) for i in range(4)]
        same,wide = [[sum(r[k][i] for r in data) for i in range(4)] for k in ("exact","wide")]
        forecast = [n*other+(exact-other)*(a+weight*(b-a)) for a,b in zip(same,wide)]
        results.append(dict(split=s,profile=p,n=n,hits=hits,exact=same,estimated=forecast,
                            changed=[sum(r["changed"][i] for r in data) for i in (0,1)],
                            passed=all(v[2]>max(v[0],v[3]) for v in (same,forecast))))
    return results


def verified(rebuild=False):
    raw = FILE.read_bytes()
    if sha256(raw).hexdigest()!=DIGEST:
        raise ValueError("Perimeter results changed")
    params = contact_history.parameters()
    _,factor,_ = contact_history.verified()
    if factor!=.1:
        raise ValueError("Changed personal history")
    if rebuild:
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            graph = first_fork.build_maps(work)
            params_in = dict(schedule.settings(resume.verified()),Choice="perimeter",ContactCredit=params[0])
            if schedule.run(work,graph,params_in)!=raw:
                raise ValueError("Could not reproduce first-exposure screen")
    return screen(list(map(json.loads,raw.splitlines())),params)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    print("Previous full, previous next, proposed full, proposed next")
    for group in verified(parser.parse_args().rebuild):
        print(json.dumps(group))
    print(f"Verified in {monotonic()-start:.2f}s")
