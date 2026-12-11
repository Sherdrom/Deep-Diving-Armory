"""Exercise an observed combat objective when a native room floods, burns or loses contact."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import re

from handoff import deploy_crew, encounter_fixture
from native import MOD, close, start
from route_native import TrialServer
from station_benchmark import SETTINGS, opening

CASES = ("flood","fire","loss","sustained-flood")


def run(server,case):
    seed = 8808
    f = opening(seed,range(8800,8864))
    room,_,kit = encounter_fixture(seed,f)
    start(server,f["layout"],seed)
    try:
        server.sim_time = server.call("pause_game",paused=True)["roundTime"]
        server.step_wall = 0
        ids = deploy_crew(server,f,"station",None,room,kit,SETTINGS["station"])
        trace,applied,effect = [],None,None
        for tick in range(6,601,6):
            server.step(6)
            status = server.command(f"ddaai {ids[0]}")
            match = re.search(r"N\d+ (\w+) visible=(\d+) cue=(\w+) estimateLocal=\([^)]+\) projectiles=(\d+).*? (native=[^|]+)",status)
            if match is None:
                raise ValueError("Expected a build with the native observation patch")
            action,visible,cue,shot,native = match.groups()
            actor = server.call("inspect_entity",id=ids[0],detail="full")[0]["details"]
            sample = dict(t=tick,action=action,visible=int(visible),cue=cue,shots=int(shot),
                          native=dict(x.split("=",1) for x in native.split()),objective=actor["ai"]["objective"],
                          vitality=actor["vitality"],hull=actor["hull"])
            if case == "sustained-flood":
                env = server.call("inspect_entity",id=room,detail="full")[0]["details"]
                sample["environment"] = {k:env[k] for k in ("water","oxygen","lethalPressure","fireCount")}
            trace.append(sample)
            if applied is not None:
                if case == "sustained-flood" and tick < applied+360:
                    server.call("set_hull_state",hullId=room,water_percent=100,oxygen_percent=0)
                continue
            if action != "Engage" or int(visible) != ids[2]:
                continue
            applied = tick
            if case in ("flood","sustained-flood"):
                effect = server.call("set_hull_state",hullId=room,water_percent=100,oxygen_percent=0)
            elif case == "fire":
                effect = server.call("set_hull_state",hullId=room,fire="ignite",fire_size=200)
            else:
                server.place(ids[2],381,0)
        if applied is None:
            raise ValueError("No confirmed visual engagement before the intervention")
        return dict(case=case,seed=seed,applied=applied,effect=effect,trace=trace)
    finally:
        server.call("end_round")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("--build",required=True)
    parser.add_argument("--cases",nargs="+",choices=CASES,default=CASES)
    args = parser.parse_args()
    target = {"Darwin":"Mac","Linux":"Linux","Windows":"Windows"}[platform.system()]
    digest = hashlib.sha256((MOD/"bin"/target/"Server"/"Deep-Diving-ArmoryServer.dll").read_bytes()).hexdigest()
    if digest != args.build:
        parser.error("Installed server differs from the assigned diagnostic build")
    server = TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("Diagnostic requires an isolated, stopped dedicated server")
        with args.out.open("x",buffering=1) as output:
            server.call("launch_game")
            owned = True
            server.wait_empty_lobby()
            for case in args.cases:
                print(json.dumps(dict(build=digest,**run(server,case)),separators=(",",":")),file=output)
    finally:
        close(server,owned)


if __name__ == "__main__":
    main()
