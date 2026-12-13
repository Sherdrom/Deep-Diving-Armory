"""Paired N9 hunter trials on an isolated dedicated server. No clients or scripted opponent moves."""
import argparse
from collections import Counter
from functools import lru_cache
import gzip
import hashlib
import json
import math
import platform
import random
import re
import time
from pathlib import Path
from xml.etree import ElementTree

from harness.native import HERE, MCP, MOD, ROOMS, close, native_states, start
from harness.maps import rooms
from harness import opening_queue
from patrol.fit_squad import duo_seeds, select_arm, wide_start

HORIZON = 1800
HUNTER = "deep_grizzlies_hunter_elite"
ENTRANT = "deep_pirate_soldier"


class TrialServer(MCP):
    def step(self, frames):
        t = time.monotonic()
        reply = self.call("step_frames",frames=frames,accelerated=True)
        actual = reply["roundTime"]
        if (not reply["paused"] or reply["frames"] != frames or
                abs(actual-self.sim_time-frames/60) > .003):
            raise RuntimeError(f"Unexpected fixed update count/time: {frames} after {self.sim_time}: {reply}")
        self.sim_time = actual
        self.step_wall += time.monotonic()-t


@lru_cache(maxsize=2)
def _starts(layout, snapshot):
    """Cache map-dependent choices only. A changed map cannot hit the old entry."""
    root = ElementTree.fromstring(gzip.decompress(snapshot))
    hulls = root.findall("Hull")
    edges = rooms(layout)
    if (MOD / "sub" / (layout + ".sub")).read_bytes() != snapshot:
        raise ValueError("Map changed during opening enumeration")
    ids = [int(h.get("ID")) for h in hulls]

    def fits(i):
        _, _, w, h = map(int, hulls[i].get("rect").split(","))
        return w >= 300 and h >= 168

    choices = []
    for at, neighbors in enumerate(edges):
        if len(neighbors) < 3 or not fits(at):
            continue
        frontier, seen = {at}, {at}
        targets = [(ids[at],)]
        for _ in range(2):
            nxt = {j for i in frontier for j in edges[i]} - seen
            eligible = tuple(ids[i] for i in sorted(nxt) if fits(i))
            if eligible:
                frontier, seen = nxt, seen | nxt
            targets.append(eligible or targets[-1])
        choices.append((ids[at], tuple(targets)))
    return tuple(choices)


def starting_rooms(layout):
    return _starts(layout, (MOD / "sub" / (layout + ".sub")).read_bytes())


def opening(seed):
    rng = random.Random(34712 + seed)
    layout = list(ROOMS)[seed % 2]
    at, targets = rng.choice(starting_rooms(layout))
    # Four consecutive two-map/two-roster blocks balance same room, adjacent, two hops, adjacent.
    steps = (0, 1, 2, 1)[seed // 4 % 4]
    other = rng.choice(targets[steps])
    duo = seed // 2 % 2 == 1
    return dict(layout=layout, hunters=2 if duo else 1, home=at, target=other,
                hunterKit=rng.randrange(2), entrantKit=rng.randrange(5), side=rng.choice([-1,1]), hops=steps)


def roster(m, prefab, team):
    reply = m.command(f"ddaai roster {prefab} {team}")
    return sorted(map(int, re.findall(r"DDACAST id=(\d+)", reply)))


def episode(m, seed, arm, contract=False, squad_model=None, prepare_fixture=None, configure=None, preparation=None):
    fixture = opening(seed)
    assignment = select_arm(squad_model, wide_start(fixture)) if arm == "squad" else arm
    if assignment == "mixed" and fixture["hunters"] != 2:
        raise ValueError("Mixed assignments need two hunters")
    start(m, fixture["layout"], seed)
    try:
        m.sim_time=m.call("pause_game",paused=True)["roundTime"]
        m.step_wall=0
        setup = prepare_fixture(m, fixture) if prepare_fixture else None
        if preparation is not None:
            preparation.begin(m)

        def queue(kind, kit, room, dx):
            if "DDAFIXTURE queued" not in m.command(f"ddaai fixture {kind} {kit} {room} {dx}"):
                raise RuntimeError("fixed prefab placement failed")

        for i in range(fixture["hunters"]):
            queue("hunter",fixture["hunterKit"],fixture["home"],-fixture["side"]*(70-i*40))
        entrant_kind = preparation.entrant_fixture if preparation is not None else "entrant"
        entrant_prefab = preparation.entrant_prefab if preparation is not None else ENTRANT
        queue(entrant_kind,fixture["entrantKit"],fixture["target"],fixture["side"]*100)
        for _ in range(15):
            m.step(3)
            hunters, players = roster(m,HUNTER,0), roster(m,entrant_prefab,1)
            if len(hunters) == fixture["hunters"] and len(players) == 1:
                break
        else:
            raise RuntimeError(f"Unexpected native roster: {hunters}, {players}")
        entrant = players[0]
        ids=hunters+players
        expected=[fixture["home"]]*len(hunters)+[fixture["target"]]
        # A queued character can enter the roster before the physics update assigns its CurrentHull.
        for _ in range(12):
            initial=native_states(m,ids)
            if [initial[i]["hull"] for i in ids] == expected:
                break
            m.step(1)
        else:
            raise RuntimeError(f"Fixture hulls did not settle: {initial} for {fixture}")
        if any(s["dead"] or s["down"] or s["lastattacker"] for s in initial.values()):
            raise RuntimeError(f"Encounter already started: {initial}")
        if preparation is not None:
            cast = [("hunter", HUNTER, 0, fixture["home"], fixture["hunterKit"])] * len(hunters)
            cast.append(("entrant", entrant_prefab, 1, fixture["target"], fixture["entrantKit"]))
            preparation.release(m, ids, cast)
        contexts=[]
        if arm != "rule":
            for seat, hunter in enumerate(hunters):
                policy = ("adaptive" if seat == 0 else "follow") if assignment == "mixed" else assignment
                setting = (HERE / "models/arrival-v5.b64").read_text().strip() if policy == "v5" else policy
                values = json.loads((HERE/"models/traversal-v7.json").read_text()) if policy == "adaptive" else None
                reply=m.command(f"ddaai duty {hunter} auto {setting}")
                if arm == "route" and "role=hunter" not in reply:
                    reply=m.command(f"ddaai duty {hunter} auto on")
                context=re.search(r"context=(\d+)",reply)
                expected_route = 7 if arm == "survey" else 6 if arm == "route" else None
                if values is not None:
                    if context is None:
                        raise RuntimeError(reply)
                    expected_route = 7 if values[int(context[1])] > 0 else 6
                if "role=hunter" not in reply or (expected_route and f"route={expected_route} " not in reply):
                    raise RuntimeError(reply)
                if policy == "follow" and " route=" in reply:
                    raise RuntimeError(f"Scripted patrol unexpectedly has a learned route: {reply}")
                if context:
                    if arm in ("mixed", "squad") and bool(int(context[1]) & 1) != wide_start(fixture):
                        raise RuntimeError("Native hull width differs from the selector input")
                    contexts.append(int(context[1]))
        else:
            for hunter in hunters:
                if "DDADUTY off" not in m.command(f"ddaai duty {hunter}"):
                    raise RuntimeError("Ordinary guard unexpectedly has an experimental duty")
        actors = configure(m,hunters) if configure is not None else None
        ticks=0
        movement=[]
        last=None
        first_result=None
        while True:
            states=native_states(m,ids)
            occupied=[states[i]["hull"] for i in ids]
            if ticks == 0 and (occupied != expected
                               or any(s["dead"] or s["down"] for s in states.values())):
                raise RuntimeError(f"Invalid starting roster {states} for {fixture}")
            if occupied != last:
                movement.append([ticks,*occupied])
                last=occupied
            p=states[entrant]
            win=(p["dead"] or p["down"]) and p["lastattacker"] in hunters
            terminal=win or p["dead"] or all(states[h]["dead"] for h in hunters)
            if first_result is None and (terminal or ticks == HORIZON):
                first_result=(win,ticks,states)
            if terminal or ticks >= (3*HORIZON if contract else HORIZON):
                break
            m.step(30)
            ticks+=30
        route=[m.command(f"ddaai duty {h}").strip() for h in hunters] if arm!="rule" else []
        first_win,first_ticks,first_states=first_result
        row=dict(seed=seed,arm=arm,fixture=fixture,win=first_win,ticks=first_ticks,movement=movement,
                 stepWall=round(m.step_wall,3),hunters=hunters,entrant=entrant,final=first_states,route=route,contexts=contexts)
        if contract:
            row["at90"] = dict(win=win, ticks=ticks, final=states)
        if arm in ("mixed", "squad"):
            row["assignment"] = assignment
        if actors is not None:
            row["actors"] = actors
        if setup is not None:
            row["setup"] = setup
        return row
    finally:
        m.call("end_round")


def report(rows, first, count, arms, stride=1, seeds=None):
    groups={}
    for r in rows:
        g=groups.setdefault(r["seed"],{})
        if r["arm"] in g:
            raise ValueError("Duplicate arm")
        g[r["arm"]]=r
    expected = range(first,first+count*stride,stride) if seeds is None else seeds
    if set(groups)!=set(expected) or any(set(g)!=set(arms) for g in groups.values()):
        raise ValueError("Incomplete paired data")
    if len({r["build"] for r in rows})!=1:
        raise ValueError("Cannot compare different builds")
    for g in groups.values():
        if len({json.dumps(r["fixture"],sort_keys=True) for r in g.values()})!=1:
            raise ValueError("Unpaired initial fixture")
        for r in g.values():
            if r["fixture"] != opening(r["seed"]):
                raise ValueError("Unexpected opening")
            p=r["final"][str(r["entrant"])]
            if r["win"]!=((p["dead"] or p["down"]) and p["lastattacker"] in r["hunters"]):
                raise ValueError("Result disagrees with native finishing state")
    base=arms[0]
    for arm in arms[1:]:
        better=sum(g[arm]["win"] and not g[base]["win"] for g in groups.values())
        worse=sum(g[base]["win"] and not g[arm]["win"] for g in groups.values())
        n=better+worse
        p=min(1,2*sum(math.comb(n,k) for k in range(min(better,worse)+1))/2**n)
        strata={}
        for g in groups.values():
            fixture=g[arm]["fixture"]
            group=strata.setdefault((fixture["layout"],fixture["hunters"]),[])
            group.append(int(g[arm]["win"])-int(g[base]["win"]))
        rng=random.Random(959)
        bootstrap=sorted(sum(sum(rng.choices(g,k=len(g))) for g in strata.values())/count for _ in range(10000))
        print(f"{arm} vs {base}: {better} better, {worse} worse, {count-n} tied; delta {(better-worse)/count:.2%}, two-sided exact p={p:.6g}")
        if n:
            print(f"95% stratified paired bootstrap interval: {bootstrap[249]:.2%} to {bootstrap[9749]:.2%}")
        else:
            print("No discordant outcomes; these pairs cannot estimate variation by bootstrap.")
    for arm in arms:
        sample=[g[arm] for g in groups.values()]
        print(arm,sum(r["win"] for r in sample),"/",len(sample),Counter((r["fixture"]["hunters"],r["win"]) for r in sample))


def collect_queue(args,schedule,digest,model_hash,squad_model):
    maps = {name:hashlib.sha256((MOD/"sub"/(name+".sub")).read_bytes()).hexdigest()
            for name in ROOMS}
    protocol = dict(build=digest,model=model_hash,maps=maps,contract=args.contract,
                    script=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    fixtures = {}
    def verify(row):
        seed = row["seed"]
        if seed not in fixtures:
            fixtures[seed] = opening(seed)
        if (row["build"]!=digest or row["fixture"]!=fixtures[seed]
                or ("at90" in row)!=args.contract
                or row.get("squadModel")!=(model_hash if row["arm"]=="squad" else None)):
            raise ValueError("Unexpected queued build, opening, duration or model")
    m,owned,rounds = None,False,0
    def play(seed,arm,group_size):
        nonlocal m,owned,rounds
        if m is None:
            m = TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
            if m.call("game_status").get("running"):
                raise RuntimeError("Dedicated test requires its own server")
            m.call("launch_game",wait_ready_seconds=60)
            owned = True
        elif group_size and rounds and rounds+group_size>6:
            m.recycle()
            rounds = 0
        start_time = time.monotonic()
        row = episode(m,seed,arm,args.contract,squad_model)
        row.update(build=digest,wall=time.monotonic()-start_time)
        if arm=="squad":
            row["squadModel"] = model_hash
        rounds += 1
        print(args.queue_worker,seed,arm,row["ticks"],flush=True)
        return row
    try:
        partial = opening_queue.collect(args.out,args.queue_worker,schedule,protocol,play,verify=verify)
        if partial:
            print("Partial groups at this instant",partial,flush=True)
    finally:
        if m is not None:
            close(m,owned)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--start",type=int,required=True)
    ap.add_argument("--count",type=int,required=True)
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--queue-worker",help="Local POSIX worker name. All isolated workers use the same --out.")
    ap.add_argument("--arms",nargs="+",choices=["route","survey","adaptive","v5","rule","follow","mixed","squad"],default=["rule","route"])
    ap.add_argument("--duos", action="store_true", help="Sample only balanced two-hunter openings.")
    ap.add_argument("--squad-model", type=Path, help="Frozen second-hunter assignment values for the squad arm.")
    ap.add_argument("--report",action="store_true")
    ap.add_argument("--contract",action="store_true",help="Record both 30s and 90s endpoints of the same encounter.")
    ap.add_argument("--active-control",action="store_true",help="Include scripted clue-following patrol on every third confirmation seed.")
    args=ap.parse_args()
    if args.queue_worker is not None and args.report:
        ap.error("Run --report after all queue workers exit, without --queue-worker")
    output = args.out.resolve()
    queued = output.with_name(output.name+".queue").exists()
    if queued and not args.report and args.queue_worker is None:
        ap.error("Resume this output with --queue-worker")
    if args.active_control and (args.duos or args.start!=3600 or args.count!=96 or args.arms!=["rule","adaptive"]):
        ap.error("The additional active control uses the frozen 96-pair confirmation schedule")
    if bool(args.squad_model) != ("squad" in args.arms) or ({"mixed", "squad"} & set(args.arms) and not args.duos):
        ap.error("Squad arms require --duos, and the squad arm requires --squad-model")
    model_bytes = args.squad_model.read_bytes() if args.squad_model else None
    squad_model = json.loads(model_bytes) if model_bytes else None
    model_hash = hashlib.sha256(model_bytes).hexdigest() if model_bytes else None
    rows = []
    if args.queue_worker is None and args.out.exists():
        rows = [json.loads(l) for l in args.out.read_text().splitlines()]
    if any(("at90" in r) != args.contract for r in rows):
        raise ValueError("Encounter duration differs")
    schedule=[]
    seeds = duo_seeds(args.start,args.count) if args.duos else range(args.start,args.start+args.count)
    for seed in seeds:
        arms=list(args.arms)
        if args.active_control and seed % 3 == 0:
            arms.append("follow")
        random.Random(7102+seed).shuffle(arms)
        schedule.extend((seed,arm) for arm in arms)
    for r in rows:
        if r.get("squadModel") != (model_hash if r["arm"] == "squad" else None):
            raise ValueError("Frozen selector differs from existing records")
        if r["arm"] in ("mixed", "squad"):
            expected = "mixed" if r["arm"] == "mixed" else select_arm(squad_model, wide_start(r["fixture"]))
            if r.get("assignment") != expected:
                raise ValueError("Recorded squad assignment disagrees with the selected arm")
    if args.report:
        recorded = [(row["seed"], row["arm"]) for row in rows]
        if len(recorded) != len(schedule) or set(recorded) != set(schedule):
            raise ValueError("Results do not match the complete evaluation schedule")
        if queued:
            owners = {}
            for row in rows:
                if not row.get("worker") or owners.setdefault(row["seed"],row["worker"])!=row["worker"]:
                    raise ValueError("Missing worker or split opening")
            # Use the planned order for the seeded bootstrap regardless of completion order.
            by_key = dict(zip(recorded,rows))
            rows = [by_key[k] for k in schedule]
        if args.contract:
            for r in rows:
                long=r["at90"]
                if (not 0 <= r["ticks"] <= HORIZON or not r["ticks"] <= long["ticks"] <= 3*HORIZON
                        or r["win"] and (not long["win"] or r["ticks"]!=long["ticks"])):
                    raise ValueError("Conflicting 30s and 90s checkpoints")
        for when in ([30,90] if args.contract else [30]):
            print(f"{when} simulated seconds")
            sample=rows if when==30 else [{**r,**r["at90"]} for r in rows]
            report([r for r in sample if r["arm"] in args.arms],args.start,args.count,args.arms,seeds=seeds)
            if args.active_control:
                print("Active scripted patrol")
                report([r for r in sample if r["seed"]%3==0 and r["arm"]!="rule"],
                       args.start,args.count//3,["follow","adaptive"],3)
        return
    target = {"Darwin": "Mac", "Linux": "Linux", "Windows": "Windows"}[platform.system()]
    plugin = MOD / "bin" / target / "Server" / "Deep-Diving-ArmoryServer.dll"
    digest = hashlib.sha256(plugin.read_bytes()).hexdigest()
    if args.queue_worker is not None:
        return collect_queue(args,schedule,digest,model_hash,squad_model)
    done={(r["seed"],r["arm"]) for r in rows}
    if len(rows)!=len(done) or done-set(schedule) or any(r["build"]!=digest or r["fixture"]!=opening(r["seed"]) for r in rows):
        raise ValueError("Existing rows differ from this protocol/build")
    todo=[s for s in schedule if s not in done]
    if not todo:
        return
    m=TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned=False
    try:
        if m.call("game_status").get("running"):
            raise RuntimeError("Dedicated test requires its own server")
        m.call("launch_game",wait_ready_seconds=60)
        owned=True
        with args.out.open("a",buffering=1) as f:
            for i,(seed,arm) in enumerate(todo):
                if i and i % 6 == 0:
                    m.recycle()
                row=episode(m,seed,arm,args.contract,squad_model)
                row["build"]=digest
                if arm == "squad":
                    row["squadModel"] = model_hash
                print(json.dumps(row,separators=(",",":")),file=f)
                print(seed,arm,row["win"],row["ticks"],len(row["movement"]),flush=True)
    finally:
        close(m,owned)


if __name__ == "__main__":
    main()
