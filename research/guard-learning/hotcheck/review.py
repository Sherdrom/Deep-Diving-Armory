"""Offline replay of the pinned native receipts, whole-game labels and each training transition."""
import json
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
VALIDATION_PIN = '6f25e0ee8d766282c8d69378d2a7b66b3412c3123c0843a7f9a968cd72ce54d6'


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


def _scope(v, cp):
    """The external request pin binds the authorization, never a grant minted by this reader."""
    official = v['schema'] == 'resident-training/1'
    check(official or v['schema'] == 'local-hotcheck/1', 'unknown request')
    check(v['mode'] == 'series' and v['model'] == 'hot/1' and type(v['cap']) is int and v['cap'] in (1,2)
          and v['fork'] == v['files']['fork.json'] == head.digest(cp)
          and type(v['privateUpdates']) is type(v['officialUpdates']) is int, 'resident scope')
    if official:
        auth = v.get('authorization')
        check(v['groups'] == [['a', 'b']] and set(v['table']) == {'a', 'b'}
              and v['privateUpdates'] == 0 and v['officialUpdates'] == v['cap']
              and v['parent'] == v['fork'], 'official wave')
        check(type(auth) is dict and type(auth.get('plan')) is str and auth['plan'].strip()
              and head.valid_sha(auth.get('grant')) and type(auth.get('wave')) is int and auth['wave'] >= 1
              and type(auth.get('firstBatch')) is int and auth['firstBatch'] >= 143, 'authorization')
        check(type(cp['step']) is int and cp['step'] >= 23 and type(cp['cursor']) is int
              and 793 <= cp['cursor'] < 2**44 and (cp['step'] > 23 or v['parent'] == ORIGINAL),
              'official parent')
    else:
        check(v['parent'] == ORIGINAL and v['cap']==2 and v['privateUpdates'] == 6 and v['officialUpdates'] == 0
              and len(v['groups']) == 3 and all(len(g) == 2 for g in v['groups'])
              and head.digest(dict(cp, cursor=793)) == ORIGINAL and cp['cursor'] >= 2**44, 'validation fork')
    return official


def check_cold_join(t):
    """Rebuild the two ready prefixes directly from the private engine event streams."""
    workers, issued = {}, []
    for name in ('a', 'b'):
        path = t/'output'/name
        proof = read(path/'cold-join.json')
        w = read(path/'observed.json')
        with (path/'capture/events.jsonl').open('rb') as f:
            raw = [f.readline() for _ in range(5)]
            event = [json.loads(row) for row in raw]
            bind = json.loads(f.readline())
        ready = event[-1]
        check([x['kind'] for x in event]==['boot','hook','hook','content','ready']
              and all(x['pid']==w['pid'] and x['game']=='' and x['tick']==0 for x in event)
              and ready['data']['errors']==[] and not ready['data']['clients']
              and not ready['data']['steam'] and not ready['data']['started']
              and ready['data']['peer'] is None, 'pair readiness')
        workers[name] = dict(pid=w['pid'], prefix=digest(b''.join(raw)), ready=ready['mono'])
        check(bind['kind']=='binding' and bind['pid']==w['pid'] and bind['data']['index']==0
              and proof['packet']==bind['data']['packet']==digest((path/'packet0.json').read_bytes())
              and type(proof['sample']) is int and 1<=proof['sample']<=len(w['samples']),
              'cold packet identity')
        sample = w['samples'][proof['sample']-1]
        check(sample['kind']=='live' and sample['pid']==w['pid']
              and sample['at']<=proof['at']<=bind['mono']<=w['stageSend']<w['cold'],
              'cold packet timing')
        issued.append(proof)
    check(workers['a']['pid']!=workers['b']['pid'] and
          all(d['workers']==workers and d['at']>=max(x['ready'] for x in workers.values())
              for d in issued), 'game started before paired readiness')


def check_clear_join(t):
    """Reconstruct both pre-offer prefixes without trusting the live broker."""
    workers, issued = {}, []
    for name in ('a','b'):
        p = t/'output'/name
        obs = read(p/'observed.json')
        job = read(p/'jobs.json')[0]['episode']
        proof = read(p/'clear-join.json')
        with (p/'capture/events.jsonl').open('rb') as tape:
            prefix = bytearray()
            for line in tape:
                prefix.extend(line)
                e = json.loads(line)
                if e['kind']=='retention':
                    break
            else:
                raise ValueError('missing first cleanup')
            offer = json.loads(tape.readline())
        check(e['game']==offer['game']==job and e['pid']==offer['pid']==obs['pid'] and
              e['data']['index']==offer['data']['index']==0 and offer['kind']=='round_end',
              'transition identity')
        stamp = digest(('%d:%s:%s'%(obs['pid'],obs['nonce'],job)).encode())
        workers[name]=dict(pid=obs['pid'],stamp=stamp,prefix=digest(prefix),ready=e['mono'])
        check(set(proof)=={'at','workers','sample'} and type(proof['sample']) is int
              and 1<=proof['sample']<=len(obs['samples']), 'cleanup sample')
        s = obs['samples'][proof['sample']-1]
        check(s['kind']=='live' and s['pid']==obs['pid'] and
              obs['stageSend']<=s['at']<=proof['at']<=offer['mono']<obs['hard']
              and obs['stageSend']<=e['mono']<=proof['at'], 'cleanup timing')
        issued.append(proof)
    start, last = sorted(d['ready'] for d in workers.values())
    check(workers['a']['pid']!=workers['b']['pid'] and
          all(encode(d['workers'])==encode(workers) and last<=d['at']<start+120 for d in issued),
          'unpaired or expired cleanup')


def _replay(t):
    sys.path.insert(0, str(t/'pending/source'))
    import audit, journal, wavecheck
    sys.addaudithook(journal.guard)
    result = wavecheck.replay(t)
    request = read(t/'pending/request.json')
    if request['schema']=='resident-training/1':
        check_cold_join(t)
        if request['cap']==2:
            check_clear_join(t)
    return result, journal.rows


def review(t, pin):
    check(head.valid_sha(pin), 'external request pin')
    v = read(t/'pending/request.json', pin)
    cp = read(t/'pending/fork.json', v['fork'])
    official = _scope(v, cp)
    cap = v['cap']
    batches = cap if official else 6
    scope = 'resident-training' if official else 'disposable-validation'
    for f, sha in v['files'].items():
        path = t/'pending'/f
        check(path.resolve().is_relative_to((t/'pending').resolve()) and not path.is_symlink()
              and digest(path.read_bytes()) == sha, 'unbound source '+f)
    for f in [ROOT/'scheduler/controller.py', ROOT/'policy110/head.py', ROOT/'hotcheck/learner.py',
              ROOT/'hotcheck/hot.py', ROOT/'hotcheck/broker.py']:
        # The original signed-off request pins its pre-residency controller and
        # broker above. Neither has to be replaced in the current workspace.
        historical = not official and pin == VALIDATION_PIN and f.name in ('controller.py', 'broker.py')
        check(historical or digest(f.read_bytes()) == v['files']['source/'+f.name], 'implementation drift')
    engine, rows = _replay(t)
    check(engine['request'] == pin and engine['status'] == 'PASS' and engine['jobs'] == 2*batches
          and len(engine['workers']) == len(set(engine['workers'])) == 2*len(v['groups']), 'short window')
    log = read(t/'hot/result.json')
    check(head.valid_sha(log['id']), 'dispatcher id')
    folder = t/'hot'/log['id']
    plan = read(folder/'plan.json', log['id'])
    state = read(folder/'state.json')
    check(plan['parent']==hot.anchor(cp) and plan['release']==pin and plan['scope']==scope
          and plan['batches']==batches and log==summary(state) and
          not (t/'hot/in-flight.json').exists() and log['phase']=='COMPLETE' and
          log['batches']==log['updates']==batches and state['pending'] is None, 'run not committed')
    check(len(state['history']) == batches and all(row.get('pairs', 1) == 1 for row in state['history'])
          and {p.name for p in folder.glob('batch-*')} == {'batch-%05d' % (n+1) for n in range(batches)}
          and state['completed'] == dict(run=log['id'], index=batches, window=state['history'][-1]['window']),
          'batch sequence')
    seen = set()
    all_games = set()
    comp = []
    waves = []
    switches = []
    preceding, rejected = None, 0
    totals = dict(cache=0, freshIssued=0, freshFeedback=0, closed=0, callbackRows=0)
    for w, names in enumerate(v['groups']):
        wave = Wave({n:v['table'][n]['keys'] for n in names}, cap)
        paths = [t/'output'/name for name in names]
        signed = read(t/('wave-'+'-'.join(names))/'signed.json')
        check(signed['overlap'] >= 0 and (official or signed['overlap'] > 0), 'no concurrent advancement')
        elapsed = signed['end']-signed['begin']
        check(elapsed > 0, 'wave duration')
        waves.append(dict(seconds=elapsed, overlap=signed['overlap'], perHour=7200*cap/elapsed))
        first_ends, second_starts = [], []
        for name,p in zip(names,paths):
            result = read(p/'result.json')
            check(result['pid'] == engine['workers'][2*w+names.index(name)] and len(result['decisions']) == cap,
                  'worker or decision count')
            events = rows(p/'capture/events.jsonl')
            binds = [e for e in events if e['kind']=='binding']
            ends = [e for e in events if e['kind']=='round_end']
            acks = [e for e in events if e['kind']=='ack']
            kinds = ('binding', 'round_end', 'ack')
            check([(e['kind'], e['data']['index']) for e in events if e['kind'] in kinds] ==
                  [(kind, i) for i in range(cap) for kind in kinds] and
                  len({b['data']['packet'] for b in binds}) == cap and
                  (cap==1 or ends[0]['mono'] < acks[0]['mono'] <= binds[1]['mono']) and
                  all(e['pid']==result['pid'] for e in events), 'switch clock')
            first_ends.append(ends[0]['mono'])
            if cap==2:
                second_starts.append(binds[1]['mono'])
                switches.append(dict(worker=name, pid=result['pid'],
                                     gap=binds[1]['mono']-ends[0]['mono']))
            for i,d in enumerate(result['decisions']):
                for k in totals:
                    totals[k] += d['stats'][k]
                prefix = read(p/f'prefix{i}.json')
                ack = read(p/f'release{i}.json')
                check(d['index']==prefix['index']==i and d == read(p/f'decision{i}.json')
                      and binds[i]['data']['packet']==digest((p/f'packet{i}.json').read_bytes())
                      and binds[i]['data']['episode']==ends[i]['data']['episode']==d['job']
                      and binds[i]['mono'] <= ends[i]['mono'] <= acks[i]['mono']
                      and prefix['pid']==result['pid'] and prefix['offer']==ack['offer']==d['offer']==acks[i]['data']['offer']
                      and prefix['beforeAck'] is True and not any(c['alive'] for c in d['cohorts'])
                      and d['guard']['liveCount']==0, 'clear or gate')
                wave.accept(name, result['pid'], i, d['job'], d, released=ack['record']==head.digest(d))
            wave.retire(name, result['pid'], result['deleted'] and result['exit']==0)
        check(len(wave.collect())==2*cap, 'wave capacity')
        check(cap==1 or max(first_ends) < min(second_starts), 'early second binding')
        for i in range(cap):
            n = 2*w+i
            row = state['history'][n]
            check(row['began'] <= row['prepared'] <= row['sealed'] <= row['ended']
                  and (not n or state['history'][n-1]['ended'] <= row['began']), 'batch chronology')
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
            check(encode(learner.advance(cp, episodes)) == encode((child, metrics))
                  and encode(expected(cp, episodes)) == encode(child),
                  'gradient or optimizer mismatch')
            check(row['status']==metrics['status']=='PASS' and metrics['updated'] is True
                  and metrics['updates']==1 and child['step']==cp['step']+1 and child['policy']!=cp['policy']
                  and row['multi']==sum(metrics['multi']) and row['valid']==data['valid']
                  and row['child']==hot.anchor(child) and row['previous']==head.digest(cp)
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
    check(hot.anchor(cp)==log['parent'] and len(checks)==len(switches)==2*(cap-1)*len(v['groups'])
          and len(all_games)==2*batches and
          (official or all(k['differentScores'] > 0 for k in checks)), 'unobservable switch')
    clock = read(t/'window.json')
    total = clock['end']-clock['begin']
    check(total > 0, 'window duration')
    job_seconds = 3600 * len(all_games)
    receipt = dict(status='PASS_RESIDENT_TRAINING' if official else 'PASS_VALIDATION_ONLY',
                request=pin, parent=v['parent'], privateHead=head.digest(cp),
                officialUpdates=v['officialUpdates'], engine=engine, batches=comp,
                waves=waves, switches=switches, slotsSwitched=len(checks), counts=totals,
                rejectedMixups=rejected, sealedDraws=len(seen), distinctGames=len(all_games),
                changedScores=sum(q['differentScores'] for q in checks),
                sameDrawChanged=sum(q['sameDrawChanged'] for q in checks),
                training=log, runtime=total, jobsPerHour=job_seconds/total,
                buildSeconds=v['buildSeconds'], includingBuild=job_seconds/(total+v['buildSeconds']))
    if official:
        receipt['authorization'] = v['authorization']
    return receipt


if __name__ == '__main__':
    sys.stdout.buffer.write(encode(review(Path(sys.argv[1]).resolve(), sys.argv[2])))
