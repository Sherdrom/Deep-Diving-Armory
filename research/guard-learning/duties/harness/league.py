"""Append-only two-sided league. A numbered directory is one atomic commit."""
from copy import deepcopy
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from harness import alternating as a
from harness.duel_generation import digest, encode
from harness.seeker_generation import read

RUN, SEEK = a.SIDES


def write(folder, name, data):
    with (folder/name).open('xb') as f:
        f.write(encode(data))


def policy(state, side, key):
    model = state['models'][side][key]
    if digest(encode(model)) != key or model['rules'] != a.duel.RULES or model.get('side', side) != side:
        raise ValueError('Invalid model identity')
    if model.get('weights') is not None:
        return (a.rg if side == RUN else a.gen).policy(model['weights'])
    pool = a.duel.RUNNERS if side == RUN else a.duel.SEEKERS
    actor, = (p for p in pool if p.version == model['version'])
    return actor


def roster(state):
    step = state['step'] + 1
    side, foe = (RUN, SEEK) if step % 2 else (SEEK, RUN)
    incumbent, active = (state['pointers'][s] for s in (side, foe))
    fixed = state['fixed'][foe]
    parent = state['models'][foe][active].get('parent')
    options = [('former', state['former'][foe]), ('parent', parent)]
    options.extend(('rejected', k) for k in state['rejected'][foe])
    for origin, key in options:
        if key and key not in (fixed, active):
            return dict(step=step, side=side, foe=foe, incumbent=incumbent, active=active,
                        fixed=fixed, history=key, history_role=origin)
    raise ValueError('No distinct historical opponent')


def check(state):
    for side in a.SIDES:
        catalog = state['models'][side]
        for key, model in catalog.items():
            policy(state, side, key)
            if model.get('parent') and model['parent'] not in catalog:
                raise ValueError('Unknown parent')
        current = state['pointers'][side]
        rejected = state['rejected'][side]
        fixed = state['fixed'][side]
        former = state['former'][side]
        if (current not in catalog or current == fixed or current in rejected or fixed not in catalog
                or not set(rejected) <= catalog.keys() or (former and (former not in catalog
                or former in rejected or former in (current, fixed)))):
            raise ValueError('Invalid league pointers')
    roster(state)


def transition(state, decision, candidate):
    """Apply a training verdict or a verified monitor's rollback without consuming a training turn."""
    out = deepcopy(state)
    side, action = decision['side'], decision['action']
    old = state['pointers'][side]
    if decision['incumbent'] != old:
        raise ValueError('Stale incumbent')
    if action == 'rollback':
        target = state['models'][side][old].get('parent')
        if (not target or target != state['former'][side] or target != decision['target']
                or candidate is not None):
            raise ValueError('Rollback target was not the previous incumbent')
    else:
        info = roster(state)
        if side != info['side'] or decision['step'] != info['step']:
            raise ValueError('Duplicate or out-of-order step')
        out['step'] += 1
        target = old
        if candidate is None:
            if action != 'retain' or decision['report'] is not None or decision['candidate'] is not None:
                raise ValueError('Missing challenger')
        else:
            key = digest(encode(candidate))
            report = decision['report']
            if (candidate['parent'] != old or candidate['side'] != side or key in out['models'][side]
                    or key != decision['candidate'] or report['gates'] != gates(report)
                    or action != ('promote' if all(report['gates'].values()) else 'retain')):
                raise ValueError('Candidate, provenance or decision mismatch')
            out['models'][side][key] = candidate
            if action == 'promote':
                target = key
            else:
                out['rejected'][side].insert(0, key)
    if target != old:
        out['former'][side], out['pointers'][side] = old, target
    check(out)
    return out


def files(folder):
    return {p.name: digest(p.read_bytes()) for p in folder.iterdir() if p.name != 'seal.json'}


def restore(root, pending=None):
    prev = state = retired = None
    folders = sorted(root.iterdir()) + ([pending] if pending else [])
    for i, folder in enumerate(folders):
        seal = dict(index=i, previous=prev, files=files(folder))
        if ((folder != pending and folder.name != f'{i:08}')
                or (folder/'seal.json').read_bytes() != encode(seal)):
            raise ValueError('Damaged or missing commit')
        current = read(folder/'current.json')
        ledger = read(folder/'retired.json')
        if i:
            decision = read(folder/'decision.json')
            child = read(folder/'candidate.json')
            if transition(state, decision, child) != current:
                raise ValueError('Broken pointer chain')
            if decision['action'] != 'rollback':
                info = read(folder/'input.json')
                if info != dict(**roster(state), previous=prev, job=info['job']):
                    raise ValueError('Stale roster')
                if child:
                    if any(child[k] != seal['files'][name] for k, name in
                           [('training','training.jsonl'), ('search','search.json'), ('input','input.json')]):
                        raise ValueError('Broken training provenance')
                    retired = extend(retired, read(folder/'graphs.json'))
            if retired != ledger:
                raise ValueError('Invalid retirement chain')
        else:
            check(current)
            if len(set(ledger.values())) != len(ledger):
                raise ValueError('Duplicate origin topology')
        state, retired, prev = current, ledger, digest(encode(seal))
    if state is None:
        raise ValueError('Empty league')
    return state, retired, prev


def publish(root, folder, previous, expected=None):
    index = len(list(root.iterdir()))
    if (restore(root)[2] if index else None) != previous:
        raise ValueError('Head moved')
    seal = dict(index=index, previous=previous, files=files(folder))
    key = digest(encode(seal))
    if expected is not None and key != expected:
        raise ValueError('Resumed commit differs from reference')
    write(folder, 'seal.json', seal)
    if restore(root, folder)[2] != key:
        raise ValueError('Failed staged verification')
    folder.rename(root/f'{index:08}')
    return key


def extend(retired, graphs):
    out = retired.copy()
    if len(graphs) != 32:
        raise ValueError('Incomplete holdout')
    for j, g in enumerate(graphs):
        sig = a.prev.invariant(g)
        if (g['family'] != a.sg.FAMILIES[j//16] or sig != g['signature']
                or g['name'] in out or sig in out.values()):
            raise ValueError('Repeated or invalid topology')
        out[g['name']] = sig
    return out


def play(side, board, start, learner, opponent, seed):
    return a.simulate(1 if side == RUN else 2, board, start, learner, opponent, seed)


def compare(pairs, side):
    data = a.compare([(x[0], y[0]) for x, y in pairs])
    data['changed'] = sum(a.rg.diverged(x[1], y[1], int(side == RUN)) for x, y in pairs)
    data['outcomes'] = sum(x[0] != y[0] for x, y in pairs)
    return data


def train(folder, state, info, dev):
    i, side, foe = info['step'], info['side'], info['foe']
    model = state['models'][side][info['incumbent']]
    impl = a.rg if side == RUN else a.gen
    center = model.get('weights') or (a.rg.CENTER if side == RUN else a.gen.START)
    actors = [policy(state, foe, info[k]) for k in ('active', 'fixed')]
    cases = []
    for m in a.duel.MAPS:
        b = a.duel.Board.load(m)
        if list(map(tuple, dev[m])) != a.duel.openings(b, '41001/'+m, 16):
            raise ValueError('Unexpected training starts')
        cases.extend((b, start, p, f'48004/{i}/{m}/{j}') for j, start in enumerate(dev[m]) for p in actors)
    rng, trials = Random(48003+100*i), []
    with (folder/'training.jsonl').open('xb') as log:
        for k in range(9):
            width = impl.WIDTH if k <= 4 else [max(1, w//2) for w in impl.WIDTH]
            w = [x+rng.randint(-r, r) for x, r in zip(center, width)] if k else None
            actor = impl.policy(w) if k else policy(state, side, info['incumbent'])
            games = [play(side, b, start, actor, p, seed) for b, start, p, seed in cases]
            if not k:
                baseline = games
            stats = compare(list(zip(baseline, games)), side)
            trials.append(dict(weights=w, net=stats['after']['net'], **stats))
            log.write(encode(dict(trial=k, games=games)))
            if k == 4:
                best = a.rg.nominate(trials)
                if best is not None:
                    center = trials[best]['weights']
    best = a.rg.nominate(trials)
    write(folder, 'search.json', dict(trials=trials, selected=best))
    if best is None:
        return None
    hashes = files(folder)
    return dict(side=side, parent=info['incumbent'], trial=best, weights=trials[best]['weights'],
                rules=a.duel.RULES, source=digest(Path(__file__).read_bytes()), input=hashes['input.json'],
                search=hashes['search.json'], training=hashes['training.jsonl'])


def evaluate(folder, state, info, graphs, key):
    side, foe, i = info['side'], info['foe'], info['step']
    candidate = read(folder/'candidate.json')
    search = read(folder/'search.json')
    k = a.rg.nominate(search['trials'])
    if k != search['selected'] or k != candidate['trial'] or candidate['weights'] != search['trials'][k]['weights']:
        raise ValueError('Changed nomination')
    state = deepcopy(state)
    state['models'][side][key] = candidate
    actors = [policy(state, side, v) for v in (info['incumbent'], key)]
    opponents = {k: policy(state, foe, info[k]) for k in a.ROLES}
    with (folder/'evaluation.jsonl').open('xb') as log:
        for j, g in enumerate(graphs):
            b = a.sg.board(g['n'], g['edges'])
            start = g['start']
            if a.duel.openings(b, '48002/'+g['name'], 1) != [tuple(start)]:
                raise ValueError('Unregistered opening')
            seeds = [f"48005/{i}/{g['family']}/{j%16}/{rep}" for rep in range(2)]
            games = {k: [[play(side, b, start, p, opp, s) for p in actors] for s in seeds]
                     for k, opp in opponents.items()}
            log.write(encode(dict(graph=g['name'], games=games)))


def gates(report):
    scores = report['scores']
    return dict(interval=report['interval'][0] > 0,
                families=all(scores[f]['delta'] >= 0 for f in a.sg.FAMILIES),
                opponents=all(scores[k]['delta'] >= -.10 for k in a.ROLES),
                success=scores['total']['success_delta'] >= 0)


def assess(folder, info, graphs):
    rows = list(map(json.loads, (folder/'evaluation.jsonl').read_bytes().splitlines()))
    if len(rows) != 32:
        raise ValueError('Missing paired graph')
    blocks = {f: [] for f in a.sg.FAMILIES}
    groups = {k: [] for k in ('total', *a.sg.FAMILIES, *a.ROLES)}
    for g, row in zip(graphs, rows):
        f, games = g['family'], row['games']
        if row['graph'] != g['name'] or set(games) != set(a.ROLES):
            raise ValueError('Unexpected graph or role')
        net = 0
        for role, pairs in games.items():
            if len(pairs) != 2:
                raise ValueError('Missing paired stream')
            for x, y in pairs:
                net += y[0]-x[0]
                for k in ('total', f, role):
                    groups[k].append((x, y))
        blocks[f].append(net)
    scores = {k: compare(ps, info['side']) for k, ps in groups.items()}
    rng = Random(48006+100*info['step'])
    boot = sorted(sum(rng.choice(blocks[f]) for f in a.sg.FAMILIES for _ in range(16)) for _ in range(4000))
    report = dict(scores=scores, blocks=blocks, interval=[boot[k]/192 for k in (99, 3899)])
    report['gates'] = gates(report)
    return report


def advance(root, job, expected=None):
    state, retired, head = restore(root)
    info = dict(**roster(state), previous=head, job=digest(encode(job)))
    if job['step'] != info['step']:
        raise ValueError('Duplicate or out-of-order job')
    extended = extend(retired, job['graphs'])
    with TemporaryDirectory(dir=root.parent) as tmp:
        folder = Path(tmp)/'pending'
        folder.mkdir()
        write(folder, 'input.json', info)
        candidate = train(folder, state, info, job['dev'])
        write(folder, 'candidate.json', candidate)
        key = None
        if candidate:
            key = digest(encode(candidate))
            write(folder, 'graphs.json', job['graphs'])
            evaluate(folder, restore(root)[0], info, job['graphs'], key)
            retired = extended
        write(folder, 'retired.json', retired)
        payload = digest(encode(files(folder)))
        if expected is not None and payload != expected['payload']:
            raise ValueError('Reproduction mismatch before verdict')
        report = assess(folder, info, job['graphs']) if candidate else None
        action = 'promote' if report and all(report['gates'].values()) else 'retain'
        decision = dict(step=info['step'], side=info['side'], incumbent=info['incumbent'],
                        candidate=key, action=action, report=report)
        write(folder, 'decision.json', decision)
        write(folder, 'current.json', transition(state, decision, candidate))
        new = publish(root, folder, head, expected['head'] if expected is not None else None)
    return dict(step=info['step'], payload=payload, head=new)


def segment(root, jobs, limit, start, reference=None):
    """Resume at the committed cursor. An empty segment is a read-only readiness check."""
    state, _, head = restore(root)
    if head != start or not 0 <= limit <= len(jobs):
        raise ValueError('Invalid cursor or limit')
    done = []
    for _ in range(limit):
        number = state['step']+1
        job, = (j for j in jobs if j['step'] == number)
        expected = None
        if reference is not None:
            expected, = (r for r in reference if r['step'] == number)
        proof = advance(root, job, expected)
        state, _, head = restore(root)
        if head != proof['head']:
            raise ValueError('Post-commit reload mismatch')
        done.append(proof)
    return dict(start=start, completed=done, head=head, next=roster(state))


if __name__ == '__main__':
    from argparse import ArgumentParser
    import os

    parser = ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--jobs', type=Path)
    parser.add_argument('--digest')
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--head')
    parser.add_argument('--reference', type=Path)
    args = parser.parse_args()
    jobs = []
    if args.jobs:
        raw = args.jobs.read_bytes()
        if digest(raw) != args.digest:
            raise ValueError('Job manifest changed')
        jobs = json.loads(raw)['jobs']
    result = segment(args.root, jobs, args.limit, args.head or restore(args.root)[2],
                     read(args.reference) if args.reference else None)
    print(encode(dict(pid=os.getpid(), **result)).decode(), end='')
