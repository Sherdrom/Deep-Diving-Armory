"""Rejudge blind, paired routes after the first actual choice of different exits."""
from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import continuation, first_fork, first_meeting, readiness, schedule

FILE = schedule.FILE.with_name("opportunities.jsonl.gz")
DIGEST = "39fe966438527eefa5b8588506a70d07d1cd10aa0050b7ef8e51508e8bdddf0f"
BATCHES = {2590101:"meeting",2600101:"moving"}
KEYS = ("n","new","newMobile","newFixed","together","jointNew","jointMobile","hops","mobile")


def distances(graph,start):
    seen = {start:0}
    todo = deque([start])
    while todo:
        i = todo.popleft()
        for j in graph[i]:
            if j not in seen:
                seen[j] = seen[i]+1
                todo.append(j)
    return seen


def sample_clock(graph):
    """Cache states of identical position prefixes, never an unseen continuation."""
    dist = [distances(graph,i) for i in range(len(graph))]
    sources = {}
    for i,rooms in enumerate(dist):
        if not graph[i]:
            continue
        near = sum(1<=v<=4 for v in rooms.values())
        sources[i] = [(.125/(len(rooms)-1)+(.375/near if rooms[j]<=4 else 0))
                      if j!=i and j in rooms else 0. for j in range(len(graph))]

    @lru_cache(maxsize=16384)
    def observe(prefix):
        a,b = prefix[-2:]
        if len(prefix)==2:
            if a!=b or a not in sources:
                raise ValueError("Unpaired or isolated starting room")
            mass = sources[a].copy()
            seen = 1<<a
        else:
            prior,seen,_ = observe(prefix[:-2])
            mass = [v*.7 for v in prior]
            for i,v in enumerate(prior):
                if v:
                    flow = .3*v/len(graph[i])
                    for j in graph[i]:
                        mass[j]+=flow
        count = 0
        mobile = fresh = fixed = 0.
        for room in ((a,) if a==b else (a,b)):
            mobile+=mass[room]
            if not seen & (1<<room):
                count+=1
                fresh+=mass[room]
                fixed+=sources[prefix[0]][room]
                seen |= 1<<room
            mass[room] = 0.
        return mass,seen,(1,count,fresh,fixed,int(a==b),count if a==b else 0,
                          fresh if a==b else 0.,dist[a][b],mobile)
    return observe


def fork(paths,orders):
    if any(len(x)!=20 for x in (*paths,*orders)):
        raise ValueError("Expected ten complete paired observations")
    if any((a<0)!=(b<0) for a,b in zip(*orders)):
        raise ValueError("Paired travel clocks disagree")
    j = next((i for i,(a,b) in enumerate(zip(*orders)) if a!=b),20)
    end = 2*(j//2+1)
    if paths[0][:end]!=paths[1][:end]:
        raise ValueError("Position changed before the first different exit")
    return j


def branch(graph,path,orders,j):
    """Classify the two real choices using only the prefix received at j."""
    a,b = orders[0][j],orders[1][j]
    if len(graph[a])!=1 or len(graph[b])==1:
        return "other"
    # First sender misses the initial delivery to slot 1. They started together
    # so this cannot add a distinct visit. Later messages are delivered in order.
    if b in path[:j+1]:
        return "visited"
    if j<2:
        return "otherNew"
    head = next((v for v in orders[0][j-1::-2] if v!=-1),None)
    if path[j]==path[j-1] and head==b:
        return "shared"
    return "otherNew"


def check_agreement(a,b):
    if not isclose(a,b,rel_tol=0,abs_tol=1e-7):
        raise ValueError(f"Score mismatch {a} vs {b}")


def paired(row,reference):
    graph = row["graph"]
    if len(row["records"])!=reference["n"]:
        raise ValueError("Missing opening")
    observe = sample_clock(graph)
    totals = [[[0]*len(KEYS) for _ in range(10)] for _ in range(2)]
    relative = [[[0]*len(KEYS) for _ in range(10)] for _ in range(2)]
    actors = [Counter(),Counter()]
    splits = defaultdict(Counter)
    cuts,joint = Counter(),[0]*16
    for values in row["records"]:
        token = values[:10]
        paths = tuple(values[10:30]),tuple(values[50:70])
        orders = values[30:50],values[70:]
        j = fork(paths,orders)
        t,who = divmod(j,2)
        cuts[t]+=1
        if t<9:
            cuts["both"]+=int(who==0 and orders[0][j+1]!=orders[1][j+1])
            cuts["identical"]+=int(paths[0]==paths[1])
            section = splits[branch(graph,paths[0],orders,j)]
            section["n"]+=1
        mask = 0
        for k,path in enumerate(paths):
            if any(goal!=-1 and goal not in graph[room] for room,goal in zip(path,orders[k])):
                raise ValueError("Not a neighboring exit")
            if any(target in path[2*i:2*i+2] for i,target in enumerate(token)):
                mask |= 1<<k
            for i in range(10):
                prefix = path[:2*i+2]
                sample = observe(prefix)[2]
                total = totals[k][i]
                for h,v in enumerate(sample):
                    total[h]+=v
                if i<=t:
                    continue
                after = relative[k][i-t]
                for h,v in enumerate(sample):
                    after[h]+=v
                section["fresh"]+=(1-2*k)*sample[1]
                section["fixed"]+=(1-2*k)*sample[3]
                section["mobile"]+=(1-2*k)*sample[8]
            if t<9:
                for role,slot in (("self",who),("peer",1-who)):
                    positions = path[2*t+slot::2]
                    moves = sum(a!=b for a,b in zip(positions,positions[1:]))
                    actors[k][role+"Moves"]+=moves
                    actors[k][role+"Wait"]+=9-t-moves
                    actors[k][role+"Still"]+=int(moves==0)
                    actors[k][role+"Replans"]+=sum(v>=0 for v in orders[k][2*(t+1)+slot:18:2])
        joint[mask*5]+=1
    if joint!=reference["joint"]:
        raise ValueError("Changed original paired discoveries")
    for k,ticks in enumerate(totals):
        for (_,_,fresh,_,_,_,shared,_,mobile),old in zip(ticks,reference["encounters"][k]):
            check_agreement(fresh-shared,old[4])
            check_agreement(mobile,sum(old))
        check_agreement(sum(v[3]+v[8] for v in ticks),reference["expected"][k])
    for h in range(len(KEYS)):
        check_agreement(sum(a[h]-b[h] for a,b in zip(*totals)),
                        sum(a[h]-b[h] for a,b in zip(*relative)))
    observe.cache_clear()
    return dict(name=row["name"],seed=row["seed"],profile=row["profile"],split=reference["split"],
                forks=[cuts[i] for i in range(11)],both=cuts["both"],identical=cuts["identical"],
                actors=actors,absolute=totals,after=relative,exits=splits)


def archive(rebuild=False):
    raw = gzip.decompress(FILE.read_bytes())
    if sha256(raw).hexdigest()!=DIGEST:
        raise ValueError("Different movement archive")
    if rebuild:
        with TemporaryDirectory() as path:
            work = Path(path)
            graph = first_fork.build_maps(work)
            params = continuation.settings(readiness.verified()[0])
            if schedule.run(work,graph,dict(params,Choice="opportunities"))!=raw:
                raise ValueError("Different rebuilt blind routes")
    return list(map(json.loads,raw.splitlines()))


def replay(rebuild=False):
    references = {}
    for seed,label in BATCHES.items():
        for group in first_meeting.verify(moving=label=="moving"):
            name = label+"-"+group["split"]+".jsonl"
            for r in map(json.loads,schedule.FILE.with_name(name).read_bytes().splitlines()):
                if r["id"]==0:
                    references[seed,r["name"],r["profile"]] = r
    result = []
    graphs,tokens = {},{}
    for row in archive(rebuild):
        seed,name,profile = row["seed"],row["name"],row["profile"]
        graph = row["graph"]
        starts = [v[:11] for v in row["records"]]
        if graphs.setdefault(name,graph)!=graph or tokens.setdefault((seed,name),starts)!=starts:
            raise ValueError("Graph, start or marker changed across speeds")
        base = references.pop((seed,name,profile),None)
        if base is None:
            raise ValueError("Unexpected or repeated comparison")
        result.append(paired(row,base))
    if references:
        raise ValueError("Incomplete comparison")
    return result


def collect(rows,k,which="after"):
    flat = [v for r in rows for v in r[which][k]]
    return dict(zip(KEYS,map(sum,zip(*flat))))


def separate(a,b):
    if min(a["new"],b["new"])<=0:
        raise ValueError("No observations of new rooms")
    x,y = (g["newMobile"]/g["new"] for g in (a,b))
    quantity = (a["new"]-b["new"])*(x+y)/2
    quality = (x-y)*(a["new"]+b["new"])/2
    check_agreement(quantity+quality,a["newMobile"]-b["newMobile"])
    return quantity,quality


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["split"],r["seed"],r["profile"]].append(r)
    for (split,seed,profile),g in groups.items():
        sizes = list(map(sum,zip(*(x["forks"] for x in g))))
        sides = []
        for k in range(2):
            side = collect(g,k)
            actors = sum((Counter(r["actors"][k]) for r in g),Counter())
            for role in ("self","peer"):
                if actors[role+"Moves"]+actors[role+"Wait"]!=side["n"]:
                    raise ValueError("Missing move or wait after different exits")
            sides.append(dict(side,**actors))
        parts = [separate(collect([r],0),collect([r],1)) for r in g]
        exits = defaultdict(Counter)
        for row in g:
            for name,values in row["exits"].items():
                exits[name].update(values)
        for name,key in (("fresh","new"),("fixed","newFixed"),("mobile","mobile")):
            check_agreement(sum(v[name] for v in exits.values()),sides[0][key]-sides[1][key])
        yield dict(split=split,seed=seed,profile=profile,eligible=sum(sizes[:9]),forks=sizes,
                   both=sum(r["both"] for r in g),same=sum(r["identical"] for r in g),
                   arms=sides,components=list(map(sum,zip(*parts))),exits=exits)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    parser.add_argument("--details",action="store_true")
    args = parser.parse_args()
    start = monotonic()
    rows = replay(args.rebuild)
    for result in rows if args.details else summarize(rows):
        print(json.dumps(result))
    print("seconds",round(monotonic()-start,3))
