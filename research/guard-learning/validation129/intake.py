"""119 neural or 127 proposal wrapper, plus a recorded pre-consumption reservation.
Return a read-only review packet, never a native grant. Unknown dialects fail closed.
"""
from collections import Counter
from math import isfinite
from frozen import PLAN, RAW, PARENT, require as check, sha, encode, key, parse, lines
from pair import SEATS, TOY, binding, clock, merge, number, prepare_step

GEOM='deep_meet_on_the_battleground:71:40'


def single(ev,name):
    rows=[x for x in ev if x['kind']==name]
    check(len(rows)==1,'singleton '+name)
    return rows[0]


def terminal(ev,pid,game,ids):
    """Independently replay the 107 sampling predicate on 127's single-life clock."""
    stage=single(ev,'stage')
    start=single(ev,'life_start')
    check(stage['game']==start['game']==game and start['tick']==0 and
          stage['data']['ids']==start['data']['ids']==ids and len(set(ids))==len(ids)==3
          and all(number(i) and i>0 for i in ids) and start['data']['episode']==game and
          start['data']['rule']=='n8-single-life/1','stage')
    dead={}
    removed=set()
    polls=[]
    fresh=[]
    at=-1
    due=began=staged=False
    stop=final=None
    for ln,row in enumerate(ev,1):
        kind,d,t=row['kind'],row['data'],row['tick']
        check(row['pid']==pid and row['game'] in ('',game) and kind not in ('death','removed','sample','motion','endpoint','fault','locked','abort'),
              'event owner',ln)
        if kind=='stage':
            staged=True
        if kind=='life_start':
            check(staged,'start order')
            began=True
            continue
        if kind not in ('reserved','reserve','proposal','neural','choice') and not kind.startswith('life_'):
            continue
        check(began and not final and row['game']==game and number(t) and t<=5400 and
              row['worlds']==stage['worlds']+t,'clock',ln)
        if stop:
            check(kind=='life_endpoint' and t==at and d['terminal'] is True and d['win'] is stop['win']
                  and d['decisions']==len(fresh) and d['refs']==refs and d['states']==live,'first endpoint',ln)
            final=dict(stop,line=ln,polls=polls,deathLines={str(i):x[0] for i,x in dead.items()})
            continue
        if kind=='life_sample':
            check(due and t==at==30*len(polls) and d['bodies']>0 and all(
                abs(d[k]-stage['data'][k]-t/60)<lim for k,lim in
                [('round',.015),('global',1e-7),('physics',1e-5)]),'sample cadence',ln)
            due=False
            active=[i for i in range(3) if i not in dead]
            check(d['refs']==refs and len(d['raw'])==len(d['positions'])==len(active),'sample coverage',ln)
            live=[]
            states={i:obj['state'] for i,(_,obj) in dead.items()}
            for i,orig,obs,pos in zip(active,d['raw'],d['positions'],motion):
                words=orig.split()
                fields=dict(x.split('=',1) for x in words[1:])
                s=obs['state']
                check(words[0]=='DDARAID' and len(fields)+1==len(words) and
                      set(fields)-{'demand','removed','entrantVitalityLoss'}==set(s)==
                      set('id hull dead down captured lastattacker'.split()) and
                      isfinite(obs['loss']) and float(fields['entrantVitalityLoss'])==obs['loss']
                      and type(s['captured']) is bool and type(s['hull']) is int and
                      fields['removed']=='False' and obs['removed'] is False and obs['position']==pos
                      and s['id']==ids[i] and s['dead'] is False and type(s['down']) is bool
                      and number(s['lastattacker']) and s['hull']==pos['hull'] and
                      all(fields[k]==str(s[k]) for k in ('id','dead','down','lastattacker','hull','captured')),
                      'raw actor',ln,i)
                states[i]=s
                live.append(s)
            check(t or not any(s['dead'] or s['down'] or s['captured'] or s['lastattacker'] for s in live),
                  'initial conditions')
            polls.append(ln)
            e=states[2]
            win=(e['dead'] or e['down']) and e['lastattacker'] in ids[:2]
            if win or e['dead'] or all(states[i]['dead'] for i in (0,1)) or t==5400:
                stop=dict(ticks=t,win=win)
            continue
        check(not due and t==at+1,'event tick',ln)
        if kind=='life_motion':
            at=t
            due=t%30==0
            refs=[dead[i][1]['key'] for i in sorted(dead)]
            motion=d['positions']
            check(d['refs']==refs and [p['id'] for p in motion]==[v for i,v in enumerate(ids) if i not in dead]
                  and all(isfinite(p['x']) and isfinite(p['y']) for p in motion),'motion',ln)
        elif kind=='life_end':
            i=d['key']['slot']
            s=d['state']
            check(t>0 and number(i) and i<3 and i not in dead and d['key']==dict(slot=i,id=ids[i],tick=t)
                  and d['same'] is True and s['id']==ids[i] and s['dead'] is True and type(s['down']) is bool
                  and type(s['captured']) is bool and type(s['hull']) is int and
                  set(s)==set('id hull dead down captured lastattacker'.split()) and
                  (d['cause'] is None or type(d['cause']) is str) and
                  (d['killer'] is None or type(d['killer']) is int) and number(s['lastattacker']),'death',ln)
            dead[i]=(ln,d)
        elif kind=='life_removed':
            i=d['key']['slot']
            check(i in dead and i not in removed and dead[i][1]['key']==d['key'],'removal',ln)
            removed.add(i)
        elif kind=='life_request':
            i=d['slot']
            check(t>0 and number(i) and i<2 and i not in dead and d['id']==ids[i],'request actor',ln)
            fresh.append(ln)
        else:
            check(kind in ('reserved','reserve','proposal','neural','choice'),'missing first sample',ln)
    check(final and not due,'missing endpoint')
    final['lastActive']={'h'+str(i):o['key']['tick'] for i,(_,o) in dead.items() if i<2}
    return final,fresh


def requests(ev,order,h,slot):
    # No fallback to a counter deduced only from the sampled answer.
    result=[]
    used=set()
    for k,ln in enumerate(order):
        r=ev[ln-1]
        j=ln
        if ev[j]['kind'] in ('reserved','reserve'):
            before=ev[j]['data']
            j+=1
        else:
            before=r['data'].get('reservation')
        check(before is not None,'missing reservation',ln)
        a,z=ev[j:j+2]
        check(a['kind'] in ('neural','proposal') and z['kind']=='choice' and
              all(x['tick']==r['tick'] for x in ev[ln:j+2]),'sample order',ln)
        prop=a['data']
        n=prop if a['kind']=='neural' else prop['sample']
        choice=z['data']
        tok=choice['ticket']
        c=clock(h['start'],slot,k)
        check(n and tok==prop['ticket']==n['ticket'] and tok['seat']==SEATS[r['data']['slot']]
              and tok['seq']==r['data']['seq'] and tok['frame']==r['tick'] and tok['game']==h['jobs'][slot]
              and choice['n']==k+1 and choice.get('policy',n['policy'])==n['policy']==PARENT['model'],
              'request identity',ln)
        check(before['counter']==c==n['counter'] and before['slot']==slot and before['k']==k
              and before['ticket'] in (tok,key(tok),tok['binding'])
              and before['batch']==h['batch'],'reservation',ln)
        check(n['index']==choice['index']==n['evaluation']['index'] and n['target']==choice['target']
              and n['probability']==n['evaluation']['probability'],'consumption',ln)
        result.append((tok,n,choice,prop.get('mask'),j+2))
        used.update(range(ln,j+2))
    check(used=={i for i,e in enumerate(ev) if e['kind'] in ('reserve','reserved','neural','proposal','choice')},
          'unbound decision')
    return result


def domain(graph,origin):
    rooms,edges=graph['ids'],graph['links']
    check(rooms==sorted(set(rooms)) and len(rooms)==len(edges) and origin in rooms
          and all(row==sorted(set(row)) and all(number(j) and j<len(edges) and a!=j and a in edges[j]
                  for j in row) for a,row in enumerate(edges)),'graph')
    dist={rooms.index(origin):0}
    for level in range(6):
        for j in [a for a in dist if dist[a]==level]:
            for m in edges[j]:
                dist.setdefault(m,level+1)
    return {r:(1/dist[j],min(len(edges[j]),5)/5) for j,r in enumerate(rooms) if dist.get(j,0)>0 and edges[j]}


def runtime(h,i,ids,rr,decisions,end,graph):
    """Only fresh consumption creates a sample. Dispatch links never create new draws."""
    game=h['jobs'][i]
    T=end['ticks']
    check(rr[0]['channel']=='starts' and rr[0]['data']['ids']==ids[:2] and rr[0]['data']['episode']==game
          and rr[0]['frame']==0 and [r['channel'] for r in rr[-3:]]==['closure','senses','positions']
          and all(r['episode']==game and r['ordinal']==j+1 and number(r['frame']) and r['frame']<=T
                  and (not j or r['frame']>=rr[j-1]['frame']) for j,r in enumerate(rr)),'runtime order')
    items=[]
    counts=Counter()
    outer=Counter()
    rank=Counter()
    active={}
    last={}
    actions={}
    closed={}
    cacheHits=0
    k=0
    loc=[]
    p=1
    def take(kind,t):
        nonlocal p
        check(p<len(rr)-3 and rr[p]['channel']==kind and rr[p]['frame']==t,'expected '+kind,p+1)
        p+=1
        return rr[p-1]['data']
    def close(d,s,t):
        a=actions[s,d['seq']]
        check(d['episode']==game and d['actor']==s and d['end']==t and d['start']==a['start'] and
              d['requests']==len(a['cb']) and d['issued']==(a['cb'][0] if a['cb'] else None) and
              d['target']==a['row']['goal'] and d['origin']==a['row']['origin'] and
              d['legal']==a['row']['legal'] and d['previousSeq']==a['prev'] and 'close' not in a,
              'closure',p)
        a['close']=p
        if active.get(s)==d['seq']:
            del active[s]
        else:
            check(d['reason'] in ('retry','reassigned') and actions[s,active[s]]['start']==t,'replaced')
        closed[s,d['seq']]=d
    def open_exec(s,t,src,legal,prev,origin):
        d=take('execution',t)
        counts[s]+=1
        check(d==dict(seat=s,seq=counts[s],origin=origin,goal=src['goal'],legal=legal),'execution',p)
        actions[s,counts[s]]=dict(start=t,src=src,row=d,prev=prev,cb=[])
        active[s]=counts[s]
    while p<len(rr)-3:
        knd,t=rr[p]['channel'],rr[p]['frame']
        d=take(knd,t)
        s=d.get('seat',d.get('actor'))
        check(s in SEATS and t<=end['lastActive'].get(s,T),'seat',p)
        if knd=='actions':
            close(d,s,t)
        elif knd=='switches':
            check(d['episode']==game and d['frame']==t and active.get(s)==d['seq'],'switch')
        elif knd=='seek_enter':
            src=last[s]
            check(src['goal'] and d['active']==active.get(s,0) and d['goal']==src['goal'],'seek')
            if s not in active:
                open_exec(s,t,src,None,None,d['origin'])
                items.append((dict(kind='cache',frame=t,slot=i,job=game,seat=s,ticket=src['row']['ticket'],
                                   executionSeq=counts[s],sourceSeq=src['row']['seq']),None))
            x=actions[s,active[s]]
            for channel in ('callback','callback_return','seek_return'):
                check(take(channel,t)==dict(seat=s,seq=active[s],goal=src['goal']),'callback',p)
            x['cb'].append(t)
            if x['row']['legal'] is not None:
                x['src']['row']['issued']=True
        else:
            check(knd=='enter','unbound event',p)
            outer[s]+=1
            check(d['call']==outer[s],'outer')
            if rr[p]['channel']=='return':
                ret=take('return',t)
                check(ret==dict(seat=s,call=outer[s],target=last[s]['goal']) and ret['target'],'cache')
                cacheHits+=1
                continue
            if rr[p]['channel']=='actions':
                expiry=take('actions',t)
                check(expiry['seq']==active.get(s) and expiry['start']<t and expiry['reason']=='native_deadline' and expiry['outcome']=='failed','expiry')
                close(expiry,s,t)
            before=take('before',t)
            prev=before['previous']
            check(before['seat']==s and prev==(None if s in active else closed.get((s,counts[s]))),'previous')
            if prev:
                old=actions[s,prev['seq']]
                check('delivered' not in old and prev['outcome']!='censored','delivery')
                old['delivered']=p
                source=old['src']['row']
                items.append((dict(kind='delivery',frame=t,slot=i,job=game,seat=s,ticket=source['ticket'],
                                   executionSeq=None,sourceSeq=source['seq']),None))
            env=take('route_inputs',t)
            check(k<len(decisions),'orphan input')
            tok,n,pick,mask,choiceLine=decisions[k]
            wire=parse(env['wire'])
            pkt=wire['packet']
            rank[s]+=1
            expected=dict(game=game,frame=t,seat=s,seq=counts[s]+1,call=rank[s])
            check(sha(env['wire'].encode())==env['binding'] and tok==dict(expected,binding=env['binding']),
                  'wire',p)
            row=take('ranks',t)
            legal=row['legal']
            check(set(wire)=={'context','packet'} and set(pkt)=={'version','rows'}
                  and all(set(x)=={'id','values'} for x in pkt['rows'])
                  and wire['context']==dict(expected,legal=legal,opening='dda-duty-27255',geometry=GEOM,origin=d['origin'])
                  and pkt['version']=='route-descriptor/1' and [x['id'] for x in pkt['rows']]==legal
                  and row['id']==ids[int(s[1])] and row['room']==d['origin'] and row['frame']==t
                  and row['episode']==game and row['seat']==s and row['seq']==tok['seq']
                  and row['previousSeq']==(prev['seq'] if prev else None),'rank',p)
            if graph is not None:
                reachable=domain(graph,d['origin'])
                check(legal==list(reachable) and all((x['values'][3],x['values'][5])==reachable[x['id']]
                    for x in pkt['rows']),'ordered topology',p)
            flags=[True]*len(legal)
            check((mask is None or encode(mask)==encode(flags)) and
                  n['maskHash']==sha(encode(flags).rstrip()) and
                  row['pick']['actual']==pick['target']==(legal[pick['index']] if legal else 0),
                  'bound action',p)
            event=dict(kind='new',job=game,slot=i,k=k,frame=t,seat=s,seq=tok['seq'],call=rank[s],
                       legal=legal,mask=flags,rows=[x['values'] for x in pkt['rows']],counter=n['counter'],
                       consumed=True,issued=False if legal else None)
            event['ticket']=binding(h,i,event)
            resp={f:n[f] for f in ('counter','draw','evaluation')}
            items.append((event,dict(resp,consumedIndex=pick['index'],actual=pick['target'])))
            last[s]=dict(goal=pick['target'],row=event)
            loc.append(dict(choiceE=choiceLine,inputR=p-1,wire=tok['binding'],counter=n['counter']))
            k+=1
            if legal:
                open_exec(s,t,last[s],legal,row['previousSeq'],d['origin'])
                if rr[p]['channel']=='actions':
                    close(take('actions',t),s,t)
            check(take('return',t)==dict(call=outer[s],seat=s,target=pick['target'] or None),'return',p)
    check(not active and len(actions)==len(closed) and k==len(decisions) and
          rr[-3]['data']==dict(episode=game,end=T,sampled=T,counts={s:counts[s] for s in SEATS},lost=False,fallbacks=0),
          'unfinished')
    items.append((dict(kind='end',slot=i,job=game,frame=T,count=k,reward=1 if end['win'] else -1,complete=True),None))
    return items,dict(lines=loc,cacheReturns=cacheHits,callbacks=sum(len(a['cb']) for a in actions.values()),
                      closed=len(closed),delivered=sum('delivered' in a for a in actions.values()))


def decode_slot(h,i,source,ev,rr):
    """The first terminal is derived from sampled rows before consulting the signed result."""
    name=h['jobs'][i]
    pid=source['pid']
    ids=source['actors']
    check(h['namespace'] in (RAW,TOY) and source['slot']==i and source['episode']==name and
          source['batch']==h['batch'] and source['parent']==PARENT and source['scope']==h['namespace']
          and source['status']=='PASS' and source['authorized'] is False and source['updates']==0
          and number(pid) and pid>0,'source')
    boot=single(ev,'boot')['data']
    check((boot.get('fixture') is True if h['namespace']==TOY else
           'fixture' not in boot and boot.get('sha')==source['exe'] and len(source['exe'])==64),'fixture barrier')
    bound=single(ev,'binding')['data']
    check([x['kind'] for x in ev[:2]]==['boot','binding'] and bound['episode']==name and bound['policy']==PARENT['model'] and bound['state']==PARENT['state']
          and bound['cursor']==h['start'] and bound['slot']==i and bound['batch']==h['batch'],'loaded parent')
    if h['namespace']==RAW:
        check(ev[-1]['kind']=='done' and ids==[31,52,88] and
              all(x['kind'] not in ('test','fixture') for x in ev),'native lineage')
    final,entries=terminal(ev,pid,name,ids)
    choices=requests(ev,entries,h,i)
    graph=single(ev,'graph')['data'] if h['namespace']==RAW else None
    if graph is not None:
        check(key(graph)==source['graph'] and single(ev,'loaded')['data']['level']=='dda-duty-27255',
              'scenario')
    items,links=runtime(h,i,ids,rr,choices,final,graph)
    check(encode(source['at90'])==encode(dict(ticks=final['ticks'],win=final['win'])) and
          source['count']==len(entries),'signed terminal')
    proof=dict(scope=h['namespace'],pid=pid,stream=key(items),source=key(source),
               events=key(ev),runtime=key(rr),first=final,**links)
    return dict(header=h,slot=i,job=name,items=items,proof=proof)


def read_pair(cp,h,slots):
    check((encode(h)==encode(PLAN) or h['namespace']==TOY) and h['start']==229,'plan')
    check(len(slots)==2 and sorted(x[0]['slot'] for x in slots)==[0,1],'missing slot')
    check(len({x[0]['pid'] for x in slots})==2,'same process')
    jobs=[decode_slot(h,d['slot'],d,e,r) for d,e,r in slots]
    batch=merge(cp,h,jobs)
    proofs=[u['proof'] for u in sorted(jobs,key=lambda b:b['slot'])]
    prep=prepare_step(cp,h,batch,[key(x) for x in proofs])
    return dict(scope=h['namespace'],mode='REVIEW_ONLY',batch=batch,authorized=False,updates=0,
                parent=h['parent'],plan=key(h),proofs=proofs,prepared=prep)


def review_zip(archive,manifest,pin):
    return unpack(archive,manifest,pin,PLAN)


def unpack(archive,manifest,pin,h):
    """Future only. A per-package mapping of already signed paths, never an optimizer permit."""
    from zipfile import ZipFile
    from io import BytesIO
    from frozen import parent
    check(sha(manifest)==pin,'external digest')
    review=parse(manifest)
    check(review['schema']=='pair-review/129' and encode(review['plan'])==encode(h) and
          review['zip']==sha(archive) and len(review['slots'])==2,'review manifest')
    with ZipFile(BytesIO(archive)) as z:
        check(len(z.namelist())==len(set(z.namelist())),'ambiguous member')
        used=set()
        def member(ref):
            n=ref['path']
            check(n not in used and not n.startswith('/') and '..' not in n.split('/'),'overlap')
            used.add(n)
            b=z.read(n)
            check(sha(b)==ref['sha256'],'member',n)
            return b
        overall=parse(member(review['receipt']))
        if h['namespace']==RAW:
            check('fixture' not in overall and overall['boots']==overall['starts']==2 and
                  overall['retries']==0,'batch lineage')
        check(overall['status']=='PASS' and overall['accepted']==2 and overall['training'] is False and
              overall['authorized'] is False and overall['updates']==0 and overall['technicalPass'] is True,
              'batch receipt')
        check(len(overall['units'])==2 and sorted(x['receipt'] for x in overall['units'])==
              sorted(x['receipt']['sha256'] for x in review['slots']),'unit pins')
        slots=[]
        for group in review['slots']:
            src=group['source']
            receipt=parse(member(group['receipt']))
            result=parse(member(group['round']))
            ev=lines(member(group['events']))
            rr=lines(member(group['runtime']))
            if h['namespace']==RAW:
                check('fixture' not in receipt and 'fixture' not in result and result['arm']=='L'
                      and receipt['process'] is True and receipt['boot']==receipt['starts']==1
                      and receipt['episodes'][0]['clearedTables'] is True,'process lineage')
            check(receipt['status']=='PASS' and receipt['pid']==src['pid']==result['pid'] and
                  receipt['activeTablesEmpty'] is True and receipt['authorized'] is False and receipt['updates']==0 and
                  len(receipt['episodes'])==1 and receipt['episodes'][0]['game']==src['episode'] and
                  receipt['episodes'][0]['record']==group['round']['sha256'] and
                  result['binding']==single(ev,'binding')['data'] and
                  result['episode']==src['episode'] and result['verdict']['complete'] is True and
                  result['verdict']['win'] is src['at90']['win'] and result['verdict']['ticks']==src['at90']['ticks']
                  and result['trainingEligible'] is True and result['authorized'] is False and result['updates']==0,
                  'unit receipt')
            for k in ('route_inputs','ranks','actions','closure'):
                check(lines(member(group[k]))==[x['data'] for x in rr if x['channel']==k],'sidecar',k)
            slots.append((src,ev,rr))
    out=read_pair(parent(),h,slots)
    units=[x['receipt']['sha256'] for x in sorted(review['slots'],key=lambda x:x['source']['slot'])]
    return dict(out,review=pin,zip=review['zip'],receipt=review['receipt']['sha256'],unitReceipts=units,
                evidenceKey=key([pin,review['zip'],units,out['prepared']]))
