"""Forward runtime walk. Use raw 107 observations and merge half-open intervals."""
from evidence import SEATS, need, sha, read, guard, compare_signed, describe


def endpoint(b):
    samples=[]
    stop=None
    for n,x in b['E'].items():
        d,t=x['data'],x['tick']
        if x['kind']=='life_sample':
            need(stop is None and t==30*len(samples) and t<=5400 and not d['refs'],'sample cadence',n)
            samples.append(n)
            actors=[]
            for line in d['raw']:
                fields=line.split()
                pairs=dict(v.split('=',1) for v in fields[1:])
                need(len(pairs)==len(fields)-1 and fields[0]=='DDARAID' and pairs['removed']=='False'
                     and pairs['dead']=='False' and pairs['down'] in ('True','False'),'live actor',n)
                actors.append((int(pairs['id']),pairs['down']=='True',int(pairs['lastattacker'])))
            need([p[0] for p in actors]==b['ids'],'sample actors',n)
            won=actors[2][1] and actors[2][2] in b['ids'][:2]
            if won or t==5400:
                stop=(t,won)
        if x['kind']=='life_endpoint':
            need(stop==(t,d['win']) and d['terminal'] and not d['refs'] and n>samples[-1],'endpoint',n)
            line_no=n
    need(stop and sum(e['kind']=='life_endpoint' for e in b['E'].values())==1,'missing terminal')
    return dict(T=stop[0],win=stop[1],E=line_no,samples=samples)


def walk(b,T):
    R,E=b['R'],b['E']
    choices=[n for n,e in E.items() if e['kind']=='choice']
    need(len(choices)==sum(e['kind']=='neural' for e in E.values())==
         sum(e['kind']=='life_request' for e in E.values()),'ticket totals')
    tickets,executions,cache=[],[],[]
    counts=dict.fromkeys(SEATS,0)
    calls=dict.fromkeys(SEATS,0)
    seen=set()
    active={}
    latest={}
    closed={}
    outer=None
    seek=None
    def at(n,channel,t):
        need(n in R and R[n]['channel']==channel and R[n]['frame']==t,'channel',n,channel)
        return R[n]['data']
    for n,row in R.items():
        k,x,t=row['channel'],row['data'],row['frame']
        s=x.get('seat',x.get('actor'))
        if k=='enter':
            need(not outer and s in SEATS and x['call']==calls[s]+1,'entry',n)
            calls[s]+=1
            outer=dict(seat=s,call=x['call'],origin=x['origin'],line=n,frame=t,ticket=None)
        elif k=='before':
            need(outer and outer['seat']==s and outer['frame']==t,'before',n)
            prev=x['previous']
            if prev is not None:
                old=closed.get((s,prev['seq']))
                need(old and old['receivedAt'] is None and old['seq']==counts[s] and
                     R[old['close']]['data']==prev and prev['outcome']!='censored','delivery',n)
                old['receivedAt']=n
            else:
                need(not counts[s] or (s,counts[s]) in active,'missing receipt',n)
            at(n+1,'route_inputs',t)
        elif k=='route_inputs':
            source=read(x['wire'])
            c=source['context']
            s=c['seat']
            q=at(n-1,'before',t)
            rank=at(n+1,'ranks',t)
            a=len(tickets)
            need(outer and s==outer['seat']==q['seat'] and t==outer['frame']==c['frame']
                 and c['game']==b['game'] and c['seq']==counts[s]+1 and c['origin']==outer['origin']
                 and c['call']==1+sum(z['seat']==s for z in tickets),'context',n)
            legal=c['legal']
            rows=source['packet']['rows']
            need(len(set(legal))==len(legal) and legal==[u['id'] for u in rows]
                 and all(len(u['values'])==6 for u in rows),'order',n)
            h=sha(x['wire'].encode())
            need(x['binding']==h and h not in seen,'wire',n)
            seen.add(h)
            m=choices[a]
            req,model,pick=(E[j]['data'] for j in (m-2,m-1,m))
            need(E[m-2]['kind']=='life_request' and E[m-1]['kind']=='neural' and
                 all(E[j]['tick']==t for j in (m-2,m-1,m)) and req['slot']==SEATS.index(s)
                 and req['id']==rank['id']==b['ids'][req['slot']] and req['seq']==c['seq'],'request',m)
            token={key:c[key] for key in ('game','call','frame','seat','seq')}
            token['binding']=h
            need(model['ticket']==pick['ticket']==token and pick['n']==a+1 and
                 pick['policy']==model['policy']==b['model'] and model['counter']==b['cursor']+a,'ticket',m)
            ix=pick['index']
            need(type(ix) is int and ix==model['index'] and (0<=ix<len(legal) if legal else ix==-1),
                 'index',m)
            goal=legal[ix] if legal else 0
            need(rank['seat']==s and rank['seq']==c['seq'] and rank['frame']==t and rank['episode']==b['game']
                 and rank['legal']==legal and rank['pick']['actual']==goal==model['target']==pick['target']
                 and rank['pick']['status']=='external' and pick['count']==len(legal)
                 and rank['previousSeq']==(q['previous']['seq'] if q['previous'] else None),'consumption',n)
            p=dict(input=n,rank=n+1,before=n-1,choice=m,neural=m-1,frame=t,seq=c['seq'],seat=s,
                   binding=h,count=len(legal),counter=model['counter'],target=goal,index=ix)
            tickets.append(p)
            outer['ticket']=p
            latest[s]=p
        elif k=='return':
            need(outer and (outer['seat'],outer['call'],outer['frame'])==(s,x['call'],t)
                 and latest.get(s) and x['target']==(latest[s]['target'] or None),'return',n)
            if outer['ticket'] is not None:
                outer['ticket']['returnLine']=n
            else:
                need(n==outer['line']+1 and x['target'],'cache direct',n)
                cache.append(dict(seat=s,enter=n-1,returned=n,frame=t,input=latest[s]['input']))
            outer=None
        elif k=='seek_enter':
            need(seek is None and latest.get(s) and x['goal']==latest[s]['target'] and
                 x['active']==(counts[s] if (s,counts[s]) in active else 0),'seek owner',n)
            seek=(s,t,x['goal'],n)
            if x['active']==0:
                at(n+1,'execution',t)
        elif k=='execution':
            src=latest.get(s)
            seq=x['seq']
            restore=x['legal'] is None
            need(seq==counts[s]+1 and src and x['goal']==src['target'] and src['count']>0,'execution owner',n)
            if restore:
                need(seek==(s,t,x['goal'],n-1) and (s,counts[s]) not in active and
                     at(n-1,'seek_enter',t)['active']==0,'orphan restore',n)
            else:
                need(n==src['rank']+1 and x['legal']==at(n-1,'ranks',t)['legal']
                     and seq==src['seq'],'open',n)
            counts[s]=seq
            exe=dict(seat=s,seq=seq,start=t,execution=n,input=src['input'],target=x['goal'],
                     restored=restore,callbacks=[],receivedAt=None)
            executions.append(exe)
            active[s,seq]=exe
        elif k=='callback':
            action=active.get((s,x['seq']))
            need(action and seek and (s,t,x['goal'])==seek[:3] and x['goal']==action['target'] and
                 x==at(n+1,'callback_return',t)==at(n+2,'seek_return',t),'callback',n)
            action['callbacks'].append(n)
            seek=None
        elif k=='actions':
            action=active.pop((s,x['seq']),None)
            need(action and x['episode']==b['game'] and x['start']==action['start'] and t==x['end']
                 and x['target']==action['target'],'close',n)
            cb=action['callbacks']
            first=R[cb[0]]['frame'] if cb else None
            need(x['issued']==first and len(cb)==x['requests'] and x['legal']==R[action['execution']]['data']['legal'],
                 'dispatch',n)
            action.update(issued=first,close=n,end=t,reason=x['reason'],outcome=x['outcome'])
            closed[s,x['seq']]=action
    need(not active and not seek and not outer and len(tickets)==len(choices) and
         counts==R[len(R)-2]['data']['counts'] and
         sum(not x['restored'] for x in executions)==sum(q['count']>0 for q in tickets),'unfinished')
    return tickets,executions,cache


def union(pairs,T):
    merged=[]
    for a,b in sorted(pairs):
        need(0<=a<=b<=T,'bounds')
        if a==b:
            continue
        if merged and a<=merged[-1][1]:
            merged[-1][1]=max(b,merged[-1][1])
        else:
            merged.append([a,b])
    last=0
    gaps=[]
    for a,b in merged:
        if last<a:
            gaps.append([last,a])
        last=b
    if last<T:
        gaps.append([last,T])
    return merged,gaps


def analyze(b):
    stop=endpoint(b)
    T=stop['T']
    guard(b,T)
    tickets,actions,cache=walk(b,T)
    compare_signed(b,stop,tickets,actions,cache)
    stats={}
    for name in (*SEATS,'both'):
        who=SEATS if name=='both' else [name]
        shots=[(x['frame'],x['frame']+1) for x in tickets if x['seat'] in who and x['count']>1 and x['frame']<T]
        inflight=[(x['issued'],x['end']) for x in actions if x['seat'] in who and x['issued'] is not None]
        stats[name]=describe(b,T,name,tickets,actions,cache,dict(new=union(shots,T),flight=union(inflight,T)))
    return dict(game=b['game'],end=stop,tickets=tickets,actions=actions,cache=cache,stats=stats)
