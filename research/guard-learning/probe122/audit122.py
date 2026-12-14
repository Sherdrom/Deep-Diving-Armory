"""Read the actual event order, including a same-call, same-frame expiration."""
import sys,json,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from spec122 import *
from journal import rows,guard
from decode import one, analyze

def historical(t):
    import copy
    p=t/'evidence'
    d=t/A/'native/N'
    ev,raw=rows(d/'events.jsonl'),rows(d/'runtime.jsonl')
    o=read(p/'history/plan121.json')
    j=o['jobs'][0]
    job=dict(o['scenario'],episode=j['episode'],build=DDA)
    def check_old():
        return analyze(p,ev,raw,o,j,job,None,False,one(ev,'boot')['exe'],[])['stats']['deadlines']
    deadlines=check_old()
    need([(x['enter'],x['frame'],x['seat']) for x in deadlines]==[(2236,449,'h1'),(2815,519,'h0')],'both original windows')
    bad={}
    for label in ('foreign-seat','reverse','duplicate','backfill','foreign-episode','bad-call','wrong-reason','wrong-seq','frame'):
        start=2235
        saved=raw[start:start+4]
        e,a,b,i=raw[start:start+4]=copy.deepcopy(saved)
        if label=='foreign-seat':a['data']['actor']='h0'
        if label=='reverse':a['channel'],b['channel']=b['channel'],a['channel']
        if label=='duplicate':b.update(channel='actions',data=a['data'])
        if label=='backfill':a['channel'],i['channel']=i['channel'],a['channel']
        if label=='foreign-episode':a['data']['episode']=GAMES[0]
        if label=='bad-call':e['data']['call']+=1
        if label=='wrong-reason':
            for x in (a['data'],b['data']['previous']):x['reason']='retry'
        if label=='wrong-seq':b['data']['previous']['seq']-=1
        if label=='frame':e['frame']-=1
        try:check_old()
        except (ValueError,RuntimeError,KeyError,TypeError,AssertionError) as err:bad[label]=str(err)
        else:raise ValueError('accepted '+label)
        raw[start:start+4]=saved
    return dict(rejected121=DENIAL,diagnosticOnly=True,windows=deadlines,negatives=bad)

import judge107

def frozen(p,test):
    plan,grant,jobs=check(p,test)
    f=p/('dry' if test else 'native')
    z=read(f/'freeze.json')
    b=read(p/'build.json')
    need(z['fixture'] is test and z['plan']==key(plan) and z['permit']==key(grant) and
        z['deployment']==key(jobs) and z['build']==key(b) and z['base']==b['base']==read(p/'source.json')['base']
        and z['entry']==(b['bcl']['Flow.dll'] if test else b['entry']) and
        b['engine']==pin(p/'engine.json') and b['dda']==read(p/'engine.json')[DDAFILE]==DDA and
        b['host']==read(p/'history/engine.json')['Probe']==read(p/'engine.json')['Probe'] and
        b['entry']==read(p/'engine.json')['Probe.dll'] and
        all(pin(p/'source'/k)==v for k,v in b['inherited'].items()),'freeze')
    need(all(pin(p/k)==v for k,v in z['files'].items()) and
         all('source/'+k in z['files'] for k in FILES) and
         all('history/'+k in z['files'] for k in ('plan121.json','denial121.json','diagnostic108.json')),'preseal files')
    if not test:
        need(pin(p/'dry/receipt.json')==read(p/'precheck.json')['dry'] and
            read(p/'precheck.json')['passed'] and z['permit']==PERMIT,'preflight')
    return z

def tail(folder,game,pid,fixture):
    ev,raw=[rows(folder/x) for x in ('events.jsonl','runtime.jsonl')]
    kinds=[e['kind'] for e in ev]
    need(kinds[0]=='boot' and kinds[-4:]==['ack','final_check','final','done'] and
         kinds.count('round_end')==kinds.count('ack')==kinds.count('clear')==2 and
         all(x['pid']==pid for x in ev) and 'fault' not in kinds and
         ev[kinds.index('binding')]['game']==game and one(ev,'boot').get('fixture',False) is fixture and
         raw[-1]['channel']=='positions' and not one(ev,'done')['authorized'] and not one(ev,'done')['updates'],'host tail')
    return dict(events=pin(folder/'events.jsonl'),runtime=pin(folder/'runtime.jsonl'),boot=one(ev,'boot')['entry'],
                rows=len(raw),done=len(ev),end=ev[-1]['tick'],cursor=0)

def empty(d,test):
    table=d['table']
    need(set(table)==set('n handles bindings counters labels'.split()) and
         [len(table[k]) for k in ('n','handles','bindings','counters','labels')]==[3,4,3,9,5] and
         not any(any(a) for a in table.values()),'bridge not empty')
    names='actors' if test else ('session world level started entities items characters subs bodies ways events unique buffered '
          'coroutines peer clients respawn traitor guards guardSession subscribed actors life rosterRefs lights smoke pickBodies distances mains patrolRecord previous errors')
    need(d['counts']==dict.fromkeys(names.split(),0),'active tables')

def inspect_round(p,ev,raw,pre,index,test,z):
    plan,r,jobs=check(p,test)
    j,job=plan['jobs'][index],jobs[index]
    episode=job['episode']
    stages=['binding']+([] if test else ['load','loaded'])+['graph','stage','life_start','life_endpoint','before_clear','drained']
    stages+=([] if test else ['scratch','unloaded'])+['isolated','clear_check','clear']+([] if test else ['scan'])+['round_end']
    need([e['kind'] for e in ev if e['kind'] in stages]==stages and ev[0]['tick']==0 and
         all(a['tick']<=b['tick'] for a,b in zip(ev,ev[1:])) and all(e['game']==episode for e in ev),'round scope')
    need(one(ev,'binding')==dict(index=index,episode=episode,job=key(j),deployment=key(job),permit=key(r),
          plan=key(plan),baseline=WEIGHTS,cursor=0,source='native-route-v6',authorized=False),'deployment')
    rec=analyze(p,ev,raw,plan,j,job,r,test,z['exe'],pre)
    n=rec['stats']['new']
    t=rec['verdict']['ticks']
    last=ev[-1]
    st=next(e for e in ev if e['kind']=='stage')
    need(last['tick']==t and 0<t<=5400 and last['worlds']==st['worlds']+t and
        last['data']==dict(index=index,episode=episode,requests=n,cursor=0,updates=0,authorized=False) and
        all(x['tick']==t for x in ev[ev.index(next(x for x in ev if x['kind']=='life_endpoint')):]),'clock and settlement')
    before=one(ev,'before_clear')
    dr=one(ev,'drained')
    need(before['table']['n'][0]==2 and before['table']['bindings']==dr['bindings']==[True]*3 and
         dr['n']==[0]*3 and dr['handles']==[False]*4 and dr['counters'][:4]==[t,t,0,len(raw)] and
         dr['counters'][5:]==[rec['seats'][s][k] for k in ('new','calls') for s in ('h0','h1')],'callback drain')
    for k in ('isolated','clear_check'):empty(one(ev,k),test)
    clear=one(ev,'clear')
    if test:
        need(len(rec['stats']['deadlines'])==2 and t==390 and n==4 and rec['deaths'][0]['key']['tick']==363,'BCL scenario')
    else:
        need(len(one(ev,'loaded')['old'])==6*index and st['data']['inactive']<=sum(one(ev,'loaded')['old'])
             and st['worlds']-ev[0]['worlds'] in range(180,537) and
             before['counts']['actors']==3 and before['counts']['session']==before['counts']['world']==1 and
             one(ev,'unloaded')['unsubscribed']==0 and len(clear['old'])==6*(index+1) and
             clear['seconds']>0 and clear['mem']['gen2']>=before['mem']['gen2']+2 and
             all(m[k]>0 for m in (clear['mem'],before['mem']) for k in ('heap','rss')),'collection boundary')
        rec['clocks'].update(cold=one(pre,'ready')['elapsed'] if index==0 else None,begin=ev[0]['wall'],
                             stage=st['wall'],setupFrames=st['worlds']-ev[0]['worlds'],terminalWorlds=last['worlds'])
        rec['scan']=one(ev,'scan')
        need(not rec['scan']['paths'] and rec['scan']['roots']>0,'traced strong reference')
        measured={e['kind']:e['wall'] for e in ev if e['kind'] in ('load','loaded','stage')}
        rec['clocks'].update(loadScene=measured['loaded']-measured['load'],setup=measured['stage']-measured['loaded'])
    rec.update(cleared=clear,pre=before,drained=dr)
    return rec

def tapes(p,d,test,w,z,count,complete):
    """Split strictly at committed round barriers. Never filter, renumber or sort raw rows."""
    ev,raw=[rows(d/x) for x in ('events.jsonl','runtime.jsonl')]
    eb,rb=[(d/x).read_bytes().splitlines(keepends=True) for x in ('events.jsonl','runtime.jsonl')]
    kinds=[x['kind'] for x in ev]
    need(all(e['pid']==w['pid'] for e in ev) and
        all(a['wall']<=b['wall'] and a['worlds']<=b['worlds'] for a,b in zip(ev,ev[1:])) and
        kinds[0]=='boot' and 'fault' not in kinds and one(ev,'boot')['entry']==z['entry']
        and one(ev,'boot').get('fixture',False) is test and kinds.count('binding')==count,'boot/id')
    plan,r,jobs=check(p,test)
    start=kinds.index('binding')
    pre=ev[:start]
    need(all(e['game']=='' and e['tick']==e['worlds']==0 for e in pre) and
         (len(pre)==1 if test else pre[-1]['kind']=='ready' and set(kinds[:start])=={'boot','hook','content','ready'}),'preamble')
    for k in judge107.CHANNELS:
        data=[x['data'] for x in raw if x['channel']==k]
        path=d/(k+'.jsonl')
        need(encode(data)==encode(rows(path) if path.exists() else []),'sidecar '+k)
    pos=0
    games=[]
    for i in range(count):
        job=jobs[i]
        a=kinds.index('round_end',start)+1
        b=next(k for k in range(pos,len(raw)) if raw[k]['channel']=='positions')+1
        part=ev[start:a]
        need(part[0]['kind']=='binding' and part[0]['worlds']==(ev[start-1]['worlds']) and
             read(d/(job['episode']+'.registration'))==dict(game=job['episode'],opening=job['opening'],geometry=job['geometry']),'registration')
        rec=inspect_round(p,part,raw[pos:b],pre,i,test,z)
        rec.update(offset=dict(events=start,runtime=pos))
        offer=dict(index=i,episode=job['episode'],pid=w['pid'],nonce=w['nonce'],events=sha(b''.join(eb[:a])),runtime=sha(b''.join(rb[:b])))
        games.append((rec,offer))
        start,pos=a,b
        if i<count-1 or complete:
            ack=ev[start]
            need(ack['kind']=='ack' and ack['game']==job['episode'] and ack['data']['index']==i and
                 0<=ack['data']['seconds']<25 and ack['worlds']==ev[a-1]['worlds'] and ack['tick']==ev[a-1]['tick'],'ack')
            label='between' if i==0 else 'final'
            need(kinds[start+1:start+3]==[label+'_check',label] and
                all((x['game'],x['tick'],x['worlds'])==(ack['game'],ack['tick'],ack['worlds']) for x in ev[start+1:start+3]),'isolation phases')
            empty(ev[start+1]['data'],test)
            old=ev[start+2]['data']['old']
            need(len(old)==len(rec['cleared']['old']) and all(not x or y for x,y in zip(old,rec['cleared']['old'])),'revived witness')
            start+=3
    if complete:
        need(count==2 and kinds[start:]==['done'] and ev[-1]['game']==jobs[1]['episode'] and
             one(ev,'done')['worlds']==ev[-1]['worlds']==ev[-2]['worlds'] and kinds.count('boot')==1,'batch tail')
        start+=1
    need(start==len(ev) and pos==len(raw),'trailing rows')
    return games,ev

def evidence(p,test):
    import verify115 as v
    z=frozen(p,test)
    f=p/('dry' if test else 'native')
    d=f/'batch'
    plan,r,jobs=check(p,test)
    i,w,finish=[read(d/(k+'.json')) for k in ('intent','watch','finish')]
    sb=(d/'policy.sb').read_text()
    restored=sb.replace('$HOME',str(Path.home()))
    need(all(s in restored for s in ('(deny network*)','(deny process-fork)','(deny process-exec)','(deny file-write*)',
         '(deny file-read*','/ResearchArchives','/evidence"','/tree"',f'(allow process-exec (literal "{z["exe"]}"))'))
         and '(allow network' not in sb and '(allow process-fork' not in sb and restored.count('(allow process-exec ')==1
         and sha(restored.encode())==i['profile']==z['sandbox'] and sha(sb.encode())==z['transport'],'sandbox')
    need(i['fixture'] is test and i['freeze']==key(z) and i['entry']==z['entry'] and i['exe']==z['exe']
        and i['job']==plan['jobs'][0] and i['deployment']==key(jobs) and
        read(f/'spent.json')==dict(freeze=key(z),plan=key(plan),permit=key(r),deployment=key(jobs)) and
        w['began']==i['began']<=w['started'] and w['limit']<=565,'identity')
    h=v.validate(d,w,i['job']['episode'],test)
    need(finish['pid']==w['pid'] and finish['deleted'] and finish['absent']['code']==1 and
        w['reapedAt']<=w['removedAt']<=finish['end']<=w['began']+600 and finish['baseline']==z['base']
        and w['trust']==(None if test else z['base']['trust']),'postflight')
    boundary=[dict(kind='spawn',data=dict(pid=w['pid'],exe=i['exe'],started=w['started']))]
    boundary.extend(dict(kind='sample',data={k:x for k,x in s.items() if k!='kind'}) for s in w['samples'])
    boundary.extend([dict(kind='wait',data=dict(pid=w['pid'],exit=0,elapsed=w['elapsed'])),dict(kind='gone',data=dict(pid=w['pid'],gone=True))])
    need(rows(d/'boundary.jsonl')==boundary and rows(d/'guard.jsonl')==[dict(kind='ready',data=w['ready']),
         dict(kind='staged',data=w['staged']),dict(kind='tail',data=dict(pid=w['pid'],wait=w['pid'],gone=True,fault=''))],'monitor')
    games,ev=tapes(p,d,test,w,z,2,True)
    offers=rows(d/'approvals.jsonl')
    acknowledgments=[x['data'] for x in ev if x['kind']=='ack']
    need(len(offers)==len(acknowledgments)==2,'repeated gate')
    summary=[]
    eligible=True
    for ix,(record,offer) in enumerate(games):
        item=offers[ix]['data']
        digest=pin(d/f'gate{ix}.ready')
        need(offers[ix]['kind']=='verified' and read(d/f'gate{ix}.ready')==offer==item['offer']
            and item['digest']==acknowledgments[ix]['offer']==digest and item['record']==key(record)
            and w['samples'][item['sample']-1]['at']==item['live'] and w['started']<item['begin']<=item['live']<=item['sent']<h['offered']
            and (ix==0 or offers[0]['data']['sent']<item['begin']),'gate proof')
        v.live(w['samples'][item['sample']-1],w,i['exe'])
        if (d/f'round{ix+1}.json').exists():need(pin(d/f'round{ix+1}.json')==key(record),'derived proof')
        retained=sum(record['cleared']['old'])
        eligible &= not retained
        summary.append(dict(index=ix,game=record['episode'],record=key(record),offset=record['offset'],
            tick=record['verdict']['ticks'],samples=record['samples'],deaths=len(record['deaths']),
            stats=record['stats'],seats=record['seats'],ids=record['opening']['ids'],
            executable=True,isolated=True,collected=None if test else not retained,
            weak=record['cleared']['old'],before=record['pre']['mem'],after=record['cleared']['mem'],
            timings=dict(**record['clocks'],verify=item['sent']-item['begin'],wait=acknowledgments[ix]['seconds'])))
    if not test:
        need(one(ev,'between_check')['global']<=one(ev,'final_check')['global']
            and len([x for x in ev if x['kind']=='stage'])==2,'global time')
        samples=[x['data']['global'] for x in ev if x['kind'] in ('load','stage','life_sample','isolated','clear_check','between_check','final_check')]
        need(all(a<=b for a,b in zip(samples,samples[1:])),'global clock')
        need(w['secondStaged']-offers[0]['data']['sent']<177 and w['secondStaged']>offers[0]['data']['sent'],'second deadline')
    gap=next(e['wall'] for e in ev if e['kind']=='binding' and e['game']==jobs[1]['episode'])-next(e['wall'] for e in ev if e['kind']=='life_endpoint')
    return dict(schema='resident-receipt/122',status='FIXTURE' if test else 'PASS' if eligible else 'PARTIAL',
        process=True,isolated=True,collectible=None if test else eligible,boot=1,starts=0 if test else 1,
        plan=key(plan),permit=key(r),freeze=key(z),entry=z['entry'],pid=w['pid'],handoff=h,episodes=summary,
        between=one(ev,'between'),final=one(ev,'final'),intervalEndToBinding=gap,peakRSS=w['maxRSSBytes'],
        fullWindow=finish['end']-i['began'],startToWait=w['elapsed'],recovery=finish['end']-w['reapedAt'],
        trainable=False,authorized=False,draws=0,updates=0),games

if __name__=='__main__':
    sys.addaudithook(guard)
    need(len(sys.argv)==2 and sys.argv[1] in ('dry','native'),'only inspect')
    p=HERE.parent
    receipt,games=evidence(p,sys.argv[1]=='dry')
    for ix,(record,_) in enumerate(games):
        need(pin(p/sys.argv[1]/'batch'/f'round{ix+1}.json')==key(record),'sealed round')
    sys.stdout.buffer.write(encode(receipt))
