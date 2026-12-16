"""Stream native pre-decision events. No archive content is extracted to disk."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = Path.home() / "Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-g3-ig390c14dab3f56.zip"


def summary(values):
    if not values:
        return {"n": 0}
    v = np.asarray(values, dtype=float)
    if not np.isfinite(v).all():
        raise ValueError("non-finite sample")
    return dict(n=len(v), mean=float(v.mean()), variance=float(v.var()),
                **dict(zip(["min", "p10", "median", "p90", "max"], np.quantile(v, [0, .1, .5, .9, 1]).tolist())))


def calibrate(archive):
    counts, samples = Counter(), defaultdict(list)
    games, previous, last_update = set(), {}, {}
    seconds = 0.
    with ZipFile(archive) as z:
        files = sorted(name for name in z.namelist() if Path(name).match("graph*.jsonl"))
        for name in files:
            with z.open(name) as stream:
                for line in stream:
                    if b'"observation"' not in line:
                        continue
                    row = json.loads(line)
                    if row["kind"] != "observation":
                        continue
                    if row["schema"] != "intent-graph/1":
                        raise ValueError(name)
                    key = row["game"], row["seat"], row["actor"]
                    games.add(key[0])
                    d = row["data"]
                    now = d["now"]
                    counts["views"] += 1
                    for k in ("vitality", "maximum", "oxygen"):
                        if d[k] is not None:
                            samples[k].append(d[k])
                    path = {False: "blocked", True: "open", None: "unknown"}[d["path"]]
                    counts[path] += 1
                    if d["canKeep"]:
                        counts["active"] += 1
                        counts["active_"+path] += 1
                    if (signal := d["signal"]) is not None:
                        counts["signal"] += 1
                        counts["confirmed"] += bool(signal["confirmed"])
                        counts["covered"] += bool(signal["covered"])
                        for k in ("age", "duration"):
                            samples[k].append(signal[k])
                    old = previous.get(key)
                    previous[key] = d
                    if old is None:
                        continue
                    dt = now - old["now"]
                    if dt < 0 or d["ids"] != old["ids"]:
                        raise ValueError("non-monotone time or changed room order")
                    if dt == 0:
                        continue
                    seconds += dt
                    samples["dt"].append(dt)
                    # Do not splice gaps across tasks, point rebindings or actors.
                    t, prior = d["task"], old["task"]
                    if (d["canKeep"] and old["canKeep"] and t and prior and
                            all(t[k] == prior[k] for k in ("id", "goal", "point"))):
                        i = d["dest"]
                        if i < 0 or i != old["dest"] or d["ids"][i] != t["goal"]:
                            raise ValueError("destination mismatch")
                        speed = (old["gap"][i] - d["gap"][i]) / dt
                        samples["signedSpeed"].append(speed)
                        if speed > 0:
                            samples["positiveSpeed"].append(speed)
                    for k in ("claim", "peer"):
                        # A broadcast refreshes a timestamp even when both observed ages are equal.
                        updated = [a for a,b in zip(d[k], old[k])
                                   if a is not None and (b is None or a < b + dt - 1e-4)]
                        samples[k+"Updates"].append(len(updated))
                        samples[k+"Age"].extend(updated)
                        if updated:
                            counts[k] += 1
                            if (key,k) in last_update:
                                samples[k+"Interval"].append(now-last_update[key,k])
                            last_update[key,k] = now
    n = counts["views"]
    return dict(archive=archive.name, files=len(files), games=len(games), actors=len(previous),
                observations=n, actorSeconds=seconds, counts=dict(counts),
                blocked=counts["blocked"]/n, unknown=counts["unknown"]/n,
                activeBlocked=counts["active_blocked"]/counts["active"],
                activeUnknown=counts["active_unknown"]/counts["active"],
                signal=counts["signal"]/n, confirmed=counts["confirmed"]/counts["signal"],
                covered=counts["covered"]/counts["signal"],
                claimHz=counts["claim"]/seconds, peerHz=counts["peer"]/seconds,
                **{k:summary(v) for k,v in sorted(samples.items())})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    result = calibrate(parser.parse_args().archive)
    path = ROOT/"data/calibration.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")
    print(path, result["games"], result["observations"])
