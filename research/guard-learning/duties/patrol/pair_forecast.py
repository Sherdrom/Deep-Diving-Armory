"""Replay the three selection screens, the frozen transfer and the fresh one-stop comparison."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from harness.maps import SPLITS
from patrol import continuation, first_fork, first_meeting, keep, order, readiness, schedule

DIGESTS = {
    "passage-train":"1d3061dad7cf6d5d09d9f5041778dd5fdd8dbdec1df0216692b6d370a17515e8",
    "joint-train":"e7f3d3a9579b199c0846889fcbe2e4a1c2854b54512d16662161a553b06eb74e",
    "joint-validation":"7b73bb12a8872754ae1c9585bf6bd40c49b1b51cf6866e59be358cd3836bbf5c",
    "options-train":"c17d55a25cc67fcf2e29580de09bafbd8fa5fe99999873f6bee30d74bca40f26",
    "options-validation":"2ab96dc8d45ad65fb77f060a02387a6a6f0be6c121d8c774c0fc53314b8fe879",
    "options-test":"d684d6480d6214e61df4ff4efc25fc9361d6aa9eb1281cc6327802f2ff4f2cb0",
    "options-repeat":"7bf7856f121309ede1a8d578c5cdf1d496433d623b05fb4716ca552db585d9af",
}


def read(name,winner=None,replay=None):
    raw = schedule.FILE.with_name(name+".jsonl").read_bytes()
    if sha256(raw).hexdigest()!=DIGESTS[name]:
        raise ValueError("Changed paired screen on "+name)
    if replay and replay(name,winner)!=raw:
        raise ValueError("Changed reconstructed screen on "+name)
    return list(map(json.loads,raw.splitlines()))


def fixed_arms(row):
    # Only bit 2 (the full plan) may change on the original transfer.
    values = row["joint"]
    if len(values)!=64:
        raise ValueError("Incomplete transfer comparison")
    return (order.identity(row),row["expected"][:2]+row["expected"][3:],
            [values[k]+values[k+4] for k in range(64) if not k&4])


def transfer(rows):
    keep.verified()
    previous = list(map(json.loads,keep.FILES["test"].read_bytes().splitlines()))
    if list(map(fixed_arms,rows))!=list(map(fixed_arms,previous)):
        raise ValueError("One-stop or other reference changed")
    return keep.migration(rows,previous)


def differences(rows,profile,against):
    """Six connected maps. Use bit 5 as a projected head only on the repeat."""
    selected = [r for r in rows if r["profile"]==profile and r["name"] in SPLITS["replication"]]
    solo = [r for r in selected if not r["duo"]]
    scores = [sum(t) for t in zip(*(r["expected"] for r in solo))]
    by_map = {}
    for row in selected:
        if not (row["duo"] and row["radio"]):
            continue
        counts = row["joint"]
        gains,losses = [sum(n for m,n in enumerate(counts) if m & (4 | (1<<against))==mask)
                        for mask in (4,1<<against)]
        by_map[row["name"]] = dict(gains=gains,losses=losses,
                                    expected=row["expected"][2]-row["expected"][against])
    return dict(soloExpectedPP=100*(scores[2]-max(scores[:2]))/6144,maps=by_map)


def screen(replay=None):
    result = {}
    for mode,decisions in (("passage",(None,)),("joint",(3,None)),("options",(2,2))):
        winner = None
        for split,required in zip(("train","validation"),decisions):
            name = mode+"-"+split
            rows = read(name,winner,replay)
            report,winner = first_meeting.review(rows,split,winner,moving=True)
            if winner!=required:
                raise ValueError("Selection changed on "+name)
            result[name] = dict(winner=winner,report=report)
    for split in ("test","repeat"):
        rows = read("options-"+split,winner,replay)
        report = transfer(rows) if split=="test" else order.results(rows)
        for profile,r in report.items():
            r["vsNext"] = differences(rows,profile,3)
            if split=="repeat":
                r["vsProjectedNext"] = differences(rows,profile,5)
        result[split] = report
    return result


def verified(rebuild=False):
    if not rebuild:
        return screen()
    with TemporaryDirectory() as folder:
        work = Path(folder)
        graph = first_fork.build_maps(work)
        params = continuation.settings(readiness.verified()[0])
        def replay(name,winner):
            return schedule.run(work,graph,dict(params,Choice=name,Variant=winner))
        return screen(replay)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild",action="store_true")
    start = monotonic()
    for name,value in verified(parser.parse_args().rebuild).items():
        print(name,json.dumps(value))
    print("seconds",round(monotonic()-start,3))
