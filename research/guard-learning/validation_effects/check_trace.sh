#!/bin/sh
# Standard-library-only readback of the four original games. Never execute code from their ZIP.
set -eu
umask 077
cd "$(dirname "$0")/.."
outer=${1:-"$HOME/Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-modules-20261216-4acbf74c.zip"}
python3 -I -B -S intent_trajectory/test_read.py -v
python3 -I -B -S - "$outer" <<'PY'
from hashlib import sha256
from pathlib import Path
from subprocess import run, PIPE
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

def require(data,pin):
    if sha256(data).hexdigest()!=pin:
        raise ValueError("wrong input or result digest")

outer = Path(sys.argv[1])
require(outer.read_bytes(),"9e0a24bb99ba55fdc5ab5300f04c1b645940906da582e96d9de2452e8c69692d")
pin = "92b38012bb4eb9d58d98c7584700ea2d2b97d2262108ebb7ae68bbd2b95e48f7"
with TemporaryDirectory(prefix="trajectory-") as tmp:
    game = Path(tmp)/"game.zip"
    full = Path(tmp)/"full.json"
    with ZipFile(outer) as archive:
        data = archive.read("evidence/patrol-modules-igm4acbf74c773d.zip")
    require(data,pin)
    game.write_bytes(data)
    py = [sys.executable,"-I","-B","-S"]
    cmd = py+["intent_trajectory/read.py",game,pin]
    require(run(cmd,check=True,stdout=PIPE).stdout,
            "8a2af1c2266140c55bd627259065588ea5340327d44d759cb5cd24cd4fcf4ad3")
    with full.open("xb") as output:
        run(cmd+["--full"],stdout=output,check=True)
    report = run(py+["validation_effects/trace_review.py",game,full],stdout=PIPE,check=True).stdout
    if report!=Path("validation_effects/trace_receipt.json").read_bytes():
        raise ValueError("reverse check mismatch")
    sys.stdout.buffer.write(report)
PY
