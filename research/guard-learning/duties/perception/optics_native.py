"""Check NPC equipment observations against real scopes, batteries and native compartments."""
import argparse
import hashlib
import json
from math import cos, dist, radians, sin
from pathlib import Path
import platform
import re

from harness.native import MOD, close, start
from patrol.route_native import TrialServer
from station.station_native import MAP, RESIDENT, assign


def exercise(server, family, report):
    start(server, "deep_close_combat_4", 9901)
    try:
        server.sim_time = server.call("pause_game", paused=True)["roundTime"]
        server.step_wall = 0

        def point(offset):
            center = server.position(157)
            return dict(x=center["x"]+offset, y=center["y"]-45)

        viewer, subject = [server.call("spawn_character", species="human", team="Team1", **point(x))["id"]
                           for x in (-120,105)]

        def equip(item, slot=None, container=None):
            dest = dict(containerEntityId=container) if container else dict(characterId=viewer, placement=slot)
            return server.call("spawn_item", identifier=item, **dest)["id"]

        def aim(degrees=0):
            if not degrees:
                target = dict(targetEntityId=subject)
            else:
                here, there = server.position(viewer), server.position(subject)
                x, y = there["x"]-here["x"], there["y"]-here["y"]
                angle = radians(degrees)
                target = dict(aim=dict(x=here["x"]+cos(angle)*x-sin(angle)*y,
                                       y=here["y"]+sin(angle)*x+cos(angle)*y))
            server.call("control_character", action="aim", characterId=viewer, duration_ms=5000, **target)

        def hold(degrees=0):
            for _ in range(10):
                aim(degrees)
                server.step(6)

        def observe(case):
            raw = server.command(f"ddaai optics {viewer} {subject}")
            fields = dict(re.findall(r"(\w+)=(\w+)",raw))
            held = server.call("inspect_entity",id=viewer,detail="full")[0]["details"]["heldItems"]
            positions = [server.position(i) for i in (viewer,subject)]
            report(dict(case=case, viewer=viewer, subject=subject, fields=fields, held=held, positions=positions))

        def remove(*entities):
            server.call("cleanup_entities",ids=entities)
            server.step(12)

        server.step(6)
        hold()
        if family == "scanner":
            observe("bare")
            equip("healthscanner","head")
            server.call("set_character_state",characterId=subject,afflictions=[dict(identifier="bleeding",strength=10)])
            aim()
            server.step(12)
            observe("scan-visible")
            server.place(subject,114,50)
            aim()
            server.step(3)
            observe("scan-wall")
        elif family == "light":
            # The prefab's ceiling light would illuminate both cases. Its native range
            # is set for this round only; the room's ambient RGBA stays as authored.
            lamp = server.call("inspect_entity",id=261,detail="full")[0]
            if lamp["identifier"] != "lightfluorescentl02":
                raise ValueError("The room's ceiling light changed")
            server.call("set_component_field",entityId=261,component="LightComponent",field="Range",value=0)
            server.call("set_character_state",characterId=viewer,teleport=point(-245))
            server.call("set_character_state",characterId=subject,teleport=point(245))
            torch = equip("flashlight","player_hand")
            cell = equip("batterycell",container=torch)
            def illuminate(case,degrees):
                for _ in range(10):
                    server.call("set_character_state",characterId=subject,teleport=point(245))
                    aim(degrees)
                    server.step(6)
                observe(case)
            illuminate("light-forward",0)
            illuminate("light-away",180)
            remove(cell)
            illuminate("light-empty",0)
        else:
            gun = equip("deep_m4","player_hand")
            hold()
            observe(family+"-no-scope")
            optic = "thermalgoggles_sight" + ("_6x" if family=="6x" else "")
            equip(optic,container=gun)
            hold()
            observe(family+"-aim")
            hold(25)
            observe(family+"-offset")
            server.call("control_character",action="clear",characterId=viewer)
            server.step(2)
            observe(family+"-idle")
    finally:
        server.call("end_round")


def verify(rows):
    expected = {"bare","scan-visible","scan-wall","light-forward","light-away","light-empty"}
    expected.update(f"{mag}-{case}" for mag in ("1x","6x") for case in ("no-scope","aim","offset","idle"))
    cases = {r["case"]:r for r in rows}
    if set(cases) != expected or len(cases) != len(rows) or len({r["build"] for r in rows}) != 1:
        raise ValueError("Incomplete optics trial")
    def check(name, **fields):
        result = cases[name]["fields"]
        if not all(result.get(k) == str(v) for k,v in fields.items()):
            raise ValueError(f"{name} expected {fields}, observed {result}")
    check("bare", medical=0,scanned=0)
    check("scan-visible",medical=500,scanned=cases["scan-visible"]["subject"],bleeding=True,sight=True)
    check("scan-wall",medical=500,scanned=0,bleeding=False,sight=False)
    here, there = cases["scan-wall"]["positions"]
    if dist((here["x"],here["y"]),(there["x"],there["y"])) >= 500:
        raise ValueError("The wall test must be within medical scan range")
    for mag, range_ in (("1x",1200),("6x",2000)):
        check(mag+"-no-scope",scope=0)
        check(mag+"-aim",scope=range_,scopeOnTarget=True)
        check(mag+"-offset",scope=range_,scopeOnTarget=(mag=="1x"))
        check(mag+"-idle",scope=0,scopeOnTarget=False)
    if int(cases["light-forward"]["fields"]["beamRange"]) <= 320:
        raise ValueError("Charged flashlight did not illuminate the target")
    check("light-forward",sight=True)
    check("light-away",beamRange=320,sight=False)
    check("light-empty",beamRange=320,sight=False)
    print(f"{len(rows)} native equipment observations passed")


def autonomous(server,build):
    start(server,MAP,9902)
    try:
        viewer, = assign(server,[("resident",RESIDENT,157,"outpost")],"anchor")
        gear = server.call("inspect_entity",id=viewer,detail="full")[0]["details"]["inventory"]
        occupied = {i["id"] for i in gear if i["slotType"] in ("Head","LeftHand","RightHand")}
        if occupied:
            server.call("cleanup_entities",ids=sorted(occupied))
            server.step(12)
        gun = server.call("spawn_item",identifier="deep_m4",characterId=viewer,placement="player_hand")["id"]
        magazine = server.call("spawn_item",identifier="deep_556x45_virtual_30_stanag",containerEntityId=gun)
        server.call("spawn_item",identifier="thermalgoggles_sight",containerEntityId=gun)
        server.call("spawn_item",identifier="6b47_npc_healthscan",characterId=viewer,placement="head")
        pos = server.position(115)
        pos["y"] -= 60
        subject = server.call("spawn_character",species="human",team="Team1",**pos)["id"]
        server.call("control_character",action="aim",characterId=subject,targetEntityId=viewer,duration_ms=5000)
        trace = []
        for tick in range(0,421,6):
            if tick:
                server.step(6)
            state = server.command(f"ddaai {viewer}").split(" | ")[0]
            trace.append(dict(t=tick,state=state,optics=server.command(f"ddaai optics {viewer} {subject}")))
            if tick == 30 and "DDAHANDOFF probe" not in server.command(f"ddaai handoffprobe {viewer} 115"):
                raise ValueError("The outpost did not acknowledge its compartment report")
        exposed = []
        pos = server.position(viewer)
        pos["x"] -= 45
        server.call("set_character_state",characterId=subject,teleport=pos)
        server.call("control_character",action="aim",characterId=subject,targetEntityId=viewer,duration_ms=5000)
        for tick in range(3,181,3):
            server.step(3)
            exposed.append(dict(t=tick,state=server.command(f"ddaai {viewer}").split(" | ")[0]))
        return dict(seed=9902,viewer=viewer,subject=subject,build=build,magazine=magazine,trace=trace,exposed=exposed)
    finally:
        server.call("end_round")


def verify_autonomous(row, notice=0.23, permission=0.61):
    samples = row["trace"]
    if [s["t"] for s in samples] != list(range(0,421,6)):
        raise ValueError("Incomplete autonomous replay")
    for sample in samples:
        state = sample["state"]
        if " visible=0 " not in state or " projectiles=0 " not in state:
            raise ValueError("Stationary separation was lost")
    active = [s for s in samples if "cue=Thermal " in s["state"] and "thermalRange=1200 " in s["state"]]
    if not active or not any("medical=3000 scanned=0 " in s["optics"] for s in active):
        raise ValueError("The NPC did not observe the heat source through its own active scope")
    if not row["magazine"]["condition"] > 0:
        raise ValueError("Expected a loaded native test magazine")
    observed = [s for s in row["exposed"] if f" visible={row['subject']} " in s["state"]]
    if not observed or " Notice " not in observed[0]["state"]:
        raise ValueError("Exposure must begin with a newly identified contact")
    engage = next((s["t"] for s in observed if " Engage " in s["state"]),None)
    aim = next((s["t"] for s in observed if " Aim " in s["state"]),None)
    # Three-frame samples can round either visual transition in either direction.
    for tick, delay in ((aim, notice), (engage, permission)):
        if tick is None or abs(tick - observed[0]["t"] - 60 * delay) > 3:
            raise ValueError(f"Unexpected visual transition at {tick} for delay {delay}")
    first_shot = next((s["t"] for s in row["exposed"] if re.search(r" projectiles=[1-9]",s["state"])),None)
    if first_shot is None or first_shot < engage:
        raise ValueError("Expected an actual projectile only after visual reaction and permission")
    print(len(active),"heat samples,",len(samples),"without sight or projectiles,",
          aim-observed[0]["t"],"frames from sight to aim,", engage-observed[0]["t"],"frames from sight to permission,",
          first_shot-observed[0]["t"],"frames from sight to first projectile")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path",type=Path)
    parser.add_argument("--report",action="store_true")
    parser.add_argument("--autonomous",action="store_true")
    args = parser.parse_args()
    if args.report:
        if args.autonomous:
            verify_autonomous(json.loads(args.path.read_text()))
        else:
            verify([json.loads(s) for s in args.path.read_text().splitlines()])
        return
    system = {"Darwin":"Mac","Linux":"Linux","Windows":"Windows"}[platform.system()]
    build = hashlib.sha256((MOD/"bin"/system/"Server"/"Deep-Diving-ArmoryServer.dll").read_bytes()).hexdigest()
    server = TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("An isolated, stopped server is required")
        with args.path.open("x",buffering=1) as file:
            def record(row):
                print(json.dumps(dict(build=build,**row),separators=(",",":")),file=file)
            server.call("launch_game")
            owned = True
            server.wait_empty_lobby()
            if args.autonomous:
                replay = autonomous(server,build)
                print(json.dumps(replay,indent=2),file=file)
                verify_autonomous(replay)
            else:
                for scenario in ("scanner","1x","6x","light"):
                    exercise(server,scenario,record)
                verify([json.loads(s) for s in args.path.read_text().splitlines()])
    finally:
        close(server,owned)


if __name__ == "__main__":
    main()
