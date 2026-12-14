"""Offline, matched training-distribution comparison. Never advances the league."""
from argparse import ArgumentParser
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from harness import cross_generation as c
from harness.duel_generation import digest, encode
from harness.seeker_generation import read

a, l = c.a, c.l
PLAN = '8702b211518b989679327ba9f1f37e1eb1b4f6189a175a87b8be09bfc4797814'
PROTOCOL = '90d863b902105a586d34cd69582c861e0d6ab3cac37bca2376c94c0534f209c1'
ARMS = ('A', 'B')
LABELS = ('incumbent', *ARMS)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def reserve(plan, blocked, tested):
    require(digest(encode(blocked)) == plan['prior'], 'Wrong initial exclusions')
    train = l.extend(blocked, plan['train'])
    full = l.extend(train, plan['test'])
    require(digest(encode(train)) == plan['train_ledger'] and digest(encode(full)) == plan['test_ledger'],
            'Changed reservations')
    return full if tested else train


def inputs(league, cross, folder):
    raw = (folder/'plan.json').read_bytes()
    require(digest(raw) == PLAN and digest((folder/'protocol.md').read_bytes()) == PROTOCOL, 'Changed plan')
    plan = json.loads(raw)
    ids, prior, _ = c.load(league)
    require(plan['head'] == c.HEAD and plan['league'] == c.ARCHIVE and digest(cross.read_bytes()) == plan['cross'],
            'Wrong source')
    with TemporaryDirectory() as tmp, ZipFile(cross) as z:
        c.sources(z.read('source.sha256'))
        z.extractall(tmp, ['plan.json','protocol.md','delta.json','retired.json'])
        blocked = c.exclusions(Path(tmp), prior)
    reserve(plan, blocked, True)
    with ZipFile(league) as z:
        state = json.loads(z.read('experiment/continuous/00000004/current.json'))
        require(plan['dev'] == json.loads(z.read('plan.json'))['jobs'][0]['dev'], 'Wrong dev opening list')
    actors = {}
    for side in a.SIDES:
        roles = plan['roles'][side]
        history = ids[side]['previous' if side == l.RUN else 'control']
        require(roles == dict(active=state['pointers'][side], fixed=state['fixed'][side], history=history)
                and len(set(roles.values())) == 3, 'Invalid opponent identity')
        if side == l.RUN:
            require(history == state['models'][side][roles['active']]['parent'], 'Not the true predecessor')
        else:
            require(history in state['rejected'][side], 'Not the rejected seeker')
        for key in roles.values():
            actors[key] = l.policy(state, side, key)
        require(len(plan['pool'][side]) == 8, 'Invalid training budget')
        for item in plan['pool'][side]:
            key, model = item['key'], item['model']
            require(model['parent'] == roles['active'] and key not in actors, 'Bad perturbation')
            state['models'][side][key] = model
            actors[key] = l.policy(state, side, key)
    return plan, actors, blocked


def boards(plan, arm):
    if arm == 'A':
        for m in a.duel.MAPS:
            b = a.duel.Board.load(m)
            starts = a.duel.openings(b, '41001/'+m, 16)
            require(starts == list(map(tuple, plan['dev'][m])), 'Dev mismatch')
            for start in starts:
                yield b,start
    else:
        for g in plan['train' if arm == 'B' else 'test']:
            b = a.sg.board(g['n'], g['edges'])
            start, = a.duel.openings(b, '52002/'+g['name'], 1)
            require(list(start) == g['start'], 'Opening mismatch')
            yield b,start


def matchup(side, key, opponent):
    return (key, opponent) if side == l.SEEK else (opponent, key)


def own(side, game):
    return (-game[0] if side == l.RUN else game[0], game[1])


def verify(game, b, start, seeker, runner, seed):
    score, trace = game
    require(type(score) is int and score == a.gen.NET[a.duel.referee(b,start,trace)], 'Referee mismatch')
    left, right = Random(seed+'/s'), Random(seed+'/r')
    u, v = (), ()
    for (s,r),(x,y) in zip(trace,trace[1:]):
        u, v = u+(s,), v+(r,)
        sv, rv = a.duel.observe(b,u,r,start[2]), a.duel.observe(b,v,s,start[2])
        require(seeker.choose(b,sv,left.random()) == x and runner.choose(b,rv,right.random()) == y,
                'Private stream or reloaded action mismatch')
    return 2*(len(trace)-1)


def choose(trials):
    return max(range(len(trials)), key=lambda i:trials[i]['after']['net'])


def training(plan, actors, stored=None):
    rows, summary, picks, actions = [], {}, {}, 0
    if stored is not None:
        require(len(stored) == 36, 'Incomplete training')
    starts = {arm:list(boards(plan, arm)) for arm in ARMS}
    for side, foe in zip(a.SIDES, reversed(a.SIDES)):
        keys = [plan['roles'][side]['active']]+[t['key'] for t in plan['pool'][side]]
        chosen, data, observed = {}, {}, {}
        for arm in ARMS:
            trials, runs = [], []
            for i,key in enumerate(keys):
                games = []
                for j,(b,start) in enumerate(starts[arm]):
                    for role in ('active','fixed'):
                        x,y = matchup(side, key, plan['roles'][foe][role])
                        args = b, start, actors[x], actors[y], f'52004/{j}/0'
                        if stored is None:
                            game = a.gen.game(*args)
                        else:
                            game = stored[len(rows)]['games'][len(games)]
                            actions += verify(game, *args)
                        games.append(game)
                require(len(games) == 64, 'Wrong number of slots')
                row = dict(side=side, arm=arm, trial=i, key=key, games=games)
                if stored is not None:
                    require(row == stored[len(rows)], 'Mislabeled training row')
                rows.append(row)
                runs.append([own(side, g) for g in games])
                trials.append(l.compare(list(zip(runs[0], runs[i])), side))
            chosen[arm] = choose(trials)
            data[arm] = dict(selected=chosen[arm], trials=trials)
            observed[arm] = runs
        picks[side] = dict(incumbent=keys[0], A=keys[chosen['A']], B=keys[chosen['B']])
        contrasts = {k:l.compare(list(zip(v[chosen['A']], v[chosen['B']])), side) for k,v in observed.items()}
        require((chosen['A'] != chosen['B']) == any(t['changed'] for t in contrasts.values()),
                'Choices inconsistent with training traces')
        summary[side] = dict(arms=data, chosen_on_both=contrasts)
    return rows, dict(picks=picks, summary=summary, plan=PLAN, protocol=PROTOCOL), actions


def grid(roles, picks):
    """Physical games ordered by (seeker, runner). Logical aliases share the same record."""
    pairs, refs = [], {}
    for side,foe in zip(a.SIDES, reversed(a.SIDES)):
        refs[side] = {}
        for role in a.ROLES:
            slots = {}
            for label in LABELS:
                pair = list(matchup(side, picks[side][label], roles[foe][role]))
                if pair not in pairs:
                    pairs.append(pair)
                slots[label] = pairs.index(pair)
            refs[side][role] = slots
    return dict(pairs=pairs, refs=refs)


def needs_test(picks):
    return any(v['A'] != v['B'] for v in picks.values())


def fixtures(plan):
    for j,(b,start) in enumerate(boards(plan, 'test')):
        g = plan['test'][j]
        for rep in range(2):
            yield b, start, dict(graph=g['name'], family=g['family'], seed=f'52005/{j}/{rep}')


def log_rows(path):
    return list(map(json.loads, path.read_bytes().splitlines()))


def batch(folder, source):
    plan, actors, blocked = inputs(*source)
    rows, selection, _ = training(plan, actors)
    (folder/'training.jsonl').write_bytes(b''.join(map(encode, rows)))
    l.write(folder, 'selection.json', selection)
    plan, actors, blocked = inputs(*source)
    _, reloaded, actions = training(plan, actors, log_rows(folder/'training.jsonl'))
    require(reloaded == read(folder/'selection.json'), 'Training or selection drift')
    picks = reloaded['picks']
    tested = needs_test(picks)
    retired = reserve(plan, blocked, tested)
    l.write(folder, 'retired.json', retired)
    l.write(folder, 'delta.json', {k:v for k,v in retired.items() if k not in blocked})
    if tested:
        schedule = grid(plan['roles'], picks)
        l.write(folder, 'grid.json', schedule)
        with (folder/'evaluation.jsonl').open('xb') as log:
            for b,start,meta in fixtures(plan):
                games = [a.gen.game(b,start,actors[x],actors[y],meta['seed']) for x,y in schedule['pairs']]
                log.write(encode(dict(**meta, games=games)))
    return actions


def validate(folder, source):
    """Read recorded actions only. Recover selection and all physical-to-logical pairings."""
    plan, actors, blocked = inputs(*source)
    _, selection, actions = training(plan, actors, log_rows(folder/'training.jsonl'))
    require(selection == read(folder/'selection.json'), 'Wrong selected policy')
    picks = selection['picks']
    tested = needs_test(picks)
    retired = reserve(plan, blocked, tested)
    require(retired == read(folder/'retired.json') and
            {k:v for k,v in retired.items() if k not in blocked} == read(folder/'delta.json'), 'Ledger drift')
    schedule, rows, count = None, [], 0
    if tested:
        schedule = grid(plan['roles'], picks)
        rows = log_rows(folder/'evaluation.jsonl')
        require(schedule == read(folder/'grid.json') and len(rows) == 64, 'Incomplete paired grid')
        for row,(b,start,meta) in zip(rows, fixtures(plan)):
            games = row['games']
            require(row == dict(**meta, games=games) and len(games) == len(schedule['pairs']), 'Unpaired log')
            for game,(x,y) in zip(games, schedule['pairs']):
                count += verify(game, b, start, actors[x], actors[y], meta['seed'])
    else:
        require(not any((folder/f).exists() for f in ('grid.json','evaluation.jsonl')), 'Unnecessary test')
    return schedule, rows, dict(training=actions, evaluation=count)


def contrast(group, side, before, after):
    pairs = [(models[before],models[after]) for j,models in group]
    result = l.compare(pairs, side)
    change, outcomes, net = set(), set(), {}
    for (j,_),(x,y) in zip(group, pairs):
        if x[1] != y[1]:
            change.add(j)
        if x[0] != y[0]:
            outcomes.add(j)
        net[j] = net.get(j,0) + y[0]-x[0]
    result['graphs'] = dict(total=len(net), changed=len(change), outcomes=len(outcomes),
                            better=sum(n>0 for n in net.values()), worse=sum(n<0 for n in net.values()))
    return result


def assess(schedule, rows):
    # One sampling unit includes both streams, both seats and all three opponents.
    stats, diff, versus = {}, [0]*32, [0]*32
    for side in a.SIDES:
        groups = {}
        for i,row in enumerate(rows):
            j, family = i//2, row['family']
            for role,refs in schedule['refs'][side].items():
                models = {k:own(side, row['games'][idx]) for k,idx in refs.items()}
                diff[j] += models['B'][0]-models['A'][0]
                versus[j] += models['B'][0]-models['incumbent'][0]
                for name in ('total', family, role, family+'/'+role):
                    groups.setdefault(name, []).append((j,models))
        stats[side] = {name:{y+'-'+x:contrast(group,side,x,y)
                             for x,y in (('A','B'),('incumbent','A'),('incumbent','B'))}
                       for name,group in groups.items()}
    rng = Random(52006)
    draws = sorted(sum(diff[f*16+rng.randrange(16)] for f in range(2) for _ in range(16))
                   for _ in range(4000))
    interval = [draws[99]/384, draws[3899]/384]
    gates = dict(interval=interval[0]>0, above_incumbent=sum(versus)>0)
    for side in a.SIDES:
        result = stats[side]['total']['B-A']
        gates[side+'_net'] = result['delta'] >= 0
        gates[side+'_success'] = result['success_delta'] >= 0
    return dict(groups=stats, graph_net=diff, graph_vs_incumbent=versus, delta=sum(diff)/384,
                interval=interval, vs_incumbent=sum(versus)/384, gates=gates, recommend=all(gates.values()))


def report(folder, schedule, rows, actions):
    return dict(plan=PLAN, protocol=PROTOCOL, files=l.files(folder), actions=actions,
                training=2304, evaluation=sum(len(r['games']) for r in rows), logical=1152 if rows else 0,
                decision=assess(schedule, rows) if rows else None)


def run(league, cross, plan, output):
    c.sources((plan/'source.sha256').read_bytes())
    source = league, cross, plan
    output.mkdir()
    main, replay = output/'main', output/'replay'
    counts = []
    for folder in (main, replay):
        folder.mkdir()
        checked = batch(folder, source)
        schedule, rows, actions = validate(folder, source)
        require(checked == actions['training'], 'Reload count changed')
        counts.append(actions)
    require(counts[0] == counts[1] and l.files(main) == l.files(replay) and
            all((main/f).read_bytes() == (replay/f).read_bytes() for f in l.files(main)), 'Replication mismatch')
    result = report(main, schedule, rows, actions)
    l.write(output, 'report.json', result)
    print('identical batches, physical games per batch', result['training']+result['evaluation'])


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    for field in ('league','cross','plan','output'):
        parser.add_argument(field, type=Path)
    run(**vars(parser.parse_args()))
