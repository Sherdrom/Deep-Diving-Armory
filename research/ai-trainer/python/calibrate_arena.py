"""Fit 5v5 self-play simulator combat/movement parameters from real DedicatedServer trajectories."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TRAJ = ROOT / "runs/arena_5v5_trajectories.jsonl"
DEFAULT_OUT = ROOT / "data/arena_calibration.json"
ROLES = ("Assault", "Sniper", "Heavy", "Grenadier", "Medic")


def calibrate(traj_path: Path, out_path: Path, ema: float = 0.5):
    lines = [ln for ln in traj_path.read_text().splitlines() if ln.strip()]
    if not lines:
        raise ValueError(f"No trajectories in {traj_path}")

    dt = 0.5  # ArenaProbe samples every 30 frames (0.5s)
    role_stats = {r: defaultdict(float) for r in ROLES}
    ep_durations, decisive = [], 0
    team0_wins = team1_wins = 0

    for ln in lines:
        ep = json.loads(ln)
        ep_durations.append(float(ep["seconds"]))
        if ep["winner"] == "team0":
            team0_wins += 1
            decisive += 1
        elif ep["winner"] == "team1":
            team1_wins += 1
            decisive += 1

        prev = {}
        last_seen = {}
        for frame in ep["frames"]:
            for u in frame["units"]:
                uid = u["id"]
                role = u["role"] if u["role"] in role_stats else "Assault"
                alive = u["alive"] == "1"
                eng = u["eng"] == "1"
                hp = float(u["hp"])
                ammo = float(u["ammo"])
                hull = u["hull"]
                st = role_stats[role]
                if alive:
                    st["aliveSec"] += dt
                    if eng:
                        st["engSec"] += dt
                if uid in prev:
                    p_alive, p_eng, p_hp, p_ammo, p_hull = prev[uid]
                    if p_alive and alive:
                        if hull != p_hull and hull != "0" and p_hull != "0":
                            st["roomChanges"] += 1.0
                        if p_eng or eng:
                            st["hpLost"] += max(0.0, p_hp - hp)
                            st["ammoUsed"] += max(0.0, p_ammo - ammo)
                            st["combatPairs"] += dt
                    elif p_alive and not alive:
                        st["deaths"] += 1.0
                        st["hpLost"] += p_hp
                        st["combatPairs"] += dt
                prev[uid] = (alive, eng, hp, ammo, hull)
                last_seen[uid] = (role, alive)
        for role, alive in last_seen.values():
            role_stats[role]["totalUnits"] += 1.0
            if alive:
                role_stats[role]["survivedUnits"] += 1.0

    roles_out = {}
    for r in ROLES:
        st = role_stats[r]
        alive_sec = max(1.0, st["aliveSec"])
        combat_sec = max(1.0, st["combatPairs"])
        units = max(1.0, st["totalUnits"])
        roles_out[r] = dict(
            units=int(st["totalUnits"]),
            survivalRate=round(st["survivedUnits"] / units, 4),
            hopsPerSec=round(max(0.05, min(0.80, st["roomChanges"] / alive_sec)), 4),
            engageFrac=round(st["engSec"] / alive_sec, 4),
            hpDrainPerEngSec=round(max(0.04, min(0.55, st["hpLost"] / combat_sec)), 4),
            ammoBurnPerEngSec=round(max(0.01, min(0.25, st["ammoUsed"] / combat_sec)), 4),
        )

    fresh = dict(
        episodes=len(lines),
        decisiveRate=round(decisive / len(lines), 4),
        team0WinRate=round(team0_wins / len(lines), 4),
        team1WinRate=round(team1_wins / len(lines), 4),
        meanSeconds=round(sum(ep_durations) / len(ep_durations), 2),
        roles=roles_out,
    )

    if out_path.is_file() and 0.0 < ema < 1.0:
        old = json.loads(out_path.read_text())
        for r in ROLES:
            if r in old.get("roles", {}):
                for k in ("hopsPerSec", "hpDrainPerEngSec", "ammoBurnPerEngSec"):
                    roles_out[r][k] = round(ema * roles_out[r][k] + (1.0 - ema) * old["roles"][r][k], 4)
        fresh["totalCalibratedEpisodes"] = old.get("totalCalibratedEpisodes", old.get("episodes", 0)) + len(lines)
    else:
        fresh["totalCalibratedEpisodes"] = len(lines)

    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(fresh, indent=2) + "\n")
    return fresh


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--traj", type=Path, default=DEFAULT_TRAJ)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--ema", type=float, default=1.0, help="1.0 overwrites, <1 blends with existing calibration")
    args = p.parse_args()
    res = calibrate(args.traj, args.out, args.ema)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
