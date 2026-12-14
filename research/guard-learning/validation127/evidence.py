"""Immutable archive anchors, input validation and output schema. No game imports."""
import hashlib
import json
import os
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

BASE = 'e643d72a9dbf2c6a1ee8f72938a99cd74c3c1223'
LIB = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
FILES = 'README.md evidence.py intervals.py sweep.py fixtures.py audit.py verify.sh'.split()
SEATS = ('h0','h1')
PINS = [
 ('115','JN9StBSI','01ff56c8ddd7d17f8afac54f7c311026efbbe1daf4da46971f79e6b8bef1fa75',
  '0bbd807f1d25351f5da2b71dbf162ff1c937c56e48ea3093b6bf09e7fcea09cb',
  '7e053ba0ca67d35cc86c8e90a4a0ef8b815b7336520083c139c833736ed2f677',
  '845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6',160),
 ('117','OpTZKo3I','c040bbcdcae409bb637259800dcf1ebbe26a8d00e692d7fc50d095e65724d6d2',
  'fb56582d4bb3fd056f955aeffb2ee4b137e528bd3d6680c5af4d00757c33294a',
  'd8ddb2fdedc9a89923f681cf5df9f0076e328a836876443bff9b76a042d12d61',
  '3b626f7894531c7d4d31b93c3c377ff345af57bbda36d4ca95b6623d03bc4d8e',204),
 ('119','8lH04Ivf','15403749ada29a09d6dc693ed6c06000c4e48431666a467733ad082057597c83',
  '46cedb78e391dbfb0ab35a23baaf6d52576c0ac4b4d5d7a67019b02b415f3cff',
  '656fa4cb045ccd023e53ef3a0b78da7147f5a211304829b63793225f6664daf3',
  'adccd5fc672b6a8698bd0ebd7d9f476f0d8a0d07fe380bf8d9f2bff62ea93265',212)]


class Fault(ValueError):
    pass


def need(ok,reason,*where):
    if not ok:
        raise Fault(reason,*where)


def raw(obj):
    return (json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(obj):
    return sha(raw(obj))


def read(s):
    def strict(pairs):
        need(len(pairs)==len(dict(pairs)),'duplicate key')
        return dict(pairs)
    def bad(k):
        raise Fault('invalid number',k)
    return json.loads(s,object_pairs_hook=strict,parse_constant=bad)


def readonly(event,args):
    if event=='open' and args[2] & (3|os.O_CREAT|os.O_APPEND|os.O_TRUNC):
        raise PermissionError('read only')
    if event.startswith(('socket.','subprocess.','ctypes.','os.fork','os.spawn','os.exec','os.system',
                         'os.posix_spawn','os.mkdir','os.remove','os.rename','os.chmod','os.rmdir','os.link',
                         'os.symlink','os.truncate','os.kill')):
        raise PermissionError('offline')


def load(spec):
    number,suffix,zipsha,rsha,esha,model,cursor=spec
    stem='probe'+number+'-pass-20261214-'+suffix
    game='p'+number+'-27255-01'
    blob=(LIB/(stem+'.zip')).read_bytes()
    need(sha(blob)==zipsha,'archive',number)
    with ZipFile(BytesIO(blob)) as z:
        need(len(set(z.namelist()))==len(z.namelist()),'duplicate member',number)
        def get(name,h=None):
            b=z.read(stem+'/'+name)
            need(h is None or sha(b)==h,'file',name)
            return b
        rec=read(get('receipt.json',rsha))
        doc=read(get('episode.json',esha))
        job,=read(get('jobs.json'))
        need(rec['record']==esha and rec['status']=='PASS' and rec['authorized'] is False and
             rec['updates']==0 and doc['schema']=='ordered-six-episode/2' and doc['seed']==110 and
             rec['episode']==doc['episode']==job['episode']==game and job['seed']==27255 and
             job['opening']=='dda-duty-27255' and job['mode']=='N' and job['lifeRule']=='n8-single-life/1'
             and doc['initialCursor']==cursor and doc['model']==model,'unit identity')
        assembled=read(get('assembled.json',rec['assembled']))
        need(assembled['trainable'] is False and doc==dict(assembled,trainable=True)
             and rec['trainingEligible'] is True and rec['verdict']==digest(doc['verdict']),'signed copy')
        def tape(k):
            name=k+'.jsonl'
            b=get('27255/'+name,rec['raw'][name])
            if k in ('events','runtime'):
                need(doc['evidence'][name]==sha(b),'journal',k)
            return {i:read(v) for i,v in enumerate(b.splitlines(),1)}
        E,R=tape('events'),tape('runtime')
        for side in 'actions closure starts ranks route_inputs switches positions senses'.split():
            need(raw(list(tape(side).values()))==raw([x['data'] for x in R.values() if x['channel']==side]),
                 'sidecar',side)
    people=doc['actors']
    need(len(set(people))==len(people)==3 and E[1]['kind']=='boot' and not E[1]['data'].get('fixture',False)
         and E[2]['kind']=='binding' and E[2]['data']==dict(episode=game,cursor=cursor,policy=model,state=doc['checkpoint'])
         and E[len(E)]['kind']=='done' and E[len(E)]['data']['cursor']==doc['nextCursor']
         and all(x['pid']==doc['pid'] and x['game'] in ('',game) for x in E.values()),'source')
    need([x['data']['ids'] for x in E.values() if x['kind']=='stage']==[people] and
         [x['data']['episode'] for x in E.values() if x['kind']=='life_start']==[game]
         and all(x['game']==game for x in E.values() if x['kind'].startswith('life_')
                 or x['kind'] in ('neural','choice')),'life identity')
    # This audit has a stricter scope than the full single-life reader.
    need(not doc['deaths'] and not any(x['kind'] in ('life_end','life_removed','fault')
                                       for x in E.values()),'incomplete live roster')
    return dict(E=E,R=R,doc=doc,receipt=rec,game=game,ids=people,model=model,cursor=cursor,
                pins=dict(zip=zipsha,receipt=rsha,record=esha,model=model,events=rec['raw']['events.jsonl'],
                          runtime=rec['raw']['runtime.jsonl']))


def guard(b,T):
    E,R=b['E'],b['R']
    need(list(R)==list(range(1,len(R)+1)) and list(E)==list(range(1,len(E)+1)),'line gap')
    prev=0
    for n,row in R.items():
        need(row['episode']==b['game'] and row['ordinal']==n,'runtime owner',n)
        need(type(row['frame']) is int and prev<=row['frame']<=T,'time order',n)
        prev=row['frame']
    need(R[1]['channel']=='starts' and R[1]['data']['ids']==b['ids'][:2] and
         R[1]['data']['episode']==b['game'] and R[1]['frame']==0,'roster')
    need([R[n]['channel'] for n in range(len(R)-2,len(R)+1)]==['closure','senses','positions'],'tail')
    c=R[len(R)-2]['data']
    need(c['episode']==b['game'] and c['end']==c['sampled']==R[len(R)-2]['frame']==T
         and c['lost'] is False and not c['fallbacks'],'incomplete runtime')
    need([x['tick'] for x in E.values() if x['kind']=='life_motion']==list(range(T+1)),
         'clock coverage')
    need(all(r['channel'] in ('starts','enter','before','route_inputs','ranks','execution','return',
         'seek_enter','callback','callback_return','seek_return','actions','switches','closure','senses','positions')
         for r in R.values()),'unknown channel')


def compare_signed(b,end,tickets,executions,cache):
    if 'doc' not in b:
        return
    doc,stat=b['doc'],b['receipt']['stats']
    v=doc['verdict']
    need(v['complete'] and v['source']=='107/at90-single-life/1' and
         (v['line'],v['ticks'],v['win'],v['samples'])==
         (end['E'],end['T'],end['win'],end['samples']),'first terminal')
    need(doc['nextCursor']==doc['initialCursor']+len(tickets) and
         len(doc['requests'])==stat['requests']==len(tickets),'ticket count')
    direct={x['input']:x for x in executions if not x['restored']}
    for t,q in zip(tickets,doc['requests']):
        need(all(q[k]==t[k] for k in ('counter','choice','neural','frame','count','input','index',
             'seat','seq','target','rank','returnLine','before')) and q['wire']==t['binding']
             and q['consumed']==t['index'] and q['pg']==(t['count']>1),'signed ticket',t['input'])
        if t['count']==0:
            need(q['action'] is None,'empty execution')
            continue
        x=direct[t['input']]
        a=q['action']
        need(q['callbacks']==x['callbacks'] and q['closure']==b['R'][x['close']]['data'] and
             all(x[k]==a[k] for k in ('issued','execution','close','receivedAt','end','outcome','reason')),
             'signed execution',x['execution'])
    need(stat['cached']==len(cache) and stat['pg']==sum(x['count']>1 for x in tickets)
         and stat['issued']==sum(x['issued'] is not None for x in direct.values())
         and stat['closed']==len(direct) and stat['callbackRows']==sum(len(x['callbacks']) for x in direct.values())
         and stat['deliveries']==sum(x['receivedAt'] is not None for x in executions)
         and stat['multi']=={s:sum(x['count']>1 and x['seat']==s for x in tickets) for s in SEATS},
         'signed totals')


def window_rows(b,start,end,seats):
    """Line anchors inside a half-open gap. Include callbacks even on a zero-duration execution."""
    out={}
    for k in ('enter','seek_enter','callback','actions','before','execution','return','switches'):
        matches=[n for n,x in b['R'].items() if x['channel']==k and start<=x['frame']<end and
                 x['data'].get('seat',x['data'].get('actor')) in seats]
        out[k]=[len(matches),matches[0] if matches else None,matches[-1] if matches else None]
    return out


def describe(b,T,seat,tickets,execs,cache,periods):
    """Deterministic serialization only. Both algorithms supply their own disjoint runs."""
    who=SEATS if seat=='both' else [seat]
    choices=[x for x in tickets if x['seat'] in who]
    actions=[x for x in execs if x['seat'] in who]
    hits=[x for x in actions if x['issued'] is not None]
    multi=[x for x in choices if x['count']>1]
    result={}
    for kind,(runs,gaps) in periods.items():
        need(sum(y-x for x,y in runs+gaps)==T,'partition',seat,kind)
        width=max((y-x for x,y in gaps),default=0)
        longest=[]
        for x,y in gaps:
            if y-x!=width:
                continue
            if kind=='flight':
                left=[v['close'] for v in hits if v['end']==x and v['issued']<x]
                right=[v['callbacks'][0] for v in hits if v['issued']==y and v['end']>y]
            else:
                left=[v['input'] for v in multi if v['frame']==x-1]
                right=[v['input'] for v in multi if v['frame']==y]
            longest.append(dict(range=[x,y],leftR=left,rightR=right,terminal=y==T,
                                observed=window_rows(b,x,y,who)))
        result[kind]=dict(frames=sum(y-x for x,y in runs),runs=runs,gaps=gaps,longest=longest,
                          maxGap=width,tail=(T-gaps[-1][0] if gaps and gaps[-1][1]==T else 0))
    cbs=[n for a in actions for n in a['callbacks']]
    result['counts']=dict(multi=len(multi),fresh=len(choices),empty=sum(t['count']==0 for t in choices),
        forced=sum(t['count']==1 for t in choices),cachedReturns=sum(v['seat'] in who for v in cache),
        executions=len(actions),restored=sum(a['restored'] for a in actions),issued=len(hits),
        delayed=sum(a['issued']>a['start'] for a in hits),unissued=len(actions)-len(hits),
        delayFrames=sum(a['issued']-a['start'] for a in hits),sameFrame=sum(a['issued']==a['end'] for a in hits),
        closed=len(actions),restoredIssued=sum(a['restored'] for a in hits),
        receivedSameFrame=sum(a['receivedAt'] is not None and b['R'][a['receivedAt']]['frame']==a['end']
                              for a in actions),
        censored=sum(a['outcome']=='censored' for a in actions),
        received=sum(a['receivedAt'] is not None for a in actions),callbackRows=len(cbs),
        callbackFrames=len({b['R'][n]['frame'] for n in cbs if b['R'][n]['frame']<T}),
        outer=sum(r['channel']=='enter' and r['data']['seat'] in who for r in b['R'].values()))
    need(result['counts']['outer']==len(choices)+result['counts']['cachedReturns'],'outer calls')
    result['lines']=dict(closureR=len(b['R'])-2,lastOuterR=max(
        (n for n,x in b['R'].items() if x['channel']=='enter' and x['data']['seat'] in who),default=None),
        lastCallbackR=max(cbs,default=None))
    return result
