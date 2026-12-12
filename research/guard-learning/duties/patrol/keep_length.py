"""Attribute the fixed four-stop policy's radio outcomes without retuning the test maps."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
from statistics import mean, stdev
from tempfile import TemporaryDirectory
from time import monotonic

from harness.maps import SPLITS
from patrol import continuation, first_fork, keep, readiness, schedule

FILE = keep.FILES["test"].with_name("keep-length.jsonl")
DIGEST = "2fc7496e0bd13380b67f452d05c5270d58204d76bec5d3b1ed570a9fb5423fea"


def table():
    raw = FILE.read_bytes()
    if sha256(raw).hexdigest()!=DIGEST:
        raise ValueError("Changed marker allocation")
    return list(map(json.loads,raw.splitlines()))


def check(rows,reference):
    by_key = {(r["name"],r["profile"]):r for r in reference if r["name"] in SPLITS["replication"]
              and r["duo"] and r["radio"]}
    if len(by_key)!=12:
        raise ValueError("Missing six-map control")
    for r in rows:
        ref = by_key.pop((r["name"],r["profile"]),None)
        if ref is None or [sum(c) for c in r["classes"]]!=[307,307,102,102]:
            raise ValueError("Different card or movement classes")
        if (not all(schedule.valid_counts(c,16,sum(c)) for c in r["classes"])
                or len(r["conditional"])!=4 or len(r["draws"])!=4 or len(r["expected"])!=4
                or len(r["changed"])!=3):
            raise ValueError("Wrong number of prefix groups")
        if any(len(c)!=4 or any(not 0<=v<=sum(mask) for v in c)
               for mask,c in zip(r["classes"],r["conditional"])):
            raise ValueError("Invalid class expectation")
        if (not all(0<=v<=818 for v in r["expected"])
                or any(len(d)!=512 or any(type(n)!=int or not 0<=n<=818 for n in d) for d in r["draws"])):
            raise ValueError("Invalid resampling record")
        joint = list(map(sum,zip(*r["classes"])))
        def marginal(masks,first,last):
            return [sum(n for m,n in enumerate(masks) if bool(m&first)==a and bool(m&last)==b)
                    for a in (False,True) for b in (False,True)]
        if (marginal(joint,1,8)!=marginal(ref["joint"],8,4)
                or r["expected"][0]!=ref["expected"][3] or r["expected"][3]!=ref["expected"][2]):
            raise ValueError("One- or four-stop control changed")
        for i,n in enumerate(r["changed"]):
            discordant = sum(v for j,v in enumerate(joint) if ((j>>i)^(j>>(i+1)))&1)
            if type(n)!=int or not discordant<=n<=818:
                raise ValueError("Outcome change without different travel")
    if by_key:
        raise ValueError("Missing prefix group")


def summarize(rows):
    results = {}
    for profile in schedule.PROFILES:
        g = [r for r in rows if r["profile"]==profile]
        hits = [[sum(schedule.count(r["classes"][j],i) for r in g) for i in range(4)] for j in range(4)]
        fixed = [[sum(r["conditional"][j][i] for r in g) for i in range(4)] for j in range(4)]
        raw = list(map(sum,zip(*hits)))
        samples = []
        for start in (0,256):
            differences = [sum(r["draws"][3][i]-r["draws"][0][i] for r in g)
                           for i in range(start,start+256)]
            samples.append(dict(mean=mean(differences),sd=stdev(differences),
                            positive=sum(x>0 for x in differences),atMostOriginal=sum(x<=raw[3]-raw[0] for x in differences)))
        results[profile] = dict(hits=raw,byClass=hits,conditional=list(map(sum,zip(*fixed))),
                                conditionalByClass=fixed,expected=list(map(sum,zip(*(r["expected"] for r in g)))),
                                changed=list(map(sum,zip(*(r["changed"] for r in g)))),samples=samples)
    return results


def verified(rebuild=False):
    _,transfer = keep.verified()
    rows = table()
    check(rows,list(map(json.loads,keep.FILES["test"].read_bytes().splitlines())))
    result = summarize(rows)
    for profile,g in result.items():
        radio = transfer[profile]["radio"]
        if not isclose(g["expected"][3]-g["expected"][0],
                (radio["expected"][2]-radio["expected"][3])*radio["n"],abs_tol=1e-9):
            raise ValueError("Different integrated radio results")
    if rebuild:
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            cal,_ = readiness.verified()
            graph = first_fork.build_maps(work)
            params = dict(continuation.settings(cal),Choice="keep-length")
            if schedule.run(work,graph,params)!=FILE.read_bytes():
                raise ValueError("Changed prefix results")
    return result


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    print(json.dumps(verified(parser.parse_args().rebuild)))
    print(f"Verified in {monotonic()-start:.2f}s")
