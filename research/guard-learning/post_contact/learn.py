"""Fit action rewards from dedicated-server exploration, then evaluate a frozen policy."""
import argparse
import base64
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import struct

ARMS = ("search", "hold", "return")
WIRE = struct.Struct("<63f")


def read(path, arms):
    groups = defaultdict(dict)
    for line in path.read_text().splitlines():
        row = json.loads(line)
        seed, arm = row["seed"], row["arm"]
        if arm not in arms or arm in groups[seed]:
            raise ValueError(f"Unexpected or duplicate arm at seed {seed}: {arm}")
        if "invalid" not in row:
            x = row["x"]
            if (len(x) != 6 or any(not -1 <= v <= 1 for v in x) or
                    not 0 <= row["reward"] <= 1 or type(row["seen"]) is not bool):
                raise ValueError(f"Invalid native data at seed {seed}: {arm}")
        groups[seed][arm] = row
    paired = {k: g for k, g in groups.items() if set(g) == set(arms) and
              all("invalid" not in row for row in g.values())}
    if not paired:
        raise ValueError(f"No complete, valid seed groups in {path}")
    return groups, paired


def forward(w, x):
    def layer(inputs, offset, count, activate):
        result = []
        for _ in range(count):
            total = w[offset] + sum(a * b for a, b in zip(inputs, w[offset + 1:offset + 7]))
            result.append(math.tanh(total) if activate else total)
            offset += 7
        return result
    hidden = layer(x, 0, 6, True)
    return hidden, layer(hidden, 42, 3, False)


def fit(rows):
    rng = random.Random(525)
    w = [rng.uniform(-0.25, 0.25) for _ in range(63)]
    # Fit each arm to its actual return. The counterfactual outcomes of this
    # individual episode are unknown, even when the other arms share its seed.
    for epoch in range(500):
        rng.shuffle(rows)
        rate = 0.035 / (1 + epoch / 110)
        for row in rows:
            x = row["x"]
            h, q = forward(w, x)
            arm = ARMS.index(row["arm"])
            error = q[arm] - row["reward"]
            head = 42 + 7 * arm
            for j, val in enumerate(h):
                delta = error * w[head + j + 1] * (1 - val * val)
                i = j * 7
                w[i] -= rate * delta
                for k, feature in enumerate(x, i + 1):
                    w[k] -= rate * (delta * feature + 0.001 * w[k])
                k = head + j + 1
                w[k] -= rate * (error * val + 0.001 * w[k])
            w[head] -= rate * error
    return w


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def best_constant(paired):
    return max(ARMS, key=lambda a: statistics.mean(g[a]["reward"] for g in paired.values()))


def train(args):
    all_seeds, paired = read(args.data, ARMS)
    rows = [r for group in paired.values() for r in group.values()]
    weights = fit(rows)
    raw = WIRE.pack(*weights)
    assert all(math.isfinite(x) and abs(x) <= 32 for x in WIRE.unpack(raw))
    with args.model.open("x") as out:
        out.write(base64.b64encode(raw).decode("ascii") + "\n")
    print(f"{len(rows)} episodes, {len(paired)}/{len(all_seeds)} complete training seeds; model {digest(args.model)}")
    print("Best fixed action on the same training seeds:", best_constant(paired))


def evaluate(args):
    training, train_pairs = read(args.train, ARMS)
    constant = best_constant(train_pairs)
    arms = ("rule", "net", constant)
    attempted, paired = read(args.data, arms)
    if set(training) & set(attempted):
        raise ValueError("Holdout seeds overlap training seeds")
    packed = args.model.read_text().strip().encode("ascii")
    w = WIRE.unpack(base64.b64decode(packed, validate=True))
    expected_hash = digest(args.model)
    for group in attempted.values():
        row = group.get("net", {})
        if row and row.get("model") != expected_hash:
            raise ValueError("Holdout used a different model")
        if "x" in row:
            _, q = forward(w, row["x"])
            if row["choice"] != ARMS[max(range(3), key=q.__getitem__)]:
                raise ValueError("Dedicated C# inference disagrees with the supplied Python model")
    print(f"{len(paired)}/{len(attempted)} complete holdout seed groups; model {digest(args.model)}")
    for route in ("all", "trail", "feint", "wait"):
        subset = [g for g in paired.values() if route == "all" or g["net"]["route"] == route]
        if not subset:
            continue
        print(route, len(subset), "matched seeds")
        for arm in arms:
            rows = [g[arm] for g in subset]
            print(f"  {arm:<4} reacquired={sum(r['seen'] for r in rows)}/{len(rows)} "
                  f"distance={statistics.mean(r['distance'] for r in rows):.2f} "
                  f"reward={statistics.mean(r['reward'] for r in rows):.4f}")
        diff = [g["net"]["reward"] - g["rule"]["reward"] for g in subset]
        print(f"  mean paired delta={statistics.mean(diff):+.4f}; "
              f"net better/tied/worse={sum(d > 0 for d in diff)}/{sum(d == 0 for d in diff)}/{sum(d < 0 for d in diff)}")
    print("net choices", dict(Counter(g["net"]["choice"] for g in paired.values())))
    changed = sum(g["net"]["applied"] != g["net"]["rule"] for g in paired.values())
    print(f"Net changed the first rule action in {changed}/{len(paired)} matched scenarios.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for verb in ("train", "evaluate"):
        q = sub.add_parser(verb)
        q.add_argument("--data", type=Path, required=True)
        q.add_argument("--model", type=Path, required=True)
        if verb == "evaluate":
            q.add_argument("--train", type=Path, required=True)
    args = p.parse_args()
    (train if args.action == "train" else evaluate)(args)
