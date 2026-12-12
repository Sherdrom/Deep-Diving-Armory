"""Cross-tabulate earlier team sightings and existing paired five-person mission outcomes."""
from collections import Counter, defaultdict
import json
from time import monotonic

from station.contact_clock import paired_rows, rank, times

WINDOWS = ("six","common")
EVENTS = ("first","both")
ORDERS = ("other","hand","tie","unknown")
OUTCOMES = ("otherOnly","handOnly","bothWon","bothLost")


def clocks(row,stop):
    if row["trace"][-1][0]<stop:
        raise ValueError("Incomplete observation window")
    visible = sorted(t["tracked"] for t in times(row,30,stop) if "tracked" in t)
    return dict(zip(EVENTS,visible))


def outcome(hand,other):
    if any(x not in ("wipe","withdraw","draw") for x in (hand,other)):
        raise ValueError("Unknown mission result")
    if hand==other=="draw":
        return "bothLost"
    return "otherOnly" if hand=="draw" else "handOnly" if other=="draw" else "bothWon"


def pairs():
    groups = defaultdict(dict)
    for row in paired_rows():
        groups[row["seed"]][row["arm"]] = row
    for seed,group in sorted(groups.items()):
        hand = group.pop("patrol")
        for arm,other in group.items():
            common = min(r["trace"][-1][0] for r in (hand,other))
            result = outcome(hand["end"],other["end"])
            for window,end in zip(WINDOWS,(360,common)):
                a,b = [clocks(r,end) for r in (hand,other)]
                yield dict(seed=seed,arm=arm,window=window,end=end,result=result,hand=a,other=b,
                           orders={event:rank(a,b,event) for event in EVENTS})


def summarize(rows):
    tables = defaultdict(Counter)
    seen = set()
    for row in rows:
        key = row["seed"],row["arm"],row["window"]
        if key in seen or row["window"] not in WINDOWS or row["result"] not in OUTCOMES:
            raise ValueError("Unexpected comparison")
        seen.add(key)
        for event in EVENTS:
            k = row["seed"]//100*100,row["arm"],row["window"],event
            tables[k][row["orders"][event],row["result"]] += 1
    expected = {(batch,arm,window,event) for batch,arm in
                [(21000,"progress"),(21600,"uniform"),(21600,"distance")]
                for window in WINDOWS for event in EVENTS}
    if set(tables)!=expected or any(sum(t.values())!=16 for t in tables.values()):
        raise ValueError("Incomplete contact comparison")
    return {k:{o:[t[o,r] for r in OUTCOMES] for o in ORDERS} for k,t in sorted(tables.items())}


if __name__=="__main__":
    start = monotonic()
    print(OUTCOMES)
    for key,data in summarize(pairs()).items():
        print(*key,json.dumps(data))
    print(f"Verified in {monotonic()-start:.2f}s")
