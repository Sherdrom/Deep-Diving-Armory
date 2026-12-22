"""Optional, per-actor movement intent over a frozen six-action head."""
from collections import Counter

import numpy as np

SCHEMA = "movement-intent/1"
# Only self state, current visible contact and the two candidate movements.
COLUMNS = ("bias", "age", "hp", "ammo", "loaded", "underFire", "distance", "differentRoom", "smoke",
           "oldHold", "oldPush", "oldCover", "newHold", "newPush", "newCover")
INITIAL = np.array([-3.] + [0.] * (len(COLUMNS) - 1))
EYE = np.eye(3)


def config(mode, weights=None, window=4):
    if type(window) is not int or window not in (4, 8):
        raise ValueError("intent window")
    if mode == "original":
        return None
    if mode not in ("fixed", "learned"):
        raise ValueError("intent mode")
    w = np.asarray([] if weights is None else weights, dtype=float)
    if w.shape != (len(COLUMNS) if mode == "learned" else 0,) or not (np.abs(w) <= 32).all():
        raise ValueError("intent coefficients")
    result = dict(schema=SCHEMA, mode=mode, weights=w.tolist())
    if window != 4:
        result["window"] = window
    return result


def uniform(actor, tick):
    # Independent draw from the combat proposal. Same unsigned operations in GuardMovementIntent.
    x = (np.asarray(actor, np.uint64) * 397 + tick + 0x9e3779b9) & 0xffffffff
    x = ((x ^ (x >> 16)) * 0x7feb352d) & 0xffffffff
    x = ((x ^ (x >> 15)) * 0x846ca68b) & 0xffffffff
    return ((x ^ (x >> 16)) + .5) / 4294967296.


def probability(x, weights):
    return 1. / (1. + np.exp(-np.clip(x @ weights, -40., 40.)))


class Intent:
    def __init__(self, size, policy, collect=False):
        self.mode = "original" if policy is None else policy["mode"]
        self.window = 4 if policy is None else policy.get("window", 4)
        expected = config(self.mode, None if policy is None else policy["weights"], self.window)
        if expected and "window" in policy:
            expected["window"] = self.window
        if expected != policy:
            raise ValueError("intent ABI")
        self.weights = np.array(policy["weights"]) if policy else None
        self.age = np.zeros(size, np.int8)
        self.previous = np.full(size, -1)
        self.target = np.full(size, -1)
        self.stats = Counter()
        self.samples = [] if collect else None

    def apply(self, proposed, f, legal, target, safe, actor, tick):
        """One call per N7 combat tick. No continuation survives a forced interruption."""
        prev = self.previous
        rows = np.arange(len(prev))
        valid = (proposed >= 0) & legal[rows, proposed.clip(0, 5)]
        visible = valid & (target >= 0) & (f[:, 17] > 0)
        same = visible & (self.target == target) & (prev >= 0)
        available = legal[rows, prev.clip(0, 5)]
        moves = visible & (proposed < 3)
        window = (self.age > 0) & (self.age < self.window)
        can = window & same & moves & available & safe
        choice = can & (proposed != prev)
        idx = np.flatnonzero(choice)
        interrupt = np.zeros(len(prev), bool)
        if self.mode == "learned" and len(idx):
            x = np.column_stack((np.ones(len(idx)), self.age[idx] / (self.window - 1),
                                 f[idx][:, [0, 1, 2, 10, 11, 12, 15]],
                                 EYE[prev[idx]], EYE[proposed[idx]]))
            draw = uniform(actor[idx], tick)
            p = probability(x, self.weights)
            interrupt[idx] = draw < p
            self.stats["changedVsInit"] += int(np.count_nonzero(interrupt[idx] != (draw < probability(x, INITIAL))))
            if self.samples is not None:
                self.samples.append((tick, idx, x, interrupt[idx], p))
        keep = can & ~interrupt
        action = np.where(keep, prev, proposed)
        # Track all visible consecutive decisions as well as the pilot's legal movement pairs.
        pair = same & (legal.sum(1) > 1)
        move_pair = same & moves & (prev < 3) & available
        counts = dict(decisions=valid, sameTarget=pair, switches=pair & (action != prev),
                      motionPairs=move_pair, motionSwitches=move_pair & (action != prev),
                      choices=choice, kept=keep, heldChanges=keep & choice, early=interrupt,
                      expiry=self.age == self.window, forced=window & ~can,
                      unsafeBreak=window & ~safe, lost=window & ~same, masked=window & ~available,
                      special=window & (proposed >= 3),
                      illegal=keep & ~(available & same & moves & (prev >= 0) & (prev < 3)),
                      safetyFault=keep & ~safe)
        self.stats.update({key: int(np.count_nonzero(mask)) for key, mask in counts.items()})
        if self.stats["illegal"] or self.stats["safetyFault"]:
            raise RuntimeError("invalid movement continuation")
        self.age = np.where(moves & safe & (self.mode != "original"), np.where(keep, self.age + 1, 1), 0)
        self.previous = action.copy()
        self.target = np.where(visible, target, -1)
        return action

    def decide(self, env, side, proposed, f, legal):
        if env.dt != .25 or env.tier != 7:
            raise ValueError("expected the N7 combat clock")
        k = env.n1 if side else env.n0
        i = side, slice(None), slice(0, k)
        here = env.ep[:, None], env.at[i]
        safe = (env.awake[i] & (env.throw_stun[i] <= 0) & (env.escape_until[i] <= env.t * env.dt)
                & (env.fire[here] <= 0) & (env.breach[here] <= 0) & (env.water[here] < .25))
        return self.apply(proposed, f, legal, env.visual[i].ravel(), safe.ravel(), env.actor_id[i].ravel(), env.t)
