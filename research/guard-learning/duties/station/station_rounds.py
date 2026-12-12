"""Learn an outpost's quiet patrol interval from native paired episodes and replay its holdout."""
import argparse
from collections import Counter
import hashlib
import json
from math import comb
from pathlib import Path

from patrol.fit_squad import hull_widths
from patrol.handoff import reply_fields, rows_at
from station.station_benchmark import SETTINGS, branch_rooms, collect, fit_opening_gate, gate_outcome, post_coverage, validate

TRAIN = range(8400, 8424)
TEST = range(8600, 8624)
REPLICATION = range(8800, 8864)
WIN = ("wipe", "withdraw")
MASKS = {"rounds00", "rounds01", "rounds10", "rounds11"}


def rounds(mask):
    if mask not in MASKS:
        raise ValueError(f"Invalid schedule {mask}")
    return dict(SETTINGS["station"], resident=f"outpost {mask}")


def settings(mask=None):
    if mask is None:
        return {"slow": rounds("rounds00"), "fast": rounds("rounds11"), "station": SETTINGS["station"]}
    return {**SETTINGS, "candidate": rounds(mask)}


def wide(f):
    return hull_widths(f["layout"])[f["elite"]] >= 700


def verify(rows, seeds, arms, tag, assigned=None):
    keys = validate(rows, seeds, arms)
    if keys != {(s,a) for s in (seeds if assigned is None else assigned) for a in arms}:
        raise ValueError("Incomplete paired experiment")
    for r in rows:
        ack = r["receipts"]
        if r["study"] != tag or set(ack) != set(arms[r["arm"]]):
            raise ValueError("Wrong experiment or roster")
        for role, command in arms[r["arm"]].items():
            if command == "off":
                if "DDADUTY off" not in ack[role]:
                    raise ValueError("Ordinary control was not enabled")
                continue
            if f"role={command.split()[0]} " not in ack[role]:
                raise ValueError("Incorrect native role")
            if command.endswith("station") or "rounds" in command:
                cadence = 0
                if "rounds" in command:
                    cadence = 3 if command[-2:][wide(r["fixture"])] == "1" else 9
                if reply_fields(ack[role],"cadence")["cadence"] != cadence:
                    raise ValueError("Outpost did not acknowledge its assigned patrol interval")


def fit(rows):
    verify(rows, TRAIN, settings(), "quiet-train")
    samples = {}
    for r in rows:
        sample = samples.setdefault(r["seed"], {"wide":wide(r["fixture"])})
        sample[r["arm"]] = r["end"] in WIN
    def choose(group):
        return "fast" if sum(s["fast"]-s["slow"] for s in group) > 0 else "slow"
    groups = [[s for s in samples.values() if s["wide"] == w] for w in (False,True)]
    if not all(groups):
        raise ValueError("Both compartment widths need observations")
    bits = "".join(str(int(choose(group)=="fast")) for group in groups)
    return dict(policy="rounds"+bits, build=rows[0]["build"],
                groups=[dict(n=len(group), **{a:sum(s[a] for s in group) for a in settings()}) for group in groups],
                leaveOneOutWins=sum(s[choose(group[:i]+group[i+1:])] for group in groups for i,s in enumerate(group)))


def summary(rows):
    for arm in dict.fromkeys(r["arm"] for r in rows):
        group = [r for r in rows if r["arm"] == arm]
        statuses = [r["final"][0] for r in group if " rounds=" in r["final"][0]]
        print(arm, dict(Counter(r["end"] for r in group)),
              "coverage", round(sum(map(post_coverage,group))/len(group),3),
              "readable",len(statuses),"episodes with dispatch/completion",
              [sum(reply_fields(s,key)[key]>0 for s in statuses) for key in ("rounds","roundsDone")])


def report(rows, model, tag, seeds=TEST):
    verify(rows, seeds, settings(model["policy"]), tag)
    if rows[0]["build"] != model["build"]:
        raise ValueError("Training and confirmation used different binaries")
    summary(rows)
    paired = {arm:{r["seed"]:r["end"] in WIN for r in rows if r["arm"] == arm} for arm in settings(model["policy"])}
    passed = True
    for arm in SETTINGS:
        diffs = Counter(int(paired["candidate"][s])-int(paired[arm][s]) for s in seeds)
        up,down = diffs[1],diffs[-1]
        n = up+down
        p = min(1,2*sum(comb(n,k) for k in range(min(up,down)+1))/2**n)
        delta = (up-down)/len(seeds)
        passed &= delta > 0 if arm == "station" else delta >= .10 and p < .05/3
        print("candidate vs",arm,"discordant",up,down,"delta",delta,"p",p)
    print("Promotion gate passed:",passed)


def screen(directory, model_path):
    model = json.loads(model_path.read_text())
    tag = hashlib.sha256(model_path.read_bytes()).hexdigest()
    training_path = directory/"station-rounds-train.jsonl"
    if hashlib.sha256(training_path.read_bytes()).hexdigest() != model["trainingSha256"]:
        raise ValueError("Spacing model and training data do not match")
    groups = []
    for path,seeds in ((training_path,TRAIN),(directory/"station-rounds-holdout.jsonl",TEST),
                       (directory/"station-rounds-replication.jsonl",REPLICATION)):
        rows = rows_at(path)
        training = seeds == TRAIN
        verify(rows,seeds,settings(None if training else model["policy"]),"quiet-train" if training else tag)
        if rows[0]["build"] != model["build"]:
            raise ValueError("Opening screen requires the same binary in every cohort")
        paired = {}
        for r in rows:
            f = r["fixture"]
            broad = wide(f)
            selected = "fast" if model["policy"][-2:][broad] == "1" else "slow"
            on = selected if training else "candidate"
            if r["arm"] not in ("station",on):
                continue
            features = (broad, f["elite"] in branch_rooms(f["layout"]))
            sample = paired.setdefault(r["seed"], {"x":features})
            sample["rounds" if r["arm"] == on else "station"] = r["end"] in WIN
        groups.append(list(paired.values()))
    training = groups[0] + groups[1]
    def fit(ss):
        return fit_opening_gate(ss,"rounds","station")
    def score(w,s):
        return gate_outcome(w,s,"rounds","station")
    weights = fit(training)
    print("weights",weights,"training wins",sum(score(weights,s) for s in training),
          "fixed rounds",sum(s["rounds"] for s in training),
          "leave-one-opening-out",sum(score(fit(training[:i]+training[i+1:]),s) for i,s in enumerate(training)))
    print("retrospective replay",sum(score(weights,s) for s in groups[2]),"fixed rounds",sum(s["rounds"] for s in groups[2]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("train","fit","confirm","report","screen"))
    parser.add_argument("records",type=Path)
    parser.add_argument("--model",type=Path)
    parser.add_argument("--block",type=int,choices=range(3))
    parser.add_argument("--part",choices=("first","last"),help="Collect four complete openings inside the assigned block")
    parser.add_argument("--replication",action="store_true",help="Use the independent 64-opening cohort for confirmation or reporting")
    parser.add_argument("--chunk",type=int,choices=range(16),help="Collect four consecutive replication openings")
    args = parser.parse_args()
    if args.phase != "train" and args.model is None:
        parser.error("--model is required for fitting, confirmation and reporting")
    if args.phase in ("fit","report","screen") and args.block is not None:
        parser.error("Fitting, reporting and screening require complete cohorts")
    if args.part and args.block is None:
        parser.error("--part needs a collection block")
    if args.replication and (args.phase not in ("confirm","report") or args.block is not None):
        parser.error("The replication uses confirm/report and optional four-opening chunks")
    if args.chunk is not None and (not args.replication or args.phase != "confirm"):
        parser.error("--chunk requires confirm --replication")
    if args.phase == "screen":
        screen(args.records,args.model)
        return
    if args.phase == "fit":
        rows = rows_at(args.records)
        model = fit(rows)
        model["trainingSha256"] = hashlib.sha256(args.records.read_bytes()).hexdigest()
        with args.model.open("x") as out:
            print(json.dumps(model,indent=2),file=out)
        summary(rows)
        print(model)
        return
    training = args.phase == "train"
    seeds = TRAIN if training else REPLICATION if args.replication else TEST
    model = None if training else json.loads(args.model.read_text())
    tag = "quiet-train" if training else hashlib.sha256(args.model.read_bytes()).hexdigest()
    arms = settings(None if training else model["policy"])
    if args.phase == "report":
        report(rows_at(args.records), model, tag, seeds)
        return
    assigned = seeds if args.block is None else seeds[8*args.block:8*(args.block+1)]
    if args.part:
        assigned = assigned[:4] if args.part == "first" else assigned[4:]
    if args.chunk is not None:
        assigned = seeds[4*args.chunk:4*(args.chunk+1)]
    collect(args.records,seeds,assigned,arms,tag,model["build"] if model else None)
    verify(rows_at(args.records),seeds,arms,tag,assigned)


if __name__ == "__main__":
    main()
