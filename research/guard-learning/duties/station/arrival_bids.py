"""Compare a volunteer's calibrated room travel time against actual native mission outcomes."""
import argparse
import hashlib
import json
from pathlib import Path
import platform

from patrol.handoff import rows_at, reply_fields
from harness.native import MOD, close, native_states, start
from station.registered_benchmark import paired, winners
from patrol.route_native import HUNTER, TrialServer
from station.station_benchmark import SETTINGS, collect
from station.station_native import MAP, ORDINARY, RESIDENT, assign
from station.station_rounds import summary, verify

BUILD = "4375ad7514b15bb1aa2f48bf77e5a31b3d7b48321c58934bd90df21f12324dee"
TAG = "volunteer-arrival-time-v1"
SEEDS = range(10000,10024)
ARMS = {**SETTINGS,"eta":dict(SETTINGS["station"],resident="outpost eta")}


def probe(server, policy, near, build):
    # The commander and one volunteer start three hops from the report; the other is one hop away.
    home, goal, next_room = 157,158,115
    cast = [("resident",RESIDENT,home,"outpost"), ("ordinary",ORDINARY,next_room if near == "ordinary" else home,"ordinary"),
            ("hunter",HUNTER,next_room if near == "hunter" else home,"hunter")]
    start(server,MAP,10101)
    try:
        ids = assign(server,cast,commander=policy)
        before = native_states(server,ids)
        if "DDAHANDOFF probe" not in server.command(f"ddaai handoffprobe {ids[0]} {goal}"):
            raise ValueError("Could not send a coarse compartment report")
        trace = []
        for tick in range(3,481,3):
            server.step(3)
            states = native_states(server,ids)
            duties = [server.command(f"ddaai duty {actor}") for actor in ids]
            trace.append(dict(t=tick,rooms=[states[i]["hull"] for i in ids],duties=duties))
            if any(reply_fields(duties[0],key)[key] for key in ("checkedRooms","interrupted")):
                break
        return dict(build=build,policy=policy,near=near,home=home,goal=goal,start=[before[i]["hull"] for i in ids],trace=trace)
    finally:
        server.call("end_round")


def review_probe(rows, build):
    if {(r["policy"],r["near"]) for r in rows} != {(p,n) for p in ("eta","station") for n in ("ordinary","hunter")} or len(rows)!=4:
        raise ValueError("Missing paired room exchange")
    for r in rows:
        near = r["near"]
        if r["build"] != build or r["start"] != [157,115 if near=="ordinary" else 157,115 if near=="hunter" else 157]:
            raise ValueError("Wrong fixture")
        first = next(s for s in r["trace"] if reply_fields(s["duties"][0],"orders")["orders"] == 1)
        taken = [role for role,ack in zip(("ordinary","hunter"),first["duties"][1:]) if reply_fields(ack,"orders")["orders"]]
        if len(taken) != 1 or (r["policy"] == "eta" and taken != [near]):
            raise ValueError(f"Unexpected receiver for {r['policy']} with {near} nearby: {taken}")
        final = r["trace"][-1]
        if r["policy"] == "eta" and (" result=checked " not in final["duties"][0]
                or final["rooms"][1 if near == "ordinary" else 2] != r["goal"]):
            raise ValueError("The selected volunteer did not actually reach and confirm the room")
        print(r["policy"],"near",near,"selected",taken[0],"frame",first["t"],"last sampled frame",final["t"])


def review(rows, assigned):
    verify(rows,SEEDS,ARMS,TAG,assigned)
    decisions = []
    for row in rows:
        arm = row["arm"]
        ack = row["receipts"]
        if row["build"] != BUILD or "DDACOMBAT registered" not in row["combatReceipt"]:
            raise ValueError("Incorrect build or combat mode")
        if ("route=6 " in ack["hunter"]) != (arm in ("eta","station","current")):
            raise ValueError("Different hunter route policy")
        if arm in ("station","eta") and reply_fields(ack["resident"],"timeBids")["timeBids"] != int(arm=="eta"):
            raise ValueError("The commander did not receive its assigned dispatch rule")
        if arm == "eta":
            metrics = reply_fields(row["final"][0],"timedChecks timedReliefs changedPeer changedOrder orders")
            if metrics["timedChecks"] + metrics["timedReliefs"] != metrics["orders"]:
                raise ValueError("Native dispatch count differs from the commander's assignments")
            decisions.append(metrics)
    if assigned != SEEDS:
        return
    summary(rows)
    print("Dispatch totals", {key:sum(m[key] for m in decisions) for key in decisions[0]})
    changes = sum(m["changedPeer"] + m["changedOrder"] for m in decisions)
    wins = winners(rows)
    for arm in SETTINGS:
        paired(wins,"eta",arm,len(SEEDS))
    advance = (changes > 0 and len(wins["eta"]) > len(wins["station"])
               and all(len(wins["eta"]) >= len(wins[a]) for a in ("current","patrol","rule")))
    print("Advance to independent confirmation:",advance)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation",choices=("collect","report","probe","check-probe"))
    parser.add_argument("path",type=Path)
    parser.add_argument("--chunk",type=int,choices=range(6))
    parser.add_argument("--probe-build",default=BUILD,help="A packaged DLL hash for the four functional checks")
    args = parser.parse_args()
    if args.operation in ("probe","check-probe"):
        if args.operation == "probe":
            platform_name = {"Darwin":"Mac","Linux":"Linux","Windows":"Windows"}[platform.system()]
            dll = MOD/"bin"/platform_name/"Server"/"Deep-Diving-ArmoryServer.dll"
            if hashlib.sha256(dll.read_bytes()).hexdigest() != args.probe_build:
                raise ValueError("Expected frozen travel time study binary")
            server = TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
            owned = False
            try:
                if server.call("game_status").get("running"):
                    raise RuntimeError("An isolated, stopped dedicated server is required")
                with args.path.open("x",buffering=1) as out:
                    server.call("launch_game")
                    owned = True
                    server.wait_empty_lobby()
                    for near in ("ordinary","hunter"):
                        for policy in ("station","eta"):
                            print(json.dumps(probe(server,policy,near,args.probe_build),separators=(",",":")),file=out)
            finally:
                close(server,owned)
        review_probe(rows_at(args.path), args.probe_build)
        return
    if args.operation == "report" and args.chunk is not None:
        parser.error("Reporting needs all paired openings")
    assigned = SEEDS if args.chunk is None else SEEDS[4*args.chunk:4*args.chunk+4]
    if args.operation == "collect":
        collect(args.path,SEEDS,assigned,ARMS,TAG,BUILD,"registered")
    review(rows_at(args.path),assigned)


if __name__ == "__main__":
    main()
