"""Build the development-only opening catalogue from allowlisted public metadata."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
from itertools import combinations
import json
import os
from pathlib import Path
from random import Random
import subprocess
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
REV = "a04312729c6b63ef3d6c38be0d54a82d6c00fb24"
RG = "research/guard-learning/"
AI = ".AssemblyCSharpSource/DDACsSource/SharedProject/SharedSource/EnemyAI/"
META = RG + "duties/archives/archived-openings.jsonl"
W = "deep_meet_on_the_battleground"
C = "deep_close_combat_"
NEW = W+"1"
OLD = (C+"4", W)
MAPS = {
    C+"1": "b85119b0a45b34640874da8e7f45d44836e438e97a33e3f0972cb588225efb9b",
    C+"2": "8bb3525878a458bfd722347a53883e07c8a31b23571483dfb5fe2c9152e5ae1f",
    C+"3": "4f6ea35ab9b0e9b584a994d2b47c455b417af20fc69fc1afffcbe55a4fee4a6d",
    C+"4": "132426d7e5d75f2aa53de00a8a93b21bc76682da880c71791a35a2c47934bcf0",
    W: "5b55f2705c9aa28e77a5f9b5fe53b943c487fb5412a9a5d1397f55ece17336e8",
    NEW: "6631d38c8520f5678f9b2ad7ab139da58292e08a3f96c8d09a55c7ba292c1412",
}
FILES = ["filelist.xml", META] + [AI+x+".cs" for x in
         ("GuardSystem", "GuardDutyController", "HunterPatrol", "PatrolRoute")] + [
    RG+x for x in ("duties/harness/maps.py", "duties/patrol/route_native.py",
                   "duties/patrol/failure_timeline.py", "duties/harness/mission_budget.py",
                   "validation110/isolation.py", "validation111/geometry111.py",
                   "probe108/Probe.cs", "probe113/life.py", "duties/harness/n8_intake.py",
                   "duties/patrol/runtime_build.py", "duties/models/traversal-v7.json", "duties/route-v6.json")]
LO, HI = 210000, 214096


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def data(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False)+"\n").encode()


def sha(raw):
    return sha256(raw).hexdigest()


def blob(path):
    need(path in FILES or path in {"sub/"+n+".sub" for n in MAPS}, "unlisted source")
    return subprocess.check_output(["git", "--no-replace-objects", "cat-file", "blob", REV+":"+path],
                                   cwd=ROOT, env=dict(PATH=os.environ["PATH"], TMPDIR=os.getenv("TMPDIR","/tmp"),
                                                      HOME=str(Path.home()), GIT_OPTIONAL_LOCKS="0",
                                                      GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="",
                                                      GIT_TERMINAL_PROMPT="0"))


def shape(a, b):
    # Unordered endpoints, translation and horizontal reflection, even across maps.
    return min((r[2:], s[2:], abs(2*(r[0]-s[0])+r[2]-s[2]), r[1]-s[1])
               for r, s in ((a,b),(b,a)))


def alignment(a, b):
    return max(max(Counter((u-(-x-w if flip else x), v-y)
                           for x,y,w,h in a.values() for u,v,p,q in b.values()
                           if (w,h)==(p,q)).values(), default=0) for flip in (False,True))


def signature(graph):
    colors = {i:str(len(g)) for i,g in graph.items() if g}
    for _ in range(len(colors)):
        colors = {i:sha(data([c, sorted(colors[j] for j in graph[i])])) for i,c in colors.items()}
    return sha(data(sorted(colors.values())))


class Layout:
    def __init__(self, name, package):
        raw = blob("sub/"+name+".sub")
        need(sha(raw)==MAPS[name], "layout digest")
        xml = ET.fromstring(gzip.decompress(raw))
        kind = "Wreck" if name.startswith(W) else "BeaconStation"
        need(xml.get("name")==name and xml.get("type")==kind and
             [n.tag for n in package if n.get("file")=="%ModDir%/sub/"+name+".sub"]==[kind],
             "layout identity")
        hulls = xml.findall("Hull")
        self.rect = {int(h.get("ID")):tuple(map(int,h.get("rect").split(","))) for h in hulls}
        need(len(hulls)==len(self.rect)==len(set(self.rect.values())), "ambiguous hulls")
        self.fit = {i for i,(_,_,w,h) in self.rect.items() if w>=300 and h>=168}
        self.raw, self.center = (self.graph(xml, shifted) for shifted in (False,True))
        self.origins = {i:self.layers(i) for i in self.rect if i in self.fit and len(self.raw[i])>=3}

    def graph(self, xml, shifted):
        points = {}
        for p in xml.findall("WayPoint"):
            if (p.get("spawn","Path" if shifted else "").lower()!="path" or
                    p.get("IsDisabled","").lower()=="true"):
                continue
            x = float(p.get("x")) + 8*shifted
            y = float(p.get("y")) - 8*shifted
            room = next((i for i,(l,t,w,h) in self.rect.items() if l<=x<=l+w and t-h<=y<=t),None)
            points[p.get("ID")] = room, [v for k,v in p.items() if k.lower().startswith("linkedto")]
        graph = {i:set() for i in self.rect}
        for i,links in points.values():
            for target in links:
                j = points.get(target,(None,))[0]
                if i is not None and j is not None and i!=j:
                    graph[i].add(j)
                    graph[j].add(i)
        return graph

    def layers(self, home):
        # Preserve the historical fallback in random draws; never admit a wrong-distance result.
        seen = frontier = {home}
        groups = [[home]]
        for _ in range(2):
            nxt = set().union(*(self.raw[i] for i in frontier))-seen
            eligible = [i for i in self.rect if i in nxt and i in self.fit]
            if eligible:
                frontier, seen = nxt, seen | nxt
            groups.append(eligible or groups[-1])
        return groups

    def draw(self, seed):
        rng = Random(seed+34712)
        i = rng.choice(list(self.origins))
        d = (0,1,2,1)[seed//4%4]
        j = rng.choice(self.origins[i][d])
        return dict(home=i,target=j,hops=d,hunters=1+seed//2%2,hunterKit=rng.randrange(2),
                    entrantKit=rng.randrange(5),side=rng.choice([-1,1]))

    def compatible(self, i, j, d):
        if i==j or d not in (1,2):
            return False
        return all(len(g[i])>=3 and (j in g[i] if d==1 else j not in g[i] and g[i]&g[j])
                   for g in (self.raw,self.center))

    def group(self, i, j):
        return shape(self.rect[i],self.rect[j])


def inventory(layouts):
    raw = blob(META)
    need(sha(raw)=="873373d50722e24bf5e9e58c72436d86188374f2300f57f94dca13790bf7e9e4",
         "metadata identity")
    reserved = set(range(17024,17056)) | {6000,6001,6006}
    records = []
    for line in raw.splitlines():
        row = json.loads(line)
        f = row["fixture"]
        need(set(row)=={"seed","tier","fixture"} and set(f) in (
            {"layout","elite","hunter","goal"},{"layout","hunters","home","target","side","entrantKit"}),
            "unexpected columns")
        reserved.add(row["seed"])
        if "home" in f:
            records.append((row["seed"],f["layout"],f["home"],f["target"]))
    need(len(records)==39, "public inventory")
    # Schedules include cancellations and reservations. No validation game rows.
    seeds = (list(range(3600,3696)) + [4608+4*(k//2)+2+k%2 for k in range(32)] +
             [5278,5286,5302,5318] + [11520+4*(k//2)+2+k%2 for k in range(64)] +
             list(range(17152,17168)) + [27911,27255,27262,27258,28526,27914,27251,27255,27262,
                                         111463,111783])
    for seed in seeds:
        name = OLD[seed%2]
        f = layouts[name].draw(seed)
        records.append((seed,name,f["home"],f["target"]))
        reserved.add(seed)
    veto = {layouts[n].group(i,j) for _,n,i,j in records}
    need(len(records)==262 and len(veto)==71, "history drift")
    return records, reserved, veto


def pick(candidates):
    # Take lexicographically first balanced six with disjoint endpoints, then zip by hop.
    for block in combinations(candidates,6):
        if sum(f["hops"] for _,f,_ in block)!=9:
            continue
        if len({r for _,f,_ in block for r in (f["home"],f["target"])})!=12:
            continue
        if len({k for _,_,k in block})!=6:
            continue
        by_layer = [[row for row in block if row[1]["hops"]==d] for d in (2,1)]
        return [row for pair in zip(*by_layer) for row in pair]
    raise ValueError("no complete balanced panel")


def generate():
    package = ET.fromstring(blob("filelist.xml"))
    need(json.loads(blob(RG+"duties/models/traversal-v7.json"))==[0]*4, "unexpected traversal branch")
    layouts = {n:Layout(n,package) for n in MAPS}
    records, reserved, veto = inventory(layouts)
    current = layouts[NEW]
    need(len(current.rect)-1<=64, "static K bound")
    info = {}
    for n,x in layouts.items():
        m = min(len(current.rect),len(x.rect))
        overlap = alignment(current.rect,x.rect)
        sig = signature(x.center)
        if n!=NEW:
            need(4*overlap<3*m and sig!=signature(current.center), "near-duplicate layout")
        groups = {x.group(i,j) for i,layers in x.origins.items() for d in (1,2)
                  for j in layers[d] if x.compatible(i,j,d)}-veto
        info[n] = dict(sha=MAPS[n], rooms=len(x.rect), alignedWithNew=overlap, centeredWL=sig,
                       distinctStaticAfterVeto=len(groups),
                       use={C+"1":"old-train",C+"2":"old-train",C+"3":"old-validation",C+"4":"old-test",
                            W:"old-confirmation-and-seen",NEW:"development-evaluation-only"}[n])
    pool = {}
    counts = Counter()
    for seed in range(LO,HI):
        if seed in reserved or (seed^(seed>>1)^(seed>>3))&1 or seed//2%2!=1:
            continue
        counts["tier8Duo"] += 1
        f = current.draw(seed)
        if (f["hunterKit"], f["entrantKit"], f["side"])!=(0,1,-1):
            continue
        counts["scriptMatch"] += 1
        i,j,d = f["home"],f["target"],f["hops"]
        key = current.group(i,j)
        if current.compatible(i,j,d) and key not in veto:
            counts["admissibleDraws"] += 1
            pool.setdefault((i,j),(seed,f,key))
    chosen = pick(sorted(pool.values()))
    full, detail = [], []
    for seed,f,key in chosen:
        i,j = f["home"],f["target"]
        full.append(dict(seed=seed,fixture=dict(layout=NEW,**f),sub=MAPS[NEW]))
        detail.append(dict(seed=seed, group=sha(data(key)), rects=[current.rect[i],current.rect[j]],
                           via=sorted(current.raw[i]&current.raw[j]) if f["hops"]==2 else []))
    def doc(key, rows):
        return dict(schema="native-eval-openings/1",set=key,openings=rows)
    docs = {"openings-%02d.json"%k:doc("n8dev%02d"%k,full[2*k-2:2*k]) for k in range(1,4)}
    docs["openings-all.json"] = doc("n8devall",full)
    docs["manifest.json"] = dict(schema="n8-static-panel/1", revision=REV,
        sources={p:sha(blob(p)) for p in FILES}, layouts=info, interval=[LO,HI], counts=dict(counts),
        directed=len(pool), historyRows=len(records), historySha=sha(data(sorted(records))),
        reservationCount=len(reserved), excludedShapes=len(veto), panel=detail,
        openings={k:sha(data(v)) for k,v in docs.items()}, historyComplete=False,
        runtimeVerified=False, trainable=False, launchAuthorized=False, finalHoldout=[])
    return docs


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", action="store_true",help="create new files only in this directory")
    args = parser.parse_args()
    products = generate()
    if args.export:
        need(all(not (HERE/f).exists() for f in products), "refuse overwrite")
        for f,value in products.items():
            with (HERE/f).open("xb") as out:
                out.write(data(value))
    for f,value in products.items():
        need((HERE/f).read_bytes()==data(value),"catalogue differs "+f)
        print(sha(data(value)),f)
