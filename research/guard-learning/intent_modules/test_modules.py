"""Synthetic G2 read-only diagnostics. No native gates or physical effects are emulated."""
import argparse
import json
import math
from pathlib import Path
import sys
import unittest

import torch

if __package__:
    from .fit_modules import deterministic, frames, load_parent
    from .module_model import D, HERE, Modules, ORDER, PARENT, canonical, contract, pin, reduce_action
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from fit_modules import deterministic, frames, load_parent
    from module_model import D, HERE, Modules, ORDER, PARENT, canonical, contract, pin, reduce_action

FROZEN = "4acbf74c773db8e8d4ba714ff9591a1dda07e6ba5201a6d139002bdf060e76fd"


def load():
    deterministic()
    parent, graph = load_parent()
    raw = (HERE/'model.json').read_bytes()
    if pin(raw) != FROZEN:
        raise ValueError('unexpected G2 export')
    return parent, graph, Modules.restore(raw).eval()


def pick(name, s):
    return s.argmax(-1) if name == 'space' else (s > 0).long()


@torch.no_grad()
def compare(parent, graph, heads, split):
    """Same eligible row, domain and order. Never commit a counterfactual action."""
    tests = ('full', 'withoutF', 'withoutG', 'localOnly', 'withoutLocal')
    result = {name: dict(opportunities=0, nonFirstOrPositive=0, variants={
        key: dict(changed=0, matchedPreference=0) for key in tests}) for name in ORDER}
    for i in range(8):
        for frame in frames(parent, graph, i, split=split):
            for name, view in frame.heads.items():
                gate = view.eligible
                if not gate.any():
                    continue
                f, g, x, y = (v[gate] for v in (view.fused, view.g, view.local, view.label))
                row = result[name]
                truth = pick(name, y)
                row['opportunities'] += len(y)
                inputs = ((f, g, x), (0*f, g, x), (f, 0*g, x), (0*f, 0*g, x), (f, g, 0*x))
                decisions = [pick(name, heads[name](*args)) for args in inputs]
                row['nonFirstOrPositive'] += int((decisions[0] != 0).sum())
                for key, decision in zip(tests, decisions):
                    variant = row['variants'][key]
                    variant['changed'] += int((decisions[0] != decision).sum())
                    variant['matchedPreference'] += int((truth == decision).sum())
    return result


@torch.no_grad()
def controlled(parent, graph, heads):
    """Two-room controlled pairs. Room 1 is the only legal destination.
    Two distinct synthetic observations after the SAME first proposal test feedback.
    """
    z = torch.zeros((1, 64), dtype=D)

    def step(gap, vit=.85, oxy=.8, peer=False, recent=False, prior=None):
        x = torch.zeros((1, 2, 14), dtype=D)
        x[:, :, [0, 2, 4]] = 1.
        x[0, 0, :2] = torch.tensor([0. if prior is None else 5/24, 1.], dtype=D)
        x[0, 0, 8] = x[0, 1, 6] = 1.
        x[0, :, 7] = .2
        x[0, :, 11] = torch.tensor([.92, .15], dtype=D)
        x[0, :, 12] = .5
        x[0, 0, 13] = abs(1000.-gap)/1500.
        x[0, 1, 13] = gap/1500.
        if recent:
            x[0, 1, :2] = torch.tensor([4/24, 1.], dtype=D)
        if peer:
            x[0, 1, 2:6] = torch.tensor([.01, 1., .05, 1.], dtype=D)
        adj = torch.tensor([[[0., 1.], [1., 0.]]], dtype=D)
        scene = torch.zeros(1, 16, dtype=D)
        if prior is not None:
            x[0, 1, 9] = 1.
            scene[0, :10] = torch.tensor([1., 1/6, 5/6, gap/1500., 1.,
                                          min(1., (1100.-gap)/375), 1., 0., 0., 1.], dtype=D)
            scene[0, 15] = 1.
        ex = graph.extra_inputs(x, x[:, :, 6] > 0, torch.tensor([vit], dtype=D),
                                torch.tensor([oxy], dtype=D))
        out = parent(x, adj, scene, ex, z if prior is None else prior)
        selected = graph.choose(out.scores[0], [1], [prior is None], None if prior is None else 1)
        if selected != 1:
            raise ValueError('target')
        return out, x[0, selected], ex[0], scene[0]

    def read(name, obs, features):
        out, node, ex, sc = obs
        local = torch.as_tensor(features, dtype=D)
        score = heads[name](out.fused, out.g[:, 1], local.unsqueeze(0))[0]
        return dict(features=local.tolist(), score=score.tolist(),
                    action=reduce_action(name, score, True))

    def cooperation(obs):
        _, node, _, sc = obs
        return read('cooperation', obs, [*node[[0, 2, 3, 4, 5, 6]], sc[13], sc[14]])

    def state(obs):
        _, node, ex, sc = obs
        return read('state', obs, [*ex[:4], node[13], node[6], sc[7], sc[13]])

    def interaction(obs, dx, dy):
        _, _, ex, sc = obs
        return read('interaction', obs, [*ex[:4], dx/200, dy/400, 1., sc[5]])

    def points(obs, reverse_access):
        candidates = []
        for i, u in enumerate((-.2, .2)):
            links, hops = (4, 2) if i == int(reverse_access) else (1, 10)
            candidates.append([u, 0., abs(u), 0., (1100.+150.*u)/1500,
                               links/4., hops/24., 1.-abs(u)])
        return read('space', obs, candidates)

    first = step(1100.)
    unchanged = step(1100., prior=first[0].hidden)
    advanced = step(180., prior=first[0].hidden)
    return dict(space=[points(first, False), points(first, True)],
                cooperation=[cooperation(step(1100., peer=peer, recent=recent))
                             for recent in (False, True) for peer in (False, True)],
                state=[state(first), state(step(1100., vit=.37, oxy=.36))],
                interaction=[interaction(unchanged, 6., 380.), interaction(unchanged, 58., 90.)],
                progress=[state(first), state(unchanged), state(advanced)])


def row_product(layer, values):
    return [row[-1]+math.fsum(a*b for a, b in zip(row[:-1], values)) for row in layer]


class ModuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parent, cls.graph, cls.heads = load()

    def test_identity_shapes_and_recovery(self):
        self.assertEqual(pin(self.parent.export()), PARENT)
        self.assertEqual(pin(self.heads.export()), FROZEN)
        self.assertEqual(sum(p.numel() for p in self.heads.parameters()), 6788)
        spec = contract()
        obj = json.loads(self.heads.export())
        for name in ORDER:
            self.assertEqual(obj['heads'][name]['features'], spec['features'][name])
            self.assertEqual(sum(p.numel() for p in self.heads[name].parameters()), 1697)
        for variant in ('parent', 'order', 'bound', 'absent', 'unknown'):
            bad = json.loads(self.heads.export())
            if variant == 'parent':
                bad['parent'] = '0'*64
            elif variant == 'order':
                bad['heads']['state']['features'].reverse()
            elif variant == 'bound':
                bad['heads']['interaction']['score'][0][1] = 33.
            elif variant == 'absent':
                del bad['heads']['space']
            else:
                bad['heads']['state']['other'] = 0
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                Modules.restore(canonical(bad))

    @torch.no_grad()
    def test_parent_choice_and_local_binding(self):
        sequence = list(frames(self.parent, self.graph, 0, 'development'))
        prev = torch.zeros_like(sequence[0].before)
        for t, frame in enumerate(sequence):
            tx, adj, scene, ex = frame.observation
            self.assertTrue(torch.equal(frame.before, prev))
            out = self.parent(tx, adj, scene, ex, prev)
            self.assertTrue(torch.equal(frame.returned, out.hidden))
            prev = frame.returned
            batch = torch.arange(len(tx))
            for i, x in enumerate(tx):
                legal = torch.nonzero(x[:, 6] > 0).flatten().tolist()
                active = torch.nonzero(x[:, 9]).flatten().tolist()
                keep = active[0] if active else None
                actual = self.graph.choose(out.scores[i].tolist(), legal, [j != keep for j in legal], keep)
                self.assertEqual(actual, frame.goal[i].item())
                self.assertEqual(actual != keep, frame.new[i].item())
            for view in frame.heads.values():
                self.assertTrue(torch.equal(view.fused, out.fused))
                self.assertTrue(torch.equal(view.g, out.g[batch, frame.goal]))
                self.assertTrue((view.local.abs() <= 1).all())
            node = tx[batch, frame.goal]
            space, coop, state, ladder = (frame.heads[n] for n in ORDER)
            self.assertTrue(torch.equal(space.eligible, frame.new))
            self.assertTrue(torch.equal(space.local[:, :, 7], 1-space.local[:, :, :2].abs().amax(-1)))
            self.assertTrue(torch.equal(coop.local, torch.cat((node[:, [0, 2, 3, 4, 5, 6]], scene[:, 13:15]), 1)))
            self.assertTrue(torch.equal(state.local, torch.cat((ex[:, :4], node[:, [13, 6]],
                                                               scene[:, [7, 13]]), 1)))
            self.assertTrue(torch.equal(ladder.local[:, :4], ex[:, :4]))
            self.assertTrue(torch.equal(ladder.local[:, 7], scene[:, 5]))
            self.assertFalse((ladder.eligible & frame.new).any())
            self.assertTrue((state.eligible == ((ex[:, 1] == 1) & (ex[:, 3] == 1))).all())
            if t == 0:
                self.assertFalse(ladder.eligible.any())
            else:
                self.assertTrue(torch.equal(sequence[t-1].goal, tx[:, :, 9].argmax(1)))
        for n in ('cooperation', 'interaction'):
            self.assertTrue((torch.stack([f.heads[n].eligible for f in sequence]).sum(0) <= 1).all())

    @torch.no_grad()
    def test_independent_scalar_inference(self):
        params = json.loads(self.heads.export())['heads']
        seen = set()
        for fr in frames(self.parent, self.graph, 1, 'development'):
            for name, item in fr.heads.items():
                desc = params[name]
                for i in item.eligible.nonzero().flatten()[:4].tolist():
                    seen.add(name)
                    local = item.local[i].reshape(-1, 8)
                    scores = self.heads[name](item.fused[i:i+1], item.g[i:i+1], local.unsqueeze(0))
                    for point, score in zip(local, scores.flatten()):
                        inputs = item.fused[i].tolist()+item.g[i].tolist()+point.tolist()
                        a = list(map(math.tanh, row_product(desc['hidden'], inputs)))
                        manual, = row_product(desc['score'], a)
                        self.assertLess(abs(manual-float(score)), 2e-12)
        self.assertEqual(seen, set(ORDER))

    def test_thresholds_and_domains(self):
        self.assertIsNone(reduce_action('space', torch.ones(65), True))
        self.assertIsNone(reduce_action('space', torch.zeros(0), True))
        self.assertIsNone(reduce_action('space', torch.ones(1), True))
        self.assertEqual(reduce_action('space', torch.tensor([-3., 2., 2.]), True), 1)
        for name in ORDER[1:]:
            self.assertIs(reduce_action(name, torch.tensor(0.), True), False)
            self.assertIs(reduce_action(name, torch.tensor(1e-9), True), True)
            self.assertIsNone(reduce_action(name, torch.tensor(1.), False))
            with self.assertRaisesRegex(ValueError, 'nonfinite'):
                reduce_action(name, torch.tensor(float('nan')), True)

    def test_disjoint_parameters_and_readonly_graph(self):
        snapshot = self.heads.export()
        sample = next(frames(self.parent, self.graph, 4, 'development'))
        for name, view in sample.heads.items():
            # In-memory derivatives only. No parameter update, no G1 gradient allowed.
            f, g = view.fused.clone().requires_grad_(), view.g.clone().requires_grad_()
            v = self.heads[name](f, g, view.local)
            derivs = torch.autograd.grad(v.sum(), [f, g, *self.heads.parameters()], allow_unused=True)
            self.assertEqual(derivs[:2], (None, None))
            active = {key.split('.')[0] for key, grad in zip(self.heads.state_dict(), derivs[2:])
                      if grad is not None}
            self.assertEqual(active, {name})
        self.assertEqual(snapshot, self.heads.export())
        self.assertEqual(pin(self.parent.export()), PARENT)
        self.assertTrue(all(not p.requires_grad and p.grad is None for p in self.parent.parameters()))

    def test_decisions_and_feedback(self):
        result = controlled(self.parent, self.graph, self.heads)
        expected = dict(space=[0, 1], cooperation=[True, True, True, False],
                        state=[True, False], interaction=[True, False], progress=[True, True, False])
        for name, actions in expected.items():
            self.assertEqual([d['action'] for d in result[name]], actions)
        self.assertEqual(result['progress'][0]['features'], result['progress'][1]['features'])
        self.assertNotEqual(result['progress'][1]['features'], result['progress'][2]['features'])

    def test_ablations_change_discrete_choices(self):
        stats = compare(self.parent, self.graph, self.heads, 'development')
        for name, result in stats.items():
            self.assertGreater(result['nonFirstOrPositive'], 0)
            self.assertLess(result['nonFirstOrPositive'], result['opportunities'])
            for key in ['withoutF', 'withoutG', 'withoutLocal']:
                with self.subTest(name=name, variant=key):
                    self.assertGreater(result['variants'][key]['changed'], 0)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', choices=('development', 'check'))
    args = parser.parse_args()
    if args.report:
        objects = load()
        output = dict(schema='module-choices/1', parent=PARENT, model=FROZEN,
                      split=args.report, synthetic=True, controlled=controlled(*objects),
                      ablations=compare(*objects, args.report))
        print(canonical(output).decode(), end='')
    else:
        unittest.main(argv=[__file__], verbosity=2)
