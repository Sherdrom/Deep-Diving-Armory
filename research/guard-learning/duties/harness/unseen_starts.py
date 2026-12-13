"""Inventory openings. Neither terminal results nor role performance is used for selection."""
from argparse import ArgumentParser
import gzip
import json
from pathlib import Path
from zipfile import ZipFile

from patrol import handoff, route_native

ROOT = Path(__file__).resolve().parents[1]
ARCHIVED_OPENINGS = ROOT / "archives" / "archived-openings.jsonl"
TYPES = (".jsonl", ".jsonl.gz", ".unverified")


def rows(stream):
    for line in stream:
        if b'"fixture"' not in line:
            continue
        r = json.loads(line)
        f = r.get("fixture") if isinstance(r,dict) else None
        if isinstance(f,dict) and f.get("layout") in route_native.ROOMS:
            yield r.get("seed"), r.get("tier",9), f


def sources():
    # Keep development layouts out of holdouts even without the retired trial logs.
    with ARCHIVED_OPENINGS.open("rb") as raw:
        yield from rows(raw)
    for path in sorted((ROOT/"archives").glob("*.zip")):
        with ZipFile(path) as z:
            for name in z.namelist():
                if name.endswith(TYPES):
                    with z.open(name) as raw:
                        if name.endswith(".gz"):
                            with gzip.GzipFile(fileobj=raw) as f:
                                yield from rows(f)
                        else:
                            yield from rows(raw)
    for path in sorted((ROOT/"results").rglob("*")):
        if path.name.endswith(TYPES) and path.is_file():
            with (gzip.open if path.suffix==".gz" else open)(path,"rb") as f:
                yield from rows(f)


def hunt_key(f, tier):
    # This is the original split-duty exclusion key. Omit the hunter loadout.
    return (f["layout"],f["home"],f["target"],f["hunters"],tier,f["side"],f["entrantKit"])


def inventory(data):
    station, hunts, used = set(), set(), set()
    for seed,tier,f in data:
        if {"elite","hunter","goal"} <= f.keys():
            station.add((f["layout"], f["elite"], f["hunter"], f["goal"]))
        elif {"hunters","home","target"} <= f.keys():
            if tier not in (8,9):
                raise ValueError("Invalid hunt tier")
            hunts.add(hunt_key(f,tier))
        else:
            continue
        if type(seed) is int:
            used.add(seed)
    return station, hunts, used


def capacity(layout, station, hunts):
    previous = {k[:3] for k in hunts}
    result = {}
    for (en,hn),items in sorted(handoff.layouts(layout).items()):
        result[f"{int(en)}{int(hn)}"] = sum((layout,*item) not in station for item in items)
    openings = route_native.starting_rooms(layout)
    geometry = {(layout, home, target) for home,targets in openings for layer in targets for target in layer}
    totals = dict(geometry=len(geometry), fresh=len(geometry-previous), byHops=[])
    for steps in range(3):
        possible = {(layout, h, t) for h,options in openings for t in options[steps]}
        totals["byHops"].append(dict(n=len(possible), new=len(possible-previous)))
    return dict(station=result, hunt=totals)


def tier(seed):
    return 8+((seed^(seed>>1)^(seed>>3))&1)


def propose(used, prior, base, blocks, limit=4096):
    if base<0 or base%16 or blocks<1 or limit<1:
        raise ValueError("Use complete balanced groups of 16")
    chosen = set()
    pools = []
    for slot in range(16):
        bucket = []
        for i in range(limit):
            seed = base+slot+16*i
            if seed in used:
                continue
            key = hunt_key(route_native.opening(seed),tier(seed))
            if key in prior or key in chosen:
                continue
            chosen.add(key)
            bucket.append(seed)
            if len(bucket) == blocks:
                break
        if len(bucket) != blocks:
            raise ValueError(f"Not enough unseen configurations in stratum {slot}")
        pools.append(bucket)
    return [list(seeds) for seeds in zip(*pools)]


def station_offsets(station, blocks):
    """Each row is in the same map and two-distance order as handoff.fixture."""
    if blocks < 1:
        raise ValueError("Need at least one block")
    pools = []
    for slot in range(8):
        name = list(route_native.ROOMS)[slot%2]
        options = handoff.layouts(name)[bool(slot&2),bool(slot&4)]
        offsets = [i for i,f in enumerate(options) if (name,*f) not in station]
        if len(offsets) < blocks:
            raise ValueError(f"Too few distinct station starts in stratum {slot}")
        pools.append(offsets[:blocks])
    return [list(offsets) for offsets in zip(*pools)]


def exposure(groups, hunts):
    previous = {k[:3] for k in hunts}
    seen = set()
    summary = []
    for seeds in groups:
        geom = {hunt_key(route_native.opening(i),tier(i))[:3] for i in seeds}
        summary.append(dict(distinct=len(geom), historical=len(geom & previous),
                            earlierBlock=len(geom & seen), fresh=len(geom-previous-seen)))
        seen.update(geom)
    return summary


def report(blocks=0,base=28160):
    station,hunts,used = inventory(sources())
    # Also reserve the two pilot fixtures and the isolated probe in handoff.py.
    # They are not five-person results and may have no surviving records.
    pilots = (6000,6001,6006)
    for seed in pilots:
        f = handoff.fixture(seed,6000)
        station.add((f["layout"],f["elite"],f["hunter"],f["goal"]))
        used.add(seed)
    # This fixture was attempted but stopped before release. It has no JSONL result.
    aborted = 27911
    used.add(aborted)
    hunts.add(hunt_key(route_native.opening(aborted), tier(aborted)))
    result = {name:capacity(name, station,hunts) for name in route_native.ROOMS}
    result["excluded"] = dict(station=len(station),hunt=len(hunts),seeds=len(used),
                              aborted=[aborted],reserved=list(pilots))
    if blocks:
        groups = propose(used,hunts,base,blocks)
        result["development"] = dict(huntSeeds=groups,geometryOverlap=exposure(groups,hunts),
                                     stationLayoutOffsets=station_offsets(station,blocks))
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--blocks",type=int,default=0)
    parser.add_argument("--base",type=int,default=28160)
    args = parser.parse_args()
    print(json.dumps(report(args.blocks,args.base),indent=2))
