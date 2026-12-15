"""Read-only diagnosis of an interrupted private pair. Never sign a training receipt."""
import hashlib
import json
from pathlib import Path
import sys


def require(value, why):
    if not value:
        raise ValueError(why)


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def diagnostic(root, pin):
    """Check the negative decision, released prefixes and process exits, not model quality."""
    pending = root / 'pending'
    require(sha(pending / 'request.json') == pin, 'request pin')
    req = read(pending / 'request.json')
    plan = read(pending / 'study.json')
    require(req['schema'] == 'endurance/1' and req['training'] is False
            and req['officialUpdates'] == 0 and plan['cap'] == req['cap']
            and req['study'] == sha(pending / 'study.json'), 'scope')
    for rel, digest in req['files'].items():
        require(not Path(rel).is_absolute() and '..' not in Path(rel).parts
                and sha(pending / rel) == digest, 'frozen file ' + rel)
    failed = read(root / 'failed.json')
    first = read(root / 'wave-a-b/first.json')
    require(not (root / 'complete.json').exists() and failed['admitted'] == 0
            and first['reason'] in failed['error'] and failed['request'] == pin
            and read(root / 'claim.json')['request'] == read(root / 'spent.json')['request'] == pin,
            'failure boundary')
    state, = (root / 'hot').glob('*/state.json')
    progress = read(state)
    require(progress['phase'] == 'FAILED', 'optimizer lock')
    previous, cursor = req['fork'], plan['cursor']
    for i, pair in enumerate(progress['history']):
        d = state.parent / ('batch-%05d' % (i + 1))
        require(pair['previous'] == previous and pair['start'] == cursor
                and pair['batch'] == 'pair-' + str(i) and pair['status'] == 'PASS', 'pair order')
        for member, key in [('window', 'window'), ('input', 'inputs'), ('metrics', 'metrics')]:
            require(sha(d / (member + '.json')) == pair[key], member)
        previous = sha(d / 'child.json')
        cursor += pair['draws'] + pair['retired']
        require(previous == pair['child']['state'] and cursor == pair['child']['cursor']
                and pair['child']['step'] == plan['step'] + i + 1, 'partial lineage')
    workers = {}
    for name in 'ab':
        p = root / 'output' / name
        freeze, observed, finish = (read(p / (k + '.json')) for k in ('freeze', 'observed', 'finish'))
        pid = observed['pid']
        require(sha(p / 'freeze.json') == req['table'][name]['freeze']
                and observed['gone'] and finish['deleted'] and finish['base'] == freeze['base']
                and finish['pid'] == pid == observed['waitPid'] == read(p / 'created.json')['pid']
                and finish['absent']['pid'] == 0, 'process cleanup')
        require(observed['samples'] and all(s['pid'] == pid and not s['ip'] and not s['children']
                for s in observed['samples']), 'process observations')
        files = {k: p / ('capture/' + k + '.jsonl') for k in ('events', 'runtime')}
        published = len(list(p.glob('release*.json')))
        for i in range(published):
            offer = p / ('gate%d.ready' % i)
            decision = p / ('decision%d.json' % i)
            ack = read(p / ('release%d.json' % i))
            meta = read(p / ('prefix%d.json' % i))
            gate = read(offer)
            require(ack['offer'] == meta['offer'] == sha(offer) and ack['record'] == sha(decision)
                    and meta['index'] == gate['index'] == i and gate['pid'] == meta['pid'] == pid
                    and gate['episode'] == req['table'][name]['keys'][i], 'release')
            for key, stream in files.items():
                with stream.open('rb') as src:
                    prefix = src.read(meta['delta'][key]['end'])
                require(len(prefix) == meta['delta'][key]['end'] and
                        hashlib.sha256(prefix).hexdigest() == meta[key] == gate[key], 'prefix')
        events = files['events']
        stop = read(p / 'stopped-prefix.json')
        require(sha(events) == stop['whole'], 'event tail')
        notes = []
        with events.open('rb') as src:
            for n, raw in enumerate(src, 1):
                if n > stop['completeLines']:
                    break
                event = json.loads(raw)
                kind, data = event['kind'], event['data']
                if kind in ('life_end', 'life_removed', 'fault', 'life_endpoint', 'life_identity_fault'):
                    note = dict(line=n, game=event['game'], kind=kind, frame=event['tick'])
                    if kind == 'life_identity_fault':
                        require(data['frame'] == event['tick'] and data['gone'] is True
                                and (data['live'] or data['occupied'] or data['listed']), 'identity witness')
                        note['identity'] = data
                    if 'key' in data:
                        note['key'] = data['key']
                    if kind == 'fault':
                        note['detailHash'] = data.get('detailHash')
                        # Match only literals in the frozen implementation, never infer which sub-check fired.
                        for file in (pending / 'projected').glob('*.cs'):
                            for line in file.read_text().splitlines():
                                for literal in line.split('"')[1::2]:
                                    if hashlib.sha256(literal.encode()).hexdigest() == note['detailHash']:
                                        note['detail'] = literal
                    notes.append(note)
        workers[name] = dict(pid=pid, released=published, exit=observed['exit'],
                             samples=len(observed['samples']), events=notes, fault=observed['fault'])
    return dict(schema='endurance-stop/1', status='STOP', request=pin, cap=req['cap'],
                officialUpdates=0, first=first, workers=workers, admitted=0, throughput=None,
                discardedUpdates=len(progress['history']))


if __name__ == '__main__':
    print(json.dumps(diagnostic(Path(sys.argv[1]), sys.argv[2]), sort_keys=True, separators=(',', ':')))
