"""Check mixed mission roles on stock NPCs using only an empty dedicated server."""
import argparse
import hashlib
import json
import platform
import re
from pathlib import Path

from handoff import RESIDENT, reply_fields
from native import MOD, close, native_states, start
from route_native import HUNTER, TrialServer, roster

ORDINARY = "deep_grizzlies_political_commissar"
MAP = "deep_close_combat_4"
CASES = ("relief", "ordinary", "hunter", "recall", "alone", "hunter_relief", "lost", "blocked",
         "stale", "lost_away")


def disconnect_receiver(server, actor):
    items = server.call("inspect_entity", id=actor, detail="full")[0]["details"]["inventory"]
    radios = [i["id"] for i in items if i["identifier"] in ("headset", "walker_headset")]
    if len(radios) != 1:
        raise RuntimeError(f"Expected one receiver headset, found {radios}")
    radio = radios[0]
    changed = server.call("set_component_field", entityId=radio, component="WifiComponent",
                          field="Channel", value=3987)
    if changed["newValue"] != 3987 or changed["oldValue"] == 3987:
        raise RuntimeError(f"Could not isolate receiver: {changed}")


def run(server, case, seed):
    relief = case in ("relief", "hunter_relief", "recall", "stale", "lost_away")
    home, other, goal = (157, 157, 114) if relief else (486, 157, 114)
    layout = MAP
    if case == "blocked":
        home, other, goal = 114, 158, 486
    if case in ("stale", "lost_away"):
        layout = "deep_meet_on_the_battleground"
        home, other, goal = 119, 119, 42
    cast = [("resident", RESIDENT, home, "outpost")]
    if case != "alone":
        hunter = case in ("hunter", "hunter_relief", "lost", "blocked")
        support = "hunter" if hunter else "ordinary"
        cast.append((support, HUNTER if hunter else ORDINARY, other, support))
    start(server, layout, seed)
    try:
        server.sim_time = server.call("pause_game", paused=True)["roundTime"]
        server.step_wall = 0
        for kind, _, room, _ in cast:
            if "DDAFIXTURE queued" not in server.command(f"ddaai fixture {kind} 0 {room} 0"):
                raise RuntimeError("Spawn failed")
        for _ in range(18):
            server.step(2)
            groups = [roster(server, prefab, 0) for _, prefab, _, _ in cast]
            if all(len(g) == 1 for g in groups):
                ids = [g[0] for g in groups]
                states = native_states(server, ids)
                if [states[i]["hull"] for i in ids] == [r for _, _, r, _ in cast]:
                    break
        else:
            raise RuntimeError("Invalid initial native rooms")
        for actor, (_, _, _, role) in zip(ids, cast):
            if f"role={role} " not in server.command(f"ddaai duty {actor} {role} station"):
                raise RuntimeError("Role assignment failed")
        if "DDAHANDOFF probe" not in server.command(f"ddaai handoffprobe {ids[0]} {goal}"):
            raise RuntimeError("Report failed")
        trace = []
        recalled = disconnected = False
        interval = 3 if relief else 15
        for tick in range(interval, 1081, interval):
            server.step(interval)
            states = native_states(server, ids)
            rooms = [states[i]["hull"] for i in ids]
            status = server.command(f"ddaai duty {ids[0]}")
            counts = reply_fields(status, "orders covered checkedRooms interrupted")
            result = re.search(r" result=(\w+)", status)[1]
            returning = re.search(r" returning=(\w+)", status)[1]
            trace.append(dict(tick=tick, rooms=rooms, **counts, result=result, returning=returning))
            if case == "recall" and not recalled and rooms[0] != home:
                server.command(f"ddaai duty {ids[1]} off")
                recalled = True
            drop_radio = (case == "lost" and counts["orders"]) or (case == "lost_away" and rooms[0] != home)
            if drop_radio and not disconnected:
                disconnect_receiver(server, ids[1])
                disconnected = True
            if counts["interrupted"] and (not relief or rooms[0] == home):
                break
            if (case == "alone" and tick >= 210) or counts["checkedRooms"]:
                break
        ok = check_trace(case, home, goal, trace)
        return dict(case=case, seed=seed, layout=layout, home=home, goal=goal, trace=trace, passed=bool(ok))
    finally:
        server.call("end_round")


def check_trace(case, home, goal, trace):
    if not trace:
        return False
    final = trace[-1]
    if case == "alone":
        return final["tick"] >= 210 and all(r["rooms"] == [home] and r["orders"] == 0 for r in trace)
    if case in ("lost", "blocked"):
        return final["result"] == case and final["orders"] > 0 and final["checkedRooms"] == 0
    if case in ("ordinary", "hunter"):
        return (final["checkedRooms"] > 0 and any(r["rooms"][1] == goal for r in trace)
                and all(r["rooms"][0] == home for r in trace))

    away = [r for r in trace if r["rooms"][0] != home]
    if not away or final["rooms"][0] != home:
        return False
    if not any(r["covered"] and r["rooms"] == [home, home] and r["tick"] < away[0]["tick"] for r in trace):
        return False
    if any(not r["covered"] or (r["rooms"][1] != home and not r["interrupted"]) for r in away):
        return False
    reasons = {"recall": "reassigned", "stale": "stale", "lost_away": "lost"}
    if case in reasons:
        reason = reasons[case]
        if case == "stale" and any(r["rooms"][1] != home for r in away):
            return False
        return (any(reason in (r["result"], r.get("returning")) for r in away) and final["result"] == reason
                and final["checkedRooms"] == 0)
    return final["checkedRooms"] > 0 and any(r["rooms"][0] == goal for r in away)


def replay(path, cases):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if len({r["build"] for r in rows}) != 1 or len({r["case"] for r in rows}) != len(rows):
        raise ValueError("Mixed builds or duplicate cases")
    for case in cases:
        row = next((r for r in rows if r["case"] == case), None)
        if row is None or not check_trace(case, row["home"], row["goal"], row["trace"]):
            raise ValueError(f"Missing or failed native room trace: {case}")
        print(case, row["trace"][-1]["result"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cases", choices=CASES, nargs="+", default=CASES)
    parser.add_argument("--replay", action="store_true", help="Recheck recorded room traces without starting a server")
    args = parser.parse_args()
    if args.replay:
        replay(args.output, args.cases)
        return
    target = {"Darwin": "Mac", "Linux": "Linux", "Windows": "Windows"}[platform.system()]
    build = hashlib.sha256((MOD/"bin"/target/"Server"/"Deep-Diving-ArmoryServer.dll").read_bytes()).hexdigest()
    server = TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("Station checks require their own server")
        with args.output.open("x", buffering=1) as out:
            server.call("launch_game", wait_ready_seconds=60)
            owned = True
            failed = []
            for case in args.cases:
                result = run(server, case, 7600+CASES.index(case))
                print(json.dumps(dict(build=build, **result), separators=(",", ":")), file=out)
                print(case, result["passed"], result["trace"][-1], flush=True)
                if not result["passed"]:
                    failed.append(case)
            if failed:
                raise RuntimeError(f"Native station checks failed: {failed}")
    finally:
        close(server, owned)


if __name__ == "__main__":
    main()
