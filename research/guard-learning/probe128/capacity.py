"""Post-run read-only report. Run inside evidence after verify.sh."""
import hashlib
import json
from pathlib import Path

N = Path('native')


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def report():
    r, b, s = [load(N / f'{key}.json') for key in ('receipt', 'bindings', 'signed')]
    assert digest(N / 'signed.json') == '5257d0a0b975546c1969b057e0b16fd14cce75d64da8f40a0e8c6b64cb34563b'
    assert s['claim'] == digest(N / 'spent.json')
    assert s['bindings'] == digest(N / 'bindings.json')
    assert s['hash'] == b['receipt'] == digest(N / 'receipt.json')
    assert r['accepted'] == b['denominator'] == len(r['units']) == len(b['entries']) == 2
    assert r['technicalPass'] and r['trainingEligible'] and not r['authorized'] and not r['updates']
    ret = r['retirement']
    assert ret == b['retirement'] and not ret['committed']
    used, counts, multi, ticks = [], [], [], []
    for i, (u, a) in enumerate(zip(r['units'], b['entries'])):
        path = N / ('P1', 'P2')[i]
        assert a['folder'] == path.name and u['ordinal'] == i
        for key, file in [('record', 'episode.json'), ('receipt', 'receipt.json'),
                          ('events', 'events.jsonl'), ('runtime', 'runtime.jsonl')]:
            assert a[key] == digest(path / file)
        e = load(path / 'episode.json')
        assert e['slot'] == i and e['episode'] == a['episode'] and e['pid'] == u['pid']
        assert (e['checkpoint'], e['model']) == (b['state'], b['policy'])
        assert (e['seed'], e['start'], e['stride']) == (110, 229, 2)
        assert u['status'] == 'PASS' and e['verdict']['complete']
        assert load(path / 'finish.json')['deleted'] and u['clean'] <= u['accepted'] <= s['end']
        raw = (path / 'events.jsonl').read_bytes().splitlines()
        n = 0
        for k, q in enumerate(e['requests']):
            assert q['consumed'] and q['counter'] == 229 + 2*k + i
            lines = q['lines']
            assert 0 < lines['reservation'] < lines['proposal'] < lines['choice'] <= len(raw)
            for name in ('reservation', 'proposal', 'choice'):
                ev = json.loads(raw[lines[name]-1])
                assert ev['kind'] == name and ev['data']['ticket'] == q['ticket']
                if name == 'reservation':
                    assert ev['data']['counter'] == q['counter']
                if name == 'proposal':
                    assert ev['data']['mask'] == q['mask']
            used.append(q['counter'])
            n += sum(q['mask']) > 1
        counts.append(len(e['requests']))
        multi.append(n)
        ticks.append(e['verdict']['ticks'])
    stop = 229 + 2*max(counts)
    assert ret['counts'] == counts and ret['multi'] == multi and ret['next'] == stop
    assert sorted(used) == ret['used'] and len(set(used)) == len(used)
    assert ret['skipped'] == sorted(set(range(229, stop)) - set(used))
    assert sum(ticks) == r['frames'] and sum(counts) == r['draws']
    start = min(u['prepared'] for u in r['units'])
    elapsed = s['end'] - start
    assert elapsed >= r['seconds'] and s['elapsed'] >= elapsed > 0
    intervals = [u['interval'] for u in r['units']]
    overlap = max(0, min(x['life_endpoint'] for x in intervals) - max(x['stage'] for x in intervals))
    assert overlap == r['advanceOverlap']
    return dict(schema='preparation-to-batch-acceptance/1', receipt=b['receipt'],
                start=start, end=s['end'], seconds=elapsed, earlierUnitSeconds=r['seconds'],
                batchLockSeconds=s['elapsed'], buildSeconds=r['buildSeconds'],
                buildPlusBatchSeconds=r['buildSeconds'] + s['elapsed'], accepted=len(ticks),
                gamesHour=len(ticks)*3600/elapsed, multi=multi, multiHour=sum(multi)*3600/elapsed,
                frames=ticks, framesSecond=sum(ticks)/elapsed, advanceOverlap=overlap,
                stagger=r['schedule']['delta'], unused=ret['skipped'], candidateNext=stop,
                trainingSeconds=None, reloadSeconds=None)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('run without -O')
    print(json.dumps(report(), sort_keys=True, separators=(',', ':'), allow_nan=False))
