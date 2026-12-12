"""Replay personal, unvisited-exit and deadline variants against paired time offsets."""
from argparse import ArgumentParser
import gzip
from hashlib import sha256
from itertools import product
import json
from math import fsum
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import first_fork, schedule
from station import resume

DIGESTS = {
    "fresh":"66170f54ac17fa79feaf6920b7215383a51ba83ec1937f636e275e6781cc2f3a",
    "personal":"4ce2985e3ce2c6a9e2a82a9302b8d2526e48fa153c397ac902546fe52c1f598d",
    "unvisited":"147a7df65d90b7b450d20c42b2c8636a06df7b3a02e5eae738698ea207740d08",
    "deadline":"91fb0693665fea97206c05fb463210d70ab5e159c05be79357338adbfa4b118b",
    "aligned":"e418ce5e478f15b5ed54939eddce1a70218950cc430e42144915f96f240a4cae",
}


def archive(mode):
    return schedule.FILE.with_name("exit-"+mode+".jsonl.gz")


def raw(mode):
    source = gzip.decompress(archive(mode).read_bytes())
    if sha256(source).hexdigest()!=DIGESTS[mode]:
        raise ValueError("Changed result for "+mode)
    return source


def validate_silent(rows, previous, aligned):
    frozen = {(r["name"],r["profile"],r["radio"]):r for r in previous}
    arm = 7 if aligned else 4
    for r in rows:
        old = frozen[r["name"],r["profile"],r["radio"]]
        if r["across"][7]!=old["across"][arm] or any(
                x[7]!=y[arm] for x,y in zip(r["expected"],old["expected"])):
            raise ValueError("Changed silent timing or probability")
        if not aligned and any(n and (m>>4 ^ m>>7)&1 for j in r["joint"] for m,n in enumerate(j)):
            raise ValueError("Silent individual outcome changed")


def verified():
    controls, previous = (list(map(json.loads,p.read_bytes().splitlines())) for p in (first_fork.ORIGIN,schedule.FILE))
    schedule.validate(previous,controls)
    data = {}
    for mode in DIGESTS:
        rows = list(map(json.loads,raw(mode).splitlines()))
        schedule.validate(rows,controls,previous=previous)
        validate_silent(rows,previous,mode=="aligned")
        data[mode] = rows
    return data


def compare(data, mode, group, profile, launch):
    i = schedule.MODES.index(launch)
    def select(k):
        return [r for r in data[k] if r["name"] in first_fork.SETS[group] and r["profile"]==profile]
    rows = select(mode)
    def hits(batch,arm):
        return sum(schedule.count(r["joint"][i],arm) for r in batch)
    def expected(batch,arm):
        return fsum(r["expected"][i][arm] for r in batch)
    def unique(a,b):
        return sum(n for r in rows if r["radio"] for j,n in enumerate(r["joint"][i]) if j & 1<<a and not j & 1<<b)
    full = hits(rows,5)
    score = expected(rows,5)
    radio = [r for r in rows if r["radio"]]
    direct = select("unvisited")
    return dict(mode=mode,group=group,profile=profile,launch=launch,n=sum(sum(r["joint"][i]) for r in rows),
                hits=[hits(rows,k) for k in range(8)],
                expected=[round(expected(rows,k),6) for k in range(8)],
                old=[full-hits(rows,2),round(score-expected(rows,2),6)],
                vsUnvisited=[full-hits(direct,5),round(score-expected(direct,5),6)],
                radio=[unique(5,6),unique(6,5),round(expected(radio,5)-expected(radio,6),6)])


def passed(results):
    main = [r for r in results if r["group"] in ("six","small") and r["launch"] in ("paired","swapped")]
    keys = set(product(("six","small"),schedule.PROFILES,("paired","swapped")))
    if (len(main)!=len(keys) or len({r["mode"] for r in main})!=1 or
            {(r["group"],r["profile"],r["launch"]) for r in main}!=keys):
        raise ValueError("Missing or mixed patrol comparisons")
    for r in main:
        hits = r["hits"]
        if r["group"]=="small":
            if 100*(hits[1]-hits[5])>3*r["n"]:
                return False
            continue
        won,lost,benefit = r["radio"]
        if 100*(hits[5]-max(hits[:2])) < 3*r["n"] or won<=lost or benefit<=0 or min(r["old"])<0:
            return False
        if r["mode"] in ("deadline","aligned") and min(r["vsUnvisited"])<0:
            return False
    return True


def rebuild(work, modes):
    graph = first_fork.build_maps(work)
    settings = schedule.settings(resume.verified())
    for mode in modes:
        if schedule.run(work,graph,dict(settings,Choice=mode))!=raw(mode):
            raise ValueError("Different simulation for "+mode)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    parser.add_argument("--variant",choices=list(DIGESTS))
    args = parser.parse_args()
    start = monotonic()
    data = verified()
    modes = [args.variant] if args.variant else list(DIGESTS)
    for mode in modes:
        results = [compare(data,mode,*k) for k in product(first_fork.SETS,schedule.PROFILES,schedule.MODES)]
        for r in results:
            if args.variant or r["group"]=="six" and r["launch"] in ("paired","swapped"):
                print(json.dumps(r))
        print(mode,"passed",passed(results))
    if args.rebuild:
        with TemporaryDirectory(prefix="dda-exits-") as tmp:
            rebuild(Path(tmp),modes)
    print(f"Checked {len(data)} ten-map tables in {monotonic()-start:.3f}s")
