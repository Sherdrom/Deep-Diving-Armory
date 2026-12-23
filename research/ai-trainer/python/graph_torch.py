"""G1 float64 reference. No sampler, engine state or trainable specialist lives here."""
from hashlib import sha256
import json
from typing import NamedTuple

import torch
from torch import nn

from combat_intent import Intent

SCHEMA = "patrol-graph/4"
ORIGIN = "synthetic-navigation/4"
NODES = ("ownAge ownKnown peerAge peerKnown claimAge claimKnown inverseHops degree "
         "here goal clue width height distance water fire breach combatHeat").split()
SCENE = "ongoing timeLeft elapsed gap progressKnown progress pathKnown blocked final interval clueKnown clueAge duration confirmed covered issued".split()
EXTRA = "vitality vitalityKnown oxygen oxygenKnown legalCount anyFreshClaim ammoRatio isSniper isHeavy isGrenadier isMedic isAssault waterSafe".split()
H = 64
SIZES = dict(encoder1=(83, 128), encoder2=(128, 64), graphContext=(64, 16),
             neighbor1=(68, 32), neighbor2=(64, 32),
             update=(128, 64), reset=(128, 64), proposal=(128, 64),
             fusion=(160, 64), actor=(116, 32), score=(32, 1),
             critic=(64, 32), value=(32, 1))


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def pin(data):
    return sha256(data).hexdigest()


class Output(NamedTuple):
    scores: torch.Tensor | None
    hidden: torch.Tensor
    value: torch.Tensor | None
    fused: torch.Tensor
    g: torch.Tensor


def pool_weights(x):
    """One here row, region mean, and zero or one current goal. No graph IDs."""
    region = ((x[:, :, 6] > 0) | (x[:, :, 8] > 0)).to(x.dtype)
    return torch.stack((x[:, :, 8], region / region.sum(1, keepdim=True), x[:, :, 9]), 1)


def pools(x, features):
    return (pool_weights(x) @ features).flatten(1)


def extra_inputs(x, legal, vitality, oxygen, ammo=None, sniper=None, heavy=None,
                 grenadier=None, medic=None, assault=None, water_safe=None):
    """legal is the new-rank domain *before* keep/removal/same-boat masking.
    Pass normalized personal measurements (NaN = not observed).
    """
    region = (x[:, :, 6] > 0) | (x[:, :, 8] > 0)
    fresh = (region & (x[:, :, 5] == 1) & (x[:, :, 4] < 1)).any(1)
    count = legal.sum(1)
    if (legal.dtype != torch.bool or legal.shape != x.shape[:2] or (count > 64).any()
            or torch.isinf(vitality).any() or torch.isinf(oxygen).any()):
        raise ValueError("legal domain or personal measurement")
    values = []
    for v in (vitality, oxygen):
        values.extend((v.nan_to_num().clamp(0, 1), ~v.isnan()))
    z = torch.zeros_like(vitality, dtype=x.dtype)
    o = torch.ones_like(vitality, dtype=x.dtype)
    a = o if ammo is None else ammo.to(x.dtype).clamp(0, 1)
    sn = z if sniper is None else sniper.to(x.dtype).clamp(0, 1)
    hv = z if heavy is None else heavy.to(x.dtype).clamp(0, 1)
    gr = z if grenadier is None else grenadier.to(x.dtype).clamp(0, 1)
    md = z if medic is None else medic.to(x.dtype).clamp(0, 1)
    aslt = ((sn < 0.5) & (hv < 0.5) & (gr < 0.5) & (md < 0.5)).to(x.dtype) if assault is None else assault.to(x.dtype).clamp(0, 1)
    ws = z if water_safe is None else water_safe.to(x.dtype).clamp(0, 1)
    return torch.stack((*values, count.to(x.dtype) / 64, fresh, a, sn, hv, gr, md, aslt, ws), 1).to(x.dtype)


def choose(scores, legal, mask, keep=None):
    """Single observation. Return a node or None. legal holds node indices in caller order."""
    if (len(legal) > 64 or len(mask) != len(legal) or len(set(legal)) != len(legal)
            or any(not 0 <= i < len(scores) for i in legal)
            or keep is not None and not 0 <= keep < len(scores)):
        raise ValueError("candidate domain")
    best = keep
    for i, allowed in zip(legal, mask):
        if allowed and i != keep and (best is None or scores[i] > scores[best]):
            best = i
    return best


class Policy(nn.Module):
    def __init__(self):
        super().__init__()
        for key, (inputs, outputs) in SIZES.items():
            setattr(self, key, nn.Linear(inputs, outputs, dtype=torch.float64))

    def forward(self, x, adj, scene, extra, hidden, *, actor=True, critic=True, detach_value=False):
        """x[B,N,18], row-normalized adj[B,N,N] (zero if isolated), scene/extra/h[B,16/10/64].
        One forward per predecision snapshot. The caller commits hidden on return.
        """
        weights, e = self.encode(x, scene, extra)
        h = self.recurrent(e, hidden)
        return self.readout(x, adj, weights, e, h, actor=actor, critic=critic, detach_value=detach_value)

    def encode(self, x, scene, extra):
        weights = pool_weights(x)
        e = torch.cat((scene, (weights @ x).flatten(1), extra), 1)
        e = torch.tanh(self.encoder2(torch.tanh(self.encoder1(e))))
        return weights, e

    def recurrent(self, e, hidden):
        # Parallel temporal channel. No message from g enters this recurrence.
        both = torch.cat((e, hidden), 1)
        z, r = torch.sigmoid(self.update(both)), torch.sigmoid(self.reset(both))
        candidate = torch.tanh(self.proposal(torch.cat((e, r * hidden), 1)))
        return hidden + z * (candidate - hidden)

    def readout(self, x, adj, weights, e, h, *, actor=True, critic=True, detach_value=False, legal=None):
        # Identical context at all nodes, two independent neighborhood reductions.
        context = torch.tanh(self.graphContext(e))[:, None, :].expand(-1, x.size(1), -1)
        g = torch.cat((x, context), -1)
        for layer in (self.neighbor1, self.neighbor2):
            g = torch.tanh(layer(torch.cat((g, adj @ g), -1)))

        fused = torch.tanh(self.fusion(torch.cat((h, (weights @ g).flatten(1)), 1)))
        scores = estimate = None
        if actor:
            if legal is None:
                scores = self.node_scores(fused[:, None, :].expand(-1, x.size(1), -1), g, x)
            else:
                # The policy loss never reads excluded rooms. Include the keep slot as in logits().
                rows, nodes = (legal | x[:, :, 9].bool()).nonzero(as_tuple=True)
                selected = self.node_scores(fused[rows], g[rows, nodes], x[rows, nodes])
                scores = x.new_zeros(x.shape[:2]).index_put_((rows, nodes), selected)
        if critic:
            value_input = fused.detach() if detach_value else fused
            estimate = self.value(torch.tanh(self.critic(value_input))).squeeze(-1)
        return Output(scores, h, estimate, fused, g)

    def node_scores(self, fused, g, x):
        keep = x[..., 9]
        flags = torch.stack((keep, x[..., 10] * (1 - keep)), -1)
        terms = torch.cat((fused, g, x, flags), -1)
        return self.score(torch.tanh(self.actor(terms))).squeeze(-1)

    def export(self):
        layers = {}
        for key in SIZES:
            layer = getattr(self, key)
            m = torch.cat((layer.weight, layer.bias[:, None]), 1).detach()
            if not (m.abs() <= 32).all():
                raise ValueError(key)
            layers[key] = m.tolist()
        return canonical(dict(schema=SCHEMA, origin=ORIGIN, nodes=NODES, scene=SCENE,
                              extra=EXTRA, layers=layers))

    @classmethod
    def restore(cls, raw):
        obj = json.loads(raw)
        if (obj.get('schema') != SCHEMA or obj.get('origin') != ORIGIN
                or obj.get('nodes') != NODES or obj.get('scene') != SCENE
                or obj.get('extra') != EXTRA or set(obj.get('layers', ())) != set(SIZES)):
            raise ValueError("graph ABI")
        with torch.random.fork_rng(devices=[]):
            net = cls()
        with torch.no_grad():
            for key, (inputs, outputs) in SIZES.items():
                m = torch.tensor(obj['layers'][key], dtype=torch.float64)
                if m.shape != (outputs, inputs+1) or not (m.abs() <= 32).all():
                    raise ValueError(key)
                layer = getattr(net, key)
                layer.weight.copy_(m[:, :-1])
                layer.bias.copy_(m[:, -1])
        if net.export() != raw:
            raise ValueError("noncanonical graph model")
        return net

    @classmethod
    def load_or_expand(cls, raw):
        """Load patrol-graph/4 directly, or zero-pad new role columns from patrol-graph/3 or /2."""
        obj = json.loads(raw)
        if obj.get("schema") == SCHEMA:
            return cls.restore(raw)
        if obj.get("schema") == "patrol-graph/3":
            with torch.random.fork_rng(devices=[]):
                net = cls()
            with torch.no_grad():
                for key, (inputs, outputs) in SIZES.items():
                    m = torch.tensor(obj["layers"][key], dtype=torch.float64)
                    layer = getattr(net, key)
                    layer.bias.copy_(m[:, -1])
                    w_old = m[:, :-1]
                    if w_old.shape == (outputs, inputs):
                        layer.weight.copy_(w_old)
                    elif key == "encoder1":
                        # Old extra: [0..8] then [9]=waterSafe (col 79). New extra inserts 3 role cols at 79..81, waterSafe -> 82.
                        layer.weight.zero_()
                        layer.weight[:, 0:79].copy_(w_old[:, 0:79])
                        layer.weight[:, 82:83].copy_(w_old[:, 79:80])
                    else:
                        raise ValueError(f"unexpected shape mismatch on {key}")
            return net
        if obj.get("schema") != "patrol-graph/2":
            raise ValueError(f"unsupported graph schema: {obj.get('schema')}")
        with torch.random.fork_rng(devices=[]):
            net = cls()
        with torch.no_grad():
            for key, (inputs, outputs) in SIZES.items():
                m = torch.tensor(obj["layers"][key], dtype=torch.float64)
                layer = getattr(net, key)
                layer.bias.copy_(m[:, -1])
                w_old = m[:, :-1]
                if w_old.shape == (outputs, inputs):
                    layer.weight.copy_(w_old)
                elif key == "encoder1":
                    layer.weight.zero_()
                    layer.weight[:, 0:16].copy_(w_old[:, 0:16])
                    layer.weight[:, 16:30].copy_(w_old[:, 16:30])
                    layer.weight[:, 34:48].copy_(w_old[:, 30:44])
                    layer.weight[:, 52:66].copy_(w_old[:, 44:58])
                    layer.weight[:, 70:76].copy_(w_old[:, 58:64])
                elif key == "neighbor1":
                    layer.weight.zero_()
                    layer.weight[:, 0:14].copy_(w_old[:, 0:14])
                    layer.weight[:, 18:34].copy_(w_old[:, 14:30])
                    layer.weight[:, 34:48].copy_(w_old[:, 30:44])
                    layer.weight[:, 52:68].copy_(w_old[:, 44:60])
                elif key == "actor":
                    layer.weight.zero_()
                    layer.weight[:, 0:64].copy_(w_old[:, 0:64])
                    layer.weight[:, 64:96].copy_(w_old[:, 64:96])
                    layer.weight[:, 96:110].copy_(w_old[:, 96:110])
                    layer.weight[:, 114:116].copy_(w_old[:, 110:112])
                else:
                    raise ValueError(f"unexpected shape mismatch on {key}")
        return net


CMD_SCHEMA = "sector-command/2"
CMD_FEATURES = ("hasIdle idleFrac ordDistGoal ordDistHome clueKnown clueConfirmed "
                "eliteHomeHops ordReport hasSniper targetHazard squadLowAmmo combatHeat").split()
CMD_ACTIONS = ["hold_cover", "push_probe", "converge", "overwatch_regroup"]


class CommandHead(nn.Module):
    """4-action role/hazard-aware tactical command head (108 -> 16 -> 4) sharing G1's latent space."""
    def __init__(self):
        super().__init__()
        self.hidden = nn.Linear(108, 16, dtype=torch.float64)
        self.logits = nn.Linear(16, 4, dtype=torch.float64)
        with torch.no_grad():
            nn.init.xavier_uniform_(self.hidden.weight, gain=0.5)
            nn.init.zeros_(self.hidden.bias)
            nn.init.zeros_(self.logits.weight)
            nn.init.zeros_(self.logits.bias)

    def forward(self, fused, g_node, local):
        x = torch.cat((fused, g_node, local), -1)
        return self.logits(torch.tanh(self.hidden(x)))

    def export(self):
        layers = {}
        for key in ("hidden", "logits"):
            layer = getattr(self, key)
            m = torch.cat((layer.weight, layer.bias[:, None]), 1).detach()
            if not (m.abs() <= 32).all():
                raise ValueError(key)
            layers[key] = m.tolist()
        return canonical(dict(schema=CMD_SCHEMA, features=CMD_FEATURES,
                              actions=CMD_ACTIONS, layers=layers))

    @classmethod
    def restore(cls, raw):
        obj = json.loads(raw)
        if (obj.get("schema") != CMD_SCHEMA or obj.get("features") != CMD_FEATURES
                or obj.get("actions") != CMD_ACTIONS or set(obj.get("layers", ())) != {"hidden", "logits"}):
            raise ValueError("command head ABI")
        with torch.random.fork_rng(devices=[]):
            net = cls()
        with torch.no_grad():
            for key, (ins, outs) in (("hidden", (108, 16)), ("logits", (16, 4))):
                m = torch.tensor(obj["layers"][key], dtype=torch.float64)
                if m.shape != (outs, ins + 1) or not (m.abs() <= 32).all():
                    raise ValueError(key)
                layer = getattr(net, key)
                layer.weight.copy_(m[:, :-1])
                layer.bias.copy_(m[:, -1])
        if net.export() != raw:
            raise ValueError("noncanonical command head")
        return net

    @classmethod
    def load_or_expand(cls, raw):
        obj = json.loads(raw)
        if obj.get("schema") == CMD_SCHEMA:
            return cls.restore(raw)
        if obj.get("schema") != "sector-command/1":
            raise ValueError(f"unsupported command schema: {obj.get('schema')}")
        with torch.random.fork_rng(devices=[]):
            net = cls()
        with torch.no_grad():
            mh = torch.tensor(obj["layers"]["hidden"], dtype=torch.float64)
            ml = torch.tensor(obj["layers"]["logits"], dtype=torch.float64)
            net.hidden.weight.zero_()
            net.hidden.weight[:, :104].copy_(mh[:, :104])
            net.hidden.bias.copy_(mh[:, 104])
            net.logits.weight.zero_()
            net.logits.weight[:3, :].copy_(ml[:, :16])
            net.logits.bias.zero_()
            net.logits.bias[:3].copy_(ml[:, 16])
        return net


G2_SCHEMA = "patrol-modules/1"
G2_ORIGIN = "synthetic-modules/1"
G2_FEATURES = dict(
    space="localX localY absX absY travel links hops clearance".split(),
    cooperation="ownAge peerAge peerKnown claimAge claimKnown inverseHops confirmed covered".split(),
    state="vitality vitalityKnown oxygen oxygenKnown distance inverseHops blocked confirmed".split(),
    interaction="vitality vitalityKnown oxygen oxygenKnown dx absDy up progress".split(),
)


class ModuleHeads(nn.Module):
    """Unfrozen G2 4 specialist heads (space, cooperation, state, interaction), each 104 -> 16 -> 1."""
    def __init__(self, parent_meta=None):
        super().__init__()
        self.parent_meta = parent_meta or {}
        for name in G2_FEATURES:
            setattr(self, f"{name}_hidden", nn.Linear(104, 16, dtype=torch.float64))
            setattr(self, f"{name}_score", nn.Linear(16, 1, dtype=torch.float64))

    def score_head(self, name: str, fused: torch.Tensor, g_node: torch.Tensor, local: torch.Tensor) -> torch.Tensor:
        x = torch.cat((fused, g_node, local), -1)
        h = torch.tanh(getattr(self, f"{name}_hidden")(x))
        return getattr(self, f"{name}_score")(h).squeeze(-1)

    def export(self):
        heads = {}
        for name, feats in G2_FEATURES.items():
            hl = getattr(self, f"{name}_hidden")
            sl = getattr(self, f"{name}_score")
            hm = torch.cat((hl.weight, hl.bias[:, None]), 1).detach()
            sm = torch.cat((sl.weight, sl.bias[:, None]), 1).detach()
            if not (hm.abs() <= 32).all() or not (sm.abs() <= 32).all():
                raise ValueError(name)
            heads[name] = dict(features=feats, hidden=hm.tolist(), score=sm.tolist())
        return canonical(dict(schema=G2_SCHEMA, origin=G2_ORIGIN, parent=self.parent_meta, heads=heads))

    @classmethod
    def restore(cls, raw):
        obj = json.loads(raw)
        if obj.get("schema") != G2_SCHEMA or obj.get("origin") != G2_ORIGIN:
            raise ValueError("g2 modules ABI")
        with torch.random.fork_rng(devices=[]):
            net = cls(parent_meta=obj.get("parent", {}))
        with torch.no_grad():
            for name, feats in G2_FEATURES.items():
                hd = obj["heads"][name]
                if hd.get("features") != feats:
                    raise ValueError(f"g2 features {name}")
                hm = torch.tensor(hd["hidden"], dtype=torch.float64)
                sm = torch.tensor(hd["score"], dtype=torch.float64)
                if hm.shape != (16, 105) or sm.shape != (1, 17):
                    raise ValueError(f"g2 shape {name}")
                hl = getattr(net, f"{name}_hidden")
                sl = getattr(net, f"{name}_score")
                hl.weight.copy_(hm[:, :-1])
                hl.bias.copy_(hm[:, -1])
                sl.weight.copy_(sm[:, :-1])
                sl.bias.copy_(sm[:, -1])
        return net


COMBAT_SCHEMA = "combat-head/2"
OVERRIDE_SCHEMA = "combat-head/3"
COMBAT_FEATURES = (
    "hpRatio ammoRatio hasLoadedGun hasFrag hasSmoke hasThermal "
    "roleAssault roleSniper roleHeavy roleGrenadier "
    "underFire distNorm differentRoom enemyClustered enemyHpRatio "
    "inSmoke allyCountNorm targetVisible "
    "gunLoad otherLoad gunReserve otherReserve usingSecondary hasMelee"
).split()
COMBAT_ACTIONS = ["shoot_hold", "shoot_push", "shoot_retreat_cover", "throw_frag", "throw_smoke", "suppress",
                  "switch_weapon", "reload", "melee"]


class CombatHead(nn.Module):
    """v3 keeps the exact v1 policy and adds three independent weapon override scores."""
    def __init__(self, weapons=True, *, fallback=False):
        super().__init__()
        if fallback and not weapons:
            raise ValueError("override head requires weapons")
        self.fallback = fallback
        self.weapons = weapons
        self.movement_intent = None
        self.features = COMBAT_FEATURES if weapons else COMBAT_FEATURES[:18]
        self.actions = COMBAT_ACTIONS if weapons else COMBAT_ACTIONS[:6]
        self.hidden = nn.Linear(82 if fallback else 64 + len(self.features), 32, dtype=torch.float64)
        self.logits = nn.Linear(32, 6 if fallback else len(self.actions), dtype=torch.float64)
        if fallback:
            self.override = nn.Linear(32 + 6, 3, dtype=torch.float64)
            nn.init.zeros_(self.override.weight)
            # A fourth, fixed zero score means leave weapon handling to the game.
            nn.init.constant_(self.override.bias, -4.2)
            self.hidden.requires_grad_(False)
            self.logits.requires_grad_(False)
        with torch.no_grad():
            nn.init.xavier_uniform_(self.hidden.weight, gain=0.5)
            nn.init.zeros_(self.hidden.bias)
            nn.init.zeros_(self.logits.weight)
            prior = [.4, 0., -.1, -.3, -.4, 0., -.9, .1, 0.]
            self.logits.bias.copy_(self.logits.bias.new_tensor(prior[:self.logits.out_features]))

    def get_extra_state(self):
        return self.movement_intent

    def set_extra_state(self, state):
        if state is not None:
            if self.weapons:
                raise ValueError("movementIntent requires combat-head/1")
            if not isinstance(state, dict) or not {"mode", "weights"} <= state.keys():
                raise ValueError("movementIntent ABI")
            Intent(0, state)  # Use the rollout ABI without keeping actor state in the head.
        self.movement_intent = state

    def _load_from_state_dict(self, state_dict, prefix, *args):
        # Older checkpoints contain just the layer tensors.
        state_dict.setdefault(prefix + "_extra_state", None)
        super()._load_from_state_dict(state_dict, prefix, *args)

    @torch.no_grad()
    def upgrade(self, *, fallback=False):
        if self.weapons:
            raise ValueError("already combat v2")
        if self.movement_intent is not None:
            raise ValueError("movementIntent requires combat-head/1")
        net = CombatHead(fallback=fallback).to(self.hidden.weight)
        net.hidden.weight.zero_()
        net.hidden.weight[:, :82].copy_(self.hidden.weight)
        net.hidden.bias.copy_(self.hidden.bias)
        net.logits.weight[:6].copy_(self.logits.weight)
        net.logits.bias[:6].copy_(self.logits.bias)
        return net

    def forward(self, gru_hidden, features):
        if self.fallback:
            h = torch.tanh(self.hidden(torch.cat((gru_hidden, features[..., :18]), -1)))
            extra = self.override(torch.cat((h, features[..., 18:]), -1))
            return torch.cat((self.logits(h), extra), -1)
        x = torch.cat((gru_hidden, features), -1)
        return self.logits(torch.tanh(self.hidden(x)))

    def export(self):
        layers = {}
        for key, layer in self.named_children():
            m = torch.cat((layer.weight, layer.bias[:, None]), 1).detach()
            if not (m.abs() <= 32).all():
                raise ValueError(key)
            layers[key] = m.tolist()
        schema = OVERRIDE_SCHEMA if self.fallback else COMBAT_SCHEMA if self.weapons else "combat-head/1"
        obj = dict(schema=schema, features=self.features, actions=self.actions, layers=layers)
        if self.movement_intent is not None:
            obj["movementIntent"] = self.movement_intent
        return canonical(obj)

    @classmethod
    def restore(cls, raw):
        obj = json.loads(raw)
        with torch.random.fork_rng(devices=[]):
            net = cls(weapons=obj.get("schema") != "combat-head/1", fallback=obj.get("schema") == OVERRIDE_SCHEMA)
        if (obj.get("schema") not in ("combat-head/1", COMBAT_SCHEMA, OVERRIDE_SCHEMA) or obj.get("features") != net.features
                or obj.get("actions") != net.actions or set(obj.get("layers", ())) != set(dict(net.named_children()))):
            raise ValueError("combat head ABI")
        with torch.no_grad():
            for key, layer in net.named_children():
                ins, outs = layer.in_features, layer.out_features
                m = torch.tensor(obj["layers"][key], dtype=torch.float64)
                if m.shape != (outs, ins + 1) or not (m.abs() <= 32).all():
                    raise ValueError(key)
                layer.weight.copy_(m[:, :-1])
                layer.bias.copy_(m[:, -1])
        if "movementIntent" in obj:
            if obj["movementIntent"] is None:
                raise ValueError("movementIntent ABI")
            net.set_extra_state(obj["movementIntent"])
            # The bundled intent model is indented. Still check every field and layer.
            raw = canonical(obj)
        if net.export() != raw:
            raise ValueError("noncanonical combat head")
        return net
