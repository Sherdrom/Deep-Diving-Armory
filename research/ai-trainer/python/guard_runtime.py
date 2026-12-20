"""Room-level counterparts of GuardController, GuardNeuralBrain and StationDuty."""
import numpy as np


def footsteps(layout, old, nxt, budget, water, travel):
    """Approximate simple-physics strides. A substep spans several animation frames."""
    horizontal = np.abs(layout.xy[nxt, 0] - layout.xy[old, 0])
    moved = horizontal * budget / np.maximum(1., layout.cost[old, nxt])
    walking = (moved > 0.) & ~layout.vertical[old, nxt] & (water < .25)
    travel[:] = np.where(walking, travel + moved, 0.)
    landed = travel >= 65.
    travel[landed] = 0.
    return landed


class Radio:
    """Send on a room/intent change, otherwise at the actor's normal cadence."""
    def __init__(self, positions, interval=1.):
        self.interval = np.broadcast_to(interval, positions.shape)
        self.room = positions.copy()
        self.dest = np.full_like(positions, -1)
        self.next = np.zeros(positions.shape)

    def due(self, now, active, room, dest):
        send = active & ((now >= self.next) | (room != self.room) | (dest != self.dest))
        self.room[send], self.dest[send] = room[send], dest[send]
        self.next[send] = now + self.interval[send]
        return send


class Progress:
    """Watch displacement from the last anchor, never door attempts or neural ticks."""
    def __init__(self, positions):
        self.goal = np.full_like(positions, -1)
        self.anchor = np.zeros(positions.shape + (2,))
        self.since = np.zeros(positions.shape)

    def stalled(self, now, active, goal, xy, tactical=False, index=...):
        anchor = self.anchor[index]
        since = self.since[index]
        previous = self.goal[index]
        moved = np.sum((xy - anchor)**2, axis=-1) >= np.where(tactical, 35., 30.)**2
        reset = ~active | (goal != previous) | moved
        anchor[reset], since[reset] = xy[reset], now
        previous[:] = np.where(active, goal, -1)
        return active & np.where(tactical, now - since > 3.5, now - since >= 2.5)


def edge_xy(layout, at, segment, travel):
    fraction = travel / np.maximum(1., layout.cost[at, segment])
    return layout.xy[at] + fraction[..., None] * (layout.xy[segment] - layout.xy[at])


class IdlePatrol:
    """Approximate authored idle styles using room hops, independent of neural tasks."""
    def __init__(self, seed, at, patrol, stay):
        self.rng = np.random.default_rng([seed, 831])
        self.patrol, self.stay = patrol, stay
        self.goal = np.full_like(at, -1)
        self.next = self._delay(at.shape)
        self.until = np.zeros(at.shape)

    def _delay(self, shape):
        return self.rng.uniform(1., 2., shape) * np.where(self.patrol, 5., 30.)

    def update(self, now, quiet, at, layout, blocked):
        done = (self.goal >= 0) & ((at == self.goal) | (now >= self.until) | ~quiet)
        if done.any():
            self.goal[done] = -1
            self.next[done] = now + self._delay(at.shape)[done]
        ready = quiet & ~self.stay & (self.goal < 0) & (now >= self.next)
        if ready.any():
            choices = layout.legal[at[ready]] & ~blocked[ready]
            pick = np.where(choices, self.rng.random(choices.shape), -1).argmax(-1)
            self.goal[ready] = np.where(choices.any(-1), pick, -1)
            self.until[ready] = now + self.rng.uniform(15., 30., ready.sum())
            self.next[ready] = now + self._delay(at.shape)[ready]
        return self.goal


def orders(layout, directive, target, home, positions, idle, sniper, blocked, perch, choke):
    """Rank eligible receivers after resolving each actor's actual destination."""
    if directive == 0:
        target = home
    if target < 0:
        return []
    candidates = []
    for u in idle:
        here = positions[u]
        if directive != 3 and here == target:
            continue
        goal, watch = target, -1
        if directive >= 2 and sniper[u]:
            point = perch(target, here)
            if point >= 0 and point != target:
                goal, watch = point, target
            elif directive == 3:
                goal, watch = choke(target, here), target
        elif directive == 3:
            goal = choke(target, here)
        if here != goal and blocked[u, goal]:
            continue
        priority = (1 if directive == 1 else -1 if directive == 3 else 0) * int(sniper[u])
        distance = float(np.sum((layout.centers[here] - layout.centers[target])**2))
        candidates.append((priority, distance, u, goal, watch))
    return [row[2:] for row in sorted(candidates)[:2 if directive >= 2 else 1]]
