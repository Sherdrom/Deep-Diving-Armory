"""Independent raw indexes, terminal scan and integer-frame sweep. No interval imports."""
from collections import defaultdict
from itertools import groupby
from evidence import SEATS, need, sha, read, guard, compare_signed, describe


def terminal(b):
    E=b['E']
    polls=[n for n,x in E.items() if x['kind']=='life_sample']
    end,=[n for n,x in E.items() if x['kind']=='life_endpoint']
    decisive=[]
    for j,n in enumerate(polls):
        d=E[n]['data']
        t=E[n]['tick']
        states=[x['state'] for x in d['positions']]
        need(t==j*30 and [s['id'] for s in states]==b['ids'] and not any(s['dead'] for s in states)
             and all(not x['removed'] for x in d['positions']),'sample state',n)
        target=states[-1]
        won=target['down'] and target['lastattacker'] in (states[0]['id'],states[1]['id'])
        if won or t>=5400:
            decisive.append((n,t,won))
    need(len(decisive)==1 and decisive[0][0]==polls[-1] and end>polls[-1],'first stop')
    _,T,win=decisive[0]
    need(E[end]['tick']==T and E[end]['data']['win'] is win and E[end]['data']['terminal'] is True,
         'endpoint certificate')
    return dict(T=T,win=win,E=end,samples=polls)


def collect(b):
    E,R=b['E'],b['R']
    kinds=defaultdict(list)
    for n,e in R.items():
        kinds[e['channel']].append(n)
    def data(n):
        return R[n]['data']
    def frame(n):
        return R[n]['frame']
    open_at={}
    incoming={}
    cache=[]
    calls={}
    rank_lines={}
    for n in kinds['enter']:
        x=data(n)
        key=x['seat'],x['call']
        need(key not in calls,'duplicate outer call',n)
        calls[key]=n
    for n in kinds['return']:
        x=data(n)
        s=x['seat']
        m=calls.pop((s,x['call']))
        need(frame(n)==frame(m) and m<n,'return order',n)
        if n==m+1:
            earlier=max(j for j in kinds['ranks'] if j<n and data(j)['seat']==s)
            need(data(earlier)['pick']['actual']==x['target'] and x['target'],'cache owner',n)
            cache.append(dict(seat=s,enter=m,returned=n,frame=frame(n),input=earlier-1))
        else:
            rank,=[k for k in kinds['ranks'] if m<k<n]
            need(s==data(rank)['seat'] and (data(rank)['pick']['actual'] or None)==x['target'],'return seat',n)
            rank_lines[rank]=n
    need(not calls,'missing return')
    for n in kinds['before']:
        prev=data(n)['previous']
        if prev is not None:
            key=(data(n)['seat'],prev['seq'])
            need(key not in incoming and key[0]==prev['actor'],'delivery owner',n)
            incoming[key]=n
    replies=defaultdict(list)
    for n in kinds['callback']:
        x=data(n)
        need(R[n+1]['channel']=='callback_return' and R[n+2]['channel']=='seek_return' and
             x==data(n+1)==data(n+2) and frame(n)==frame(n+1)==frame(n+2),'return triple',n)
        replies[x['seat'],x['seq']].append(n)
    need(len(kinds['callback'])==len(kinds['callback_return'])==len(kinds['seek_return'])
         ==len(kinds['seek_enter']),'callback conservation')
    for n in kinds['execution']:
        key=data(n)['seat'],data(n)['seq']
        need(key not in open_at,'duplicate open',n)
        open_at[key]=n
    actions=[]
    for m in kinds['actions']:
        y=data(m)
        s,seq=y['actor'],y['seq']
        key=s,seq
        n=open_at.pop(key)
        x=data(n)
        rank=max(i for i in kinds['ranks'] if i<n and data(i)['seat']==s)
        goal=data(rank)['pick']['actual']
        restored=x['legal'] is None
        if restored:
            need(n-1 in kinds['seek_enter'] and data(n-1)['active']==0 and data(n-1)['seat']==s
                 and data(n-1)['goal']==goal,'restore proof',n)
        else:
            need(n==rank+1 and data(rank)['legal']==x['legal'] and data(rank)['seq']==seq,'new execution',n)
        need(y['target']==goal==x['goal'] and n<m and frame(n)==y['start'] and frame(m)==y['end']
             and y['episode']==b['game'] and x['legal']==y['legal'],'action chain',m)
        cb=replies.pop(key,[])
        for i in cb:
            j=i-2 if i-1==n and restored else i-1
            need(n<i<m and data(i)['goal']==goal and j in kinds['seek_enter'] and
                 data(j)['seat']==s and data(j)['goal']==goal and frame(j)==frame(i),'callback proof',i)
        first=frame(cb[0]) if cb else None
        need(first==y['issued'] and len(cb)==y['requests'],'issue proof',m)
        delivery=incoming.pop(key,None)
        if delivery:
            need(m<delivery and data(delivery)['previous']==y and y['outcome']!='censored'
                 and delivery+1 in kinds['route_inputs'],'reception',m)
        actions.append(dict(seat=s,seq=seq,start=frame(n),execution=n,input=rank-1,target=goal,
                            restored=restored,callbacks=cb,receivedAt=delivery,issued=first,
                            close=m,end=frame(m),reason=y['reason'],outcome=y['outcome']))
    need(not incoming and not replies and not open_at,'unconsumed execution')
    actions.sort(key=lambda a:a['execution'])
    choices=[n for n,x in E.items() if x['kind']=='neural']
    need(len(choices)==len(kinds['ranks'])==len(kinds['route_inputs'])==len(kinds['before']),'new count')
    by_wire={data(n)['binding']:n for n in kinds['route_inputs']}
    tickets=[]
    for a,n in enumerate(choices):
        nu=E[n]['data']
        token=nu['ticket']
        i=by_wire.pop(token['binding'])
        need(sha(data(i)['wire'].encode())==token['binding'],'wire integrity',i)
        packet=read(data(i)['wire'])
        c=packet['context']
        d=data(i+1)
        actor=token['seat']
        ev=E[n+1]['data']
        source=E[n-1]['data']
        need(E[n-1]['kind']=='life_request' and E[n+1]['kind']=='choice' and ev['ticket']==token
             and E[n-1]['tick']==E[n]['tick']==E[n+1]['tick']==frame(i)==c['frame']==token['frame']
             and nu['policy']==ev['policy']==b['model'] and nu['counter']==b['cursor']+a,'request chain',n)
        need(c['game']==token['game']==b['game']==d['episode'] and actor==c['seat']==d['seat']
             and token['seq']==c['seq']==source['seq']==d['seq'] and source['slot']==SEATS.index(actor)
             and source['id']==d['id']==b['ids'][source['slot']] and data(i-1)['seat']==actor,'owner',n)
        legal=[v['id'] for v in packet['packet']['rows']]
        ix=nu['index']
        need(legal==d['legal']==c['legal'] and ev['index']==ix and
             (0<=ix<len(legal) if legal else ix==-1) and (legal[ix] if legal else 0)==ev['target']
             ==nu['target']==d['pick']['actual'],'model consumption',n)
        tickets.append(dict(input=i,rank=i+1,before=i-1,choice=n+1,neural=n,frame=frame(i),seq=token['seq'],
                            seat=actor,binding=token['binding'],count=len(legal),counter=nu['counter'],
                            target=ev['target'],index=ix,returnLine=rank_lines.pop(i+1)))
    need(not rank_lines and not by_wire,'unjoined selection')
    return tickets,actions,cache


def blocks(bits):
    covered,blank=[],[]
    i=0
    for state,group in groupby(bits):
        end=i+sum(1 for _ in group)
        (covered if state else blank).append([i,end])
        i=end
    return covered,blank


def analyze(b):
    stop=terminal(b)
    T=stop['T']
    guard(b,T)
    tickets,actions,cache=collect(b)
    compare_signed(b,stop,tickets,actions,cache)
    # Read issue/close events in tape order, with the state observed AFTER all events at t.
    bits={s:dict(new=[False]*T,flight=[False]*T) for s in (*SEATS,'both')}
    timeline=defaultdict(list)
    R=b['R']
    for n,x in R.items():
        if x['channel'] in ('actions','callback','ranks'):
            timeline[x['frame']].append((x['channel'],x['data']))
    live=set()
    for t in range(T+1):
        for kind,x in timeline[t]:
            if kind=='callback':
                live.add((x['seat'],x['seq']))
            elif kind=='actions':
                key=x['actor'],x['seq']
                need((key in live)==(x['issued'] is not None),'issue state',t)
                live.discard(key)
            elif len(x['legal'])>1 and t<T:
                bits[x['seat']]['new'][t]=bits['both']['new'][t]=True
        if t<T:
            for s,_ in live:
                bits[s]['flight'][t]=bits['both']['flight'][t]=True
    need(not live,'unclosed')
    stats={s:describe(b,T,s,tickets,actions,cache,{k:blocks(v) for k,v in kinds.items()})
           for s,kinds in bits.items()}
    for s,measures in bits.items():
        for k,flags in measures.items():
            reported=stats[s][k]
            need(sum(flags)==reported['frames'],'span total',s,k)
            missing=longest=0
            for flag in flags:
                missing=0 if flag else missing+1
                longest=max(longest,missing)
            need((longest,missing)==(reported['maxGap'],reported['tail']),'gap total',s,k)
            for seg in reported['longest']:
                a,z=seg['range']
                need(z-a==longest and not any(flags[a:z]) and (not a or flags[a-1]) and
                     (z==T or flags[z]),'gap edges',s,k)
                for ch in ('enter','seek_enter','callback'):
                    lines=[]
                    for n,x in R.items():
                        if x['channel']==ch and (s=='both' or x['data']['seat']==s) and a<=x['frame']<z:
                            lines.append(n)
                    need(seg['observed'][ch]==([len(lines),lines[0],lines[-1]] if lines else [0,None,None]),
                         'gap evidence',s,k,ch)
    return dict(game=b['game'],end=stop,tickets=tickets,actions=actions,cache=cache,stats=stats)
