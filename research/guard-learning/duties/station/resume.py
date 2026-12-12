"""Judge patrol starts and interruptions from paired station samples, without running a server."""
from argparse import ArgumentParser
from collections import Counter
import json
from statistics import median

from patrol import reach
from patrol.station_draws import mobile
from station import second_contact as contact
from station.survey import samples

RESULT = reach.ROOT / "results/station/patrol-resume.jsonl"
ROLES = contact.ROLES[:2]


def request(a, previous):
    return a.action == "Patrol" and a.patrol != 0 and a.patrol == a.issued and a.seeks > previous.seeks


def recover(frames, key, leg):
    """Distinguish resuming in place from issuing a new goal after an actual transition."""
    if "interrupted" not in leg:
        return None
    trigger = leg["interrupted"]
    t = trigger["tick"]
    i = t//30
    prior = frames[i-1][2][key]
    a = frames[i][2][key]
    old = leg["goal"]
    if (a.action, a.cue) != (trigger["action"], trigger["cue"]):
        raise ValueError("Disagreement on first interruption")
    result = dict(trigger, accepted=a.accepted-prior.accepted,
                  room=a.last_report if a.accepted>prior.accepted else None)
    # This is movement request volume in a one-second bracket, not a per-frame pause duration.
    if i+1 < len(frames):
        result["seeks60"] = frames[i+1][2][key].seeks-prior.seeks
    readings = [prior]
    first_change = None
    for tick, state, nav, before in frames[i:]:
        actor, b = state[key], nav[key]
        if not mobile(actor):
            return dict(result, status="inactive", until=tick, firstChange=first_change)
        readings.append(b)
        if actor["hull"] != leg["source"] and first_change is None:
            first_change = [tick, actor["hull"]]
        if b.action == "Patrol" and b.patrol and "decision" not in result:
            result["decision"] = dict(tick=tick, goal=b.patrol)
        if not request(b, before[key]):
            continue
        if first_change:
            status = "arrived" if first_change[1] == old else "otherRoom"
        else:
            status = "resumed" if b.patrol == old else "redirected"
        continuous = all(r.path == "open" and r.end_room == old for r in readings)
        return dict(result, status=status, until=tick, firstChange=first_change,
                    nextGoal=b.patrol, sameEnd=continuous,
                    sameNode=continuous and bool(prior.node) and all(r.node == prior.node for r in readings))
    return dict(result, status="ended", until=frames[-1][0], firstChange=first_change)


def describe(row):
    frames = list(samples(row))
    roles = dict(zip(ROLES, map(str, row["ids"][:2])))
    if any(not set(roles.values()) <= nav.keys() for _, _, nav, _ in frames):
        raise ValueError("Missing elite observation")
    if any(not frames[1][2][k].observed <= set(row["entrants"]) for k in roles.values()):
        raise ValueError("Unexpected contact in first poll")
    starts = contact.patrol_starts(frames, roles)["legs"]
    if frames[-1][0] < 360:
        raise ValueError("Incomplete six-second window")
    by_role = {}
    for role, key in roles.items():
        leg = starts[role]
        origin = frames[0][1][key]["hull"]
        if leg["tick"] <= 30:
            raise ValueError("The first poll is too late for this start")
        by_role[role] = dict(origin=origin, seen=bool(frames[1][2][key].observed),
                             onset=leg["tick"], source=leg["source"], goal=leg["goal"],
                             changes=leg["changes"], pause=recover(frames,key,leg))
    return dict(seed=row["seed"], layout=row["fixture"]["layout"], last=frames[-1][0], actors=by_role)


def replay():
    original = {r["seed"]: r for r in map(json.loads,contact.RESULT.read_text().splitlines())
                if r["arm"] == "patrol"}
    for row in contact.paired_rows():
        if row["arm"] != "patrol":
            continue
        trial = describe(row)
        for role, actor in trial["actors"].items():
            leg = original[trial["seed"]]["legs"][role]
            if ((actor["onset"], actor["goal"], actor["source"], actor["changes"]) !=
                    (leg["tick"], leg["goal"], leg["source"], leg["changes"])
                    or bool(actor["pause"]) != ("interrupted" in leg)):
                raise ValueError("Source contact report disagrees")
        yield trial


def summary(rows):
    actors = [a for r in rows for a in r["actors"].values()]
    pauses = [a["pause"] for a in actors if a["pause"]]
    listeners = [a for a in actors if a["pause"] and a["pause"]["action"] == "Listen"
                 and a["pause"]["cue"] == "Report"]
    reports = [a["pause"] for a in listeners]
    early = [a for a in actors if len(a["changes"]) == 2 and a["changes"][1][0] <= 360]
    def describe_group(group):
        elapsed = [p["until"]-p["tick"] for p in group if "nextGoal" in p]
        return dict(n=len(group), outcomes=dict(Counter(p["status"] for p in group)),
                    decisions=dict(Counter(p["decision"]["tick"]-p["tick"] for p in group if "decision" in p)),
                    delay=dict(Counter(elapsed)), accepted=sum(p["accepted"] > 0 for p in group),
                    continuousEnd=sum(p.get("sameEnd", False) for p in group),
                    unchangedNode=sum(p.get("sameNode", False) for p in group),
                    seeks60=dict(Counter(p.get("seeks60") for p in group)))
    return dict(actors=len(actors), pauses=describe_group(pauses), reports=describe_group(reports),
                earlyTwo=len(early), returned=sum(a["changes"][1][1] == a["source"] for a in early),
                sameReportGoal=sum(a["pause"]["room"] == a["goal"] for a in listeners),
                listenerFirst=dict(Counter("ended" if not a["changes"] else
                                           "goal" if a["changes"][0][1] == a["goal"] else "other"
                                           for a in listeners)),
                starts={label:dict(Counter(a["onset"] for a in actors if a["seen"]==seen))
                        for label,seen in (("observed",True), ("unobserved",False))},
                medianGap=median(abs(r["actors"]["resident"]["onset"]-r["actors"]["hunter"]["onset"])
                                 for r in rows))


def verified():
    data = list(replay())
    if data != list(map(json.loads,RESULT.read_text().splitlines())):
        raise ValueError("Archived patrol-resume results differ")
    return data


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    rows = verified()
    if args.seed is None:
        for batch in (rows[:16],rows[16:]):
            print(batch[0]["seed"], json.dumps(summary(batch)))
    else:
        selected = [r for r in rows if r["seed"] == args.seed]
        if len(selected)!=1:
            parser.error("Expected a paired station opening")
        print(json.dumps(selected[0], indent=2))
