"""Replay four native same-room timeouts, recording received information and held game items."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import platform
import re
from xml.etree import ElementTree

from patrol.handoff import deploy_crew, encounter_fixture, rows_at
from harness.maps import rooms
from harness.native import MOD, close, native_states, start
from patrol.route_native import TrialServer
from station.station_benchmark import opening, SETTINGS

SEEDS = (8808,8816,8833,8849)
STYLES = ("stock","item-priority","neighbor")
ITEMS = {"deep_rgd5_weapon","deep_stun_grenade_weapon"}


def run(server,seed,variant):
    f = opening(seed,range(8800,8864))
    room,_,kit = encounter_fixture(seed,f)
    if variant == "neighbor":
        with gzip.open(MOD/"sub"/(f["layout"]+".sub")) as xml:
            ids = [int(h.get("ID")) for h in ElementTree.parse(xml).getroot().findall("Hull")]
        links = rooms(f["layout"])
        f["ordinary"] = min(ids[j] for j in links[ids.index(f["elite"])])
    start(server,f["layout"],seed)
    try:
        server.sim_time = server.call("pause_game",paused=True)["roundTime"]
        server.step_wall = 0
        ids = deploy_crew(server,f,"station",None,room,kit,SETTINGS["station"])
        trace = []
        for tick in range(0,1801,60):
            if tick:
                server.step(60)
            states = native_states(server,ids)
            actors = []
            for actor in ids:
                item = server.call("inspect_entity",id=actor,detail="full")[0]
                fields = item["details"]
                status = server.command(f"ddaai {actor}")
                guard = re.search(r"N\d+ (\w+) visible=(\d+) cue=(\w+) estimateLocal=\(([^)]+)\) projectiles=(\d+)",status)
                entry = dict(pos=item["position"],hull=states[actor]["hull"],vitality=fields["vitality"],
                             held=[w["identifier"] for w in fields["heldItems"]],ai=fields.get("ai"),
                             guard=guard.groups() if guard else None)
                native = re.search(r" (native=[^|]+)",status)
                if native:
                    entry["native"] = dict(pair.split("=",1) for pair in native[1].split())
                if not tick:
                    entry["inventory"] = [(it["slotType"],it["identifier"]) for it in fields["inventory"]]
                actors.append(entry)
            trace.append([tick,actors])
            if states[ids[2]]["down"] or states[ids[0]]["dead"]:
                break
        return dict(seed=seed,fixture=f,entrantRoom=room,ids=ids,kit=kit,trace=trace)
    finally:
        server.call("end_round")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path",type=Path)
    parser.add_argument("--variant",choices=STYLES,default="stock")
    parser.add_argument("--report",action="store_true")
    args = parser.parse_args()
    if args.report:
        rows = rows_at(args.path)
        keys = [(r["seed"],r["variant"]) for r in rows]
        if len(set(keys)) != len(keys) or set(keys) != {(s,v) for s in SEEDS for v in STYLES}:
            raise ValueError("Incomplete diagnostic comparison")
        if len({r["build"] for r in rows}) != 1:
            raise ValueError("Diagnostic variants used different assemblies")
        for r in rows:
            trace = r["trace"]
            f = r["fixture"]
            if ([t for t,_ in trace] != list(range(0,trace[-1][0]+1,60)) or
                    [a["hull"] for a in trace[0][1]] != [f["elite"],f["hunter"],r["entrantRoom"],f["ordinary"]]):
                raise ValueError("Incorrect opening or incomplete native time series")
            held = Counter(tuple(actors[0]["held"]) for _,actors in trace)
            final = trace[-1][1][0]["guard"]
            print(r["seed"],r["variant"],"ticks",trace[-1][0],"most frequent equipped items",
                  held.most_common(1),"elite projectiles",final[-1] if final else None)
        return
    path = MOD/"weapon/explosive/explosive.xml"
    priorities = {i.get("identifier"):int(i.find("RangedWeapon").get("combatPriority"))
                  for i in ElementTree.parse(path).iter("Item") if i.get("identifier") in ITEMS}
    if priorities != dict.fromkeys(ITEMS,0 if args.variant == "item-priority" else 800):
        parser.error("The isolated package does not match the assigned item-priority condition")
    target = {"Darwin":"Mac","Linux":"Linux","Windows":"Windows"}[platform.system()]
    build = hashlib.sha256((MOD/"bin"/target/"Server"/"Deep-Diving-ArmoryServer.dll").read_bytes()).hexdigest()
    server = TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("Diagnostic needs an isolated, stopped dedicated server")
        with args.path.open("x",buffering=1) as output:
            server.call("launch_game")
            owned = True
            server.wait_empty_lobby()
            for seed in SEEDS:
                row = run(server,seed,args.variant)
                print(json.dumps(dict(build=build,variant=args.variant,**row),separators=(",",":")),file=output)
    finally:
        close(server,owned)


if __name__ == "__main__":
    main()
