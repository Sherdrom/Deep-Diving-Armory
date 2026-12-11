"""Train and confirm role-specific radio handoff decisions on an empty dedicated server."""
import argparse
from collections import defaultdict
from functools import lru_cache
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path
import platform
import random
import re
from xml.etree import ElementTree

from maps import rooms
from native import HERE, MOD, ROOMS, close, native_states, start
from route_native import HUNTER, TrialServer, roster

RESIDENT = "deep_grizzlies_political_commissar_elite"
TRAIN = range(6200, 6224)
TEST = range(6600, 6632)
FORCED = ("00", "01", "10", "11")
NEAREST = (1, 1, -1, 1, 0, -1)


@lru_cache(None)
def layouts(name):
    graph = rooms(name)
    with gzip.open(MOD / "sub" / (name + ".sub")) as src:
        hulls = ElementTree.parse(src).getroot().findall("Hull")
    points, usable = [], set()
    for i, h in enumerate(hulls):
        x, y, w, height = map(float, h.get("rect").split(","))
        points.append((x+w/2, y-height/2))
        if w >= 190 and height >= 150 and graph[i]:
            usable.add(i)
    choices = defaultdict(list)
    for goal in sorted(usable):
        reachable = {goal}
        for _ in range(4):
            reachable |= {j for i in reachable for j in graph[i]}
        for elite, hunter in itertools.permutations(sorted((reachable & usable) - {goal}), 2):
            en, hn = (math.dist(points[i],points[goal]) <= 600 for i in (elite, hunter))
            choices[(en,hn)].append([int(hulls[i].get("ID")) for i in (elite,hunter,goal)])
    for (en,hn), group in choices.items():
        random.Random(913 + 2*en + hn).shuffle(group)
    return choices


def fixture(seed, base):
    i = seed-base
    name = list(ROOMS)[i%2]
    en, hn = bool(i & 2), bool(i & 4)
    # Disjoint triples for calibration, training and confirmation within each map/proximity stratum.
    offset = {6000: 0, 6200: 12, 6600: 40}[base]
    e, h, g = layouts(name)[en,hn][offset+i//8]
    return dict(layout=name, elite=e, hunter=h, goal=g, en=en, hn=hn)


def bit(w, a, b):
    return int(w[0]+w[1]*a+w[2]*b > 0)


def actions(weights, f):
    h = bit(weights[:3],f["hn"],f["en"])
    return str(h)+str(bit(weights[3:],f["en"],h))


def policy(arm, model):
    if arm == "current":
        return None
    if arm in FORCED:
        h,e = map(int,arm)
        return (h,0,0,e,0,0)
    return NEAREST if arm == "nearest" else model["weights"]


def reply_fields(reply, names):
    return {k:int(re.search(r"\b"+k+r"=(-?\d+)",reply)[1]) for k in names.split()}


def episode(server, seed, f, arm, model):
    start(server, f["layout"], seed)
    try:
        server.sim_time=server.call("pause_game",paused=True)["roundTime"]
        server.step_wall=0
        for kind in ("hunter","resident"):
            room = f["hunter" if kind=="hunter" else "elite"]
            if "DDAFIXTURE queued" not in server.command(f"ddaai fixture {kind} 0 {room} 0"):
                raise RuntimeError("Could not queue " + kind)
        for _ in range(18):
            server.step(2)
            hunters=roster(server,HUNTER,0)
            elites=roster(server,RESIDENT,0)
            if len(hunters)==len(elites)==1:
                ids=[elites[0],hunters[0]]
                state=native_states(server,ids)
                if [state[i]["hull"] for i in ids]==[f["elite"],f["hunter"]]:
                    break
        else:
            raise RuntimeError(f"Initial positions differ from {f}")
        weights=policy(arm,model)
        for actor,role in zip(ids,("outpost","hunter")):
            setting = ("adaptive" if role=="hunter" else "on") if weights is None else "relay:"+",".join(map(str,weights))
            ack=server.command(f"ddaai duty {actor} {role} {setting}")
            if f"role={role} " not in ack or (weights is not None and "offers=0 " not in ack):
                raise RuntimeError(ack)
        if "DDAHANDOFF probe" not in server.command(f"ddaai handoffprobe {ids[0]} {f['goal']}"):
            raise RuntimeError("Controlled regional report failed")
        def duties():
            return [server.command(f"ddaai duty {i}").strip() for i in ids]
        initial=duties()
        if weights is not None:
            elite,hunter=(reply_fields(s,"hn other assign") for s in initial)
            expected=actions(weights,f)
            if [elite["hn"],hunter["hn"],hunter["other"]]!=[f["en"],f["hn"],f["en"]] or (
                    str(hunter["assign"])+str(elite["assign"])!=expected or elite["other"]!=int(expected[0])):
                raise RuntimeError(f"Native handoff mismatch: {f}, {initial}, expected {expected}")
        movement=[]
        for sample in range(24):
            server.step(30)
            state=native_states(server,ids)
            if any(s["removed"] or s["dead"] or s["down"] for s in state.values()):
                raise RuntimeError("Noncombat participant incapacitated")
            movement.append([state[i]["hull"] for i in ids])
        score,found,home=score_run(f,movement)
        return dict(seed=seed,arm=arm,fixture=f,ids=ids,movement=movement,score=score,found=found,
                    home=home,initial=initial,final=duties())
    finally:
        server.call("end_round")


def score_run(f,movement):
    if len(movement)!=24 or any(len(pair)!=2 for pair in movement):
        raise ValueError("Incomplete native room trace")
    found=any(f["goal"] in pair for pair in movement)
    home=sum(pair[0]==f["elite"] for pair in movement)
    return (312*int(found)+7*home)/480,found,home


def rows_at(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def grouped(rows, seeds, arms):
    groups=defaultdict(dict)
    for r in rows:
        g=groups[r["seed"]]
        if r["arm"] in g or r["fixture"]!=fixture(r["seed"],seeds.start):
            raise ValueError("Duplicate arm or inconsistent opening")
        if score_run(r["fixture"],r["movement"])!=(r["score"],r["found"],r["home"]):
            raise ValueError("Score contradicts room trace")
        g[r["arm"]]=r
    if set(groups)!=set(seeds) or any(set(g)!=set(arms) for g in groups.values()) or len({r["build"] for r in rows})!=1:
        raise ValueError("Incomplete or mixed-build block")
    return groups


def fit(rows):
    groups=grouped(rows,TRAIN,FORCED)
    units={}
    for w in itertools.product(range(-2,3),repeat=3):
        key=tuple(bit(w,a,b) for a,b in itertools.product((0,1),repeat=2))
        if key not in units or (sum(map(abs,w)),w)<(sum(map(abs,units[key])),units[key]):
            units[key]=w
    winner=None
    for h,e in itertools.product(units.values(),repeat=2):
        w=h+e
        merit=sum(round(480*g[actions(w,g["00"]["fixture"])]["score"]) for g in groups.values())
        rank=(-merit,sum(map(abs,w)),w)
        if winner is None or rank<winner:
            winner=rank
    return dict(weights=list(winner[2]),build=rows[0]["build"],trainingScore=-winner[0]/(480*len(groups)))


def evaluate(rows, model):
    groups=grouped(rows,TEST,("current","nearest","learned"))
    for arm in ("current","nearest","learned"):
        rr=[g[arm] for g in groups.values()]
        print(arm, "checked",sum(r["found"] for r in rr),"/",len(rr),
              "home",sum(r["home"] for r in rr)/(24*len(rr)), "score",sum(r["score"] for r in rr)/len(rr))
        if arm!="learned":
            diffs=[round(480*(g["learned"]["score"]-g[arm]["score"])) for g in groups.values()]
            # Exact two-sided paired sign randomization, tied outcomes included.
            mass={0:1}
            for d in diffs:
                nxt=defaultdict(int)
                for s,n in mass.items():
                    nxt[s-d]+=n
                    nxt[s+d]+=n
                mass=nxt
            p=sum(n for s,n in mass.items() if abs(s)>=abs(sum(diffs)))/2**len(diffs)
            print("learned minus",arm, sum(diffs)/(480*len(diffs)), "p", p)
    print("learned assignments", {k:sum(actions(model["weights"],g["learned"]["fixture"])==k for g in groups.values()) for k in FORCED})


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase",choices=("pilot","train","fit","test","report"))
    ap.add_argument("records",type=Path)
    ap.add_argument("--model",type=Path)
    args=ap.parse_args()
    rows=rows_at(args.records)
    if args.phase=="fit":
        result=fit(rows)
        with args.model.open("x") as out:
            print(json.dumps(result,separators=(",",":")),file=out)
        print(result)
        return
    model=json.loads(args.model.read_text()) if args.model else None
    model_hash=hashlib.sha256(args.model.read_bytes()).hexdigest() if args.model else None
    if args.phase in ("test","report") and model is None:
        ap.error("Frozen model required")
    if args.phase=="report":
        if any(r["model"]!=model_hash or r["build"]!=model["build"] for r in rows):
            raise ValueError("Confirmation model or build differs")
        evaluate(rows,model)
        return
    seeds,arms={"pilot":(range(6000,6002),("10","current")), "train":(TRAIN,FORCED),
                "test":(TEST,("current","nearest","learned"))}[args.phase]
    schedule=[]
    for seed in seeds:
        order=list(arms)
        random.Random(seed+5123).shuffle(order)
        schedule.extend((seed,arm) for arm in order)
    target={"Darwin":"Mac","Linux":"Linux","Windows":"Windows"}[platform.system()]
    dll=MOD/"bin"/target/"Server"/"Deep-Diving-ArmoryServer.dll"
    build=hashlib.sha256(dll.read_bytes()).hexdigest()
    completed={(r["seed"],r["arm"]) for r in rows}
    if (len(completed)!=len(rows) or not completed.issubset(schedule) or (model and model["build"]!=build) or
            any(r["fixture"]!=fixture(r["seed"],seeds.start) or r["build"]!=build or r["model"]!=model_hash for r in rows)):
        raise ValueError("Existing data or trained model differs from this schedule/build")
    todo=[entry for entry in schedule if entry not in completed]
    if not todo:
        return
    m=TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned=False
    try:
        if m.call("game_status").get("running"):
            raise RuntimeError("Handoff trials require their own empty dedicated server")
        m.call("launch_game",wait_ready_seconds=60)
        owned=True
        with args.records.open("a",buffering=1) as out:
            for i,(seed,arm) in enumerate(todo):
                if i and i%6==0:
                    m.recycle()
                row=episode(m,seed,fixture(seed,seeds.start),arm,model)
                row.update(build=build,model=model_hash)
                print(json.dumps(row,separators=(",",":")),file=out)
                print(seed,arm,row["score"],flush=True)
    finally:
        close(m,owned)


if __name__=="__main__":
    main()
