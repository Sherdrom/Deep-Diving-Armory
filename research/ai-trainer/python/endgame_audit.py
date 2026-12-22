"""Read-only sample, optimizer, branch, transition and dedicated-server audit."""
from collections import Counter
import json
from pathlib import Path

import numpy as np
import torch

from endgame_plan import BASE, CHECKPOINTS, FORKS, SIZE, STEPS, verify_plan
from endgame_report import locked, safety, summarize
from endgame_rollout import actor, begin, opening, probabilities
from endgame_train import Learner, data_at, read, sha256_file, write


def require(ok, label):
    if not ok:
        raise ValueError(label)


def transition_table(rows):
    """Same seed, role and lane matched across strategies. Rows are stage one."""
    index = {}
    for row in rows:
        key = row['layout'], row['seed'], row['side']
        for g in row['games']:
            k = (*key, g['game'], row['mode'])
            require(k not in index, 'duplicate game')
            index[k] = g['outcome']
    table = np.zeros((2, 3, 3), int)
    labels = [1, -1, 0]
    for (layout, seed, side, game, arm), outcome in index.items():
        if arm == 'baseline':
            other = index[layout, seed, side, game, 'candidate']
            table[side, labels.index(outcome), labels.index(other)] += 1
    require(2 * table.sum() == len(index), 'missing partner')
    return dict(order=['wins','losses','timeouts'], both=table.sum(0).tolist(),
                defense=table[0].tolist(), attack=table[1].tolist())


def compare_actions(data, ids, initial, selected):
    # Fixed observations only, before the gate, pre-selected free ticks.
    h = torch.from_numpy(data['h'])
    mask = data['legal']
    tick = data['tick'].astype(np.uint64)
    x = ((ids.astype(np.uint64)*397 + tick)*2654435761) & 0xffffffff
    draw = (x ^ (x >> 16)) / 4294967295.
    def proposals(net):
        raw = net.logits(h).numpy().astype(float)
        legal = np.where(mask, raw, -np.inf)
        value = np.exp(((legal-legal.max(1,keepdims=True))/.35).clip(-20, 0))*mask
        cdf = value.cumsum(1)
        return (mask & (cdf >= (draw*cdf[:, -1])[:,None])).argmax(1)
    base, new = proposals(initial), proposals(selected)
    return dict(changed=int((base != new).sum()), total=len(base),
                base=np.bincount(base, minlength=6).tolist(), candidate=np.bincount(new, minlength=6).tolist())


def rescore(data, first, chosen, groups):
    # Current numbers can differ from the snapshot after another casualty.
    # Only use these counts to stratify the diagnostic, never as policy inputs.
    friendly, enemy = data['ctx'][:, :2].T
    fork = data['fork'] > 0
    mask = torch.from_numpy(data['legal'])
    hidden = torch.from_numpy(data['h'])
    policies = [probabilities(net.logits(hidden), mask).numpy() for net in (first, chosen)]
    for name, take in [('full', ~fork), ('fork', fork), ('ahead', fork & (friendly > enemy)),
                       ('behind', fork & (friendly < enemy)), ('equal', fork & (friendly == enemy))]:
        row = groups.setdefault(name, dict(n=0, baseline=np.zeros(6), candidate=np.zeros(6)))
        row['n'] += int(take.sum())
        for k, p in zip(('baseline','candidate'), policies):
            row[k] += p[take].sum(axis=0)


def training_audit(out):
    cfg, _, bundle = locked(out)
    logs = read(out/'training.json')
    learner = Learner()
    first, chosen = actor(read(BASE)), actor(bundle)
    require(len(logs)==STEPS, 'steps')
    totals, counts, strata, outcome, matched = Counter(), Counter(), Counter(), Counter(), []
    seconds = 0.
    rescored = {}
    prior_timeouts = {str(t): [0,0,0] for t in FORKS}
    lo, hi = {}, {}
    for i, step in enumerate(logs, 1):
        meta = read(out/f'jobs-{i:02d}.json')
        seconds += meta['seconds']
        data = data_at(out, i)
        replay = learner.update(data)
        require(replay == step, f'optimizer mismatch at {i}')
        if i in CHECKPOINTS:
            require(learner.bundle() == read(out/f'actor-{i:02d}.json'), 'checkpoint')
        for k in ('critic','actor'):
            require(step[k]['gradNorm'] > 0 and step[k]['change'] > 0, 'inactive optimizer')
        for k in ('noCritic','fullOnly'):
            if i > 1 or k == 'fullOnly':
                require(step['ablations'][k]['paramDelta'] > 0, 'inactive ablation')
        require(all(g['gradNorm']>0 for g in step['groups'].values()),'inactive branch or role')
        counts.update(step['counts'])
        ids = np.zeros(len(data['a']), dtype=int)
        seen = np.zeros(len(ids), dtype=bool)
        for r in meta['rows']:
            side, seed = r['side'], r['seed']
            tag = 'attack' if side else 'defense'
            world = begin(r['layout'],seed,read(BASE),SIZE)
            require(opening(world.env)==r['opening'], 'training opening')
            rows = (data['seed']==seed)
            require((data['ctx'][rows,-1]==side).all(), 'wrong role')
            ids[rows] = world.env.actor_id[side, data['game'][rows], data['slot'][rows]]
            require(len(r['games'])==SIZE, 'normal batch')
            totals['fullGames'] += SIZE
            totals['kept'] += r['stats']['kept']
            require(not r['stats']['illegal'] and not r['stats']['safetyFault'], 'gate fault')
            used = set()
            for branch in [dict(tick=0, games=r['games'],samples=r['samples']),*r['branches']]:
                t = branch['tick']
                samples = rows & (data['fork']==t)
                require(not (samples & seen).any() and samples.sum() == branch['samples'], 'sample mismatch')
                seen |= samples
                games = {g['game']:g for g in branch['games']}
                if t:
                    require(t/4 in FORKS and not used.intersection(games), 'reused or mistimed fork')
                    used.update(games)
                    require(set(games)=={g['game'] for g in branch['roster']}, 'bad fork roster')
                    totals['snapshots'] += 1
                    totals['verifiedSnapshots'] += int(branch['replayTicks']>0)
                    totals['verifiedTicks'] += branch['replayTicks']
                    totals['forkGames'] += len(games)
                    totals[f'at{int(t/4)}s'] += len(games)
                    totals['forksWithSamples'] += len(set(data['game'][samples]))
                    for g in branch['roster']:
                        j = g['game']
                        a,b = g['own'],g['enemy']
                        require(1 <= min(a,b) <= 2 and max(a,b)<=5 and 0<=g['sight']<=t/4
                                and r['games'][j]['seconds']>t/4, 'invalid endgame')
                        group = tag + ('Ahead' if a>b else 'Behind' if a<b else 'Equal')
                        strata[group+'Games'] += 1
                        strata[group+'Choices'] += int((data['game'][samples]==j).sum())
                        if r['games'][j]['outcome'] == 0:
                            prior_timeouts[str(t//4)][[1, -1, 0].index(games[j]['outcome'])] += 1
                        totals['changedOutcomes'] += int(games[j]['outcome'] != r['games'][j]['outcome'])
                        totals['forkSeconds'] += games[j]['seconds']-t/4
                result = np.zeros(SIZE, int)
                end = np.zeros(SIZE)
                for j,g in games.items():
                    require(t/4 < g['seconds'] <= 120 and (g['outcome'] or g['seconds']==120), 'bad end')
                    result[j],end[j] = g['outcome'],g['seconds']
                    outcome[('fork' if t else 'full') + {1:'Wins',-1:'Losses',0:'Timeouts'}[g['outcome']]] += 1
                lanes = data['game'][samples]
                require((data['result'][samples]==result[lanes]).all() and
                        (data['tick'][samples]>=t).all() and
                        (data['tick'][samples]<4*end[lanes]).all(), 'invalid suffix target')
        require(seen.all(), 'orphan samples')
        for result, label in [(1,'win'), (0,'timeout'), (-1,'loss')]:
            values = data['y'][data['result']==result]
            if len(values):
                lo[label] = min(lo.get(label, np.inf), float(values.min()))
                hi[label] = max(hi.get(label,-np.inf), float(values.max()))
        rescore(data, first, chosen, rescored)
        matched.append(compare_actions(data, ids, first, chosen))
    require(hi['loss']<lo['timeout'] and hi['timeout']<lo['win'],'reward ordering')
    require(all(strata[role+groups+'Choices']>0 for role in ('attack','defense')
                for groups in ('Ahead','Behind')), 'no advantage or disadvantage samples')
    for group in rescored.values():
        for key in ('baseline', 'candidate'):
            group[key] = (group[key]/group['n']).tolist()
    require(sum(rescored[g]['n'] for g in ['ahead','behind','equal'])==rescored['fork']['n'], 'split')
    return dict(optimizerReplay=STEPS, rescored=rescored, originalTimeoutWLT=prior_timeouts, totals=totals, counts=counts, strata=strata, outcomes=outcome,
                collectionWall=seconds, rangeMin=lo, rangeMax=hi,
                currentStateComparison={k:np.sum([m[k] for m in matched],axis=0).tolist() for k in matched[0]})


def audit(out, native=True):
    cfg = verify_plan(out)
    report = summarize(out)
    require(read(out/'report.json') == report, 'offline report')
    transitions = transition_table(map(json.loads, (out/'results.jsonl').read_text().splitlines()))
    for role in ('both','attack','defense'):
        group = report['groups']['all/all/'+role]
        mat = np.array(transitions[role])
        for arm, axis in [('baseline',1),('candidate',0)]:
            require(mat.sum(axis).tolist()==[group[arm][k] for k in transitions['order']], 'matrix margins')
    result = dict(training=training_audit(out), transitions=transitions,
                  passed=report['passed'], hash=sha256_file(out/'candidate.json'))
    seq = ['plan.json','registered.json','jobs-01.json','training.json','selection.json',
           'candidate.json','locked.json','openings.json','results.jsonl','report.json']
    if native:
        seq += ['native.json','safety.json']
        result['safety'] = safety(read(out/'native.json'), out/'candidate.json',
                                  out/'scratch/bin/Mac/Server/Deep-Diving-ArmoryServer.dll', cfg)
        require(result['safety']==read(out/'safety.json'), 'native mismatch')
    ts = [(out/p).stat().st_mtime_ns for p in seq]
    require(ts==sorted(ts),'chronology')
    return result


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('--save', action='store_true')
    args = parser.parse_args()
    result = audit(args.out)
    path = args.out/'audit.json'
    if args.save:
        with path.open('x') as stream:
            json.dump(result, stream, allow_nan=False, indent=2)
    else:
        require(read(path) == result, 'audit mismatch')
    print('Endgame audit verified')
