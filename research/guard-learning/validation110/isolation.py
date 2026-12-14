"""110-V. Metadata-only planning over a pinned Git tree. No simulator or native imports."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import gzip
import json
import os
from pathlib import Path
import random
import subprocess
import sys
from xml.etree import ElementTree as ET

REV = "d96384eb1af9c2950c2c90944cb6c718c8f2eaa5"
VERSION = "n8-openings/110-V1"
BASE = "research/guard-learning/"
META = "duties/archives/archived-openings.jsonl"
LAYOUTS = ("deep_close_combat_4", "deep_meet_on_the_battleground")
DIGESTS = dict(zip(LAYOUTS, (
    "132426d7e5d75f2aa53de00a8a93b21bc76682da880c71791a35a2c47934bcf0",
    "5b55f2705c9aa28e77a5f9b5fe53b943c487fb5412a9a5d1397f55ece17336e8")))
KNOWN = {27255:(LAYOUTS[1],71,40), 27262:(LAYOUTS[0],114,142)}
PINS = {
    'duties/patrol/n8_native_edge.py': '51eed24f0123a792d61a1b7d89ed9a913384fefd339a722633e1c81302498de9',
    'duties/perception/door_probe.py': 'e925847da09c78c357c72503df5eed1d3f16788da44804ee8d21edd5c5c5b11d',
    'duties/perception/obstacle_transfer.py': '1b9d434e21f7111974276bcba4ce950002a3071c99e984bf94fada4193cd3c0b',
    'duties/tests/test_unseen_starts.py': '02a0c5848c23f10a4e017feee2debf558f948c7b929ac2c33b2d04cb63817070',
    'duties/patrol/route_native.py': '84a167104e677398b0f48d965c2de1b273b7dd17081b44af598fc5cd0c82a474',
    'duties/patrol/n8_copy.py': '41cbd4d0fde3b8ddaee8ac3176535c2cfa8bb517ea2f627796550717238357be',
    'duties/harness/raid_audit.py': '99d8342d3f4fc44bafc8d4ea410ce9954fa5277e6ac19626b10c2fae001a5eb9',
    'duties/harness/pair_budget.py': 'cb1171fb37b7c9e4f273de830f40f788bf097452d100e51d04af05c4bbccd468',
    'duties/harness/unseen_starts.py': '3bf6fae54c962d4f760137970f7ce404f7fab526192bb832c91b967e48a06925',
    'duties/harness/native.py': '69d7ee19c560c794d913c093b9c06e8c347b3ed848d75f20c47c73ffdd233b18',
    'duties/harness/maps.py': '614a8be7891134acce4be993c79b54ce72e3b93901d377df2fdc20edc145b873',
    'duties/patrol/fit_squad.py': 'dfb87a5ee91e7acb0838c580f39dc7936e45bae7d44e3c23906a72bf0c193a7c',
    'duties/patrol/failure_timeline.py': 'e8b50c572d51fd2b32e10880393383187edcc1e1d91d346da71c3be2a451cca3',
    'duties/archives/archived-openings.jsonl': '873373d50722e24bf5e9e58c72436d86188374f2300f57f94dca13790bf7e9e4',
    'probe108/Probe.cs': '4a91ce691fbe31765113598f2524da44260a18452696d3281a4a40b58553f561',
    'probe108/stage.py': '7bbca04d6fd89cd5c4fc7216c5ac7da1cfe08e7080edef2f563d77a7b17ba6a5',
    'probe109/prepare.py': 'fadaf41a9d456696451bd9f8304238b747a1e0349d0ab0f45490daa7c4d61d4d',
    'probe109/receipt.py': 'd576e7ccf7c349f759d7748e9d46256d7704a406bb7bb557c222264f1aa799b8',
    'probe109/scheduler.py': '9d582913e32dda1eeb00c93375f171ba88b65492fdfd146ca20f314214d6923b',
    'probe109/Single.cs': '2e00eaaef2d9aefdcdc529ca2c8eb59e52476ea0a05afbaae8c2feade5735334',
}
ROLES = {"mode":"N", "tier":8, "hunters":2, "hunterKit":0, "hunter":"deep_ghost_hunter_elite",
         "seats":["h0","h1"], "team":0, "opponent":"ddacrew", "opponentTeam":1,
         "station":"Hunter", "route":6, "executor":"registered", "barrier":"None"}
BASE_SEED, STOP = 110000, 114096
ORDER = ("development", "evaluation-candidate") * 4
STATIC = "pending-engine-integration"
FILES = ("isolation.py","verify.py","test_isolation.py")


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def dump(x):
    return (json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


def sha(data):
    return sha256(data).hexdigest()


def guard():
    need(sys.flags.isolated and sys.dont_write_bytecode, "use python3 -I -B")
    allowed = {REV+":"+BASE+s for s in PINS} | {REV+":sub/"+s+".sub" for s in LAYOUTS}
    def gate(event,args):
        if event=="subprocess.Popen":
            exe,argv,_,_=args
            need(exe=="git" and argv[:-1]==["git","--no-replace-objects","cat-file","blob"]
                 and argv[-1] in allowed,"non-allowlisted process")
        if event.startswith(("socket.","os.exec","os.spawn","ctypes.")) or event in (
                "os.system","os.kill","os.fork","os.rename","os.remove","os.mkdir","os.truncate"):
            raise PermissionError(event)
        if event=="open" and args[2] & (os.O_CREAT | os.O_WRONLY | os.O_RDWR | os.O_TRUNC) and args[0]!=os.devnull:
            raise PermissionError("read-only")
    sys.addaudithook(gate)


def verify_layout(name,data):
    need(name in DIGESTS and sha(data)==DIGESTS[name],"layout digest")
    doc=ET.fromstring(gzip.decompress(data))
    need(doc.get("name")==name, "layout identity")
    return doc


def frozen(repo):
    # No index/worktree inspection except exact, named current .sub files.
    def blob(path):
        return subprocess.check_output(["git","--no-replace-objects","cat-file","blob",REV+":"+path],
                    cwd=repo, env={"PATH":os.environ["PATH"], "GIT_OPTIONAL_LOCKS":"0",
                                   "GIT_NO_LAZY_FETCH":"1","GIT_TERMINAL_PROMPT":"0",
                                   "GIT_ALLOW_PROTOCOL":""})
    scripts = {}
    for path,pin in PINS.items():
        body=blob(BASE+path)
        need(sha(body)==pin, "source "+path)
        scripts[path]=body
    docs={}
    for name in LAYOUTS:
        rel="sub/"+name+".sub"
        data=blob(rel)
        need(not (repo/rel).is_symlink() and data==(repo/rel).read_bytes(),"current layout drift")
        docs[name]=verify_layout(name,data)
    meta=list(map(json.loads,scripts[META].splitlines()))
    check_metadata(meta)
    return docs,meta,scripts


def check_metadata(meta):
    allowed = [{"layout","elite","hunter","goal"},
               {"layout","hunters","home","target","side","entrantKit"}]
    need(len(meta)==111,"inventory length")
    for r in meta:
        need(set(r)=={"seed","tier","fixture"} and type(r["seed"]) is int and r["tier"] in (8,9)
             and set(r["fixture"]) in allowed and r["fixture"]["layout"] in LAYOUTS, "non-metadata")
    need(sum("home" in r["fixture"] for r in meta)==39,"hunt inventory")


def reserved():
    """Published schedules; their existence does not imply a completed game."""
    return {
        "route_native:308-321:confirmation":list(range(3600,3696)),
        "fit_squad:15-18,44:duo":[4608+4*(i//2)+2+i%2 for i in range(32)],
        "door_probe:36-42":[5278,5286,5302,5318],
        "obstacle_transfer:23,62-65:duo":[11520+4*(i//2)+2+i%2 for i in range(64)],
        "pair_budget:14:hunt-protected":list(range(17152,17168)),
        "unseen_starts:145-147:aborted":[27911],
        "failure_timeline:17,28-36:N8":[27255,27262,27258,28526,27914,27251],
        "107+108+109:including-incomplete":[27255,27262],
    }


def plan():
    return dict(version=VERSION, commit=REV, code={f:sha(Path(__file__).with_name(f).read_bytes()) for f in FILES},
                sources=PINS, layouts=DIGESTS, layoutOrder=LAYOUTS, interval=[BASE_SEED,STOP],
                order="ascending; half-open; no expansion", identity=ROLES, known=KNOWN,
                tier="8+((seed^(seed>>1)^(seed>>3))&1)", replica="route_native.opening; hunterKit forced AFTER draw",
                roomGraph="maps.rooms(centered=False); authored XML order, >=300x168 rooms, origin degree>=3; original layer fallback",
                equivalence="layout SHA256 + unordered endpoint hull IDs; unique rectangles; fold simultaneous horizontal reflection when both rectangles exist",
                reserve=reserved(), stationOnlyIds=list(range(17024,17056))+[6000,6001,6006],
                history="all 39 hunt metadata rows, all named hunt schedules regardless of tier/count/kit; station IDs only",
                split=ORDER, limit="per layout first new group in ascending seed order; alternate 4+4; all others reserve only",
                minimumEach=2, runner="109 only 27255/27262, both excluded", status=STATIC,
                incompleteHistory=True, trainable=False, launch=False, acceptance=False)


class Layout:
    def __init__(self,name,doc):
        self.name=name
        hulls=doc.findall("Hull")
        self.ids=[int(h.get("ID")) for h in hulls]
        self.rect={int(h.get("ID")):tuple(map(int,h.get("rect").split(","))) for h in hulls}
        by_rect={r:i for i,r in self.rect.items()}
        need(len(self.ids)==len(self.rect)==len(by_rect) and min(self.ids)>0, "ambiguous hull")
        axis=min(r[0] for r in by_rect)+max(r[0]+r[2] for r in by_rect)
        self.reflect={i:by_rect.get((axis-x-w,y,w,h)) for i,(x,y,w,h) in self.rect.items()}
        edges={i:set() for i in self.ids}
        pts={}
        for w in doc.findall("WayPoint"):
            if w.get("spawn","").lower()!="path" or w.get("IsDisabled","").lower()=="true":
                continue
            x,y=float(w.get("x")),float(w.get("y"))
            inside=next((i for i,(l,t,a,b) in self.rect.items() if l<=x<=l+a and t-b<=y<=t),None)
            pts[w.get("ID")]=(inside,[v for k,v in w.attrib.items() if k.lower().startswith("linkedto")])
        for i,links in pts.values():
            if i is None:
                continue
            for link in links:
                j=pts.get(link,(None,))[0]
                if j is not None and j!=i:
                    edges[i].add(j)
                    edges[j].add(i)
        self.origins={}
        fits={i for i,(_,_,w,h) in self.rect.items() if w>=300 and h>=168}
        for src in self.ids:
            if src not in fits or len(edges[src])<3:
                continue
            layers=[[src]]
            seen=front={src}
            for _ in range(2):
                new=set().union(*(edges[i] for i in front))-seen
                group=[i for i in self.ids if i in new and i in fits]
                if group:
                    front,seen=new,seen|new
                layers.append(group or layers[-1])
            self.origins[src]=layers
        need(self.origins,"no origins")

    def key(self,a,b):
        need(type(a) is int and type(b) is int and a in self.rect and b in self.rect,"unknown room")
        pair=sorted((a,b))
        reflected=[self.reflect[a],self.reflect[b]]
        if None not in reflected:
            pair=min(pair,sorted(reflected))
        return DIGESTS[self.name]+"/"+str(pair[0])+"/"+str(pair[1])

    def draw(self,seed):
        need(self.name==LAYOUTS[seed%2], "layout parity")
        r=random.Random(34712+seed)
        home=r.choice(list(self.origins))
        step=(0,1,2,1)[seed//4%4]
        target=r.choice(self.origins[home][step])
        return dict(layout=self.name,home=home,target=target,hops=step,hunters=1+seed//2%2,
                    hunterKit=r.randrange(2),entrantKit=r.randrange(5),side=r.choice([-1,1]))


def historical(layouts,meta):
    evidence=[]
    excludes=set(plan()["stationOnlyIds"])
    def record(s,source,layout,a,b):
        excludes.add(s)
        evidence.append(dict(seed=s,source=source,layout=layout,home=a,target=b,
                             key=layouts[layout].key(a,b)))
    for n,r in enumerate(meta,1):
        f=r["fixture"]
        excludes.add(r["seed"])
        if "home" in f:
            record(r["seed"], "archived-openings:"+str(n), f["layout"], f["home"], f["target"])
    for label,seeds in reserved().items():
        for s in seeds:
            layout=LAYOUTS[s%2]
            f=layouts[layout].draw(s)
            if s in KNOWN:
                need((layout,f["home"],f["target"])==KNOWN[s], "binding drift")
            record(s,label,layout,f["home"],f["target"])
    return evidence,excludes


def describe(seed,layout):
    f=layout.draw(seed)
    tier=8+((seed^(seed>>1)^(seed>>3))&1)
    return dict(seed=seed,opening="dda-duty-"+str(seed),tier=tier,raw=f,
                geometry=f"{layout.name}:{f['home']}:{f['target']}", key=layout.key(f["home"],f["target"]))


def proposal(row,split):
    f=dict(row["raw"],hunterKit=0)
    return dict(seed=row["seed"],opening=row["opening"],geometry=row["geometry"],key=row["key"],
                layoutSha256=DIGESTS[f["layout"]],split=split,identity=ROLES,fixture=f,
                rooms=[f["home"],f["home"],f["target"]], offsets=[-70*f["side"],-30*f["side"],100*f["side"]],
                ready=False,status=STATIC)


def screen(proposals,excluded,used,layouts):
    seen=set()
    seeds=set()
    slots=Counter()
    for p in proposals:
        f=p["fixture"]
        name=f["layout"]
        need(name in layouts and p["layoutSha256"]==DIGESTS[name],"map identity")
        need(p["key"]==layouts[name].key(f["home"],f["target"]),"geometry key")
        need(p["key"] not in excluded and p["seed"] not in used,"used or reserved")
        need(p["key"] not in seen and p["seed"] not in seeds,"duplicate group")
        need(p["identity"]==ROLES and p["fixture"]["hunters"]==2 and p["fixture"]["hunterKit"]==0,
             "role identity")
        s=p["seed"]
        need(type(s) is int and BASE_SEED<=s<STOP and s%2==LAYOUTS.index(name) and s%4>=2
             and not ((s^(s>>1)^(s>>3))&1),"seed identity")
        need(p["opening"]==f"dda-duty-{s}" and p["geometry"]==f"{name}:{f['home']}:{f['target']}" and
             p["rooms"]==[f["home"],f["home"],f["target"]] and f["side"] in (-1,1) and
             p["offsets"]==[-70*f["side"],-30*f["side"],100*f["side"]] and
             f["entrantKit"] in range(5) and f["hops"]==(0,1,2,1)[s//4%4] and
             f["target"] in layouts[name].origins.get(f["home"],[[],[],[]])[f["hops"]],"fixture identity")
        need(slots[name]<len(ORDER) and p["split"]==ORDER[slots[name]],"allocation")
        slots[name]+=1
        need(p["status"]==STATIC and p["ready"] is False,"unsupported promotion")
        seen.add(p["key"])
        seeds.add(p["seed"])


def build(repo):
    layouts,inventory,_=frozen(repo)
    layouts={k:Layout(k,v) for k,v in layouts.items()}
    old,used=historical(layouts,inventory)
    refs=defaultdict(list)
    for i,r in enumerate(old,1):
        refs[r["key"]].append(i)
    rows=[]
    groups={}
    chosen=[]
    unique={l:0 for l in LAYOUTS}
    for s in range(BASE_SEED,STOP):
        name=LAYOUTS[s%2]
        r=describe(s,layouts[name])
        rows.append(r)
        key=r["key"]
        group=groups.setdefault(key,dict(layout=name,sourceRows=refs.get(key,[]),seeds=[],duo8=[],selected=None))
        group["seeds"].append(s)
        if r["raw"]["hunters"]!=2:
            r["status"]="not-dual"
        elif r["tier"]!=8:
            r["status"]="not-N8"
        elif s in used:
            r["status"]="prior-seed"
        else:
            group["duo8"].append(s)
            if key in refs:
                r["status"]="prior-geometry"
            elif s!=group["duo8"][0]:
                r["status"]="repeat-geometry"
            else:
                pos=unique[name]
                unique[name]+=1
                r["status"]=ORDER[pos] if pos<len(ORDER) else "beyond-cap"
                if pos<len(ORDER):
                    chosen.append(proposal(r,ORDER[pos]))
                    group["selected"]=s
    screen(chosen,refs,used,layouts)
    return {"history":old,"reservedSeeds":sorted(used),"groups":groups,"allSeeds":rows,"proposals":chosen}


def summary(data):
    stats={}
    for name in LAYOUTS:
        rows=[r for r in data["allSeeds"] if r["raw"]["layout"]==name]
        counts=Counter(r["status"] for r in rows)
        qualified=[r for r in rows if r["raw"]["hunters"]==2 and r["tier"]==8]
        blocked={r["key"] for r in data["history"] if r["layout"]==name}
        qualified_keys={r["key"] for r in qualified}
        free={r["key"] for r in qualified if r["seed"] not in data["reservedSeeds"]}-blocked
        stats[name]=dict(total=len(rows),duo=len(rows)-counts["not-dual"],duo8=len(qualified),
                         afterSeed=len(qualified)-counts["prior-seed"],
                         afterGeometry=len(qualified)-counts["prior-seed"]-counts["prior-geometry"],
                         allGroups=len({r["key"] for r in rows}),dual8Groups=len(qualified_keys),
                         priorGroups=len(blocked),priorInDual8=len(blocked & qualified_keys),staticUpper=len(free),
                         splits={k:counts[k] for k in set(ORDER)},
                         gapToTwo={k:max(0,2-counts[k]) for k in set(ORDER)},removedOrAssigned=dict(counts),
                         ready=0,confirmedIndependent=0)
    return dict(version=VERSION,layouts=stats,proposalCount=len(data["proposals"]),
                uniqueSeedCount=len(data["allSeeds"]),newGames=0,consumed=0,certainty="metadata-only",
                completeCoverage=False,runnable=False,eligible=False,verdict="PARTIAL / BLOCKED FOR USE")


def dispatch():
    parser=argparse.ArgumentParser()
    parser.add_argument("command",choices=["plan","build"])
    parser.add_argument("plan",nargs="?",type=Path)
    parser.add_argument("--repo",type=Path,default=Path.cwd())
    args=parser.parse_args()
    guard()
    proposal_bytes=dump(plan())
    if args.command=="plan":
        sys.stdout.buffer.write(proposal_bytes)
    else:
        need(args.plan and args.plan.read_bytes()==proposal_bytes,"pre-registration mismatch")
        data=build(args.repo)
        sys.stdout.buffer.write(dump(dict(plan=sha(proposal_bytes),data=data,summary=summary(data))))


if __name__=="__main__":
    dispatch()
