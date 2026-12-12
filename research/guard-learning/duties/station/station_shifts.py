"""Fit a covered patrol decision in paired native rounds, then score its frozen policy."""
import argparse
from collections import Counter
from functools import partial
import hashlib
import json
from math import comb
from pathlib import Path
import random

from patrol.handoff import ROOMS, encounter, layouts, reply_fields, verify_encounter
from harness.native import MOD, close
from perception.obstacle_transfer import configure, read
from patrol.route_native import TrialServer
from station.station_benchmark import SETTINGS, fit_opening_gate, post_coverage

BUILD = "68c3eab328dc5ce95378e30f1fd31ec54f042b584336450ddf7b9910a70c9cc7"
TRAIN = range(12640, 12672)
TEST = range(12800, 12864)
TRAIN_LAYOUTS = (22, 54, 88, 97)
TEST_LAYOUTS = (15, 26, 44, 58, 67, 89, 92, 99)


def opening(seed):
    if seed in TRAIN:
        index, offsets = seed - TRAIN.start, TRAIN_LAYOUTS
    elif seed in TEST:
        index, offsets = seed - TEST.start, TEST_LAYOUTS
    else:
        raise ValueError("Seed outside the experiment")
    layout = list(ROOMS)[index % 2]
    near_resident, near_hunter = bool(index & 2), bool(index & 4)
    elite, hunter, goal = layouts(layout)[near_resident, near_hunter][offsets[index // 8]]
    return dict(layout=layout, elite=elite, hunter=hunter, goal=goal, en=near_resident,
                hn=near_hunter, ordinary=elite if index // 2 % 2 == 0 else hunter)


def arms(seed):
    return ("station", "shift") if seed in TRAIN else ("gate", "station", "patrol", "shift")


def won(row):
    return row["end"] in ("wipe", "withdraw")


def validate(row, mask):
    seed, arm = row["seed"], row["arm"]
    if row["build"] != BUILD or arm not in arms(seed) or row["combatReceipt"] != "DDACOMBAT registered":
        raise ValueError("Unexpected build, arm or combat executor")
    f = opening(seed)
    verify_encounter(row, f)
    ids = row["ids"]
    initial = row["trace"][0][1]
    if len(set(ids)) != 4 or [initial[str(i)]["hull"] for i in ids] != [f["elite"], f["hunter"], row["entrantRoom"], f["ordinary"]]:
        raise ValueError("Incorrect starting formation")
    if len(row["actors"]) != 2 or any(f"id={i} " not in ack or "executor=registered " not in ack or
                                       " barrier=None " not in ack for i, ack in zip(ids, row["actors"])):
        raise ValueError("Missing native combat or obstacle permissions")
    roles = row["receipts"]
    if arm == "patrol":
        if "DDADUTY off" not in roles["ordinary"] or any("station=" in s or "route=" in s for s in roles.values()):
            raise ValueError("Patrol received a learned duty")
        return
    for key, role in (("resident", "Outpost"), ("hunter", "Hunter"), ("ordinary", "Ordinary")):
        if f"station={role} " not in roles[key]:
            raise ValueError("Missing station role")
    field = reply_fields(roles["resident"], "postContext shift")
    ctx = field["postContext"]
    if ctx not in range(4) or field["shift"] != (int(mask[ctx]) if arm == "gate" else int(arm == "shift")):
        raise ValueError("Native decision differs from frozen assignment")


def collect(path, seeds, mask):
    if hashlib.sha256((MOD / "bin/Mac/Server/Deep-Diving-ArmoryServer.dll").read_bytes()).hexdigest() != BUILD:
        raise ValueError("Install the frozen experimental server in an isolated copy first")
    done = set()
    for row in read(path):
        pair = row["seed"], row["arm"]
        if pair in done or pair[0] not in seeds:
            raise ValueError("Duplicate or foreign record")
        validate(row, mask)
        done.add(pair)
    pending = []
    for seed in seeds:
        order = list(arms(seed))
        random.Random(47817 + seed).shuffle(order)
        pending.extend((seed, arm) for arm in order if (seed, arm) not in done)
    if not pending:
        return
    server = TrialServer(MOD.parent / "BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("Dedicated server already in use")
        server.call("launch_game")
        owned = True
        server.wait_empty_lobby()
        with path.open("a", buffering=1) as out:
            for n, (seed, arm) in enumerate(pending):
                if n and n % 12 == 0:
                    server.recycle()
                settings = SETTINGS["patrol" if arm == "patrol" else "station"].copy()
                if arm in ("shift", "gate"):
                    settings["resident"] = "outpost " + ("shift" if arm == "shift" else "shiftgate" + mask)
                setup = partial(configure, mission="station", arm="patrol" if arm == "patrol" else "station")
                row = encounter(server, seed, opening(seed), arm, None, settings, "registered", configure=setup)
                row["build"] = BUILD
                line = json.dumps(row, separators=(",", ":"))
                validate(json.loads(line), mask)
                print(line, file=out)
                print(seed, arm, flush=True)
    finally:
        close(server, owned)


def checked(rows, seeds, mask):
    pairs = {}
    for r in rows:
        validate(r, mask)
        pairs[r["seed"], r["arm"]] = r
    if len(pairs) != len(rows) or set(pairs) != {(s, a) for s in seeds for a in arms(s)}:
        raise ValueError("Incomplete or duplicate cohort")
    return pairs


def merit(row):
    victory = int(won(row))
    return victory * (1 + .15 * (1 - row["trace"][-1][0] / 1800)) + .10 * post_coverage(row)


def gate_bits(weights):
    if len(weights) != 3 or any(type(w) != int or not -2 <= w <= 2 for w in weights):
        raise ValueError("Expected three fitted integer weights")
    bias, width, ally = weights
    return "".join(str(int(bias + width * (c & 1) + ally * (c >> 1) > 0)) for c in range(4))


def fit(rows):
    pairs = checked(rows, TRAIN, None)
    samples = []
    for seed in TRAIN:
        regular, shift = (pairs[seed, a] for a in arms(seed))
        ctx, other = (reply_fields(r["receipts"]["resident"], "postContext")["postContext"] for r in (regular, shift))
        if ctx == other:
            samples.append(dict(x=(ctx & 1, ctx >> 1), regular=merit(regular), shift=merit(shift)))
    if not samples:
        raise ValueError("No matched visible opening contexts")
    w = fit_opening_gate(samples, "shift", "regular")
    return dict(weights=w, mask=gate_bits(w), matched=len(samples), contexts=dict(Counter(str(s["x"]) for s in samples)))


def report(rows, seeds, mask):
    pairs = checked(rows, seeds, mask)
    for arm in arms(seeds.start):
        group = [pairs[s, arm] for s in seeds]
        second = sum(reply_fields(r["final"][0], "secondRooms")["secondRooms"] for r in group) if arm != "patrol" else 0
        enabled = sum(reply_fields(r["receipts"]["resident"], "shift")["shift"] for r in group) if arm != "patrol" else 0
        distinct = [r for r in group if r["entrantRoom"] not in (r["fixture"]["elite"], r["fixture"]["hunter"])]
        credited = sum(r["end"] == "wipe" and r["trace"][-1][1][str(r["ids"][2])]["lastattacker"]
                       in (r["ids"][0], r["ids"][1], r["ids"][3]) for r in group)
        print(arm, dict(outcomes=dict(Counter(r["end"] for r in group)), coverage=sum(map(post_coverage,group))/len(group),
                        creditedWipes=credited, separateStarts=len(distinct), separateWins=sum(map(won,distinct)),
                        enabled=enabled, secondRoomOrders=second))
    if seeds == TEST:
        for candidate, control in (("gate", "station"), ("gate", "patrol"), ("shift", "station"), ("shift", "patrol")):
            delta = [int(won(pairs[s,candidate])) - int(won(pairs[s,control])) for s in seeds]
            up, down = delta.count(1), delta.count(-1)
            p = min(1, 2 * sum(comb(up+down,i) for i in range(min(up,down)+1)) / 2**(up+down))
            print(candidate, "vs", control, dict(up=up, down=down, difference=sum(delta)/len(seeds), p=p))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("collect", "fit", "report"))
    parser.add_argument("cohort", choices=("train", "test"))
    parser.add_argument("data", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--block", type=int, choices=range(4))
    args = parser.parse_args()
    seeds = TRAIN if args.cohort == "train" else TEST
    if args.action == "fit":
        if seeds != TRAIN or not args.model:
            parser.error("Fit requires the training cohort and an output model")
        model = fit(read(args.data))
        with args.model.open("x") as out:
            print(json.dumps(model), file=out)
        print(model)
    else:
        mask = None
        if seeds == TEST:
            if not args.model:
                parser.error("The test cohort requires a frozen model")
            model = json.loads(args.model.read_text())
            mask = gate_bits(model["weights"])
            if mask != model["mask"]:
                parser.error("Frozen assignment differs from its weights")
        if args.action == "collect":
            if args.block is not None:
                width = len(seeds) // 4
                seeds = seeds[args.block*width:(args.block+1)*width]
            collect(args.data, seeds, mask)
        else:
            report(read(args.data), seeds, mask)
