"""Rebuild the paired movement experiment and compare every recorded result offline."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

from patrol import clock, deviations


DUTIES = Path(__file__).resolve().parents[1]


def compare(actual, expected):
    if actual != expected.read_bytes():
        raise ValueError(f"Generated output differs from {expected.name}")


def verify(work):
    models = DUTIES/"models"
    results = DUTIES/"results/patrol"
    deviations.generate(work)
    moves = work/"patrol-moves.json"
    compare(moves.read_bytes(), models/moves.name)
    graphs = work/"maps.json"
    subprocess.run([sys.executable,"-B","-m","harness.maps",graphs],cwd=DUTIES,check=True)
    subprocess.run(["dotnet","build","DutyTraining.csproj","--disable-build-servers","-m:1","-c","Release",
                    "-p:NuGetAudit=false","-o",work/"bin"],cwd=DUTIES,check=True)

    def train(command, weights, sample=moves):
        return subprocess.check_output(["dotnet",work/"bin/DutyTraining.dll",command,graphs,weights,sample],
                                       env=dict(os.environ,DOTNET_ROLL_FORWARD="Major"),cwd=DUTIES)

    previous = models/"patrol-clock.json"
    compare(train("clock-test",previous,models/"patrol-durations.json"),results/"patrol-clock-transfer.jsonl")
    candidate = work/"patrol-recovery.json"
    train("recovery-train",candidate)
    compare(candidate.read_bytes(),models/candidate.name)
    ablated = work/"no-penalty.json"
    ablated.write_text(json.dumps(json.loads(candidate.read_text())[:6]))
    for profile in ("test","stress"):
        for version,weights in (("clock",previous), ("no-penalty",ablated), ("recovery",candidate)):
            raw = train("recovery-"+profile,weights)
            compare(raw,results/f"moves-{profile}-{version}.jsonl")
            groups, passed = clock.screen([json.loads(line) for line in raw.splitlines()])
            solo, pair = groups["six",False], groups["six",True]
            print(profile,version,"passed",passed,"solo",solo["full"],"duo",pair["full"],
                  "radio full-only / next-only",pair["fullOnly"],pair["nextOnly"])


if __name__ == "__main__":
    if not __debug__: raise RuntimeError("Leave trace checks enabled")
    with tempfile.TemporaryDirectory(prefix="dda-moves-") as tmp:
        verify(Path(tmp))
