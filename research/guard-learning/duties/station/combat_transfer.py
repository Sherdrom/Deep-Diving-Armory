"""Isolate combat objective registration on the packaged DLL and identical mixed-team tactics."""
import argparse
from pathlib import Path

from patrol.handoff import rows_at
from station.registered_benchmark import paired, winners
from station.station_benchmark import SETTINGS, collect
from station.station_rounds import post_coverage, summary, verify

BUILD = "cd6765bb563fd7764b7ff39c8ab5545fecb4bbfd36717212890aec72b716f507"
TAG = "combat-executor-transfer-v1"
SEEDS = range(10200,10264)
ARMS = {mode:SETTINGS["station"] for mode in ("private","registered")}


def review(rows, assigned):
    verify(rows,SEEDS,ARMS,TAG,assigned)
    for row in rows:
        if (row["build"] != BUILD or "DDACOMBAT "+row["arm"] not in row["combatReceipt"]
                or "route=6 " not in row["receipts"]["hunter"]):
            raise ValueError("Mismatched combat mode, build or hunter policy")
    if assigned != SEEDS:
        return
    summary(rows)
    delta, p = paired(winners(rows),"registered","private",len(SEEDS))
    occupancy = {a:sum(post_coverage(r) for r in rows if r["arm"]==a)/len(SEEDS) for a in ARMS}
    print("Executor acceptance:",delta >= .10 and p < .05 and occupancy["registered"] >= occupancy["private"] - .05)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation",choices=("collect","report"))
    parser.add_argument("path",type=Path)
    parser.add_argument("--chunk",type=int,choices=range(16))
    args = parser.parse_args()
    if args.operation == "report" and args.chunk is not None:
        parser.error("Reporting needs all 64 pairs")
    assigned = SEEDS if args.chunk is None else SEEDS[4*args.chunk:4*args.chunk+4]
    if args.operation == "collect":
        collect(args.path,SEEDS,assigned,ARMS,TAG,BUILD,{a:a for a in ARMS})
    review(rows_at(args.path),assigned)


if __name__ == "__main__":
    main()
