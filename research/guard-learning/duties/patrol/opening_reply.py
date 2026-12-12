"""Verify the initial reply, the paired marker margins, and the later-plan screen."""
from argparse import ArgumentParser
from contextlib import contextmanager
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from harness.maps import SPLITS
from patrol import continuation, first_fork, order, pair_forecast, readiness, receipt_order, schedule

DIGESTS = {
    "opening-train": "a939a85a259628d916c29da80a530562a01e18aed6e9ab7fbb1d68794ba282ef",
    "opening-validation": "0a41ea6e580dc38b16c5fd9a1f400ba5564b56fc0f8b7de513b7c228960257b5",
    "opening-test": "d6a85b31c82f07558f5059e7a0b0fea5246122fe77f6397ff97df52804be220f",
    "opening-repeat": "5308233472f6fa2e5f088adeb1f556bebcf3051f3883e8372da6b108a88ba64d",
    "opening-fresh": "33a0f838122b81e5e6a575e72341033ce50276ddd3f96931105c876ff76aa99e",
    "later-train": "74b0a06d77c97084f21f4187ec63991850a3beed70623c43792fcb4df6b36ca2",
}


def read(name, winner=None, rebuild=None):
    raw = schedule.FILE.with_name(name+".jsonl").read_bytes()
    if sha256(raw).hexdigest() != DIGESTS[name]:
        raise ValueError("Changed opening evidence on "+name)
    if rebuild and rebuild(name, winner) != raw:
        raise ValueError("Rebuilt output changed on "+name)
    return list(map(json.loads, raw.splitlines()))


def select(rows, split, *, later=False):
    ids = range(5) if split == "train" else (0, 3)
    receipt_order.check(rows, split, ids, set(ids) if later else set())
    controls = {(r["name"], r["profile"]): r for r in rows if not r["id"]}
    replies = {}
    for r in rows:
        n = r["n"]
        exits = r["departures"]
        if (len(exits) != 2 or any(type(x) != int or not 0 <= x <= n for x in exits)
                or exits != replies.setdefault((r["name"], r["id"]), exits)):
            raise ValueError("Unpaired first replies or true transit speed affected the opening")
        control = controls[r["name"], r["profile"]]
        if later:
            if exits != control["departures"] or r["expected"][1] != control["expected"][1]:
                raise ValueError("A future or undelivered suffix changed an earlier decision")
        elif r["id"] == 0 and exits != [0, 0]:
            raise ValueError("Control revised its initial plan")
    report = continuation.summarize(rows)
    for row in report:
        for result, baseline in zip(row["groups"], report[0]["groups"]):
            # Also compare against the old one-stop estimator with the same joint scoring.
            result["gain"] = min(result["gain"], result["expected"][1]-baseline["expected"][2])
        row["margin"] = min(result["gain"] for result in row["groups"])
    return dict(winner=continuation.choose(report[1:]), report=report)


def controls(row, previous, repeat):
    """Hold hand, released, silent and (on repeat) projected one-stop outcomes fixed."""
    bits = (0, 1, 4, 5) if repeat else (0, 1, 4)
    mask = sum(1 << i for i in bits)
    def project(r):
        return [sum(n for j, n in enumerate(r["joint"]) if j & mask == i)
                for i in range(64) if not i & ~mask]
    if (order.identity(row) != order.identity(previous) or project(row) != project(previous) or
            any(row["expected"][i] != previous["expected"][i] for i in bits)):
        raise ValueError("Archived control no longer paired")


def check_margin(data, rows, candidate, control, threshold):
    counts = [sum(col) for col in zip(*(row["joint"] for row in rows))]
    def exclusive(a, b):
        return sum(n for i, n in enumerate(counts) if i & (1 << a) and not i & (1 << b))
    n = sum(counts)
    if (data["n"] != n or data["threshold"] != threshold or
            (data["gain"], data["loss"]) != (exclusive(candidate, control), exclusive(control, candidate)) or
            not 0 <= data["gain"]+data["loss"] <= data["different"] <= n or
            not 0 <= data["variance"] <= n or not abs(data["mean"]) <= n or
            not 0 <= data["tie"] <= 1 or not 0 <= data["pass"] <= 1+1e-10 or
            data["pass"]+data["tie"] > 1+1e-10):
        raise ValueError("Invalid paired marker distribution")


def transfer(data, split):
    rows, margins = data[:-2], data[-2:]
    report = order.results(rows)
    if [m["profile"] for m in margins] != list(schedule.PROFILES):
        raise ValueError("Missing conditional marker results")
    if split in ("test", "repeat"):
        previous = pair_forecast.read("options-"+split)
        if len(rows) != len(previous):
            raise ValueError("Different transfer grid")
        for row, original in zip(rows, previous):
            controls(row, original, split == "repeat")
    replies = {}
    for r in rows:
        triggered, a, b = r["replies"]
        n = sum(r["joint"]) if r["duo"] and (r["radio"] or r["local"]) else 0
        if (triggered != n or not 0 <= a <= n or not 0 <= b <= n or
                r["replies"] != replies.setdefault(order.identity(r)[1:], r["replies"])):
            raise ValueError("Opening reply outside accepted delivery or dependent on speed")
        if r["ownPlan"] != dict(identical=n, sameExit=n, sameTrace=n, sameResult=n):
            raise ValueError("Own-plan reconstruction differs from the received plan")
    for evidence in margins:
        profile = evidence["profile"]
        selected = [r for r in rows if r["profile"] == profile and r["name"] in SPLITS["replication"]]
        solo = [r for r in selected if not r["duo"]]
        radio = [r for r in selected if r["duo"] and r["radio"]]
        for k, column in (("soloHand", 0), ("soloReleased", 1)):
            check_margin(evidence[k], solo, 2, column, 185)
        for k, x, y in (("plan", 2, 3), ("vsPrior", 2, 5), ("headReply", 3, 5)):
            check_margin(evidence[k], radio, x, y, 1)
        if not isclose(evidence["vsPrior"]["mean"], evidence["headReply"]["mean"]+evidence["plan"]["mean"],
                       abs_tol=1e-8, rel_tol=0):
            raise ValueError("Different marker populations")
        result = report[profile]
        result["replies"] = [sum(x) for x in zip(*(r["replies"] for r in radio))]
        result["identicalUsingOwnPlan"] = sum(r["ownPlan"]["sameTrace"] for r in rows if r["profile"] == profile)
        expected = result["radio"]["expected"]
        result["vsPriorPP"] = (expected[2]-expected[5])*100
        result["margins"] = evidence
    return report


def screen(rebuild=None):
    result = {}
    winner = None
    for split in ("train", "validation"):
        name = "opening-"+split
        result[name] = select(read(name, winner, rebuild), split)
        winner = result[name]["winner"]
        if winner != 3:
            raise ValueError("Opening selection changed")
    for split in ("test", "repeat", "fresh"):
        result[split] = transfer(read("opening-"+split, winner, rebuild), split)
    result["later-train"] = select(read("later-train", None, rebuild), "train", later=True)
    if result["later-train"]["winner"] is not None:
        raise ValueError("Unexpected later-plan winner")
    return result


@contextmanager
def runner(rebuild):
    """Share one set of centered maps, calibrated settings and offline build."""
    if not rebuild:
        yield None
        return
    with TemporaryDirectory() as folder:
        work = Path(folder)
        graph = first_fork.build_maps(work)
        params = continuation.settings(readiness.verified()[0])
        yield lambda name, variant: schedule.run(work, graph, dict(params, Choice=name, Variant=variant))


def verified(rebuild=False):
    with runner(rebuild) as execute:
        return screen(execute)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    start = monotonic()
    for name, result in verified(args.rebuild).items():
        if args.details:
            print(name, json.dumps(result))
        elif "winner" in result:
            print(name, "winner", result["winner"], "margins",
                  [round(r["margin"], 3) for r in result["report"][1:]])
        else:
            for profile, record in result.items():
                m = record["margins"]
                print(name, profile, "passed", record["passed"], "same trace using own plan",
                      record["identicalUsingOwnPlan"], "connected", record["radio"]["hits"],
                      "opening pp", round(record["vsPriorPP"], 3), "conditional P(full > head)",
                      round(m["plan"]["pass"], 4))
    print("seconds", round(monotonic()-start, 3))
