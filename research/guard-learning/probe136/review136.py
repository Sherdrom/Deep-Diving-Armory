"""Read an already-stopped cold prefix. No dispatch, registration, live sampling or writes."""
import hashlib
import json
import os
import sys
from pathlib import Path

REQ='7f96043fdee34f7985ea4a5ff72b43d8d8a0b62f10c8fe2f2e5ffa7fb595c701'
GRANT='667eed4650e60133bb4d0b4dc4b2a8c7380f54e31f8f1a4d078fe40750e7e41a'
FREEZE='9e03e84f873b9ebe9b49ccb96f42d829accd7bdaa7da1436370ba1cbb9e32e2a'
TERMINAL='ad491947eb77ea3e4f56186ad798d2e2617c8206086a7d36993dc73bf54d7c78'
SPENT='8b8b54774bd27966da491b7ebbdd810defb98f444d695713f2dc958bf68e6d25'
CLEANUP='50f7454b9faf9428838a3a7e8b653b7060580bdf846e95686095c9140ddc1840'
GAME='p134-27255-01-N'
EXPIRES=1797277972
ISSUER='mcp:launch:65d424ad9f6fd82bf24d00c87d19c1c8ec658b2a2ea3f3dd0e953be842aa655c'


def readonly(event,args):
    if event.startswith(('subprocess.','socket.','os.exec','os.spawn','os.posix_spawn')) or event in (
            'os.system','os.kill','os.fork','os.mkdir','os.remove','os.rename','os.rmdir','os.chmod','os.truncate'
        ) or event=='ctypes.dlopen' and args[0] is not None or event=='open' and args[2] & (
            os.O_CREAT|os.O_TRUNC|os.O_APPEND|3):
        raise PermissionError('sealed review')


def need(ok,msg):
    if not ok:raise ValueError(msg)


def encode(o):return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def key(o):return sha(encode(o))
def pin(p):return sha(p.read_bytes())
def read(p):return json.loads(p.read_bytes())


def binding(t,external):
    d=t/'pending'
    p=t/'output/coldA'
    for n,h in [('pending/request.json',REQ),('pending/freeze.json',FREEZE),('output/terminal.json',TERMINAL),
                ('exclusive',SPENT),('spent.json',SPENT),('output/coldA/freeze.json',FREEZE)]:
        need(pin(t/n)==h,n)
    z=read(d/'freeze.json')
    q=read(d/'request.json')
    need(q['tuples']==[[z[k] if k!='freeze' else FREEZE for k in q['columns']]] and q['episode']==GAME and
         q['retries']==q['reuse']==q['updates']==0 and q['maximumBoots']==q['maximumGames']==1,'deployment')
    for f in d.rglob('*'):
        need(not f.is_symlink(),'symlink')
        if f.is_file() and f not in (d/'request.json',d/'freeze.json'):
            need(pin(f)==z['files'][str(f.relative_to(d))],'source '+f.name)
    for k in ('plan','jobs','permit','engine'):
        need(pin(p/(k+'.json'))==z[k],'staged '+k)
    for f in ('history/reference.json','source/route-v6.json'):need(pin(p/f)==z['files'][f],f)
    s=read(t/'spent.json')
    need((s['episode'],s['approval'],s['request'],s['freeze'])==(GAME,GRANT,REQ,FREEZE) and
         read(p/'claim.json')==dict(freeze=FREEZE,index=0,prior=[],request=REQ),'spent claim')
    if external:
        need(pin(external)==GRANT,'detached approval')
        g=read(external)
        need(encode(g)==external.read_bytes() and g==dict(schema='review-135/1',issuer=ISSUER,request=REQ,
             tuples=q['tuples'],batches=1,training=False,expiresUTC=EXPIRES),'review scope')
    m=read(p/'manifest.json')
    w=read(p/'observed.json')
    a=read(p/'intent.json')
    need(m['birth']==w['birth'] and 0<w['birth']<EXPIRES*10**6 and s['at']<=w['began']<w['started']
         and m['plan']==z['plan'] and m['entry']==z['entry']==a['entry'] and m['image']==z['image']
         and m['exe']==z['exe']==a['exe'] and m['parent']==w['owner']!=w['pid'] and
         m['nonce']==w['nonce'] and a['freeze']==FREEZE and not a['fixture'] and
         a['profile']==z['sandbox']['original'] and pin(d/'transport.sb')==z['sandbox']['transport'],'identity')
    return d,p,z,m,w


def cleanup(t,z,w):
    file=t/'cleanup.json'
    need(pin(file)==CLEANUP,'cleanup record')
    r=read(file)
    h=r['after']
    tree=r['private']
    out=t/'output'
    members={str(f.relative_to(out)):pin(f) for f in out.rglob('*') if f.is_file() and not f.is_symlink()}
    need(h==r['before'] and h['output']==key(members) and h['original']==key(z['base']) and
         h['approval']==GRANT and h['spent']==h['exclusive']==h['global']==SPENT and
         w['birth']*1000<r['startedNs']<=r['endedNs'] and r['pid']==w['waitPid'] and r['gone'] and
         r['runTreeAlreadyAbsent'] and r['removed']==['tree','bin'] and
         r['preserved']==['exclusive','output','pending','spent.json'] and
         tree['normalized']==z['inventory'] and tree['files']==z['inventory']['files'] and
         tree['raw']==z['rawTree'] and all(tree[k]==z[k] for k in ('entry','host','observer')),'cleanup')
    return CLEANUP


def monitor(p,z,m,w):
    import evidence as e,watch,verify115
    end=read(p.parent/'terminal.json')
    for name,h in end.items():
        if name.endswith('.json'):need(pin(p/name)==h,name)
    f=read(p/'finish.json')
    pid=m['pid']
    first=read(p/'first.json')
    need(end['status']=='STOP' and not end['authorized'] and not end['updates'] and end['request']==REQ and
         end['reason']=='active tables' and first==f['first'] and first['admitted']==0 and
         first['reason']==w['fault']=='ValueError: active tables' and first['game']==GAME and
         pid==w['pid']==w['waitPid']==f['pid']==first['pid']==end['recovery']['waitPid'] and
         w['gone'] and f['deleted'] and not w.get('storageFault') and w['after']['code']==f['absent']['code']==1
         and f['base']==z['base'] and f['trust']==z['base']['trust'] and key(f['base'])==end['recovery']['basis'],
         'recovery')
    logs=e.rows(p/'boundary.jsonl')
    spawn,*samples,wait,gone=logs
    need(spawn==dict(kind='spawn',data=dict(exe=m['exe'],pid=pid,started=w['started'])) and
         wait==dict(kind='wait',data=dict(pid=pid,exit=-9,elapsed=w['elapsed'])) and w['exit']==-9 and
         gone==dict(kind='gone',data=dict(pid=pid,gone=True)) and len(samples)==len(w['samples'])>0,'wait4')
    at=w['started']
    for row,s in zip(samples,w['samples']):
        need(row['kind']=='sample' and s==dict(row['data'],kind='live') and at<s['at']<first['at'],'sample')
        watch.live(s,pid,w['owner'],m['exe'],w['birth'])
        at=s['at']
    verify115.live(w['samples'][-1],w,m['exe'])
    err,sig=e.rows(p/'errors.jsonl')
    need(err['kind']=='first' and err['data']['detail']==w['fault'] and sig['kind']=='signal' and
         sig['data']['pid']==err['data']['pid']==pid and sig['data']['signal']=='KILL' and
         first['at']<=err['data']['time']<=sig['data']['time']<=w['reapedAt']<=f['at']<w['began']+600
         and 0<w['staged']<177 and w['started']+w['elapsed']<w['hard'] and w['reapedAt']<w['began']+565,
         'bounded signal')
    need([x['kind'] for x in e.rows(p/'handoff.jsonl')]==['challenge'] and not list(p.glob('release*.json'))
         and not (p/'result.json').exists() and w['ready'][0]==str(pid),'no release')
    r=e.resources(p,w,e.macos_pressure.PressureGuard())
    return dict(**r,pid=pid,waitExit=w['exit'],gone=True,deleted=True,ip=0,children=0,
                signal=sig['data']['signal'],wall=f['at']-w['began'],stage=w['staged'],samples=len(samples),
                recovery=f['at']-first['at'],fingerprints=key(f['base']))


def fields(d,data):
    catalog=read(d/'source/coverage.json')
    ledger=data['ledger']['fields']
    trace=data['trace']
    mapping={}
    groups=[]
    for search in trace['searches']:
        a=search['stats']
        name=a['group']
        groups.append(dict(group=name,accepted=len(a['accepted']),roots=a['roots'],nodes=a['nodes'],
             reads=a['reads'],cutoff=a['cutoff'],weak=a['weak'],excluded=a['excluded'],seconds=a['seconds']))
        need(not any(a[k] for k in ('errors','cutoff','skippedArrays','depthLimit','replayBudget')) and
             a['nodes']==a['cursor'] and a['seconds']<3 and a['maxDepth']<=56,'bounds')
        for root,c in zip(search['roots'],a['byRoot']):
            need(not c['pending'] and not c['discarded'] and c['stop']==('complete' if c['read'] else 'refused'),'cost')
            mapping[key(root)]=c
    need(len(ledger)==len(catalog)==len(mapping)==53 and data['proof']['planned']==data['proof']['bound']==53,'fields')
    report=[]
    for i,(x,y) in enumerate(zip(catalog,ledger)):
        anchor=x['anchor']
        if anchor:
            need(pin(d/'projected'/anchor['file'])==anchor['source'],'witness site')
        root=y['root']
        c=mapping[key(root)]
        h=data['proof']['instances'][root['instance']]
        need(y['module']==x['image']['mvid']==h['mvid'] and h['source']==x['image']['sha'] and
             h['context']==y['context'] and x['token'] in (None,y['token']) and
             root==dict(x['root'],instance=h['id']) and y['witness']==c['witness'],'declaration')
        report.append(dict(index=i,owner=root['owner'],field=root['field'],group=root['group'],
            module=y['module'],instance=h['id'],context=h['context'],basis=root['basis'],token=y['token'],
            runtimeToken=x['token'] is None,site=x['site'],anchor=anchor,stamp=y['witness'],read=c['read'],reason=c['reason'],
            nodes=c['nodes'],reads=c['reads'],end=c['stop']))
    total=lambda f:sum(bool(f(x)) for x in report)
    need(total(lambda x:x['basis']=='observed')==34 and total(lambda x:x['stamp'])==18 and
         total(lambda x:x['reason']=='no-cctor')==17 and total(lambda x:x['read'])==35 and
         total(lambda x:x['runtimeToken'])==total(lambda x:x['runtimeToken'] and x['read'])==17,'coverage')
    missing=[x for x in report if not x['read']]
    need(sum(x['site']=='DropScratch' for x in missing)==15 and
         {x['field'] for x in missing if x['site']!='DropScratch'}=={'upgradedSubs','TargetingRestrictions','ForceThalamus'}
         and not trace['proofs'],'gaps')
    return dict(fields=report,groups=groups,stamped=18,withoutInitializer=17,refused=len(missing),
                runtimeAnchors=17,cutoffs=0,firstStrongPath=None)


def inspect(t,external=None):
    d,p,z,m,w=binding(t,external)
    proof=cleanup(t,z,w)
    sys.path.insert(0,str(d/'source'))
    import evidence as e,audit122,decode,judge107,spec122
    need(not spec122.REVIEWED,'never register')
    safety=monitor(p,z,m,w)
    cap=p/'capture'
    ev=e.rows(cap/'events.jsonl')
    raw=e.rows(cap/'runtime.jsonl')
    expected=read(p/'gate0.ready')
    need(expected==dict(index=0,episode=GAME,pid=m['pid'],nonce=m['nonce'],events=pin(cap/'events.jsonl'),
         runtime=pin(cap/'runtime.jsonl')) and len(ev)==11068 and len(raw)==4300 and
         all(x['pid']==m['pid'] for x in ev) and ev[0]['kind']=='boot' and ev[0]['data']['entry']==z['entry']
         and not any(x['kind'] in ('ack','done','fault') for x in ev),'complete prefix')
    for channel in judge107.CHANNELS:
        f=cap/(channel+'.jsonl')
        need([x['data'] for x in raw if x['channel']==channel]==(e.rows(f) if f.exists() else []),'sidecar '+channel)
    names=[x['kind'] for x in ev]
    end=['isolated','clear_check','clear','retention_start','retention','round_end']
    need(names[-6:]==end and names.count('boot')==names.count('binding')==names.count('round_end')==1
         and names[11060]=='scratch' and ev[11060]['data']=={'skipped':True},'barrier')
    j,=read(p/'jobs.json')
    plan=read(p/'plan.json')
    job,=plan['jobs']
    start=names.index('binding')
    rec=decode.analyze(p,ev[start:],raw,plan,job,j,read(p/'permit.json'),False,m['exe'],ev[:start])
    need(rec['verdict']['ticks']==5400 and rec['samples']==181 and rec['trainingDraws']==rec['updates']==0
         and rec['stats']['new']==ev[-1]['data']['requests']==10 and not rec['trainable'],'round')
    before=read(p/'diagnosis-before-review.json')
    after=read(p/'stopped-prefix.json')
    trace,=e.classify(ev,read(d/'build.json'),False)
    need(before['diagnosis']==trace and after['diagnosis']==[trace] and not before['ack'] and
         before['offer']==pin(p/'gate0.ready') and before['owner']==key(m) and
         before['events']==expected['events']==after['whole'] and before['runtime']==expected['runtime']
         and before['length']==after['completeLines']==after['totalLines']==len(ev),'prefix integrity')
    dirty={}
    for i in (11063,11064):
        sample=ev[i-1]['data']
        need(before['activity'][i-11063]['state']==sample,'activity')
        try:audit122.empty(sample,False)
        except ValueError as ex:need(str(ex)=='active tables','wrong refusal')
        else:raise ValueError('empty tables')
        dirty[str(i)]={k:v for k,v in sample['counts'].items() if v}
        need(dirty[str(i)]==dict(session=1,events=24,unique=24,traitor=1),'active counters')
    diag=trace['diagnostic134']
    data=ev[-2]['data']
    need(diag['line']==11067 and diag['blocked'] and diag['retained']==6 and not diag['canReuse']
         and diag['alive']==diag['after']==[True]*6 and not diag['pathConfirmed'] and not diag['paths']
         and ev[-4]['data']['mem']['gen2']>=ev[11057]['data']['mem']['gen2']+2,'residual')
    result=fields(d,data)
    lines={k:names.index(k)+1 for k in ('life_end','life_removed','life_endpoint','scratch','unloaded',
                                             'isolated','clear_check','clear','retention_start','retention','round_end')}
    need(lines['life_endpoint']==rec['verdict']['line']+start==11057 and
         ev[-1]['data']['cursor']==ev[-1]['data']['updates']==0,'raw endpoint')
    return dict(schema='cold-stop/136',status='STOP',reason='active tables',episode=GAME,authorized=False,
        reuse=False,updates=0,starts=1,admitted=0,approvalDigest=GRANT,request=REQ,freeze=FREEZE,
        cleanup=proof,rawLines=lines,verdictLineOffset=start,targets=trace['targets'],seats=rec['seats'],
        trainable=False,trainingDraws=rec['trainingDraws'],
        process=safety,events=expected['events'],runtime=expected['runtime'],residual=same_targets(diag),
        active=dirty,diagnosticLine=11067,heapBefore=ev[11057]['data']['mem']['heap'],
        clear=ev[-4]['data'],post=data['mem'],seconds=data['seconds'],traceSeconds=data['trace']['seconds'],
        verdict=rec['verdict'],samples=rec['samples'],requests=rec['stats']['new'],clocks=rec['clocks'],**result)


def same_targets(x):
    return dict(before=x['alive'],after=x['after'],firstStrongPath=x['first'],canReuse=x['canReuse'])


if __name__=='__main__':
    sys.addaudithook(readonly)
    base=Path(sys.argv[1]).resolve()
    sys.stdout.buffer.write(encode(inspect(base,Path(sys.argv[2]) if len(sys.argv)>2 else None)))
