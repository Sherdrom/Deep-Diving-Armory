"""Recheck the archived station fixtures, navigation and map screens without a running game."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZipFile

from patrol.clock import screen


DUTIES = Path(__file__).resolve().parents[1]
ARCHIVES = DUTIES / "archives"
JOBS = ("survey", "direction", "progress", "validation", "network", "vessel", "calibration")


def unpack(work):
    for name, folder in (("crew-opposition-native", work/"crew"), ("station-survey-native", work)):
        with ZipFile(ARCHIVES / (name+".zip")) as archive:
            archive.extractall(folder)
    with ZipFile(ARCHIVES / "patrol-clock-native.zip") as archive:
        archive.extract("clock_trials.py", work)
    subprocess.run([sys.executable, "-B", ARCHIVES/"legacy_imports.py", work/"imports"],
                   cwd=DUTIES, check=True)


def check_screen(data):
    for model in ("prior", "refit"):
        for mode in ("test", "stress"):
            results = data[model][mode]
            totals, passed = screen(results["groups"])
            summary = {size+("-pair" if pair else "-solo"): dict(v)
                       for (size, pair), v in totals.items()}
            if summary != results["totals"] or passed != results["passed"]:
                raise ValueError(f"Inconsistent {model} {mode} screening result")


def replay(work, workers, retrain):
    unpack(work)

    def run(name):
        source = work / (name+".jsonl")
        raw = subprocess.check_output([sys.executable, "-B", work/(name+"_trials.py"),
                                       DUTIES, "report", source], cwd=DUTIES)
        if raw != (work/(name+"-report.txt")).read_bytes():
            raise ValueError(f"Replay differs from {name}")
        with source.open("rb") as records:
            return sum(1 for line in records if line.strip())

    with ThreadPoolExecutor(max_workers=workers) as pool:
        counts = list(pool.map(run, JOBS))
    for name in ("centered", "native"):
        expected = (work/(name+".json")).read_bytes()
        check_screen(json.loads(expected))
        if retrain:
            command = [sys.executable, "-B", "-m", "station.centered"]
            if name == "native":
                command.append("--native")
            if expected != subprocess.check_output(command, cwd=DUTIES):
                raise ValueError(f"Training output differs from {name}")
    for name, count in zip(JOBS, counts):
        print(name, count)
    print(f"Matched {len(counts)} reports covering {sum(counts)} rounds and checked both map screens.")
    if retrain:
        print("Both graph variants reproduced their training and test results.")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 5))
    parser.add_argument("--retrain", action="store_true", help="Also rebuild and repeat both offline model fits")
    args = parser.parse_args()
    start = monotonic()
    with TemporaryDirectory(prefix="dda-station-replay-") as tmp:
        replay(Path(tmp), args.workers, args.retrain)
    print(f"Offline station replay took {monotonic()-start:.2f} seconds.")
