"""Reproduce only this stopped engineering attempt. Never produce a game verdict."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import receipt as r
from boundary import require as check,verify_watch,classify
from decisions import receiver

def development_prefix(d,job,w):
    from harness import n8_intake as native
    from harness.experience import key
    ids=r.one(r.lines(d/'events.jsonl'),'stage')['ids']
    g=dict(version=native.SOURCE,source='native-development',pid=w['pid'],game=job['episode'],opening=job['opening'],
        geometry=job['geometry'],job=key(job),hunters=ids[:2],entrant=ids[2])
    native.bound(g,job,w['pid'])
    class NoVerdict(Exception):pass
    def raw():
        yield from r.lines(d/'runtime.jsonl')
        raise NoVerdict
    emitted=[]
    try:
        for item in receiver()(g,raw()):emitted.append(item)
    except NoVerdict:pass
    else:raise ValueError('unexpected end of decoder')
    check(not any(e['kind']=='verdict' for e in emitted),'no manufactured terminal')
    requests=[e for e in emitted if e['kind']=='request']
    starts=[e for e in emitted if e['kind']=='start']
    inputs=[e for e in emitted if e['kind']=='input']
    closed=[e for e in emitted if e['kind']=='close']
    check(len(requests)==178 and len(starts)==len(inputs)==len(closed)==4,'prefix callbacks')
    return key(emitted)

def audit(p):
    check(not any((p/k).exists() for k in ['freeze.json','plan.json','finish.json','receipt.json','27255','27262'])
          and sorted(d.name for d in p.glob('dev-*'))==['dev-1','dev-2'],'closed attempt')
    release=r.read(p/'release.json')
    check(release['qualification']=='engineering-only' and r.sha(p/'policy.json')==
        '3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754','policy identity')
    for path,h in release['files'].items():check(r.sha(p/path)==h,'release '+path)
    prior=r.read(p/'prior.json')
    check(prior['zip']==release['prior']=='1330f381e6bd5c2a1ba0e744c3909a02eab2d702df1c34ce11aa6331cf0c9e46' and
          prior['expected']=='ValueError: external watch' and prior['diagnosticMatch'],'108 retained')
    source=r.read(p/'source.json')
    check(source['reference']=='7758a1d96ab3b2c76c438a7a85108303ff2e1d855343757c4eb76036c0709825' and
          source['receipt']=='e70b64448810db1368cbe14ee10253f20adb3158d45b896c0e2252b5fe95c415','107')
    builds=r.read(p/'rebuild.json')
    check(len({v['root'] for v in builds})==3 and all(v['entry']==release['entry'] and
          v['dda']==source['dda'] for v in builds),'rebuild')
    fx=r.read(p/'fixtures.json')
    verify_watch(fx['normal'],'/bin/sleep')
    edge=fx['edge']
    check(edge['waitPid']==edge['sample']['pid'] and edge['gone'] and edge['exit']==0 and
          classify(edge['sample'],'/bin/sleep',True)=='exited','edge')
    for k in ('timeout','fault'):
        x=fx[k]
        check(x['fault'] and x['waitPid']==x['pid'] and x['exit']==-9 and x['gone'],'fault fixture')
    jobs=r.load(p)
    d=p/'dev-1'
    w=r.read(d/'watch.json')
    partial=r.review_job(p,d,jobs)
    check(partial==r.read(d/'receipt.json') and partial['states']['win'] is None and w['worlds']==283 and
          not partial['states']['terminal'] and partial['choices']['counts']['completeChain']==2,'development only')
    digest=development_prefix(d,r.read(d/'intent.json')['job'],w)
    d=p/'dev-2'
    intent=r.read(d/'intent.json')
    check(intent['dev'] and intent['job']==jobs[27262][0] and intent['policy']==r.sha(p/'policy.json') and
          intent['entry']==release['entry'] and intent['profile']==r.sha(d/'policy.sb') and
          '(deny network*)' in (d/'policy.sb').read_text() and '(deny process-fork)' in (d/'policy.sb').read_text(),'intent')
    failure=r.read(d/'failure.json')
    stop=r.read(p/'STOP')
    check(stop==dict(command='dev',error='PermissionError',reason='[Errno 1] Operation not permitted') and
          failure['operation']=='os.killpg(p.pid,signal.SIGKILL)' and
          all(failure[k] is None for k in ['firstWatchFault','waitPid','exit','worlds']) and
          not any((d/k).exists() for k in ['watch.json','events.jsonl','receipt.json']),'unknowns')
    check(r.read(d/'emergency.json')==dict(owned=[],remaining=[],directory=False),'emergency cleanup')
    after=r.read(p/'exit-review.json')
    check(len(after)==2 and all(not x['matches'] and x['handles']==x['sockets']==[1,0,0] and
          not any(x['copies']+x['formal']) for x in after),'postcheck')
    cleanup=r.read(p/'cleanup.json')
    check(cleanup['baseline']==source['base'] and cleanup['gone'] and cleanup['scratchRemoved'],'post cleanup')
    return dict(status='STOP',engineering=r.sha(p/'release.json'),policy=r.sha(p/'policy.json'),first=partial,
        prefix=digest,second=dict(seed=27262,reason=stop,watchFault=None,pid=None,worlds=None,wait4=None,exit=None),
        confirmedAbsentAfterwards=True,formalProcesses=0,completeGames=0,throughput=None,
        isolation='unverified',control='development-prefix-only',terminal='unobserved',trainable=False)

if __name__=='__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'python3 -I -B')
    sys.addaudithook(r.guard)
    print(json.dumps(audit(Path.cwd()),sort_keys=True,allow_nan=False))
