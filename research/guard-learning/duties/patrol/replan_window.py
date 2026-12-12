"""Reproduce the time-limited route comparison before any transfer or native trial."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from patrol import continuation, first_fork, readiness, receipt_order, schedule


DIGESTS = {
    "train":"e1c6f4e00de854f90e6094976fb2916d03c64ca66370552c74666fea38dab5be",
    "validation":"a8558c2cfe2f9ec0adf4a394d1b773fae86482d4bc0a0e8f704a307f25f8aafe",
}


def screen(replay=None):
    winner = None
    reports = {}
    for split,expected in DIGESTS.items():
        raw = schedule.FILE.with_name("window-"+split+".jsonl").read_bytes()
        if sha256(raw).hexdigest()!=expected:
            raise ValueError("Changed planning window archive")
        if replay and replay(split,winner)!=raw:
            raise ValueError("Different routes on "+split)
        rows = list(map(json.loads,raw.splitlines()))
        receipt_order.check(rows,split,range(5) if split=="train" else [0,winner],set())
        reports[split] = continuation.summarize(rows)
        if split=="train":
            winner = continuation.choose(reports[split])
            if winner is None:
                raise ValueError("No training winner")
    return dict(**reports,winner=winner,passed=continuation.choose(reports["validation"])==winner)


def verified(rebuild=False):
    if not rebuild:
        return screen()
    params = continuation.settings(readiness.verified()[0])
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        graph = first_fork.build_maps(work)
        def run(split,winner):
            return schedule.run(work,graph,dict(params,Choice="window-"+split,Variant=winner))
        return screen(run)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    result = verified(parser.parse_args().rebuild)
    print("Training",[(r["id"],r["margin"]) for r in result["train"]])
    print("Selected",result["winner"],json.dumps(result["validation"][-1]))
    print("Eligible for transfer",result["passed"])
    print(f"Verified in {monotonic()-start:.3f}s")
