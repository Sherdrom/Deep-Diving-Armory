"""Describe a verified first batch. No game, update, new rollout or writes."""
from collections import Counter
from pathlib import Path
import argparse
import json
import math
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "validation_g3"))
import review_step
from g3_reader import SEATS, TAGS, check_evidence, distribution, eq, fields, old, reference, require


def compare(tag, seat, observation, proposal, parent, candidate):
    """Hold the entire prefix, action set and draw fixed for each individual opportunity."""
    behavior = proposal["g3"]
    view = dict(observation, goal=observation["dest"] if observation["canKeep"] else None)
    keep = view["ids"][view["goal"]] if view["canKeep"] else None

    def choose(weights, memory):
        result = reference.forward(weights, view, memory)
        picked = distribution(tag=tag, seat=seat, nextDraw=behavior["draw"],
                              legal=view["legal"], mask=view["mask"], signal=view["signal"],
                              keep=keep, keepScore=result["keepScore"], scores=result["scores"],
                              cueUsed=False)  # Only open and the first eligible cue are sampled.
        return picked, result["value"]

    before = view["before"]
    actual, value = choose(parent, before)
    fields(proposal, "original selection", **{k: actual[k] for k in ("index", "choice", "goal")})
    check_evidence(behavior, actual["g3"])
    reference.match(value, proposal["value"], "original value")
    updated, estimate = choose(candidate, before)
    cleared = choose(parent, reference.ZERO)[0] if any(before) else actual

    def masses(row):
        return [row["g3"]["pKeep"] or 0.] + row["g3"]["p"]

    tv = .5 * math.fsum(abs(p-q) for p, q in zip(masses(actual), masses(updated)))
    return dict(valueBefore=value, valueAfter=estimate, totalVariation=tv, nonzeroHistory=any(before),
                probChange=abs(actual["g3"]["chosenProb"] - updated["g3"]["chosenProb"]),
                differentAfterUpdate=updated["goal"] != actual["goal"],
                typeAfterUpdate=updated["choice"] != actual["choice"],
                differentWithoutHistory=cleared["goal"] != actual["goal"],
                typeWithoutHistory=cleared["choice"] != actual["choice"],
                holdWithoutHistory=(cleared["choice"] == "keep") != (actual["choice"] == "keep"))


def game(tag, source, episode, verify, models, gaps):
    """Count tasks, calls and actual sampled decisions separately."""
    stats = Counter(games=1, wins=int(verify["win"]), frames=verify["frame"],
                    cap=int(verify["frame"] == 5400), ladderOpportunities=0)
    states, heard, shifts, drawers = {}, set(), [], set()
    sampled, active = set(), {}
    # A proposal can carry the OLD task id. Resolve the new task only at commit.
    for raw in source:
        row = json.loads(raw)
        k, s, d = row["kind"], row["seat"], row["data"]
        fields(row, "graph episode", game=episode, mode="active")
        require(s in SEATS, "seat")
        key = (s, row["actor"], row["taskId"], row["seq"])
        if k == "observation":
            states[s] = d
        elif k == "proposal":
            view = states.pop(s)
            behavior = d["g3"]
            eq(behavior["tag"], tag, "game order")
            stats["decisions"] += 1
            stats[behavior["reason"]] += 1
            if view["canKeep"] and any(view["mask"]):
                stats["canRetarget"] += 1
                stats["retargeted"] += int(d["choice"] != "keep")
            if behavior["reason"] == "greedy":
                options = [d["keepScore"]] + [v for v, ok in zip(d["scores"], view["mask"]) if ok]
                top, second = sorted(options, reverse=True)[:2]
                gaps.append(top - second)
            if behavior["draw"] is not None:
                why = behavior["reason"]
                require(why in ("open", "cue"), "unexpected draw")
                drawers.add(s)
                if d["choice"] != "keep":
                    sampled.add((s, row["event"]))
                stats["samples"] += 1
                stats[s] += 1
                stats[why + "." + d["choice"]] += 1
                if models:
                    diff = compare(tag, s, view, d, *models)
                    # Only a retrospective label. Neither policy gets to see it.
                    frames = verify["frame"] - row["frame"]
                    require(frames >= 0, "sample after terminal")
                    diff["outcome"] = (1 if verify["win"] else -1) * .99**(frames/60.)
                    shifts.append(diff)
        elif k == "listen" and d["keep"]:
            heard.add(key)
        elif k in ("commit", "keep", "enter_room", "end"):
            stats[k] += 1
            if k == "end":
                stats["end." + d["reason"]] += 1

        if k == "commit" and (s, d["proposal"]) in sampled:
            sampled.remove((s, d["proposal"]))
            require(key not in active, "duplicate task")
            active[key] = dict(frame=row["frame"], event=d["proposal"], returned=False, sent=False)
            stats["sampledCommits"] += 1
        elif key in active:
            task = active[key]
            if k == "return" and d["proposal"] == task["event"]:
                task["returned"] = True
            elif k == "seek" and d["sent"]:
                task["sent"] = True
            elif k == "end":
                require(task["returned"], "unconfirmed selection")
                if not task["sent"]:
                    stats["noSeek"] += 1
                    if row["frame"] == task["frame"] and d["reason"] == "safety":
                        stats["immediateSafety"] += 1
                del active[key]
    require(not sampled and not active, "unsettled sampled decision")
    require(not states and stats["end"] == stats["commit"], "incomplete task accounting")
    stats["keptWhileListening"] = len(heard)
    stats["zeroSampleSeats"] = len(SEATS) - len(drawers)
    return stats, shifts


def execute(stats, source, episode):
    for raw in source:
        row = json.loads(raw)
        fields(row, "module episode", game=episode, mode="active")
        k, d = (row["module"], row["kind"]), row["data"]
        if k == ("space", "point"):
            stats["pointUsed"] += int(d["applied"])
        elif k == ("cooperation", "receive"):
            stats["messagesReceived"] += 1
            stats["targetsReceived"] += int(d["goal"] is not None)
        elif k == ("state", "query"):
            stats["paceAdded"] += int(d["added"])
        elif k == ("interaction", "ladder"):
            stats["ladderOpportunities"] += 1


def models_at_step(verified):
    parent = reference.model((ROOT / "intent_graph/model.json").read_bytes(), old.PARENT)
    raw = review_step.read(review_step.REG / "step-0001/readouts.json", verified["readouts"])
    child = json.loads(raw)
    # The common score bias is unchanged. Only these last two rows differ.
    return parent, dict(parent, score=[child["score"] + [parent["score"][0][-1]]],
                        value=[child["value"]])


def report(path, review, approval, probe):
    verified = review_step.audit(path, review, approval)
    saved = review_step.read(review_step.REG / "step-0001/receipt.json", verified["receipt"])
    proofs = json.loads(saved)["games"]
    parent, candidate = models_at_step(verified)
    models = (parent, candidate) if probe else None
    differences = {}
    for key in ("score", "value"):
        old_row, new_row = parent[key][0], candidate[key][0]
        differences[key] = dict(changed=sum(a != b for a, b in zip(old_row, new_row)),
                                norm=math.dist(old_row, new_row))
    lanes = {s: Counter() for s in "abcd"}
    shifts, games, gaps = [], [], []
    with zipfile.ZipFile(path) as archive:
        for tag, proof in zip(TAGS, proofs):
            lane, i = tag[0], int(tag[1:])
            root = f"evidence/run/output/{lane}/"
            episode = json.loads(archive.read(root + "jobs.json"))[i]["episode"]
            with archive.open(root + f"capture/graph{i}.jsonl") as data:
                counts, changes = game(tag, data, episode, proof["terminal"], models, gaps)
            for s in SEATS:
                eq(counts[s], proof["seats"][s]["samples"], "signed sample count")
            with archive.open(root + f"capture/modules{i}.jsonl") as data:
                execute(counts, data, episode)
            lanes[lane].update(counts)
            games.append(dict(tag=tag, **proof["terminal"], stats=dict(counts)))
            shifts.extend(changes)

    total = Counter()
    for counts in lanes.values():
        total.update(counts)
    eq([total["games"], total["wins"], total["samples"]],
       [100, verified["wins"], verified["samples"]], "signed totals")
    eq(total["sampledCommits"] + total["cue.keep"], total["samples"], "adoption")
    by_outcome = Counter()
    for row in games:
        by_outcome["win" if row["win"] else "loss"] += row["stats"]["samples"]
    result = dict(schema="first-g3-report/1", verified=verified, games=games, samplesByResult=by_outcome,
                  totals=dict(total), lanes=lanes, readoutChanges=differences,
                  gamesWithImmediateSafety=sum(bool(g["stats"].get("immediateSafety")) for g in games))
    if models:
        # The last policy input is tanh. A pairwise gap can shrink by at most
        # 2 ||delta||_1, plus a margin for the verified score tolerance.
        limit = 2 * math.fsum(abs(a-b) for a, b in zip(parent["score"][0], candidate["score"][0]))
        eq(len(gaps), total["greedy"], "deterministic coverage")
        eq(len(shifts), total["samples"], "sample coverage")
        result["fixedObservations"] = {
            "sameDrawChanges": sum(x["differentAfterUpdate"] for x in shifts),
            "changedTaskType": sum(x["typeAfterUpdate"] for x in shifts),
            "nonzeroHistory": sum(x["nonzeroHistory"] for x in shifts),
            "clearHistoryChanges": sum(x["differentWithoutHistory"] for x in shifts),
            "clearHistoryTaskType": sum(x["typeWithoutHistory"] for x in shifts),
            "clearHistoryHoldChanges": sum(x["holdWithoutHistory"] for x in shifts),
            "greedyMaxGapShift": limit,
            "greedyMinimumGap": min(gaps) if gaps else None,
            "greedyCertifiedUnchanged": sum(v > limit + 1e-9 for v in gaps),
            "meanAbsChosenProbabilityChange": math.fsum(x["probChange"] for x in shifts) / len(shifts),
            "meanValueShift": math.fsum(x["valueAfter"]-x["valueBefore"] for x in shifts) / len(shifts),
            "sampleMSE": {t: math.fsum((x[t]-x["outcome"])**2 for x in shifts) / len(shifts)
                          for t in ("valueBefore", "valueAfter")},
            "meanTotalVariation": math.fsum(x["totalVariation"] for x in shifts) / len(shifts),
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("review_sha256")
    parser.add_argument("approval_sha256")
    parser.add_argument("--probe", action="store_true", help="also compare fixed observations")
    args = parser.parse_args()
    summary = report(args.archive, args.review_sha256, args.approval_sha256, args.probe)
    sys.stdout.buffer.write(review_step.encode(summary))
