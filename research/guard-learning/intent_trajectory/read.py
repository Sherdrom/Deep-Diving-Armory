"""Trace an externally accepted capture. No extraction, imports from ZIP or model execution."""
import argparse
from collections import Counter, defaultdict
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "validation_modules")]
from native_report import custody, lifecycle, one, strict, fields, pinned, require
from modules_reader import PARENT, CHILD, index_runtime, tickets, G1, G2
from ledger import track, join_messages, summary

RECEIPT = "8b61d8315644b4ff770504b7497c1d800ba0a25fd3e03ee45fce1ad117d73166"


def ordered(game, actors, mode, end, joint, streams):
    """Verify both mirrors byte for byte, retaining per-file and shared 1-based locations."""
    counts, events, seats = Counter(), Counter(), defaultdict(list)
    frame = 0
    for line, raw in enumerate(joint, 1):
        r = strict(raw)
        s, schema = r["seat"], r["schema"]
        require(s in actors and schema in streams and frame <= r["frame"] <= end, "joint clock/seat")
        frame = r["frame"]
        i = counts[schema]
        require(i < len(streams[schema]) and streams[schema][i] == raw, "joint mirror")
        counts[schema] += 1
        events[s, schema] += 1
        fields(r, "row owner/order", game=game, actor=actors[s], event=events[s, schema],
               mode="active" if schema == G1 else mode)
        if schema == G2:
            fields(r, "joint anchor", ordinal=i+1, graphEvent=events[s, G1] or None)
        seats[s].append((line, i+1, r))
    require(all(counts[k] == len(v) for k,v in streams.items()), "truncated joint")
    return seats


def game_report(z, root, arm, index, slot, ev_all, rt_all, pid):
    tag = slot + str(index)
    mode = "shadow" if tag in ("a0", "b1") else "active"
    seed = (27255, 27262)[index]
    review = arm["rounds"][index]["intent"]["review"]
    game = review["game"]
    require(game.endswith(f"-{slot}-{index}-L") and review["mode"] == mode, "review identity")
    ev = [(i,r) for i,r in enumerate(ev_all, 1) if r["game"] == game]
    rt = [(i,r) for i,r in enumerate(rt_all, 1) if r["episode"] == game]
    require(ev and rt and all(r["pid"] == pid for _,r in ev), "process")
    meta, _ = lifecycle(ev, seed, index)
    end = meta["firstEnd"]
    start_line, start_row = one(ev, "life_start")
    ids = meta["ids"][:2]
    require(len(set(ids)) == 2, "actors")
    fields(start_row["data"], "life start", episode=game, ids=meta["ids"], rule="n8-single-life/1")
    actors = dict(zip(("h0","h1"), ids))
    seal = one(ev, "intent_seal")[1]["data"]
    fields(seal, "seal", actors=ids, episode=game, index=index, detached=True, parentDraws=0)
    fields(seal["graph"], "graph", mode="active", policy=PARENT)
    fields(seal["modules"], "heads", mode=mode, policy=CHILD)

    def lines(key):
        name = key + str(index) + ".jsonl"
        pin = arm["raw"][name]
        raw = pinned(z.read(root+"capture/"+name), pin).splitlines()
        fields(seal[key], "capture", name=name, rows=len(raw), sha=pin)
        return raw

    joint = ordered(game, actors, mode, end, lines("joint"), {G1:lines("graph"), G2:lines("modules")})
    points = list(map(strict, lines("spatial")))
    for row in points:
        fields(row, "spatial identity", game=game, actor=actors[row["seat"]])
    start, = [(i,r) for i,r in rt if r["channel"] == "starts"]
    close, = [(i,r) for i,r in rt if r["channel"] == "closure"]
    fields(start[1]["data"], "start", episode=game, ids=ids)
    fields(close[1]["data"], "closure", episode=game, lost=False, sampled=end, end=end)
    runtime = [r for _,r in rt]
    require(all(r["ordinal"] == i and 0 <= r["frame"] <= end
                for i,r in enumerate(runtime, 1)), "runtime order")
    calls, _ = index_runtime(runtime, game, actors)
    graph = [r for _,_,r in sorted(v for rows in joint.values() for v in rows if v[2]["schema"] == G1)]
    tickets(game, graph, runtime, [r for _,r in ev], None)
    endpoints = one(ev, "life_endpoint")[1]["data"]["states"]
    life = [(i,r) for i,r in ev if r["kind"] == "life_sample"]
    seats = {}
    for seat, actor in actors.items():
        state, = [x for x in endpoints if x["id"] == actor]
        dead = next((dict(frame=row["tick"], events=line) for line,row in life
                     if any(x.get("state", {}).get("id") == actor and x["state"]["dead"] is True
                            for x in row["data"]["positions"])), None)
        require(state["dead"] is bool(dead), "death evidence")
        seats[seat] = track(game, seat, actor, mode, joint[seat], calls, rt, points, end, dead)
        require(len(seats[seat]["tasks"]) == close[1]["data"]["counts"][seat], "task count")
    join_messages(seats)
    counts = summary(seats.values())
    require(counts["decisions"] == review["graph"]["proposal"] and
            counts["tasks"] == review["graph"]["commit"], "decision coverage")
    for head in ("space", "state", "cooperation", "interaction"):
        require(counts["heads"][head]["legal"] == review["heads"].get("reads."+head, 0),
                "opportunity coverage "+head)
    for field, name in (("pointsApplied","space.applied"),("runAdded","state.added"),
                        ("receives","cooperation.receive"),("messages","cooperation.sent")):
        require(counts[field] == review["heads"].get(name,0), "module effect "+name)
    for name in ("peer","claim"):
        require(counts["visibility"][name]["observed"] == review["heads"].get("observed."+name,0),
                "visible messages "+name)
    return dict(game=game, tag=tag, g2=mode, seed=seed, scope="development_only", trainable=False,
                sources=dict(root=root+"capture/", index=index, startEvents=start_line, startRuntime=start[0],
                             endRuntime=close[0], endEvents=meta["endpointLine"]),
                terminal=dict(frame=end, kind="early_terminal" if end < 5400 else "at_limit"),
                coverage=counts, seats=seats)


def examples(games):
    out = {}
    for g in games:
        for seat,t in g["seats"].items():
            who = dict(tag=g["tag"], seat=seat, actor=t["actor"])
            if not t["decisions"]:
                out.setdefault("noDecision",dict(who, messages=t["coverage"]["receives"]))
            for task in t["tasks"]:
                edge = task["end"]
                if edge["ownerProposal"] != edge["intervalProposal"]:
                    out.setdefault(edge["reason"], dict(who, task=task))
                if "afterEntryFrames" in task:
                    if "entry" not in task:
                        out.setdefault("directArrival",dict(who, task=task))
                    if "firstFinal" in task:
                        out.setdefault("finalSegment",dict(who, task=task))
            for e in t["events"]:
                if e["kind"] == "receive" and any(v.get("frame")==e["frame"]
                                                  for v in e["visibility"].values()):
                    out.setdefault("sameFrameReceive",dict(who, event=e))
                if e.get("added") and "successorJoint" in e:
                    out.setdefault("addedWithSuccessor",dict(who, event=e))
                if "unobservedAtEnd" in e:
                    out.setdefault("noSuccessor",dict(who, event=e))
    return out


def read(path, pin, full=False):
    with ZipFile(BytesIO(pinned(path.read_bytes(), pin))) as z:
        require(len(z.namelist()) == len(set(z.namelist())) and z.testzip() is None, "ZIP")
        receipt = strict(pinned(z.read("evidence/receipt.json"), RECEIPT))
        fields(receipt, "development", schema="patrol-modules-audit/1", status="MODULES_DEVELOPMENT_ONLY",
               authorized=False, trainable=False, trainingEligible=False, updates=0, trainingDraws=0, holdout=False)
        fields(receipt["study"], "models", graph=PARENT, modules=CHILD, parentDraws=0)
        require(set(receipt["arms"]) == {"a","b"}, "arms")
        pids, games = set(), []
        for slot in "ab":
            root = "evidence/run/output/" + slot + "/"
            pid = custody(z, root)["pid"]
            pids.add(pid)
            arm = receipt["arms"][slot]
            require(len(arm["rounds"]) == 2, "rounds")
            def stream(name):
                raw = pinned(z.read(root+"capture/"+name), arm["raw"][name])
                return list(map(strict, raw.splitlines()))
            ev, rt = stream("events.jsonl"), stream("runtime.jsonl")
            for index in (0, 1):
                games.append(game_report(z, root, arm, index, slot, ev, rt, pid))
            require({x["episode"] for x in rt} == {g["game"] for g in games[-2:]}, "runtime games")
        require(len(pids) == 2 and len({g["game"] for g in games}) == 4, "incomplete pair")
    total = summary(t for g in games for t in g["seats"].values())
    modes = {m:summary(t for g in games if g["g2"]==m for t in g["seats"].values())
             for m in ("shadow","active")}
    for g in games:
        for t in g["seats"].values():
            t["coverage"] = summary([t])
    sample = examples(games)
    if not full:
        for g in games:
            for t in g["seats"].values():
                for k in ("events","tasks","decisions"):
                    del t[k]
    return dict(schema="intent-trajectory/1", scope="development_only", trainable=False,
                rules=dict(g1="first_max_keep_first", space="first_legal_max",
                           binary="score>0", replay="recorded_only"),
                source=pin, receipt=RECEIPT, graph=PARENT, modules=CHILD, full=full,
                coverage=total, modes=modes, examples=sample, games=games)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("--full", action="store_true", help="include decisions, tasks and referenced events")
    args = parser.parse_args()
    report = read(args.archive, args.sha256, args.full)
    json.dump(report, sys.stdout, sort_keys=True, allow_nan=False, separators=(",", ":"))
    print()
