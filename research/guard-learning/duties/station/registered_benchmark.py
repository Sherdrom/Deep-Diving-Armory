"""Compare mixed roles with identical native combat arbitration in all five arms."""
import argparse
import hashlib
from math import comb
from pathlib import Path

from patrol.handoff import reply_fields, rows_at
from station.station_benchmark import SETTINGS, collect
from station.station_rounds import WIN, summary, verify

SEEDS = range(9600,9624)
ARMS = {**SETTINGS,"sweep":dict(SETTINGS["station"],resident="outpost sweep")}
TAG = "registered-physical-safety-v1"

HOLDOUT = range(9200,9264)
EXPERIMENT = "18f67bd552f1c7c9cfa35980669cfa0ec3e3690fb721c4cc1f2687011ffd7a4d"
DEVELOPMENT_SHA256 = "23f5e59df2e9e6a4154803ba4b40e1cc899ee50a8a890de04905e1b99753f55f"
RELEASE = "693e9a21a1a8e96b4db65353da9e1d93a48e011415c7b1380a8bc147e268c7f4"


def check(rows,seeds,arms,tag,assigned,build):
    verify(rows,seeds,arms,tag,assigned)
    if any(r["build"] != build for r in rows):
        raise ValueError("Expected the frozen server in every opening")
    for r in rows:
        hunter = r["receipts"]["hunter"]
        if ("route=6 " in hunter) != (r["arm"] in ("station","shipping","sweep","current")):
            raise ValueError("Hunter route does not match the assigned policy")
        if r["arm"] == "sweep" and reply_fields(r["receipts"]["resident"],"sweep cadence squadSteps") != {
                "sweep":1, "cadence":1, "squadSteps":0}:
            raise ValueError("Missing native receipt for the relief commander")


def winners(rows):
    return {a:{r["seed"] for r in rows if r["arm"] == a and r["end"] in WIN}
            for a in sorted({r["arm"] for r in rows})}


def select(rows):
    wins = winners(rows)
    best = max(("station","sweep"),key=lambda a:len(wins[a]))
    return best if len(wins[best]) > len(wins["rule"]) and len(wins[best]) >= max(
        len(wins["patrol"]),len(wins["current"])) else None


def paired(wins,candidate,arm,size):
    up = len(wins[candidate] - wins[arm])
    down = len(wins[arm] - wins[candidate])
    n = up+down
    p = min(1.0,2*sum(comb(n,k) for k in range(min(up,down)+1))/2**n)
    delta = (up-down)/size
    print(candidate,"vs",arm,"discordant",up,down,"delta",round(delta,4),"p",round(p,6))
    return delta,p


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation",choices=("collect","report","confirm","previous","judge"))
    parser.add_argument("path",type=Path)
    parser.add_argument("--build",required=True)
    parser.add_argument("--chunk",type=int,choices=range(16))
    parser.add_argument("--development",type=Path)
    parser.add_argument("--previous",type=Path,help="Complete shipping-default records when judging")
    args = parser.parse_args()
    if args.operation == "report" and args.chunk is not None:
        parser.error("Reporting needs the whole development cohort")
    if args.operation in ("confirm","previous","judge"):
        if not args.development:
            parser.error("Confirmation needs the complete frozen development cohort")
        if hashlib.sha256(args.development.read_bytes()).hexdigest() != DEVELOPMENT_SHA256:
            parser.error("Development records differ from the committed selection cohort")
        development = rows_at(args.development)
        check(development,SEEDS,ARMS,TAG,SEEDS,EXPERIMENT)
        candidate = select(development)
        if candidate is None:
            parser.error("No candidate passed development")
        if args.operation == "judge" and (args.chunk is not None or not args.previous):
            parser.error("Judging needs both complete holdout files")
        tag = TAG+"-holdout-"+candidate
        arms = {a:ARMS[a] for a in ("rule","current","patrol","station",candidate)}
        shipping = {"shipping":SETTINGS["station"]}
        old = args.operation == "previous"
        build = RELEASE if old else EXPERIMENT
        if build != args.build:
            parser.error("Build differs from the preregistered version")
        assigned = HOLDOUT if args.chunk is None else HOLDOUT[4*args.chunk:4*args.chunk+4]
        if args.operation != "judge":
            collect(args.path,HOLDOUT,assigned,shipping if old else arms,tag,build)
        rows = rows_at(args.path)
        check(rows,HOLDOUT,shipping if old else arms,tag,assigned,build)
        if args.operation == "judge":
            previous = rows_at(args.previous)
            check(previous,HOLDOUT,shipping,tag,HOLDOUT,RELEASE)
            summary(rows+previous)
            wins = winners(rows+previous)
            passed = True
            for arm in sorted(wins.keys() - {candidate}):
                delta,p = paired(wins,candidate,arm,len(HOLDOUT))
                passed &= delta > 0 if arm in ("station","shipping") else delta >= .10 and p < .05/3
            print("Promotion gate passed:",passed)
        return
    if args.build != EXPERIMENT or args.chunk is not None and args.chunk >= 6:
        parser.error("The development cohort has six chunks on the frozen experimental binary")
    assigned = SEEDS if args.chunk is None else SEEDS[4*args.chunk:4*args.chunk+4]
    if args.operation == "collect":
        collect(args.path,SEEDS,assigned,ARMS,TAG,args.build)
    rows = rows_at(args.path)
    check(rows,SEEDS,ARMS,TAG,assigned,args.build)
    summary(rows)
    if assigned == SEEDS:
        wins = winners(rows)
        best = max(("station","sweep"),key=lambda a:len(wins[a]))
        for arm in sorted(wins.keys()-{best}):
            paired(wins,best,arm,len(SEEDS))
        print("Advance:",select(rows) or "none")


if __name__ == "__main__":
    main()
