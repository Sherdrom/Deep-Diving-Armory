"""Rebuild indoor distance bands, then check delivered-prefix exploration offline."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZipFile

from harness.maps import SPLITS
from patrol import continuation, first_fork, reach, readiness, receipt_order, schedule, waypoint_clock
from station import connectivity, second_contact

CALIBRATION = "591607b4ecb30999d05322d500cd4bf6f1cf5988eb7d4708c3122960f1546b23"
TABLE = schedule.FILE.with_name("waypoint-train.jsonl")
DIGEST = "5d516e305e56d8300fc7cf70d1d8dc2e25dcc5dc1bf151e9b18335190d992d36"


def table(name,frame):
    graph = reach.indoors(frame)
    links = connectivity.local_graph(name,frame)
    centres = {k:(x,y) for k,x,y,_,_ in frame["rooms"]}
    authored = list(connectivity.match_hulls(name,frame["rooms"]).values())
    attached = {r for r,_,neighbours in graph.values() for n in neighbours if graph[n][0]!=r}
    ids = authored + sorted(attached-set(authored))
    if len(ids)!=len(links):
        raise ValueError("Runtime hull order changed")
    entries = []
    for i,exits in enumerate(links):
        source = ids[i]
        for previous in [-1,*exits]:
            point = waypoint_clock.origin(graph,centres[source],ids[previous] if previous>=0 else 0,source)
            for j in exits:
                band = waypoint_clock.band(graph,source,point,ids[j])
                entries.append([previous,i,j,band if band is not None else 3])
    return entries


def distances(names):
    with ZipFile(second_contact.STATION) as z:
        raw = z.read("calibration.jsonl")
        if sha256(raw).hexdigest()!=CALIBRATION:
            raise ValueError("Changed native waypoint scans")
        data = list(reach.read(z,"network"))+list(map(json.loads,raw.splitlines()))
    result = {}
    for r in data:
        name = r["name"]
        if name not in names:
            continue
        for field in ("first","second"):
            values = table(name,r[field])
            if result.setdefault(name,values)!=values:
                raise ValueError(f"Inconsistent waypoint distances in {name}")
    if set(names)!=result.keys():
        raise ValueError("Missing native map")
    return result


def parameters():
    reports,eligible = waypoint_clock.screen()
    if not eligible or reports["last"]["probabilities"]!=reports["native"]["probabilities"]:
        raise ValueError("No validated distance model")
    curves = [reports["last"]["probabilities"][i] for i in range(3)]
    return continuation.settings(readiness.verified()[0]),curves


def run(work,graph,params,curves,split,winner):
    bands = distances(SPLITS[split])
    forecast = dict(Crossing=curves,Bands=bands)
    return schedule.run(work,graph,dict(params,Choice="waypoint-"+split,Variant=winner,Waypoints=forecast))


def review(raw,split,winner):
    rows = list(map(json.loads,raw.splitlines()))
    receipt_order.check(rows,split,range(5) if split=="train" else [0,winner],{2,3,4})
    report = continuation.summarize(rows)
    return report,continuation.choose(report)


def verified(rebuild=False):
    raw = TABLE.read_bytes()
    if sha256(raw).hexdigest()!=DIGEST:
        raise ValueError("Different distance study")
    if rebuild:
        with TemporaryDirectory() as folder:
            work = Path(folder)
            graph = first_fork.build_maps(work)
            params,curves = parameters()
            if run(work,graph,params,curves,"train",None)!=raw:
                raise ValueError("Rebuilt distance study disagrees")
    return review(raw,"train",None)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    reports,winner = verified(parser.parse_args().rebuild)
    for r in reports:
        print(json.dumps(r))
    print("Selected for validation",winner)
    print("seconds",round(monotonic()-start,3))
