"""Verify the external branch against original N scores and the native ordered journal."""
from collections import Counter, defaultdict
import json, math, types
from boundary import require as check

def validate_policy(p):
    check(set(p)=={'schema','weights'} and p['schema']=='ordered-six/1' and len(p['weights'])==6 and
          all(type(x) in (int,float) and math.isfinite(x) and abs(x)<=1000 for x in p['weights']),'policy')
    return p['weights']

def select(weights,values):
    scores=[]
    for row in values:
        check(len(row)==6 and all(type(v) in (int,float) and 0<=v<=1 for v in row),'missing feature')
        total=0.
        for v,w in zip(row,weights):total+=float(v)*w
        scores.append(total)
    return scores.index(max(scores)) if scores else -1

def receiver():
    # Local dialect only. Preserve the 107 decoder, including prefix, dispatch,
    # receipt and endpoint checks. Its non-intervention rank check is inapplicable.
    from harness import n8_intake as n, route_events as route
    from harness.experience import key,encode
    def after_rank(writer,ticket,rank):
        check(writer.pending is not None and ticket==key(writer.pending),'rank binding')
        c=writer.pending['context']
        check(rank['episode']==c['game'] and rank['room']==c['origin'] and
              all(encode(rank[k])==encode(c[k]) for k in ('seat','seq','frame','legal')),'rank order')
        selected=rank['pick']['actual']
        check(type(selected) is int and selected>=0 and rank['pick']['status']=='external','external branch')
        writer.choice(ticket,selected or None)
    native=n.native_receiver()
    local=types.SimpleNamespace(**dict(vars(route),after_rank=after_rank))
    return types.FunctionType(native.__code__,dict(native.__globals__,route=local,VERSION='probe-external/1'))

def actions(raw,ev,motion,weights,digest,reg,final):
    from harness import route_events as route
    from harness.experience import key
    from patrol.link_review import personal
    from itertools import chain, islice
    decode=receiver()
    linked=list(decode(reg,chain(raw,[final]))) if final else []
    inputs=[e for e in linked if e['kind']=='input']
    if final:
        check(linked[-1]['kind']=='verdict' and not linked[-1]['truncated'] and
              linked[-1]['won']==final['judge']['at90']['win'],'verdict')
    choices=[(i,r) for i,r in enumerate(ev,1) if r['kind']=='choice']
    routes=[j for j,r in enumerate(raw) if r['channel']=='route_inputs']
    counts=Counter(r['channel'] for r in raw)
    check(len(routes)==len(choices)==counts['ranks'] and (not final or len(inputs)==len(routes)),'call count')
    closed={}; callbacks=defaultdict(list); receipts={}; seen=Counter()
    for i,r in enumerate(raw,1):
        k,d=r['channel'],r['data']
        if k=='actions':
            pair=d['actor'],d['seq']
            check(pair not in closed and d['end']==r['frame'],'unique close')
            closed[pair]=(i,d)
        if k=='callback':callbacks[d['seat'],d['seq']].append((i,r))
        if k=='before' and d['previous'] is not None:
            pair=d['seat'],d['previous']['seq']
            check(pair in closed and d['previous']==closed[pair][1] and closed[pair][0]<i,'personal receipt')
            receipts.setdefault(pair,i)
    check(counts['callback']==counts['callback_return']==counts['seek_return']==sum(d['requests'] for _,d in closed.values()),
          'callback totals')
    last=dict.fromkeys(('h0','h1'))
    table=[]
    for idx,(j,(line,event)) in enumerate(zip(routes,choices)):
        c,packet=route.unpack(raw[j]['data'])
        obs=route.observation(c,packet)
        check(obs['status'] in ('complete','empty'),'six columns')
        a,seq,frame,legal=(c[k] for k in ['seat','seq','frame','legal'])
        prev=raw[j-1]['data']['previous']
        if final:
            inp=inputs[idx]
            replay=decode(reg,islice(raw,j+1))
            check(next(x for x in replay if x['kind']=='input' and x['ticket']==inp['ticket'])==inp,'prefix')
            personal(inp,c,[list(map(float,row)) for row in obs['values']],prev,last[a])
        rank=raw[j+1]['data']
        scores=rank['scores']
        check(len(legal)==len(scores) and all(type(v) in (int,float) and math.isfinite(v) for v in scores),'N reference')
        n=scores.index(max(scores)) if legal else -1
        choice=select(weights,obs['values'])
        original=legal[n] if legal else 0
        target=legal[choice] if legal else 0
        ticket={k:c[k] for k in ['game','seat','seq','call','frame']}
        ticket['binding']=raw[j]['data']['binding']
        check(event['tick']==frame and event['data']==dict(n=idx+1,ticket=ticket,index=choice,count=len(legal),
              target=target,nIndex=n,original=original,policy=digest) and rank['original']==original and
              rank['pick']['actual']==target and rank['legal']==legal and rank['seat']==a and
              rank['seq']==seq and rank['frame']==frame and rank['pick']['status']=='external','frozen selection')
        seen[a]+=1
        seen['candidates']+=len(legal)
        seen['received']+=int(prev is not None)
        if not legal:
            seen['empty']+=1
            continue
        last[a]=target
        pair=a,seq
        end,d=closed[pair]
        calls=callbacks[pair]
        check(d['target']==target and d['legal']==legal and d['start']==frame and
              d['issued']==(calls[0][1]['frame'] if calls else None) and len(calls)==d['requests'],'issued evidence')
        valid=len(legal)>1 and bool(calls) and d['outcome']!='censored'
        seat=int(a[-1])
        successor=None
        if calls:
            first=d['issued']
            p=motion[first-1][1][seat]
            for t in range(first+1,d['end']+1):
                q=motion[t][1][seat]
                if p and q and (math.hypot(q['x']-p['x'],q['y']-p['y'])>1 or
                                (q['path'] or 0)>0 and d['openPath']>0):
                    successor=dict(before=motion[first-1][0],after=motion[t][0],tick=t)
                    if q['hull']==target:break
        receipt=receipts.get(pair)
        full=bool(valid and successor and receipt and target!=original)
        seen.update(ranked=1,different=int(target!=original),issued=int(bool(calls)),
            unissued=int(not calls),valid=int(valid),successor=int(bool(valid and successor)),completeChain=int(full))
        table.append(dict(seat=a,seq=seq,frame=frame,count=len(legal),index=choice,original=original,target=target,
              input=j+1,rank=j+2,execution=j+3,choice=line,firstCallback=calls[0][0] if calls else None,
              lastCallback=calls[-1][0] if calls else None,requests=len(calls),issued=d['issued'],close=end,
              end=d['end'],reason=d['reason'],outcome=d['outcome'],valid=valid,successor=successor,
              receivedAt=receipt,receivedFrame=raw[receipt-1]['frame'] if receipt else None,full=full))
    seen.update(restored=sum(d['legal'] is None for _,d in closed.values()),closed=len(closed),
                callbacks=counts['callback'],calls=len(routes))
    check(seen['closed']==seen['restored']+seen['ranked'],'close coverage')
    return dict(counts=seen,rows=table,decoded=key(linked) if final else None,
                coverage=bool(seen['h0'] and seen['h1'] and seen['successor']))
