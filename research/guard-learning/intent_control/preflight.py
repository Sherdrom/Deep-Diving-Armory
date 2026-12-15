"""Exercise the sealed gate reader on real C# calls without starting a game or consuming a permit."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile

G = Path(__file__).resolve().parents[1]


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(blob):
    return sha256(blob).hexdigest()


def fixture_records(raw):
    """Join the BCL stream to the same fields supplied by journal.runtime in the live reader.

    No physics is inferred from a BCL callback. Never return a real-world successor here.
    """
    records, executions, fresh = [], {}, None
    for line, row in enumerate(raw, 1):
        d, k = row['data'], row['channel']
        seat = d.get('seat', d.get('actor'))
        if k == 'route_inputs':
            need(fresh is None and sha(d['wire'].encode()) == d['binding'], 'wire')
            wire = json.loads(d['wire'])
            c = wire['context']
            rank = raw[line]['data']
            ticket = {key:c[key] for key in ('game','seat','frame','seq','call')}
            ticket['binding'] = d['binding']
            need(c['legal']==rank['legal']==[r['id'] for r in wire['packet']['rows']], 'legal')
            fresh = dict(c, input=line, rank=line+1, actual=rank['pick']['actual'], native=rank['original'],
                         previous=rank['previousSeq'], counter=2*len(records), ticket=ticket,
                         values=[r['values'] for r in wire['packet']['rows']])
            records.append(fresh)
        elif k == 'execution':
            ex = dict(open=line, callbacks=[], successor=None, received=None)
            executions[seat, d['seq']] = ex
            if fresh is not None:
                fresh['execution'] = ex
        elif k == 'before' and d['previous']:
            executions[seat, d['previous']['seq']]['received'] = line
        elif k == 'actions':
            executions[seat, d['seq']].update(close=line, end=d['end'], reason=d['reason'], outcome=d['outcome'])
        elif k == 'callback':
            executions[seat, d['seq']]['callbacks'].append(line)
        elif k == 'return' and fresh is not None:
            fresh['returned'] = line
            fresh = None
    need(fresh is None and all('close' in ex for ex in executions.values()), 'unclosed fixture')
    return records


def check(test, request, tmp):
    d = test/'pending'
    data = (d/'request.json').read_bytes()
    need(sha(data) == request and test.resolve()==test, 'request')
    v = json.loads(data)
    need(all(not f.is_symlink() for f in d.rglob('*')) and
         {str(f.relative_to(d)):sha(f.read_bytes()) for f in d.rglob('*') if f.is_file()}
         == dict(v['files'], **{'request.json':request}), 'sealed files')
    harness = runpy.run_path(str(G/'intent_gate/check.py'))
    sys.path.insert(0, str(d/'source'))
    import diagnostic
    import evalspec as spec
    import intent_spec as release
    import verify_gate as gate
    import head
    e = spec.load(d/'eval.json', v['evaluation'])
    diagnostic.check(test, v, e)
    meta = spec.load(d/'build.json')
    bad_images = 0
    for patch in (dict(sha=release.BASELINE),dict(mvid='9dea8929-1da1-4092-a88e-a6181eb81eac'),
                  dict(sha=release.BASELINE, mvid='9dea8929-1da1-4092-a88e-a6181eb81eac')):
        old = deepcopy(meta)
        old['metadata'][release.DDA].update(patch)
        try:
            release.check_image(old)
        except ValueError as exc:
            need('DDA metadata' in str(exc), 'wrong rejection')
            bad_images += 1
    need(bad_images==3, 'stale PE accepted')
    meta_reader=runpy.run_path(str(G/'intent_control/fieldmeta.py'))
    old=test.parent/'pending/source/coverage.json'
    actual=meta_reader['measure'](old,test/'tree',test/'tree'/release.DDA)
    observed=meta_reader['project'](old.read_bytes(),actual)
    need(observed==(d/'source/coverage.json').read_bytes(), 'static read coverage')
    negative = json.loads(observed)
    negative[5]['token']+=1
    for root_set, why in [(json.loads(old.read_bytes()),'clearance image'),(negative,'changed root')]:
        try:
            release.check_roots(meta, root_set)
        except ValueError as exc:
            need(why in str(exc), 'unexpected catalog failure')
        else:
            raise ValueError('stale or corrupt roots accepted')
    need(e['seeds']==[27255,27262] and e['study']['perRank']==1 and e['study']['age']==60, 'control')
    weights = spec.load(test/'output/a/packet0.json')
    low = json.loads(weights['weights'])
    high = gate.load((d/'intent.json').read_bytes(), gate.POLICY)
    need(sha(head.encode(high))==gate.POLICY and sha(head.encode(low))==weights['model'] and
         low['step']==219 and high['heads']['reconsider'][0]!=[0.]*17, 'weights')
    accept, absent = deepcopy(high), deepcopy(high)
    accept['heads']['reconsider'] = [[0.]*17]
    del absent['heads']['reconsider']
    models = dict(learned=high, accept=accept, absent=absent)
    cases = [('check_'+k, k, 'accept', 'active') for k in
             ('duo','expire','interrupt','late','arrive','forced','isolated','empty','noroom','death','zero')]
    cases += [('check_'+mode, 'duo', 'learned', mode) for mode in ('active','shadow')]
    cases += [('check_shadow_zero', 'duo', 'accept', 'shadow')]
    out = harness['exercise'](tmp, harness['original'](), cases, models, low, head.encode, True)
    totals = dict(cases=len(cases), calls=0, proposed=0, applied=0, changed=0, denied=0)
    errors, learn = [0.,0.], {}
    for game, layout, model, mode in cases:
        raw, rows, ev = [harness['load'](out/game, name) for name in ('runtime','intent','events')]
        records = fixture_records(raw)
        def domain(origin):
            return [] if origin==60 else [i for i in (10,20,30,40,50) if i!=origin]
        def replay(table):
            return gate.replay(game, mode, models[model], table, raw, records, ev, domain)
        got = replay(rows)
        errors = list(map(max, errors, got['errors']))
        totals['calls'] += got['calls']
        for choice in got['choices']:
            totals['proposed'] += choice['suggested']
            totals['applied'] += choice['applied']
            totals['changed'] += choice.get('changed', False)
            if choice['applied']:
                need(choice['callback'] and choice['close']>choice['callback'] and
                     choice['successor'] is choice['moved'] is None, 'fixture labelled as physics')
        if model=='learned':
            learn[mode] = [c['applied'] for c in got['choices']]
        if layout=='duo' and model=='accept' and mode=='active':
            idx = next(i for i, r in enumerate(rows) if r['applied'])
            for field, value in [('mode','shadow'),('actor',999),('activeSeq',0),('issued',None),
                                 ('rankBinding',''),('applied',False),('goal',999),('eligible',False),
                                 ('reason','used'),('selected',[0.]*6),('x',[0.]*16),('h',[0.]*16),
                                 ('logits',dict(rows[idx]['logits'],reconsider=-0.1))]:
                bad = deepcopy(rows)
                bad[idx][field] = value
                try:
                    replay(bad)
                except ValueError:
                    totals['denied'] += 1
                else:
                    raise AssertionError('accepted tampering '+field)
    need(totals['denied']==13 and totals['changed'] and learn['shadow'] and not any(learn['shadow']), 'coverage')
    return dict(request=request, study=e['study']['active'], totals=totals, errors=errors, peDenied=bad_images,
                roots=sha(observed), fields=sha(actual), rootDenials=2,
                learned=learn, model=gate.POLICY, lower=weights['model'], nativeStarts=0)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('test',type=Path)
    p.add_argument('pin')
    a=p.parse_args()
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='intent-reader-',dir='/private/tmp') as out:
        print(json.dumps(check(a.test, a.pin, Path(out)),sort_keys=True))
