"""Room-level counterparts of GuardController, GuardNeuralBrain and StationDuty."""
import numpy as np


DAMAGE_MODEL = "arena-ballistics/3"


def weapon_scale(calibration):
    # Earlier coefficients calibrated stacked room fire and its role/cover bonuses.
    # Measured loss per contact-second is portable, the residual correction is not.
    return calibration.get("weaponScale", 1.) if calibration.get("damageModel") == DAMAGE_MODEL else 1.


class Ammunition:
    """One representative firearm plus finite reserve magazines per actor."""
    def __init__(self, spares, armed=True):
        self.spares = np.where(armed, spares, 0).astype(np.int16)
        self.loaded = np.broadcast_to(armed, self.spares.shape).astype(float)
        self.elapsed = np.zeros_like(self.loaded)

    @staticmethod
    def readiness(best, slots):
        # GuardCombatTactics.AmmoRatio. Reserve readiness does not imply a loaded gun.
        return .65 * best + .35 * np.minimum(1., slots / 3.)

    @property
    def ratio(self):
        return self.readiness(self.loaded, self.spares)

    def advance(self, dt, active):
        dry = active & (self.loaded <= 0) & (self.spares > 0)
        self.elapsed[dry] += dt
        reload = dry & (self.elapsed >= 2.)
        self.elapsed[reload] = 0.
        self._refill(reload)

    def _refill(self, reload):
        self.loaded[reload] = 1.
        self.spares[reload] -= 1


class ArenaAmmunition(Ammunition):
    """Representative N7 primary/sidearm pairs. Reserve stacks and magazines differ."""
    def __init__(self, coalition, roles, armed):
        # NPC/Coalition/{Coalition,CoalitionElite}.xml and NPC/Separatists/SeparatistsHard.xml.
        # Use typical magazine counts for the alternative weapon sets in each slot.
        primary = np.where(coalition, np.array([4, 2, 4, 4, 4])[roles],
                           np.array([6, 2, 4, 4, 4])[roles])
        super().__init__(primary, armed)
        self.backup_loaded = self.loaded.copy()
        self.secondary = np.zeros_like(self.loaded, bool)
        # One virtual magazine or N individual cartridges per full reload.
        self.observed_slots = np.zeros_like(armed, dtype=bool)
        self.refill_cost = np.ones_like(self.spares)
        self.backup_cost = self.refill_cost.copy()
        self.backup_spares = np.where(armed, np.where(coalition & (roles != 3), 1, 4), 0)
        # Coalition specialists carry spares inside vests, invisible to the top-level
        # inventory scan. The soldier carries two stacks. The separatist leader has three.
        self.visible_slots = np.where(coalition, np.where(roles == 4, 2, 0), np.where(roles == 0, 3, 2))

    @property
    def ratio(self):
        stacks = (self.spares > 0).astype(int) + (self.backup_spares > 0)
        stacks += (self.spares > 4) | (self.backup_spares > 4)
        # Native stack visibility takes precedence over the approximate stack
        # size. A visible reserve cannot exceed the remaining spare items.
        stacks = np.where(self.observed_slots, self.spares + self.backup_spares, stacks)
        return self.readiness(np.maximum(self.loaded, self.backup_loaded), np.minimum(stacks, self.visible_slots))

    def advance(self, dt, active, controlled=False, reload=False):
        # Weapon reevaluation does not guarantee a swap. Native magazine traces
        # show the preferred weapon reloading repeatedly with the pistol still full.
        swap = active & (self.loaded <= 0) & (self.spares == 0) & (
            (self.backup_loaded > 0) | (self.backup_spares > 0))
        self.swap(swap & ~np.asarray(controlled))
        super().advance(dt, active & (~np.asarray(controlled) | reload | (self.elapsed > 0)))

    def swap(self, swap):
        if swap.any():
            self.secondary[swap] ^= True
            self.refill_cost[swap], self.backup_cost[swap] = self.backup_cost[swap], self.refill_cost[swap]
            self.loaded[swap], self.backup_loaded[swap] = self.backup_loaded[swap], self.loaded[swap]
            self.spares[swap], self.backup_spares[swap] = self.backup_spares[swap], self.spares[swap]
            self.elapsed[swap] = 0.

    def _refill(self, reload):
        if reload.any():
            cost = self.refill_cost[reload]
            taken = np.minimum(cost, self.spares[reload])
            self.loaded[reload] = taken / cost
            self.spares[reload] -= taken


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


def native_choice(scores, legal, ids, now, tier, *, combat=False, keep=None):
    """PatrolRoute.Select and CombatModel.Choose in native candidate order."""
    scores = np.asarray(scores, dtype=float)
    ids = np.asarray(ids, dtype=np.uint64).reshape(-1)
    valid = legal.any(1)
    masked = np.where(legal, scores, -np.inf)
    best = masked.argmax(1)
    peak = np.where(valid, masked.max(1), 0.)
    if keep is not None:
        ties = keep & legal & (masked == peak[:, None])
        best = np.where(ties.any(1), ties.argmax(1), best)
    if tier < 8:
        tick = int(now * 4.)
        if combat:
            h = ((ids * 397 + tick) * 2654435761) & 0xffffffff
            draw = (h ^ (h >> 16)) / 4294967295.
        else:
            h = (ids * 2654435761 ^ (tick * 2246822519) ^ 0x9e3779b9) & 0xffffffff
            h = ((h ^ (h >> 16)) * 3266489917) & 0xffffffff
            draw = ((h ^ (h >> 15)) & 0xffffff) / 16777216.
        temp = .35 if tier >= 6 else .90
        weights = np.exp(np.clip((masked - peak[:, None]) / temp, -20 if combat else -30, 0.)) * legal
        acc = weights.cumsum(1)
        picked = legal & (acc >= (draw * acc[:, -1])[:, None])
        best = np.where(picked.any(1), picked.argmax(1), best)
    return np.where(valid, best, -1)


def exploration_bonus(own, peer, now, clue):
    age = now - np.maximum(own, peer)
    bonus = np.select([np.isinf(age), ~np.isfinite(own) | (age >= 45.), age >= 30.],
                      [.45, .28, .15], 0.)
    return np.where(clue[:, None], 0., bonus).astype(np.float32)
