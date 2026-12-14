"""Exactly two offline steps. Each learner starts in a fresh interpreter with disk state only."""
from argparse import ArgumentParser
import json
from multiprocessing import get_context
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import duel_generation as gen, patrol_duel as duel, runner_generation as rg
from harness import seeker_generation as prev, synthetic_generation as sg
from harness.duel_generation import digest, encode
from harness.seeker_generation import read

PRIOR = 'c894892e829c222336355aa89193a64d1ca1011e29bffab7af429a2e1929353a'
PLAN = '61e0eff7a0307a094e93f68eb60a28d319868abb330f72194b1990688ec193c7'
PROTOCOL = 'f52b529549b4992de05eb230bd26620fa5d3966cd06e9a4137e5a55fee0a277b'
SIDES = ('runners', 'seekers')
FIXED = ('scan/1', 'direct/1')
ROLES = ('active', 'fixed', 'history')


def plan(folder):
    raw = (folder/'plan.json').read_bytes()
    if digest(raw) != PLAN or digest((folder/'protocol.md').read_bytes()) != PROTOCOL:
        raise ValueError('Changed experimental design')
    return json.loads(raw)


def hashes(folder):
    return {str(p.relative_to(folder)): digest(p.read_bytes()) for p in folder.rglob('*')
            if p.is_file() and p != folder/'decision.json'}


def advance(previous, decision):
    """Derive both pointers from the committed verdict, including ordinary refusals."""
    n = decision['step']
    if n == 0:
        pointers = decision['imported']
    else:
        if n not in (1, 2) or previous['step'] != n-1 or decision['previous'] != previous:
            raise ValueError('Broken decision chain')
        side = SIDES[n-1]
        pointers = previous['pointers'].copy()
        if decision['incumbent'] != pointers[side]:
            raise ValueError('Stale incumbent')
        key = decision['candidate']
        if key is not None:
            gates = decision['report']['gates']
            if (set(gates) != {'interval', 'families', 'opponents', 'success'}
                    or decision['promote'] is not all(gates.values())):
                raise ValueError('Inconsistent gate decision')
            if decision['promote']:
                pointers[side] = key
        elif decision['promote'] or decision['report'] is not None:
            raise ValueError('Promotion without a candidate')
    return dict(step=n, decision=digest(encode(decision)), pointers=pointers)


def restore(root, through):
    state = None
    for n in range(through+1):
        folder = root/str(n)
        raw = (folder/'decision.json').read_bytes()
        decision = json.loads(raw)
        if decision['step'] != n or raw != encode(decision) or decision['files'] != hashes(folder):
            raise ValueError('Corrupt or incomplete decision')
        state = advance(state, decision)
    if (root/'current.json').read_bytes() != encode(state):
        raise ValueError('Uncommitted or wrong pointers')
    return state


def commit(root, n, decision):
    state = advance(decision.get('previous'), decision)
    folder = root/str(n)
    with (folder/'decision.json').open('xb') as f:
        f.write(encode(decision))
    if (read(folder/'decision.json') != decision or hashes(folder) != decision['files']
            or (n and restore(root, n-1) != decision['previous'])):
        raise ValueError('Changed before commit')
    temp = root/'next'
    temp.write_bytes(encode(state))
    if read(temp) != state:
        raise ValueError('Failed pointer write')
    temp.replace(root/'current.json')


def initialize(archive, design, root):
    if digest(archive.read_bytes()) != PRIOR or design['archive'] != PRIOR:
        raise ValueError('Wrong predecessor')
    origin = root/'0'
    origin.mkdir(parents=True)
    with ZipFile(archive) as z:
        for line in z.read('source.sha256').decode().splitlines():
            key, name = line.split()
            if digest((Path(__file__).resolve().parents[1]/name).read_bytes()) != key:
                raise ValueError('Source mismatch: '+name)
        for member in z.namelist():
            if member.startswith('league/') and not member.endswith('evaluation.jsonl'):
                path = origin/member[len('league/'):]
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(z.read(member))
    s = origin/'seekers'
    runners, _ = prev.lineage(origin/'runners')
    seekers = (s/'current').read_text().strip()
    d, keys = read(s/'decision.json'), read(s/'versions.json')
    rejected = keys['challenger']
    if (d['promote'] is not False or seekers != d['current'] or seekers != keys['incumbent']
            or keys['runners']['current'] != runners or read(s/rejected)['parent'] != seekers
            or design['pointers'] != dict(runners=runners, seekers=seekers)
            or rejected != design['rejected']):
        raise ValueError('Invalid imported pointers or historical challenger')
    for key in (seekers, rejected):
        gen.load(s, key)
    retired = design['retired']
    last = read(s/'retired.json')
    if (last['previous'] != sg.GRAPHS or last['manifest'] != prev.GRAPHS
            or not last['retired'].items() <= retired.items() or len(set(retired.values())) != 64):
        raise ValueError('Retirement mismatch')
    new = [prev.invariant(g) for step in design['steps'] for g in step]
    if len(new) != 64 or len(set(new).union(retired.values())) != 128:
        raise ValueError('Steps must be disjoint from each other and from prior graphs')
    for m in duel.MAPS:
        if list(map(tuple, design['dev'][m])) != duel.openings(duel.Board.load(m), '41001/'+m, 32):
            raise ValueError('Wrong dev starts')
    (origin/'retired.json').write_bytes(encode(retired))
    (origin/'fixed').mkdir()
    fixed = [rg.store(origin/'fixed', rg.record(v)) for v in FIXED]
    commit(root, 0, dict(step=0, files=hashes(origin), imported=design['pointers'],
                         prior=PRIOR, plan=PLAN, protocol=PROTOCOL, rejected=rejected, fixed=fixed))


def version(root, side, key, folder=None):
    """Preserve legacy content hashes. New descriptors bind side, parent and training log."""
    if len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
        raise ValueError('Invalid content address')
    legacy = root/'0'/side
    if (legacy/key).is_file():
        loader = rg.load if side == 'runners' else gen.load
        return loader(legacy, key), read(legacy/key)
    folder = folder or root/str(SIDES.index(side)+1)
    raw = (folder/key).read_bytes()
    model = json.loads(raw)
    if (digest(raw) != key or model['side'] != side or model['rules'] != duel.RULES
            or model['source'] != digest(Path(__file__).read_bytes())
            or model['input'] != digest((folder/'input.json').read_bytes())
            or model['parent'] != read(folder/'input.json')['incumbent']
            or model['training'] != digest((folder/'training.jsonl').read_bytes())):
        raise ValueError('Invalid candidate or provenance')
    trials = read(folder/'search.json')['trials']
    selected = rg.nominate(trials)
    if (len(trials) != 9 or selected is None or model['trial'] != selected
            or model['weights'] != trials[selected]['weights']):
        raise ValueError('Frozen weights do not match the nomination')
    return (rg if side == 'runners' else gen).policy(model['weights']), model


def roster(root, n, state):
    origin = read(root/'0/decision.json')
    side, opposite = SIDES[n-1], SIDES[2-n]
    active = state['pointers'][opposite]
    fixed = origin['fixed'][n-1]
    _, model = version(root, opposite, active)
    history = origin['rejected'] if n == 1 else model['parent']
    if not history or len({active, fixed, history}) != 3:
        raise ValueError('Missing distinct opponent')
    return dict(step=n, side=side, previous=state['decision'], incumbent=state['pointers'][side],
                active=active, fixed=fixed, history=history)


def simulate(n, b, start, learner, opponent, stream):
    if n == 1:
        return rg.play(b, start, opponent, learner, stream)
    return gen.game(b, start, learner, opponent, stream)


def train(folder, dev, info, learner, model, opponents):
    n = info['step']
    impl = rg if n == 1 else gen
    center = gen.START if learner.version == gen.PARENT else model['weights']
    rng = Random(46003+100*n)
    boards = {m: duel.Board.load(m) for m in duel.MAPS}
    cases = [(boards[m], start, foe, f'46{n}04/{m}/{j}/0') for m in duel.MAPS
             for j, start in enumerate(dev[m]) for foe in opponents]
    if len(cases) != 128:
        raise ValueError('Wrong training budget')
    trials = []
    with (folder/'training.jsonl').open('xb') as log:
        for i in range(9):
            width = impl.WIDTH if i <= 4 else [max(1, v//2) for v in impl.WIDTH]
            w = [x+rng.randint(-r, r) for x, r in zip(center, width)] if i else None
            actor = impl.policy(w) if i else learner
            games = [simulate(n, b, start, actor, foe, stream) for b, start, foe, stream in cases]
            if i == 0:
                baseline = games
            changed = sum(rg.diverged(a[1], b[1], 2-n) for a, b in zip(baseline, games))
            trials.append(dict(weights=w, net=sum(g[0] for g in games), changed=changed))
            log.write(encode(dict(**trials[-1], games=games)))
            if i == 4:
                best = rg.nominate(trials)
                if best is not None:
                    center = trials[best]['weights']
    best = rg.nominate(trials)
    (folder/'search.json').write_bytes(encode(dict(trials=trials, selected=best)))
    if best is None:
        return None
    return rg.store(folder, encode(dict(side=info['side'], parent=info['incumbent'], trial=best,
        weights=trials[best]['weights'], rules=duel.RULES, source=digest(Path(__file__).read_bytes()),
        training=digest((folder/'training.jsonl').read_bytes()), input=digest((folder/'input.json').read_bytes()))))


def batch(root, folder, n, design):
    state = restore(root, n-1)
    info = roster(root, n, state)
    (folder/'input.json').write_bytes(encode(info))
    side, opposite = info['side'], SIDES[2-n]
    learner, model = version(root, side, info['incumbent'])
    active, _ = version(root, opposite, info['active'])
    fixed = rg.load(root/'0/fixed', info['fixed'])
    key = train(folder, design['dev'], info, learner, model, (active, fixed))
    retired = read(root/str(n-1)/'retired.json')
    if key is None:
        (folder/'retired.json').write_bytes(encode(retired))
        return None
    challenger, _ = version(root, side, key, folder)
    incumbent, _ = version(root, side, info['incumbent'])
    history, _ = version(root, opposite, info['history'])
    graphs = design['steps'][n-1]
    for g in graphs:
        sig = prev.invariant(g)
        if sig != g['signature'] or g['name'] in retired or sig in retired.values():
            raise ValueError('Contaminated holdout')
        retired[g['name']] = sig
    (folder/'retired.json').write_bytes(encode(retired))
    with (folder/'evaluation.jsonl').open('xb') as log:
        for j, g in enumerate(graphs):
            b = sg.board(g['n'], g['edges'])
            games = {role: [] for role in ROLES}
            for rep in range(4):
                seed = f"46{n}05/{g['family']}/{j%16}/{rep}"
                for role, foe in zip(ROLES, (active, fixed, history)):
                    games[role].append([simulate(n, b, g['start'], p, foe, seed)
                                        for p in (incumbent, challenger)])
            log.write(encode(dict(graph=g['name'], games=games)))
    return key


def compare(pairs):
    def totals(values):
        return dict(wins=values.count(1), losses=values.count(-1), draws=values.count(0),
                    net=sum(values), success=values.count(1)/len(values))
    a, b = zip(*pairs)
    return dict(before=totals(a), after=totals(b), delta=(sum(b)-sum(a))/len(a),
                success_delta=(b.count(1)-a.count(1))/len(a))


def assess(rows, n):
    if len(rows) != 32:
        raise ValueError('Missing holdout graph')
    blocks = {f: [] for f in sg.FAMILIES}
    groups = {k: [] for k in ('total', *sg.FAMILIES, *ROLES)}
    for j, row in enumerate(rows):
        family, games = sg.FAMILIES[j//16], row['games']
        if (row['graph'] != f'r46/{n}/{family}/{32+j%16}' or set(games) != set(ROLES)
                or any(len(ps) != 4 for ps in games.values())):
            raise ValueError('Incomplete paired stream')
        net = 0
        for role, pairs in games.items():
            for pair in pairs:
                a, b = (g[0] for g in pair)
                if any(type(v) is not int or v not in (-1, 0, 1) for v in (a, b)):
                    raise ValueError('Invalid outcome')
                net += b-a
                for k in ('total', family, role):
                    groups[k].append((a, b))
        blocks[family].append(net)
    scores = {k: compare(ps) for k, ps in groups.items()}
    rng = Random(46006+100*n)
    boot = sorted(sum(rng.choice(blocks[f]) for f in sg.FAMILIES for _ in range(16)) for _ in range(4000))
    gates = dict(interval=boot[99] > 0, families=all(scores[f]['delta'] >= 0 for f in sg.FAMILIES),
                 opponents=all(scores[r]['delta'] >= -.10 for r in ROLES),
                 success=scores['total']['success_delta'] >= 0)
    return dict(scores=scores, blocks=blocks, interval=[boot[i]/384 for i in (99, 3899)], gates=gates,
                decisive=[k for k, v in gates.items() if not v and sum(gates.values()) == len(gates)-1])


def step(root, folder, n):
    before = restore(root, n-1)
    design, dest = plan(folder), root/str(n)
    dest.mkdir()
    candidate = batch(root, dest, n, design)
    proof = hashes(dest)
    with TemporaryDirectory() as tmp:
        if batch(root, Path(tmp), n, plan(folder)) != candidate or hashes(Path(tmp)) != proof:
            raise ValueError('Deterministic replay failed')
    report = assess(list(map(json.loads, (dest/'evaluation.jsonl').read_bytes().splitlines())), n) if candidate else None
    commit(root, n, dict(step=n, previous=before, files=proof, incumbent=before['pointers'][SIDES[n-1]],
                         candidate=candidate, report=report, promote=bool(report and all(report['gates'].values()))))


def run(archive, folder, root):
    initialize(archive, plan(folder), root)
    processes = []
    for n in (1, 2):
        child = get_context('spawn').Process(target=step, args=(root, folder, n))
        child.start()
        child.join()
        if child.exitcode != 0:
            raise RuntimeError(f'Step {n} failed, not advancing')
        state = restore(root, n)
        processes.append(dict(step=n, pid=child.pid, committed=state))
    (root/'stop.json').write_bytes(encode(dict(reason='two_steps', processes=processes)))
    return state


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    for name in ('archive', 'plan', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(encode(run(args.archive, args.plan, args.output)).decode(), end='')
