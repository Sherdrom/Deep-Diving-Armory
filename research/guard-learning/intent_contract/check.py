"""Read-only contract check. No archives, optimizer steps, or native entry points."""
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if not __package__:
    sys.path.insert(0, str(ROOT))

from intent import bank, model, perception
from intent.model import check
from policy110 import head as route

TABLE_SHA = "0ca67f377314a820fb8411b95160716d99afb0f579a3c35ec6258f28a340cc7b"
RESERVED = {"task_intent", "spatial_move", "cooperation", "state_management", "value"}


def read_table():
    raw = (HERE / "versions.json").read_bytes()
    check(sha256(raw).hexdigest() == TABLE_SHA, "unreviewed table")
    table = model.parse(raw)
    for name, digest in table["sourceSHA256"].items():
        check(sha256((ROOT / name).read_bytes()).hexdigest() == digest, "source drift: " + name)
    return table


def validate(t):
    m, prefix, path = t["model"], t["prefix"], t["route"]
    check(t["schema"] == "intent-contract/1" and m["schema"] == model.SCHEMA
          and prefix["version"] == m["features"] == model.FEATURES, "schema")
    check(tuple(m["enter"]) == perception.Observation._fields
          and tuple(m["return"]) == perception.Outcome._fields
          and m["memoryKey"] == ["game", "seat"] and tuple(m["seats"]) == perception.SEATS, "timing")
    cols = prefix["columns"]
    check(len(cols) == m["width"] == model.WIDTH == 16 and
          tuple(c["name"] for c in cols) == perception.COLUMNS, "ordered prefix")
    check(path["schema"] == route.SCHEMA and path["version"] == "route-descriptor/1"
          and path["step"] == 219 and path["model"] == model.ROUTE and path["maxK"] == 64
          and path["base"] == [1, 0, 0, 4, 1, .5] and path["parameters"] == 64, "route identity")
    check(tuple(c["name"] for c in path["columns"]) == perception.COLUMNS[10:] and
          [c["source"] for c in cols[10:]] == [f"selected[{i}]" for i in range(6)], "route order")
    for block in (prefix, path):
        check(block["time"] and all(c["i"] == i and c["unit"] and c["source"] and
              (c.get("mask") or block.get("mask")) for i, c in enumerate(block["columns"])), "metadata")
    profiles, heads = t["profiles"], t["heads"]
    check(tuple(m["defaultHeads"]) == model.DEFAULT_HEADS and tuple(m["tensors"]) == model.TRUNK
          and profiles["legacy"]["loss"] == {"renew": 1, "move": .35}, "legacy profile")
    trial = profiles["trial"]
    check(trial["loss"] == {"reconsider": 1, "renew": .15, "move": .15}
          and trial["proposer"] == "reconsider" and trial["trigger"] == "adjusted_logit>=0"
          and trial["eligibility"]["minFrames"] == 60 and trial["eligibility"]["maxPerTicket"] == 1,
          "trial profile")
    check(set(heads) == RESERVED | set(trial["loss"]) | {"route"} and
          {n for n, h in heads.items() if h["role"] == "execution" and h["status"] != "reserved-off"}
          == {"reconsider", "route"}, "control boundary")
    for name, h in heads.items():
        check(all(h[k] for k in ("frequency", "mask", "fallback", "label")) and
              h["module"] in t["modules"] and (name in RESERVED) == (h["status"] == "reserved-off"),
              "head contract " + name)
    ext = t["extensions"]
    check(ext["enabled"] is False and ext["widthAdded"] == 0 and ext["status"] == "reserved-off"
          and t["migration"]["status"] == "reserved-off", "extensions closed")
    fields = ext["fields"]
    check({f["group"] for f in fields} == {"self", "space", "task", "team", "feedback"} and
          len({f["name"] for f in fields}) == len(fields) and
          all(f["version"] == f["group"]+"/1" and f["name"] not in perception.COLUMNS and
              all(f[k] for k in ("time", "source", "mask", "unit")) for f in fields), "reserved fields")
    data = t["data"]
    check(data["holdoutAllowed"] is False and data["train"]["waves"] == [1, 20] and
          data["validation"]["waves"] == [21, 25] and data["opportunities"]["trainSplit"] == "train"
          and data["replayOnly"] == ["intent-transfer/1", "intent-quad/1"], "split boundary")


def replay(t):
    """Asymmetric synthetic calls through the existing personal projection and shared forward."""
    values = [.125, .25, .375, 1/3, .625, .8]
    route.validate_input([values], [True])
    keys = perception.Observation._fields + perception.Outcome._fields
    calls = [
        ("demo", "h0", 2, 1, 10, True, 20, 7, values),
        ("demo", "h1", 3, 1, 60, True, 40, 1, [1., 0., 1., .5, .3, .2]),
        ("demo", "h0", 62, 2, 10, False, 20, 0, None),
        ("demo", "h0", 92, 3, 20, True, None, 0, None),
        ("demo", "h0", 92, 4, 20, False, None, 0, None)]
    seq = bank.project("demo", 1, [dict(zip(keys, row)) for row in calls]).sequences
    expected = [model.ZERO, (1, 0, 1, 0, 60/360, 60/360, 60/360, 0, 1, 7/64, *values),
                (1, 1, 1, 1, 30/360, 0, 90/360, 1/32, 1, 7/64, *values), (1.,)+(0.,)*15]
    check([s.x for s in seq["h0"]] == expected and seq["h1"][0].x == model.ZERO, "prefix replay")
    check([s.labels for s in seq["h0"]] == [
        {"renew": 1, "move": 0}, {"renew": 0, "move": 1}, {"renew": 1, "move": 0}, {"renew": 0}],
        "target timing")
    # Only a disposable in-memory shape fixture. It has no host or control permissions.
    dummy = model.initialize(11)
    model.attach(dummy, "reconsider")
    model.validate(dummy)
    m = t["model"]
    for name, mat in model.tensors(dummy).items():
        check([len(mat), len(mat[0])] == m["tensors"].get(name, m["binaryShape"]), "tensor "+name)
    scores = model.forward(dummy, expected[2]).logits
    check(set(scores) == set(t["profiles"]["trial"]["loss"]) and scores["reconsider"] == 0.,
          "binary shape")
    return len(calls)


def main():
    t = read_table()
    validate(t)
    print(json.dumps(dict(status="STATIC_AND_FIXTURE_MATCH", table=TABLE_SHA,
                          sources=len(t["sourceSHA256"]), calls=replay(t), width=model.WIDTH,
                          routeStep=t["route"]["step"], reservedOff=sorted(RESERVED))))


if __name__ == "__main__":
    main()
