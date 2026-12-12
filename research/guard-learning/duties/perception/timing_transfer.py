"""Run the frozen mixed team at two new visual reaction profiles on the same native openings."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import re

from patrol.handoff import rows_at
from station.inspect_reports import SEEDS, TAG as BASE_TAG
from harness.native import MOD, close, start
from perception.optics_native import autonomous, verify_autonomous
from station.registered_benchmark import paired, winners
from patrol.route_native import TrialServer
from station.station_benchmark import SETTINGS, collect
from station.station_rounds import summary, verify
from station.station_native import MAP

TAG = "visual-timing-transfer-v1"
# Hash, N9 notice and first-use thresholds (simulation seconds).
PROFILES = {
    "station": ("ecd67fb88a4abfa499dacf49c6a809fc410aaeacf719649e655bc1270734a75e", .23, .61),
    "fast": ("b2a7feb097bbd6bdefbdaa61e33152f023b2a181fc2044d32620b77304d48939", .18, .46),
    "slow": ("2679a1a31f74664e941fb6eb741b2db2146ea312515e280d60da44184b44c1f5", .35, .91),
}
LOWER = {
    3: ("deep_pirate", "deep_pirate_soldier", {"station": (.32,.85), "fast": (.27,.70), "slow": (.44,1.15)}),
    6: ("deep_separatists_moderate", "deep_separatist_soldier_moderate",
        {"station": (.23,.72), "fast": (.18,.57), "slow": (.35,1.02)}),
}


def verify_profile(rows, profile):
    verify(rows, SEEDS, {profile: SETTINGS["station"]}, BASE_TAG if profile == "station" else TAG)
    for row in rows:
        if (row["build"] != PROFILES[profile][0] or "DDACOMBAT registered" not in row["combatReceipt"]
                or "inspectReports=0 " not in row["receipts"]["resident"]
                or "route=6 " not in row["receipts"]["hunter"]):
            raise ValueError("Wrong native timing build, combat executor, commander, or hunter")


def lower_exposure(server, tier):
    faction, prefab, _ = LOWER[tier]
    start(server,MAP,9910+tier)
    try:
        server.sim_time = server.call("pause_game",paused=True)["roundTime"]
        server.step_wall = 0
        server.command(f"spawnnpc {faction} {prefab} inside 0 false")
        for _ in range(30):
            server.step(3)
            actor = re.search(rf"id=(\d+) N{tier} ", server.command("ddaai"))
            if actor:
                break
        else:
            raise ValueError(f"No N{tier} guard")
        actor = int(actor[1])
        server.place(actor,157,0)
        server.step(18)
        point = server.position(actor)
        point["x"] += 40
        target = server.call("spawn_character",species="human",team="Team1",**point)["id"]
        server.call("control_character",action="aim",characterId=target,targetEntityId=actor,duration_ms=4000)
        trace = []
        for tick in range(2,121,2):
            # Keep the test subject exposed while both actors settle onto the floor.
            # The guard still has to acquire it through its own visual check.
            point = server.position(actor)
            point["x"] += 30
            server.call("set_character_state",characterId=target,teleport=point)
            server.step(2)
            state = server.command(f"ddaai {actor}").split(" | ")[0]
            trace.append(dict(t=tick,state=state))
        return dict(tier=tier,actor=actor,target=target,trace=trace)
    finally:
        server.call("end_round")


def check_lower(row, profile):
    samples = row["trace"]
    if [s["t"] for s in samples] != list(range(2,121,2)):
        raise ValueError("Incomplete lower-tier contact trace")
    seen = [s for s in samples if f" visible={row['target']} " in s["state"]]
    if not seen or " Notice " not in seen[0]["state"]:
        raise ValueError("Missing first visual notice")
    notice, permission = LOWER[row["tier"]][2][profile]
    first = seen[0]["t"]
    for action, seconds in (("Aim",notice), ("Engage",permission)):
        tick = next((s["t"] for s in seen if f" {action} " in s["state"]),None)
        if tick is None or abs(tick-first-60*seconds) > 2:
            raise ValueError(f"N{row['tier']} {action} at {tick}, first seen at {first}")
        print(profile,row["tier"],action,tick-first,"frames after sight")
    if any(f" visible={row['target']} " not in s["state"] for s in samples if first <= s["t"] <= tick):
        raise ValueError("The subject was not continuously exposed")
    if any(" projectiles=0 " not in s["state"] for s in samples if s["t"] < tick):
        raise ValueError("Premature projectile")


def exposure(path, profile, lower=False):
    build, notice, permission = PROFILES[profile]
    target = {"Darwin": "Mac", "Linux": "Linux", "Windows": "Windows"}[platform.system()]
    if hashlib.sha256((MOD/"bin"/target/"Server"/"Deep-Diving-ArmoryServer.dll").read_bytes()).hexdigest() != build:
        raise ValueError("Exposure does not use the assigned build")
    server = TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("An isolated, stopped dedicated server is required")
        with path.open("x") as out:
            server.call("launch_game")
            owned = True
            server.wait_empty_lobby()
            if lower:
                for tier in LOWER:
                    row = dict(build=build,profile=profile,**lower_exposure(server,tier))
                    print(json.dumps(row,separators=(",",":")),file=out,flush=True)
                    check_lower(row,profile)
            else:
                row = autonomous(server,build)
                print(json.dumps(row, separators=(",",":")),file=out)
                verify_autonomous(row, notice, permission)
    finally:
        close(server, owned)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("collect","exposure","tiers","report","check-traces"))
    parser.add_argument("records", type=Path)
    parser.add_argument("--profile", choices=tuple(PROFILES))
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    if args.operation == "check-traces":
        rows = rows_at(args.records)
        if sorted((r["profile"],r["tier"]) for r in rows) != sorted((p,t) for p in PROFILES for t in (*LOWER,9)):
            raise ValueError("Expected all nine native profile and difficulty combinations")
        for row in rows:
            profile = row["profile"]
            build, notice, permission = PROFILES[profile]
            if row["build"] != build:
                raise ValueError("Incorrect exposure build")
            if row["tier"] in LOWER:
                check_lower(row,profile)
            else:
                print(profile,"N9")
                verify_autonomous(row, notice, permission)
    elif args.operation == "report":
        if not args.baseline:
            parser.error("Specify the complete paired inspection study as the baseline")
        rows = rows_at(args.records)
        if any(r["arm"] not in ("fast","slow") for r in rows):
            raise ValueError("Unexpected timing arm")
        rows += [r for r in rows_at(args.baseline) if r["arm"] == "station"]
        for profile in PROFILES:
            verify_profile([r for r in rows if r["arm"] == profile],profile)
        summary(rows)
        wins = winners(rows)
        for profile in ("fast","slow"):
            paired(wins,profile,"station",len(SEEDS))
    elif args.operation in ("exposure","tiers") and args.profile:
        exposure(args.records, args.profile, lower=args.operation == "tiers")
    elif args.operation == "collect" and args.profile in ("fast","slow"):
        p = args.profile
        collect(args.records,SEEDS,SEEDS,{p:SETTINGS["station"]},TAG,PROFILES[p][0],"registered")
        verify_profile(rows_at(args.records),p)
    else:
        parser.error("Specify a supported timing profile")


if __name__ == "__main__":
    main()
