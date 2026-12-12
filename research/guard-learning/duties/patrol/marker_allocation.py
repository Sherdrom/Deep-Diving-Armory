"""Condition the marker calculation on each trial's assigned range and mobility."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
from math import fsum, isclose, sqrt
from pathlib import Path
from statistics import mean, stdev
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import first_fork, novel_exit, schedule
from station import resume

FILE = schedule.FILE.with_name("marker-allocation.jsonl")
DIGEST = "791522af1350ef70f1c199a8084af16609ca8401510f48d1bd3d04aa7b2ba7ff"
ARMS = (0,2,6,5)


def validate(rows, original):
    def key(r):
        return r["name"],r["profile"],r["radio"]
    frozen = {key(r):r for r in original}
    pending = set(product(frozen,(False,True)))
    for r in rows:
        if (key(r),r["swapped"]) not in pending:
            raise ValueError("Duplicate or unexpected allocation")
        pending.remove((key(r),r["swapped"]))
        old = frozen[key(r)]
        index = 2+int(r["swapped"])
        masks = [0]*16
        for m,n in enumerate(old["joint"][index]):
            masks[sum(((m>>a)&1)<<i for i,a in enumerate(ARMS))] += n
        if masks!=r["joint"] or r["average"]!=[old["expected"][index][a] for a in ARMS]:
            raise ValueError("Marker integration changed an original trial")
        if r["allocation"]!=([307,307,102,102] if r["radio"] else [77,77,26,26]):
            raise ValueError("Changed mobility or distance allocation")
        each, union, variance = r["conditional"], r["union"], r["variance"]
        n = sum(masks)
        if len(each)!=4 or len(union)!=3 or len(variance)!=3 or not all(0<=v<=n for v in each):
            raise ValueError("Invalid allocated probabilities")
        if len(r["deltas"])!=3 or any(len(d)!=512 or any(type(x)!=int or abs(x)>n for x in d)
                                      for d in r["deltas"]):
            raise ValueError("Incomplete or impossible redraw")
        for k,(u,var) in enumerate(zip(union,variance)):
            if not max(each[k],each[3])-1e-8<=u<=min(n,each[k]+each[3])+1e-8:
                raise ValueError("Impossible paired union")
            if not 0<=var<=2*u-each[k]-each[3]-(each[k]-each[3])**2/n+1e-8:
                raise ValueError("Impossible paired variance")
    if pending:
        raise ValueError("Incomplete marker allocation")


def verified():
    source = FILE.read_bytes()
    rows = list(map(json.loads,source.splitlines()))
    validate(rows,novel_exit.verified()["aligned"])
    if sha256(source).hexdigest()!=DIGEST:
        raise ValueError("Changed allocation data")
    return rows


def contrast(rows,k):
    def hits(i):
        return sum(schedule.count(r["joint"],i) for r in rows)
    def change(key):
        return fsum(r[key][3]-r[key][k] for r in rows)
    gain = fsum(r["union"][k]-r["conditional"][k] for r in rows)
    loss = fsum(r["union"][k]-r["conditional"][3] for r in rows)
    if not isclose(gain-loss,change("conditional"),abs_tol=1e-9):
        raise ValueError("Unpaired differences")
    draws = list(map(sum,zip(*(r["deltas"][k] for r in rows))))
    observed = hits(3)-hits(k)
    def sample(v):
        threshold = (3*sum(sum(r["joint"]) for r in rows)+99)//100 if k==0 else 1
        return dict(mean=round(mean(v),4),sd=round(stdev(v),4),lower=sum(x<=observed for x in v),
                    reached=sum(x>=threshold for x in v))
    return dict(observed=observed,shared=sample(draws[:256]),separate=sample(draws[256:]),
                mixture=round(change("average"),4),
                assigned=round(gain-loss,4), gain=round(gain,4),loss=round(loss,4),
                sd=round(sqrt(fsum(r["variance"][k] for r in rows)),4))


def summarize(rows,group,profile,swapped):
    batch = [r for r in rows if r["name"] in first_fork.SETS[group] and
             r["profile"]==profile and r["swapped"]==swapped]
    return dict(group=group,profile=profile,swapped=swapped,hand=contrast(batch,0),
                old=contrast(batch,1),nextRadio=contrast([r for r in batch if r["radio"]],2))


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    args = parser.parse_args()
    start = monotonic()
    rows = verified()
    for k in product(first_fork.SETS,schedule.PROFILES,(False,True)):
        print(json.dumps(summarize(rows,*k)))
    if args.rebuild:
        with TemporaryDirectory(prefix="dda-allocated-") as tmp:
            work = Path(tmp)
            graph = first_fork.build_maps(work)
            settings = dict(schedule.settings(resume.verified()),Choice="allocation")
            if schedule.run(work,graph,settings)!=FILE.read_bytes():
                raise ValueError("Marker rebuilding changed")
    print(f"Checked {len(rows)} allocation groups in {monotonic()-start:.2f}s")
