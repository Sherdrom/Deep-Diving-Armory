"""Two independent, frozen N7 sides on the unchanged 5v5 arena."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

import numpy as np
import torch

from combat_intent import Intent, config
from combat_main import checked_files, read
from endgame_audit import require
from endgame_plan import BASE, RUNS, SOURCE
from endgame_rollout import World, games, opening
from graph_torch import CommandHead, CombatHead, ModuleHeads, canonical, pin
from intent_experiment import frozen
import selfplay_train as st
from team_plan import SECOND
from team_rollout import valid_space

BATCH = 24
CORE = ('g78', 'archive42', 'pressure')
TEST = ('g78', 'archive42', 'reserve')
LEAGUE = RUNS.parent/'league'


def policies():
    files = checked_files(SOURCE)
    original = dict(command=read(files['t0_cmd']), space=read(files['t0_g2']), combat=read(files['t0_cmb']))

    def mix(gen, support):
        return dict(command=read(LEAGUE/f'def_gen{support}_cmd.json'),
                    space=read(LEAGUE/f'g2_gen{gen}.json'), combat=read(LEAGUE/f'combat_gen{gen}.json'))

    # An unseen defensive style. No searches or development games against this bundle.
    reserve = mix(64, 62)
    reserve['combat']['movementIntent'] = config('fixed', window=4)
    reserve['combat']['layers']['logits'][0][-1] += .25
    return dict(base=dict(original, combat=read(BASE)), g78=original, archive42=mix(42, 48),
                pressure=dict(original, combat=read(SECOND/'candidate.json')), reserve=reserve)


def route(model, side):
    return dict(command=None if side else pin(canonical(model['command'])),
                space=pin(canonical(model['space'])), combat=pin(canonical(model['combat'])),
                gate=model['combat'].get('movementIntent'))


@dataclass
class Player:
    command: object
    space: object
    combat: object
    gate: Intent
    memory: torch.Tensor
    proof: dict


def mount(bundle, side, size):
    raw = dict(bundle['combat'])
    gate = Intent(size*5, raw.pop('movementIntent', None))

    def load(cls, obj):
        return cls.restore(canonical(obj)).float().eval().requires_grad_(False)

    return Player(None if side else load(CommandHead, bundle['command']),
                  load(ModuleHeads, bundle['space']), load(CombatHead, raw), gate,
                  torch.zeros((size*5, 64)), route(bundle, side))


class Observer(st.PolicyArena):
    """Only observe dispatch, commit and movement. Never retain targets for the policy."""
    def track(self):
        self.used = [Counter(), Counter()]
        self.pending = [None, None]
        self.trail = [np.full((2, self.b*5), -1) for _ in range(2)]
        self.rows = [None, None]
        self.trace = [sha256(), sha256()]

    def finish(self, side, name, mask):
        trail = self.trail[side]
        stop = (trail[0] >= 0) & mask
        self.used[side][name] += int(stop.sum())
        trail[0, stop] = -1

    def _store_g2(self, side, acts, k):
        task, mask = self.pending[side]
        rows = np.flatnonzero(valid_space(self, side, task, mask))
        self.rows[side] = rows
        if not side:
            assigned = (self.until[0] > self.t*self.dt) & (self.until[0] != self.before_orders)
            self.used[0]['orders'] += int(assigned.sum())
            self.trace[0].update(np.where(assigned, self.goal[0], -1).tobytes())
        dest, slot = self.trail[side]
        replaced = self.patrol_due(side).ravel() & ((task != dest) | (acts['slot'] != slot))
        replaced[rows] = True
        self.finish(side, 'repick', replaced & (task == dest))
        self.finish(side, 'retask', replaced)
        dest[rows], slot[rows] = task[rows], acts['slot'][rows]
        self.used[side]['picks'] += len(rows)
        super()._store_g2(side, acts, k)
        require(np.array_equal(self.g2_slot[side].ravel()[rows], slot[rows]), 'G2 not stored')
        self.trace[side].update(rows.tobytes())
        self.trace[side].update(slot[rows].tobytes())

    def _commit(self, side, actions, now, issued, deadline, last_gap):
        super()._commit(side, actions, now, issued, deadline, last_gap)
        dest = self.trail[side][0]
        rows = self.rows[side]
        lost = self.goal[side].ravel() != dest
        require(not lost[rows].any(), 'slot displaced at commit')
        self.used[side]['commits'] += len(rows)
        self.finish(side, 'inactive', lost & (~self.alive[side].ravel() | ~self.live.repeat(5)))
        self.finish(side, 'contact', lost & self.in_contact[side].ravel())
        self.finish(side, 'order', lost & (self.until[side].ravel() > now))
        self.finish(side, 'reset', lost)

    def arrived(self, before):
        for s in (0, 1):
            dest, point = self.trail[s]
            at = self.at[s].ravel()
            self.finish(s, 'reached', (at != before[s].ravel()) & (at == dest) & (self.at_slot[s].ravel() == point))
            self.finish(s, 'end', ~self.live.repeat(5))

    def _set_combat(self, side, actions):
        super()._set_combat(side, actions)
        take = actions >= 0
        require(np.array_equal(self.combat_act[side].ravel()[take], actions[take]), 'combat rejected')
        self.trace[side].update(actions.tobytes())
        for a, n in enumerate(np.bincount(actions[take], minlength=6)):
            self.used[side][f'act{a}'] += int(n)


@torch.no_grad()
def play(job):
    spec, learner, opponent = job
    name, seed, side = spec['layout'], spec['seed'], spec['side']
    (defender, _, attacker, _, _, tactics), maps = frozen(SOURCE)
    m = maps[name]
    e = Observer(m, BATCH, seed, atk_archetype='neural', tactics0=tactics, tactics1=tactics,
                 n0=5, n1=5, sparring=True, seconds=120, tier=7)
    e.track()
    start = opening(e)
    players = [mount(learner if s == side else opponent, s, BATCH) for s in (0, 1)]
    w = World(e, None, None, None, st.CombatCredit._health(e), np.full(BATCH, -1))
    w.observe()
    adj = torch.as_tensor(m.adj, dtype=torch.float32)
    idx = torch.arange(5*BATCH)
    while e.live.any():
        patrols, actions, moves = [], [], []
        for s, policy in enumerate((defender, attacker)):
            p = players[s]
            obs = e.observe_attacker() if s else e.observe_defender()
            x, loc, extra, mask = st.tensors(obs, 'cpu')
            out = policy(x, adj, loc, extra, p.memory)
            p.memory = st.next_memory(p.memory, out.hidden, loc, mask)
            patrol = st.patrol_decide(e, s, out.scores, x, loc, mask)
            task, node = patrol.numpy(), out.g[idx, patrol]
            patrols.append(task)
            if not s:
                local = torch.as_tensor(e.defender_cmd_features(task[::5]), dtype=torch.float32)
                command = p.command(out.fused[::5], node[::5], local).argmax(1).numpy()
                e.before_orders = e.until[0].copy()
                e.used[0]['commandCalls'] += 1
            move, _, features = st.g2_decide(p.space, out.fused, node, obs, task, env=e, side=s)
            e.pending[s] = task, features[1].numpy()
            e.used[s]['g2Calls'] += 1
            moves.append(move)
            f, legal, _ = e.policy_features(s, p.combat)
            proposed = st.combat_decide(p.combat, p.memory, f, legal, env=e, side=s)[0]
            actions.append(p.gate.decide(e, s, proposed, f, legal))
        before = e.at.copy()
        e.step(patrols[0], command, patrols[1], *moves, *actions)
        e.arrived(before)
        w.observe()
    return dict(**spec, opening=start, games=games(w, side, np.ones(BATCH, bool)),
                teams=[dict(route=p.proof, used=dict(e.used[s]), stats=dict(p.gate.stats),
                            trace=e.trace[s].hexdigest()) for s, p in enumerate(players)])
