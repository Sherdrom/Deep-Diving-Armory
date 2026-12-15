"""Replay a delivered reservation through two characters. Stop at the first different choice."""
from io import BytesIO
from itertools import islice
import json
from pathlib import Path
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent / "validation_modules"))
from math_reader import CHILD, PARENT, binary_features, context, pinned, score, weights
from reference import forward, match, model, require, strict

CAPTURE = "92b38012bb4eb9d58d98c7584700ea2d2b97d2262108ebb7ae68bbd2b95e48f7"


def check(path):
    with ZipFile(BytesIO(pinned(Path(path).read_bytes(), CAPTURE))) as z:
        parent = model(z.read("evidence/run/pending/graph.json"), PARENT)
        heads = weights(strict(pinned(z.read("evidence/run/pending/modules.json"), CHILD)))

        def lines(name, start, end):
            with z.open("evidence/run/output/b/capture/" + name + ".jsonl") as f:
                return {i: strict(row) for i, row in enumerate(islice(f, start-1, end), start)}

        joint = lines("joint0", 962, 1064)
        points = lines("spatial0", 16, 21)
        callback = lines("runtime", 743, 743)[743]
        choice = lines("events", 252, 252)[252]

    game = joint[962]["game"]
    for row in joint.values():
        require(row["game"] == game and row["actor"] == {"h0": 6929, "h1": 6944}[row["seat"]]
                and row["mode"] == "active", "scope")

    def view(i):
        obs = joint[i]["data"]
        require(joint[i]["kind"] == "observation" and joint[i+1]["kind"] == "proposal", "turn")
        return dict(obs, goal=obs["dest"] if obs["canKeep"] else None)

    def actual(i):
        x, proposal = view(i), joint[i+1]["data"]
        out = forward(parent, x, x["before"])
        for k in ("index", "choice", "goal"):
            require(out[k] == proposal[k], k)
        for k in ("scores", "after", "value", "fused", "keepScore"):
            if out[k] is not None:
                match(out[k], proposal[k], k)
        return out

    sender = actual(980)
    fused, node, _ = context(view(980), sender)
    local = binary_features("cooperation", view(980), sender)
    intent = score(heads["cooperation"], fused, node, local)
    send, receive, sent = [joint[i] for i in (991, 992, 993)]
    require([r["kind"] for r in (send, receive, sent)] == ["request", "receive", "sent"]
            and [r["seat"] for r in (send, receive, sent)] == ["h0", "h1", "h0"]
            and all((r["frame"], r["data"]["message"], r["data"]["room"]) == (95, 7, 97)
                    for r in (send, receive, sent)), "message order")
    match(send["data"]["local"], local, "cooperation input")
    match(send["data"]["score"], intent, "cooperation score")
    require(intent > 0 and send["data"]["include"] and sent["data"]["accepted"] == 1
            and send["proposal"] == joint[981]["event"] == receive["data"]["senderProposal"]
            and sender["goal"] == send["data"]["outgoing"] == receive["data"]["goal"] == 95, "delivery")

    # The old 97 reservation survives. No earlier 95 reservation, replacement message
    # or optional G2 choice intervenes before the next new task.
    prefix = [joint[i] for i in range(963, 1051) if joint[i]["seat"] == "h1"]
    require([r for r in prefix if r["kind"] == "receive"] == [receive], "other delivery")
    require(all(r["kind"] in ("receive", "keep", "end", "point_end") or
                (r["kind"] == "query" and r["data"]["reason"] == "inside" and r["data"]["score"] is None)
                for r in prefix if "module" in r), "intervening module")
    prev = view(962)
    require(prev["claim"][prev["ids"].index(95)] is None, "pre-existing claim")
    history = actual(962)["after"]
    alternate = history
    steps = [998, 1013, 1028, 1050]
    require([i for i, r in joint.items() if i > 962 and r["seat"] == "h1"
             and r["kind"] == "observation"] == steps, "missing observation")
    kept = []
    for frame, i in enumerate(steps, 95):
        x = view(i)
        require(joint[i]["frame"] == frame, "frame")
        match(x["before"], history, "original history")
        observed = actual(i)
        a, b = (x["ids"].index(room) for room in (95, 97))
        age = x["now"] - receive["data"]["now"]
        match([x["claim"][a], x["peer"][b]], [age, age], "age since delivery")
        match(x["x"][a][4:6] + x["x"][b][2:4], [age/5, 1, age/24, 1], "visible message")
        require(x["x"][b][5] == 1 and x["x"][b][4] < 1, "prior reservation")
        # Omit just the reservation. The reported room, other claims, mask and clock stay fixed.
        nodes, claims = [row[:] for row in x["x"]], x["claim"][:]
        claims[a] = None
        nodes[a][4:6] = [1, 0]
        omitted = forward(parent, dict(x, x=nodes, claim=claims), alternate)
        match(omitted["extra"], observed["extra"], "freshness and status")
        if frame < 98:
            require(observed["choice"] == omitted["choice"] == "keep"
                    and observed["goal"] == omitted["goal"] == 97 and joint[i]["taskId"] == 1
                    and x["task"]["point"] == 987 and x["task"]["phase"] == "final", "early divergence")
            kept.append(observed["goal"])
            history, alternate = observed["after"], omitted["after"]

    require(observed["goal"] == 120 and omitted["goal"] == 95, "target change")
    # Only the original branch has a physical suffix.
    require(joint[1040]["data"]["reason"] == "reached" and joint[1040]["taskId"] == 1, "old task")
    task = joint[1055]["data"]["task"]
    require((task["id"], task["seq"], task["goal"]) == (2, 2, observed["goal"])
            and task["binding"] == choice["data"]["ticket"]["binding"] == joint[1053]["data"]["binding"]
            and choice["game"] == callback["episode"] == game and choice["data"]["target"] == 120
            and callback["channel"] == "callback" and callback["frame"] == 98
            and callback["data"] == {"seat": "h1", "seq": 2, "goal": 120}, "execution")
    for i, kind, frame in [(16, "sent", 98), (17, "enter", 176), (18, "final", 176), (21, "end", 296)]:
        p = points[i]
        require((p["game"], p["actor"], p["seq"], p["kind"], p["frame"]) == (game, 6944, 2, kind, frame)
                and p["data"]["id"] == task["point"] == 1005, "point execution")
    require(points[17]["data"]["room"] == 120 and points[21]["data"]["reason"] == "timeout", "outcome")
    return dict(senderScore=intent, message=7, sharedPrefix=kept, targets=[95, 120],
                delivered=[observed["allScores"][x["ids"].index(k)] for k in (95, 120)],
                omitted=[omitted["allScores"][x["ids"].index(k)] for k in (95, 120)],
                actual=dict(goal=task["goal"], point=task["point"], entered=points[17]["frame"],
                            timeout=points[21]["frame"]), alternateGoal=omitted["goal"])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: character_team.py <signed inner ZIP>")
    print(json.dumps(check(sys.argv[1]), allow_nan=False))
