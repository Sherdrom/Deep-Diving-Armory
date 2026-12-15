"""Offline replay of the pinned native receipts, whole-game labels and each training transition."""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT/'scheduler'), str(ROOT/'policy110'), str(ROOT/'hotcheck')]
from controller import encode, digest, read, require as check, summary
from pool import Wave
import head
import learner
import hot

ORIGINAL = 'ff3b572cbb37f310a824475188b93d4e6582ea88360fd6a397196d3f9fd4a17f'


def expected(cp, episodes):
    # An independent gradient with the original 110 reference implementation.
    terms = []
    for e in episodes:
        parts = [head.log_gradient(cp['model'], x['rows'], [True]*len(x['rows']), x['index'])
                 for x in e['requests'] if len(x['rows']) > 1]
        terms.append([e['reward']*math.fsum(g[i] for g in parts) for i in range(64)])
    speed = [v*.5+(a+b)/2 for v, a, b in zip(cp['velocity'], *terms)]
    weights = [x+.24*y for x, y in zip(cp['model']['theta'], speed)]
    model = dict(cp['model'], step=cp['step']+1, parent=cp['policy'], theta=weights)
    return dict(cp, velocity=speed, model=model, previous=head.digest(cp), policy=head.digest(model),
                cursor=cp['cursor']+2*max(len(e['requests']) for e in episodes), step=model['step'])


def behavior(parent, episode):
    changed = changed_scores = 0
    for q in episode['requests']:
        rows = q['rows']
        s, probs, best, _ = head.forward(parent['model'], rows, [True]*len(rows))
        changed += head.pick(probs, best, q['draw'])[0] != q['index']
        changed_scores += any(abs(x-y) > 2e-12 for x, y in zip(s, q['scores']))
    return dict(sameDrawChanged=changed, differentScores=changed_scores)


def challenge(cp, games, packets, records, preceding):
    """Use only detached objects. No synthetic events enter a real ledger."""
    def reject(reason, call, *args):
        try:
            call(*args)
        except ValueError as exc:
            check(reason in str(exc), 'unexpected fault '+str(exc))
            return
        raise ValueError('accepted '+reason)
    reject('contamination', hot.validate_pair, cp, games, packets[::-1], records)
    reject('contamination', hot.validate_pair, cp, games, packets, records[::-1])
    reject('contamination', hot.validate_pair, cp, games, packets, [records[0], records[0]])
    reject('contamination', hot.validate_pair, cp, games, packets, [dict(records[0], retained=1), records[1]])
    if preceding is not None:
        reject('contamination', hot.validate_pair, cp, games, packets, preceding)
    return 4+int(preceding is not None)


def review(t, pin):
    v = read(t/'pending/request.json', pin)
    check(v['parent'] == ORIGINAL and v['schema']=='local-hotcheck/1' and
          v['privateUpdates']==6 and v['officialUpdates']==0, 'validation only')
    for f, sha in v['files'].items():
        check(digest((t/'pending'/f).read_bytes()) == sha, 'unbound source '+f)
    for f in [ROOT/'scheduler/controller.py', ROOT/'policy110/head.py', ROOT/'hotcheck/learner.py',
              ROOT/'hotcheck/hot.py', ROOT/'hotcheck/broker.py']:
        check(digest(f.read_bytes()) == v['files']['source/'+f.name], 'implementation drift')
    sys.path.insert(0, str(t/'pending/source'))
    import audit, journal, wavecheck
    sys.addaudithook(journal.guard)
    engine = wavecheck.replay(t)
    check(engine['jobs'] == 12 and len(engine['workers']) == 6, 'short window')
    cp = read(t/'pending/fork.json', v['fork'])
    check(head.digest(dict(cp,cursor=793)) == ORIGINAL and cp['cursor'] >= 2**44, 'fork')
    log = read(t/'hot/result.json')
    folder = t/'hot'/log['id']
    plan = read(folder/'plan.json', log['id'])
    state = read(folder/'state.json')
    check(plan['parent']==hot.anchor(cp) and plan['release']==pin and log==summary(state) and
          not (t/'hot/in-flight.json').exists() and log['phase']=='COMPLETE' and
          log['batches']==log['updates']==6 and state['pending'] is None, 'run not committed')
    seen = set()
    all_games = set()
    comp = []
    waves = []
    switches = []
    preceding, rejected = None, 0
    totals = dict(cache=0, freshIssued=0, freshFeedback=0, closed=0, callbackRows=0)
    for w, names in enumerate(v['groups']):
        wave = Wave({n:v['table'][n]['keys'] for n in names}, 2)
        paths = [t/'output'/name for name in names]
        signed = read(t/('wave-'+'-'.join(names))/'signed.json')
        check(signed['overlap'] > 0, 'no concurrent advancement')
        elapsed = signed['end']-signed['begin']
        waves.append(dict(seconds=elapsed, overlap=signed['overlap'], perHour=14400/elapsed))
        for name,p in zip(names,paths):
            result = read(p/'result.json')
            events = journal.rows(p/'capture/events.jsonl')
            binds = [e for e in events if e['kind']=='binding']
            ends = [e for e in events if e['kind']=='round_end']
            acks = [e for e in events if e['kind']=='ack']
            check(len(binds)==len(ends)==len(acks)==2 and
                  [b['data']['index'] for b in binds]==[0,1] and
                  binds[0]['data']['packet'] != binds[1]['data']['packet'] and
                  ends[0]['mono'] < acks[0]['mono'] <= binds[1]['mono'] and
                  all(e['pid']==result['pid'] for e in events), 'switch clock')
            switches.append(dict(worker=name, pid=result['pid'],
                                 gap=binds[1]['mono']-ends[0]['mono']))
            for i,d in enumerate(result['decisions']):
                for k in totals:
                    totals[k] += d['stats'][k]
                prefix = read(p/f'prefix{i}.json')
                ack = read(p/f'release{i}.json')
                check(prefix['pid']==result['pid'] and prefix['offer']==ack['offer']==d['offer']
                      and prefix['beforeAck'] and not any(c['alive'] for c in d['cohorts'])
                      and d['guard']['liveCount']==0, 'clear or gate')
                wave.accept(name, result['pid'], i, d['job'], d, released=ack['record']==head.digest(d))
            wave.retire(name, result['pid'], result['deleted'] and result['exit']==0)
        check(len(wave.collect())==4, 'wave capacity')
        for i in range(2):
            n = 2*w+i
            row = state['history'][n]
            job = folder/('batch-%05d' % (n+1))
            window = read(job/'window.json', row['window'])
            games = [v['table'][k]['keys'][i] for k in names]
            check(window==dict(state=head.digest(cp), model=cp['policy'], step=cp['step'],
                               start=cp['cursor'], batch=f'pair-{n}', n=n, names=names, games=games), 'window')
            check(not all_games.intersection(games), 'game reuse')
            all_games.update(games)
            decisions = [read(p/f'decision{i}.json') for p in paths]
            packets = [read(p/f'packet{i}.json') for p in paths]
            rejected += challenge(cp, games, packets, decisions, preceding)
            preceding = decisions
            episodes = hot.validate_pair(cp, games, packets, decisions)
            data = read(job/'input.json', row['inputs'])
            check(data==dict(episodes=episodes, packets=list(map(head.digest,packets)),
                             decisions=list(map(head.digest,decisions)),
                             valid=sum(d['stats']['valid'] for d in decisions)), 'foreign training data')
            metrics = read(job/'metrics.json', row['metrics'])
            child = read(job/'child.json', row['child']['state'])
            check(learner.advance(cp, episodes) == (child, metrics) and expected(cp, episodes) == child,
                  'gradient or optimizer mismatch')
            check(row['child']==hot.anchor(child) and row['previous']==head.digest(cp)
                  and row['start']==cp['cursor'] and row['draws']==metrics['draws']
                  and row['retired']==len(metrics['skipped']) and row['batch']==window['batch'], 'history')
            used = [q['counter'] for ep in episodes for q in ep['requests']]
            check(len(used)==len(set(used))==row['draws'] and not seen.intersection(used)
                  and sorted(used)==metrics['used'] and
                  sorted(used+metrics['skipped'])==list(range(cp['cursor'],child['cursor'])), 'duplicate counter')
            seen.update(used+metrics['skipped'])
            comp.append(dict(parent=cp['step'], child=child['step'], counts=metrics['counts'],
                             rewards=[e['reward'] for e in episodes], gradientError=metrics['maxGradientError'],
                             switches=[behavior(last, e) for e in episodes] if i else [],
                             scoreError=metrics['maxScoreError'], probabilityError=metrics['maxProbabilityError']))
            last, cp = cp, child
    checks = [k for pair in comp for k in pair['switches']]
    check(hot.anchor(cp)==log['parent'] and len(checks)==6 and
          all(k['differentScores'] > 0 for k in checks), 'unobservable switch')
    clock = read(t/'window.json')
    total = clock['end']-clock['begin']
    return dict(status='PASS_VALIDATION_ONLY', request=pin, parent=ORIGINAL,
                privateHead=head.digest(cp), officialUpdates=0, engine=engine, batches=comp,
                waves=waves, switches=switches, slotsSwitched=len(checks), counts=totals,
                rejectedMixups=rejected, sealedDraws=len(seen), distinctGames=len(all_games),
                changedScores=sum(q['differentScores'] for q in checks),
                sameDrawChanged=sum(q['sameDrawChanged'] for q in checks),
                training=log, runtime=total, jobsPerHour=43200/total,
                buildSeconds=v['buildSeconds'], includingBuild=43200/(total+v['buildSeconds']))


if __name__ == '__main__':
    sys.stdout.buffer.write(encode(review(Path(sys.argv[1]).resolve(), sys.argv[2])))
