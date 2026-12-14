"""One offline preseal. No host constructor, approval production, process or live pressure read."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from seal135 import *
from types import SimpleNamespace
import launch135 as entry
import shutil


def guard(event,args):
    if event.startswith(('subprocess.','socket.','os.exec','os.posix_spawn','os.spawn')) or event in (
        'os.fork','os.system','os.kill') or event=='ctypes.dlopen' and args[0] is not None:
        raise PermissionError('no execution')


def preflight(t,d,trial):
    import control as c
    import audit122
    api=read(d/'build.json')
    facts={}
    def passed(k,v='ok'):
        need(k not in facts,'duplicate check')
        facts[k]=v
    def reject(k,fn,why):
        try:fn()
        except ValueError as e:
            need(str(e)==why,k+' wrong refusal '+str(e))
            passed(k,why)
        else:raise RuntimeError('accepted '+k)
    z,q=envelopes(d,t)
    need(not c.spec122.REVIEWED and c.spec122.EXPECTED==tuple(q['tuples'][0][1:4])
         and c.spec122.PROPOSAL==q['tuples'][0][0] and z['limits']==c.LIMITS,'registration')
    passed('registration')
    # All candidate authorizations are invalid by construction. No grant is written.
    try:external(t,q,'0'*64)
    except FileNotFoundError:passed('absent','FileNotFoundError')
    else:raise RuntimeError('unexpected authorization')
    old=dict(schema='review-131/1',issuer=ISSUER,request=key(q),tuples=q['tuples'],
             batches=1,training=False,expiresUTC=0)
    for k,bad in [('old-version',old),('content-only',dict(old,schema='review-135/1',expiresUTC=4102444800,
        tuples=[read(d/'content/request.json')['content']])),('expired',dict(old,schema='review-135/1')),
        ('other-request',dict(old,schema='review-135/1',expiresUTC=4102444800,request=REQUEST))]:
        reject(k,lambda:authorize(q,encode(bad),key(bad)),'external approval')
    reject('external-pin',lambda:authorize(q,b'{}','0'*64),'external digest')
    for name in ('spent.json','exclusive','unit-coldA','revoked','output'):
        stub=trial/('conflict-'+name)
        stub.mkdir()
        (stub/name).touch()
        reject('conflict-'+name,lambda:conflicts(stub),'spent, revoked or dirty')
    sim=trial/'claimed'/'t'
    sim.mkdir(parents=True)
    claim(sim).touch()
    reject('other-copy',lambda:conflicts(sim),'spent, revoked or dirty')
    actual=c.inventory(t/'tree')
    eng=read(d/'engine.json')
    inventory_check(actual,eng,z)
    passed('tree',dict(engine=len(eng),full=len(actual),raw=key(actual),normalized=z['inventory']))
    for name in ('Probe.dll','Probe','DedicatedServer.dll'):
        reject('swap-'+name,lambda:inventory_check(dict(actual,**{name:'0'*64}),eng,z),'engine inventory')
    outside=sorted(set(actual)-set(eng))[0]
    reject('out-of-engine',lambda:inventory_check(dict(actual,**{outside:'0'*64}),eng,z),'exact tree')
    reject('normalized',lambda:inventory_check(actual,eng,dict(z,inventory={'files':4391})),'normalized tree')
    need(z['sandbox']['transport']!=z['sandbox']['original'] and
         z['sandbox']['original']==sha((d/'transport.sb').read_text().replace('$HOME',str(Path.home())).encode()),
         'restored sandbox')
    passed('two-layer-sandbox',z['sandbox'])
    def barrier(k,mode,dirty=False,fault=None):
        # Use only the frozen 134 BCL lines, without manufacturing native identities.
        # Call the actual checkpoint method without constructing a child or an inspector.
        w=trial/k
        p=w/'out'
        p.mkdir(parents=True)
        cwd=w/'game'
        cwd.mkdir()
        cap=w/'capture'
        cap.mkdir()
        ev=c.rows(t/'input/evidence'/(mode+'.jsonl'))[:-1]
        game=ev[0]['game']
        need(game=='fixture-'+mode,'BCL only')
        put(p/'jobs.json',[dict(episode=game)])
        table={n:[0]*v for n,v in zip(('n','handles','bindings','counters','labels'),(3,4,3,9,5))}
        activity=[dict(ev[0],kind=kind,data=dict(table=table,counts=dict(actors=int(dirty))))
                  for kind in ('isolated','clear_check')]
        full=activity+ev
        if fault=='edge':full[-2]['data']['trace']['proofs'][0]['edges'][0]['field']=None
        (cap/'events.jsonl').write_bytes(b''.join(map(encode,full)))
        (cap/'runtime.jsonl').write_bytes(encode(dict(synthetic=True)))
        meta=dict(pid=134,nonce='x'*64)
        offer=dict(meta,index=0,episode=game,events=pin(cap/'events.jsonl'),runtime=pin(cap/'runtime.jsonl'))
        if fault=='nonce':offer['nonce']='y'*64
        if fault=='stream':offer['runtime']='f'*64
        put(cwd/'gate0.ready',offer)
        stage=[]
        def original():
            need((p/'diagnosis-before-review.json').is_file(),'diagnosis not durable')
            stage.append('old-reader')
            for a in activity:audit122.empty(a['data'],True)
            return []
        def verify(*args):
            return entry.before_review(p,meta,game,api,original,True)
        mock=SimpleNamespace(admitted=[],test=True,jobs=[{}],w=w,verify=verify)
        try:c.Host.checkpoint(mock,cwd,p,{},True,None)
        except ValueError as ex:reason=str(ex)
        else:raise RuntimeError('acknowledged')
        need(not any((cwd/f'gate0.{n}').exists() for n in ('accept','ack')) and not (p/'release0.json').exists(),'ACK')
        record=p/'diagnosis-before-review.json'
        summary=dict(reason=reason,ack=False,oldReader=bool(stage))
        if fault in ('nonce','stream'):
            need(not stage and not record.exists() and reason=='unbound or premature prefix','bad offer')
        elif fault=='edge':
            need(not stage and read(record)['failure']['detail']=='root edge','broken evidence')
        else:
            saved=read(record)
            obs=saved['diagnosis']['diagnostic134']
            need(stage==['old-reader'] and len(saved['activity'])==2 and
                 obs['pathConfirmed']==(mode=='strong') and not obs['canReuse'] and
                 obs['retained']==int(mode!='empty') and
                 reason==('active tables' if dirty else 'retention or incomplete'),'rejection order')
            summary.update(retained=obs['retained'],confirmed=obs['confirmed'],after=sum(obs['after']),
                           proof=[x['reason'] for x in obs['paths']])
            if mode=='cut':need(summary['proof']==['changed-reference'] and not summary['after'],'cut')
        passed(k,summary)
    barrier('dirty-plus-path','strong',True)
    barrier('dirty-empty','empty',True)
    barrier('retained','strong')
    barrier('cut','cut')
    barrier('unresolved','shadow')
    barrier('broken-edge','cut',fault='edge')
    barrier('nonce','empty',fault='nonce')
    barrier('stream','empty',fault='stream')
    # Exercise the inherited torn-prefix saver independently of the gate.
    p=trial/'torn'
    (p/'capture').mkdir(parents=True)
    raw=(t/'input/evidence/strong.jsonl').read_bytes()
    (p/'capture/events.jsonl').write_bytes(raw+b'{"partial"')
    c.Host.snapshot_failure(SimpleNamespace(first={'reason':'test'},p=p,d=d,test=True))
    x=read(p/'stopped-prefix.json')
    need(x['completeLines']==5 and x['totalLines']==6 and x['diagnosis'][0]['diagnostic134']['confirmed']==1,'torn')
    passed('torn',dict(whole=x['whole'],complete=x['completeLines'],total=x['totalLines']))
    need(len(facts)<=30,'check budget')
    return dict(count=len(facts)+2,cases=facts,finalChecks=['live private identity','actual admit without approval'],
                fixtureOnly=True,signed=False,starts=0)


def package(t):
    unused(t)
    d=t/'pending'
    trial=t/'exercise'
    trial.mkdir()
    control_inputs(d)
    code=d/'code'
    code.mkdir()
    for f in Path(__file__).resolve().parent.iterdir():
        need(f.is_file() and f.suffix in ('.py','.md','.sh') and f.read_bytes().rstrip()+b'\n'==f.read_bytes(),'source file')
        if f.suffix=='.py':compile(f.read_bytes(),f.name,'exec')
        shutil.copyfile(f,code/f.name)
    shutil.copyfile(code/'verify.sh',d/'verify.sh')
    sys.path.insert(0,str(d/'source'))
    text,hashes=sandbox(t)
    (d/'transport.sb').write_text(text)
    put(d/'policy.json',hashes)
    put(d/'preflight.json',preflight(t,d,trial))
    z,q=envelopes(d,t)
    put(d/'freeze.json',z)
    put(d/'request.json',q)
    receipt=report(d,key(q),True)
    try:entry.admit(d,key(q),'0'*64)
    except FileNotFoundError as e:need(Path(e.filename)==approval(t),'unexpected missing file')
    else:raise RuntimeError('unauthorized admit')
    put(d/'receipt.json',receipt)
    (d/'SHA256SUMS').write_text(''.join(pin(f)+'  '+str(f.relative_to(d))+'\n' for f in sorted(d.rglob('*')) if f.is_file()))
    print(encode(receipt).decode())


if __name__=='__main__':
    os.umask(0o077)
    t=Path(sys.argv[1])
    private(t)
    sys.addaudithook(guard)
    try:package(t)
    except BaseException as exc:
        if not exists(t/'first.json'):
            put(t/'first.json',dict(stage='preflight',kind=type(exc).__name__,detail=str(exc)[:300]))
        raise
