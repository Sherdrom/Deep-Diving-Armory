"""Does acting only on immediate exit changes stabilize the next reported stop?"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import contact_pair, continuation, first_fork, keep, readiness, schedule

FILE = schedule.FILE.with_name("tail-train.jsonl")
DIGEST = "00df4a99e492b67e22ebe732f1e5e0d03f8c7d27cef05207c8fa54ec8fc01bea"


def compare(rows):
    base = list(map(json.loads,contact_pair.FILE.read_bytes().splitlines()))
    continuation.verify_table(rows,"train",[0,12,13],base,fresh=True)
    _,prior,trial = continuation.summarize(rows)
    result = {}
    for old,new in zip(prior["groups"],trial["groups"]):
        profile = new["profile"]
        rates = [1-x["kept"][0][1]/x["kept"][0][0] for x in (old,new)]
        gain = new["expected"][1]-old["expected"][1]
        changes = sum(r["suffixOnly"] for r in rows if r["id"]==13 and r["profile"]==profile)
        result[profile] = dict(n=new["n"],suffixOnly=changes,revision=rates,gain=gain,
            hits=[old["hits"][2],new["hits"][2],new["hits"][3]],
            passed=new["gain"]>0 and gain>0 and rates[1]<rates[0])
    return result


def verified(rebuild=False):
    keep.verified()
    raw = FILE.read_bytes()
    if sha256(raw).hexdigest()!=DIGEST:
        raise ValueError("Changed tail-only table")
    result = compare(list(map(json.loads,raw.splitlines())))
    if rebuild:
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            cal,_ = readiness.verified()
            graph = first_fork.build_maps(work)
            if schedule.run(work,graph,dict(continuation.settings(cal),Choice="tail-train"))!=raw:
                raise ValueError("Changed plan-tail decisions")
    return result


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    print(json.dumps(verified(parser.parse_args().rebuild)))
    print(f"Verified in {monotonic()-start:.2f}s")
