"""Offline verifier. Neither differentiates nor applies updates. External oracle is read here only."""
from pathlib import Path
import sys,os,math,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from whole import Anchor,read,encode,digest,sha,need,same,INPUT,SKIP,h
from checks import STATE,MODEL,FORK
import task


def delta(a,b,label):
    need(len(a)==len(b)==64,label+' width')
    for i,(x,y) in enumerate(zip(a,b)):
        need(h.real(x) and h.real(y) and abs(x-y)<=2e-12,f'{label}/{i}: {x} vs {y}')
    return max(abs(x-y) for x,y in zip(a,b))


def contributions(p,ref):
    old=read(p/'state.json')
    new=read(p/'primary/state.json')
    Anchor(STATE,MODEL,160).restore(old)
    Anchor(digest(new),new['policy'],179).restore(new)
    need(read(p/'finish110.json')['final']==STATE and new['step']==9 and
         new['previous']==STATE and new['model']['parent']==MODEL and
         same(new['model']['base'],old['model']['base']) and new['model']==read(p/'primary/model.json'),'lineage')
    settled=read(p/'candidate.json')
    need(same(settled['perEpisode'],read(p/'primary/perEpisode.json')) and
         same(settled['full'],read(p/'primary/full.json')),'batch identity')
    pred=read(p/'primary/terms.json')
    gold=read(ref/'components.json')
    need(len(pred)==len(gold)==19,'components')
    maximum=0.
    for i,(a,b) in enumerate(zip(pred,gold),160):
        need(a['counter']==b['counter']==i and a['binding']==b['binding'],'term '+str(i))
        maximum=max(maximum,delta(a['gradient'],b['logGradient'],'sample '+str(i)))
    gradient=read(ref/'independent.json')['full']['gradient']
    gradError=delta(settled['full']['gradient'],gradient,'full')
    inherited=[.5*v for v in old['velocity']]
    momentum=[.24*x for x in inherited]
    signal=[.24*g for g in gradient]
    movement=[x-y for x,y in zip(new['model']['theta'],old['model']['theta'])]
    ve=delta(new['velocity'],[u+v for u,v in zip(inherited,gradient)],'velocity')
    te=delta(movement,[u+v for u,v in zip(momentum,signal)],'theta difference')
    extra=[x-y for x,y in zip(movement,momentum)]
    delta(extra,signal,'non-momentum contribution')
    norm=lambda v: math.sqrt(math.fsum(x*x for x in v))
    need(min(norm(extra),norm(momentum),norm(signal))>2e-12,'signal absent')
    need(same(new['optimizer'],old['optimizer']) and len(gradient)==64,'optimizer')
    return dict(momentum=momentum,signal=signal,delta=movement,withoutMomentum=extra,signalL2=norm(signal),
        momentumL2=norm(momentum),changedBeyondMomentum=sum(abs(x)>2e-12 for x in extra),
        velocityError=ve,thetaError=te,componentError=maximum,gradientError=gradError)


def verify(p):
    for name,hsh in read(p/'freeze.json')['files'].items():need(sha((p/name).read_bytes())==hsh,name)
    need(not (p/'STOP.json').exists() and not (p/'FAILED').exists(),'stop')
    need(digest(read(p/'input.json'))==INPUT and digest(read(p/'tail.json'))==SKIP,'ledger')
    ref=p/'oracle'
    sys.path.insert(0,str(ref))
    import inspect112
    need(sha((ref/'receipt.json').read_bytes())=='fe0d3a2356fe78e95a65576241ee2ce6da14d2750a602ee97c31f946cfc47ad1','oracle')
    for k,v in read(ref/'receipt.json')['files'].items():
        need(sha((ref/k).read_bytes())==v,'oracle '+k)
    candidate=read(p/'candidate.json')
    for name in ('expected','independent'):
        diff=inspect112.first_difference(read(ref/(name+'.json')),candidate)
        need(diff is None,str(diff))
    report=contributions(p,ref)
    need(same(report,read(p/'contributions.json')),'contributions')
    for f in (p/'primary').iterdir():need(f.read_bytes()==(p/'replica'/f.name).read_bytes(),'determinism '+f.name)
    fork=read(p/'fork.json')
    skip=read(p/'skip/state.json')
    Anchor(FORK,MODEL,175).restore(fork)
    Anchor(digest(skip),MODEL,179).restore(skip)
    need(same(fork,dict(read(p/'state.json'),previous=STATE,cursor=175)) and
         same(skip,dict(fork,cursor=179,previous=FORK)) and same(skip['model'],read(p/'skip/model.json')) and
         same(read(p/'skip/full.json'),candidate['noSignal']) and
         same(read(p/'skip/terms.json'),read(p/'primary/terms.json')[-4:]) and
         same(read(p/'skip/perEpisode.json'),candidate['perEpisode'][-2:]),'skip state')
    need(read(p/'replay-rejected.json')==dict(reason='batch start',current=179,start=175),'replay')
    cp=read(p/'primary/state.json')
    reload=read(p/'reload.json')
    model=Anchor(reload['state'],reload['model'],179).restore(cp)
    errors={}
    need(reload['names']==list(task.CASES) and len(reload['requests'])==len(reload['responses'])==10,'C# count')
    for i,(name,req,out) in enumerate(zip(reload['names'],reload['requests'],reload['responses'])):
        need(req['counter']==10000+i,'probe namespace')
        task.bound(name,req,out,model,errors)
    need(len(read(p/'negatives.json'))==31 and len(read(p/'mutations.json'))==24,'negative tests')
    flow,zero=[read(p/(k+'.json')) for k in ('testflow','testzero')]
    need(flow['terminals']==zero['terminals']==1 and flow['draws']==10 and zero['draws']==0 and
         flow['scope']==zero['scope']=='decode-only','record decoding')
    sys.path.insert(0,str(p/'probe113'))
    from tests import check
    cases=read(p/'life/cases.json')
    need(sha((p/'life/events.jsonl').read_bytes())==cases['log'] and
         same(check(p/'life/events.jsonl'),cases['groups']) and len(cases['groups'])==16,'death evidence')
    return dict(status='PASS_SYNTHETIC_ONLY',nativeTraining=False,nativeStarts=0,freeze=sha((p/'freeze.json').read_bytes()),
        state=digest(cp),model=cp['policy'],candidate=digest(candidate),skip=digest(skip),cursor=cp['cursor'],
        updates=1,replica=1,skipTests=1,episodes=len(candidate['perEpisode']),draws=19,
        terms=sum(x['multi'] for x in candidate['perEpisode']),negatives=32,lifeCases=16,
        errors=errors,matrices=10,**{k:v for k,v in report.items() if not isinstance(v,list)})


def offline(name,args):
    if name.startswith(('socket.','subprocess.','ctypes.','os.exec','os.spawn','os.posix_spawn')) or name in (
        'os.system','os.fork','os.kill','os.mkdir','os.remove','os.rename','os.rmdir','os.chmod','os.truncate'
        ) or name=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_APPEND|3):
        raise RuntimeError('offline only')


if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    sys.addaudithook(offline)
    sys.stdout.buffer.write(encode(verify(Path.cwd())))
