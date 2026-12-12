"""Recheck the training screen for newly reported rooms without starting a server."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import continuation, first_fork, readiness, receipt_order, schedule

TABLE = schedule.FILE.with_name("visit-train.jsonl")
DIGEST = "a2c98f4fc8f917361652b4d5af58a43f05959a43ec141fc573380b13106a7ea7"


def verified(rebuild=False):
    raw = TABLE.read_bytes()
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Changed visit screen")
    rows = list(map(json.loads, raw.splitlines()))
    receipt_order.check(rows, "train", range(5), set())
    if rebuild:
        with TemporaryDirectory() as directory:
            work = Path(directory)
            graph = first_fork.build_maps(work)
            params = continuation.settings(readiness.verified()[0])
            if schedule.run(work,graph,dict(params,Choice="visit-train")) != raw:
                raise ValueError("Different visit trajectories on rebuild")
    summary = continuation.summarize(rows)
    return summary, continuation.choose(summary)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true")
    start = monotonic()
    rows,winner = verified(parser.parse_args().rebuild)
    for row in rows:
        print(json.dumps(row))
    print("Selected for validation",winner)
    print("seconds",round(monotonic()-start,3))
