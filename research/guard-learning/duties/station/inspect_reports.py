"""Test physically inspecting a reported room before acknowledging it to the commander."""
import argparse
from pathlib import Path

from patrol.handoff import reply_fields, rows_at
from station.registered_benchmark import paired, winners
from station.station_benchmark import SETTINGS, collect
from station.station_rounds import summary, verify

SEEDS = range(9800, 9824)
TAG = "physical-report-inspection-v1"
ARMS = {"station": SETTINGS["station"], "patrol": SETTINGS["patrol"],
        "inspect": dict(SETTINGS["station"], resident="outpost inspect")}


def review(rows, assigned, build):
    verify(rows, SEEDS, ARMS, TAG, assigned)
    for row in rows:
        if row["build"] != build or "DDACOMBAT registered" not in row["combatReceipt"]:
            raise ValueError("All arms require the same registered combat implementation")
        if row["arm"] != "patrol":
            for role, ack in row["receipts"].items():
                expected = int(role == "resident" and row["arm"] == "inspect")
                if reply_fields(ack, "inspectReports")["inspectReports"] != expected:
                    raise ValueError("Incorrect room inspection policy")
            if "route=6 " not in row["receipts"]["hunter"]:
                raise ValueError("The mixed team requires a coordinated hunter")
    if assigned != SEEDS:
        return
    summary(rows)
    wins = winners(rows)
    surveys = {}
    for arm in ("station", "inspect"):
        group = [row for row in rows if row["arm"] == arm]
        reports = [reply_fields(row["final"][0], "orders checkedRooms") for row in group]
        looks = [sum(reply_fields(actor, "looks")["looks"] for actor in row["final"]) for row in group]
        surveys[arm] = sum(looks)
        print(arm, "ordered / checked", sum(r["orders"] for r in reports), sum(r["checkedRooms"] for r in reports),
              "inspections / episodes", sum(looks), sum(x > 0 for x in looks))
        if arm == "station" and any(looks):
            raise ValueError("Control used the candidate's survey")
    gains = [paired(wins, "inspect", arm, len(SEEDS))[0] for arm in ("station", "patrol")]
    print("Advance to independent confirmation:", min(gains) >= 0.10 and surveys["inspect"] > 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("collect", "report"))
    parser.add_argument("records", type=Path)
    parser.add_argument("--build", required=True)
    parser.add_argument("--chunk", type=int, choices=range(6))
    args = parser.parse_args()
    if args.chunk is not None and args.operation == "report":
        parser.error("Reporting requires the complete cohort")
    assigned = SEEDS if args.chunk is None else SEEDS[4 * args.chunk:4 * args.chunk + 4]
    if args.operation == "collect":
        collect(args.records, SEEDS, assigned, ARMS, TAG, args.build, "registered")
    review(rows_at(args.records), assigned, args.build)


if __name__ == "__main__":
    main()
