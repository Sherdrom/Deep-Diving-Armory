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

from patrol.fit_squad import duo_seeds
from patrol.handoff import ROOMS, encounter, encounter_fixture, layouts, verify_encounter
from harness.native import MOD, close
from patrol.route_native import TrialServer, episode, opening as hunter_fixture
from station.station_benchmark import SETTINGS, post_coverage


BUILD = "f9f49c338d52943f874910f5a83607ef29fc82eff97af51d8d341ae87f06034a"
STATION = range(11400, 11464)
TEAM_STATION = range(13328, 13344)
TEAM_BUILD = "261d5f318b4e1162a8ab65b0bc16d0adaef3071b0a1768d54717fbbf5f475cc4"
HUNT = duo_seeds(11520, 64)
ARMS = ("station", "patrol")


def opening(seed, *, team=False):
    i = seed - (TEAM_STATION.start if team else STATION.start)
    layout = list(ROOMS)[i % 2]
    near_elite, near_hunter = bool(i & 2), bool(i & 4)
    offsets = (69, 90) if team else (36, 37, 38, 39, 81, 82, 83, 84)
    index = offsets[i // 8]
    elite, hunter, goal = layouts(layout)[near_elite, near_hunter][index]
    f = dict(layout=layout, elite=elite, hunter=hunter, goal=goal, en=near_elite, hn=near_hunter,
             ordinary=elite if i // 2 % 2 == 0 else hunter)
    if team:
        room, exit_room, kit = encounter_fixture(seed, f)
        other = next(h for h in (goal, hunter, elite) if h not in (room, exit_room))
        f["secondEntrant"] = dict(room=other, kit=(kit + 1) % 5)
    return f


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
    if mission in ("station", "team-station"):
        row = encounter(server, seed, opening(seed, team=mission == "team-station"), arm, None,
                        SETTINGS[arm], "registered", configure=setup)
    else:
        policy = "adaptive" if arm == "station" else "follow"
        row = episode(server, seed, policy, contract=True, configure=setup)
        row["arm"] = arm
    row.update(build=TEAM_BUILD if mission == "team-station" else BUILD, mission=mission)
    return row


def validate(row, mission):
    seed, arm = row["seed"], row["arm"]
    expected_build = TEAM_BUILD if mission == "team-station" else BUILD
    if row["build"] != expected_build or row["mission"] != mission or arm not in ARMS:
        raise ValueError("Unexpected build or assignment")
    if len(row["actors"]) != 2 or any("executor=registered " not in s or " barrier=None " not in s for s in row["actors"]):
        raise ValueError("Actors must start with equal native combat and obstacle permissions")
    ids = row["hunters"] if mission == "hunt" else row["ids"][:2]
    if len(ids) != 2 or len(set(ids)) != 2 or any(f"id={actor} " not in status for actor, status in zip(ids, row["actors"])):
        raise ValueError("Role receipts do not match the deployed actors")
    if mission in ("station", "team-station"):
        verify_encounter(row, opening(seed, team=mission == "team-station"))
        ids = row["ids"]
        f = row["fixture"]
        initial = row["trace"][0][1]
        expected = [f["elite"], f["hunter"], row["entrantRoom"], f["ordinary"]]
        if mission == "team-station":
            expected.append(f["secondEntrant"]["room"])
        if [initial[str(i)]["hull"] for i in ids] != expected:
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
    if hashlib.sha256(binary.read_bytes()).hexdigest() != (TEAM_BUILD if mission == "team-station" else BUILD):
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
    threshold = 0.0125 if mission == "hunt" else 0.05 / 3
    decision = (delta >= .10 and p < threshold) if len(seeds) == 64 else "partial cohort"
    print(mission, len(seeds), "pairs", *[len(w) for w in wins], "wins", up, down, "discordant",
          "p", p, "delta", f"{delta:+.2%}", "passed", decision)
    missed = set(seeds) - candidate - patrol
    print("both won", len(candidate & patrol), "both lost", len(missed),
          "observed ceiling for a per-opening choice vs patrol", f"{up / len(seeds):.2%}")
    for layout in ROOMS:
        selected = [r for r in rows if r["fixture"]["layout"] == layout]
        print(layout, {a: sum(outcomes[r["seed"], a] for r in selected if r["arm"] == a) for a in ARMS})
    if mission in ("station", "team-station"):
        print("post coverage", {a: sum(post_coverage(r) for r in rows if r["arm"] == a) / len(seeds) for a in ARMS})
        if mission == "team-station":
            for a in ARMS:
                group = [r for r in rows if r["arm"] == a]
                partials = credited = 0
                mobile_at_timeout = Counter()
                removed_at_timeout = 0
                for r in group:
                    defenders = {r["ids"][i] for i in (0,1,3)}
                    snapshots = [[state[str(i)] for i in r["entrants"]] for _, state in r["trace"]]
                    partials += any(sum(actor["down"] or actor["dead"] for actor in pair) == 1 for pair in snapshots)
                    if r["end"] == "draw":
                        mobile = sum(not (a["down"] or a["dead"] or a["removed"]) for a in snapshots[-1])
                        mobile_at_timeout[mobile] += 1
                        removed_at_timeout += any(a["removed"] for a in snapshots[-1])
                    last = r["trace"][-1][1]
                    credited += r["end"] == "wipe" and all(last[str(i)]["lastattacker"] in defenders for i in r["entrants"])
                print(a, "team outcomes", dict(Counter(r["end"] for r in group)), "observed one down", partials,
                      "mobile at timeout", dict(sorted(mobile_at_timeout.items())), "any removed at timeout",
                      removed_at_timeout, "both attributed to defenders", credited)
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
    parser.add_argument("mission", choices=("station", "team-station", "hunt"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--block", type=int, choices=range(4))
    args = parser.parse_args()
    seeds = {"station": STATION, "team-station": TEAM_STATION, "hunt": HUNT}[args.mission]
    if args.block is not None:
        width = len(seeds) // 4
        seeds = seeds[width * args.block:width * (args.block + 1)]
    if args.mode == "collect":
        run(args.mission, args.path, seeds)
    else:
        report(args.mission, read(args.path), seeds)
