"""Check or rebuild paired decisions under repeated reports and estimated arrival times."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
from itertools import product
import json
from math import fsum, inf, nextafter
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from harness.maps import SPLITS
from patrol import first_fork, report_times, schedule
from station import resume

SPLIT = ("train","validation")
NAMES = ("full","next","truncate","age","confirm")
FITTED = ("full","next","head","head_next","both")
MODES = tuple(product(schedule.PROFILES,(False,True)))
FILE = schedule.FILE.with_name("report-renewal.json")
DIGEST = 'e81732d4a70ad61b4860aebac88a92eeff96bd2dec9130d450bbcc5e8e5dea60'
DIFF = schedule.FILE.with_name("report-exits.jsonl.gz")


def received(prior, message):
    # No sender-only fields such as the current movement draw enter this clock.
    tick,actor,room,_,delivered,*path = message
    if not delivered:
        return prior
    same = (prior is not None and prior["sent"]+120==tick and
            prior["sender"]==actor and prior["room"]==room and prior["path"]==path)
    return dict(first=prior["first"] if same else tick, sent=tick, room=room, path=path, sender=actor)


def fulfillment(msg, positions):
    t,i = msg["sent"],msg["sender"]
    if t+240>1080:
        return None
    a,b = (positions[t+k,i] for k in (120,240))
    first = a==msg["path"][0]
    return int(first),int(first and b==msg["path"][1])


def check_trial(row, graph, starts, events):
    """The first branch uses only a consecutive delivered prefix. Score future visits separately."""
    log, walks, token = row["log"],row["walks"],row["token"]
    full = walks[0]["trace"]
    if len(walks)!=len(NAMES) or len(token)!=10 or len(row["preview"])!=len(log):
        raise ValueError("Incomplete paired trajectories")
    if (len(graph[full[0]])<2 or full[0]==full[1] or
            (len(graph[full[1]])<2)!=row["fallback"]):
        raise ValueError("Unmatched origins")
    for walk in walks:
        trace = walk["trace"]
        if (len(trace)!=20 or trace[:2]!=full[:2] or not 0<=walk["score"]<=nextafter(1.,inf) or
                any(a!=b and b not in graph[a] for a,b in zip(trace,trace[2:]))):
            raise ValueError("Invalid room change")
        actual = next((k for k,r in enumerate(token) if r in trace[2*k:2*k+2]),10)
        if actual!=walk["when"]:
            raise ValueError("First contact changed")
    clock = list(starts)
    positions = {(r[0],r[1]):r[2] for r in log}
    latest,issued = [None,None],[None,None]
    first = None
    for j,message in enumerate(log):
        t,i,room,choosing,sent,*path = message
        other = 1-i
        if (t>1080 or (t,i)!=min((v,a) for a,v in enumerate(clock)) or
                room!=full[2*((t+119)//120)+i] or len(path)!=4 or
                choosing not in (0,1) or sent not in (0,1)):
            raise ValueError("Poll order or measured room disagrees")
        clock[i] += 120
        preview = row["preview"][j]
        if choosing:
            if preview not in graph[room] or any(b not in graph[a] for a,b in zip([room]+path,path)):
                raise ValueError("Impossible announced walk")
        elif path!=issued[i] or preview!=-1:
            raise ValueError("A pending walk silently changed")
        issued[i] = path
        # Both actors move before either decides. The first actor cannot report to an
        # uninitialized listener, including the tick the other actor first starts.
        last = t-(t-starts[other])%120
        ready = t>starts[other] or t==starts[other] and i==1
        if sent!=bool(ready and (row["radio"] or positions[last,other]==room)):
            raise ValueError("Credited a report outside delivery conditions")
        msg = latest[i]
        if choosing and msg:
            repeated = msg["first"]<msg["sent"]
            follow = fulfillment(msg,positions)
            key = "repeat" if repeated else "fresh"
            counts = events[key]
            counts["n"] += 1
            if follow is not None:
                counts["known"] += 1
                counts["first"] += follow[0]
                counts["both"] += follow[1]
            if first is None and path[0]!=preview:
                if row["first"]!=j or (t+119)//120-(msg["sent"]+119)//120>2:
                    raise ValueError("Wrong first exit or stale route")
                cut = 2*(t//120+1)
                if full[:cut]!=walks[1]["trace"][:cut]:
                    raise ValueError("Earlier physical divergence")
                due = [positions[u,other] for u in range(msg["sent"]+120,1081,120)]
                first = dict(at=t,actor=i,room=room,receipt=msg,full=path[0],short=preview,
                             active=walks[0]["when"]*120>t, changedTailEarlier=row["suffix"]>=0,
                             follow=follow, direct=preview in msg["path"][1:] and preview!=msg["path"][0],
                             later=preview in full[cut:], peerVisited=preview in due)
        elif choosing and path[0]!=preview:
            raise ValueError("Undelivered report affected the decision")
        latest[other] = received(latest[other],message)
    if min(clock)<=1080:
        raise ValueError("Truncated sender history")
    if first is None and (row["first"]!=-1 or walks[0]!=walks[1]):
        raise ValueError("Difference not explained by received plans")
    return first


def scores(rows):
    return dict(n=len(rows),hits=[sum(w[i]["when"]<10 for w in rows) for i in range(5)],
                expected=[round(fsum(w[i]["score"] for w in rows),8) for i in range(5)],
                masks=masks(rows),best=round(fsum(max(w["score"] for w in group) for group in rows),8))


def masks(rows):
    counts = [0]*32
    for walks in rows:
        counts[sum((w["when"]<10)<<i for i,w in enumerate(walks))] += 1
    return counts


def analyze(split, raw, maps, settings, fitted=False):
    """Keep summary tables and auditable first differences, hash all unchanged cases too."""
    cases = defaultdict(list)
    counts = defaultdict(lambda:dict(fresh=Counter(),repeat=Counter()))
    records = []
    stamps = {}
    expected = iter(product(SPLITS[split],range(2048),schedule.PROFILES,(False,True)))
    for line in raw.splitlines():
        r = json.loads(line)
        name,index,p,swapped = (r[k] for k in ("name","index","profile","swapped"))
        offset = (0 if split=="train" else 4)+SPLITS[split].index(name)
        if next(expected,None)!=(name,index,p,swapped) or r["seed"]!=(2420101 if fitted else 2410101)+1000*offset:
            raise ValueError("Missing or out-of-order trial")
        if (r["radio"]!=((index//2*4+index%2)%5!=0) or not 0<=r["pair"]<16 or
                index%2 and len(set(r["token"]))!=1):
            raise ValueError("Changed radio, schedule or mobility assignment")
        identity = (r["pair"],r["token"],r["walks"][0]["trace"][:2])
        if identity!=stamps.setdefault((name,index),identity):
            raise ValueError("Unmatched starts")
        times = settings["Pairs"][r["pair"]]
        k = (name,p,swapped,r["radio"],r["fallback"])
        event = check_trial(r,maps[split][name],times[::-1] if swapped else times,counts[k])
        cases[k].append(r["walks"])
        if event:
            records.append(dict(split=split,fitted=fitted,name=name,index=index,profile=p,swapped=swapped,
                                radio=r["radio"],fallback=r["fallback"],choice=event,
                                when=[w["when"] for w in r["walks"]],
                                gap=r["walks"][0]["score"]-r["walks"][1]["score"]))
    if next(expected,None) is not None:
        raise ValueError("Short map schedule")
    for name in SPLITS[split]:
        if Counter(v[0] for (m,_),v in stamps.items() if m==name)!=Counter({j:128 for j in range(16)}):
            raise ValueError("Unbalanced onset pairs")
    tables = [dict(name=k[0],profile=k[1],swapped=k[2],radio=k[3],fallback=k[4],
                   events=counts[k],**scores(group)) for k,group in sorted(cases.items())]
    return dict(digest=sha256(raw).hexdigest(),tables=tables,fitted=fitted),records


def combine(tables):
    return dict(n=sum(r["n"] for r in tables),
                best=round(fsum(r["best"] for r in tables),7),
                hits=[sum(r["hits"][i] for r in tables) for i in range(5)],
                expected=[round(fsum(r["expected"][i] for r in tables),7) for i in range(5)])


def radio_scores(data):
    return [combine([r for r in data["tables"] if r["radio"] and (r["profile"],r["swapped"])==k])
            for k in MODES]


def margins(data):
    rows = radio_scores(data)
    controls = (0,1,3) if data["fitted"] else (0,1)
    names = FITTED if data["fitted"] else NAMES
    return {name:min(r["expected"][i]-max(r["expected"][k] for k in controls) for r in rows)
            for i,name in enumerate(names) if i not in controls}


def selection(data):
    margin = margins(data)
    best = max(margin,key=margin.get)
    return best if margin[best]>0 else None


def qualifies(data, candidate):
    if candidate is None or margins(data)[candidate]<=0:
        return False
    i = (FITTED if data["fitted"] else NAMES).index(candidate)
    controls = (0,1,3) if data["fitted"] else (0,1)
    total = combine(radio_scores(data))
    per_map = [combine([r for r in data["tables"] if r["radio"] and r["name"]==name])
               for name in SPLITS["validation"]]
    return (all(r["expected"][i]>=max(r["expected"][k] for k in controls) for r in per_map)
            and total["hits"][i]>max(total["hits"][k] for k in controls))


def summary(data,records,profile,swapped):
    tables = [r for r in data["tables"] if r["radio"] and (r["profile"],r["swapped"])==(profile,swapped)]
    rows = [r for r in records if r["radio"] and (r["profile"],r["swapped"])==(profile,swapped)]
    result = combine(tables)
    for label in ("fresh","repeat"):
        aggregate = Counter()
        for r in tables:
            aggregate.update(r["events"][label])
        batch = [r for r in rows if (r["choice"]["receipt"]["first"]<r["choice"]["receipt"]["sent"])==(label=="repeat")]
        result[label] = dict(counts=dict(aggregate),changed=len(batch),
                             active=sum(r["choice"]["active"] for r in batch),
                             direct=sum(r["choice"]["direct"] for r in batch),
                             peer=sum(r["choice"]["peerVisited"] for r in batch if r["choice"]["direct"]),
                             skipped=sum(not r["choice"]["later"] for r in batch if r["choice"]["direct"]),
                             wins=sum(r["when"][0]<10==r["when"][1] for r in batch),
                             losses=sum(r["when"][1]<10==r["when"][0] for r in batch),
                             gap=round(fsum(r["gap"] for r in batch),6))
    return result


def cell(r):
    return tuple(r[k] for k in ("name","profile","swapped","radio","fallback"))


def validate(split,data,records):
    keys = {cell(r) for r in data["tables"]}
    pending = set(product(SPLITS[split],schedule.PROFILES,(False,True),(False,True)))
    totals = Counter()
    grouped = defaultdict(list)
    seen = set()
    for r in records:
        c = r["choice"]
        msg = c["receipt"]
        key = cell(r)
        ident = key[:3]+(r["index"],)
        if (r["split"]!=split or r["fitted"]!=data["fitted"] or key not in keys or ident in seen
                or not 0<=r["index"]<2048 or not 0<msg["first"]<=msg["sent"]<=c["at"]<=1080
                or (msg["sent"]-msg["first"])%120 or msg["sender"]!=1-c["actor"]
                or c["full"]==c["short"] or len(r["when"])!=5 or not all(0<=t<=10 for t in r["when"])
                or c["active"]!=(r["when"][0]*120>c["at"]) or not -1<=r["gap"]<=1):
            raise ValueError("Invalid or duplicate first difference")
        seen.add(ident)
        grouped[key].append(r)
    for r in data["tables"]:
        key = cell(r)
        n = r["n"]
        if (key not in keys or key[:4] not in pending or n<=0 or
                key[-1] and key[0]!="deep_close_combat_3"):
            raise ValueError("Unexpected map or opening")
        keys.remove(key)
        totals[key[:4]] += n
        if (not schedule.valid_counts(r["masks"],32,n) or
                r["hits"]!=[schedule.count(r["masks"],k) for k in range(5)] or
                len(r["expected"])!=5 or not all(0<=x<=r["best"]<=n for x in r["expected"])):
            raise ValueError("Score outside paired totals")
        for label in ("fresh","repeat"):
            e = Counter(r["events"][label])
            if not 0<=e["both"]<=e["first"]<=e["known"]<=e["n"]<=18*n:
                raise ValueError("Invalid receipt window")
        diffs = grouped[key]
        # Every discordant contact must have an earlier branch. Reconstruct both
        # directions separately, including pairs that cancel out in the mean.
        for flag in (1,2):
            count = sum(v for m,v in enumerate(r["masks"]) if m%4==flag)
            changes = [v for v in diffs if ((v["when"][0]<10)+2*(v["when"][1]<10))==flag]
            if len(changes)!=count or not all(v["choice"]["active"] for v in changes):
                raise ValueError("Missing first difference before contact")
        if abs(fsum(v["gap"] for v in diffs)-(r["expected"][0]-r["expected"][1]))>1e-6:
            raise ValueError("Expected gains disagree")
    if totals!=Counter({key:1638 if key[3] else 410 for key in pending}):
        raise ValueError("Missing map, speed or starting order")


def encode(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()+b"\n"


def generate(work):
    graph = first_fork.build_maps(work)
    maps = json.loads(graph.read_bytes())
    params = schedule.settings(resume.verified())
    data = dict(settings=params,exposure={})
    exits = []
    for fitted,group in enumerate(("rules","timing")):
        data[group] = {}
        for split in SPLIT:
            config = dict(params,Choice="renewal-"+split)
            if fitted:
                config["Delivery"] = report_times.estimate(data["exposure"]["train"])
            raw = schedule.run(work,graph,config)
            result,records = analyze(split,raw,maps,params,bool(fitted))
            validate(split,result,records)
            data[group][split] = result
            exits.extend(records)
            if not fitted:
                data["exposure"][split] = report_times.counts(raw)
    blob = b"".join(map(encode,exits))
    data["exits"] = sha256(blob).hexdigest()
    return encode(data),blob


def verified(rebuild=False):
    raw = FILE.read_bytes()
    blob = gzip.decompress(DIFF.read_bytes())
    if rebuild:
        with TemporaryDirectory() as tmp:
            if generate(Path(tmp))!=(raw,blob):
                raise ValueError("Replay differs from saved results")
    if sha256(raw).hexdigest()!=DIGEST:
        raise ValueError("Renewal experiment changed")
    data = json.loads(raw)
    if data["exits"]!=sha256(blob).hexdigest() or data["settings"]!=schedule.settings(resume.verified()):
        raise ValueError("Stale decisions or shifted clocks")
    records = defaultdict(list)
    for line in blob.splitlines():
        r = json.loads(line)
        records[r["fitted"],r["split"]].append(r)
    for fitted,group in enumerate(("rules","timing")):
        for split in SPLIT:
            validate(split,data[group][split],records[bool(fitted),split])
    return data,records


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true",help="Recompile and reproduce every paired trajectory")
    parser.add_argument("--split",choices=SPLIT)
    parser.add_argument("--details",action="store_true",help="Include first-exit diagnostics and fallback starts")
    args = parser.parse_args()
    start = monotonic()
    data,records = verified(args.rebuild)
    print("By first hop",report_times.estimate(data["exposure"]["train"]))
    print("Validation losses (pooled, grouped)",report_times.brier(**data["exposure"]))
    for fitted,group in enumerate(("rules","timing")):
        table = data[group]
        candidate = selection(table["train"])
        print(group,FITTED if fitted else NAMES,"train",candidate,"advance",qualifies(table["validation"],candidate))
        for split in SPLIT:
            if args.split and args.split!=split:
                continue
            rows = table[split]
            diffs = records[bool(fitted),split]
            print(split,len(diffs),"first exits, worst expected margins",margins(rows))
            for mode,r in zip(MODES,radio_scores(rows)):
                value = summary(rows,diffs,*mode) if args.details else r
                print(*mode,json.dumps(value))
            if args.details:
                print("Fallback",combine([r for r in rows["tables"] if r["fallback"]]))
    print(f"Verified in {monotonic()-start:.2f}s")


if __name__=="__main__":
    main()
