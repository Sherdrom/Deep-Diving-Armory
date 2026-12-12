"""Paired post-hoc diagnostic on authored hulls 158 and 486, independent of model evaluation."""
import argparse
from functools import partial
import hashlib
import json
from pathlib import Path
import platform
import random

from patrol.route_native import HERE, MOD, TrialServer, close, episode


def set_door(server, fixture, *, opened):
    if (fixture["layout"], fixture["home"], fixture["target"]) != ("deep_close_combat_4", 158, 486):
        raise ValueError("Unexpected diagnostic fixture")
    state = server.call("set_component_field", entityId=122, component="Door", field="IsOpen", value=opened)
    if state["oldValue"] is not False or state["newValue"] != opened:
        raise RuntimeError(f"Unexpected fixture door state: {state}")
    return state


def run(output):
    model_bytes = (HERE / "squad-v8.json").read_bytes()
    model = json.loads(model_bytes)
    target = {"Darwin": "Mac", "Linux": "Linux", "Windows": "Windows"}[platform.system()]
    dll = MOD / "bin" / target / "Server" / "Deep-Diving-ArmoryServer.dll"
    build = hashlib.sha256(dll.read_bytes()).hexdigest()
    server = TrialServer(MOD.parent / "BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    owned = False
    try:
        if server.call("game_status").get("running"):
            raise RuntimeError("Diagnostic requires its own empty dedicated server")
        with output.open("x") as out:
            server.call("launch_game", wait_ready_seconds=60)
            owned = True
            for i, seed in enumerate((5278, 5286, 5302, 5318)):
                if i == 3:
                    server.recycle()
                states = [False, True]
                random.Random(7102 + seed).shuffle(states)
                for opened in states:
                    row = episode(server, seed, "squad", True, model, partial(set_door, opened=opened))
                    row.update(build=build, squadModel=hashlib.sha256(model_bytes).hexdigest())
                    print(json.dumps(row, separators=(",", ":")), file=out, flush=True)
                    print(seed, opened, row["at90"]["win"], flush=True)
    finally:
        close(server, owned)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    run(parser.parse_args().out)
