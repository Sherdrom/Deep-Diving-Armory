"""G2 detachable scoring heads. Only rank options already admitted by the caller."""
import hashlib
import json
from pathlib import Path

import torch
from torch import nn

HERE = Path(__file__).resolve().parent
PARENT = "2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688"
CONTRACT = "a62dcff71153137bd5cc5a0899725c39f3bd8daafd2a08f2cedff368e581e07e"
DESIGN = "6a2d13467155b6c83a9b5dd1184be30f3948f9f9593853f55a86e02d7b4b960d"
SCHEMA = "patrol-modules/1"
ORIGIN = "synthetic-modules/1"
ORDER = ("space", "cooperation", "state", "interaction")
D = torch.float64


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n').encode()


def pin(data):
    return hashlib.sha256(data).hexdigest()


def contract():
    raw = (HERE/'architecture.json').read_bytes()
    if pin(raw) != CONTRACT or pin((HERE/'DESIGN.md').read_bytes()) != DESIGN:
        raise ValueError("G2 contract hash")
    s = json.loads(raw)
    if (s['modelSchema'], s['origin'], s['parent'], tuple(s['order'])) != (SCHEMA, ORIGIN, PARENT, ORDER):
        raise ValueError("G2 ABI")
    return s


def reduce_action(name, scores, enabled):
    """None means do not override. Native preconditions remain external."""
    if name not in ORDER or type(enabled) is not bool:
        raise ValueError('module gate')
    if not enabled:
        return None
    if not torch.isfinite(scores).all():
        raise ValueError('nonfinite score')
    if name == 'space':
        if scores.ndim != 1 or not 2 <= len(scores) <= 64:
            return None
        return int(scores.argmax())
    if scores.ndim != 0:
        raise ValueError('binary score')
    return bool(scores > 0)


class Head(nn.Module):
    def __init__(self):
        super().__init__()
        self.hidden = nn.Linear(104, 16, dtype=D)
        self.score = nn.Linear(16, 1, dtype=D)

    def forward(self, fused, selected_g, local):
        if (local.ndim not in (2, 3) or local.size(-1) != 8
                or fused.shape != (len(local), 64) or selected_g.shape != (len(local), 32)):
            raise ValueError('G2 input dimensions')
        # The recurrent state and message passing are owned entirely by G1.
        context = torch.cat((fused.detach(), selected_g.detach()), -1)
        if local.ndim == 3:
            context = context[:, None, :].expand(-1, local.size(1), -1)
        x = torch.cat((context, local), -1)
        return self.score(torch.tanh(self.hidden(x))).squeeze(-1)


class Modules(nn.ModuleDict):
    def __init__(self):
        super().__init__({name: Head() for name in ORDER})

    def export(self):
        spec = contract()
        heads = {}
        for name in ORDER:
            obj = dict(features=spec['features'][name])
            for key in ('hidden', 'score'):
                layer = getattr(self[name], key)
                matrix = torch.cat((layer.weight, layer.bias[:, None]), 1).detach()
                if not (matrix.abs() <= 32).all():
                    raise ValueError('invalid matrix: '+name+'.'+key)
                obj[key] = matrix.tolist()
            heads[name] = obj
        return canonical(dict(schema=SCHEMA, origin=ORIGIN, parent=PARENT, heads=heads))

    @classmethod
    def restore(cls, raw):
        spec = contract()
        obj = json.loads(raw)
        if (obj.get('schema') != SCHEMA or obj.get('origin') != ORIGIN or obj.get('parent') != PARENT
                or set(obj.get('heads', {})) != set(ORDER)):
            raise ValueError('G2 model identity')
        with torch.random.fork_rng(devices=[]):
            net = cls()
        with torch.no_grad():
            for name in ORDER:
                head = obj['heads'][name]
                if set(head) != {'features', 'hidden', 'score'} or head['features'] != spec['features'][name]:
                    raise ValueError('G2 feature order')
                for key in ('hidden', 'score'):
                    layer = getattr(net[name], key)
                    m = torch.tensor(head[key], dtype=D)
                    if m.shape != (layer.out_features, layer.in_features+1) or not (m.abs() <= 32).all():
                        raise ValueError('invalid matrix: '+name+'.'+key)
                    layer.weight.copy_(m[:, :-1])
                    layer.bias.copy_(m[:, -1])
        if raw != net.export():
            raise ValueError('noncanonical G2 export')
        return net
