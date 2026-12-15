"""Independent scalar G2 scoring. No calls into either training or production code."""
from hashlib import sha256
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "validation_graph"))
from reference import finite, require, same, strict

PARENT = "2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688"
CHILD = "4acbf74c773db8e8d4ba714ff9591a1dda07e6ba5201a6d139002bdf060e76fd"
SPEC = "a62dcff71153137bd5cc5a0899725c39f3bd8daafd2a08f2cedff368e581e07e"
DESIGN = "6a2d13467155b6c83a9b5dd1184be30f3948f9f9593853f55a86e02d7b4b960d"
FEATURES = {
    "space": "localX localY absX absY travel links hops clearance".split(),
    "cooperation": "ownAge peerAge peerKnown claimAge claimKnown inverseHops confirmed covered".split(),
    "state": "vitality vitalityKnown oxygen oxygenKnown distance inverseHops blocked confirmed".split(),
    "interaction": "vitality vitalityKnown oxygen oxygenKnown dx absDy up progress".split(),
}


def pinned(raw, expected):
    require(sha256(raw).hexdigest() == expected, "digest")
    return raw


def contract(raw):
    obj = strict(pinned(raw, SPEC))
    require(same(obj, dict(
        schema="dda.intent-modules-architecture/1", modelSchema="patrol-modules/1",
        slot="dda.patrol.intent_modules/1", origin="synthetic-modules/1",
        parent=PARENT, events="intent-modules/1", modes=["off", "shadow", "active"],
        order=list(FEATURES), input=["fused64", "selectedG32", "local8"], features=FEATURES,
        layers={"hidden": [104, 16, "tanh"], "score": [16, 1, "linear"]},
        parametersPerHead=1697, totalParameters=6788, memory="read_only",
        activeRequires="graph_active", reduction=dict(
            space="first_legal_max", cooperation="positive_includes_goal",
            state="positive_requests_run", interaction="positive_requests_ladder"))), "contract")


def vector(row, width, bound):
    return (type(row) is list and len(row) == width and
            all(finite(x) and abs(x) <= bound for x in row))


def weights(obj):
    require(set(obj) == {"heads", "origin", "parent", "schema"} and
            obj["schema"] == "patrol-modules/1" and obj["origin"] == "synthetic-modules/1" and
            obj["parent"] == PARENT, "identity")
    heads = obj["heads"]
    require(type(heads) is dict and set(heads) == set(FEATURES), "heads")
    for name, fields in FEATURES.items():
        h = heads[name]
        require(set(h) == {"features", "hidden", "score"} and h["features"] == fields, "features")
        for key, rows, width in (("hidden", 16, 105), ("score", 1, 17)):
            matrix = h[key]
            require(type(matrix) is list and len(matrix) == rows and
                    all(vector(row, width, 32) for row in matrix), "matrix " + key)
    return heads


def score(head, fused, selected, local):
    """A single row, with the bias last and no recurrent update or sampling."""
    require(vector(fused, 64, 1) and vector(selected, 32, 1) and vector(local, 8, 1), "input")
    def dot(row, x):
        require(len(row) == len(x) + 1, "bias")
        return math.fsum(a*b for a, b in zip(row, [*x, 1.]))
    x = fused + selected + local
    hidden = [math.tanh(dot(row, x)) for row in head["hidden"]]
    return dot(head["score"][0], hidden)


def proposal(name, scores):
    """Reduce only an already legal domain. This result never asserts execution."""
    require(name in FEATURES, "name")
    if name == "space":
        require(type(scores) is list and all(map(finite, scores)), "point scores")
        return max(range(len(scores)), key=scores.__getitem__) if 2 <= len(scores) <= 64 else None
    require(finite(scores), "binary score")
    return scores > 0


def context(obs, result):
    """An empty selection has no G2 context. Resolve room identity before indexing g."""
    require(result["goal"] in obs["ids"], "unbound goal")
    idx = obs["ids"].index(result["goal"])
    if result["choice"] == "keep":
        require(result["index"] is None and idx == obs["goal"], "held goal")
    else:
        k = result["index"]
        require(type(k) is int and 0 <= k < len(obs["legal"]) and obs["mask"][k] and
                obs["legal"][k] == result["goal"], "new goal")
    return result["fused"], result["nodes"][idx], obs["x"][idx]


def binary_features(name, obs, result, segment=None):
    _, _, node = context(obs, result)
    scene = obs["scene"]
    if name == "cooperation":
        return [node[i] for i in (0, 2, 3, 4, 5, 6)] + scene[13:15]
    vitals = result["extra"][:4]
    require(vitals[1] == vitals[3] == 1, "unknown vitals")
    if name == "state":
        return vitals + [node[13], node[6], scene[7], scene[13]]
    require(name == "interaction" and segment is not None, "no segment")
    dx, dy = segment
    require(finite(dx) and finite(dy) and dy != 0, "segment")
    return vitals + [min(1., abs(dx)/200), min(1., abs(dy)/400), float(dy > 0),
                     scene[5] if scene[4] else 0.]
