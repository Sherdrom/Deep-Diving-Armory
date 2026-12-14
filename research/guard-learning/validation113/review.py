"""Independent reverse recursion. Reads old endpoint claims only after sealing its own result."""
import ast
import itertools
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import (VERSION,BASE107,PIN107,PACKS,FILES,HERE,Bundle,need,sha,strict,
                      encode,digest,store)
from cases import CASES,EXPECTED_LATCH


def original_predicate():
    # Exact frozen function, executed ONLY on complete abstract states.
    b=Bundle(107)
    raw=b.raw(BASE107+'raid_wire.py')
    need(sha(raw)==PIN107,'original judge')
    helper=b.raw(BASE107+'experience.py')
    need(sha(helper)=='057596e9be112850157ee84ee531097a34119e3a4f293767dca82f83b91e22de','helper')
    scope={'__builtins__':{'type':type,'bool':bool,'set':set,'len':len,'str':str,
                           'all':all,'ValueError':ValueError}}
    for name,code in [('check',helper),('verdict',raw)]:
        fn,=[x for x in ast.parse(code).body if isinstance(x,ast.FunctionDef) and x.name==name]
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'frozen107/'+name,'exec'),scope)
    return scope['verdict']


def complete_outcome(judge,row):
    tick,left,right,d,u,by=row
    w,end=judge({'1':{'dead':left},'2':{'dead':right},
        '3':{'dead':d,'down':u,'lastattacker':2 if by else 0}},[1,2,3],tick)
    return 'W' if w else 'L' if end else 'C'


def lookup():
    judge=original_predicate()
    # The projection of 64 complete rows onto 144 partial cells.
    # Unknown markers denote sets, never materialized character states.
    grid={}
    for a,b,d,u,by,last in itertools.product((False,True),repeat=6):
        tick=5400 if last else 30
        value=complete_outcome(judge,[tick,a,b,d,u,by])
        for h0 in (a,None):
            for h1 in (b,None):
                grid.setdefault((tick,h0,h1,d,u,by),set()).add(value)
    need(len(grid)==144,'grid')
    return grid


def reverse(samples,grid,stop_flags=False):
    # Continuation preserves every possible future endpoint. A terminal edge
    # replaces that suffix. No dominance assumption for different stop ticks.
    possibles=['OPEN']
    for t,h,k,d,u,by in reversed(samples):
        actions=grid[(5400 if t==5400 else 30,h,k,d,u,by)]
        if stop_flags and 'L' in actions and 'C' in actions:
            actions={'L'}
        possibles=[str(t)+q for q in ('W','L') if q in actions]+(possibles if 'C' in actions else [])
    return possibles


def qualify(rows,chain):
    absent=False
    for side in [1,2]:
        values=[r[side] for r in rows]
        if None in values:
            absent=True
            idx=values.index(None)
            if True not in values[:idx]:return 'NO_PRIOR_DEATH'
            if any(x is not None for x in values[idx:]):return 'REAPPEARANCE'
        if True in values and False in values[values.index(True):]:
            return 'REVIVAL'
    if absent and not chain:return 'NO_REMOVAL_CHAIN'
    return None


def check_rows(rows,grid,chain,eligible):
    out=reverse(rows,grid)
    failure=qualify(rows,chain)
    absent=any(None in r[1:3] for r in rows)
    label=failure or ('AMBIGUOUS' if len(out)>1 else 'UNFINISHED' if out==['OPEN'] else
                      'ROBUST' if absent else 'FULL')
    latch=reverse(rows,grid,True)[0] if eligible and absent and not failure else None
    return dict(possible=out,classification=label,unique=len(out)==1 and out!=['OPEN'],
                conditionalNoRespawn=latch)


def fixture_vectors(grid):
    answers=[]
    for name,items,settings,expected,status in CASES:
        invalid=None
        rows=[[0,False,False,False,False,False]]
        for t,a,b,e in items:
            if not settings.get('identity',True):invalid='IDENTITY'
            elif t-rows[-1][0]!=30 and settings.get('span')!=t:invalid='CLOCK_GAP'
            elif e=='?':invalid='ENTRANT_MISSING'
            if invalid:break
            hunters=[None if x=='x' else x=='d' for x in (a,b)]
            rows.append([t,*hunters,e in ('d','k'),e in ('u','w'),e in ('k','w')])
        if invalid:
            value=dict(possible=None,unique=None,classification=invalid,conditionalNoRespawn=None)
        else:
            value=check_rows(rows,grid,not settings.get('noChain'),not settings.get('respawn'))
        answers.append(dict(name=name,**value))
    return answers


def poll_control(b,j):
    name=j['episode']
    g=b.get(name+'/registration.json')
    ids=g['hunters']+[g['entrant']]
    need(g['game']==name and g['job']==digest(j) and len(set(ids))==3,'identity')
    samples=[]
    for i,line in enumerate(b.raw(name+'/polls.jsonl').splitlines()):
        p=strict(line)
        need(p['ticks']==30*i and abs(p['seconds']-.5*i)<.015 and p['pid']==g['pid']
             and p['episode']==name and set(p['states'])==set(map(str,ids)),'polls')
        a,k,e=[p['states'][str(v)] for v in ids]
        need(all(s['removed'] is False and type(s['dead'])==bool for s in [a,k,e]),'107 full control')
        samples.append([i*30,a['dead'],k['dead'],e['dead'],e['down'],e['lastattacker'] in ids[:2]])
    return samples,dict(binding=digest(g),motion=0,events=[])


def direct(b,j):
    # Read the second observation channel, not the primary DDARAID decoder.
    lines=list(b.stream(j))
    stage,=[e for _,e in lines if e['kind']=='stage']
    pid=stage['pid']
    ids=stage['data']['ids']
    need(len(set(ids))==3 and b.get(b.folder+'watch.json')['pid']==pid and
         [int(x['id']) for x in stage['data']['profile']]==ids,'stage')
    events=[]
    history=[]
    samples=[]
    for ln,x in lines:
        d=x['data']
        k=x['kind']
        t=x['tick']
        need(x['pid']==pid,'pid drift')
        if k in ['sample','motion']:
            a=d['positions']
            need(len(a)==3 and all(v is None or v['id']==ids[i] for i,v in enumerate(a)),'slot identity')
            need(x['worlds']-stage['worlds']==t,'world step')
        if k=='motion':
            need(len(history)==t,'step gap')
            history.append((ln,a))
        if k in ('death','removed'):
            i=d['slot']
            need(i in range(3),'slot')
            if k=='death':
                need(d['same'] and d['state']['id']==ids[i] and d['state']['dead'] is True,'death')
            else:
                need(d['id']==ids[i] and t-1==d['lastTick'] and d['removed']
                     and not d['registered'] and not d['listed'] and d['prior']['id']==ids[i]
                     and d['prior']['dead'] and not d['prior']['removed']
                     and history[t-1][1][i]['hull']==d['prior']['hull'],'last state')
            events.append([k,ln,t,i])
        if k=='sample':
            need(len(samples)*30==t and a[2] and abs((d['round']-stage['data']['round'])*60-t)<.9,'time')
            if b.k==112:
                need(history[t][0]<ln and all((v is None and w is None) or
                     (v and w and w['dead']==v['dead'] and w['hull']==v['hull'])
                     for v,w in zip(a,history[t][1])),'frame evidence')
            samples.append([t,*(v['dead'] if v else None for v in a[:2]),a[2]['dead'],
                            a[2]['down'],a[2]['last'] in ids[:2]])
    if b.k==112:
        need(len(history)==samples[-1][0]+1,'step record')
        for i in range(3):
            dead=next((n for n,(_,a) in enumerate(history) if a[i] and a[i]['dead']),None)
            first=next((n for n,(_,a) in enumerate(history) if a[i] is None),None)
            life=[(k,l,t) for k,l,t,slot in events if slot==i]
            need([(k,t) for k,l,t in life]==[('death',dead)]*(dead is not None)+
                 [('removed',first)]*(first is not None),'event coverage')
            if first is not None:need(i<2 and dead is not None and dead<first,'last prior')
            for k,l,t in life:need(history[t-1][0]<l<history[t][0],'event order')
            for n,(_,v) in enumerate(history):
                if first is not None and n>=first:need(v[i] is None,'reuse')
                else:need(v[i] and v[i]['dead']==(dead is not None and n>=dead),'revival')
    else:need(not history and not events,'108 scope')
    return samples,dict(binding=digest([j['episode'],pid,ids,digest(j)]),motion=len(history),events=events)


def second():
    grid=lookup()
    table=[dict(cell=list(k),outcomes=sorted(values)) for k,values in grid.items()]
    records={}
    for k in [107,108,112]:
        b=Bundle(k)
        for job in b.jobs():
            rows,details=(poll_control if k==107 else direct)(b,job)
            gaps=[[r[0],i] for i in range(2) for r in rows if r[1+i] is None]
            label=str(k)+'.'+str(job['seed'])
            records[label]=dict(**check_rows(rows,grid,k==112,k==112),timeline=digest(rows),
                points=len(rows),lastSample=rows[-1][0],missing=sorted(gaps),fieldsComplete=not gaps,**details)
    return dict(records=records,cases=fixture_vectors(grid),table=table)


def compare(a,b,path):
    if isinstance(b,dict) and isinstance(a,dict):
        for k in b:
            if k not in a:return path+'/'+k+' missing'
            v=compare(a[k],b[k],path+'/'+k)
            if v:return v
    elif isinstance(b,list) and isinstance(a,list):
        if len(a)!=len(b):return path+'/count'
        for i,(u,v) in enumerate(zip(a,b)):
            issue=compare(u,v,path+'/'+str(i))
            if issue:return issue
    elif encode(a)!=encode(b):
        return path+' '+str(a)[:60]+' vs '+str(b)[:60]
    return None


def controls(blind):
    # No endpoint claim enters either pass above. Compare after two seals.
    controls={}
    for k in [107,108,112]:
        b=Bundle(k)
        if k==107:
            s=b.get('receipt.json')
            need(s['status']=='ACCEPTED' and s['trainable'] is False and s['completeJudges']==2,'107 boundary')
        elif k==108:
            s=b.get('diagnostic.json')
            need(s['admitted'] is s['trainable'] is False and s['status']=='PARTIAL'
                 and s['frozenRejected']=='external watch','108 rejection')
        else:
            s=b.get('receipt.json')
            rec=b.get('episode.json')
            need(s['status']=='PARTIAL' and s['trainingEligible'] is rec['trainable'] is False
                 and s['record']==b.members['episode.json'] and s['record'].startswith('5d8c1ee1'),'112 boundary')
        for j in b.jobs():
            name=j['episode']
            label=str(k)+'.'+str(j['seed'])
            item=blind['records'][label]
            if k==107:
                g=b.get(name+'/registration.json')
                ref=b.get(name+'/referee.json')
                ps=list(map(strict,b.raw(name+'/polls.jsonl').splitlines()))
                q=ref['judge']
                need(q['episode']==ref['episode']==name and q['hunters']==g['hunters']
                     and q['entrant']==g['entrant'] and ref['registration']==digest(g)
                     and ref['pid']==g['pid'] and ref['polls']==digest(ps)
                     and ref['source']=='N8-native-raidstate/1' and ref['verified']
                     and ref['profile']==j['profile'] and ref['build']==j['build'],'107 provenance')
                end=q['at90']
                t,w=end['ticks'],end['win']
                need(ref['frames']==t==ps[-1]['ticks'] and end['final']==ps[-1]['states'],'107 control')
                # Direct cross-check on every complete observed row, including all preterminal rows.
                old=original_predicate()
                for n,p in enumerate(ps):
                    ow,finished=old(p['states'],g['hunters']+[g['entrant']],p['ticks'])
                    need(finished==(n==len(ps)-1) and (not finished or ow==w),'107 row')
            else:
                ev=list(b.stream(j,True))
                ln,e=next((i,v) for i,v in ev if v['kind']=='endpoint')
                need(sum(x['kind']=='endpoint' for _,x in ev)==1 and e['data']['terminal'] is True,'endpoint')
                ids=next(x['data']['ids'] for _,x in ev if x['kind']=='stage')
                t,w=e['tick'],e['data']['win']
                need([v['id'] for v in e['data']['states']]==ids and e['pid']==b.get(b.folder+'watch.json')['pid'],
                     'endpoint roster')
                if k==108:
                    other,=[x for x in s['episodes'] if x['game']==name]
                    need(other['ids']==ids and other['ticks']==t and other['win']==w,'108 consistency')
                else:
                    other=rec['verdict']
                    need(rec['episode']==name and other['line']==ln and other['ticks']==t and other['win']==w
                         and other['states']==e['data']['states'] and not other['complete'],'112 consistency')
            claim=str(t)+('W' if w else 'L')
            need(t==item['lastSample'] and claim in item['possible'],'endpoint not compatible '+label)
            if k==107:need(item['possible']==[claim] and item['classification']=='FULL','107 reference')
            controls[label]=dict(claim=claim,control=k==107,consistent=True,legacyStatus=s['status'])
    return controls


def review(p):
    primary=(p/'blind.json').read_bytes()
    q=strict((p/'blind.seal').read_bytes())
    design=strict((p/'plan.json').read_bytes())
    need(q==dict(sha=sha(primary),plan=digest(design)) and all(sha((HERE/f).read_bytes())==design['code'][f]
         for f in FILES),'seal')
    store(p,'review.lock',q)
    other=second()
    store(p,'independent.json',other)
    store(p,'independent.seal',dict(sha=digest(other)))
    a=strict(primary)
    b=strict((p/'independent.json').read_bytes())
    for doc in [a,b]:
        doc['table'].sort(key=lambda x:encode(x['cell']))
    error=compare(a,b,'')
    need(not error,str(error))
    for case in a['cases']:
        if case['classification']=='AMBIGUOUS':
            need(len(case['firstPairWitnesses'])>=2,'missing alternatives')
    orig=controls(a)
    store(p,'comparison.json',orig)
    outcome=dict(version=VERSION,status='PASS_LOGIC_ONLY',admitted=0,authorized=False,
                 completeControls=2,legacyModified=False,firstDifference=None,
                 counts=dict(primary=1,review=1,fixtures=len(a['cases']),records=len(a['records']),
                             cells=len(a['table']),completeCells=64),
                 artifacts={f.name:sha(f.read_bytes()) for f in sorted(p.iterdir()) if f.is_file()})
    store(p,'receipt.json',outcome)
    print('PASS_LOGIC_ONLY',digest(outcome))


if __name__=='__main__':
    p=Path(sys.argv[1])
    try:review(p)
    except Exception as exc:
        store(p,'first-fault.json',dict(stage='review',type=type(exc).__name__,reason=str(exc)[:150]))
        raise
