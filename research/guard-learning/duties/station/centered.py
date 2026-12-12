"""Refit the movement model on centre-assigned paths without changing prior training inputs."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from station.connectivity import snapshot_maps

from patrol.clock import screen


DUTIES = Path(__file__).resolve().parents[1]


def native_layouts():
    from harness.maps import SPLITS
    with ZipFile(DUTIES/"archives/station-survey-native.zip") as z:
        observed = snapshot_maps([json.loads(line) for name in ("network", "calibration")
                                  for line in z.read(name+".jsonl").splitlines()])
    required = set(SPLITS["train"] + SPLITS["validation"] + SPLITS["replication"] +
                   ["Dugong", "deep_contract_room"])
    if not required <= observed.keys():
        raise ValueError("A training, selection or replication layout is missing")
    return observed


def native_inputs(graphs):
    observed = native_layouts()
    maps = json.loads(graphs.read_bytes())
    for group in maps.values():
        for name in group.keys() & observed.keys():
            group[name] = observed[name]
    graphs.write_text(json.dumps(maps, separators=(",", ":")))


def evaluate(folder, native=False):
    graphs = folder / "maps.json"
    subprocess.run([sys.executable, "-B", "-m", "harness.maps", graphs, "--centered"],
                   cwd=DUTIES, check=True)
    if native:
        native_inputs(graphs)
    subprocess.run(["dotnet", "build", "DutyTraining.csproj", "--disable-build-servers", "-m:1",
                    "-c", "Release", "-p:NuGetAudit=false", "-o", folder / "bin"],
                   cwd=DUTIES, stdout=sys.stderr, check=True)
    model = DUTIES / "models"
    candidate = folder / "centered.json"

    def run(command, weights):
        return subprocess.check_output(["dotnet", folder / "bin/DutyTraining.dll", command, graphs,
                                        weights, model / "patrol-moves.json"], cwd=DUTIES,
                                       env=dict(os.environ, DOTNET_ROLL_FORWARD="Major"))

    run("recovery-train", candidate)
    results = dict(weights=json.loads(candidate.read_bytes()))
    for name, weights in (("prior", model/"patrol-recovery.json"), ("refit", candidate)):
        results[name] = {}
        for profile in ("test", "stress"):
            raw = run("recovery-"+profile, weights)
            records = [json.loads(line) for line in raw.splitlines()]
            groups, passed = screen(records)
            report = {size+("-pair" if pair else "-solo"): dict(info)
                      for (size, pair), info in groups.items()}
            results[name][profile] = dict(passed=passed, totals=report, groups=records)
    return results


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true", help="Use archived ship-owned path graphs")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="dda-centered-") as work:
        print(json.dumps(evaluate(Path(work), args.native), sort_keys=True, separators=(",", ":")))
