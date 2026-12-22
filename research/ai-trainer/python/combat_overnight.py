"""Continue a completed main-head run in ten-generation windows until a local deadline."""
import argparse
from datetime import datetime
import fcntl
from pathlib import Path
import shutil
import tempfile
from time import time

import torch

import combat_block as block
import combat_main as main
import evolve
from combat_main import read, write, sha256_file


def prepare(previous, out):
    """Keep the original anchor and the entire parent chain, including Adam and RNG."""
    base = read(previous / "config.json")
    after = base["generations"]
    end = after + block.LONG_BLOCK
    fixed, fresh = base["validationSeeds"]
    cfg = dict(base, startAfter=after, generations=end, validationSeeds=[fixed, fresh+10000])
    if not out.exists():
        with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
            stage = Path(tmp) / "window"
            stage.mkdir()
            write(stage / "config.json", cfg)
            for name in ("initial.json", "inputs.json", "fixed/gen0.json", "mining/fixed/gen0.json"):
                (stage / name).parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(previous / name, stage / name)
            for gen in range(1, after+1):
                shutil.copytree(previous / f"gen{gen}", stage / f"gen{gen}")
            stage.rename(out)
    if (read(out / "config.json") != cfg or read(out / "inputs.json") != read(previous / "inputs.json")
            or sha256_file(out / "initial.json") != sha256_file(previous / "initial.json")
            or read(out / f"gen{after}/fit.json") != read(previous / f"gen{after}/fit.json")):
        raise ValueError("continuation source changed")
    main.checked_files(out)
    main.load_continuation(out, after)
    return cfg


def run(source, root, dll, until, workers):
    cfg = read(source / "config.json")
    start = cfg["generations"]
    anchor = main.checked_files(source)["t0_cmb"]
    safety = read(source / "safety.json")
    if (start < 1 or start % block.LONG_BLOCK or "mainKL" not in cfg
            or cfg["validationPlan"] != main.validation_plan() or cfg["repeats"] != main.REPEATS
            or sha256_file(anchor) != sha256_file(source / "initial.json")
            or not safety["passed"] or read(source / "progress.json")["stage"] != "complete"
            or read(source / "inputs.json")["runtime"].keys() != set(main.RUNTIME)):
        raise ValueError("expected a completed main-head run with the same frozen inputs")
    _, _, digest = main.load_continuation(source, start)
    scripts = [Path(p) for p in (__file__, main.__file__, block.__file__, evolve.__file__)]
    scripts += [block.ROOT / "native" / p for p in ("eval_arena.py", "ArenaProbe.cs")]
    hashes = {p.name: sha256_file(p) for p in scripts}

    def verify():
        if sha256_file(dll) != safety["serverDLL"] or any(sha256_file(p) != hashes[p.name] for p in scripts):
            raise ValueError("overnight code or server DLL changed")

    plan = dict(source=str(source), start=start, sha256=digest, inputs=sha256_file(source / "inputs.json"),
                serverDLL=safety["serverDLL"], interval=block.LONG_BLOCK, scripts=hashes)
    verify()
    if (root / "plan.json").exists():
        if read(root / "plan.json") != plan:
            raise ValueError("overnight plan changed")
    else:
        if any(root.glob("through*")):
            raise ValueError("missing overnight plan")
        write(root / "plan.json", plan)
    previous = source
    reports = []
    status = dict(start=start, until=until.isoformat(), windows=reports, published=False)
    deadline = until.timestamp()
    while True:
        target = start + block.LONG_BLOCK
        out = root / f"through{target}"
        if not out.exists() and time() >= deadline:
            break
        verify()
        cfg = prepare(previous, out)
        write(root / "progress.json", dict(status, stage="running", active=out.name))
        print(f"Window {start+1}–{target}, parent={digest[:12]}, until={until.isoformat()}", flush=True)
        result = main.offline(out, cfg, workers, until=deadline)
        verify()
        if result is None:
            start = read(out / "progress.json")["trained"]
            status["partial"] = out.name
            break
        write(out / "progress.json", dict(stage="safety", trained=target, selected=result["selected"]))
        check = main.safety(out, result, workers, dll)
        verify()
        if not check["passed"]:
            raise RuntimeError(f"native safety check failed at generation {target}")
        _, _, digest = main.load_continuation(out, target)
        row = dict(first=start+1, trained=target, selected=result["selected"],
                   eligible=result["eligible"], safety=check, lastSHA256=digest)
        write(out / "progress.json", dict(row, stage="complete", safetyRun=True))
        reports.append(row)
        previous, start = out, target
    main.checked_files(previous)
    write(root / "progress.json", dict(status, stage="stopped", trained=start))
    print(f"Stopped after generation {start}, {len(reports)} full windows", flush=True)


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--from-run", required=True, type=Path)
    parser.add_argument("--server-dll", required=True, type=Path)
    parser.add_argument("--until", required=True, type=datetime.fromisoformat)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    if args.until.tzinfo is None or args.workers < 1:
        parser.error("include the UTC offset in --until and use positive workers")
    root = args.out.resolve()
    root.mkdir(exist_ok=True, parents=True)
    torch.set_num_threads(1)
    with (root / ".overnight.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            run(args.from_run.resolve(), root, args.server_dll.resolve(), args.until, args.workers)
        except Exception as error:
            path = root / "progress.json"
            status = read(path) if path.exists() else {}
            write(path, dict(status, stage="failed", time=datetime.now().astimezone().isoformat(), error=repr(error)))
            raise


if __name__ == "__main__":
    cli()
