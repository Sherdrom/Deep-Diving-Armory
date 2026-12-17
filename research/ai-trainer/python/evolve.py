"""Stage 3: Closed-Loop Self-Play Evolution Orchestrator.

Runs N generations of:
  1. Calibrated 5v5 Self-Play PPO + PFSP + Full-League Anti-Forgetting Gate + Elo (selfplay_train.py)
  2. Live Barotrauma 5v5 DedicatedServer Final Gate via hot-reload (eval_arena.py, zero DLL rebuild)
  3. Live trajectory EMA calibration feedback into data/arena_calibration.json (calibrate_arena.py)
  4. Automatic rollback if live server gate regresses or yields safety faults
  5. Optional --deploy: promote winning champions into EnemyAI/Weights/, run GuardPolicy.Tests, rebuild 6 Release DLLs
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from graph_torch import Policy
from ppo_train import save
from selfplay_train import LEAGUE, WEIGHTS, ensure_league, save_manifest, train_generation
from sim_env import DATA, ROOT

MOD_ROOT = ROOT.parents[1]
RUNS = ROOT / "runs"
EVAL_ARENA = ROOT / "native/eval_arena.py"
CALIBRATE = ROOT / "python/calibrate_arena.py"
CAL_OUT = DATA / "arena_calibration.json"
EVO_LOG = LEAGUE / "evolution_log.jsonl"


def _ensure_v4_file(src: Path, tag: str) -> Path:
    raw = src.read_bytes()
    if json.loads(raw).get("schema") == "patrol-graph/4":
        return src
    RUNS.mkdir(exist_ok=True)
    dst = RUNS / f"_staged_v4_{tag}.json"
    save(Policy.load_or_expand(raw), dst, Policy)
    return dst


def run_live_server_gate(gen: int, manifest: dict, args) -> dict:
    """Hot-reload current league champions into live 5v5 Barotrauma DedicatedServer workers."""
    c_def = next(d for d in manifest["defenders"] if d["id"] == manifest["championDef"])
    c_atk = next(a for a in manifest["attackers"] if a["id"] == manifest["championAtk"])
    c_def_g1 = _ensure_v4_file(LEAGUE / c_def["g1"], f"def_{gen}")
    c_atk_g1 = _ensure_v4_file(LEAGUE / c_atk["g1"], f"atk_{gen}")
    c_g2 = LEAGUE / manifest["championG2"]
    c_tac = LEAGUE / manifest["championTactics"]
    c_cmb = LEAGUE / manifest["championCombat"]
    out_json = RUNS / f"arena_5v5_gen{gen}.json"
    traj_out = RUNS / f"arena_5v5_gen{gen}_trajectories.jsonl"
    cmd = [
        sys.executable, str(EVAL_ARENA),
        "--mode", "both",
        "--workers", str(args.workers),
        "--team0-g1", str(c_def_g1),
        "--team0-cmd", str(LEAGUE / c_def["cmd"]),
        "--team0-g2", str(c_g2),
        "--team0-combat", str(c_cmb),
        "--team0-tactics", str(c_tac),
        "--team1-g1", str(c_atk_g1),
        "--team1-g2", str(c_g2),
        "--team1-combat", str(c_cmb),
        "--team1-tactics", str(c_tac),
        "--out", str(out_json),
        "--traj-out", str(traj_out),
    ]
    if args.server_seeds:
        cmd += ["--seeds", *[str(s) for s in args.server_seeds]]
    print(f"\n[Evolve Gen {gen}] Running live 5v5 DedicatedServer gate ({c_def['id']} vs {c_atk['id']})...", flush=True)
    subprocess.run(cmd, check=True)
    data = json.loads(out_json.read_text())

    # Feed live trajectories back into simulator calibration (EMA=0.5)
    if traj_out.is_file() and traj_out.stat().st_size > 0:
        cal_proc = subprocess.run(
            [sys.executable, str(CALIBRATE), "--traj", str(traj_out), "--out", str(CAL_OUT), "--ema", "0.5"],
            capture_output=True, text=True, check=True,
        )
        cal_info = json.loads(cal_proc.stdout)
        print(f"[Evolve Gen {gen}] Calibration EMA updated: totalEpisodes={cal_info.get('totalCalibratedEpisodes')} meanSec={cal_info.get('meanSeconds')}", flush=True)

    mirror = data["summary"].get("mirror", {})
    vs_rule = data["summary"].get("vs-rule", {})
    safety_faults = int(mirror.get("safetyYield", 0)) + int(vs_rule.get("safetyYield", 0))
    # Final live-server sanity gate: zero safety faults and neural defender must not lose to rule attacker
    passed = (safety_faults == 0) and (vs_rule.get("team0Wins", 0) >= vs_rule.get("team1Wins", 0))
    return dict(
        passed=passed,
        safetyFaults=safety_faults,
        wallSeconds=round(float(data.get("wall", 0.0)), 2),
        mirror=dict(
            t0=mirror.get("team0Wins", 0), t1=mirror.get("team1Wins", 0), to=mirror.get("timeouts", 0),
            meanSec=round(float(mirror.get("meanSeconds", 0.0)), 1),
            alive0=round(float(mirror.get("meanAlive0", 0.0)), 2),
            alive1=round(float(mirror.get("meanAlive1", 0.0)), 2),
        ),
        vsRule=dict(
            t0=vs_rule.get("team0Wins", 0), t1=vs_rule.get("team1Wins", 0), to=vs_rule.get("timeouts", 0),
            meanSec=round(float(vs_rule.get("meanSeconds", 0.0)), 1),
        ),
        report=str(out_json),
        traj=str(traj_out),
    )


def deploy_champions(manifest: dict):
    """Copy league champions (G1 + Cmd + G2 + CombatHead + tactics.json) into EnemyAI/Weights/, run GuardPolicy.Tests, rebuild 6 DLLs."""
    c_def = next(d for d in manifest["defenders"] if d["id"] == manifest["championDef"])
    c_atk = next(a for a in manifest["attackers"] if a["id"] == manifest["championAtk"])
    print(f"\n[Deploy] Promoting {c_def['id']} + {c_atk['id']} + {manifest['championG2']} + {manifest['championCombat']} + {manifest['championTactics']} -> {WEIGHTS}", flush=True)
    (WEIGHTS / "sector_g1_model.json").write_bytes(_ensure_v4_file(LEAGUE / c_def["g1"], "deploy_def").read_bytes())
    (WEIGHTS / "sector_cmd.json").write_bytes((LEAGUE / c_def["cmd"]).read_bytes())
    (WEIGHTS / "g1_model.json").write_bytes(_ensure_v4_file(LEAGUE / c_atk["g1"], "deploy_atk").read_bytes())
    (WEIGHTS / "g2_model.json").write_bytes((LEAGUE / manifest["championG2"]).read_bytes())
    (WEIGHTS / "combat_model.json").write_bytes((LEAGUE / manifest["championCombat"]).read_bytes())
    (WEIGHTS / "tactics.json").write_bytes((LEAGUE / manifest["championTactics"]).read_bytes())

    env_test = dict(os.environ, DOTNET_ROLL_FORWARD="Major")
    print("[Deploy] Running GuardPolicy.Tests (Release)...", flush=True)
    subprocess.run(
        ["dotnet", "run", "--project", str(MOD_ROOT / ".UnitTests/CSharp/GuardPolicy/GuardPolicy.Tests.csproj"), "-c", "Release"],
        cwd=MOD_ROOT, env=env_test, check=True,
    )
    print("[Deploy] Building 6-platform Release DLLs via ./.Tools/build-csharp.sh...", flush=True)
    subprocess.run(["bash", str(MOD_ROOT / ".Tools/build-csharp.sh")], cwd=MOD_ROOT, check=True)
    print(f"[Deploy] Done! Deployed {c_def['id']} (Elo {c_def['elo']}) & {c_atk['id']} (Elo {c_atk['elo']}).", flush=True)


def main():
    p = argparse.ArgumentParser(description="Closed-loop self-play evolution orchestrator (Stage 3)")
    p.add_argument("--generations", type=int, default=1)
    p.add_argument("--rounds", type=int, default=32)
    p.add_argument("--warmup", type=int, default=4)
    p.add_argument("--batch", type=int, default=48)
    p.add_argument("--lr", type=float, default=3.5e-4)
    p.add_argument("--anchor", type=float, default=0.12)
    p.add_argument("--max-regression", type=float, default=0.05)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--seed", type=int, default=5301)
    p.add_argument("--server-seeds", nargs="+", type=int, default=[27255, 27256])
    p.add_argument("--always-eval-server", action="store_true", help="Run live 5v5 server gate even if sim did not promote")
    p.add_argument("--skip-server", action="store_true", help="Skip live 5v5 DedicatedServer gate (sim-only dry run)")
    p.add_argument("--deploy", action="store_true", help="Deploy final champions to Weights/, run unit tests, rebuild 6 DLLs")
    args = p.parse_args()

    t_all = perf_counter()
    for step in range(args.generations):
        manifest_before = ensure_league()
        prev_def = manifest_before["championDef"]
        prev_def_cmd = next(d for d in manifest_before["defenders"] if d["id"] == prev_def)["cmd"]
        prev_atk = manifest_before["championAtk"]
        prev_g2 = manifest_before["championG2"]
        prev_tac = manifest_before["championTactics"]
        prev_cmb = manifest_before["championCombat"]

        train_ns = argparse.Namespace(
            rounds=args.rounds, warmup=args.warmup, batch=args.batch,
            lr=args.lr, anchor=args.anchor, max_regression=args.max_regression,
            train_g2=True, evolve_tactics=True, train_combat=True,
            threads=args.threads, seed=args.seed + 100 * step, promote=True,
        )
        sim_report = train_generation(train_ns)
        gen = sim_report["gen"]
        manifest_after = ensure_league()

        promoted_any = bool(sim_report["promotedDef"] or sim_report["promotedAtk"] or
                            sim_report.get("promotedCmd") or sim_report.get("promotedG2") or
                            sim_report.get("promotedTactics") or sim_report.get("promotedCombat"))
        server_gate = None
        rolled_back = False

        if not args.skip_server and (promoted_any or args.always_eval_server):
            server_gate = run_live_server_gate(gen, manifest_after, args)
            if not server_gate["passed"] and promoted_any:
                print(f"[Evolve Gen {gen}] Live server gate FAILED — rolling back champions to {prev_def} / {prev_atk} / {prev_g2} / {prev_cmb} / {prev_tac}!", flush=True)
                manifest_after["championDef"] = prev_def
                next(d for d in manifest_after["defenders"] if d["id"] == prev_def)["cmd"] = prev_def_cmd
                manifest_after["championAtk"] = prev_atk
                manifest_after["championG2"] = prev_g2
                manifest_after["championCombat"] = prev_cmb
                manifest_after["championTactics"] = prev_tac
                save_manifest(manifest_after)
                rolled_back = True

        entry = dict(
            gen=gen,
            promotedDef=sim_report["promotedDef"],
            promotedAtk=sim_report["promotedAtk"],
            rolledBack=rolled_back,
            championDef=manifest_after["championDef"],
            championAtk=manifest_after["championAtk"],
            defComposite=round(sim_report["defender"]["cand"]["composite"], 4),
            defWorstReg=round(sim_report["defender"]["cand"]["worstRegression"], 4),
            atkComposite=round(sim_report["attacker"]["cand"]["composite"], 4),
            atkWorstReg=round(sim_report["attacker"]["cand"]["worstRegression"], 4),
            elo=sim_report["elo"],
            serverGate=server_gate,
        )
        with EVO_LOG.open("a") as f:
            f.write(json.dumps(entry) + "\n")

        print(f"\n=== EVOLVE GEN {gen} COMPLETE (rolledBack={rolled_back}) ===", flush=True)
        print(f"  Champions : Def={entry['championDef']} | Atk={entry['championAtk']}", flush=True)
        print(f"  League Elo: Def={entry['elo']['defenders']} | Atk={entry['elo']['attackers']}", flush=True)
        if server_gate:
            print(f"  Live 5v5  : passed={server_gate['passed']} mirror={server_gate['mirror']} vsRule={server_gate['vsRule']}", flush=True)

    final_manifest = ensure_league()
    if args.deploy:
        deploy_champions(final_manifest)
    print(f"\n[Evolve] Finished {args.generations} generation(s) in {perf_counter() - t_all:.1f}s.", flush=True)


if __name__ == "__main__":
    main()
