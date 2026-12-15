"""G1 → G2 跨拍条件推理。运行 python -I -B test_memory_path.py 打印两组回归。

两遍使用同一合成流，只在第二拍路径已知时翻转 blocked。该拍目标不同时
剔除。严格子集另要求第二拍各头机会和有机会时的离散选择都相同。第三拍
核同全部观察、图与合法域，再比 Actor；仍同目标才计各头共同机会。
输出 differences 的 batch、row、节点下标和选点下标从 0 开始。scores 按
原始、翻转后排列，Actor 每侧仅列 [原目标分, 另一目标分]。严格子集也
只核提案，不要求第二拍分数相同。未使用合成偏好标签作筛选。
这是固定合成观察的条件比较，未模拟动作后果、实际收件或引擎收益。
"""
import json
from pathlib import Path
import sys
import unittest
from collections import Counter

import torch

if __package__:
    from .test_modules import FROZEN, ORDER, PARENT, frames, load, pick
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_modules import FROZEN, ORDER, PARENT, frames, load, pick


def require(ok, what):
    if not ok:
        raise AssertionError(what)


def replay(parent, graph, heads, batch, split, flip):
    outputs = []

    def observe(x, adj, scene, extra, h):
        # frames 为每拍新建 scene，并通过 from_numpy 与该拍机会生成器共享。
        # 只写第二遍的临时观察，让原始梯子门控也重算，不能照搬原掩码。
        if flip and len(outputs) == 1:
            known = scene[:, 6] == 1
            scene[known, 7] = 1 - scene[known, 7]
        out = parent(x, adj, scene, extra, h)
        outputs.append(out)
        return out

    ticks = list(frames(observe, graph, batch, split=split))
    require(len(ticks) == len(outputs) == 3, 'one forward per tick')
    actions = []
    for t, (frame, out) in enumerate(zip(ticks, outputs)):
        x, _, scene, _ = frame.observation
        prior = ticks[t-1].returned if t else torch.zeros_like(frame.before)
        require(torch.equal(frame.before, prior) and torch.equal(frame.returned, out.hidden),
                'GRU commit')
        for i, nodes in enumerate(x):
            legal = (nodes[:, 6] > 0).nonzero().flatten().tolist()
            keep = int(ticks[t-1].goal[i]) if t else None
            require((nodes[:, 9] == 1).nonzero().flatten().tolist() == ([] if not t else [keep]),
                    'incumbent binding')
            chosen = graph.choose(out.scores[i].tolist(), legal, [j != keep for j in legal], keep)
            require(chosen == int(frame.goal[i]) and (chosen != keep) == bool(frame.new[i]),
                    'keep-first reduction')
        selected = out.g[torch.arange(len(x)), frame.goal]
        require(torch.equal(scene[:, 7], frame.heads['state'].local[:, 6]), 'blocked binding')
        require(not (frame.heads['interaction'].eligible & scene[:, 7].bool()).any(),
                'blocked ladder')
        decisions = {}
        for name in ORDER:
            v = frame.heads[name]
            require(torch.equal(v.fused, out.fused) and torch.equal(v.g, selected), 'head context')
            scores = heads[name](v.fused, v.g, v.local)
            decisions[name] = (v.eligible, pick(name, scores), scores)
        actions.append(decisions)
    return ticks, outputs, actions


def count(mask):
    return int(mask.sum())


def check_actor(parent, x, g, other, pairs):
    # 只换融合向量，保留这一侧的节点张量和 GNN 结果，应复现另一侧整表打分。
    flags = torch.stack((x[:, :, 9], x[:, :, 10] * (1-x[:, :, 9])), -1)
    terms = torch.cat((other.fused[:, None].expand(-1, x.size(1), -1), g, x, flags), -1)
    scores = parent.score(torch.tanh(parent.actor(terms))).squeeze(-1)
    require(torch.equal(scores[pairs], other.scores[pairs]), 'actor fusion path')


def summarize(counter, mask, same_goal, left, right):
    counter['pairs'] += count(mask)
    counter['actorChanged'] += count(mask & ~same_goal)
    counter['currentSameGoal'] += count(mask & same_goal)
    for name in ORDER:
        eligible, choice, _ = left[name]
        use = mask & same_goal & eligible
        counter[name+'WithSameGoal'] += count(use)
        counter[name+'Changed'] += count(use & (choice != right[name][1]))


@torch.no_grad()
def examine(parent, graph, heads, split):
    paired, strict, cases = Counter(), Counter(), []
    for batch in range(8):
        a, p, left = replay(parent, graph, heads, batch, split, False)
        b, q, right = replay(parent, graph, heads, batch, split, True)
        scene = a[1].observation[2]
        known = scene[:, 6] == 1
        expected = scene.clone()
        expected[known, 7] = 1 - expected[known, 7]
        for t in (0, 1):
            for i, value in enumerate(a[t].observation):
                target = expected if (t, i) == (1, 2) else value
                require(torch.equal(target, b[t].observation[i]), 'intervention scope')
        require(torch.equal(a[0].goal, b[0].goal) and torch.equal(a[1].before, b[1].before),
                'different prior state')
        pairs = known & (a[1].goal == b[1].goal)
        paired['previousKnown'] += count(known)
        paired['previousDecisionChanged'] += count(known & ~pairs)
        prior_gate = torch.zeros_like(pairs)
        prior_action = torch.zeros_like(pairs)
        for name in ORDER:
            use, old, _ = left[1][name]
            alt, new, _ = right[1][name]
            prior_gate |= use != alt
            prior_action |= use & alt & (old != new)
        fixed = pairs & ~prior_gate & ~prior_action
        strict['excludedGate'] += count(pairs & prior_gate)
        strict['excludedChoiceAfterGateMatch'] += count(pairs & ~prior_gate & prior_action)

        # The full node tensor includes incumbent, current node and ordered legal
        # domain. G1 has no other graph-side input; g must be identical bit for bit.
        for x, y in zip(a[2].observation, b[2].observation):
            require(torch.equal(x[pairs], y[pairs]), 'different current observation')
        require(torch.equal(p[2].g[pairs], q[2].g[pairs]), 'history leaked into node branch')
        check_actor(parent, a[2].observation[0], p[2].g, q[2], pairs)
        check_actor(parent, b[2].observation[0], q[2].g, p[2], pairs)
        same = a[2].goal == b[2].goal
        common = pairs & same
        changed = pairs & ~same
        for name in ORDER:
            u, v = a[2].heads[name], b[2].heads[name]
            require(torch.equal(u.eligible[common], v.eligible[common]) and
                    torch.equal(u.local[common], v.local[common]), 'different current '+name)
            changed |= common & u.eligible & (left[2][name][1] != right[2][name][1])
        for u, v in ((a[2].before, b[2].before), (p[2].hidden, q[2].hidden),
                     (p[2].fused, q[2].fused)):
            require(not (changed & (u == v).all(1)).any(), 'missing memory path')
        summarize(paired, pairs, same, left[2], right[2])
        summarize(strict, fixed, same, left[2], right[2])

        for i in changed.nonzero().flatten().tolist():
            for name in (ORDER if same[i] else ('actor',)):
                if name == 'actor':
                    old, new = int(a[2].goal[i]), int(b[2].goal[i])
                    scores = [z[2].scores[i, [old, new]].tolist() for z in (p, q)]
                else:
                    if not left[2][name][0][i]:
                        continue
                    old, new = (int(d[2][name][1][i]) for d in (left, right))
                    if old == new:
                        continue
                    scores = [d[2][name][2][i].tolist() for d in (left, right)]
                cases.append(dict(batch=batch, row=i, module=name, strict=bool(fixed[i]),
                                  previousBlocked=int(scene[i, 7]), previousGoal=int(a[1].goal[i]),
                                  goal=int(a[2].goal[i]), old=old, new=new, scores=scores))
    require(paired['pairs'] == strict['pairs'] + strict['excludedGate'] +
            strict['excludedChoiceAfterGateMatch'], 'strict partition')
    return dict(paired=dict(paired), strict=dict(strict), differences=cases)


def report():
    models = load()
    return {s: examine(*models, s) for s in ('development', 'check')}


def verify(result):
    # Each row ends with four (eligible, changed) pairs in the frozen G2 order.
    anchors = {
        'development': {
            'paired': (447, 1, 446, 1, 27, 0, 137, 3, 387, 4, 128, 3),
            'strict': (174, 91, 181, 1, 13, 0, 50, 0, 122, 2, 80, 3)},
        'check': {
            'paired': (448, 2, 446, 3, 39, 0, 161, 3, 394, 4, 121, 0),
            'strict': (197, 89, 160, 2, 18, 0, 54, 1, 111, 0, 69, 0)},
    }
    for split, groups in anchors.items():
        for group, expected in groups.items():
            counts = result[split][group]
            keys = (['previousKnown', 'previousDecisionChanged'] if group == 'paired' else
                    ['excludedGate', 'excludedChoiceAfterGateMatch'])
            keys.extend(['pairs', 'actorChanged'])
            keys.extend(name+suffix for name in ORDER for suffix in ('WithSameGoal', 'Changed'))
            for key, reference in zip(keys, expected, strict=True):
                require(counts[key] == reference, f'{split}.{group}.{key}: {counts[key]} != {reference}')
            require(counts['pairs'] == counts['currentSameGoal']+counts['actorChanged'],
                    'actor partition')


class MemoryPathTest(unittest.TestCase):
    def test_paired_history(self):
        verify(report())


if __name__ == '__main__':
    result = report()
    verify(result)
    print(json.dumps(dict(parent=PARENT, model=FROZEN, **result), sort_keys=True, allow_nan=False))
