"""Check the old refusal reasons, then test a *new* release's identity joins on immutable prefixes."""
import ctypes
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

FAILED = ('7f248b2661044b3afb1966fe390e9726983547e8dde2623d48718c548bf1a6a9',
          'ede13de19acdea535634ff60316016b1369138d3df4e5a9ade0ec43a927ff770')


def check(value,label):
    if not value:
        raise ValueError(label)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def sealed(t,pin):
    d=t/'pending'
    v=read(d/'request.json')
    check(t.resolve()==t and not any(p.is_symlink() for p in d.rglob('*')) and
          {str(p.relative_to(d)):sha(p.read_bytes()) for p in d.rglob('*') if p.is_file()}
          ==dict(v['files'],**{'request.json':pin}), 'reader or input drift')
    sys.path.insert(0,str(d/'source'))
    import journal
    sys.addaudithook(journal.guard)


def prior(t,pin):
    """No build substitution here. Replay only up to the recorded decision before the rejection."""
    sealed(t,pin)
    import boundary, journal, evalspec, life, decode, verify_gate
    b=t/'output/b'
    result,_=boundary.review(b,read(b/'manifest.json'),1,False,False)
    check(result==[read(b/'decision0.json')] and not (b/'release0.json').exists(),'prior outcome or ACK')
    stats={}
    for slot in 'ab':
        p=t/'output'/slot
        events=journal.rows(p/'capture/events.jsonl')
        raw=journal.rows(p/'capture/runtime.jsonl')
        events=events[next(i for i,x in enumerate(events) if x['kind']=='binding'):]
        docs=evalspec.worker(p)
        j=docs['plan']['jobs'][0]
        ids=decode.one(events,'stage')['ids']
        proof=life.inspect(events,j['episode'],events[0]['pid'],ids,decode.RULE)
        decode.endpoint(events,docs['jobs'][0],proof)
        domain,score=decode.score_check(decode.one(events,'graph'),ids,read(p/'source/route-v6.json'))
        journal.domain=domain
        journal.IDS=ids
        records, executions, summary=journal.runtime(j,raw,events,proof,evalspec.snapshot(p,j))
        for r in records:
            score(r)
        for item in executions:
            item['successor']=None  # no assessment of physical follow-through on a failed window
        part=verify_gate.reconstruct(p,j,events,raw,records,summary)
        stats[slot]=dict(checkedCalls=part['calls'],orders=part['ranks'],error=part['errors'])
    print(json.dumps(stats,sort_keys=True))


def candidate(t,pin,paths):
    sealed(t,pin)
    import evidence, reader134, protocol, boundary, journal, evalspec, intent_spec
    catalog=evalspec.load(t/'pending/source/coverage.json',intent_spec.ROOTS)
    build=read(t/'pending/build.json')
    intent_spec.check_roots(build,catalog)
    check(not (t/'spent.json').exists(), 'must be pre-launch')
    answer=[]
    for i,folder in enumerate(paths):
        old=read(folder/'pending/build.json')
        ev=journal.rows(folder/'output/b/capture/events.jsonl')
        episode=ev[-1]['game']
        captured=[e for e in ev if e['game']==episode]
        old_roots=read(folder/'pending/source/coverage.json')
        try:
            reader134.inspect134(captured,old_roots,episode,boundary.inspect)
        except ValueError as exc:
            check(str(exc)=='anchor','wrong legacy discrepancy')
        else:
            raise ValueError('legacy root accepted')
        diag=reader134.inspect134(captured,catalog,episode,boundary.inspect)
        check(not diag['blocked'] and len(diag['coverage'])==53 and not diag['authorized'],'context')
        if i==1:
            # This window already had the correct build.json. Use the complete native reader
            # with its actual probe identity and the new independent field catalog.
            check(build['metadata'][intent_spec.DDA]==old['metadata'][intent_spec.DDA], 'different host mod')
            item,=evidence.classify(ev,old,False)
            check(not item['diagnostic']['blocked'] and item['diagnostic']['coverage']==diag['coverage'],
                  'diagnostic path')
        answer.append(dict(fields=len(diag['coverage']),moduleFields=14,oldCatalog='anchor',
                           rawLedger=evalspec.key(diag['coverage']),admitted=0))
    print(json.dumps(dict(request=pin,catalog=intent_spec.ROOTS,joins=answer),sort_keys=True))


def main(t,pin,archives):
    check(len(archives)==2,'both regression cases required')
    def child(*args):
        return subprocess.check_output([sys.executable,'-I','-B','-S',*args],timeout=60)
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='intent-check-') as w:
        inputs=[]
        records=[]
        for i,(archive,h) in enumerate(zip(archives,FAILED)):
            check(sha(archive.read_bytes())==h, 'unrecognized stop package')
            x=Path(w)/str(i)
            with zipfile.ZipFile(archive) as z:
                z.extractall(x)
            d=x/'evidence'
            inputs.append(d/'run')
            refusal=child(d/'stop.py',d/'run')
            check(refusal==(d/'refusal.json').read_bytes(),'changed STOP')
            r=json.loads(refusal)
            records.append(dict(archive=h,original=r['status'],first=r['first'],
                                raw=json.loads(child(__file__,'prior',d/'run',r['request']))))
        report=json.loads(child(__file__,'candidate',t,pin,*inputs))
        print(json.dumps(dict(report,regressions=records,nativeStarts=0,updates=0,
                              purpose='compatibility only'),sort_keys=True))


if __name__=='__main__':
    mode,root,pin,*paths=sys.argv[1:]
    action=dict(run=main,prior=prior,candidate=candidate)[mode]
    args=[list(map(Path,paths))] if mode!='prior' else []
    action(Path(root),pin,*args)
