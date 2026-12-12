"""Replay visits to rooms next to each starting room. All judgments are retrospective."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from time import monotonic
from zipfile import ZipFile

from harness import pair_budget
from patrol import reach


def opening(row,nodes):
    f = row["fixture"]
    start,initial = f["home"],f["target"]
    ids = row["hunters"]+[row["entrant"]]
    history = row["movement"]
    end = row["at90"]
    rooms = {p[0] for p in nodes.values()}
    nearby = {nodes[k][0] for room,_,links in nodes.values() if room==start
              for k in links if nodes[k][0]!=start}
    if (not nearby or len(ids)!=f["hunters"]+1 or len(ids)!=len(set(ids))
            or history[0]!=[0]+[start]*f["hunters"]+[initial]
            or history[-1][1:]!=[end["final"][str(i)]["hull"] for i in ids]
            or not row["ticks"]<=end["ticks"]<=5400):
        raise ValueError("Unmatched hunt fixture or endpoint")
    previous = -1
    visited = {}
    first = []
    contact = None
    moved = False
    for tick,*positions in history:
        if (len(positions)!=len(ids) or not previous<tick<=end["ticks"] or tick%30
                or not set(positions)<=rooms):
            raise ValueError("Unmatched movement sample")
        previous = tick
        actors = positions[:-1]
        moved |= positions[-1]!=initial
        if contact is None and positions[-1] in actors:
            contact = tick
        if not first:
            first = sorted(set(actors)-{start})
        for room in set(actors)&nearby:
            visited.setdefault(room,tick)
    return dict(seed=row["seed"],arm=row["arm"],solo=len(ids)==2,win=end["win"],ticks=end["ticks"],
                start=start,neighbors=sorted(nearby),first=first,visited=visited,
                initial=initial,adjacent=initial in nearby,moved=moved,shared=contact)


def replay():
    with ZipFile(pair_budget.ARCHIVE) as archive:
        raw = archive.read("hunt.jsonl")
    if sha256(raw).hexdigest()!=pair_budget.COHORTS["hunt"][2]:
        raise ValueError("Unexpected mission input")
    rows = list(map(json.loads,raw.splitlines()))
    list(pair_budget.paired(rows,"hunt"))
    with ZipFile(pair_budget.ARCHIVE.with_name("station-survey-native.zip")) as archive:
        networks = reach.networks(reach.read(archive,"network"))
    return [opening(r,networks[r["fixture"]["layout"]]) for r in rows]


def summary(rows):
    result = Counter()
    for r in rows:
        result["n"] += 1
        result["wins"] += r["win"]
        result["adjacent"] += r["adjacent"]
        result["adjacentWins"] += r["adjacent"] and r["win"]
        result["winsWithoutSharedRoom"] += r["win"] and r["shared"] is None
        result["lossesWithoutSharedRoom"] += not r["win"] and r["shared"] is None
        result["lossesAtUnvisitedNeighbor"] += (not r["win"] and r["adjacent"] and not r["moved"]
                                                and r["initial"] not in r["visited"])
    return dict(result)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int,choices=range(17152,17168))
    args = parser.parse_args()
    start = monotonic()
    data = replay()
    for arm in ("patrol","wing","station"):
        for solo in (True,False):
            print(arm,"solo" if solo else "pair",summary([r for r in data if r["arm"]==arm and r["solo"]==solo]))
    for row in data:
        if row["seed"]==args.seed:
            print(json.dumps(row))
    print(f"Verified in {monotonic()-start:.2f}s")
