"""N8 private development. This receiver never launches or controls a game."""
from collections import Counter
from hashlib import sha256
import inspect
from itertools import chain, islice
import json
from math import isfinite
from pathlib import Path
import sys

from harness import runtime_link as r93, route_events
from harness.experience import SEATS, check, encode, key
from patrol.link_review import personal
from patrol.route_study import guard

SOURCE='N8-native/1'
JUDGE='N8-native-raidstate/1'
CHANNELS='starts route_inputs ranks actions switches closure senses positions'.split()


def load(path):
    return json.loads(path.read_bytes())


def lines(path):
    return list(map(json.loads,path.read_bytes().splitlines()))


def native_receiver():
    # Derive a separate dialect from the pinned parser. Do not change its synthetic endpoint.
    check(sha256(Path(r93.__file__).read_bytes()).hexdigest()==
          '77af88f621cca10e7cec15f33c1c46e0bae76250a066f8d2a7524a32e591ef98','reader identity')
    src=inspect.getsource(r93.episode)
    check(src.count('independent-synthetic-at90/1')==src.count('round=93')==1,'dialect')
    ns=dict(vars(r93),VERSION=SOURCE)
    exec(compile(src.replace('independent-synthetic-at90/1',JUDGE).replace('round=93','round=94'),
                 'N8-native-receiver','exec'),ns)
    return ns['episode']


def bound(g,job,pid):
    ids=g['hunters']+[g['entrant']]
    check(len(ids)==len(set(ids))==3 and all(type(v) is int and v>0 for v in ids)
          and ids[:2]==sorted(ids[:2]) and g==dict(version=SOURCE,source='native-development',pid=pid,
          game=job['episode'],opening='dda-duty-'+str(job['seed']),geometry=job['geometry'],job=key(job),
          hunters=ids[:2],entrant=ids[2]) and job['mode']=='N' and job['tier']==8,'native registration')


def judge(g,job,record,polls):
    bound(g,job,g['pid'])
    ref=record['judge']
    check(record['registration']==key(g) and record['source']==JUDGE and record['pid']==g['pid']
          and record['profile']==job['profile'] and record['mode']==job['mode'] and record['build']==job['build']
          and record['fixture']==job['fixture'] and record['seed']==job['seed'] and record['verified']
          and record['actors']==g['hunters'] and record['episode']==ref['episode']==g['game']
          and ref['hunters']==g['hunters'] and ref['entrant']==g['entrant'],'referee binding')
    h,e=list(map(str,g['hunters'])),str(g['entrant'])
    check(polls and len(polls)<=181,'clock length')
    for i,p in enumerate(polls):
        t=i*30
        f=p['states']
        check(p['episode']==g['game'] and p['ticks']==t and p['pid']==g['pid'] and
              set(f)==set(h+[e]) and abs(p['seconds']-t/60)<.015,'poll binding')
        if i==0:
            check([f[a]['hull'] for a in h+[e]]==[job['fixture']['home']]*2+[job['fixture']['target']]
                  and all(not s['dead'] and not s['down'] for s in f.values()),'initial rooms')
        win=(f[e]['dead'] or f[e]['down']) and f[e]['lastattacker'] in g['hunters']
        end=win or f[e]['dead'] or all(f[a]['dead'] for a in h) or t==5400
        check(end==(i==len(polls)-1),'first terminal sample')
    check(ref['at90']==dict(final=f,ticks=t,win=win) and record['frames']==t and
          record['polls']==key(polls),'independent at90')
    return {k:record[k] for k in ('judge','registration','source')}


def reject(func,*args):
    try:
        func(*args)
    except (ValueError,KeyError,TypeError,RuntimeError):
        return
    raise AssertionError('invalid specimen accepted')


def audit(g,raw,final,decode):
    name=g['game']
    events=list(decode(g,chain(raw,[final])))
    inputs=[x for x in events if x['kind']=='input']
    ranks=[x for x in raw if x['channel']=='ranks']
    closes={(x['data']['actor'],x['data']['seq']):x['data'] for x in raw if x['channel']=='actions'}
    check(len(inputs)==len(ranks) and len(closes)==sum(x['kind']=='close' for x in events),'completeness')
    counts=Counter()
    starts={(x['seat'],x['seq']):x for x in events if x['kind']=='start'}
    check(starts.keys()==closes.keys(),'no orphans')
    last=dict.fromkeys(SEATS)
    index=[]
    for seq,j in enumerate(i for i,x in enumerate(raw) if x['channel']=='route_inputs'):
        inp=inputs[seq]
        # No rank, callback, next frame, other seat's suffix or verdict is available here.
        peek=decode(g,islice(raw,j+1))
        prefix=next(e for e in peek if e['kind']=='input' and e['ticket']==inp['ticket'])
        check(prefix==inp,'prefix leakage')
        c,packet=route_events.unpack(raw[j]['data'])
        a,n,t=c['seat'],c['seq'],c['frame']
        seen=raw[j-1]['data']['previous']
        rank=raw[j+1]['data']
        check(c==inp['context'] and raw[j+1]==ranks[seq] and
              (seen is None or seen==closes[(a,n-1)] and seen['end']<=t),'rank boundary')
        personal(inp,c,[list(map(float,o['values'])) for o in packet['rows']],seen,last[a])
        legal,scores=c['legal'],rank['scores']
        check(len(legal)==len(scores) and all(map(isfinite,scores)) and rank['original']==rank['pick']['actual']
              ==(legal[scores.index(max(scores))] if legal else 0),'native winner')
        if not legal:
            counts['empty']+=1
            continue
        last[a]=rank['original']
        x=closes[a,n]
        check(starts[a,n]['ticket']==key(inp) and x['target']==last[a] and x['legal']==legal,'execution proof')
        counts.update(nonempty=1,options=len(legal),delivered=int(bool(seen)),
                      delivered_same_frame=int(bool(seen and seen['end']==t)),
                      no_delivery=int(not seen),prior_not_available=int(n>1 and not seen),
                      same_frame_not_available=int(not seen and n>1 and closes[a,n-1]['end']==t),
                      ranked_sent=int(x['issued'] is not None))
        valid=len(legal)>1 and x['issued'] is not None and x['outcome']!='censored'
        counts['valid']+=int(valid)
        index.append(dict(seat=a,call=c['call'],seq=n,frame=t,option_count=len(legal),route=j+1,
                    rank=j+2,choice=legal.index(last[a]),digest=inp['binding'],delivered=rank['previousSeq'],
                    issued=x['issued'],end=x['end'],status=x['outcome'],requests=x['requests'],valid=valid))
    check(len(index)+counts['empty']==len(inputs),'index coverage')
    for (a,n),x in closes.items():
        calls=[y for y in events if y['kind']=='request' and (y['seat'],y['seq'])==(a,n)]
        status=x['outcome']
        check(len(calls)==x['requests'] and x['issued']==(calls[0]['frame'] if calls else None) and
              (x['reason'] in ('contact','policy_change','station','safety','entered_unissued',
                               'expired_unissued','actor_dead','incapacitated','retry','reassigned','other_destination'))==(status=='interrupted'),
              'native close')
        counts.update(closed=1,restored=int(x['legal'] is None),sent=int(bool(calls)),unsent=int(not calls),
                      delayed=int(bool(calls) and calls[0]['frame']>x['start']),repeated=max(len(calls)-1,0))
        counts[status]+=1
        counts['reason_'+x['reason']]+=1
    for label in ('callback','callback_return','seek_return','enter'):
        counts[label]=sum(x['channel']==label for x in raw)
    check(counts['callback']==counts['callback_return']==counts['seek_return']==counts['repeated']+counts['sent']
          and counts['closed']==counts['restored']+counts['nonempty'],'request accounting')
    v=events[-1]
    check(v['kind']=='verdict' and not v['truncated'] and v['won']==final['judge']['at90']['win'],'verdict')
    return events,dict(episode=name,rows=len(raw),events=len(events),prefixes=len(inputs),counts=counts,index=index,
                       at90=dict(ticks=v['frame'],win=v['won']),valid_with_endpoint=counts['valid'],
                       actors=v['counts'],tape=key(events),journal=key(raw),judge=key(final))


def review(folder,job,pid):
    g=load(folder/'registration.json')
    bound(g,job,pid)
    record=load(folder/'referee.json')
    polls=lines(folder/'polls.jsonl')
    final=judge(g,job,record,polls)
    raw=lines(folder/'runtime.jsonl')
    for channel in CHANNELS:
        check([r['data'] for r in raw if r['channel']==channel]==lines(folder/(channel+'.jsonl')),
              'sidecar mismatch '+channel)
    check(raw[0]['data']['ids']==g['hunters'] and [x[3] for x in raw[0]['data']['initial']]
          ==[job['fixture']['home']]*2+[job['fixture']['target']],'initial roster')
    decode=native_receiver()
    events,report=audit(g,raw,final,decode)
    reject(bound,dict(g,game='mismatch'),job,pid)
    reject(judge,g,job,dict(record,judge=dict(record['judge'],episode='foreign')),polls)
    reject(judge,g,job,dict(record,judge=dict(record['judge'],at90=dict(record['judge']['at90'],
           win=not report['at90']['win']))),polls)
    reject(bound,dict(g,source='synthetic'),job,pid)
    reject(lambda:list(r93.stream([g])))
    return events,dict(report,registration=key(g),poll_count=len(polls),negative_tests=5)


if __name__=='__main__':
    folder=Path(sys.argv[1])
    job=load(folder/'dispatch.json')
    guard(True)
    events,status=review(folder,job['job'],job['pid'])
    sys.stdout.buffer.write(encode(dict(events=events,report=status)))
