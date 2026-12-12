"""Check accepted origin/goal repetitions against archived native NPC movement."""
from collections import Counter, defaultdict
import json
from statistics import mean
from time import monotonic

from patrol import duet, transit

FILE = transit.FILE.with_name("native-renewal.json")
EVENTS = ("goal","exit","first","both")


def observe(frames, offers):
    previous = {}
    for sender,t,room,goal,path in offers:
        prior = previous.get(sender)
        previous[sender] = t,room,goal
        if not goal or not room or room==goal:
            continue
        repeated = (prior is not None and 0<t-prior[0]<=90 and prior[1:]==(room,goal))
        actor = frames[sender]
        if t+120>len(actor):
            continue
        route = path.changes(room,goal)
        entered, times = [], []
        last = room
        for d,f in enumerate(actor[t:t+240],1):
            if not f.room:
                break
            if f.room!=last:
                entered.append(f.room)
                times.append(d)
                last = f.room
            if f.room==goal or not f.patrol or f.goal!=goal:
                break
        label = "repeat" if repeated else "fresh"
        yield label,"goal",int(bool(entered) and entered[-1]==goal and times[-1]<=120)
        yield label,"exit",int(bool(entered) and times[0]<=120)
        if route:
            yield label,"first",int(bool(entered) and entered[0]==route[0] and times[0]<=120)
        if len(route)>=2 and t+240<=len(actor):
            yield label,"both",int(tuple(entered[:2])==route[:2])


def collect(rows):
    result = {kind:defaultdict(list) for kind in EVENTS}
    for row in rows:
        for track in row["tracks"]:
            frames = duet.frames_of(track)
            for label,event,value in observe(frames,duet.receipts(track,frames)):
                result[event][row["seed"]].append((label,value))
    return result


def rates(blocks):
    counts = Counter()
    seeds = Counter()
    for block in blocks.values():
        seeds.update(set(label for label,_ in block))
        counts.update(block)
    table = {}
    for label in ("fresh","repeat"):
        n = counts[label,0]+counts[label,1]
        if not n:
            raise ValueError("Missing exposure group")
        table[label] = dict(seeds=seeds[label],n=n,hits=counts[label,1],p=counts[label,1]/n)
    return table


def evaluate():
    batches = dict(zip(("train","original","base"),map(collect,transit.cohorts(choices=True))))
    scores = {}
    for event in EVENTS:
        reference = rates(batches["train"][event])
        pooled = sum(x["hits"] for x in reference.values())/sum(x["n"] for x in reference.values())
        scores[event] = {}
        for name,batch in batches.items():
            blocks = batch[event]
            table = rates(blocks)
            def error(split):
                return mean(mean((y-(reference[label]["p"] if split else pooled))**2
                                 for label,y in block) for block in blocks.values())
            scores[event][name] = dict(table,delta=table["repeat"]["p"]-table["fresh"]["p"],
                                        pooled=error(False),grouped=error(True))
        a,b = [scores[event][k] for k in ("original","base")]
        scores[event]["pass"] = a["delta"]*b["delta"]>0 and all(
            x["grouped"]<x["pooled"] and min(x[k]["seeds"] for k in ("fresh","repeat"))>=8 for x in (a,b))
    return scores


def verified():
    data = evaluate()
    if transit.serialize(data)!=FILE.read_text():
        raise ValueError("Native repeat observations changed")
    return data


if __name__=="__main__":
    begin = monotonic()
    for name,values in verified().items():
        print(name,json.dumps(values))
    print(f"Verified in {monotonic()-begin:.2f}s")
