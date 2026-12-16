"""G1 float64 reference. No sampler, engine state or trainable specialist lives here."""
from hashlib import sha256
import json
from typing import NamedTuple

import torch
from torch import nn

SCHEMA = "patrol-graph/2"
ORIGIN = "synthetic-navigation/2"
NODES = "ownAge ownKnown peerAge peerKnown claimAge claimKnown inverseHops degree here goal clue width height distance".split()
SCENE = "ongoing timeLeft elapsed gap progressKnown progress pathKnown blocked final interval clueKnown clueAge duration confirmed covered issued".split()
EXTRA = "vitality vitalityKnown oxygen oxygenKnown legalCount anyFreshClaim".split()
H = 64
SIZES = dict(encoder1=(64, 128), encoder2=(128, 64), graphContext=(64, 16),
             neighbor1=(60, 32), neighbor2=(64, 32),
             update=(128, 64), reset=(128, 64), proposal=(128, 64),
             fusion=(160, 64), actor=(112, 32), score=(32, 1),
             critic=(64, 32), value=(32, 1))


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def pin(data):
    return sha256(data).hexdigest()


class Output(NamedTuple):
    scores: torch.Tensor
    hidden: torch.Tensor
    value: torch.Tensor
    fused: torch.Tensor
    g: torch.Tensor


def pools(x, features):
    """One here row, region mean, and zero or one current goal. No graph IDs."""
    region = ((x[:, :, 6] > 0) | (x[:, :, 8] > 0)).to(x.dtype)
    weights = torch.stack((x[:, :, 8], region / region.sum(1, keepdim=True), x[:, :, 9]), 1)
    return (weights @ features).flatten(1)


def extra_inputs(x, legal, vitality, oxygen):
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
    return torch.stack((*values, count.to(x.dtype) / 64, fresh), 1).to(x.dtype)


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
    if best is None and len(legal):
        raise ValueError("no valid graph target")
    return best


class Policy(nn.Module):
    def __init__(self):
        super().__init__()
        for key, (inputs, outputs) in SIZES.items():
            setattr(self, key, nn.Linear(inputs, outputs, dtype=torch.float64))

    def forward(self, x, adj, scene, extra, hidden):
        """x[B,N,14], row-normalized adj[B,N,N] (zero if isolated), scene/extra/h[B,16/6/64].
        One forward per predecision snapshot. The caller commits hidden on return.
        """
        e = torch.cat((scene, pools(x, x), extra), 1)
        e = torch.tanh(self.encoder2(torch.tanh(self.encoder1(e))))

        # Parallel temporal channel. No message from g enters this recurrence.
        both = torch.cat((e, hidden), 1)
        z, r = torch.sigmoid(self.update(both)), torch.sigmoid(self.reset(both))
        candidate = torch.tanh(self.proposal(torch.cat((e, r * hidden), 1)))
        h = hidden + z * (candidate - hidden)

        # Identical context at all nodes, two independent neighborhood reductions.
        context = torch.tanh(self.graphContext(e))[:, None, :].expand(-1, x.size(1), -1)
        g = torch.cat((x, context), -1)
        for layer in (self.neighbor1, self.neighbor2):
            g = torch.tanh(layer(torch.cat((g, adj @ g), -1)))

        fused = torch.tanh(self.fusion(torch.cat((h, pools(x, g)), 1)))
        keep = x[:, :, 9]
        flags = torch.stack((keep, x[:, :, 10] * (1 - keep)), -1)
        terms = torch.cat((fused[:, None, :].expand(-1, x.size(1), -1), g, x, flags), -1)
        scores = self.score(torch.tanh(self.actor(terms))).squeeze(-1)
        estimate = self.value(torch.tanh(self.critic(fused))).squeeze(-1)
        return Output(scores, h, estimate, fused, g)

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


CMD_SCHEMA = "sector-command/1"
CMD_FEATURES = "hasIdle idleFrac ordDistGoal ordDistHome clueKnown clueConfirmed eliteHomeHops ordReport".split()
CMD_ACTIONS = ["hold_cover", "push_probe", "converge"]


class CommandHead(nn.Module):
    """3-action tactical command head (104 -> 16 -> 3) sharing G1's fused/node latent space."""
    def __init__(self):
        super().__init__()
        self.hidden = nn.Linear(104, 16, dtype=torch.float64)
        self.logits = nn.Linear(16, 3, dtype=torch.float64)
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
            for key, (ins, outs) in (("hidden", (104, 16)), ("logits", (16, 3))):
                m = torch.tensor(obj["layers"][key], dtype=torch.float64)
                if m.shape != (outs, ins + 1) or not (m.abs() <= 32).all():
                    raise ValueError(key)
                layer = getattr(net, key)
                layer.weight.copy_(m[:, :-1])
                layer.bias.copy_(m[:, -1])
        if net.export() != raw:
            raise ValueError("noncanonical command head")
        return net
