"""Exercise mission-wide volunteer selection on a real, automatically populated outpost."""
import argparse
import hashlib
import json
from pathlib import Path
import platform

from patrol.handoff import reply_fields
from harness.native import MCP, MOD, close, mission_smoke, spawn_prefab


def combat_check(server, garrison):
    def state(actor):
        return server.command(f"ddaai {actor}").split(" | ")[0]
    if "DDACOMBAT auto" not in server.command("ddaai combat"):
        raise ValueError("Formal missions must begin with automatic combat selection")
    assigned = {role:state(actor) for role,actor in garrison.items()}
    if any("executor=registered" not in status for status in assigned.values()):
        raise ValueError("A high-tier garrison member did not select registered combat")
    hunter = spawn_prefab(server,"deep_ghost_elite","deep_ghost_hunter_elite",0)
    server.step(90)
    contract = state(hunter)
    if "executor=registered" not in contract or "role=hunter " not in server.command(f"ddaai duty {hunter}"):
        raise ValueError("The N8 contract hunter did not join automatic combat")
    unrelated = {}
    for group,prefab in (("deep_pirate","deep_pirate_soldier"),("deep_ghost","deep_ghost_sniper")):
        actor = spawn_prefab(server,group,prefab,0)
        unrelated[prefab] = state(actor)
        if "executor=private" not in unrelated[prefab]:
            raise ValueError("A guard outside the mission squad changed executor")
    actor = int(garrison["outpost"])
    point = server.position(actor)
    point["x"] += 35
    target = server.call("spawn_character",species="human",team="Team1",**point)["id"]
    server.call("control_character",action="aim",characterId=target,targetEntityId=actor,duration_ms=5000)
    samples = []
    for tick in range(3,241,3):
        server.step(3)
        sample = state(actor)
        samples.append([tick,sample])
        if f"visible={target} " in sample and "registered=True" in sample:
            break
    else:
        raise ValueError("The mission commander never registered its visual contact")
    manual = server.command("ddaai combat private")
    after = state(actor)
    if "DDACOMBAT private" not in manual or "executor=private" not in after or "registered=False" not in after:
        raise ValueError("Explicit private mode left registered combat active")
    restored = server.command("ddaai combat auto")
    automatic = state(actor)
    if "DDACOMBAT auto" not in restored or "executor=registered" not in automatic:
        raise ValueError("Automatic selection was not restored for the commander")
    return dict(garrison=assigned,hunter=contract,unrelated=unrelated,target=target,samples=samples,
                manual=manual,after=after,restored=restored,automatic=automatic)


def run(server, seed, mission, garrison, automatic):
    result = dict(seed=seed,mission=mission,actors=garrison,stages=[])
    for policy in ("initial","eta","station"):
        if policy != "initial":
            if "DDADUTY enabled" not in server.command("ddaai duties "+policy):
                raise ValueError("The mission-wide duty change was rejected")
            server.step(90)
        duties = {role:server.command("ddaai duty "+actor) for role,actor in garrison.items()}
        for role, ack in duties.items():
            if f"role={role} " not in ack or reply_fields(ack,"timeBids")["timeBids"] != int(role=="outpost" and policy=="eta"):
                raise ValueError(f"Incorrect formal mission setting {role}: {ack}")
        result["stages"].append(dict(setting=policy,duties=duties))
    if automatic:
        result["combat"] = combat_check(server,garrison)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out",type=Path)
    parser.add_argument("--auto",action="store_true",help="Also verify mission-specific combat selection")
    parser.add_argument("--contract",action="store_true",help="Verify all contract templates and the empty-server event boundary")
    args = parser.parse_args()
    target = {"Darwin":"Mac","Linux":"Linux","Windows":"Windows"}[platform.system()]
    build = hashlib.sha256((MOD/"bin"/target/"Server"/"Deep-Diving-ArmoryServer.dll").read_bytes()).hexdigest()
    server = MCP(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("This test requires an isolated, stopped server")
        with args.out.open("x") as out:
            server.call("launch_game")
            owned = True
            server.wait_empty_lobby()
            rows = []
            mission = mission_smoke(server,require_support=args.contract,check_contract=args.contract,
                                    on_garrison=lambda *fixture:rows.append(run(*fixture,automatic=args.auto)))
            if len(rows) != 1:
                raise ValueError("Missing formal garrison")
            print(json.dumps(dict(build=build,**mission,**rows[0]),indent=2),file=out)
    finally:
        close(server,owned)


if __name__ == "__main__":
    main()
