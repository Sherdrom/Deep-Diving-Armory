"""Optional weapon commands over an unchanged six-action combat policy."""
import numpy as np
import torch

from guard_runtime import native_choice
from selfplay_env import Arena5v5


class PolicyArena(Arena5v5):
    """Bind per-actor v1/v2 orders to the frozen arena's team-wide action API."""
    def policy_features(self, side, net):
        if not net.fallback:
            return super().combat_features(side, net.weapons)
        feats, legal, active = super().combat_features(side, True)
        # v2 suppresses old actions when dry. Restore the exact original choices.
        if (active & (feats[:, 18] <= 0)).any():
            legal[:, :6] = super().combat_features(side, False)[1]
        self._combat_legal[side] = legal.reshape(self.b, -1, 9)
        if not hasattr(self, "fallback_sides"):
            self.fallback_sides = set()
            self.overrides = np.zeros(3, dtype=int)
        self.fallback_sides.add(side)
        return feats, legal, active

    def _set_combat(self, side, actions):
        if side not in getattr(self, "fallback_sides", ()) or actions is None:
            return super()._set_combat(side, actions)
        idx = side, slice(None), slice(0, self.n1 if side else self.n0)
        now = self.t * self.dt
        picked = np.asarray(actions).reshape(self.combat_act[idx].shape)
        selected = picked >= 6
        holding = (self.combat_act[idx] >= 6) & (self.next_combat[idx] > now)
        if not selected.any() and not holding.any():
            self._combat_legal[side] = self._combat_legal[side][..., :6]
            return super()._set_combat(side, actions)
        # In mixed batches only explicit commands own weapons or get a v2 lock.
        super()._set_combat(side, actions)
        self.weapon_control[idx] &= self.combat_act[idx] >= 6
        self.next_combat[idx][(picked == 3) | (picked == 4)] = now + .25
        self.overrides += np.bincount(picked[selected] - 6, minlength=3)


def override_logits(raw, legal):
    # Index zero leaves weapon handling to the incumbent. A pending melee
    # command can mask it until the swing is completed or becomes infeasible.
    keep = legal[:, :6].any(1) | ~legal.any(1)
    scores = torch.cat((torch.zeros_like(raw[:, :1]), raw[:, 6:]), 1)
    return scores.masked_fill(~torch.cat((keep[:, None], legal[:, 6:]), 1), -1e9)


def choose_override(raw, legal, sample, env, side):
    gate = override_logits(raw, legal)
    if env is None:
        base = raw[:, :6].masked_fill(~legal[:, :6], -1e9).argmax(1).detach().numpy()
    else:
        ids = env.actor_id[side, :, :env.n1 if side else env.n0].astype(np.int64)
        now = env.t * env.dt
        base = native_choice(raw[:, :6].detach().numpy(), legal[:, :6].numpy(), ids, now, env.tier, combat=True)
    taken = None
    if sample:
        # Explore only the new gate at unit temperature. PPO replays the same law.
        dist = torch.distributions.Categorical(logits=gate)
        pick = dist.sample()
        taken = (dist.log_prob(pick), pick)
        choice = pick.numpy()
    elif env is None:
        choice = gate.argmax(1).numpy()
    else:
        # Independent draw: handing control back must not resample the old policy.
        scores = gate.detach().numpy()
        choice = native_choice(scores, scores > -1e8, ids + 65536, now, env.tier, combat=True)
    actions = np.where(choice > 0, choice + 5, base)
    return np.where(legal.any(1).numpy(), actions, -1), taken
