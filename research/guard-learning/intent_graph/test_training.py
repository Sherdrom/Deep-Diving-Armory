"""Offline ABI, synthetic decision traces and checkpoint checks. Never runs a game."""
import argparse
import json
from pathlib import Path
import unittest

import torch
from initialize import batch, deterministic, returns, ORDERS, COUNT
from network import H, Policy, choose, extra_inputs, pin, SIZES

ROOT = Path(__file__).resolve().parent
FROZEN = '2bec95e1b172dfed03bc45cfe7858a90d8e2e991ee47c984982516fa40942688'
D = torch.float64


def load():
    deterministic()
    raw = (ROOT/'model.json').read_bytes()
    if pin(raw) != FROZEN:
        raise ValueError("unexpected G1 export")
    return Policy.restore(raw).eval()


def observation(k, goal, *, swap=False, block=False, clue=False, confirm=False,
                move=False, final=False):
    """Two equal first-hop frontiers. Only the two far edges are interchanged."""
    links = [(0, 1), (0, 2), (1, 3), (2, 4), (3, 6 if swap else 5), (4, 5 if swap else 6)]
    adj = torch.zeros((1, 7, 7), dtype=D)
    for i, j in links:
        adj[0, i, j] = adj[0, j, i] = 1.
    degree = adj.sum(-1)
    adj /= degree.unsqueeze(-1)
    x = torch.zeros((1, 7, 14), dtype=D)
    now = k*.2
    x[:, :, [0, 2, 4]] = 1.
    x[0, [0, 3, 4, 6], 0] = (torch.tensor([0., 10., 10., .5], dtype=D)+now)/24.
    x[0, [0, 3, 4, 6], 1] = 1.
    x[0, [5, 6], 4] = (.35+now)/5.
    x[0, [5, 6], 5] = 1.
    x[0, :, 6] = torch.tensor([0., 1., 1., .5, .5, 1/3, 1/3], dtype=D)
    x[:, :, 7] = degree/5.
    x[0, 0, 8] = 1.
    x[0, :, 11:13] = torch.tensor([.24, .52], dtype=D)
    gaps = torch.tensor([50., 400., 400., 800., 800., 1200., 1200.], dtype=D)
    if move:
        gaps[1::2] -= k*20
        gaps[2::2] += k*20
        gaps[0] += k*20
    x[0, :, 13] = gaps/1500
    scene = torch.zeros((1, 16), dtype=D)
    if goal is not None:
        x[0, goal, 9] = 1.
        scene[0, :10] = torch.tensor([1, 1-now/6, now/6, x[0, goal, 13], 1,
                                      20/375 if move else 0., 1, block, final, .2], dtype=D)
        scene[0, 15] = 1.
    if clue:
        x[0, 2, 10] = 1.
        scene[0, 10:15] = torch.tensor([1., 0., .4 if confirm else .05, confirm, 0], dtype=D)
    legal = x[:, :, 6] > 0
    extra = extra_inputs(x, legal, torch.tensor([.95], dtype=D), torch.ones(1, dtype=D))
    return x, adj, scene, extra


def decide(net, inputs, old):
    out = net(*inputs, old)
    x, _, scene, _ = inputs
    legal = [i for i, v in enumerate(x[0, :, 6]) if v >= 1/6]
    goal = torch.nonzero(x[0, :, 9]).flatten().tolist()
    mask = [not scene[0, 8] and i not in goal for i in legal]
    index = choose(out.scores[0].tolist(), legal, mask, goal[0] if goal else None)
    return out, index


@torch.no_grad()
def trace(net, style):
    """Commit one proposed goal and one hidden state per return. Stop at first switch."""
    h = torch.zeros(1, H, dtype=D)
    goal = None
    rows = []
    for k in range(7):
        cue = (k == 1 and style == 'sound') or (k >= 1 and style == 'confirmed')
        inputs = observation(k, goal, block=style == 'blocked' and k > 0,
                             move=style in ('progress', 'sound', 'confirmed'),
                             clue=cue, confirm=style == 'confirmed' and k >= 2)
        out, next_goal = decide(net, inputs, h)
        # A local paired calculation only, without following any unexecuted suffix.
        _, erased = decide(net, inputs, torch.zeros_like(h))
        rows.append(dict(tick=k, current=goal, selected=next_goal, memoryErased=erased,
                         topTwo=out.scores[0, 1:3].tolist()))
        if goal is not None and next_goal != goal:
            break
        h, goal = out.hidden, next_goal
    return rows


@torch.no_grad()
def topology(net):
    result = []
    for swap in (False, True):
        inputs = observation(0, None, swap=swap)
        out, choice = decide(net, inputs, torch.zeros((1, H), dtype=D))
        result.append(dict(swap=swap, selected=choice, scores=out.scores[0, 1:].tolist()))
    return result


@torch.no_grad()
def report(net, split, batches=8):
    """Prechosen graph orders, fixed expert prefixes. No rollout using a substituted choice."""
    traces, matches, switches, proposed, both = 0, 0, 0, 0, 0
    changed, reachable = 0, 0
    squared, baseline = 0., 0.
    for index in range(batches):
        h = torch.zeros(COUNT, H, dtype=D)
        intact = torch.ones(COUNT, dtype=torch.bool)
        steps = list(batch(index, split=split))
        for k, (obs, target) in enumerate(zip(steps, returns(steps))):
            out = net(*obs[:4], h)
            h = out.hidden
            goal = obs.x[:, :, 9].bool()
            ongoing = goal.any(1)
            current = goal.long().argmax(1)
            optimal = winners(obs.utility, obs.allowed, goal)
            prediction = winners(out.scores, obs.allowed, goal)
            erased = winners(net(*obs[:4], torch.zeros_like(h)).scores, obs.allowed, goal)
            changed += int((prediction != erased).sum())
            reachable += int(((prediction != erased) & intact).sum())
            recorded = optimal.clone()
            if k:
                recorded[:COUNT//2] = current[:COUNT//2]
            intact &= prediction == recorded
            keep, correct_keep = prediction == current, optimal == current
            traces += len(prediction)
            matches += int((prediction == optimal).sum())
            switches += int((ongoing & ~correct_keep).sum())
            proposed += int((ongoing & ~keep).sum())
            both += int((ongoing & ~correct_keep & ~keep).sum())
            squared += (out.value-target).square().sum().item()
            baseline += target.square().sum().item()
    return dict(split=split, examples=COUNT*batches, decisions=traces, top1Matches=matches,
                requestedSwitches=switches, proposedSwitches=proposed, switchIntersection=both,
                historyFlips=changed, flipsWithCommonPrefix=reachable,
                mse=squared/traces, zeroBaselineMSE=baseline/traces)


def winners(scores, legal, incumbent):
    """Same keep-first rule as choose(), vectorized on the original node order."""
    valid = scores.masked_fill(~legal, -torch.inf)
    keep = (incumbent & (valid == valid.amax(1, keepdim=True))).any(1)
    return torch.where(keep, incumbent.long().argmax(1), valid.argmax(1))


@torch.no_grad()
def paired(net, split='development'):
    """Compare histories on identical current tensors, only after matching actual actions."""
    results, examples = {}, []
    m = COUNT//4
    row = torch.arange(m)
    for index in range(8):
        steps = list(batch(index, split=split))
        first = steps[0]
        legal = first.allowed[:m]
        zero = torch.zeros(m, H, dtype=D)
        initial = net(*(v[:m] for v in first[:4]), zero)
        goal = winners(initial.scores, legal, first.x[:m, :, 9].bool())
        alternative = legal & (torch.arange(legal.size(1)) != goal[:, None])
        if not alternative.any(1).all():
            raise ValueError('no alternative')
        signal = alternative.long().argmax(1)  # first different legal room, not best score

        def current(tick):
            x, adj, scene, extra = (v[:m].clone() for v in steps[tick][:4])
            x[:, :, 9] = 0
            x[row, goal, 9] = 1
            scene[:, 3] = x[row, goal, 13]
            return x, adj, scene, extra

        # These examples stay in the same place. The only differing input is
        # path availability in two earlier observations of the same mission.
        common = torch.ones(m, dtype=torch.bool)
        histories = []
        for blocked in (False, True):
            h = initial.hidden
            for tick in (1, 2):
                x, adj, sc, ex = current(tick)
                sc[:, 7] = float(blocked)
                p = net(x, adj, sc, ex, h)
                common &= winners(p.scores, legal, x[:, :, 9].bool()) == goal
                h = p.hidden
            histories.append(h)

        for path in ('blocked', 'unknown', 'open'):
            for clue in ('none', 'brief', 'confirmed', 'covered'):
                key = path+'-'+clue
                x, adj, sc, ex = current(3)
                sc[:, 6] = float(path != 'unknown')
                sc[:, 7] = float(path == 'blocked')
                x[row, signal, 10] = sc[:, 10] = float(clue != 'none')
                sc[:, 12] = dict(none=0., brief=.05, confirmed=.4, covered=.4)[clue]
                sc[:, 13] = float(clue in ('confirmed', 'covered'))
                sc[:, 14] = float(clue == 'covered')
                outputs = [net(x, adj, sc, ex, h) for h in (*histories, zero)]
                clear, stuck, erased = [winners(p.scores, legal, x[:, :, 9].bool()) for p in outputs]
                changed = common & (clear != stuck)
                counts = results.setdefault(key, dict(common=0, changed=0, toAlternative=0,
                                                       toKeep=0, blockedVsReset=0))
                for name, mask in zip(counts, [common, changed, changed & (clear == goal),
                                               changed & (stuck == goal), common & (erased != stuck)]):
                    counts[name] += int(mask.sum())
                for i in changed.nonzero().flatten().tolist():
                    examples.append(dict(case=key, batch=index, row=i, dt=float(sc[i, 9]),
                                         goal=int(goal[i]), signal=int(signal[i]), clear=int(clear[i]),
                                         stuck=int(stuck[i]), erased=int(erased[i]),
                                         scores=[p.scores[i, [goal[i], signal[i]]].tolist()
                                                 for p in outputs]))
    return dict(counts=results, differences=examples)


class TrainingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.net = load()

    def test_abi(self):
        spec = json.loads((ROOT/'architecture.json').read_bytes())
        raw = self.net.export()
        d = json.loads(raw)
        self.assertEqual(set(d), {'schema', 'origin', 'nodes', 'scene', 'extra', 'layers'})
        self.assertEqual(d['schema'], spec['modelSchema'])
        for key in ['nodes', 'scene', 'extra', 'origin']:
            self.assertEqual(d[key], spec[key])
        self.assertEqual({k: tuple(v[:2]) for k, v in spec['layers'].items()}, SIZES)
        self.assertEqual(sum(p.numel() for p in self.net.parameters()), 62482)
        self.assertEqual(pin(raw), FROZEN)
        with self.assertRaisesRegex(ValueError, 'ABI'):
            Policy.restore(raw.replace(b'patrol-graph/2', b'patrol-graph/1'))
        d['layers']['encoder1'][0][0] = 100.
        with self.assertRaisesRegex(ValueError, 'encoder1'):
            Policy.restore(json.dumps(d).encode())

    def test_current_masks(self):
        self.assertIsNone(choose([3.], [], []))
        self.assertEqual(choose([9., 2.], [0, 1], [False, True]), 1)
        self.assertEqual(choose([1., 1.], [1, 0], [True, True]), 1)
        self.assertEqual(choose([1., 1.], [1], [True], keep=0), 0)
        self.assertEqual(choose([1., 9.], [1], [False], keep=0), 0)
        with self.assertRaisesRegex(ValueError, 'no valid'):
            choose([3.], [0], [False])
        with self.assertRaisesRegex(ValueError, 'domain'):
            choose([0.], [0, 0], [True, True])

    def test_six_hops_and_local_flags(self):
        self.assertEqual(len(set.union(*(set(v) for v in ORDERS.values()))),
                         sum(map(len, ORDERS.values())))
        far = 0
        for index in range(32):
            obs = next(batch(index))
            # Independent bounded BFS on the actual adjacency, ignoring edge weights.
            here = obs.x[:, :, 8].bool()
            seen = layer = here
            inv = torch.zeros_like(obs.x[:, :, 6])
            for hop in range(1, 7):
                layer = ((obs.adj @ layer.double().unsqueeze(-1)).squeeze(-1) > 0) & ~seen
                inv[layer] = 1./hop
                seen = seen | layer
            far += int((~seen).sum())
            self.assertTrue(torch.equal(inv, obs.x[:, :, 6]))
            self.assertTrue(torch.equal(obs.allowed, inv > 0))
            self.assertFalse((obs.x[:, :, 10].bool() & ~obs.allowed).any())
        self.assertGreater(far, 0)
        x, _, _, _ = observation(0, None)
        x[:, 5:, 6] = 0
        legal = x[:, :, 6] > 0
        vitality, oxygen = torch.tensor([float('nan')]), torch.tensor([1.2])
        self.assertEqual(extra_inputs(x, legal, vitality, oxygen).tolist(),
                         [[0., 0., 1., 1., 4/64, 0.]])
        x[0, 0, 4:6] = torch.tensor([.1, 1.])
        self.assertEqual(extra_inputs(x, legal, vitality, oxygen)[0, 5].item(), 1.)

    @torch.no_grad()
    def test_two_hops_only(self):
        left, right = observation(0, None), observation(0, None, swap=True)
        before = torch.zeros(1, H, dtype=D)
        for i in (0, 2, 3):
            self.assertTrue(torch.equal(left[i], right[i]))
        # Both actors have the same own and one-hop features. Only a second message
        # can distinguish the two far continuations, even before exchanging edges.
        self.assertTrue(torch.equal(left[0][0, 1], left[0][0, 2]))
        self.assertTrue(torch.equal(left[1][0, :3], right[1][0, :3]))
        for x, adj, _, _ in (left, right):
            self.assertTrue(torch.equal((adj@x)[0, 1], (adj@x)[0, 2]))
        a, b = self.net(*left, before), self.net(*right, before)
        self.assertTrue(torch.equal(a.hidden, b.hidden))
        self.assertEqual(list(a.fused.shape), [1, 64])
        self.assertEqual(list(a.g.shape), [1, 7, 32])
        self.assertEqual([z['selected'] for z in topology(self.net)], [1, 2])

    def test_personal_history(self):
        diagnostics = paired(self.net)
        cases = diagnostics['counts']
        for path, n in [('open', 4), ('unknown', 3)]:
            group = cases[path+'-confirmed']
            self.assertEqual((group['common'], group['changed'], group['toAlternative']),
                             (128, n, n))
        self.assertTrue(any(r['clear'] == r['erased'] == r['goal'] and r['stuck'] == r['signal']
                            for r in diagnostics['differences']))
        self.assertEqual(cases['blocked-none']['changed'], 0)

    def test_mission_prefixes(self):
        for style in ('progress', 'sound', 'blocked'):
            self.assertEqual([r['selected'] for r in trace(self.net, style)], [1]*7)
        self.assertEqual([r['selected'] for r in trace(self.net, 'confirmed')], [1, 1, 2])

    @torch.no_grad()
    def test_empty_readout_and_critic_isolation(self):
        x, adj, scene, extra = (torch.zeros(s, dtype=D) for s in
                               [(1, 1, 14), (1, 1, 1), (1, 16), (1, 6)])
        x[0, 0, 8] = 1.
        out, choice = decide(self.net, (x, adj, scene, extra), torch.zeros(1, H, dtype=D))
        self.assertIsNone(choice)
        self.assertTrue(all(y.isfinite().all() for y in out))
        args = (*observation(2, 1, clue=True), out.hidden)
        old = self.net(*args)
        with self.net.value.register_forward_hook(lambda layer, inputs, output: output+1.):
            new = self.net(*args)
        self.assertTrue(torch.equal(old.scores, new.scores))
        self.assertTrue(torch.equal(old.hidden, new.hidden))
        self.assertNotEqual(old.value.item(), new.value.item())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', choices=['development', 'check'])
    args = parser.parse_args()
    if args.report:
        model = load()
        diagnostics = dict(model=FROZEN, metrics=report(model, args.report),
                           matched=paired(model, args.report), topology=topology(model),
                           traces={k: trace(model, k) for k in ('progress', 'sound', 'confirmed', 'blocked')})
        print(json.dumps(diagnostics, sort_keys=True, allow_nan=False))
    else:
        unittest.main(argv=[__file__], verbosity=2)
