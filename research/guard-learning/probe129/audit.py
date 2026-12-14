"""Strictly read-only archive verifier, including the actual pair reader and C# request streams."""
import ctypes  # watch.py imports the stdlib. Initialize it before refusing all subsequent dlopen calls.
import os
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import bridge as b
import resume


def deny(event,args):
    if event.startswith(('os.fork','os.exec','os.spawn','os.posix_spawn','subprocess.','socket.','ctypes.')) or event in (
        'os.system','os.kill','os.mkdir','os.remove','os.rename','os.rmdir','os.chmod','os.truncate'
    ) or event=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|3):
        raise RuntimeError('offline read-only')


def verify_batch(base,root,p,index):
    s=p/'source'
    f=p/'dry'
    review=b.get(root/f'review{index}.json')
    b.need(review['request']==b.get(root/f'request{index}.json'),'external input')
    tree,o=resume.checked(root/'store',review,b.key(review))
    expected=resume.render(base,review,tree)
    b.need(all((p/name).read_bytes()==data for name,data in expected.items()),'assembly bytes')
    b.need({x.name for x in s.iterdir()}=={k[7:] for k in expected if k.startswith('source/')},'source set')
    b.need(not (p/'native').exists() and b'#error' in (s/'NativeTrust.cs').read_bytes(),'no production')
    z=b.get(f/'freeze.json')
    b.need(z['review']==b.key(review) and z['fixture'] is True and b.get(f/'plan.json')==o,'deployment')
    w=root/'witness'/p.name
    b.need(b.sha((w/'Harness.cs').read_bytes())==z['harness'], 'fixture identity')
    for kind,value in [('batch',o['batch']),('parent',o['state']),* [('slot',j['episode']) for j in o['jobs']]]:
        marker=w/('dda-striped-'+kind+'-'+b.key(value))
        b.need(b.get(marker)==dict(plan=b.key(o),batch=o['batch'],state=o['state'],jobs=list(map(b.key,o['jobs']))),'lock')
    cert=b.source(lambda k:(f/k).read_bytes(),tree['links'][-1]['state'],tree,b.key(z),True)
    original=sys.path[:]
    sys.path.insert(0,str(s))
    try:
        import unit124 as unit
        import export
        import spec128 as spec
        b.need(Path(spec.__file__).parent==s and spec.REVIEW==review,'reader')
        slots=[]
        for i,k in enumerate(b.KEYS):
            d=f/k
            receipt=b.get(d/'receipt.json')
            job=o['jobs'][i]
            nonce=b.key([job['episode'],b.key(z)])
            child=dict(pid=receipt['pid'],nonce=nonce)
            games,ev=unit.tapes(p,d,True,child,z['slots'][i],1,True)
            rec,offer=games[0]
            unit.tail(d,job['episode'],child['pid'],True)
            offered=(w/(k+'.ready')).read_bytes()
            b.need(b.raw(offered)==offer and b.sha(offered)==receipt['gate']==(w/(k+'.ack')).read_text(),'gate offer')
            b.need(b.get(d/'finish.json')==dict(harnessOnly=True,exit=0,pid=child['pid']) and
                   ev[0]['data']['harnessOnly'] and b.key(rec)==receipt['checked'] and
                   b.encode(rec)==(d/'round1.json').read_bytes() and
                   next(x for x in ev if x['kind']=='ack')['data']['offer']==receipt['gate'], 'exit or receipt')
            doc=export.episode(d,rec,True)
            b.need(b.encode(doc)==(d/'episode.json').read_bytes() and doc['pid']==offer['pid'],'episode')
            slots.append(dict(pid=doc['pid'],slot=i,episode=doc['episode'],counters=[q['counter'] for q in doc['requests']],
                              error=rec['error'],cache=rec['stats']['cache'],issued=rec['stats']['freshIssued'],
                              terminal=rec['verdict']['ticks'],deaths=len(rec['deaths']),receipt=b.key(receipt)))
        r=b.get(f/'receipt.json')
        b.need(b.encode(export.bind(p,True,r))==(f/'bindings.json').read_bytes(),'binding recomputation')
        return dict(step=o['step'],scope=o['scope'],batch=o['batch'],review=b.key(review),plan=b.key(o),
                    depth=o['depth'],state=o['state'],policy=o['model'],start=o['cursor'],next=cert['next'],
                    receipts=slots,signature=cert['signed'],receipt=cert['receipt'])
    finally:
        sys.path[:]=original
        for name,m in list(sys.modules.items()):
            if Path(getattr(m,'__file__',None) or '.').parent==s:
                del sys.modules[name]


def asymmetric(root,tree):
    a=b.get(root/'126/batch.json')
    fixture=b.get(root/'126/synthetic.json')
    b.need(b.key(a)==fixture['batch']=='ff31623843b3bc95807b963bae5ab95fd0f701e7f94f906311048a4e83abd97f'
           and b.key(fixture)=='1b0075dbefaffb7aec4bd6a32b33a26d6b7ef0686030d2fc98275636c2a339d9'
           and not fixture['native'] and not fixture['authorized'],'126 public example')
    cp=fixture['checkpoint']
    s=dict(kind='fixture',counts=a['counts'],draws=len(a['used']),retired=a['skipped'],start=a['start'],
           next=a['next'],state=b.ROOT,policy=b.POLICY)
    pins=dict(state=b.key(cp),model=b.key(cp['model']),proof=b.key(fixture),receipt=b.key(a))
    b.edge(tree['links'][-1]['state'],s,cp,cp['model'],b.key(fixture),pins)
    return {k:a[k] for k in ('counts','start','next','skipped')}


def audit(root):
    sys.addaudithook(deny)
    blobs,tree=b.base(root/'store')
    original=b.source(lambda k:blobs['native/'+k],tree['links'][-1]['state'],tree,b.BASE,False)
    b.need(original==b.get(root/'root.json') and original['signed']==b.FIRST,'128')
    asym=asymmetric(root,tree)
    a,c=[verify_batch(blobs,root,root/k,i) for i,k in enumerate(('first','second'),1)]
    b.need(c['start']==a['next'] and c['step']==a['step']+1 and c['depth']==a['depth']+1 and
           len({x['pid'] for j in (a,c) for x in j['receipts']})==4,'continuation')
    second=b.get(root/'review2.json')['hops'][-1]
    b.need(second['source']['signed']==a['signature'] and second['source']['receipt']==a['receipt']
           and second['update']['previous']==a['state'],'source continuity')
    pressure=b.get(root/'pressure.json')
    b.need(pressure['passed'] and pressure['cases']==23 and pressure['liveReadings']==0 and
           pressure['guard']==b.GUARD and pressure['code']==b.key(b.get(root/'first/recipe.json')['inputs']),'guards')
    return dict(schema='offline-pair-continuation/1',status='OFFLINE_PASS',root=original,asymmetric126=asym,
                batches=[a,c],negative=b.get(root/'negative.json'),pressureChecks=pressure['cases'],
                code=resume.code(),authorized=False,updates=0,engineStarts=0,realDraws=0)


if __name__=='__main__':
    sys.stdout.buffer.write(b.encode(audit(Path.cwd())))
