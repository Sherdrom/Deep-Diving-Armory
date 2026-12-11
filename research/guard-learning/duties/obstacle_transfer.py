"""Paired comparisons of the frozen elite policies with equally equipped active patrols."""
import argparse
from collections import Counter
from functools import partial
import gzip
import hashlib
import json
from math import comb
from pathlib import Path
import random

from fit_squad import duo_seeds
from handoff import ROOMS, encounter, layouts, verify_encounter
from native import MOD, close
from route_native import TrialServer, episode, opening as hunter_fixture
from station_benchmark import SETTINGS, post_coverage


BUILD = "f9f49c338d52943f874910f5a83607ef29fc82eff97af51d8d341ae87f06034a"
STATION = range(11400, 11464)
HUNT = duo_seeds(11520, 64)
ARMS = ("station", "patrol")


def opening(seed):
    i = seed - STATION.start
    layout = list(ROOMS)[i % 2]
    near_elite, near_hunter = bool(i & 2), bool(i & 4)
    index = (36, 37, 38, 39, 81, 82, 83, 84)[i // 8]
    elite, hunter, goal = layouts(layout)[near_elite, near_hunter][index]
    return dict(layout=layout, elite=elite, hunter=hunter, goal=goal, en=near_elite, hn=near_hunter,
                ordinary=elite if i // 2 % 2 == 0 else hunter)


def configure(server, actors, *, mission, arm):
    if "DDACOMBAT registered" not in server.command("ddaai combat registered"):
        raise ValueError("Native combat was not selected")
    statuses = []
    for actor in actors:
        if mission == "hunt" and arm == "station":
            if "station=Hunter" not in server.command(f"ddaai duty {actor} hunter station"):
                raise ValueError("Could not assign the shipped hunter policy")
        if "DDABREACH on" not in server.command(f"ddaai breach {actor} on"):
            raise ValueError("Actor did not accept the same obstacle permissions")
        statuses.append(server.command(f"ddaai {actor}").split("|")[0] + " " + server.command(f"ddaai duty {actor}"))
    return statuses


def collect(server, mission, seed, arm):
    setup = partial(configure, mission=mission, arm=arm)
    if mission == "station":
        row = encounter(server, seed, opening(seed), arm, None, SETTINGS[arm], "registered", configure=setup)
    else:
        policy = "adaptive" if arm == "station" else "follow"
        row = episode(server, seed, policy, contract=True, configure=setup)
        row["arm"] = arm
    row.update(build=BUILD, mission=mission)
    return row


def validate(row, mission):
    seed, arm = row["seed"], row["arm"]
    if row["build"] != BUILD or row["mission"] != mission or arm not in ARMS:
        raise ValueError("Unexpected build or assignment")
    if len(row["actors"]) != 2 or any("executor=registered " not in s or " barrier=None " not in s for s in row["actors"]):
        raise ValueError("Actors must start with equal native combat and obstacle permissions")
    ids = row["ids"][:2] if mission == "station" else row["hunters"]
    if len(ids) != 2 or len(set(ids)) != 2 or any(f"id={actor} " not in status for actor, status in zip(ids, row["actors"])):
        raise ValueError("Role receipts do not match the deployed actors")
    if mission == "station":
        verify_encounter(row, opening(seed))
        ids = row["ids"]
        f = row["fixture"]
        initial = row["trace"][0][1]
        if [initial[str(i)]["hull"] for i in ids] != [f["elite"], f["hunter"], row["entrantRoom"], f["ordinary"]]:
            raise ValueError("Failed to reproduce initial station positions")
        roles = row["receipts"]
        if arm == "station":
            for seat, role in (("resident", "Outpost"), ("hunter", "Hunter"), ("ordinary", "Ordinary")):
                if f"station={role} " not in roles[seat]:
                    raise ValueError(f"Incorrect station assignment for {seat}")
        elif "DDADUTY off" not in roles["ordinary"] or any("station=" in s or "route=" in s for s in roles.values()):
            raise ValueError("Patrol control received a learned role")
        return row["end"] in ("wipe","withdraw")
    f = hunter_fixture(seed)
    if row["fixture"] != f or row["movement"][0] != [0, f["home"], f["home"], f["target"]]:
        raise ValueError("Failed to reproduce the hunt opening")
    for actor in row["actors"]:
        if "role=hunter " not in actor or ("station=Hunter " in actor) != (arm == "station"):
            raise ValueError("Incorrect hunter role")
        if ("route=" in actor) != (arm == "station"):
            raise ValueError("Incorrect hunter patrol policy")
    for snapshot, limit in ((row, 1800), (row["at90"], 5400)):
        final = snapshot["final"]
        victim = final[str(row["entrant"])]
        win = (victim["dead"] or victim["down"]) and victim["lastattacker"] in row["hunters"]
        terminal = win or victim["dead"] or all(final[str(h)]["dead"] for h in row["hunters"])
        ticks = snapshot["ticks"]
        if win != snapshot["win"] or not 0 <= ticks <= limit or (ticks < limit and not terminal):
            raise ValueError("Native state disagrees with encounter result")
    if row["ticks"] > row["at90"]["ticks"]:
        raise ValueError("Hunt snapshots out of order")
    return row["at90"]["win"]


def read(path):
    if not path.exists():
        return []
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt") as f:
        return [json.loads(line) for line in f]


def run(mission, path, seeds):
    binary = MOD/"bin/Mac/Server/Deep-Diving-ArmoryServer.dll"
    if hashlib.sha256(binary.read_bytes()).hexdigest() != BUILD:
        raise ValueError("The installed DLL is not the frozen build")
    previous = read(path)
    done = {(r["seed"], r["arm"]) for r in previous}
    if len(done) != len(previous) or any(r["seed"] not in seeds for r in previous):
        raise ValueError("Duplicate or foreign records in block")
    for row in previous:
        validate(row, mission)
    schedule = []
    for seed in seeds:
        arms = list(ARMS)
        random.Random(seed + 18279).shuffle(arms)
        schedule.extend((seed, a) for a in arms if (seed, a) not in done)
    if not schedule:
        return
    server = TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("The dedicated test server is already in use")
        server.call("launch_game")
        owned = True
        server.wait_empty_lobby()
        with path.open("a", buffering=1) as out:
            for index, (seed, arm) in enumerate(schedule):
                if index and index % 12 == 0:
                    server.recycle()
                row = collect(server, mission, seed, arm)
                # Use the JSON representation so snapshot actor keys are strings on replay and collection alike.
                line = json.dumps(row, separators=(",", ":"))
                validate(json.loads(line), mission)
                print(line, file=out)
                print(seed, arm, flush=True)
    finally:
        close(server, owned)


def report(mission, rows, seeds):
    outcomes = {(r["seed"], r["arm"]): validate(r, mission) for r in rows}
    if len(rows) != len(outcomes) or set(outcomes) != {(s, a) for s in seeds for a in ARMS}:
        raise ValueError("Incomplete pairs")
    wins = [{s for s in seeds if outcomes[s, arm]} for arm in ARMS]
    candidate, patrol = wins
    up, down = len(candidate - patrol), len(patrol - candidate)
    n = up + down
    p = min(1, 2 * sum(comb(n, k) for k in range(min(up, down) + 1)) / 2**n)
    delta = (up - down) / len(seeds)
    threshold = 0.05 / 3 if mission == "station" else 0.0125
    decision = (delta >= .10 and p < threshold) if len(seeds) == 64 else "partial cohort"
    print(mission, len(seeds), "pairs", *[len(w) for w in wins], "wins", up, down, "discordant",
          "p", p, "delta", f"{delta:+.2%}", "passed", decision)
    missed = set(seeds) - candidate - patrol
    print("both won", len(candidate & patrol), "both lost", len(missed),
          "observed ceiling for a per-opening choice vs patrol", f"{up / len(seeds):.2%}")
    for layout in ROOMS:
        selected = [r for r in rows if r["fixture"]["layout"] == layout]
        print(layout, {a: sum(outcomes[r["seed"], a] for r in selected if r["arm"] == a) for a in ARMS})
    if mission == "station":
        print("post coverage", {a: sum(post_coverage(r) for r in rows if r["arm"] == a) / len(seeds) for a in ARMS})
    else:
        print("wins at 30s", {arm: sum(r["win"] for r in rows if r["arm"] == arm) for arm in ARMS})
        common = [r for r in rows if r["seed"] in missed]
        print("both lost by initial hops", dict(sorted(Counter(
            r["fixture"]["hops"] for r in common if r["arm"] == "station").items())))
        print("both lost, never sampled in the same room",
              {arm: sum(not any(pos[-1] and pos[-1] in pos[1:-1] for pos in r["movement"])
                        for r in common if r["arm"] == arm) for arm in ARMS})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("collect", "report"))
    parser.add_argument("mission", choices=("station", "hunt"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--block", type=int, choices=range(4))
    args = parser.parse_args()
    seeds = STATION if args.mission == "station" else HUNT
    if args.block is not None:
        seeds = seeds[16 * args.block:16 * (args.block + 1)]
    if args.mode == "collect":
        run(args.mission, args.path, seeds)
    else:
        report(args.mission, read(args.path), seeds)
