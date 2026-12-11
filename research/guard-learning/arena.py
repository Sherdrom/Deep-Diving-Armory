"""Run paired post-contact trials on an empty local Dugong dedicated server via MCP stdio."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import subprocess
import time

HERE = Path(__file__).resolve().parent
MOD = HERE.parents[1]
ARMS = ("search", "hold", "return")


class InvalidEpisode(Exception):
    """The native encounter did not satisfy the visibility conditions."""


class MCP:
    def __init__(self, host):
        self.proc = subprocess.Popen(["dotnet", str(host)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     text=True, env={**os.environ, "BAROTRAUMA_GAME_DIR": str(MOD.parent.parent)})
        self.seq = 0
        self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "dda-guard-arena", "version": "1"}})
        self.request("notifications/initialized", {}, notify=True)

    def request(self, method, params, notify=False):
        self.seq += 1
        packet = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            packet["id"] = self.seq
        self.proc.stdin.write(json.dumps(packet) + "\n")
        self.proc.stdin.flush()
        if not notify:
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    raise RuntimeError("BarotraumaMCP stdio host closed the connection")
                reply = json.loads(line)
                if "id" not in reply and "method" in reply:
                    continue
                if reply.get("id") != self.seq or "error" in reply:
                    raise RuntimeError(reply)
                return reply["result"]

    def call(self, name, **arguments):
        result = self.request("tools/call", {"name": name, "arguments": {"target": "server", **arguments}})
        body = result["content"][0]["text"]
        if result.get("isError"):
            raise RuntimeError(f"{name}: {body}")
        return json.loads(body)

    def command(self, command):
        result = self.call("run_console_command", command=command)
        return "\n".join(e["text"] for e in result["entries"] if e["text"] != command)

    def health(self):
        result = self.call("game_status")
        if not result.get("online") or not result.get("health"):
            raise RuntimeError("Cannot reach the dedicated server through the local BarotraumaMCP host.")
        return result["health"]

    def step(self, frames):
        while frames > 0:
            n = min(frames, 60)
            result = self.call("step_frames", frames=n)
            if result.get("frames") != n or not result.get("paused"):
                raise RuntimeError(f"Incomplete step: {result}")
            frames -= n

    def position(self, entity):
        return self.call("inspect_entity", id=entity)[0]["position"]

    def place(self, actor, hull, offset):
        p = self.position(hull)
        self.call("set_character_state", characterId=actor,
                  teleport={"x": p["x"] + offset, "y": p["y"] - 26})

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)

    def wait_empty_lobby(self):
        # Simultaneous cold starts can outlast the host's synchronous 60-second startup call.
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            status = self.call("game_status")
            health = status.get("health")
            if health:
                if health.get("pid") not in status.get("pids", []):
                    raise RuntimeError("Plugin and dedicated executable belong to different instances")
                if health.get("inRound") or health.get("clientCount") != 0:
                    raise RuntimeError("Dedicated test lobby is in use")
                return
            time.sleep(0.5)
        raise RuntimeError(f"Isolated server did not reach its lobby: {status.get('reason')}")

    def recycle(self):
        health = self.health()
        if health.get("inRound") or health.get("clientCount") != 0:
            raise RuntimeError("Can only recycle an empty test server in its lobby.")
        self.call("stop_game")
        self.call("launch_game")
        self.wait_empty_lobby()


def trial(m, seed, arm, model):
    # The three opponents share the same map. Vary approach distance, encounter
    # history and which opening the scripted actor returns through. No route is an input.
    rng = random.Random(seed)
    side = rng.choice((-1, 1))
    route = ("trail", "feint", "wait")[seed % 3]
    home = -side * rng.randint(140, 195)
    start = side * rng.randint(0, 30)
    clue = start + side * (rng.randint(135, 180) if route == "trail" else rng.randint(35, 65))
    reveal = {"trail": clue, "feint": home, "wait": start}[route]
    layout, hiding = 207, 205  # Dugong reactor and oxygen compartment
    h = m.health()
    if h.get("inRound") or h.get("clientCount") != 0:
        raise RuntimeError("Start with an empty dedicated server lobby.")
    m.call("start_sub_test", submarine="Dugong", level_seed=f"dda-nn-{seed}")
    try:
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            # Loading a level can briefly block the game's main thread, so the
            # host may report a health timeout even while the process is alive.
            if (m.call("game_status").get("health") or {}).get("inRound"):
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Round did not start")
        m.command("enablecheats")
        m.call("pause_game", paused=True)
        spawn = m.command("spawnnpc deep_ghost deep_ghost_sniper inside 0 false")
        for _ in range(12):
            m.step(10)
            info = m.command("ddaai")
            match = re.search(r"id=(\d+) N8 ", info)
            if match:
                break
        else:
            raise RuntimeError(f"Missing test guard: {spawn} / {info}")
        guard = int(match[1])
        m.place(guard, layout, home)
        m.step(25)
        p = m.position(guard)
        target = m.call("spawn_character", species="human", team="Team1", x=p["x"] + side * 35, y=p["y"])["id"]
        def stay():
            # Keep the unarmed actor enabled and suspend its autonomous crew AI.
            m.call("control_character", action="aim", characterId=target, aim=p, duration_ms=5000)
        stay()
        def visible():
            return f"visible={target} " in m.command(f"ddaai {guard}")

        def contact():
            for attempt in range(7):
                m.step(8)
                if visible():
                    return
                if attempt in (2, 4):
                    g = m.position(guard)
                    m.call("set_character_state", characterId=target, teleport={"x": g["x"] + 20, "y": g["y"]})
            raise InvalidEpisode("initial contact missing")

        contact()
        if route == "feint":
            m.place(target, hiding, 0)
            m.step(4)
            m.place(target, layout, home + side * 35)
            contact()
        m.place(guard, layout, start)
        m.place(target, layout, start + side * 35)
        m.step(10)
        # Confirm the final sighting before arming. Move the scripted target in short
        # increments so the observer has had the opportunity to face the same direction.
        m.place(target, layout, clue)
        m.step(8)
        if not visible():
            # The guard can be facing the opposite way. Re-establish the clue
            # within its near field, leaving the planned reveal point fixed.
            g = m.position(guard)
            m.call("set_character_state", characterId=target, teleport={"x": g["x"] + side * 35, "y": g["y"]})
            contact()
        stay()
        packed = (" " + model) if arm == "net" else ""
        ack = m.command(f"ddaai trial {guard} {arm}{packed}")
        if f"mode={arm} " not in ack:
            raise RuntimeError(f"Trial mode rejected: {ack}")
        m.step(2)
        m.place(target, hiding, 0)
        m.step(1)
        def status():
            line = m.command(f"ddaai trial {guard}")
            return dict(v.split("=", 1) for v in line.split() if "=" in v)
        before = status()
        if before.get("x", "-") == "-" and not visible():
            m.step(2)
            before = status()
        if before.get("x", "-") == "-" or visible():
            raise InvalidEpisode(f"no isolated decision: {before}")
        decision = re.search(rf"\bid={guard} N8 (\w+) visible=0 ", m.command(f"ddaai {guard}"))
        if not decision:
            raise RuntimeError("Missing native post-contact action.")
        m.step(72)
        if float(status()["reacquired"]) >= 0:
            raise InvalidEpisode("contact before scripted reveal")
        m.place(target, layout, reveal)
        stay()
        a, b = m.position(guard), m.position(target)
        distance = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
        m.step(18)
        reacquired = float(status()["reacquired"])
        seen = False
        if reacquired >= 0:
            # DDA logs its native sighting time to two decimal places. Correlate
            # the first sighting after the loss with the actor, even if it has
            # already moved out of view again at tick 18.
            events = re.findall(r"([0-9.]+) saw (\d+)", m.command(f"ddaai {guard}"))
            first_time = float(before["start"]) + reacquired
            if not any(abs(float(t) - first_time) < 0.006 for t, _ in events):
                raise InvalidEpisode("sighting telemetry unavailable")
            sightings = [float(t) for t, who in events if int(who) == target and float(t) >= first_time - 0.006]
            seen = bool(sightings)
            if seen:
                reacquired = max(0, sightings[0] - float(before["start"]))
        score = 0.6 * seen + 0.4 * max(0.0, 1.0 - distance / 400)
        return {"seed": seed, "route": route, "arm": arm, "choice": before["choice"], "rule": before["rule"],
                "x": [float(v) for v in before["x"].split(",")], "seen": seen,
                "applied": decision[1], "reacquired_after_loss_s": reacquired if seen else None,
                "distance": round(distance, 2), "reward": round(score, 6)}
    finally:
        m.call("end_round")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--host", type=Path, default=MOD.parent / "BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll")
    p.add_argument("--start", type=int, required=True)
    p.add_argument("--count", type=int, required=True)
    p.add_argument("--arms", nargs="+", choices=(*ARMS, "rule", "net"), required=True)
    p.add_argument("--model", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--launch", action="store_true", help="Start the local dedicated test server if it is stopped.")
    p.add_argument("--recycle", type=int, default=0, metavar="EPISODES",
                   help="Restart this empty local test server between batches (0 keeps it running).")
    p.add_argument("--resume", action="store_true", help="Keep every previously recorded arm, including invalid setups.")
    args = p.parse_args()
    if args.count <= 0 or args.recycle < 0 or len(set(args.arms)) != len(args.arms):
        p.error("Use a positive seed count and distinct arms.")
    if ("net" in args.arms) != bool(args.model):
        p.error("Specify --model when evaluating net.")
    if args.out.exists() and not args.resume:
        p.error("Output already exists. Choose a new path or resume the recorded run.")
    model_bytes = args.model.read_bytes() if args.model else None
    model = model_bytes.decode("ascii").strip() if model_bytes is not None else None
    model_id = hashlib.sha256(model_bytes).hexdigest() if model_bytes is not None else None
    seeds = range(args.start, args.start + args.count)
    done = set()
    if args.resume and args.out.exists():
        for line in args.out.read_text().splitlines():
            row = json.loads(line)
            key = (row["seed"], row["arm"])
            if key[0] not in seeds or key[1] not in args.arms or key in done:
                p.error(f"Output has an unexpected or duplicate arm: {key}")
            if key[1] == "net" and row.get("model") != model_id:
                p.error("Output contains episodes from a different model.")
            done.add(key)
    if len(done) == len(seeds) * len(args.arms):
        return
    completed = 0
    launched = False
    m = MCP(args.host)
    try:
        if args.launch:
            status = m.call("game_status")
            if not status.get("running") and not status.get("online"):
                m.call("launch_game", wait_ready_seconds=60)
                launched = True
        with args.out.open("a" if args.resume else "x", buffering=1) as out:
            for seed in seeds:
                arms = list(args.arms)
                random.Random(seed + 1841).shuffle(arms)
                for arm in arms:
                    if (seed, arm) in done:
                        continue
                    if completed and args.recycle and completed % args.recycle == 0:
                        m.recycle()
                    try:
                        row = trial(m, seed, arm, model)
                    except InvalidEpisode as e:
                        row = {"seed": seed, "arm": arm, "invalid": str(e)}
                    if arm == "net":
                        row["model"] = model_id
                    line = json.dumps(row, separators=(",", ":"))
                    print(line, file=out)
                    print(line, flush=True)
                    completed += 1
    finally:
        try:
            if launched:
                health = (m.call("game_status").get("health") or {})
                if health.get("clientCount") == 0 and not health.get("inRound"):
                    m.call("stop_game")
        finally:
            m.close()


if __name__ == "__main__":
    main()
