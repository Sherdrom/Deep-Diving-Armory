"""Personal, location-keyed observation history. Pure offline extension of frozen G1."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sys

import torch
from torch import nn

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))
from intent_graph.network import Policy, Output, canonical, pin, pools
from intent_modules.module_model import Modules

ARCH = 'f25ef4f84688b48775ba8d70813c67d629721e79417d33782402a3e88a74e79a'
DESIGN = '80ff876d245ffa8d55e696fc835ee0d95c412fa38ffa620f2a52a111716c61bf'
D = torch.float64
TTL = 4.
EPS = 1.e-5


def require(ok, why):
    if not ok:
        raise ValueError(why)


def contract():
    a = (HERE/'architecture.json').read_bytes()
    require(pin(a) == ARCH and pin((HERE/'DESIGN.md').read_bytes()) == DESIGN, 'contract')
    return json.loads(a)


def frozen():
    spec = contract()
    result = []
    for folder, name, cls in [('intent_graph', 'parent', Policy), ('intent_modules', 'modules', Modules)]:
        raw = (HERE.parent/folder/'model.json').read_bytes()
        require(pin(raw) == spec[name], name)
        result.append(cls.restore(raw).eval().requires_grad_(False))
    return tuple(result)


def load(raw, expected):
    require(pin(raw) == expected, 'projection digest')
    g1, g2 = frozen()
    return g1, g2, Recall.restore(raw).eval().requires_grad_(False)


@dataclass(frozen=True)
class Signal:
    goal: int
    age: float
    confirmed: bool
    covered: bool


@dataclass(frozen=True, eq=False)
class Preview:
    nodes: tuple
    rows: tuple


def seconds(x):
    return type(x) in (float, int) and math.isfinite(x) and x >= 0


class Memory:
    """Scope = (game, seat, actor, life). at is a node ID, own is raw visit age in seconds."""
    def __init__(self, scope):
        require(type(scope) is tuple and len(scope) == 4 and all(
            type(v) in (int, str) and v != '' for v in scope), 'owner')
        self._scope = scope
        self._book = {}
        self._pending = None
        self._last = None
        self._closed = False

    def _check(self, scope):
        require(not self._closed and scope == self._scope and
                all(type(a) is type(b) for a,b in zip(scope, self._scope)), 'owner')

    def preview(self, scope, now, ids, at, own, signal=None):
        self._check(scope)
        require(seconds(now) and (self._last is None or now >= self._last), 'clock')
        ids, own = tuple(ids), tuple(own)
        require(all(type(i) is int and i > 0 for i in ids) and len(ids) == len(set(ids))
                and type(at) is int and at in ids and len(ids) == len(own), 'graph')
        require(all(a is None or seconds(a) for a in own), 'visit')
        s = signal
        if s is not None:
            require(isinstance(s, Signal) and type(s.goal) is int and s.goal > 0
                    and seconds(s.age) and type(s.confirmed) is bool and type(s.covered) is bool,
                    'signal')
        visits = dict(zip(ids, own))

        def valid(i, age):
            return (i in visits and i != at and 0 <= age < TTL and
                    (visits[i] is None or visits[i] > age + EPS))

        pending = {i:(t, covered) for i,(t, covered) in self._book.items() if valid(i, now-t)}
        rows = []
        for i in ids:
            if i not in pending or (s is not None and s.goal == i and s.age < TTL):
                rows.append((0., 0.))
            else:
                t, covered = pending[i]
                r = 1. - (now-t)/TTL
                rows.append((r, r if covered else 0.))
        if s is not None and s.confirmed and valid(s.goal, s.age):
            t = now-s.age
            if s.goal not in pending or t > pending[s.goal][0] + EPS:
                pending[s.goal] = (t, s.covered)
        ticket = Preview(ids, tuple(rows))
        # Only the newest preview can be committed. Nothing is stored in the ticket
        # except the old visible rows, never an observation from the return path.
        self._pending = ticket, now, pending
        return ticket

    def _take(self, scope, ticket):
        self._check(scope)
        require(self._pending is not None and self._pending[0] is ticket, 'stale preview')
        _, now, book = self._pending
        self._pending = None
        return now, book

    def commit(self, scope, ticket):
        self._last, self._book = self._take(scope, ticket)

    def discard(self, scope, ticket):
        self._take(scope, ticket)

    def close(self, scope):
        self._check(scope)
        self._book.clear()
        self._pending = self._last = None
        self._closed = True


class Recall(nn.Module):
    def __init__(self):
        super().__init__()
        self.projection = nn.Parameter(torch.zeros(32, 2, dtype=D))

    def export(self):
        a = contract()
        require(self.projection.shape == (32,2) and self.projection.dtype == D
                and (self.projection.abs() <= 32).all(), 'invalid projection')
        return canonical(dict(schema=a['modelSchema'], origin=a['origin'], parent=a['parent'],
                              modules=a['modules'], columns=a['columns'], projection=self.projection.tolist()))

    @classmethod
    def restore(cls, raw):
        w = json.loads(raw)['projection']
        require(type(w) is list and len(w) == 32 and all(
            type(row) is list and len(row) == 2 and all(type(v) in (float, int) and abs(v) <= 32
                                                       for v in row) for row in w), 'invalid projection')
        model = cls()
        with torch.no_grad():
            model.projection.copy_(torch.tensor(w, dtype=D))
        require(model.export() == raw, 'noncanonical projection or binding')
        return model

    def forward(self, parent, x, adj, scene, extra, hidden, rows, *, enabled=True, trace=None):
        """One predecision snapshot. No ranking, timing, execution or memory side effects."""
        require(type(enabled) is bool and not any(p.requires_grad for p in parent.parameters()),
                'frozen parent required')
        if not enabled:
            return parent(x, adj, scene, extra, hidden)
        require(rows.shape == (*x.shape[:2],2) and rows.dtype == D and (rows >= 0).all()
                and (rows <= 1).all() and ((rows[...,1] == 0) | (rows[...,1] == rows[...,0])).all(),
                'recall columns')
        e = torch.cat((scene, pools(x,x), extra), 1)
        e = torch.tanh(parent.encoder2(torch.tanh(parent.encoder1(e))))
        both = torch.cat((e,hidden), 1)
        z, r = torch.sigmoid(parent.update(both)), torch.sigmoid(parent.reset(both))
        candidate = torch.tanh(parent.proposal(torch.cat((e,r*hidden),1)))
        h = hidden + z*(candidate-hidden)
        context = torch.tanh(parent.graphContext(e))[:,None,:].expand(-1,x.size(1),-1)
        initial = torch.cat((x,context), -1)
        u = parent.neighbor1(torch.cat((initial,adj @ initial), -1))
        addition = rows @ self.projection.T
        first = torch.tanh(u + addition)
        g = torch.tanh(parent.neighbor2(torch.cat((first,adj @ first),-1)))
        f = torch.tanh(parent.fusion(torch.cat((h,pools(x,g)),1)))
        keep = x[:,:,9]
        flags = torch.stack((keep,x[:,:,10]*(1-keep)),-1)
        terms = torch.cat((f[:,None,:].expand(-1,x.size(1),-1),g,x,flags),-1)
        scores = parent.score(torch.tanh(parent.actor(terms))).squeeze(-1)
        value = parent.value(torch.tanh(parent.critic(f))).squeeze(-1)
        if trace is not None:
            trace.update(encoded=e, u=u, addition=addition, first=first)
        return Output(scores,h,value,f,g)
