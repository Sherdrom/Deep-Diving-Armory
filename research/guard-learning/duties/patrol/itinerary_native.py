"""Measure real room travel and local/radio patrol reports on the shipping dedicated build."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from xml.etree import ElementTree

from harness.maps import rooms
from harness.native import MOD, close, native_states, start
from patrol.route_native import HUNTER, TrialServer, roster
from station.station_native import disconnect_receiver

SHIPPING = "261d5f318b4e1162a8ab65b0bc16d0adaef3071b0a1768d54717fbbf5f475cc4"
STARTS = {"deep_close_combat_4": (157, 486), "deep_meet_on_the_battleground": (126, 71)}
TICKS = (0, 1, 2, 3, 6, 12, *range(30, 1441, 30))


def cases():
    for i, (name, (home, other)) in enumerate(STARTS.items()):
        for separate in (False, True):
            for offset in (0, 1):
                yield name, (home, other if separate else home), bool(offset ^ i ^ separate), 17680 + 2*i + separate


def fields(line):
    return dict(re.findall(r"(\w+)=([\w.-]+)", line))


def read(server, ids):
    states = native_states(server, ids)
    snapshot = []
    for actor, peer in zip(ids, reversed(ids)):
        status = server.command(f"ddaai {actor}").split("|")[0]
        guard = fields(status)
        action = re.search(rf"id={actor} N9 (\w+) visible=", status)
        duty = fields(server.command(f"ddaai duty {actor}"))
        optics = fields(server.command(f"ddaai optics {actor} {peer}"))
        state = states[actor]
        assert action and duty["role"] == "hunter" and not any(state[k] for k in ("down","dead","removed","lastattacker"))
        assert guard["visible"] == guard["projectiles"] == "0"
        snapshot.append(dict(room=state["hull"], action=action[1], cue=guard["cue"], channel=guard["radio"],
                             sight=optics["sight"] == "True", dest=int(duty["dest"]), route=int(duty["route"]),
                             received=int(duty["received"]), sent=int(duty["sent"])))
    return snapshot


def play(server, name, origins, offband, seed):
    start(server, name, seed)
    try:
        server.sim_time = server.call("pause_game", paused=True)["roundTime"]
        server.step_wall = 0
        ids = []
        for room, dx in zip(origins, (-45,45)):
            assert "DDAFIXTURE queued" in server.command(f"ddaai fixture hunter 0 {room} {dx}")
            for _ in range(25):
                server.step(2)
                new = set(roster(server, HUNTER, 0)) - set(ids)
                if len(new) == 1 and native_states(server, new)[next(iter(new))]["hull"] == room:
                    ids.append(new.pop())
                    break
            else:
                raise RuntimeError("Hunter did not reach its expected initial hull")
        if offband:
            disconnect_receiver(server, ids[1])
        for actor in ids:
            ack = server.command(f"ddaai duty {actor} hunter adaptive")
            assert "role=hunter " in ack and " route=" in ack
        trace = []
        previous = 0
        for tick in TICKS:
            if tick > previous:
                server.step(tick-previous)
            trace.append([tick, read(server, ids)])
            previous = tick
        return dict(build=SHIPPING, layout=name, origins=origins, offband=offband, seed=seed, ids=ids, trace=trace)
    finally:
        server.call("end_round")


def collect(path):
    binary = MOD / "bin/Mac/Server/Deep-Diving-ArmoryServer.dll"
    assert sha256(binary.read_bytes()).hexdigest() == SHIPPING
    server = TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("Expected an unoccupied dedicated server")
        server.call("launch_game")
        owned = True
        server.wait_empty_lobby()
        with path.open("x", buffering=1) as out:
            for name, origins, offband, seed in cases():
                row = play(server, name, origins, offband, seed)
                print(json.dumps(row, separators=(",",":")), file=out)
                print(name, origins, offband, flush=True)
    finally:
        close(server, owned)


def adjacent(name):
    graph = rooms(name)
    with gzip.open(MOD/"sub"/(name+".sub")) as sub:
        ids = [int(h.get("ID")) for h in ElementTree.parse(sub).getroot().findall("Hull")]
    return {(ids[i],ids[j]) for i in range(len(graph)) for j in graph[i]}


def travel(row, links):
    counts = Counter()
    last_tick = row["trace"][-1][0]
    for actor in (0, 1):
        goal, since = 0, 0
        for tick, pair in row["trace"]:
            v = pair[actor]
            selected = v["dest"] if v["action"] == "Patrol" else 0
            if goal and (v["room"] == goal or selected != goal or tick == last_tick):
                reached = v["room"] == goal
                if reached or tick < last_tick or tick-since >= 120:
                    counts["observed"] += 1
                    counts["reached"] += reached
                    counts["within2s"] += reached and tick-since <= 120
                else:
                    counts["censored"] += 1
                goal = 0
            if tick != last_tick and not goal and (v["room"],selected) in links:
                goal, since = selected, tick
    return counts


def report(rows):
    assert [(r["layout"],tuple(r["origins"]),r["offband"],r["seed"]) for r in rows] == list(cases())
    total = Counter()
    for r in rows:
        trace = r["trace"]
        assert r["build"] == SHIPPING and len(set(r["ids"])) == 2 and [t for t,_ in trace] == list(TICKS)
        first, last = trace[0][1], trace[-1][1]
        assert [v["room"] for v in first] == list(r["origins"]) and all(v["received"] == v["sent"] == 0 for v in first)
        # A newly assigned route can receive its first call before Observe builds its map.
        # Track that first-frame gap separately and require every later delivery to balance.
        first_pair = trace[1][1]
        startup_gap = tuple(sender["sent"] - receiver["received"]
                            for sender, receiver in (first_pair, first_pair[::-1]))
        assert all(0 <= gap <= 1 for gap in startup_gap)
        for tick, (a,b) in trace:
            assert a["channel"] != "off" and b["channel"] != "off" and (a["channel"] != b["channel"]) == r["offband"]
            assert (a["sent"] - b["received"], b["sent"] - a["received"]) == (startup_gap if tick else (0, 0))
        # Count receipts before the two spawning conditions first change. This separates native
        # same-room delivery without a matching channel from remote delivery with that channel.
        same = first[0]["room"] == first[1]["room"]
        prefix = []
        for _, pair in trace:
            if (pair[0]["room"] == pair[1]["room"]) != same:
                break
            prefix.append(pair)
        receipts = sum(v["received"] for v in prefix[-1])
        if r["offband"] and not same:
            # Only single-frame intervals can unambiguously exclude meeting and separating between samples.
            assert all(v["received"] == 0 for tick,pair in trace if tick <= 3 and pair[0]["room"] != pair[1]["room"] for v in pair)
        elif same:
            assert any(v["sight"] for pair in prefix for v in pair) and receipts > 0
        else:
            assert receipts > 0
        movement = travel(r, adjacent(r["layout"]))
        total.update(movement)
        print(r["layout"], "same" if same else "apart", "different channels" if r["offband"] else "same channel",
              "initial receipts", receipts, "whole round", sum(v["received"] for v in last),
              "first-frame unrecorded", sum(startup_gap), dict(movement))
    print("Sampled adjacent goals", dict(total))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect","report"))
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.action == "collect":
        collect(args.path)
    opener = gzip.open if args.path.suffix == ".gz" else open
    with opener(args.path, "rt") as data:
        report([json.loads(line) for line in data])
