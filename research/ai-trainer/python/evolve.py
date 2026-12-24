"""Stage 3: Closed-Loop Self-Play Evolution Orchestrator.

Runs N generations of:
  1. Calibrated 5v5 Self-Play PPO + PFSP + Full-League Anti-Forgetting Gate + Elo (selfplay_train.py)
  2. Live Barotrauma 5v5 DedicatedServer Final Gate via hot-reload (eval_arena.py, zero DLL rebuild)
  3. After acceptance, calibrate on separate training starts.
  4. Publish league changes and calibration together, or discard the staged proposal.
  5. Optional --deploy: promote winning champions into EnemyAI/Weights/, run GuardPolicy.Tests, rebuild 6 Release DLLs
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from copy import deepcopy
from pathlib import Path
from time import perf_counter

from graph_torch import Policy
from ppo_train import save
from selfplay_train import DEFAULT_EVAL_WORKERS, LEAGUE, WEIGHTS, ensure_league, sha256_file, train_generation
from calibrate_arena import calibrate
from sim_env import DATA, ROOT, library

MOD_ROOT = ROOT.parents[1]
RUNS = ROOT / "runs"
EVAL_ARENA = ROOT / "native/eval_arena.py"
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


GATE_MAPS = ("deep_close_combat_4", "deep_frozen_armory", "deep_meet_on_the_battleground")
ARMS = ("parent", "defender", "attacker", "mirror", "parent-rule", "vs-rule")
PROMOTIONS = ("promotedDef", "promotedAtk", "promotedCmd", "promotedG2", "promotedTactics", "promotedCombat")


def stack_files(manifest, staged=None):
    d = next(x for x in manifest["defenders"] if x["id"] == manifest["championDef"])
    a = next(x for x in manifest["attackers"] if x["id"] == manifest["championAtk"])
    def resolve(name):
        return staged / name if staged and (staged / name).exists() else LEAGUE / name
    files = dict(t0_g1=resolve(d["g1"]), t0_cmd=resolve(d["cmd"]), t1_g1=resolve(a["g1"]))
    for side in ("t0", "t1"):
        for suffix, key in (("g2", "championG2"), ("cmb", "championCombat"), ("tac", "championTactics")):
            files[f"{side}_{suffix}"] = resolve(manifest[key])
        key = f"{side}_g1"
        files[key] = _ensure_v4_file(files[key], sha256_file(files[key]))
    return files


def check_assignments(job):
    # The worker rewrites all hot-loaded paths to files in its private weights folder.
    old = {"parent": (0, 1), "mirror": (), "defender": (1,), "attacker": (0,),
           "parent-rule": (0, 1), "vs-rule": (1,)}[job["arm"]]
    for side in (0, 1):
        prefix = "old_" if side in old else ""
        for field, tag in (("G1", "g1"), ("Cmd", "cmd"), ("G2", "g2"), ("Combat", "cmb"), ("Tactics", "tac")):
            if side == 1 and field == "Cmd":
                continue
            value = job[f"team{side}{field}"]
            if side == 1 and not job["team1Neural"] and field != "Tactics":
                if value is not None:
                    raise ValueError("unexpected rule weights")
                continue
            if not value or Path(value).stem != f"{prefix}t{side}_{tag}":
                raise ValueError("incorrect native weight assignment")


def candidate_actions(rows):
    """Count only challenger-controlled actors, excluding the fixed opponent in mixed arms."""
    keys = ("combatDec", "switchDec", "reloadDec", "meleeDec", "combatFrag", "combatSmoke",
            "switchDone", "reloadDone", "meleeDone", "throwDone")
    totals = Counter()
    for row in rows:
        for side in (0, 1):
            if Path(row["job"][f"team{side}Combat"] or "").stem != f"t{side}_cmb":
                continue
            telemetry = row[f"neural{side}"]
            if any(k not in telemetry for k in keys):
                return None  # Older DLLs have no execution counters.
            totals.update({k: int(telemetry[k]) for k in keys})
            optional = ("switchAbort", "meleeAbort", "nativeSwaps", "nativeReloads", "nativeSwings")
            totals.update({k: int(telemetry[k]) for k in optional if k in telemetry})
    return dict(totals) if totals else None


def native_verdict(data, max_regression=.05, max_timeout_rate=.5):
    """Require a complete paired experiment. Recompute outcomes from the actual jobs."""
    starts = {(m, seed) for m in data["maps"] for seed in data["seeds"]}
    if not starts or len(starts) != len(data["maps"]) * len(data["seeds"]):
        raise ValueError("empty or duplicate starts")
    jobs = {arm: {} for arm in ARMS}
    for row in data["rows"]:
        j = row["job"]
        arm, key = j["arm"], (j["map"], j["seed"])
        if arm not in jobs or key not in starts or key in jobs[arm] or row["winner"] not in ("team0", "team1", "timeout"):
            raise ValueError("unexpected, duplicate or invalid native result")
        if not j["team0Neural"] or j["team1Neural"] != (not arm.endswith("rule")):
            raise ValueError("invalid neural team settings")
        check_assignments(j)
        jobs[arm][key] = row
    if any(set(rows) != starts for rows in jobs.values()) or data["games"] != len(data["rows"]):
        raise ValueError("incomplete native gate")
    reasons, stats = [], {}
    faults = 0
    for arm, rows in jobs.items():
        counts = Counter(row["winner"] for row in rows.values())
        for key, row in rows.items():
            parent = jobs["parent"][key]["job"]
            if any(row["job"][k] != parent[k] for k in
                   ("home", "target", "tier", "side", "team0Faction", "team1Faction", "maxFrames")):
                raise ValueError("mismatched native starts")
            for side in ("neural0", "neural1"):
                faults += int(row[side]["sameFrameSafetyYield"])
        for side in ("neural0", "neural1"):
            if side == "neural1" and arm.endswith("rule"):
                continue
            if not any(int(row[side]["inferences"]) > 0 for row in rows.values()):
                reasons.append(f"{arm}.{side}.inactive")
        stats[arm] = dict(t0=counts["team0"], t1=counts["team1"], to=counts["timeout"],
                          meanSec=round(sum(r["seconds"] for r in rows.values()) / len(rows), 2))
        if arm not in ("parent", "parent-rule") and (
                counts["timeout"] == len(rows) or counts["timeout"] / len(rows) > max_timeout_rate):
            reasons.append(f"{arm}.timeouts")
    if faults:
        reasons.append("safetyYield")
    allowed = len(starts) * max_regression
    for arm, side, parent in (("defender", "t0", "parent"), ("attacker", "t1", "parent"),
                              ("vs-rule", "t0", "parent-rule")):
        if stats[arm][side] + allowed < stats[parent][side]:
            reasons.append(f"{arm}.regression")
    if stats["vs-rule"]["t0"] < stats["vs-rule"]["t1"]:
        reasons.append("vs-rule.loss")
    # A good challenger may shift the balance, but neither side may collapse in the combined stack.
    for side in ("t0", "t1"):
        if stats["mirror"][side] + allowed < stats["parent"][side]:
            reasons.append(f"mirror.{side}.regression")
    return dict(passed=not reasons, reasons=reasons, safetyFaults=faults, starts=len(starts),
                maxRegression=max_regression, maxTimeoutRate=max_timeout_rate, arms=stats,
                mirror=stats["mirror"], vsRule=stats["vs-rule"], candidateActions=candidate_actions(data["rows"]))


def human_verdict(path, weights, max_regression, max_timeout_rate):
    """Optional paired playtest results. Never infer these from scripts or recorded movement."""
    data = json.loads(path.read_bytes())
    if data["weights"] != weights:
        raise ValueError("playtest weights do not match the native gate")
    ids, roles = set(), {}
    for match in data["pairs"]:
        key, side = match["id"], match["aiSide"]
        if (not key or key in ids or side not in ("team0", "team1") or
                any(match[k] not in ("team0", "team1", "timeout") for k in ("parent", "candidate"))):
            raise ValueError("invalid or duplicate playtest pair")
        ids.add(key)
        group = roles.setdefault(side, Counter())
        group["games"] += 1
        group["parentWins"] += int(match["parent"] == side)
        group["candidateWins"] += int(match["candidate"] == side)
        group["timeouts"] += int(match["candidate"] == "timeout")
    if not ids:
        raise ValueError("no paired playtest evidence")
    passed = all(g["candidateWins"] + max_regression * g["games"] >= g["parentWins"]
                 and g["timeouts"] <= max_timeout_rate * g["games"] and g["timeouts"] < g["games"]
                 for g in roles.values())
    return dict(passed=passed, bySide=roles, pairs=len(ids), sha256=sha256_file(path))


def run_arena(output, label, files, seeds, workers, baseline=None, *, server_dll=None, record_traj=True,
              opening_stats=False, reuse_results=()):
    if not set(GATE_MAPS) <= {m.ship for m in library("train")}:
        raise ValueError("native gate cannot use holdout ships")
    report, traj = output / f"{label}.json", output / f"{label}.jsonl"
    cmd = [sys.executable, str(EVAL_ARENA), "--mode", "both" if baseline else "mirror",
           "--workers", str(workers), "--maps", *GATE_MAPS, "--seeds", *map(str, seeds),
           "--out", str(report), "--traj-out", str(traj)]
    if server_dll is not None:
        dll_hash = sha256_file(server_dll)
        cmd.extend(["--server-dll", str(server_dll)])
    if opening_stats:
        record_traj = False
        cmd.append("--opening-stats")
    if not record_traj:
        cmd.append("--no-traj")
    for key, path in files.items():
        side, kind = key.split("_")
        kind = {"cmb": "combat", "tac": "tactics"}.get(kind, kind)
        cmd.extend([f"--team{side[1]}-{kind}", str(path)])
    expected = dict(files)
    if baseline:
        old = output / "baseline.json"
        old.write_text(json.dumps({k: str(v) for k, v in baseline.items()}))
        cmd.extend(["--baseline-weights", str(old)])
        previous = ([report] if report.is_file() else []) + list(reuse_results)
        if previous:
            cmd.extend(["--reuse-results", *map(str, previous)])
        expected.update({"old_" + k: v for k, v in baseline.items()})
    digests = {k: sha256_file(v) for k, v in expected.items()}
    subprocess.run(cmd, check=True)
    data = json.loads(report.read_bytes())
    if server_dll is not None and data["dll"] != dll_hash:
        raise ValueError("unexpected staged server DLL")
    if (data["maps"] != list(GATE_MAPS) or data["seeds"] != seeds or data["weights"] != digests or
            any(sha256_file(v) != digests[k] for k, v in expected.items())):
        raise ValueError("native inputs changed during evaluation")
    return data, traj if record_traj else None


def run_live_server_gate(gen, before, proposal, args, output):
    seeds = getattr(args, "server_seeds", None) or [30000 + gen * 4, 30001 + gen * 4, 40000 + gen]
    current = stack_files(proposal, output / "league")
    data, traj = run_arena(output, "paired", current, seeds, args.workers, stack_files(before),
                           server_dll=getattr(args, "server_dll", None),
                           reuse_results=getattr(args, "reuse_results", ()))
    result = native_verdict(data, args.max_regression, args.max_timeout_rate)
    result.update(report=str(output / "paired.json"), traj=str(traj), seeds=seeds, dll=data["dll"],
                  weights=data["weights"], wallSeconds=round(data["wall"], 2))
    return result


def stage_calibration(gen, proposal, gate, args, output):
    # New training starts only. Gate outcomes and holdout trajectories never enter the EMA.
    seeds = [30002 + gen * 4, 30003 + gen * 4]
    if set(seeds).intersection(gate["seeds"]):
        raise ValueError("calibration and native gate starts overlap")
    files = stack_files(proposal, output / "league")
    data, traj = run_arena(output, "calibration", files, seeds, args.workers,
                           server_dll=getattr(args, "server_dll", None))
    if data["dll"] != gate["dll"] or any(gate["weights"][k] != v for k, v in data["weights"].items()):
        raise ValueError("accepted stack changed before calibration")
    if data["summary"]["mirror"]["safetyYield"] or data["games"] != len(GATE_MAPS) * len(seeds):
        raise ValueError("unsafe or incomplete calibration batch")
    fit = output / "arena_calibration.json"
    if CAL_OUT.is_file():
        fit.write_bytes(CAL_OUT.read_bytes())
    calibrate(traj, fit, ema=.5)
    return fit


def replace_bytes(path, payload):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(payload)
    tmp = Path(f.name)
    try:
        tmp.chmod(path.stat().st_mode & 0o777 if path.exists() else 0o644)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def publish(proposal, staged, calibration, original_manifest):
    """Publish the manifest last. Restore calibration and any new files on write failure."""
    manifest = LEAGUE / "manifest.json"
    if manifest.read_bytes() != original_manifest:
        raise RuntimeError("league changed during evaluation")
    original_cal = CAL_OUT.read_bytes() if CAL_OUT.exists() else None
    created = []
    try:
        for src in staged.glob("*.json"):
            dest = LEAGUE / src.name
            with dest.open("xb") as f:
                created.append(dest)
                f.write(src.read_bytes())
        if calibration:
            replace_bytes(CAL_OUT, calibration.read_bytes())
        replace_bytes(manifest, (json.dumps(proposal, indent=2) + "\n").encode())
    except BaseException:
        if calibration:
            if original_cal is None:
                CAL_OUT.unlink(missing_ok=True)
            else:
                replace_bytes(CAL_OUT, original_cal)
        for path in created:
            path.unlink(missing_ok=True)
        raise


def deploy_champions(manifest, gate):
    """Only deploy the evaluated bytes. Build off to the side and restore files on failure."""
    stack = stack_files(manifest)
    if not gate["passed"] or any(sha256_file(v) != gate["weights"][k] for k, v in stack.items()):
        raise ValueError("champions do not match the accepted stack")
    targets = {"sector_g1_model.json": "t0_g1", "sector_cmd.json": "t0_cmd", "g1_model.json": "t1_g1",
               "g2_model.json": "t0_g2", "combat_model.json": "t0_cmb", "tactics.json": "t0_tac"}
    payloads = {WEIGHTS / name: stack[key].read_bytes() for name, key in targets.items()}
    backup = {}
    def install(path, contents):
        backup[path] = path.read_bytes() if path.exists() else None
        path.parent.mkdir(parents=True, exist_ok=True)
        replace_bytes(path, contents)
    try:
        for path, contents in payloads.items():
            install(path, contents)
        subprocess.run(["dotnet", "run", "--project", str(MOD_ROOT / ".UnitTests/CSharp/GuardPolicy/GuardPolicy.Tests.csproj"),
                        "-c", "Release"], cwd=MOD_ROOT, env=dict(os.environ, DOTNET_ROLL_FORWARD="Major"), check=True)
        with tempfile.TemporaryDirectory(dir=RUNS) as temp:
            subprocess.run(["bash", str(MOD_ROOT / ".Tools/build-csharp.sh"), temp], cwd=MOD_ROOT, check=True)
            for platform in ("Windows", "Linux", "Mac"):
                for role in ("Client", "Server"):
                    folder = Path("bin") / platform / role
                    dll = folder / f"Deep-Diving-Armory{role}.dll"
                    raw = (temp / dll).read_bytes()
                    if not all(blob in raw for blob in payloads.values()):
                        raise ValueError(f"incorrect embedded weights in {dll}")
                    install(MOD_ROOT / dll, raw)
                    deps = dll.with_suffix(".deps.json")
                    if (temp / deps).exists():
                        install(MOD_ROOT / deps, (temp / deps).read_bytes())
    except BaseException:
        for path, old in backup.items():
            if old is None:
                path.unlink(missing_ok=True)
            else:
                replace_bytes(path, old)
        raise


def run_generation(args):
    if not all(0 <= v <= 1 for v in (args.max_regression, args.max_timeout_rate, args.max_g2_flip)):
        raise ValueError("regression, timeout and flip thresholds must be in [0, 1]")
    manifest_path = LEAGUE / "manifest.json"
    if args.skip_server:
        before = ensure_league(preview=True)
        original = None
    else:
        if not manifest_path.exists():
            ensure_league()
        original = manifest_path.read_bytes()
        before = ensure_league()
        if manifest_path.read_bytes() != original:
            raise RuntimeError("league changed during initialization")
    proposal = deepcopy(before)
    gen = before["generation"] + 1
    RUNS.mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix=f"evolve-{gen}-", dir=RUNS))
    train_args = argparse.Namespace(**vars(args))
    train_args.promote = True
    entry = dict(gen=gen, output=str(output), accepted=False, rolledBack=False,
                 liveHumanEvaluation=None, championDef=before["championDef"], championAtk=before["championAtk"])
    try:
        sim = train_generation(train_args, proposal=proposal, output=output)
        proposed = {k: sim.get(k) for k in PROMOTIONS if sim.get(k)}
        entry.update(proposed=proposed, replayEvaluation=sim["replayEvaluation"],
                     defComposite=sim["defender"]["cand"]["composite"],
                     atkComposite=sim["attacker"]["cand"]["composite"],
                     defWorstReg=sim["defender"]["cand"]["worstRegression"],
                     atkWorstReg=sim["attacker"]["cand"]["worstRegression"])
        if args.skip_server:
            entry["status"] = "preview"
            return entry
        if sim["replayEvaluation"] is not None and not sim["replayEvaluation"]["passed"]:
            entry.update(status="replay-rejected", rolledBack=True)
            return entry
        fit = None
        if proposed or args.always_eval_server or args.deploy or args.human_results:
            gate = run_live_server_gate(gen, before, proposal, args, output)
            entry["serverGate"] = gate
            if not gate["passed"]:
                entry.update(status="native-rejected", rolledBack=bool(proposed))
                return entry
            if args.human_results:
                human = human_verdict(args.human_results, gate["weights"], args.max_regression, args.max_timeout_rate)
                entry["liveHumanEvaluation"] = human
                if not human["passed"]:
                    entry.update(status="human-rejected", rolledBack=bool(proposed))
                    return entry
            if proposed:
                fit = stage_calibration(gen, proposal, gate, args, output)
        publish(proposal, output / "league", fit, original)
        entry.update(status="accepted" if proposed else "unchanged", accepted=True,
                     championDef=proposal["championDef"], championAtk=proposal["championAtk"],
                     calibrationUpdated=fit is not None, elo=sim["elo"])
        entry.update(proposed)
        return entry
    except BaseException as exc:
        entry.update(status="error", error=str(exc), rolledBack=bool(entry.get("proposed")))
        raise
    finally:
        result = json.dumps(entry, ensure_ascii=False) + "\n"
        (output / "decision.json").write_text(result)
        if not args.skip_server:
            with EVO_LOG.open("a") as f:
                f.write(result)
        print(f"[Evolve {gen}] {entry['status']} -> {output}", flush=True)


def gate_options(parser):
    parser.add_argument("--domain-randomization", action="store_true",
                        help="perturb speed or accuracy in 25%% of PPO training batches only")
    parser.add_argument("--max-g2-flip", type=float, default=.05)
    parser.add_argument("--max-timeout-rate", type=float, default=.5)
    parser.add_argument("--human-results", type=Path, help="paired live playtest JSON matching the evaluated weights")
    parser.add_argument("--require-replays", action="store_true", help="require independent validation raids")
    parser.add_argument("--bptt-window", type=int, default=128, help="recurrent gradient window in ticks (0 = full)")
    parser.add_argument("--eval-workers", type=int, default=DEFAULT_EVAL_WORKERS, help="single-threaded simulation processes (1 = serial)")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--server-dll", type=Path, help="staged server build for both paired and calibration games")
    parser.add_argument("--reuse-results", nargs="+", type=Path, action="extend", default=[],
                        help="reuse matching paired native reports and trajectories across retries")
    parser.add_argument("--server-seeds", nargs="+", type=int, help="override rotating paired gate seeds")
    parser.add_argument("--always-eval-server", action="store_true", help="also check unchanged champions")
    parser.set_defaults(skip_server=False, deploy=False)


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
    gate_options(p)
    p.add_argument("--seed", type=int, default=5301)
    p.set_defaults(train_g2=True, train_combat=True, evolve_tactics=True)
    p.add_argument("--skip-server", action="store_true", help="Skip live 5v5 DedicatedServer gate (sim-only dry run)")
    p.add_argument("--deploy", action="store_true", help="Deploy final champions to Weights/, run unit tests, rebuild 6 DLLs")
    args = p.parse_args()
    if args.skip_server and args.always_eval_server:
        p.error("--skip-server conflicts with --always-eval-server")

    if args.generations < 1 or (args.skip_server and (args.deploy or args.human_results)):
        p.error("require at least one generation and native acceptance for deployment")
    t_all = perf_counter()
    for step in range(args.generations):
        step_args = argparse.Namespace(**vars(args))
        step_args.seed += 100 * step
        step_args.deploy = args.deploy and step == args.generations - 1
        entry = run_generation(step_args)
        if entry["status"].endswith("-rejected"):
            raise SystemExit(f"Generation rejected. See {entry['output']}/decision.json")
    if args.deploy and entry["accepted"] and entry["serverGate"]["passed"]:
        deploy_champions(ensure_league(), entry["serverGate"])
    print(f"\n[Evolve] Finished {args.generations} generation(s) in {perf_counter() - t_all:.1f}s.", flush=True)


if __name__ == "__main__":
    main()
