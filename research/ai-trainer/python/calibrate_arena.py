"""Fit 5v5 self-play simulator combat/movement & topology-bucketed parameters from real DedicatedServer trajectories."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from guard_runtime import DAMAGE_MODEL
from sim_env import Layout, library
from maps import build

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TRAJ = ROOT / "runs/arena_5v5_trajectories.jsonl"
DEFAULT_OUT = ROOT / "data/arena_calibration.json"
ROLES = ("Assault", "Sniper", "Heavy", "Grenadier", "Medic")


def _load_layout_index():
    """Only training ships may contribute to fitted parameters."""
    by_name = {}
    for m in library("train"):
        id_map = {str(hid): idx for idx, hid in enumerate(m.ids)}
        info = (m, id_map)
        by_name[m.name] = info
        by_name[m.ship] = info
    return by_name


def opening_layout(job, opening):
    """Match HunterPatrol's per-submarine graph. Never add a node from a later frame."""
    ship = ROOT.parents[1] / "sub" / (job["map"] + ".sub")
    return next(Layout(row) for row in build(ship, opening)
                if job["home"] in row["ids"] and job["target"] in row["ids"])


def hull_samples(ep, ids):
    """Keep raw off-graph counts, with separate reasons for known transitions."""
    counts = dict(aliveSamples=0, outsideLayoutSamples=0, noHullSamples=0,
                  externalHullSamples=0, nonPathSamples=0, unknownHullSamples=0)
    physical = {h["id"] for h in (ep.get("opening") or {}).get("hulls", [])}
    graph = set(ids)
    for frame in ep["frames"]:
        observed = {str(x["id"]): x for x in frame.get("observations", [])}
        for unit in frame["units"]:
            if unit["alive"] != "1":
                continue
            counts["aliveSamples"] += 1
            hull = int(unit["hull"])
            info = observed.get(str(unit["id"]))
            if info and info["hull"] != hull:
                raise ValueError("inconsistent hull observation")
            if hull in graph:
                continue
            counts["outsideLayoutSamples"] += 1
            if not hull:
                counts["noHullSamples"] += 1
            elif info and info["scope"] == "external":
                counts["externalHullSamples"] += 1
            elif hull in physical:
                counts["nonPathSamples"] += 1
            else:
                counts["unknownHullSamples"] += 1
    return counts


def round_drops(ep):
    """Minimum expenditure on the opening guns. A reload inside one sample may hide shots."""
    units = (ep.get("opening") or {}).get("units", [])
    if not units or not ep["frames"] or not all("firearms" in u for u in units):
        return None
    previous = [[g["rounds"] for g in u["firearms"]] for u in units]
    fired = 0
    for frame in ep["frames"]:
        if "rounds" not in frame:
            return None
        for before, after in zip(previous, frame["rounds"], strict=True):
            fired += sum(max(0, a - b) for a, b in zip(before, after, strict=True))
        previous = frame["rounds"]
    return fired


def calibrate(traj_paths, out_path: Path, ema: float = 0.5, paired=None):
    if isinstance(traj_paths, Path):
        traj_paths = [traj_paths]
    lines = []
    for p in traj_paths:
        if p.is_file():
            lines.extend(ln for ln in p.read_text().splitlines() if ln.strip())
    if not lines:
        raise ValueError(f"No trajectories in {traj_paths}")

    dt = 0.5  # ArenaProbe samples every 30 frames (0.5s)
    layouts = _load_layout_index()
    role_stats = {r: defaultdict(float) for r in ROLES}
    topo = defaultdict(float, outsideLayoutSamples=0)
    ep_durations, decisive = [], 0
    team0_wins = team1_wins = 0
    hp_lost = hp_recovered = 0.
    hits = contact_steps = contact_moves = 0
    round_count = round_contact = 0

    for ln in lines:
        ep = json.loads(ln)
        drops = round_drops(ep)
        if drops is not None:
            round_count += drops
        ep_durations.append(float(ep["seconds"]))
        if ep["winner"] == "team0":
            team0_wins += 1
            decisive += 1
        elif ep["winner"] == "team1":
            team1_wins += 1
            decisive += 1

        ship = ep.get("job", {}).get("map")
        layout_info = layouts.get(ship)
        if layout_info is None and (ship or out_path.resolve() == DEFAULT_OUT.resolve()):
            raise ValueError(f"calibration requires a known training ship, got {ship!r}")
        opening = ep.get("opening") or {}
        if layout_info and "hulls" in opening:
            m = opening_layout(ep["job"], opening)
            layout_info = m, {str(hid): idx for idx, hid in enumerate(m.ids)}
        if layout_info:
            for key, count in hull_samples(ep, layout_info[0].ids).items():
                topo[key] += count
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
                hull = str(u["hull"])
                st = role_stats[role]
                # A gap, docked sub or room without a path node is not a patrol move.
                if layout_info and hull not in layout_info[1]:
                    hull = "0"
                if alive:
                    st["aliveSec"] += dt
                    if eng:
                        st["engSec"] += dt
                        if drops is not None:
                            round_contact += dt
                if uid in prev:
                    p_alive, p_eng, p_hp, p_ammo, p_hull, stay_sec = prev[uid]
                    if p_alive:
                        # A downed unit no longer contributes effective HP, even if
                        # the engine still reports positive vitality for it.
                        delta = p_hp - (hp if alive else 0.)
                        hits += int(delta > 0.)
                        if p_eng and alive and p_hull != "0" and hull != "0":
                            contact_steps += 1
                            contact_moves += int(hull != p_hull)
                        hp_lost += max(0., delta)
                        hp_recovered += max(0., -delta)
                    if p_alive and alive:
                        moved = hull != p_hull and hull != "0" and p_hull != "0"
                        if moved:
                            st["roomChanges"] += 1.0
                            if layout_info is not None:
                                m, id_map = layout_info
                                i0, i1 = id_map.get(p_hull), id_map.get(hull)
                                if i0 is not None and i1 is not None and m.adj[i0, i1] > 0:
                                    is_vert = bool(m.vertical[i0, i1])
                                    key = "vert" if is_vert else "horiz"
                                    topo[f"{key}Moves"] += 1.0
                                    topo[f"{key}StaySec"] += min(stay_sec, 12.0)
                        if p_eng or eng:
                            hp_loss = max(0.0, p_hp - hp)
                            st["hpLost"] += hp_loss
                            st["ammoUsed"] += max(0.0, p_ammo - ammo)
                            st["combatPairs"] += dt
                            if layout_info is not None:
                                m, id_map = layout_info
                                idx = id_map.get(hull)
                                if idx is not None:
                                    wb = "wide" if bool(m.wide[idx]) else "narrow"
                                    topo[f"{wb}HpLost"] += hp_loss
                                    topo[f"{wb}CombatSec"] += dt
                                    hb = "hub" if len(m.links[idx]) >= 3 else "choke"
                                    topo[f"{hb}HpLost"] += hp_loss
                                    topo[f"{hb}CombatSec"] += dt
                        stay_sec = dt if moved else (stay_sec + dt)
                    elif p_alive and not alive:
                        st["deaths"] += 1.0
                        st["hpLost"] += p_hp
                        st["combatPairs"] += dt
                        if layout_info is not None:
                            m, id_map = layout_info
                            idx = id_map.get(p_hull)
                            if idx is not None:
                                wb = "wide" if bool(m.wide[idx]) else "narrow"
                                topo[f"{wb}HpLost"] += p_hp
                                topo[f"{wb}CombatSec"] += dt
                                hb = "hub" if len(m.links[idx]) >= 3 else "choke"
                                topo[f"{hb}HpLost"] += p_hp
                                topo[f"{hb}CombatSec"] += dt
                        stay_sec = dt
                    prev[uid] = (alive, eng, hp, ammo, hull, stay_sec)
                else:
                    prev[uid] = (alive, eng, hp, ammo, hull, dt)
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

    h_rate = topo["horizMoves"] / max(1.0, topo["horizStaySec"]) if topo["horizMoves"] >= 5 else 0.30
    v_rate = topo["vertMoves"] / max(1.0, topo["vertStaySec"]) if topo["vertMoves"] >= 5 else 0.21
    wide_drain = topo["wideHpLost"] / max(1.0, topo["wideCombatSec"]) if topo["wideCombatSec"] >= 10 else 0.14
    narrow_drain = topo["narrowHpLost"] / max(1.0, topo["narrowCombatSec"]) if topo["narrowCombatSec"] >= 10 else 0.17
    choke_drain = topo["chokeHpLost"] / max(1.0, topo["chokeCombatSec"]) if topo["chokeCombatSec"] >= 10 else 0.15
    hub_drain = topo["hubHpLost"] / max(1.0, topo["hubCombatSec"]) if topo["hubCombatSec"] >= 10 else 0.16

    narrow_mult = narrow_drain / max(1e-5, wide_drain) if wide_drain > 1e-5 and narrow_drain > 1e-5 else 1.0
    hub_mult = hub_drain / max(1e-5, choke_drain) if choke_drain > 1e-5 and hub_drain > 1e-5 else 1.0

    topo_out = dict(
        **{k: int(v) for k, v in topo.items() if k.endswith("Samples")},
        horizMoves=int(topo["horizMoves"]),
        vertMoves=int(topo["vertMoves"]),
        verticalSpeedRatio=round(max(0.55, min(1.05, v_rate / max(0.05, h_rate))), 4),
        wideHpDrainPerEngSec=round(max(0.01, min(0.55, wide_drain)), 4),
        narrowHpDrainPerEngSec=round(max(0.01, min(0.55, narrow_drain)), 4),
        narrowDmgMult=round(max(0.80, min(1.40, narrow_mult)), 4),
        chokeHpDrainPerEngSec=round(max(0.01, min(0.55, choke_drain)), 4),
        hubHpDrainPerEngSec=round(max(0.01, min(0.55, hub_drain)), 4),
        hubDmgMult=round(max(0.80, min(1.40, hub_mult)), 4),
    )

    fresh = dict(
        damageModel=DAMAGE_MODEL,
        episodes=len(lines),
        decisiveRate=round(decisive / len(lines), 4),
        team0WinRate=round(team0_wins / len(lines), 4),
        team1WinRate=round(team1_wins / len(lines), 4),
        meanSeconds=round(sum(ep_durations) / len(ep_durations), 2),
        roles=roles_out,
        topology=topo_out,
    )

    # The arena sums damage over firing actors. Scale per visible-contact
    # actor-second, not per episode or per winning team.
    engaged = sum(st["engSec"] for st in role_stats.values())
    resting = sum(st["aliveSec"] for st in role_stats.values()) - engaged
    if engaged > 0 and hp_lost > 0:
        fresh["damagePerContactSecond"] = round(hp_lost / engaged, 6)
        fresh["hitsPerContactSecond"] = round(hits / engaged, 6)
    if round_contact and round_count:
        fresh["roundsPerContactSecond"] = round(round_count / round_contact, 6)
    if contact_steps:
        fresh["movesPerContactSecond"] = round(contact_moves / (contact_steps * dt), 6)
    if resting > 0:
        fresh["recoveryPerRestSecond"] = round(hp_recovered / resting, 6)

    # Estimate residual loss per contact only on matching training starts and damage models.
    if paired is not None:
        baseline = json.loads(paired.read_bytes())
        if baseline.get("damageModel") != DAMAGE_MODEL:
            raise ValueError("paired report uses a different damage model")
        jobs = [json.loads(line)["job"] for line in lines]
        expected = sorted((j["map"], j["seed"], j["home"], j["target"], j.get("tier", 7)) for j in jobs)
        actual = sorted((r["map"], r["seed"], r["home"], r["entry"], r.get("tier", 7)) for r in baseline["rows"])
        if expected != actual or not {j["map"] for j in jobs} <= {m.ship for m in library("train")}:
            raise ValueError("calibration requires matching training starts")
        sim_loss = sum(r["hpLost"] for r in baseline["rows"])
        sim_contact = sum(r["contactSeconds"] for r in baseline["rows"])
        if min(sim_loss, sim_contact, engaged, hp_lost) <= 0.:
            raise ValueError("no measurable contact for calibration")
        fresh["weaponScale"] = round(baseline["weaponScale"] * (hp_lost / engaged) / (sim_loss / sim_contact), 6)

    if out_path.is_file() and 0.0 < ema < 1.0:
        old = json.loads(out_path.read_text())
        if paired is None and old.get("damageModel") == DAMAGE_MODEL and "weaponScale" in old:
            fresh["weaponScale"] = old["weaponScale"]
        for key in ("damagePerContactSecond", "recoveryPerRestSecond",
                    "hitsPerContactSecond", "movesPerContactSecond", "roundsPerContactSecond"):
            if key in old:
                fresh[key] = round(ema * fresh.get(key, old[key]) + (1. - ema) * old[key], 6)
        for r in ROLES:
            if r in old.get("roles", {}):
                for k in ("hopsPerSec", "hpDrainPerEngSec", "ammoBurnPerEngSec"):
                    roles_out[r][k] = round(ema * roles_out[r][k] + (1.0 - ema) * old["roles"][r][k], 4)
        if "topology" in old:
            for k in ("verticalSpeedRatio", "wideHpDrainPerEngSec", "narrowHpDrainPerEngSec", "narrowDmgMult",
                      "chokeHpDrainPerEngSec", "hubHpDrainPerEngSec", "hubDmgMult"):
                if k in old["topology"]:
                    topo_out[k] = round(ema * topo_out[k] + (1.0 - ema) * old["topology"][k], 4)
        fresh["totalCalibratedEpisodes"] = old.get("totalCalibratedEpisodes", old.get("episodes", 0)) + len(lines)
    else:
        fresh["totalCalibratedEpisodes"] = len(lines)

    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(fresh, indent=2) + "\n")
    return fresh


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--traj", type=Path, nargs="+", default=[DEFAULT_TRAJ])
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--ema", type=float, default=1.0, help="1.0 overwrites, <1 blends with existing calibration")
    p.add_argument("--paired", type=Path, help="optional verify_sim --arena report on the same training starts")
    args = p.parse_args()
    res = calibrate(args.traj, args.out, args.ema, paired=args.paired)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
