"""Check the mixed mission roles on stock NPCs using only an empty dedicated server."""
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


def run(server, case, seed):
    relief = case in ("relief", "hunter_relief", "recall")
    home, other, goal = (157,157,114) if relief else (486,157,114)
    cast = [("resident",RESIDENT,home,"outpost")]
    if case != "alone":
        hunter = case in ("hunter","hunter_relief","lost","blocked")
        if case=="blocked":
            home,other,goal = 114,158,486
            cast[0]=("resident",RESIDENT,home,"outpost")
        cast.append(("hunter" if hunter else "ordinary", HUNTER if hunter else ORDINARY,
                     other,"hunter" if hunter else "ordinary"))
    start(server,MAP,seed)
    try:
        server.sim_time = server.call("pause_game",paused=True)["roundTime"]
        server.step_wall = 0
        for kind,_,room,_ in cast:
            if "DDAFIXTURE queued" not in server.command(f"ddaai fixture {kind} 0 {room} 0"):
                raise RuntimeError("Spawn failed")
        for _ in range(18):
            server.step(2)
            groups = [roster(server,prefab,0) for _,prefab,_,_ in cast]
            if all(len(g)==1 for g in groups):
                ids = [g[0] for g in groups]
                states = native_states(server,ids)
                if [states[i]["hull"] for i in ids] == [r for _,_,r,_ in cast]:
                    break
        else:
            raise RuntimeError("Invalid initial native rooms")
        for actor,(_,_,_,role) in zip(ids,cast):
            if f"role={role} " not in server.command(f"ddaai duty {actor} {role} station"):
                raise RuntimeError("Role assignment failed")
        if "DDAHANDOFF probe" not in server.command(f"ddaai handoffprobe {ids[0]} {goal}"):
            raise RuntimeError("Report failed")
        trace = []
        recalled = False
        disconnected = False
        interval = 3 if relief else 15
        for tick in range(interval,721,interval):
            server.step(interval)
            states = native_states(server,ids)
            rooms = [states[i]["hull"] for i in ids]
            status = server.command(f"ddaai duty {ids[0]}")
            counts = reply_fields(status,"orders covered checkedRooms interrupted")
            result = re.search(r" result=(\w+)",status)[1]
            trace.append(dict(tick=tick,rooms=rooms,**counts,result=result))
            if case=="recall" and not recalled and rooms[0]!=home:
                server.command(f"ddaai duty {ids[1]} off")
                recalled=True
            if case=="lost" and counts["orders"] and not disconnected:
                items=server.call("inspect_entity",id=ids[1],detail="full")[0]["details"]["inventory"]
                radio=next(i["id"] for i in items if i["identifier"]=="headset")
                changed=server.call("set_component_field",entityId=radio,component="WifiComponent",field="Channel",value=3987)
                assert changed["newValue"]==3987 and changed["oldValue"]!=3987
                disconnected=True
            if case in ("lost","blocked") and counts["interrupted"]:
                break
            if case=="alone" and tick>=210 or counts["checkedRooms"] or recalled and counts["interrupted"] and rooms[0]==home:
                break
        final=trace[-1]
        if case=="alone":
            ok=all(r["rooms"]==[home] and r["orders"]==0 for r in trace)
        elif case in ("lost","blocked"):
            ok=final["result"]==case and final["orders"]>0 and final["checkedRooms"]==0
        elif relief:
            left=[r for r in trace if r["rooms"][0]!=home]
            ok=bool(left) and all(r["covered"] and (r["rooms"][1]==home or recalled and r["interrupted"]) for r in left)
            ok &= final["rooms"][0]==home and (recalled and final["interrupted"]>0 if case=="recall" else final["checkedRooms"]>0)
        else:
            ok=final["checkedRooms"]>0 and any(r["rooms"][1]==goal for r in trace) and all(r["rooms"][0]==home for r in trace)
        return dict(case=case,seed=seed,home=home,goal=goal,trace=trace,passed=bool(ok))
    finally:
        server.call("end_round")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    target={"Darwin":"Mac","Linux":"Linux","Windows":"Windows"}[platform.system()]
    build=hashlib.sha256((MOD/"bin"/target/"Server"/"Deep-Diving-ArmoryServer.dll").read_bytes()).hexdigest()
    server=TrialServer(MOD.parent/"BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned=False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("Station checks require their own server")
        with args.output.open("x",buffering=1) as out:
            server.call("launch_game",wait_ready_seconds=60)
            owned=True
            failed=[]
            for i,case in enumerate(("relief","ordinary","hunter","recall","alone","hunter_relief","lost","blocked")):
                result=run(server,case,7600+i)
                print(json.dumps(dict(build=build,**result),separators=(",",":")),file=out)
                print(case,result["passed"],result["trace"][-1],flush=True)
                if not result["passed"]:
                    failed.append(case)
            if failed:
                raise RuntimeError(f"Native station checks failed: {failed}")
    finally:
        close(server,owned)


if __name__=="__main__":
    main()
