"""Collect paired elite relief patrols and independently rejudge native round traces."""
import argparse
from collections import Counter
from math import comb
from pathlib import Path

from patrol.handoff import reply_fields, rows_at
from station.station_benchmark import SETTINGS, collect
from station.station_rounds import WIN, summary, verify

DEVELOPMENT = range(9000, 9024)
CONFIRMATION = range(9200, 9264)
SQUAD_DEVELOPMENT = range(9400, 9424)


def arms(seeds, squad):
    controls = dict(SETTINGS)
    if seeds != CONFIRMATION:
        del controls["current"]
    if not squad or seeds == SQUAD_DEVELOPMENT:
        controls["sweep"] = dict(controls["station"], resident="outpost sweep")
    if squad:
        controls["squad"] = {k:v.replace("station","sweep2") for k,v in controls["station"].items()}
    return controls


def report(rows, seeds, assigned, squad):
    settings = arms(seeds,squad)
    verify(rows, seeds, settings, "elite-relief-v2" if squad else "elite-relief-v1", assigned)
    candidate = "squad" if squad else "sweep"
    wins = {arm: set() for arm in settings}
    for row in rows:
        if row["end"] in WIN:
            wins[row["arm"]].add(row["seed"])
        receipt = row["receipts"]["resident"]
        if row["arm"] in ("sweep","squad") and reply_fields(receipt, "sweep cadence") != {"sweep": 1, "cadence": 1}:
            raise ValueError("Commander did not acknowledge the relief patrol")
        if row["arm"] == "squad" and any(reply_fields(s,"squadSteps")["squadSteps"] != 1 for s in row["receipts"].values()):
            raise ValueError("Squad not registered for footstep checks")
    summary(rows)
    passed = True
    for arm in sorted(settings.keys() - {candidate}):
        up = len(wins[candidate] - wins[arm])
        down = len(wins[arm] - wins[candidate])
        n = up + down
        p = min(1, 2 * sum(comb(n,i) for i in range(min(up,down)+1)) / 2**n)
        delta = (up-down)/len(assigned)
        print(candidate,"vs",arm,"discordant wins/losses",up,down,"delta",delta,"p",p)
        passed &= delta > 0 if arm == "station" else delta >= .10 and p < .05/3
    if assigned == seeds:
        if seeds != CONFIRMATION:
            print("Advance to confirmation:", all(len(wins[candidate]) > len(wins[a]) for a in ("station","rule"))
                  and len(wins[candidate]) >= len(wins["patrol"]))
        else:
            print("Promotion criteria passed:",passed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("collect", "report"))
    parser.add_argument("records", type=Path)
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--squad", action="store_true", help="Evaluate the three-role footstep acknowledgement variant")
    parser.add_argument("--chunk", type=int, help="Zero-based block of four complete openings")
    parser.add_argument("--build", help="Required SHA-256 of the frozen development build for confirmation")
    args = parser.parse_args()
    seeds = CONFIRMATION if args.confirm else SQUAD_DEVELOPMENT if args.squad else DEVELOPMENT
    if args.chunk is not None and not 0 <= args.chunk < len(seeds)//4:
        parser.error("Chunk outside cohort")
    if args.confirm and not args.build:
        parser.error("Confirmation requires the development build hash")
    assigned = seeds if args.chunk is None else seeds[4*args.chunk:4*args.chunk+4]
    if args.operation == "collect":
        collect(args.records, seeds, assigned, arms(seeds,args.squad),
                "elite-relief-v2" if args.squad else "elite-relief-v1", args.build)
    rows = rows_at(args.records)
    if args.build and any(row["build"] != args.build for row in rows):
        raise ValueError("Unexpected server build")
    report(rows, seeds, assigned,args.squad)


if __name__ == "__main__":
    main()
