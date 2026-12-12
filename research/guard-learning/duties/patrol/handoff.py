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
import signal
from xml.etree import ElementTree

from harness.maps import rooms
from harness.native import MOD, ROOMS, Judge, close, native_states, start
from patrol.route_native import ENTRANT, HUNTER, TrialServer, roster

RESIDENT = "deep_grizzlies_political_commissar_elite"
TRAIN = range(6200, 6224)
TEST = range(6600, 6632)
TRANSFER = range(7000, 7024)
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
    offset = {6000: 0, 6200: 12, 6600: 40, 7000: 70, 8000: 85, 8200: 93,
              8400: 23, 8600: 55, 8800: 28, 9000: 45, 9200: 59, 9400: 48, 9600: 51,
              9800: 16, 10000: 19, 10200: 73}[base]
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


def check_received(f, weights, initial):
    if weights is None:
        return
    elite,hunter=(reply_fields(s,"hn other assign") for s in initial)
    expected=actions(weights,f)
    if ([elite["hn"],hunter["hn"],hunter["other"]]!=[f["en"],f["hn"],f["en"]] or
            str(hunter["assign"])+str(elite["assign"])!=expected or elite["other"]!=int(expected[0])):
        raise ValueError(f"Native handoff mismatch: {f}, {initial}, expected {expected}")


def deploy_crew(server, f, arm, model, entrant_room=None, kit=0, settings=None, receipts=None, preparation=None):
    cast=[("resident",RESIDENT,0,f["elite"],0),("hunter",HUNTER,0,f["hunter"],0)]
    entrant_prefab = f.get("entrantPrefab", ENTRANT)
    if entrant_room is not None:
        cast.append(("entrant",entrant_prefab,1,entrant_room,kit))
    if "ordinary" in f:
        cast.append(("ordinary","deep_grizzlies_political_commissar",0,f["ordinary"],0))
    if "secondEntrant" in f:
        other = f["secondEntrant"]
        if entrant_room is None or other["room"] == entrant_room:
            raise ValueError("The two-entrant fixture requires two distinct starting rooms")
        cast.append(("entrant",entrant_prefab,1,other["room"],other["kit"]))
    mission_cast = f.get("missionCast", {})
    cast = [(kind, mission_cast[kind]["prefab"] if kind in mission_cast else prefab, team, room, item_set)
            for kind, prefab, team, room, item_set in cast]
    if preparation is not None:
        preparation.begin(server)
    for kind,prefab,team,room,item_set in [cast[1],cast[0],*cast[2:]]:
        dx=65 if team else 0
        command = mission_cast[kind]["fixture"] if kind in mission_cast else kind
        if preparation is not None and kind == "entrant":
            command = preparation.entrant_fixture
        ack = server.command(f"ddaai fixture {command} {item_set} {room} {dx}").strip()
        expected = "DDAFIXTURE queued"
        if kind in mission_cast:
            expected += f" required={prefab} mission={f['mission']}"
        if expected not in ack:
            raise RuntimeError(f"Could not queue {kind}: {ack}")
        if kind in mission_cast and receipts is not None:
            receipts["spawn-" + kind] = ack
    groups = defaultdict(list)
    for index, (_, prefab, team, room, _) in enumerate(cast):
        groups[prefab,team].append((index,room))
    for _ in range(18):
        server.step(2)
        members = {group: roster(server,*group) for group in groups}
        if any(len(members[g]) != len(groups[g]) for g in groups):
            continue
        state = native_states(server,[actor for group_ids in members.values() for actor in group_ids])
        ids = [None] * len(cast)
        for group, slots in groups.items():
            by_room = {state[i]["hull"]: i for i in members[group]}
            for index, room in slots:
                ids[index] = by_room.get(room)
        if None not in ids and len(set(ids)) == len(cast):
            break
    else:
        raise RuntimeError(f"Initial positions differ from {f}")
    if any(s["down"] or s["dead"] or s["removed"] or s["lastattacker"] for s in state.values()):
        raise RuntimeError("Invalid starting roster")
    if preparation is not None:
        preparation.release(server, ids, cast)
    if settings is not None:
        for actor,(kind,*_) in zip(ids,cast):
            if kind not in settings:
                continue
            command = settings[kind]
            ack = server.command(f"ddaai duty {actor} {command}")
            expected = "DDADUTY off" if command=="off" else f"role={command.split()[0]} "
            if expected not in ack:
                raise RuntimeError(ack)
            if receipts is not None:
                receipts[kind] = ack.strip()
        return ids
    weights=policy(arm,model)
    for actor,role in zip(ids,("outpost","hunter")):
        setting = ("adaptive" if role=="hunter" else "on") if weights is None else "relay:"+",".join(map(str,weights))
        ack=server.command(f"ddaai duty {actor} {role} {setting}")
        if f"role={role} " not in ack or (weights is not None and "offers=0 " not in ack):
            raise RuntimeError(ack)
    return ids


def episode(server, seed, f, arm, model):
    start(server, f["layout"], seed)
    try:
        server.sim_time=server.call("pause_game",paused=True)["roundTime"]
        server.step_wall=0
        ids=deploy_crew(server,f,arm,model)
        weights=policy(arm,model)
        if "DDAHANDOFF probe" not in server.command(f"ddaai handoffprobe {ids[0]} {f['goal']}"):
            raise RuntimeError("Controlled regional report failed")
        def duties():
            return [server.command(f"ddaai duty {i}").strip() for i in ids]
        initial=duties()
        check_received(f,weights,initial)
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


def encounter_fixture(seed,f):
    index=(seed-TRANSFER.start)//2%4
    entrant_room=[f["elite"],f["hunter"],f["goal"],f["goal"]][index]
    exit_room=next(h for h in (ROOMS[f["layout"]][1],*ROOMS[f["layout"]]) if h!=entrant_room)
    return entrant_room,exit_room,random.Random(94163+seed).randrange(5)


def encounter(server,seed,f,arm,model,settings=None,combat_mode=None,configure=None,preparation=None):
    room,exit_room,kit=encounter_fixture(seed,f)
    with gzip.open(MOD / "sub" / (f["layout"]+".sub")) as src:
        zone={int(h.get("ID")) for h in ElementTree.parse(src).getroot().findall("Hull")} - {exit_room}
    if "secondEntrant" in f and (room not in zone or f["secondEntrant"]["room"] not in zone):
        raise ValueError("Both entrants must start inside the encounter zone")
    start(server,f["layout"],seed)
    try:
        server.sim_time=server.call("pause_game",paused=True)["roundTime"]
        server.step_wall=0
        combat = {}
        if combat_mode is not None:
            ack = server.command(f"ddaai combat {combat_mode}").strip()
            if combat_mode not in ("registered","private") or f"DDACOMBAT {combat_mode}" not in ack:
                raise RuntimeError("Native combat mode was not acknowledged")
            combat["combatReceipt"] = ack
        receipts = {}
        ids=deploy_crew(server,f,arm,model,room,kit,settings,receipts,preparation)
        elite,hunter,entrant=ids[:3]
        if configure is not None:
            combat["actors"] = configure(server,[elite,hunter])
        entrants = [entrant, ids[-1]] if "secondEntrant" in f else [entrant]
        required = required_defenders(f, ids)
        judge=Judge(entrants,required,zone)
        prior=None
        trace=[]
        hunter_credit=False
        for tick in range(0,1801,30):
            if tick:
                server.step(30)
            states=native_states(server,ids)
            end=judge.update(states,tick,last=tick==1800)
            hunter_credit |= any((states[i]["dead"] or states[i]["down"]) and states[i]["lastattacker"] == hunter
                                 for i in entrants)
            if states!=prior or end:
                trace.append([tick,states])
                prior=states
            if end:
                return dict(seed=seed,arm=arm,fixture=f,ids=ids,entrantRoom=room,exit=exit_room,kit=kit,
                            end=end,hunterCredit=hunter_credit,trace=trace,
                            final=[server.command(f"ddaai duty {i}").strip() for i in ids if i not in entrants],
                            **({"entrants":entrants} if len(entrants) > 1 else {}),
                            **({"requiredIds":required} if "missionCast" in f else {}),
                            **combat, **({"receipts":receipts} if receipts else {}))
    finally:
        server.call("end_round")


def radio_smoke(server):
    # Same two equipped actors, one artificial room report, no other updates between channel change and delivery.
    f=fixture(6006,6000)
    for isolate in (False,True):
        start(server,f["layout"],6006)
        try:
            server.sim_time=server.call("pause_game",paused=True)["roundTime"]
            server.step_wall=0
            elite,hunter=deploy_crew(server,f,"10",None)
            if isolate:
                gear=server.call("inspect_entity", id=hunter, detail="full")[0]["details"]["inventory"]
                headsets={entry["id"] for entry in gear if entry["identifier"]=="headset"}
                if len(headsets)!=1:
                    raise ValueError(f"Unexpected receiver headsets {headsets}")
                changed=server.call("set_component_field",entityId=headsets.pop(),component="WifiComponent",field="Channel",value=3987)
                if changed["newValue"]!=3987 or changed["oldValue"]==3987:
                    raise ValueError(changed)
            if "DDAHANDOFF probe" not in server.command(f"ddaai handoffprobe {elite} {f['goal']}"):
                raise RuntimeError("No controlled observation")
            e=reply_fields(server.command(f"ddaai duty {elite}"),"offers ack")
            h=reply_fields(server.command(f"ddaai duty {hunter}"),"receipts")
            if e["offers"]!=1 or e["ack"]!=int(not isolate) or h["receipts"]!=e["ack"]:
                raise RuntimeError(f"Unexpected radio receipt: {e}, {h}")
            print("different channels" if isolate else "matching channels", e, h, flush=True)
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


def training_groups(rows):
    groups=grouped(rows,TRAIN,FORCED)
    for row in rows:
        check_received(row["fixture"],policy(row["arm"],None),row["initial"])
    return groups


@lru_cache(None)
def joint_policies():
    # Only the four observable input combinations can distinguish two policies.
    observations = [dict(hn=h, en=e) for h,e in itertools.product((0,1), repeat=2)]
    units={}
    for w in itertools.product(range(-2,3),repeat=3):
        key=tuple(bit(w,a,b) for a,b in itertools.product((0,1),repeat=2))
        if key not in units or (sum(map(abs,w)),w)<(sum(map(abs,units[key])),units[key]):
            units[key]=w
    policies = {}
    for h,e in itertools.product(units.values(),repeat=2):
        w=h+e
        choices = tuple(FORCED.index(actions(w, f)) for f in observations)
        rank = sum(map(abs, w)), w
        if choices not in policies or rank < policies[choices]:
            policies[choices] = rank
    return policies


def replay(groups, check_percent, *, seconds=12, cross_validate=False):
    # All four actions were collected at each opening. Never invent a missing action's outcome.
    samples = 2*seconds
    totals = [[0]*4 for _ in range(4)]
    openings = []
    for g in groups.values():
        f = g["00"]["fixture"]
        context = 2*int(f["hn"]) + int(f["en"])
        full = [24*check_percent*g[a]["found"] + (100-check_percent)*g[a]["home"] for a in FORCED]
        scores = full
        if samples < 24:
            scores = []
            for arm in FORCED:
                trace = g[arm]["movement"][:samples]
                found = any(f["goal"] in pair for pair in trace)
                home = sum(pair[0]==f["elite"] for pair in trace)
                scores.append(samples*check_percent*found + (100-check_percent)*home)
        for arm, score in enumerate(scores):
            totals[context][arm] += score
        openings.append((context, scores, full))

    candidates = []
    for choices, (size, weights) in joint_policies().items():
        total = sum(totals[c][a] for c, a in enumerate(choices))
        candidates.append((-total, size, weights, choices))
    loss, _, weights, _ = min(candidates)
    scale = 100*samples*len(openings)
    result = dict(weights=list(weights), trainingScore=-loss/scale)
    if cross_validate:
        held_out = full_held_out = 0
        for context, scores, full in openings:
            # Refit without any of this opening's four arms, then score the held-out choice.
            _, _, _, choices = min(candidates, key=lambda c: (c[0]+scores[c[3][context]], c[1], c[2]))
            held_out += scores[choices[context]]
            full_held_out += full[choices[context]]
        result.update(openings=len(openings), policies=len(candidates),
                      checkPercent=check_percent, seconds=seconds, leaveOneOpeningOut=held_out/scale,
                      fullHorizonLeaveOneOpeningOut=full_held_out/(2400*len(openings)))
    return result


def fit(rows):
    result = replay(training_groups(rows), 65)
    return dict(weights=result["weights"],build=rows[0]["build"],trainingScore=result["trainingScore"])


def evaluate(rows, model):
    groups=grouped(rows,TEST,("current","nearest","learned"))
    for row in rows:
        check_received(row["fixture"],policy(row["arm"],model),row["initial"])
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


def required_defenders(f, ids):
    if "missionCast" not in f:
        return [ids[0]]
    seats = dict(resident=0, hunter=1)
    if "ordinary" in f:
        seats["ordinary"] = 3
    cast = f["missionCast"]
    if not cast or not cast.keys() <= seats.keys():
        raise ValueError("Invalid required garrison roles")
    return [ids[index] for role, index in seats.items() if role in cast]


def verify_encounter(r,f,*,observation_limit=1800):
    """Default to a full task. Only explicit short diagnostics can end at ten seconds."""
    if observation_limit not in (600,1800):
        raise ValueError("Unknown encounter observation limit")
    seed = r["seed"]
    if r["fixture"] != f or (r["entrantRoom"],r["exit"],r["kit"]) != encounter_fixture(seed,f):
        raise ValueError("Invalid native encounter fixture")
    elite,hunter,entrant = r["ids"][:3]
    with gzip.open(MOD/"sub"/(f["layout"]+".sub")) as src:
        zone={int(h.get("ID")) for h in ElementTree.parse(src).getroot().findall("Hull")} - {r["exit"]}
    entrants = [entrant]
    if "secondEntrant" in f:
        entrants.append(r["ids"][-1])
        roster_size = 4 + int("ordinary" in f)
        if r.get("entrants") != entrants or len(r["ids"]) != roster_size or len(set(r["ids"])) != roster_size:
            raise ValueError("Two-entrant roster mismatch")
        if f["secondEntrant"]["room"] == r["entrantRoom"] or f["secondEntrant"]["room"] not in zone:
            raise ValueError("Invalid second entrant's starting room")
    required = required_defenders(f, r["ids"])
    if ("missionCast" in f or "requiredIds" in r) and r.get("requiredIds") != required:
        raise ValueError("Required garrison differs from the mission fixture")
    judge=Judge(entrants,required,zone)
    ticks = [tick for tick,_ in r["trace"]]
    if (not ticks or ticks[0] != 0 or ticks[-1] > observation_limit or ticks != sorted(set(ticks))
            or any(tick % 30 for tick in ticks) or r["end"] not in ("wipe","withdraw","cleared","draw")):
        raise ValueError("Incomplete native encounter or invalid clock")
    snapshots={t:{int(k):v for k,v in state.items()} for t,state in r["trace"]}
    if any(set(state) != set(r["ids"]) for state in snapshots.values()):
        raise ValueError("Native encounter roster changed")
    if len(entrants) > 1:
        expected = [r["entrantRoom"], f["secondEntrant"]["room"]]
        if [snapshots[0][i]["hull"] for i in entrants] != expected or any(room not in zone for room in expected):
            raise ValueError("Both entrants must begin in the encounter zone")
    last=ticks[-1]
    credit=False
    for tick in range(0,last+1,30):
        if tick in snapshots:
            state=snapshots[tick]
        credit |= any((state[i]["down"] or state[i]["dead"]) and state[i]["lastattacker"] == hunter for i in entrants)
        end=judge.update(state,tick,last=tick==observation_limit)
        if end and tick!=last:
            raise ValueError("Encounter continued past its terminal state")
    if end!=r["end"] or credit!=r["hunterCredit"]:
        raise ValueError("Recorded result differs from native trace")


def evaluate_transfer(rows):
    groups=defaultdict(dict)
    for r in rows:
        seed,arm=r["seed"],r["arm"]
        if arm in groups[seed]:
            raise ValueError("Duplicate encounter")
        verify_encounter(r,fixture(seed,TRANSFER.start))
        groups[seed][arm]=r
    if set(groups)!=set(TRANSFER) or any(set(g)!={"current","learned"} for g in groups.values()):
        raise ValueError("Incomplete mission-transfer pairs")
    for arm in ("current","learned"):
        rr=[g[arm] for g in groups.values()]
        print(arm,{k:sum(r["end"]==k for r in rr) for k in ("wipe","withdraw","cleared","draw")},
              "hunter credited",sum(r["hunterCredit"] for r in rr))
        if arm=="learned":
            print("rounds with real offers, acknowledgements, completion",
                  [sum(reply_fields(r["final"][0],k)[k]>0 for r in rr) for k in ("offers","ack","done")])


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase",choices=("pilot","train","fit","replay","test","report","transfer","transfer-report","radio-smoke"))
    ap.add_argument("records",type=Path,nargs="?")
    ap.add_argument("--model",type=Path)
    ap.add_argument("--check-percent", type=int, help="Offline replay only: weight of reaching the reported room (0..100).")
    ap.add_argument("--seconds", type=int, help="Offline replay only: screen using the first 1..12 seconds, also score on all 12.")
    ap.add_argument("--recycle-every", type=int, metavar="ROUNDS",
                    help="Native collection: start a fresh process after this many completed rounds (default 6, 0 keeps it running).")
    args=ap.parse_args()
    if args.recycle_every is not None and (args.phase not in ("train","test","transfer","pilot") or args.recycle_every<0):
        ap.error("--recycle-every requires a native collection phase and a nonnegative round count")
    if args.check_percent is not None and (args.phase!="replay" or not 0<=args.check_percent<=100):
        ap.error("--check-percent requires replay and an integer from 0 to 100")
    if args.seconds is not None and (args.phase!="replay" or not 1<=args.seconds<=12):
        ap.error("--seconds requires replay and an integer from 1 to 12")
    if args.phase=="replay" and args.model:
        ap.error("Replay uses only the recorded training arms")
    if args.phase=="radio-smoke":
        m=TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
        owned=False
        try:
            if m.call("game_status").get("running"):
                raise RuntimeError("Radio smoke requires its own server")
            m.call("launch_game",wait_ready_seconds=60)
            owned=True
            radio_smoke(m)
        finally:
            close(m,owned)
        return
    if args.records is None:
        ap.error("This phase requires a records path")
    if args.phase=="fit" and args.model is None:
        ap.error("Specify the candidate output file with --model")
    rows=rows_at(args.records)
    if args.phase=="replay":
        share = 65 if args.check_percent is None else args.check_percent
        print(json.dumps(replay(training_groups(rows), share, seconds=args.seconds or 12, cross_validate=True)))
        return
    if args.phase=="fit":
        result=fit(rows)
        with args.model.open("x") as out:
            print(json.dumps(result,separators=(",",":")),file=out)
        print(result)
        return
    model=json.loads(args.model.read_text()) if args.model else None
    model_hash=hashlib.sha256(args.model.read_bytes()).hexdigest() if args.model else None
    if args.phase in ("test","report","transfer","transfer-report") and model is None:
        ap.error("Frozen model required")
    if args.phase in ("report","transfer-report"):
        if any(r["model"]!=model_hash or r["build"]!=model["build"] for r in rows):
            raise ValueError("Confirmation model or build differs")
        if args.phase=="report":
            evaluate(rows,model)
        else:
            evaluate_transfer(rows)
        return
    seeds,arms={"pilot":(range(6000,6002),("10","current")), "train":(TRAIN,FORCED),
                "transfer":(TRANSFER,("current","learned")), "test":(TEST,("current","nearest","learned"))}[args.phase]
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
    recycle_every = 6 if args.recycle_every is None else args.recycle_every
    stopping = False
    def finish_round(signum, frame):
        nonlocal stopping
        stopping = True
        print("Finishing the current operation before closing the dedicated server.", flush=True)
    previous_handler = signal.signal(signal.SIGINT, finish_round)
    owned=False
    try:
        if m.call("game_status").get("running"):
            raise RuntimeError("Handoff trials require their own empty dedicated server")
        m.call("launch_game",wait_ready_seconds=60)
        owned=True
        with args.records.open("a",buffering=1) as out:
            for i,(seed,arm) in enumerate(todo):
                if stopping:
                    break
                if i and recycle_every and i%recycle_every==0:
                    m.recycle()
                    if stopping:
                        break
                run=encounter if args.phase=="transfer" else episode
                row=run(m,seed,fixture(seed,seeds.start),arm,model)
                row.update(build=build,model=model_hash)
                print(json.dumps(row,separators=(",",":")),file=out)
                print(seed,arm,row.get("score",row.get("end")),flush=True)
    finally:
        try:
            close(m,owned)
        finally:
            signal.signal(signal.SIGINT, previous_handler)
    if stopping:
        raise SystemExit(130)


if __name__=="__main__":
    main()
