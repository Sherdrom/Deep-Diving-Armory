"""Rejudge the archived task and room trials without launching Barotrauma."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZipFile


DUTIES = Path(__file__).resolve().parents[1]
ARCHIVES = DUTIES / "archives"
ROOM_TRIALS = {
    "room": (),
    "no-route": ("--no-route",),
    "linked": ("--no-route", "--linked"),
    "shipping": ("--shipping",),
    "shipping-linked": ("--shipping", "--linked"),
}


def unpack(work):
    for filename, folder in (("patrol-clock-native", work), ("patrol-map-native", work),
                             ("patrol-ladder-native", work),
                             ("patrol-platform-native", work),
                             ("crew-opposition-native", work / "crew")):
        with ZipFile(ARCHIVES / (filename + ".zip")) as archive:
            archive.extractall(folder)
    subprocess.check_output([sys.executable, "-B", ARCHIVES / "legacy_imports.py", work / "imports"],
                            cwd=DUTIES)


def replay(work, workers=4, *, platform_only=False):
    def run(*args):
        return subprocess.check_output([sys.executable, "-B", *args], cwd=DUTIES)

    unpack(work)
    for name, expected in (
        ("clock-server.dll", "d2200f7d5e99dcbdd0067e456356902b761f7968527f0dec0a106ffb489a52a9"),
        ("no-route-server.dll", "094d52cf2073a71facbbac4474fea5ff68b5655c6911e29f613bd33a253b1dc7"),
    ):
        if sha256((work / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unexpected archived build {name}")

    # Each report uses its own interpreter, since historical collectors replace
    # module-level policies. Readers share only extracted, immutable input files.
    platform = (
        ("platform_trials.py", "platform.jsonl", "platform-report.txt"),
        ("floor_trials.py", "floor.jsonl", "floor-report.txt"),
        ("reset_trials.py", "reset.jsonl", "reset-report.txt"),
        ("floor_missions.py", "floor-missions.jsonl", "floor-missions-report.txt"),
        ("retry_trials.py", "retry.jsonl", "retry-report.txt"),
        ("retry_fresh.py", "retry-fresh.jsonl", "retry-fresh-report.txt"),
    )
    previous = (
        ("clock_trials.py", "records.jsonl", "report.txt"),
        ("map_trials.py", "map-records.jsonl", "map-report.txt"),
        ("landing.py", "landing.jsonl", "landing-report.txt"),
        ("landing_missions.py", "mission.jsonl", "mission-report.txt"),
        ("modes.py", "modes.jsonl", "modes-report.txt"),
        ("diagnose.py", "diagnose.jsonl", "diagnose-report.txt"),
        ("finish.py", "finish.jsonl", "finish-report.txt"),
        ("quiet.py", "quiet.jsonl", "quiet-report.txt"),
        ("contact.py", "contact.jsonl", "contact-report.txt"),
        ("phases.py", "phases.jsonl", "phases-report.txt"),
    )

    def check_report(job):
        script, records, filename = job
        result = run(work / script, DUTIES, "report", work / records)
        if result != (work / filename).read_bytes():
            raise ValueError(f"Replay differs from {filename}\n{result.decode()}")
        return result

    reports = platform if platform_only else previous + platform
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = [pool.submit(check_report, job) for job in reports]
        if not platform_only:
            checks = [pool.submit(run, work / "room_probe.py", DUTIES, "report",
                                  work / (name + ".jsonl"), *flags)
                      for name, flags in ROOM_TRIALS.items()]
            rooms = b"".join(check.result() for check in checks)
            if rooms != (work / "rooms.txt").read_bytes():
                raise ValueError(f"Replay differs from rooms.txt\n{rooms.decode()}")
        for result in results:
            print(result.result().decode(), end="")
    files = [records for _, records, _ in reports]
    if not platform_only:
        files.extend(name + ".jsonl" for name in ROOM_TRIALS)
    rounds = 0
    for filename in files:
        with (work / filename).open("rb") as records:
            rounds += sum(1 for line in records if line.strip())
    print(f"Matched {len(reports) + int(not platform_only)} archived reports covering {rounds} rounds.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 5),
                        help="Maximum concurrent offline checks, use 1 for serial replay")
    parser.add_argument("--platform-only", action="store_true",
                        help="Check only platform movement, reset and paired mission trials")
    args = parser.parse_args()
    start = monotonic()
    with TemporaryDirectory(prefix="dda-replay-") as tmp:
        replay(Path(tmp), args.workers, platform_only=args.platform_only)
    print(f"Offline replay took {monotonic()-start:.2f} seconds.")
