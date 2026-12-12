"""Replay the first differing exit in each opening, including a one-change counterfactual."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from math import fsum, isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import first_fork, promise_screen, schedule
from station import resume

FILE = schedule.FILE.with_name("first-difference.jsonl.gz")
ROWS = "5cdd5e39a3e9a52f3e07abb5e70d41527abba3ed0fd9b7d94cd9b1799775780f"
MAPS = "84688e298ed4fd7af935c262f9706578cbf8b0d80fddfca52d97a32ee47f339b"
ARMS = ("original","silent","revised","single")
BITS = (2,4,5)
FEATURES = ("sameStep","first","oldSeen","newSeen","oldLeaf","newLeaf","peerUsesOld","near")
LAYOUTS = {k:group for group,names in first_fork.SETS.items() for k in names}


def map_bytes(path):
    groups = json.loads(path.read_bytes())
    graphs = {k:g for group in groups.values() for k,g in group.items() if k in LAYOUTS}
    return json.dumps(graphs,sort_keys=True).encode()


def inputs():
    with gzip.open(FILE,"rb") as f:
        maps,raw = f.readline().rstrip(),f.read()
    if sha256(maps).hexdigest()!=MAPS or sha256(raw).hexdigest()!=ROWS:
        raise ValueError("Different graph or first-choice archive")
    return json.loads(maps),raw


def valid_path(graph, room, plan):
    return len(plan)==4 and all(b in graph[a] for a,b in zip([room]+plan,plan))


def decision(row, graph, starts):
    """Reconstruct only visits and messages available before the first difference."""
    prefix = row["prefix"]
    alternate = row["alternative"]
    trace = row["original"]["trace"]
    if not prefix:
        if alternate is not None or any(row[a]!=row["original"] for a in ("single","revised")):
            raise ValueError("Changed outcome with identical plans")
        return None
    def room_at(i,t):
        last = starts[i]+((t-starts[i])//120)*120
        sample = (last+119)//120 if t>=starts[i] else 0
        return trace[2*sample+i]
    visits = [[],[]]
    issued, latest = [None,None], [None,None]
    clock = list(starts)
    for tick,actor,here,deciding,delivered,*plan in prefix:
        other = 1-actor
        if ((tick,actor)!=min((t,i) for i,t in enumerate(clock)) or tick>1080 or
                room_at(actor,tick)!=here or deciding not in (0,1) or
                (deciding and not valid_path(graph,here,plan))):
            raise ValueError("Out-of-order or invalid personal history")
        if not deciding and plan!=issued[actor]:
            raise ValueError("A held plan changed before its next decision")
        clock[actor] += 120
        visits[actor].append(here)
        issued[actor] = plan
        possible = (row["radio"] or here==room_at(other,tick)) and (
                    tick>starts[other] or tick==starts[other] and actor==1)
        if delivered!=possible:
            raise ValueError("Unreceived report credited to planner")
        if delivered:
            latest[other] = (tick,here,plan)
    if latest[actor] is None or not deciding or not valid_path(graph,here,alternate) or plan[0]==alternate[0]:
        raise ValueError("Unexplained first exit")
    sent,peer,route = latest[actor]
    old,new = plan[0],alternate[0]
    age = tick//120-sent//120
    if age<=2 and new in [peer,*route]:
        raise ValueError("Changed despite conflict with the private choice")
    # Both decisions follow all samples through this tick, including equal-time arrivals.
    stop = 2*(tick//120+1)
    if any(row[k]["trace"][:stop]!=trace[:stop] for k in ("revised","single")):
        raise ValueError("Path diverged before the decision")
    history = visits[actor]
    return dict(tick=tick, actor=actor, history=history, sent=sent, peer=peer, route=route,
                old=plan, new=alternate, sameStep=age==0, first=len(history)==1,
                oldSeen=old in history, newSeen=new in history,
                oldLeaf=len(graph[old])==1, newLeaf=len(graph[new])==1,
                peerUsesOld=old in [peer,*route], near=peer==here or peer in graph[here])


def validate_walk(row,graph):
    token = row["token"]
    if len(token)!=10 or not all(0<=i<len(graph) for i in token) or any(
            a!=b and b not in graph[a] for a,b in zip(token,token[1:])):
        raise ValueError("Invalid marker trace")
    origin = row["original"]["trace"][:2]
    for arm in ARMS:
        w = row[arm]
        trace = w["trace"]
        if (len(trace)!=20 or trace[:2]!=origin or not 0<=w["score"]<=1 or
                any(a!=b and b not in graph[a] for a,b in zip(trace,trace[2:]))):
            raise ValueError("Invalid movement trace")
        observed = next((t for t,r in enumerate(token) if r in trace[2*t:2*t+2]),10)
        if observed!=w["when"]:
            raise ValueError("Discovery time disagrees with observed positions")


def project(mask):
    return (mask>>2 & 1) | ((mask>>4 & 3)<<1)


def replay():
    graphs,raw = inputs()
    starts = schedule.settings(resume.verified())["Pairs"]
    prior = promise_screen.validated(conflict=True)
    samples = defaultdict(list)
    allocation, identity = {}, {}
    for line in raw.splitlines():
        r = json.loads(line)
        pair, index = r["pair"],r["index"]
        k = r["name"],r["profile"],r["swapped"],r["radio"]
        if not 0<=index<1024 or pair!=allocation.setdefault(index,pair):
            raise ValueError("Different opening allocation")
        control = (r["radio"],r["original"]["trace"][:2],r["token"])
        if control!=identity.setdefault((r["name"],index),control):
            raise ValueError("Different paired start or marker")
        graph = graphs[r["name"]]
        validate_walk(r,graph)
        times = starts[pair][::-1] if r["swapped"] else starts[pair]
        r["choice"] = decision(r,graph,times)
        samples[k].append(r)
    if len(samples)!=2*len(prior) or len(identity)!=len(LAYOUTS)*1024:
        raise ValueError("Incomplete map or launch schedule")
    for reference in prior:
        for swapped in (False,True):
            key = reference["name"],reference["profile"],swapped,reference["radio"]
            rows = samples[key]
            j = 2+int(swapped)
            counts = Counter()
            for mask,n in enumerate(reference["joint"][j]):
                counts[project(mask)] += n
            actual = Counter(sum((r[a]["when"]<10)<<i for i,a in enumerate(ARMS[:3])) for r in rows)
            if (actual != +counts or len(rows)!=len({r["index"] for r in rows}) or
                    Counter(r["pair"] for r in rows) != +Counter(dict(enumerate(reference["frequencies"])))):
                raise ValueError("Lost paired outcomes or opening")
            for a,bit in zip(ARMS,BITS):
                if not isclose(fsum(r[a]["score"] for r in rows),reference["expected"][j][bit],rel_tol=1e-12):
                    raise ValueError("Integrated marker result changed")
    return [r for group in samples.values() for r in group]


def difference(rows,arm):
    plus = [r for r in rows if r[arm]["when"]<10==r["original"]["when"]]
    minus = [r for r in rows if r["original"]["when"]<10==r[arm]["when"]]
    def covered(batch, winner, other):
        return sum(r["token"][r[winner]["when"]] in r[other]["trace"] for r in batch)
    return dict(gain=len(plus), loss=len(minus), delta=len(plus)-len(minus),
                foundRoom=[covered(plus,arm,"original"),covered(minus,"original",arm)],
                expected=round(fsum(r[arm]["score"]-r["original"]["score"] for r in rows),6))


def summary(rows):
    changed = [r for r in rows if r["choice"]]
    active = [r for r in changed if r["choice"]["tick"]<120*r["original"]["when"]]
    def score(group):
        return dict(n=len(group),single=difference(group,"single"),revised=difference(group,"revised"))
    stats = dict(n=len(rows), active=len(active), changed=score(changed),
                 old=sum(r["original"]["when"]<10 for r in rows),
                 rescueBoth=sum(r["single"]["when"]<10 and r["revised"]["when"]<10
                                for r in changed if r["original"]["when"]==10))
    stats["remaining"] = {str(lo):score([r for r in changed if lo<=(1080-r["choice"]["tick"])//120<=hi])
                          for lo,hi in ((0,1),(2,3),(4,9))}
    stats["features"] = {f:[score([r for r in changed if r["choice"][f]==b]) for b in (False,True)]
                         for f in FEATURES}
    return stats


def consistent(a,b):
    def direction(g):
        d = g["single"]
        return 0 if g["n"]<100 or d["delta"]*d["expected"]<=0 else (1 if d["delta"]>0 else -1)
    def signs(stats,key):
        return [direction(g) for g in stats["features"][key]]
    return [k for k in FEATURES if signs(a,k) in ([1,-1],[-1,1]) and signs(a,k)==signs(b,k)]


def group(rows, speed, swapped, maps="six"):
    return [r for r in rows if LAYOUTS[r["name"]]==maps and r["profile"]==speed and r["swapped"]==swapped]


def rebuild(work):
    graph = first_fork.build_maps(work)
    new = schedule.run(work, graph, dict(schedule.settings(resume.verified()),Differences=True))
    maps,raw = inputs()
    if map_bytes(graph)!=json.dumps(maps,sort_keys=True).encode() or raw!=new:
        raise ValueError("Regenerated first-choice traces differ")


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    parser.add_argument("--case",nargs=2,metavar=("MAP","INDEX"))
    args = parser.parse_args()
    begin = monotonic()
    rows = replay()
    if args.case and (args.case[0] not in LAYOUTS or not 0<=int(args.case[1])<1024):
        parser.error("Choose an archived layout and a case between 0 and 1023")
    for p in ("slow","regular"):
        stats = []
        for swap in (False,True):
            cases = group(rows,p,swap,LAYOUTS[args.case[0]] if args.case else 'six')
            stats.append(summary(cases))
            if args.case:
                print(json.dumps([r for r in cases if (r["name"],r["index"])==(args.case[0],int(args.case[1]))]))
            else:
                print(p,swap,json.dumps(stats[-1]))
        print(p,"consistent",consistent(*stats))
    if args.rebuild:
        with TemporaryDirectory(prefix="dda-difference-") as tmp:
            rebuild(Path(tmp))
    print(f"Verified {len(rows)} paired evaluations in {monotonic()-begin:.2f}s")
