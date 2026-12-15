"""Independent, variable-sized within-hull choice. No game data or optimizer is read on import."""
import hashlib
import json
import math
import random

FEATURES = ["localX", "localY", "absX", "absY", "travel", "links", "hops", "clearance"]
WIDTH = 8
CONTEXT = 16
D = len(FEATURES) + CONTEXT
SIZE = WIDTH * (D + 2)
LIMIT = 64
META = dict(schema="spatial-move/1", name="spatial_move", inputs=FEATURES,
            memory="intent.h/16", width=WIDTH, limit=LIMIT, reduction="first-maximum",
            hidden="tanh", origin="synthetic-geometry/1")


def canonical(obj):
    return (json.dumps(obj, allow_nan=False, separators=(",", ":"), sort_keys=True) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def vector(v, n, bound):
    if len(v) != n or any(type(x) not in (int, float) or not math.isfinite(x)
                          or abs(x) > bound for x in v):
        raise ValueError("spatial vector")
    return list(v)


def load(raw, pin):
    model = json.loads(raw)
    if sha(raw) != pin or canonical(model) != raw:
        raise ValueError("spatial bytes")
    weights = model.pop("weights")
    if model != META:
        raise ValueError("spatial version")
    return vector(weights, SIZE, 32)


def features(x, y, width, height, ax, ay, links, hops):
    """All positions are offsets from the same hull centre, in game display units."""
    if (not all(math.isfinite(n) for n in (x, y, width, height, ax, ay)) or
            min(width, height) <= 0 or abs(x)*2 > width or abs(y)*2 > height or
            type(links) is not int or type(hops) is not int or links < 1 or hops < 0):
        raise ValueError("invalid point")
    u, v = 2*x/width, 2*y/height
    return [u, v, abs(u), abs(v), min(1, math.sqrt((ax-x)**2+(ay-y)**2)/1500),
            min(1, links/4), min(1, hops/24), 1-max(abs(u), abs(v))]


def forward(w, domain, h):
    vector(w, SIZE, 32)
    memory = vector(h, CONTEXT, 1)
    if len(domain) > LIMIT:
        raise ValueError("spatial cap")
    out = []
    for row in domain:
        x = vector(row, len(FEATURES), 1) + memory
        y = []
        for j in range(WIDTH):
            v = w[WIDTH*D+j]
            for k, u in enumerate(x):
                v += w[j*D+k]*u
            y.append(math.tanh(v))
        score = 0.
        for j in range(WIDTH):
            score += w[-WIDTH+j]*y[j]
        out.append((score, x, y))
    return out


def select(w, domain, h):
    scores = [r[0] for r in forward(w, domain, h)]
    return scores, max(range(len(scores)), key=scores.__getitem__, default=None)


def gradient(w, batch):
    """One label per choice. Inputs contain legal points only. Context is stop-gradient."""
    if not batch:
        raise ValueError("empty batch")
    loss = 0.
    grad = [0.] * SIZE
    for rows, h, label in batch:
        decoded = forward(w, rows, h)
        if type(label) is not int or not 0 <= label < len(decoded) or len(decoded) < 2:
            raise ValueError("no labelled choice")
        peak = max(r[0] for r in decoded)
        mass = [math.exp(r[0]-peak) for r in decoded]
        total = math.fsum(mass)
        loss += (math.log(total)+peak-decoded[label][0])/len(batch)
        for i, (_, x, y) in enumerate(decoded):
            dz = (mass[i]/total-(i == label))/len(batch)
            for j, activation in enumerate(y):
                grad[-WIDTH+j] += dz*activation
                dy = dz*w[-WIDTH+j]*(1-activation**2)
                grad[WIDTH*D+j] += dy
                for k, u in enumerate(x):
                    grad[j*D+k] += dy*u
    return loss, grad


def synthetic():
    """Geometry prior only. Shorter, interior approaches are preferred in generated rectangles."""
    rng = random.Random(19013)
    examples = []
    for _ in range(72):
        width, height = rng.randint(2, 10)*100, rng.randint(2, 5)*100
        ax, ay = rng.uniform(-1100, 1100), rng.uniform(-550, 550)
        rows = [features(width*rng.uniform(-.5, .5), height*rng.uniform(-.45, .45),
                         width, height, ax, ay, rng.randint(1, 4), rng.randint(1, 30))
                for _ in range(rng.randint(2, 5))]
        def quality(k):
            x = rows[k]
            return 1.3*x[7] - 2*x[4] + .16*x[5] - .45*x[6]
        examples.append((rows, [0.]*CONTEXT, max(range(len(rows)), key=quality)))
    return examples


def initial():
    rng = random.Random(19014)
    # No random dependence on the frozen GRU. Its columns can learn when evidence is available.
    w = [rng.uniform(-.4, .4) if k < 8 else 0. for _ in range(WIDTH) for k in range(D)]
    w.extend([0.]*WIDTH + [rng.uniform(-.2, .2) for _ in range(WIDTH)])
    return dict(schema="spatial-checkpoint/1", algorithm="sgd/0.4", step=0, weights=w,
                data=sha(canonical(synthetic())), parent=None)


def update(state, batch):
    if (state.keys() != initial_keys or state["schema"] != "spatial-checkpoint/1" or
            state["algorithm"] != "sgd/0.4" or type(state["step"]) is not int or state["step"] < 0):
        raise ValueError("spatial checkpoint")
    loss, g = gradient(state["weights"], batch)
    w = vector([a-.4*b for a, b in zip(state["weights"], g)], SIZE, 32)
    return dict(state, weights=w, step=state["step"]+1, parent=sha(canonical(state)),
                data=sha(canonical(batch))), loss


initial_keys = {"schema", "algorithm", "step", "weights", "data", "parent"}


def warm():
    state, batch = initial(), synthetic()
    for _ in range(48):
        state, _loss = update(state, batch)
    return state, canonical(dict(META, weights=state["weights"]))


if __name__ == "__main__":
    import sys
    import pathlib
    if len(sys.argv) != 2:
        raise SystemExit("usage: point_model.py NEW_DIRECTORY")
    target = pathlib.Path(sys.argv[1])
    target.mkdir(mode=0o700)
    final, model = warm()
    (target/"model.json").write_bytes(model)
    (target/"checkpoint.json").write_bytes(canonical(final))
    print(sha(model), sha(canonical(final)))
