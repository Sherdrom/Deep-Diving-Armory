"""Check the round-local native combat switch, its physical outcomes, and release of live objectives."""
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

CASES = ("engage","toggle","loss","fire")


def run(server,case):
    fixture = opening(8808,range(8800,8864))
    room,_,kit = encounter_fixture(8808,fixture)
    start(server,fixture["layout"],8808)
    try:
        server.sim_time = server.call("pause_game",paused=True)["roundTime"]
        server.step_wall = 0
        initial = server.command("ddaai combat")
        if "DDACOMBAT private" not in initial or "DDACOMBAT registered" not in server.command("ddaai combat registered"):
            raise ValueError("Unexpected initial combat mode")
        actor,_,entrant,_ = deploy_crew(server,fixture,"station",None,room,kit,SETTINGS["station"])
        trace = []
        def sample(tick):
            status = server.command(f"ddaai {actor}").split(" | ")[0]
            native = server.call("inspect_entity",id=actor,detail="full")[0]["details"]["ai"]["objective"]
            match = re.search(r"N\d+ (\w+) visible=(\d+).*?projectiles=(\d+).*?registered=(True|False) hazard=(True|False)",status)
            if not match:
                raise ValueError(status)
            action,visible,shots,registered,hazard = match.groups()
            return dict(t=tick,action=action,visible=int(visible),shots=int(shots),registered=registered=="True",hazard=hazard=="True",native=native)
        at = None
        for tick in range(3,421,3):
            server.step(3)
            state = sample(tick)
            trace.append(state)
            if at is not None or state["action"] != "Engage" or not state["registered"] or state["native"] != "combat":
                continue
            at = tick
            if case == "toggle":
                if "DDACOMBAT private" not in server.command("ddaai combat private"):
                    raise ValueError("Private combat mode was not restored")
                trace.append(sample(tick))
            elif case == "loss":
                server.place(entrant,381,0)
            elif case == "fire":
                server.call("set_hull_state",hullId=room,fire="ignite",fire_size=200)
        return dict(case=case,initial=initial,entrant=entrant,intervention=at,trace=trace)
    finally:
        server.call("end_round")


def check(row):
    case, trace, at = row["case"], row["trace"], row["intervention"]
    if at is None or not any(s["registered"] for s in trace):
        raise ValueError(f"{case}: no native visual engagement")
    if any(s["registered"] and s["visible"] != row["entrant"] for s in trace):
        raise ValueError(f"{case}: registered an unseen target")
    during = next(s for s in trace if s["t"] == at)
    after = trace[trace.index(during)+1:]
    if case == "engage":
        if not any(s["shots"] > 0 for s in trace):
            raise ValueError("No native projectile during confirmed contact")
    elif case == "toggle":
        if any(s["registered"] for s in after) or after[0]["native"]=="combat":
            raise ValueError("Turning off left the registered objective active")
    elif case == "loss":
        if any(s["visible"] or s["registered"] or s["shots"]!=during["shots"] for s in after):
            raise ValueError("Old target survived loss of sight")
    elif case == "fire":
        if not any(s["hazard"] and not s["registered"] for s in after) or any(s["shots"]!=during["shots"] for s in after):
            raise ValueError("Fire did not interrupt registered combat")
    print(case, "passed at frame",at)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("--report",action="store_true")
    args = parser.parse_args()
    if args.report:
        rows = [json.loads(line) for line in args.out.read_text().splitlines()]
        if [r["case"] for r in rows] != list(CASES) or len({r["build"] for r in rows}) != 1:
            raise ValueError("Incomplete native regression")
        for row in rows:
            check(row)
        return
    target = {"Darwin":"Mac","Linux":"Linux","Windows":"Windows"}[platform.system()]
    build = hashlib.sha256((MOD/"bin"/target/"Server"/"Deep-Diving-ArmoryServer.dll").read_bytes()).hexdigest()
    server = TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("An isolated, stopped dedicated server is required")
        with args.out.open("x",buffering=1) as out:
            server.call("launch_game")
            owned = True
            server.wait_empty_lobby()
            for case in CASES:
                row = run(server,case)
                print(json.dumps(dict(build=build,**row),separators=(",",":")),file=out)
                check(row)
    finally:
        close(server,owned)


if __name__ == "__main__":
    main()
