"""One post-promotion check and an isolated, recorded-scores-only rollback drill."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import alternating as a
from harness.duel_generation import digest, encode
from harness.seeker_generation import read

PLAN = '4406709e0b4b516ff1b5e596a1813dca5a9cb2f66900f2df143ae94f19911dce'
PROTOCOL = '0e42715682d228532c4a1ff063d22e1b16eecec7a169818952b94cf78643d322'


def design(folder, archive):
    raw = (folder/'plan.json').read_bytes()
    if digest(raw) != PLAN or digest((folder/'protocol.md').read_bytes()) != PROTOCOL:
        raise ValueError('Unsealed monitor')
    plan = json.loads(raw)
    if digest(archive.read_bytes()) != plan['archive']:
        raise ValueError('Wrong predecessor')
    return plan


def event(root, plan, drill):
    old = root/'league'
    head = a.restore(old, 2)
    if head != plan['head'] or digest(encode(a.hashes(old))) != plan['prior']:
        raise ValueError('Broken history')
    active, parent = a.prev.lineage(old/'0/runners')
    first, second = (read(old/str(n)/'decision.json') for n in (1, 2))
    pointers = head['pointers'].copy()
    foes = dict(active=pointers['seekers'], fixed=read(old/'1/input.json')['fixed'],
                history=second['candidate'])
    past = a.version(old, 'seekers', foes['history'])[1]
    if (first['promote'] is not False or second['promote'] is not False
            or first['incumbent'] != active or pointers['runners'] != active or parent != plan['parent']
            or past['parent'] != foes['active'] or foes != plan['foes'] or len(set(foes.values())) != 3
            or a.rg.load(old/'0/fixed', foes['fixed']).version != 'scan/1'):
        raise ValueError('Inconsistent promotion, predecessor or historical challenger')
    retired = read(old/'2/retired.json')
    if len(set(retired.values())) != 128 or len(retired) != 128:
        raise ValueError('Incomplete previous ledger')
    if drill:
        pointers['seekers'], parent = foes['history'], past['parent']
        foes = {k: read(old/'2/input.json')[k] for k in a.ROLES}
    else:
        for j, g in enumerate(plan['graphs']):
            sig = a.prev.invariant(g)
            if (g['name'] != f'r47/{a.sg.FAMILIES[j//16]}/{32+j%16}' or sig != g['signature']
                    or g['name'] in retired or sig in retired.values()):
                raise ValueError('Contaminated holdout')
            retired[g['name']] = sig
    return dict(simulated=drill, side='seekers' if drill else 'runners', before=pointers,
                parent=parent, opponents=foes, prior=head, plan=PLAN, protocol=PROTOCOL,
                retired=digest(encode(retired)), source=digest(Path(__file__).read_bytes())), retired


def actors(root, e):
    old, foes = root/'league', e['opponents']
    runners = [a.version(old, 'runners', key)[0] for key in (e['parent'], e['before']['runners'])]
    opponents = {k: a.rg.load(old/'0/fixed', v) if k == 'fixed' else a.version(old, 'seekers', v)[0]
                 for k, v in foes.items()}
    return runners, opponents


def fixtures(plan):
    for j, g in enumerate(plan['graphs']):
        b = a.sg.board(g['n'], g['edges'])
        start, = a.duel.openings(b, '47002/'+g['name'], 1)
        if list(start) != g['start'] or g['family'] != a.sg.FAMILIES[j//16]:
            raise ValueError('Changed opening')
        yield g['name'], b, start, [f"47003/{g['family']}/{j%16}/{rep}" for rep in range(4)]


def batch(root, plan, e):
    runners, opponents = actors(root, e)
    rows = []
    for name, b, start, streams in fixtures(plan):
        games = {k: [[a.rg.play(b, start, opponents[k], runner, s) for runner in runners]
                     for s in streams] for k in a.ROLES}
        rows.append(encode(dict(graph=name, games=games)))
    return b''.join(rows)


def check_actions(root, plan, e, rows):
    """Only query saved views. No environment stepping or alternative continuations."""
    runners, opponents = actors(root, e)
    count = 0
    for row, (name, b, start, streams) in zip(rows, fixtures(plan)):
        if name != row['graph']:
            raise ValueError('Mismatched graph')
        for role in a.ROLES:
            for seed, pair in zip(streams, row['games'][role]):
                for runner, (score, trace) in zip(runners, pair):
                    result = a.duel.referee(b, start, trace)
                    if score != {'escape': 1, 'meet': -1, 'swap': -1, 'timeout': 0}[result]:
                        raise ValueError('Disputed score')
                    left, right = Random(seed+'/s'), Random(seed+'/r')
                    u, v = (), ()
                    for (s, r), (x, y) in zip(trace, trace[1:]):
                        u, v = u+(s,), v+(r,)
                        sv, rv = a.duel.observe(b, u, r, start[2]), a.duel.observe(b, v, s, start[2])
                        if (opponents[role].choose(b, sv, left.random()) != x
                                or runner.choose(b, rv, right.random()) != y):
                            raise ValueError('Reloaded action mismatch')
                        count += 2
    return count


def triggers(intervals):
    return [key for key in ('net', 'success') if intervals[key][1] < 0]


def assess(rows, drill):
    """Both sources contain [parent, monitored version] in the monitored side's units."""
    if len(rows) != 32:
        raise ValueError('Incomplete monitoring batch')
    blocks = {f: [] for f in a.sg.FAMILIES}
    groups = {}
    for j, row in enumerate(rows):
        f, games = a.sg.FAMILIES[j//16], row['games']
        prefix = 'r46/2' if drill else 'r47'
        if row['graph'] != f'{prefix}/{f}/{32+j%16}' or set(games) != set(a.ROLES):
            raise ValueError('Mispaired graph')
        net = wins = 0
        for role, samples in games.items():
            if len(samples) != 4:
                raise ValueError('Missing paired stream')
            for (x, _), (y, _) in samples:
                if any(type(v) is not int or v not in (-1, 0, 1) for v in (x, y)):
                    raise ValueError('Invalid outcome')
                net += y-x
                wins += (y == 1)-(x == 1)
                for k in ('total', f, role, f+'/'+role):
                    groups.setdefault(k, []).append((x, y))
        blocks[f].append((net, wins))
    scores = {}
    for k, pairs in groups.items():
        order = (1, -1, 0)
        scores[k] = dict(**a.compare(pairs), matrix=[[pairs.count((x, y)) for y in order] for x in order])
    rng = Random(47004)
    boot = []
    for _ in range(4000):
        sample = [rng.choice(blocks[f]) for f in a.sg.FAMILIES for _ in range(16)]
        boot.append([sum(col)/384 for col in zip(*sample)])
    ci = {}
    for k, values in zip(('net', 'success'), zip(*boot)):
        ordered = sorted(values)
        ci[k] = [ordered[99], ordered[3899]]
    return dict(scores=scores, blocks=blocks, intervals=ci, triggers=triggers(ci))


def pointer(e, decision=None):
    keys = e['before'].copy()
    if decision is not None:
        report = decision['report']
        if report['triggers'] != triggers(report['intervals']):
            raise ValueError('Inconsistent performance verdict')
        if report['triggers']:
            keys[e['side']] = e['parent']
    return dict(event=digest(encode(e)), pointers=keys,
                decision=None if decision is None else digest(encode(decision)))


def evidence(root, e):
    return root/('league/2/evaluation.jsonl' if e['simulated'] else 'evaluation.jsonl')


def validate(root, plan, drill):
    e, retired = event(root, plan, drill)
    if (read(root/'event.json') != e or read(root/'retired.json') != retired):
        raise ValueError('Changed event or retirement ledger')
    raw = evidence(root, e).read_bytes()
    decision = read(root/'decision.json')
    if decision['event'] != pointer(e)['event'] or decision['evidence'] != digest(raw):
        raise ValueError('Wrong evidence or event')
    return e, pointer(e, decision), list(map(json.loads, raw.splitlines()))


def commit(root, plan, drill):
    e, target, _ = validate(root, plan, drill)
    path = root/'current.json'
    old = path.read_bytes()
    if old == encode(target):
        return False
    if old != encode(pointer(e)):
        raise ValueError('Stale or corrupt pointer')
    temp = root/'next'
    temp.write_bytes(encode(target))
    if read(temp) != target or path.read_bytes() != old:
        raise ValueError('State changed before publication')
    temp.replace(path)
    return True


def reload_state(root, plan, drill):
    e, target, rows = validate(root, plan, drill)
    if read(root/'current.json') != target:
        raise ValueError('Uncommitted decision')
    versions = {side: a.version(root/'league', side, key)[0].version
                for side, key in target['pointers'].items()}
    actions = 0 if drill else check_actions(root, plan, e, rows)
    return dict(pid=os.getpid(), state=target, versions=versions, actions=actions)


def stage(archive, folder, root, drill):
    plan = design(folder, archive)
    with ZipFile(archive) as z:
        for key, name in (s.split() for s in z.read('source.sha256').decode().splitlines()):
            if digest((Path(__file__).resolve().parents[1]/name).read_bytes()) != key:
                raise ValueError('Changed source: '+name)
        z.extractall(root, [name for name in z.namelist() if name.startswith('league/')])
    e, retired = event(root, plan, drill)
    for file, data in [('event', e), ('retired', retired), ('current', pointer(e))]:
        (root/(file+'.json')).write_bytes(encode(data))
    path = evidence(root, e)
    if not drill:
        path.write_bytes(batch(root, plan, e))
        if path.read_bytes() != batch(root, plan, event(root, plan, False)[0]):
            raise ValueError('Deterministic replay failed')
    raw = path.read_bytes()
    report = assess(list(map(json.loads, raw.splitlines())), drill)
    decision = dict(event=pointer(e)['event'], evidence=digest(raw), report=report)
    (root/'decision.json').write_bytes(encode(decision))
    if not commit(root, plan, drill):
        raise ValueError('Unexpected duplicate')
    after = (root/'current.json').read_bytes()
    cmd = [sys.executable, '-B', '-m', 'harness.rollback', str(archive), str(folder), str(root), '--reload']
    verified = json.loads(subprocess.check_output(cmd+(['--drill'] if drill else [])))
    if verified['pid'] == os.getpid() or verified['state'] != pointer(e, decision):
        raise ValueError('Independent reload failed')
    proof = dict(writer=os.getpid(), reader=verified)
    if drill:
        expected = e['prior']['pointers']
        if (not report['triggers'] or verified['state']['pointers'] != expected
                or commit(root, plan, drill) or (root/'current.json').read_bytes() != after):
            raise ValueError('Rollback drill or duplicate check failed')
        proof.update(event=e, decision=decision, duplicate_written=False)
    return proof


def run(archive, folder, output):
    if output.exists():
        raise FileExistsError(output)
    with TemporaryDirectory() as tmp:
        drill = stage(archive, folder, Path(tmp), True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp)/'successor'
        proof = stage(archive, folder, root, False)
        (root/'drill.json').write_bytes(encode(drill))
        (root/'reload.json').write_bytes(encode(proof))
        if output.exists():
            raise FileExistsError(output)
        root.rename(output)
    return proof


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    for name in ('archive', 'folder', 'root'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--reload', action='store_true')
    parser.add_argument('--drill', action='store_true')
    args = parser.parse_args()
    if args.reload:
        result = reload_state(args.root, design(args.folder, args.archive), args.drill)
    else:
        result = run(args.archive, args.folder, args.root)
    print(encode(result).decode(), end='')
