"""Conditional risk on one pinned development archive. No draws or training rows."""
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
from statistics import median
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from intent_trajectory.read import read

ARCHIVE = "92b38012bb4eb9d58d98c7584700ea2d2b97d2262108ebb7ae68bbd2b95e48f7"


def exposure(path):
    original = read(path, ARCHIVE, full=True)
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != ARCHIVE or original["trainable"] is not False:
        raise ValueError("wrong archive or scope")
    counts = Counter()
    stays, switched, cues = defaultdict(list), set(), {}
    with ZipFile(BytesIO(raw)) as z:
        for game in original["games"]:
            src = game["sources"]
            graph = z.read(src["root"] + f"graph{src['index']}.jsonl").splitlines()
            for seat, owner in game["seats"].items():
                for d in owner["decisions"]:
                    p = d["policy"]
                    if p["options"] < 2:
                        counts["singleOrEmpty"] += 1
                        continue
                    if p["keep"] is None:
                        counts["open"] += 1
                        continue
                    key = game["tag"], seat, owner["actor"], d["priorTask"], d["priorSeq"]
                    row = json.loads(graph[d["obsGraph"] - 1])
                    if (row["kind"], row["game"], row["seat"], row["actor"], row["event"]) != (
                            "observation", game["game"], seat, owner["actor"], d["obsEvent"]):
                        raise ValueError("observation identity")
                    signal = row["data"]["signal"]
                    other = [(goal,score) for goal,score,ok in
                             zip(p["legal"], p["scores"], p["mask"]) if ok]
                    if len(other)+1 != p["options"] or any(goal == p["keep"] for goal,_ in other):
                        raise ValueError("keep domain")
                    counts["keepOrChange"] += 1
                    if signal and signal["goal"] in {goal for goal,_ in other}:
                        counts["legalOtherSignal"] += 1
                        if signal["confirmed"] and not signal["covered"]:
                            counts["confirmedUncovered"] += 1
                            cues.setdefault(key, d["frame"])
                    if p["choice"] != "keep":
                        switched.add(key)
                    else:
                        # A diagnostic alternative: ordinary softmax over every legal
                        # target at every revisit. Only the observed all-keep prefix
                        # has consequences in this archive. Never roll out a new path.
                        gap = math.fsum(math.exp(score-p["keepScore"]) for _,score in other)
                        stays[key].append((d["frame"], math.log1p(gap)))
    rows = []
    for key in sorted(stays.keys()-switched):
        checks = stays[key]
        rows.append(dict(key=key, first=checks[0][0], last=checks[-1][0], n=len(checks),
                         allKeep=math.exp(-math.fsum(loss for _,loss in checks))))
    return dict(schema="intent-exposure/1", archive=ARCHIVE, trainable=False, draws=0,
                opportunities=dict(counts), cueFirst=[dict(key=k, frame=v) for k,v in sorted(cues.items())],
                changedTasks=len(switched), unchangedTasks=len(rows),
                belowHalf=sum(v["allKeep"] < .5 for v in rows),
                belowOnePercent=sum(v["allKeep"] < .01 for v in rows),
                median=median(v["allKeep"] for v in rows), tasks=rows)


if __name__ == "__main__":
    result = exposure(Path(sys.argv[1]))
    print(json.dumps(result, allow_nan=False, sort_keys=True, separators=(",", ":")))
