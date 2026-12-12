"""Check actual hunter loadouts and a separate equipped-crowbar control in an empty dedicated test copy."""
import argparse
import hashlib
import json
from pathlib import Path

from harness.native import start
from patrol.route_native import HUNTER, MOD, TrialServer, close, roster

DOOR = 122
LAYOUT = "deep_close_combat_4"


def inspect(server, actor, action=None):
    command = f"dda_access_probe {actor} {DOOR}"
    reply = server.command(command if action is None else command + " " + action)
    line = next((s for s in reply.splitlines() if s.startswith("DDA_ACCESS ")), None)
    if line is None:
        raise ValueError(f"Missing dedicated door probe receipt: {reply}")
    return dict(word.split("=",1) for word in line.split()[1:])


def review(row):
    def require(check, message):
        if not check:
            raise ValueError(message)

    require(row["layout"] == LAYOUT and len(row["actors"]) == 2, "Wrong scenario")
    for group in ("closed","open"):
        active = str(group == "open")
        require(len(row[group]) == len(row["actors"]), "Incomplete equipment samples")
        for actor, state in zip(row["actors"],row[group]):
            require((state["actor"],state["door"],state["gap"],state["sides"]) ==
                    (str(actor),str(DOOR),"242","158,486"), "Unexpected native door or roster")
            require(state["open"] == state["traversable"] == state["canAccess"] == active, "Native path result changed")
            require(state["required"] == state["canBreak"] == "False" and
                    "crowbar" not in state["gear"].split(","), "Stock equipment or break permission changed")
    before, after = row["stockNear"]
    require(before["reach"] == after["reach"] == "True" and before["hull"] == "158", "Stock actor out of reach")
    require(after["acted"] == after["open"] == after["picking"] == "False", "Stock tool action unexpectedly succeeded")
    tool = row["withTool"]
    require(tool["start"]["required"] == tool["start"]["reach"] == "True" and
            "crowbar" in tool["start"]["gear"].split(",") and tool["start"]["open"] == "False", "Invalid tool control")
    trace = tool["trace"]
    require([frame for frame,_ in trace] == list(range(30,trace[-1][0]+1,30)), "Missing sample")
    require(any(state["picking"] == "True" for _,state in trace[:-1]) and
            all(state["open"] == "False" for _,state in trace[:-1]) and
            trace[-1][1]["open"] == "True", "Native timed interaction did not complete")
    print("Two stock kits refused; door first observed open at frame",trace[-1][0])


def collect(path):
    probe = MOD.parent / "DdaDoorProbe/DdaDoorProbe.dll"
    if path.exists() or not probe.is_file():
        raise ValueError("Use a new output and install the diagnostic package in the dedicated test copy")
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    row = dict(seed=10801,layout=LAYOUT,build=sha(MOD/"bin/Mac/Server/Deep-Diving-ArmoryServer.dll"),
               probe=sha(probe),mapSha256=sha(MOD/"sub"/(LAYOUT+".sub")))
    server = TrialServer(MOD.parent / "BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("Diagnostic requires its own stopped dedicated server")
        server.call("launch_game")
        owned = True
        server.wait_empty_lobby()
        start(server,LAYOUT,row["seed"])
        try:
            server.sim_time = server.call("pause_game",paused=True)["roundTime"]
            server.step_wall = 0
            for kit in (0,1):
                if "DDAFIXTURE queued" not in server.command(f"ddaai fixture hunter {kit} 158 {kit*50}"):
                    raise ValueError("Hunter fixture was not acknowledged")
            for _ in range(15):
                server.step(3)
                actors = roster(server,HUNTER,0)
                if len(actors) == 2:
                    break
            else:
                raise ValueError("Missing hunters")
            row["actors"] = actors
            for name,opened in (("closed",False),("open",True)):
                if opened:
                    server.call("set_component_field",entityId=DOOR,component="Door",field="IsOpen",value=True)
                server.step(40)
                row[name] = [inspect(server,a) for a in actors]
            server.call("set_component_field",entityId=DOOR,component="Door",field="IsOpen",value=False)
            server.step(60)
            server.step(10)
            pos = server.position(DOOR)
            actor = actors[0]
            server.call("set_character_state",characterId=actor,teleport={"x":pos["x"]-42,"y":pos["y"]-22})
            server.step(3)
            row["stockNear"] = [inspect(server,actor),inspect(server,actor,"pick")]
            server.step(18)
            inspect(server,actor,"freehands")
            item = server.call("spawn_item",identifier="crowbar",placement="player_hand",characterId=actor)
            tool = dict(item=item,start=inspect(server,actor),action=inspect(server,actor,"pick"),trace=[])
            row["withTool"] = tool
            for frame in range(30,601,30):
                server.step(30)
                state = inspect(server,actor)
                tool["trace"].append([frame,state])
                if state["open"] == "True":
                    break
        finally:
            server.call("end_round")
    finally:
        close(server,owned)
    with path.open("x") as out:
        json.dump(row,out,indent=2)
        out.write("\n")
    review(row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("collect","replay"))
    parser.add_argument("path",type=Path)
    args = parser.parse_args()
    if args.operation == "collect":
        collect(args.path)
    else:
        review(json.loads(args.path.read_text()))
