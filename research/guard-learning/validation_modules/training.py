"""Read-only G2 archive intake and independent G1 -> G2 controlled examples."""
import argparse
from copy import deepcopy
from io import BytesIO
import json
import math
from pathlib import Path
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from math_reader import (PARENT, CHILD, DESIGN, SPEC, ROOT, FEATURES, binary_features, context,
                         contract, pinned, proposal, score, weights)
from reference import ZERO, forward, match, model, require, same, strict

TRAINING = "656722510847611dd546c9b306a4799492f2456b2ce4128e2edc5ffc415b735b"


def read_package(path):
    with ZipFile(BytesIO(pinned(path.read_bytes(), TRAINING))) as z:
        receipt = strict(z.read("receipt.json"))
        pins = receipt["sha256"]
        require(sorted(z.namelist()) == sorted([*pins, "receipt.json"]), "members")
        require(receipt["schema"] == "g2-training-reproduction/1" and receipt["native"] is False
                and receipt["scope"] == "synthetic-only" and receipt["splitStep"] == 263
                and receipt["steps"] == 640, "training scope")
        for name, pin in pins.items():
            raw = pinned(z.read(name), pin)
            if name.startswith("intent_"):
                require(raw == (ROOT / name).read_bytes(), "source " + name)
        contract(z.read("intent_modules/architecture.json"))
        pinned(z.read("intent_modules/DESIGN.md"), DESIGN)
        parent = model(z.read("intent_graph/model.json"), PARENT)
        raw = strict(pinned(z.read("intent_modules/model.json"), CHILD))
        weights(raw)
        recipes = []
        for label, step, inference in (("partial", 263, "evidence/partial/model.json"),
                                       ("full", 640, "intent_modules/model.json")):
            folder = "evidence/" + label + "/"
            fit = strict(z.read(folder + "fit.json"))
            recipe = fit["recipe"]
            require(fit["model"] == pins[inference] and fit["bytes"] == len(z.read(inference)) and
                    fit["checkpoint"] == pins[folder + "checkpoint.pt"] and fit["completed"] == step and
                    fit["parameters"] == dict.fromkeys(FEATURES, 1697) and recipe["contract"] == SPEC and
                    recipe["parent"] == PARENT and recipe["graphCode"] == pins["intent_graph/network.py"] and
                    recipe["code"] == {k: pins["intent_modules/" + k] for k in ("fit_modules.py", "module_model.py")},
                    "fit " + label)
            recipes.append(recipe)
        require(same(*recipes), "changed recipe")
        early = weights(strict(z.read("evidence/partial/model.json")))
        require(all(early[n] != raw["heads"][n] for n in FEATURES), "unchanged head")
        reports = []
        for part in ("development", "check"):
            report = strict(z.read("evidence/" + part + ".json"))
            require(report["model"] == CHILD and report["parent"] == PARENT and
                    report["split"] == part and report["synthetic"] is True, "wrong report")
            reports.append(report["controlled"])
        require(same(*reports), "same examples across splits")
    return parent, raw, reports[0]


def observe(parent, gap=1100., vit=85., oxygen=80., old=None, recent=False, heard=False):
    """Two synthetic rooms separated by 1,000 units, one valid destination."""
    continued = old is not None
    x = [[1., 0., 1., 0., 1., 0., 0., .2, 0., 0., 0., width, .5, distance/1500.]
         for width, distance in ((.92, abs(1000.-gap)), (.15, gap))]
    x[0][:2] = [5/24 if continued else 0., 1.]
    x[0][8] = x[1][6] = 1.
    x[1][9] = float(continued)
    if recent:
        x[1][:2] = [4/24, 1.]
    if heard:
        x[1][2:6] = [.01, 1., .05, 1.]
    scene = [0.]*16
    if continued:
        scene[:10] = [1., 1/6, 5/6, gap/1500., 1., min(1., (1100.-gap)/375), 1., 0., 0., 1.]
        scene[15] = 1.
    # Non-consecutive IDs: the legal-list position (0) must not be used as the node index (1).
    obs = dict(ids=[101, 19], links=[[1], [0]], at=0, legal=[19], mask=[not continued],
               goal=1 if continued else None, x=x, scene=scene, vitality=vit, maximum=100., oxygen=oxygen)
    result = forward(parent, obs, old if continued else ZERO)
    require(result["goal"] == 19 and result["choice"] == ("keep" if continued else "patrol"), "task")
    return obs, result


def controlled(parent, heads):
    first = observe(parent)
    old = first[1]["after"]
    observed = [first, observe(parent, old=old), observe(parent, old=old, gap=180.)]
    radio = [first, observe(parent, heard=True), observe(parent, recent=True),
             observe(parent, recent=True, heard=True)]
    low = observe(parent, vit=37., oxygen=36.)
    snapshots = deepcopy([observed, radio, low])

    def read(name, pair, local):
        f, g, _ = context(*pair)
        def run(row):
            return score(heads[name], f, g, row)
        values = [run(x) for x in local] if name == "space" else run(local)
        return dict(features=local, score=values, action=proposal(name, values))

    def binary(name, pair, segment=None):
        return read(name, pair, binary_features(name, *pair, segment))

    def points(favored):
        return [[u, 0., abs(u), 0., (1100.+150.*u)/1500., 1. if i == favored else .25,
                 (2 if i == favored else 10)/24, 1.-abs(u)] for i, u in enumerate((-.2, .2))]

    output = dict(space=[read("space", first, points(i)) for i in (0, 1)],
                  cooperation=[binary("cooperation", pair) for pair in radio],
                  state=[binary("state", pair) for pair in (first, low)],
                  interaction=[binary("interaction", observed[1], seg) for seg in ((6., 380.), (58., 90.))],
                  progress=[binary("state", pair) for pair in observed])
    require(same(snapshots, [observed, radio, low]), "parent mutation")
    return output


def compare(actual, frozen):
    require(set(actual) == set(frozen), "example groups")
    worst = 0.
    for name, rows in actual.items():
        require(len(rows) == len(frozen[name]), "example count")
        for a, b in zip(rows, frozen[name]):
            match(a["features"], b["features"], "input " + name, 1e-14)
            worst = max(worst, match(a["score"], b["score"], "score " + name, 2e-12))
            require(same(a["action"], b["action"]), "decision " + name)
    return worst


def guards(parent, raw, examples):
    denied = []
    def reject(name, why, fn):
        try:
            fn()
        except ValueError as e:
            require(str(e) == why, "unexpected rejection " + name)
            denied.append(name)
        else:
            raise ValueError("accepted " + name)

    for key, reason in (("parent", "identity"), ("extra", "identity"), ("missing", "heads"),
                        ("order", "features"), ("bias", "matrix hidden"), ("bool", "matrix score"),
                        ("overflow", "matrix hidden")):
        obj = deepcopy(raw)
        h = obj["heads"]["state"]
        if key == "parent":
            obj["parent"] = "0"*64
        elif key == "extra":
            obj["foreign"] = True
        elif key == "missing":
            del obj["heads"]["interaction"]
        elif key == "order":
            h["features"].reverse()
        elif key == "bias":
            h["hidden"][0].pop()
        elif key == "bool":
            h["score"][0][0] = True
        else:
            h["hidden"][0][0] = 33.
        reject(key, reason, lambda: weights(obj))
    obs, out = observe(parent)
    reject("no target", "unbound goal", lambda: context(obs, dict(out, goal=None)))
    reject("wrong node", "new goal", lambda: context(obs, dict(out, goal=101)))
    reject("stale hold", "held goal", lambda: context(obs, dict(out, choice="keep", index=None)))
    reject("missing oxygen", "unknown vitals", lambda:
           binary_features("state", *observe(parent, oxygen=None)))
    reject("no path", "no segment", lambda: binary_features("interaction", obs, out))
    reject("nan", "binary score", lambda: proposal("state", math.nan))
    bad = deepcopy(examples)
    bad["space"][0]["action"] = False
    reject("bool index", "decision space", lambda: compare(bad, examples))
    require(proposal("space", [-1., 2., 2.]) == 1 and
            all(proposal("space", [0.]*n) is None for n in (0, 1, 65)) and
            proposal("space", [0.]*64) == 0, "point domain")
    for name in list(FEATURES)[1:]:
        require([proposal(name, n) for n in (-1e-14, 0., 1e-14)] == [False, False, True], "binary threshold")
    return denied


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("training", type=Path)
    args = parser.parse_args()
    parent, raw, reported = read_package(args.training)
    result = controlled(parent, weights(raw))
    error = compare(result, reported)
    actions = {name: [r["action"] for r in rows] for name, rows in result.items()}
    require(all(len(set(a)) == 2 for a in actions.values()), "missing contrast")
    denied = guards(parent, raw, result)
    print(json.dumps(dict(schema="g2-training-review/1", scope="controlled-synthetic-only",
                          model=CHILD, parent=PARENT, package=TRAINING, actions=actions,
                          maxAbs=error, denied=denied, nativeStarts=0, permission=False),
                     sort_keys=True, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
