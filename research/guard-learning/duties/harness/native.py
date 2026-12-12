"""Matched headless DDA mission-role encounters. State used for scoring never enters policy input."""
import argparse
import hashlib
import json
import random
import re
import sys
import time
from pathlib import Path
from xml.etree import ElementTree
import gzip

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE.parent))
from post_contact.arena import MCP, MOD

# The exit room is outside the designated arena. Only actors which enter count.
ROOMS = {"deep_close_combat_4": (158, 179, 486),
         "deep_meet_on_the_battleground": (97, 42, 119)}


def native_states(m, ids):
    log = m.command("ddaai raidstate " + " ".join(map(str, ids)))
    return parse_states(log, ids)


def parse_states(log, ids):
    result = {}
    for line in log.splitlines():
        if "DDARAID " not in line:
            continue
        fields = dict(re.findall(r"(\w+)=([\w.-]+)", line))
        result[int(fields["id"])] = {k: fields.get(k) == "True" for k in ("removed", "dead", "down", "captured")}
        result[int(fields["id"])]["lastattacker"] = int(fields.get("lastattacker", 0))
        result[int(fields["id"])]["hull"] = int(fields.get("hull", 0))
        if "entrantVitalityLoss" in fields:
            result[int(fields["id"])]["entrantVitalityLoss"] = float(fields["entrantVitalityLoss"])
    if set(result) != set(ids):
        raise RuntimeError(f"Incomplete native state: {log}")
    return result


class Judge:
    def __init__(self, roster, required, zone):
        self.roster, self.required, self.zone = roster, required, zone
        self.joined, self.downed = set(), set()
        self.since = None
        self.pending = None

    def update(self, states, tick, last=False):
        for actor in self.roster:
            s = states[actor]
            if not s["removed"] and s["hull"] in self.zone:
                self.joined.add(actor)
            if actor in self.joined and (s["removed"] or s["dead"] or s["down"]):
                self.downed.add(actor)
        if all(states[g]["removed"] or states[g]["dead"] or states[g]["captured"] for g in self.required):
            return "cleared"
        mobile = [states[a] for a in self.joined if not (states[a]["removed"] or states[a]["dead"] or states[a]["down"])]
        pending = None
        if self.joined and not mobile:
            pending = "wipe"
        elif mobile and all(s["hull"] not in self.zone for s in mobile):
            pending = "withdraw"
        if pending != self.pending:
            self.pending, self.since = pending, tick
        if pending and tick - self.since >= (120 if pending == "wipe" else 240):
            return pending
        return "draw" if last else None


def start(m, name, seed, mode="sandbox"):
    h = m.health()
    if h.get("inRound") or h.get("clientCount") != 0:
        raise RuntimeError("Expected an empty dedicated test lobby")
    cursor = h.get("seq")
    m.call("start_sub_test", sub_path=f"LocalMods/Deep-Diving-Armory/sub/{name}.sub", level_seed=f"dda-duty-{seed}", mode=mode)
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        status = m.call("game_status").get("health") or {}
        if status.get("inRound"):
            m.command("enablecheats")
            m.call("pause_game", paused=True)
            return
        # A failed StartGame coroutine will never enter the round. Only inspect new
        # errors from this process, leaving slow loads and older hosts on the usual timeout.
        if (cursor is not None and h.get("pid") is not None and h["pid"]==status.get("pid")
                and status.get("seq",cursor)>cursor):
            try:
                logs = m.call("get_console_logs", since=cursor, level="error", query="GameServer+<StartGame>")
            except RuntimeError:
                cursor = None
            else:
                for entry in logs["entries"]:
                    line = entry["text"].partition("\n")[0]
                    if (entry["seq"]>cursor and entry["level"]=="error" and
                            re.match(r"^Coroutine Barotrauma\.Networking\.GameServer\+<StartGame>d__\d+ threw an exception:",line)):
                        raise RuntimeError(f"Round start failed ({name}, seed {seed}): {line}")
                cursor = logs["seq"]
        time.sleep(0.1)
    raise RuntimeError("Round start timed out")


def episode(m, seed, role, arm, model, name, mission=False, search=False, pressure=False):
    home, exit_room, inner = ROOMS[name]
    root = ElementTree.fromstring(gzip.open(MOD / "sub" / (name + ".sub")).read())
    hulls = {int(e.get("ID")): tuple(map(int, e.get("rect").split(","))) for e in root.findall("Hull")}
    zone = set(hulls) - {exit_room}
    start(m, name, seed)
    try:
        prefab = "deep_ghost_hunter_elite" if role == "hunter" else "deep_ghost_sniper"
        npcset = "deep_ghost_elite" if role == "hunter" else "deep_ghost"
        m.command(f"spawnnpc {npcset} {prefab} inside 0 false")
        for _ in range(16):
            m.step(9)
            g = re.search(r"id=(\d+) N8 ", m.command("ddaai"))
            if g: break
        else: raise RuntimeError("No N8 NPC after native spawn")
        guard = int(g[1])
        def point(room, offset):
            pos = m.position(room)
            return {"x": pos["x"] + offset, "y": pos["y"] - hulls[room][3]/2 + 72}
        def place(actor, room, offset):
            m.call("set_character_state", characterId=actor, teleport=point(room, offset))
        place(guard, home, 0)
        m.step(12)
        if native_states(m, [guard])[guard]["hull"] != home:
            raise RuntimeError("Guard could not be placed at its assigned post")
        if arm != "rule":
            policy = model if arm == "net" else arm
            kind = "auto" if role == "hunter" else role
            ack = m.command(f"ddaai duty {guard} {kind} {policy}")
            if f"role={role} " not in ack: raise RuntimeError(ack)
        if mission:
            return armed_encounter(m, seed, role, arm, name, guard, home, exit_room, inner, zone, point, place, search, pressure)
        # A reserve in the exit chamber is deliberately on Team1 but has not entered the raid.
        reserve = m.call("spawn_character", species="human", team="Team1", **point(exit_room, 0))["id"]
        side = (-1, 1)[seed % 2]
        scenario = ("advance", "withdraw", "quiet")[seed % 3]
        start_room = inner if scenario == "quiet" else home
        actor = m.call("spawn_character", species="human", team="Team1", **point(start_room, side*125))["id"]
        if native_states(m, [actor])[actor]["hull"] != start_room:
            place(actor, start_room, side*125)
        judge = Judge([actor, reserve], [guard], zone)
        trace = []
        last_state = None
        # An idle sailor can walk on its own: only an actual crossing enrolls it.
        ids = [guard, actor, reserve]
        init = native_states(m, ids)
        if init[actor]["hull"] not in zone or init[reserve]["hull"] in zone:
            raise RuntimeError(f"Invalid entrant/reserve placement: {init}")
        judge.update(init, 0)
        entered = set()
        for tick in range(0, 721, 30):
            if tick:
                m.step(30)
            states = native_states(m, ids)
            result = judge.update(states, tick, tick == 720)
            if states[guard]["hull"] in zone: entered.add(states[guard]["hull"])
            debug = m.command(f"ddaai {guard}")
            state = re.search(rf"id={guard} N8 (\w+) visible=(\d+) cue=(\w+).*?projectiles=(\d+)", debug)
            duty = m.command(f"ddaai duty {guard}") if arm != "rule" and not states[guard]["dead"] else ""
            choice = re.search(r"key=(-?\d+) choice=(\w+)", duty)
            sample = (state.groups() if state else ()) + (choice.groups() if choice else ())
            if sample != last_state:
                trace.append([tick, *sample])
                last_state = sample
            if result:
                return dict(seed=seed, role=role, arm=arm, layout=name, scenario=scenario, end=result, ticks=tick,
                            joined=len(judge.joined), down=len(judge.downed), reserveJoined=reserve in judge.joined,
                            rooms=len(entered), trace=trace)
            if not states[actor]["down"] and not states[actor]["dead"]:
                if scenario == "withdraw" and tick == 120:
                    # Exit crossing is scripted only for the retreat fixture; native status decides if still mobile.
                    place(actor, exit_room, 0)
                if scenario == "advance" or (scenario == "withdraw" and tick < 120):
                    m.call("control_character", action="move", characterId=actor, direction="left" if side > 0 else "right", run=True, duration_ms=5000)
                else:
                    m.call("control_character", action="aim", characterId=actor, aim=point(states[actor]["hull"] or home, 35) if states[actor]["hull"] in hulls else m.position(actor), duration_ms=5000)
    finally:
        m.call("end_round")


def spawn_prefab(m, npcset, prefab, team):
    def members():
        return set(map(int, re.findall(r"DDACAST id=(\d+)", m.command(f"ddaai roster {prefab} {team}"))))
    before = members()
    m.command(f"spawnnpc {npcset} {prefab} inside {team} false")
    for _ in range(15):
        m.step(6)
        added = members() - before
        if len(added) == 1: return added.pop()
    raise RuntimeError(f"Could not identify spawned {prefab} team {team}")


def armed_encounter(m, seed, role, arm, name, guard, home, exit_room, inner, zone, point, place, search, pressure):
    scenario = "contest" if pressure else ("advance", "withdraw", "quiet")[seed % 3]
    side = (-1, 1)[seed % 2]
    defenders = [guard]
    if role == "outpost":
        defenders.append(spawn_prefab(m, "deep_ghost", "deep_ghost_special_forces", 0))
    if pressure:
        players = [spawn_prefab(m, "deep_ghost", prefab, 1) for prefab in ("deep_ghost_special_forces", "deep_ghost_leader")]
    else:
        players = [spawn_prefab(m, "deep_pirate", "deep_pirate_soldier", 1)]
        two_entrants = (seed // 2 if search else seed) % 2
        if two_entrants: players.append(spawn_prefab(m, "deep_pirate", "deep_pirate_scout", 1))
    place(guard, home, 0)
    if len(defenders) > 1: place(defenders[1], inner, 15)
    for i, actor in enumerate(players):
        room = inner if scenario == "quiet" or i or (search and scenario == "advance") else home
        place(actor, room, side*(135+i*25))
    ids = defenders + players
    both_required = (seed // 4 if search else seed) % 2 == 0
    required = defenders if role == "hunter" or both_required else defenders[1:]
    judge = Judge(players, required, zone)
    init = native_states(m, ids)
    if any(s["removed"] or s["dead"] or s["down"] for s in init.values()):
        raise RuntimeError(f"Invalid native initial roster: {init}")
    if any(init[p]["hull"] not in zone for p in players):
        raise RuntimeError(f"Raider started outside the trial: {init}")
    trace, unique_rooms, attacked = [], set(), set()
    movement = []
    last_state = None
    crossed = set()
    horizon = 1800 if pressure else 1200 if search else 900
    for tick in range(0, horizon+1, 30):
        if tick: m.step(30)
        states = native_states(m, ids)
        result = judge.update(states, tick, tick == horizon)
        unique_rooms.add(states[guard]["hull"])
        for p in players:
            if (states[p]["dead"] or states[p]["down"]) and states[p].get("lastattacker") in defenders: attacked.add(p)
        debug = m.command(f"ddaai {guard}")
        state = re.search(rf"id={guard} N8 (\w+) visible=(\d+) cue=(\w+).*?projectiles=(\d+)", debug)
        duty = m.command(f"ddaai duty {guard}") if arm != "rule" and not states[guard]["dead"] else ""
        choice = re.search(r"key=(-?\d+) choice=(\w+)", duty)
        sample = (state.groups() if state else ()) + (choice.groups() if choice else ())
        room = states[guard]["hull"]
        if search and (not movement or movement[-1][1] != room):
            movement.append([tick, room, sample[0] if sample else None])
        if sample != last_state:
            trace.append([tick, *sample])
            last_state = sample
        if result:
            return dict(seed=seed,role=role,arm=arm,layout=name,scenario=scenario,end=result,ticks=tick,
                        joined=len(judge.joined),down=len(judge.downed),creditedDown=len(attacked),
                        required=required,defenders=defenders,players=players,final=states,
                        rooms=len(unique_rooms - {0}),trace=trace,search=search,movement=movement,pressure=pressure)
        if scenario == "withdraw" and tick >= 180:
            for p in players:
                if p not in crossed and not states[p]["down"] and not states[p]["dead"]:
                    place(p, exit_room, 0)
                    crossed.add(p)
                # Native AI can re-enter; the judge then resets the withdrawal clock.


def close(m, owned):
    try:
        if owned:
            health = m.call("game_status").get("health") or {}
            if health.get("clientCount") == 0 and not health.get("inRound"):
                m.call("stop_game")
    finally:
        m.close()


def contract_stage(m, mission):
    missions = ElementTree.parse(MOD / "Missions/Missions.xml")
    entry = next(e for e in missions.iter() if e.get("identifier") == mission)
    parent = next(e.get("eventidentifier") for e in entry.findall("TriggerEvent")
                  if e.get("campaignonly") == "true" and e.get("eventidentifier","").startswith("deep_contract_eternal_hunt_"))
    events = ElementTree.parse(MOD / "Missions/deep_contract_event.xml")
    definition = next(e for e in events.iter("ScriptedEvent") if e.get("identifier") == parent)
    spawn = definition.find("SpawnAction")
    terminal, item = spawn.attrib["targetinventory"], spawn.attrib["itemidentifier"]
    wave = next(definition.iter("TriggerEventAction")).attrib["Identifier"]
    # These two campaign-only stages are activated explicitly in this cooperative fixture.
    def trigger(name):
        if f"Initialized event {name}" not in m.command("triggerevent "+name):
            raise RuntimeError(f"Could not activate {name}")
    def inspect(identifier):
        return [e for e in m.call("inspect_entity",query=identifier,detail="full",limit=20)
                if e["identifier"] == identifier]
    trigger(parent)
    m.step(180)
    terminals = {e["id"] for e in inspect(terminal)}
    offers = [e for e in inspect(item) if e["details"]["container"] in terminals]
    state = m.command("debugevent "+parent)
    if not any(f"ID: {e['id']})" in state for e in offers) or 'CountTargetsAction' not in state:
        raise RuntimeError("Contract event did not create its tracked item inside the actual terminal")
    trigger(wave)
    m.step(1200)
    step = next((s for s in m.command("debugevent "+wave).splitlines() if s.startswith("Current action:")), "")
    if 'TagAction' not in step or 'Criteria: "player"' not in step or m.health()["clientCount"] != 0:
        raise RuntimeError("Unexpected contract wave state in the empty outpost")
    receipt = dict(parent=parent,wave=wave,terminal=terminal,item=item,
                   offers=[dict(id=e["id"],container=e["details"]["container"]) for e in offers],
                   waveAfterSeconds=20,action=step)
    print("Contract stage",json.dumps(receipt),flush=True)
    return receipt


def mission_smoke(m, require_support=False, check_contract=False, on_garrison=None):
    packages = {p["name"] for p in m.call("list_mods")["packages"]}
    has_support = "Deep-Diving-Armory-Supporter-Pack" in packages
    if require_support and not has_support:
        raise RuntimeError("The supporter contract test requires the enabled supporter content package")
    m.command("enablecheats")
    def lobby():
        state = re.search(r"DDALOBBY difficulty=([0-9.eE+-]+) types=([^\s]*)", m.command("ddaai lobby"))
        if not state: raise RuntimeError("Could not read original lobby selection")
        return state.groups()
    original_difficulty, original_types = lobby()
    print("Original test lobby selection", original_difficulty, original_types, flush=True)
    try:
        m.command("mission OutpostDestroy")
        m.command("difficulty 75")
        for seed in range(6930, 6938):
            start(m, "deep_frozen_armory", seed, "mission")
            try:
                m.step(180)
                candidates = re.findall(r"id=(\d+) N[89] ", m.command("ddaai"))
                assignments = [m.command(f"ddaai duty {actor}") for actor in candidates]
                mission = re.search(r"\bmission=(deep_destory_\w+)", " ".join(assignments))
                if mission:
                    garrison = {}
                    for role in ("outpost", "ordinary"):
                        match = next((a for a in assignments if f"role={role} " in a and
                                      f"station={role.title()} " in a and "mission=deep_destory_" in a), None)
                        if match is None:
                            raise RuntimeError(f"Mission did not assign {role}: {assignments}")
                        print("Default mission duty", seed, match, flush=True)
                        garrison[role] = candidates[assignments.index(match)]
                    stage = contract_stage(m,mission[1]) if check_contract else None
                    # Test the production templates after spawning, while the event itself still requires a player.
                    events = ElementTree.parse(MOD / "Missions/deep_contract_event.xml")
                    prefabs = sorted({(a.attrib["npcsetidentifier"], a.attrib["npcidentifier"])
                                      for a in events.iter("SpawnAction") if a.get("targettag") == "deep_hunter"})
                    if not prefabs:
                        raise RuntimeError("No hunter templates found in the contract")
                    templates = []
                    for npcset, prefab in prefabs:
                        if npcset == "deep_pigcat_team" and not has_support:
                            print("Optional pack disabled", prefab, flush=True)
                            continue
                        hunter = spawn_prefab(m, npcset, prefab, 0)
                        m.step(120)
                        assignment = m.command(f"ddaai duty {hunter}")
                        if "role=hunter " not in assignment or "station=Hunter" not in assignment:
                            raise RuntimeError(f"{prefab}: {assignment}")
                        templates.append(dict(prefab=prefab,assignment=assignment))
                        print("Default contract template", prefab, assignment, flush=True)
                    if on_garrison is not None:
                        on_garrison(m, seed, mission[1], garrison)
                    for role, actor in garrison.items():
                        restored = m.command(f"ddaai duty {actor} auto station")
                        if f"role={role} " not in restored or f"station={role.title()} " not in restored:
                            raise RuntimeError(f"Manual auto assignment changed {role}: {restored}")
                    return dict(templates=templates,contractStage=stage,packages=sorted(packages))
                print("No high-tier garrison in mission fixture", seed, flush=True)
            finally:
                m.call("end_round")
        raise RuntimeError("No eligible DDA mission garrison in the fixture seeds")
    finally:
        m.command("difficulty " + original_difficulty)
        m.command("mission " + original_types.replace(",", " "))
        if lobby() != (original_difficulty, original_types): raise RuntimeError("Lobby restoration failed")
        print("Restored test lobby selection", flush=True)


def smoke(kind):
    """Exercise the embedded model and opt-in controls in a dedicated sandbox."""
    m = MCP(MOD.parent / "BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if not m.call("game_status").get("running"):
            m.call("launch_game")
            owned = True
            m.wait_empty_lobby()
        if kind in ("mission-smoke", "mission-smoke-support", "mission-smoke-contract"):
            if not owned: raise RuntimeError("Mission smoke requires its own temporary server")
            mission_smoke(m, require_support=kind != "mission-smoke", check_contract=kind == "mission-smoke-contract")
            return
        start(m, "deep_close_combat_4", 6910)
        try:
            hunter = spawn_prefab(m, "deep_ghost_elite", "deep_ghost_hunter_elite", 0)
            guard = spawn_prefab(m, "deep_ghost", "deep_ghost_sniper", 0)
            # Both start at known indoor posts; only native movement is used thereafter.
            for actor, room in ((hunter, 158), (guard, 486)):
                position = m.position(room)
                m.call("set_character_state", characterId=actor, teleport={"x":position["x"], "y":position["y"]-60})
            m.step(12)
            def expect(command, marker):
                result = m.command(command)
                if marker not in result: raise RuntimeError(f"{command}: {result}")
                print(marker, flush=True)
                return result
            expect(f"ddaai duty {hunter}", "DDADUTY off")
            setting = "adaptive" if kind == "adaptive-smoke" else "on"
            expect("ddaai duties " + setting, "DDADUTY enabled")
            m.step(120)
            assignment = expect(f"ddaai duty {hunter}", "role=hunter ")
            if setting == "adaptive":
                policy = json.loads((HERE / "models/traversal-v7.json").read_text())
                observed = re.search(r"route=(\d+) context=(\d+)", assignment)
                if not observed or int(observed[1]) != (7 if policy[int(observed[2])] > 0 else 6):
                    raise RuntimeError(assignment)
                print("Automatically assigned hunter", observed.group(), flush=True)
            expect(f"ddaai duty {guard}", "DDADUTY off")
            expect(f"ddaai duty {guard} outpost on", "role=outpost ")
            visited = {hunter: set(), guard: set()}
            for interval in range(24):
                for actor, state in native_states(m, [hunter,guard]).items():
                    if state["hull"]: visited[actor].add(state["hull"])
                if interval in (0,8,16,23):
                    pos, origin = m.position(hunter), m.position(158)
                    print(interval*30, "hunter offset", round(pos["x"]-origin["x"]), round(pos["y"]-origin["y"]),
                          m.command(f"ddaai duty {hunter}"), flush=True)
                m.step(30)
            print("Unopposed native rooms", sorted(visited[hunter]), sorted(visited[guard]), flush=True)
            if len(visited[hunter]) < 2: raise RuntimeError("Hunter never entered another compartment")
            expect(f"ddaai duty {hunter} off", "DDADUTY off")
            m.step(120)
            expect(f"ddaai duty {hunter}", "DDADUTY off")
            # Use a known live assignment to verify global off independently of the other NPC's survival.
            expect(f"ddaai duty {hunter} hunter on", "role=hunter ")
            guard_state = native_states(m, [guard])[guard]
            expect("ddaai duties off", "DDADUTY disabled")
            expect(f"ddaai duty {hunter}", "DDADUTY off")
            if not (guard_state["removed"] or guard_state["dead"]):
                expect(f"ddaai duty {guard}", "DDADUTY off")
        finally:
            m.call("end_round")
    finally:
        close(m, owned)


def main():
    if sys.argv[1:] in (["smoke"], ["mission-smoke"], ["mission-smoke-support"], ["mission-smoke-contract"], ["adaptive-smoke"]):
        smoke(sys.argv[1])
        return
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--start", type=int, required=True)
    p.add_argument("--count", type=int, required=True)
    p.add_argument("--roles", nargs="+", choices=["hunter","outpost"], default=["hunter","outpost"])
    p.add_argument("--arms", nargs="+", choices=["rule","net","follow","anchor","patrol","fixed"], required=True)
    p.add_argument("--layout", choices=ROOMS)
    p.add_argument("--mission", action="store_true", help="Run autonomous armed Team1 entrants and use designated garrison IDs.")
    p.add_argument("--search", action="store_true", help="20-second mission encounters with more entrants starting beyond the post and party size varied independently of layout.")
    p.add_argument("--pressure", action="store_true", help="30-second garrison trials against two autonomous Team1 GHOST NPCs in separate rooms, with no scripted exit.")
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--resume", action="store_true")
    args = p.parse_args()
    if args.search and not args.mission: p.error("--search requires --mission")
    if args.pressure and (not args.search or args.roles != ["outpost"]):
        p.error("--pressure requires --mission --search --roles outpost")
    model = args.model.read_bytes()
    digest = hashlib.sha256(model).hexdigest()
    schedule = []
    for seed in range(args.start, args.start+args.count):
        layout = args.layout or list(ROOMS)[seed % 2]
        group = []
        for role in args.roles:
            fixed = "follow" if role == "hunter" else "anchor"
            arms = dict.fromkeys(fixed if arm == "fixed" else arm for arm in args.arms)
            group.extend((seed, role, arm, layout) for arm in arms)
        random.Random(seed+9011).shuffle(group)
        schedule.extend(group)
    done = set()
    if args.resume and args.out.exists():
        for s in args.out.read_text().splitlines():
            row = json.loads(s)
            if row["model"] != digest: raise ValueError("Wrong frozen model for resume")
            if bool(row.get("search")) != args.search or bool(row.get("pressure")) != args.pressure or ("creditedDown" in row) != args.mission:
                raise ValueError("Scenario protocol differs from existing run")
            k = tuple(row[n] for n in ("seed","role","arm","layout"))
            if k in done or k not in schedule: raise ValueError("Unexpected existing run")
            done.add(k)
    if len(schedule)==len(done): return
    m = MCP(MOD.parent / "BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        with args.out.open("a" if args.resume else "x", buffering=1) as f:
            if not m.call("game_status").get("running"):
                m.call("launch_game", wait_ready_seconds=60)
                owned = True
            for i, (seed,role,arm,layout) in enumerate(k for k in schedule if k not in done):
                if owned and i and i % 5 == 0: m.recycle()
                row = episode(m,seed,role,arm,model.decode().strip(),layout,args.mission,args.search,args.pressure)
                row["model"] = digest
                print(json.dumps(row,separators=(",",":")),file=f)
                print(seed, role, arm, row["end"], row["joined"], row["down"], row["rooms"], flush=True)
    finally:
        close(m, owned)


if __name__ == "__main__": main()
