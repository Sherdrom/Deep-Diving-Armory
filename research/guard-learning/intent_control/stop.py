"""Reproduce the stale PE identity rejection on the sealed, cancelled pilot. Never sign a game."""
import ast
import ctypes
import hashlib
import json
from pathlib import Path
import sys

REJECTED = {
    'fb0a5f2cad30e22a539e563b0f3a99ab3df9c0b3a40377d52d5c5e132c5aa0da':
        ('36096bc14cfbf0467b14b715487fc9bc45b3b562ec4cda6cb129b6ac1df6e87c',
         'loaded PE DDA.EnemyAI.GuardSystem'),
    '451c57654dd14385a74b9cfc62351a6afbfbf47817a203ca8eda41bd8aa7e23f':
        ('d447ecffac626d0c6ef4722406efc439ea2dfb8626addec916d65ca38ccf9dba', 'anchor'),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def expect(ok, why):
    if not ok:
        raise ValueError(why)


def read(f):
    return json.loads(f.read_bytes())


def review(t):
    d = t/'pending'
    PIN = digest((d/'request.json').read_bytes())
    expect(PIN in REJECTED and t==t.resolve() and
           not any(x.is_symlink() for x in t.rglob('*')), 'source or link')
    GRANT, FIRST = REJECTED[PIN]
    v = read(d/'request.json')
    expect({str(x.relative_to(d)):digest(x.read_bytes()) for x in d.rglob('*') if x.is_file()}
           == dict(v['files'], **{'request.json':PIN}), 'pending')
    sys.path.insert(0, str(d/'source'))
    import journal
    sys.addaudithook(journal.guard)
    import evidence, verify, evalspec, intent_spec
    e = evalspec.load(d/'eval.json', v['evaluation'])
    consumed = verify.consumption(t, PIN, GRANT, v, e, evalspec)
    build = read(d/'build.json')
    planned = build['metadata'][intent_spec.DDA]
    installed = read(d/'engine.json')[intent_spec.DDA]
    first = read(t/'wave-a-b/first.json')
    failure = read(t/'failed.json')
    expect(first['slot']==1 and first['reason']=='ValueError: '+FIRST and
           failure['request']==PIN and failure['admitted']==0 and ast.literal_eval(failure['error'])==first
           and not (t/'summary.json').exists(), 'stop boundary')
    result = {}
    for lane in ('a','b'):
        folder = t/'output'/lane
        initial = read(folder/'first.json')
        pid = initial['pid']
        observed = read(folder/'observed.json')
        final = read(folder/'finish.json')
        freeze = read(folder/'freeze.json')
        expect(observed['gone'] and observed['exit']==-9 and
               observed['waitPid']==observed['pid']==final['pid']==pid and final['deleted']
               and final['base']==freeze['base'] and final['absent']['code']==1, 'retirement')
        boundary = journal.rows(folder/'boundary.jsonl')
        samples = [x['data'] for x in boundary if x['kind']=='sample']
        expect(samples and all(x['pid']==pid and x['ip']==x['children']==0 for x in samples)
               and boundary[-2]['kind']=='wait' and boundary[-2]['data']['exit']==-9
               and boundary[-1]==dict(kind='gone',data=dict(gone=True,pid=pid)), 'isolation')
        path = folder/'capture/events.jsonl'
        events = journal.rows(path)
        issue = read(folder/'stopped-prefix.json')
        expect(initial['admitted']==0 and initial['reason']==observed['fault']
               ==('ValueError: cancelled' if lane=='a' else first['reason'])
               and issue['whole']==digest(path.read_bytes()) and issue['completeLines']==len(events)
               and not list(folder.glob('release*')) and not (folder/'result.json').exists(), 'no ack')
        content, = [x['data'] for x in events if x['kind']=='content']
        actual, = [x for x in content['mods'] if x['path'].endswith('/'+intent_spec.DDA)]
        expect(installed==actual['sha']==intent_spec.LIVE, 'unexpected image')
        result[lane] = dict(pid=pid, observed=len(samples), returned=observed['exit'],
                            last=events[-1]['kind'], removed=True, journal=issue['whole'])
        if lane=='b':
            retention, = [x['data'] for x in events if x['kind']=='retention']
            instance, = [x for x in retention['proof']['instances']
                         if x['live'] and 'DDA.EnemyAI.GuardSystem' in x['active']]
            expect(instance['source']==installed and instance['name']==planned['name'], 'live module')
            if FIRST=='anchor':
                expect(instance['mvid']==planned['mvid'] and installed==planned['sha'], 'build')
                prior = read(d/'source/coverage.json')
                fields = retention['ledger']['fields']
                mismatches = [i for i,(x,y) in enumerate(zip(prior,fields))
                              if x['image']['mvid']!=y['module']]
                expect(len(prior)==len(fields)==53 and len(mismatches)==14 and
                       all(prior[i]['image']['sha']==intent_spec.BASELINE and
                           fields[i]['module']==instance['mvid'] for i in mismatches), 'catalog')
                result[lane]['staleCatalogIndexes'] = mismatches
            else:
                expect(planned['sha']==intent_spec.BASELINE and instance['mvid']!=planned['mvid'], 'build')
            try:
                evidence.classify(events, build, False)
            except ValueError as exc:
                expect(str(exc)==issue['detail']==FIRST, 'unexpected assertion')
            else:
                raise ValueError('missing failure')
    return dict(status='STOP', request=PIN, consumption=consumed, first=FIRST, admitted=0, processes=result,
                buildMetadata=planned, loaded=dict(sha=installed,mvid=instance['mvid']),
                authorization=False, training=False, updates=0, results=None)


if __name__=='__main__':
    print(json.dumps(review(Path(sys.argv[1])),sort_keys=True,separators=(',',':')))
