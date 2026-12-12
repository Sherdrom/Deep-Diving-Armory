"""Measure real room travel and local/radio patrol reports on the shipping dedicated build."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
import gzip
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
from time import monotonic
from xml.etree import ElementTree

from harness.maps import rooms
from harness.native import MOD, close, native_states, parse_states, start
from patrol.route_native import HUNTER, TrialServer, roster
from station.station_native import disconnect_receiver

SHIPPING = "261d5f318b4e1162a8ab65b0bc16d0adaef3071b0a1768d54717fbbf5f475cc4"
STARTS = {"deep_close_combat_4": (157, 486), "deep_meet_on_the_battleground": (126, 71)}
VALIDATION = {"deep_close_combat_4": (114, 158), "deep_meet_on_the_battleground": (97, 119)}
TICKS = (0, 1, 2, 3, 6, 12, *range(30, 1441, 30))


def cases(validation=False):
    origins, base = (VALIDATION, 18160) if validation else (STARTS, 17680)
    for i, (name, (home, other)) in enumerate(origins.items()):
        for separate in (False, True):
            for offset in (0, 1):
                yield name, (home, other if separate else home), bool(offset ^ i ^ separate), base + 2*i + separate


def fields(line):
    return dict(re.findall(r"(\w+)=([\w.-]+)", line))


def query(port, command):
    # Use the same loopback plugin as TrialServer. Only the seven read-only queries
    # below can overlap. Step, setup and teardown stay on the serial MCP host.
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("POST", "/tools/run_console_command", json.dumps({"command": command}),
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        data = json.loads(response.read())
        if response.status != 200:
            raise RuntimeError(f"Patrol snapshot failed ({response.status}): {data}")
        return "\n".join(e["text"] for e in data["entries"] if e["text"] != command)
    finally:
        conn.close()


def isolated_port():
    match = re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})/?", os.getenv("BAROTRAUMA_MCP_SERVER_URL", ""))
    if not match or not 0 < int(match[1]) <= 65535 or os.getenv("BAROTRAUMA_MCP_SERVER_PORT") != match[1]:
        raise ValueError("Parallel reads require matching loopback BAROTRAUMA_MCP_SERVER_URL and BAROTRAUMA_MCP_SERVER_PORT")
    return int(match[1])


def read(server, ids, pool=None, port=None):
    batches = []
    for actor, peer in zip(ids, reversed(ids)):
        batches.append([f"ddaai {actor}", f"ddaai duty {actor}", f"ddaai optics {actor} {peer}"])
    batches[0].insert(0, "ddaai raidstate " + " ".join(map(str, ids)))
    # Keep the two sight rays in serial order. Native window checks can read
    # Submarine.LastPickedPosition, which is shared even while the world is paused.
    responses = []
    for batch in batches:
        if pool:
            jobs = [pool.submit(query, port, cmd) for cmd in batch]
            wait(jobs)  # drain all requests before the next ray or end_round, even on error
            responses.extend(job.result() for job in jobs)
        else:
            responses.extend(map(server.command, batch))
    replies = iter(responses)
    states = parse_states(next(replies), ids)
    snapshot = []
    for actor in ids:
        status = next(replies).split("|")[0]
        guard = fields(status)
        action = re.search(rf"id={actor} N9 (\w+) visible=", status)
        duty = fields(next(replies))
        optics = fields(next(replies))
        state = states[actor]
        assert action and duty["role"] == "hunter" and not any(state[k] for k in ("down","dead","removed","lastattacker"))
        assert guard["visible"] == guard["projectiles"] == "0"
        snapshot.append(dict(room=state["hull"], action=action[1], cue=guard["cue"], channel=guard["radio"],
                             sight=optics["sight"] == "True", dest=int(duty["dest"]), route=int(duty["route"]),
                             received=int(duty["received"]), sent=int(duty["sent"])))
    return snapshot


def snapshot(server, ids, pool, port, verify, index):
    # Alternate order so the second measurement does not always use the same reader.
    def timed_read(executor):
        before = monotonic()
        sample = read(server, ids, executor, port)
        return sample, monotonic() - before

    if verify and index % 2 == 0:
        reference, serial = timed_read(None)
    sample, elapsed = timed_read(pool)
    if not verify:
        return sample, elapsed, 0
    if index % 2:
        reference, serial = timed_read(None)
    if sample != reference:
        raise RuntimeError(f"Snapshot mismatch at sample {index}: {sample} != {reference}")
    return sample, elapsed, serial


def play(server, name, origins, offband, seed, *, pool=None, port=None, verify=False, probe=False):
    begin = monotonic()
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
        ready = monotonic()
        setup_steps = server.step_wall
        trace = []
        reads = serial = 0
        previous = 0
        for index, tick in enumerate((0, 1, 2) if probe else TICKS):
            if probe and tick == 2:
                # Recreate only the first sender. The receiver has now observed its hull.
                ack = server.command(f"ddaai duty {ids[0]} hunter adaptive")
                assert "role=hunter " in ack and " route=" in ack
            if tick > previous:
                server.step(tick-previous)
            sample, elapsed, check = snapshot(server, ids, pool, port, verify, index)
            reads += elapsed
            serial += check
            trace.append([tick, sample])
            previous = tick
    finally:
        server.call("end_round")
    timing = dict(wall=monotonic()-begin, setup=ready-begin, step=server.step_wall-setup_steps,
                  read=reads, serialCheck=serial, verified=len(trace) if verify else 0, parallel=pool is not None)
    return dict(build=SHIPPING, layout=name, origins=origins, offband=offband, seed=seed, ids=ids,
                trace=trace, timing=timing, probe=probe)


def collect(path, reader="serial", validation=False, probe=False):
    if path.exists():
        raise FileExistsError(path)
    port = isolated_port() if reader != "serial" else None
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
        with path.open("x", buffering=1) as out, ThreadPoolExecutor(max_workers=4) as pool:
            for name, origins, offband, seed in cases(validation):
                if probe and (offband or origins[0] == origins[1]):
                    continue
                row = play(server, name, origins, offband, seed, pool=pool if port else None, port=port,
                           verify=reader == "verify", probe=probe)
                print(json.dumps(row, separators=(",",":")), file=out)
                print(name, origins, offband, row["timing"], flush=True)
    finally:
        close(server, owned)


def adjacent(name):
    graph = rooms(name)
    with gzip.open(MOD/"sub"/(name+".sub")) as sub:
        ids = [int(h.get("ID")) for h in ElementTree.parse(sub).getroot().findall("Hull")]
    return {(ids[i],ids[j]) for i in range(len(graph)) for j in graph[i]}


def segments(row, links):
    last_tick = row["trace"][-1][0]
    for actor in (0, 1):
        goal, since = 0, 0
        for tick, pair in row["trace"]:
            v = pair[actor]
            selected = v["dest"] if v["action"] == "Patrol" else 0
            if goal and (v["room"] == goal or selected != goal or tick == last_tick):
                reached = v["room"] == goal
                censored = not reached and tick == last_tick and tick-since < 120
                yield tick-since, reached, censored
                goal = 0
            if tick != last_tick and not goal and (v["room"],selected) in links:
                goal, since = selected, tick


def travel(row, links):
    counts = Counter()
    for ticks, reached, censored in segments(row, links):
        if censored:
            counts["censored"] += 1
        else:
            counts["observed"] += 1
            counts["reached"] += reached
            counts["within2s"] += reached and ticks <= 120
    return counts


def report(rows, validation=False, probe=False):
    planned = [case for case in cases(validation) if not probe or (not case[2] and case[1][0] != case[1][1])]
    assert [(r["layout"],tuple(r["origins"]),r["offband"],r["seed"]) for r in rows] == planned
    total = Counter()
    for r in rows:
        trace = r["trace"]
        assert r.get("probe", False) == probe
        assert r["build"] == SHIPPING and len(set(r["ids"])) == 2
        assert [t for t,_ in trace] == ([0, 1, 2] if probe else list(TICKS))
        first, last = trace[0][1], trace[-1][1]
        assert [v["room"] for v in first] == list(r["origins"]) and all(v["received"] == v["sent"] == 0 for v in first)
        # A newly assigned route can receive its first call before Observe builds its map.
        # Track that first-frame gap separately and require every later delivery to balance.
        first_pair = trace[1][1]
        startup_gap = tuple(sender["sent"] - receiver["received"]
                            for sender, receiver in (first_pair, first_pair[::-1]))
        assert all(0 <= gap <= 1 for gap in startup_gap)
        if probe:
            assert all(a["channel"] == b["channel"] != "off" for _, (a,b) in trace)
            print(r["layout"], "first sender sent / peer received, before and after receiver initialization",
                  (first_pair[0]["sent"],first_pair[1]["received"]),
                  (last[0]["sent"],last[1]["received"] - first_pair[1]["received"]))
            continue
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
        elif same and not validation:
            assert any(v["sight"] for pair in prefix for v in pair) and receipts > 0
        elif not r["offband"]:
            assert receipts > 0
        movement = travel(r, adjacent(r["layout"]))
        total.update(movement)
        print(r["layout"], "same" if same else "apart", "different channels" if r["offband"] else "same channel",
              "initial receipts", receipts, "whole round", sum(v["received"] for v in last),
              "first-frame unrecorded", sum(startup_gap), dict(movement))
    if not probe:
        print("Sampled adjacent goals", dict(total))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Patrol collection and replay require Python assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect","report"))
    parser.add_argument("path", type=Path)
    parser.add_argument("--reader", choices=("serial","parallel","verify"),
                        default="parallel" if os.getenv("BAROTRAUMA_MCP_SERVER_URL") and os.getenv("BAROTRAUMA_MCP_SERVER_PORT") else "serial")
    parser.add_argument("--validation", action="store_true", help="Use the independent starts and seeds")
    parser.add_argument("--probe", action="store_true", help="Repeat the first broadcast after one native frame")
    args = parser.parse_args()
    if args.action == "collect":
        if args.path.suffix == ".gz":
            parser.error("collect writes uncompressed JSONL. Compress it after collection.")
        collect(args.path, args.reader, args.validation, args.probe)
    opener = gzip.open if args.path.suffix == ".gz" else open
    with opener(args.path, "rt") as data:
        report([json.loads(line) for line in data], args.validation, args.probe)
