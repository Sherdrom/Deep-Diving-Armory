"""Separate provenance/admission from tensor decoding. Never import code from a record."""
import json
from pathlib import Path
from whole import SEATS,need,keys,same,sha,digest,read,episode,h

# External reviewer owns the approved batch manifest digests. A supplied self-hash
# or an edited receipt can never add to this set. This release authorizes none.
AUTHORIZED=frozenset()
OLD_KEY='p112-27255-01'
OLD_RECORD='5d8c1ee11b42b0a24974ad9ed87b412cee51e61a41549277946e0cfdfca0fc16'
OLD_RECEIPT='754f03c3527b485d4a5acca469c18cc60196327788bbf059c26a1921f5a2df23'
TESTS={
    'testflow':('1ac5bdd2127f1ba0e17a8f47e57070e6bc2a398cae74057ed1df0d08f32e0ea1',
                '7941df779e23aa74f85651d1801c26409d0d89795871c5fcad42917f9675ca74'),
    'testzero':('a96e4659e3aeeecbeec5fd96526a6b824be53f93fcde4eb95795169534697af9',
                '19e898f0ea0379b2d4fac544ef1af5b0d95cd1dfc36d1a593a8960c896ff14f2')}
COLUMNS='own_age24 received_age24 reservation_age5 inverse_hops neighbor_age24 degree5'.split()


def stored(f,pin):
    b=f.read_bytes()
    need(sha(b)==pin,'file digest '+f.name)
    return json.loads(b,object_pairs_hook=h.strict)


def admit(record,receipt):
    need(record['episode']==receipt['episode'] and digest(record)==receipt['record'],'record/receipt')
    if record['episode']==OLD_KEY or receipt['record']==OLD_RECORD or digest(receipt)==OLD_RECEIPT:
        raise ValueError('112 PARTIAL: incomplete judge, both training flags false, permanently excluded')
    need(record['source']=='native-development' and not record['episode'].startswith('fixture-'),'fixture isolation')
    need(receipt['status']=='PASS' and record['trainable'] is True and receipt['trainingEligible'] is True
         and record['verdict']['complete'] is True,'ineligible native')


def terminal(r,receipt,events):
    v=r['verdict']
    state=receipt['result']['states']
    samples=[i for i,x in enumerate(events,1) if x['kind']=='sample']
    endpoints=[i for i,x in enumerate(events,1) if x['kind']=='endpoint']
    need(v['source']=='107/at90' and v['complete'] is True and state['quality']=='complete' and
         not state['missing'] and not state['gaps'] and state['terminal'] is True and
         state['polls']==v['pollDigest'] and state['complete']==state['samples']==len(samples) and
         samples==v['samples'] and endpoints==[v['line']] and 2<=len(samples)<=181,'judge completeness')
    actors=r['actors']
    need(len(actors)==len(set(actors))==3 and actors==receipt['result']['ids'],'actors')
    for i,j in enumerate(samples):
        ev=events[j-1]
        a,b,e=ev['data']['positions']
        need(ev['tick']==30*i and all((a,b,e)) and [a['id'],b['id'],e['id']]==actors and
             len(ev['data']['raw'])==3 and not any(x['removed'] for x in (a,b,e)),'raw coverage')
        win=(e['dead'] or e['down']) and e['last'] in actors[:2]
        done=win or e['dead'] or (a['dead'] and b['dead']) or i==180
        need(done==(i==len(samples)-1),'first terminal')
    end=events[v['line']-1]
    need(samples[-1]<v['line'] and state['ticks']==v['ticks']==end['tick']==ev['tick'] and
         end['data']['terminal'] is True and state['win'] is v['win'] is end['data']['win'] is win and
         end['data']['states']==v['states']==[dict(id=x['id'],dead=x['dead'],down=x['down'],hull=x['hull'],
            removed=x['removed'],lastattacker=x['last'],captured=x['captured']) for x in (a,b,e)],'endpoint binding')
    return 1 if win else -1


def decode(folder,r,receipt,model,start,rule=None):
    """Only called after independent hashes are pinned. Retain one terminal per team."""
    life=rule=='n8-single-life/1'
    need(r['schema']==('ordered-six-episode/2' if life else 'ordered-six-episode/1') and r['columns']==COLUMNS and r['seed']==h.SEED and
         r['model']==digest(model) and r['initialCursor']==start and r['pid']==receipt['result']['pid'],'behavior start')
    def journal(name):
        data=(folder/name).read_bytes()
        need(sha(data)==receipt['raw'][name]==r['evidence'][name],'journal identity')
        return [json.loads(x,object_pairs_hook=h.strict) for x in data.splitlines()]
    events=journal('events.jsonl')
    raw=journal('runtime.jsonl')
    game=r['episode']
    need(all(e['pid']==r['pid'] and e['game'] in ('',game) for e in events) and
         all(x['episode']==game and x['ordinal']==i for i,x in enumerate(raw,1)),'journal scope')
    need([e['kind'] for e in events[:2]]==['boot','binding'] and events[-1]['kind']=='done' and
         [e['data'] for e in events if e['kind']=='binding']==[dict(episode=game,cursor=start,
          policy=r['model'],state=r['checkpoint'])] and events[-1]['data']['cursor']==r['nextCursor'],'binding')
    requests=r['requests']
    need([q['input'] for q in requests]==[i for i,x in enumerate(raw,1) if x['channel']=='route_inputs'] and
         [q['neural'] for q in requests]==[i for i,x in enumerate(events,1) if x['kind']=='neural']
         and [q['choice'] for q in requests]==[i for i,x in enumerate(events,1) if x['kind']=='choice'],'request coverage')
    def data(i,channel):
        need(type(i) is int and 0<i<=len(raw) and raw[i-1]['channel']==channel,channel)
        return raw[i-1]['data']
    stream=[]
    previous={}
    bindings={}
    lookup={q['input']:q for q in requests}
    for i,row in enumerate(raw,1):
        x=row['data']
        if row['channel']=='execution' and x['legal'] is None:
            src,seq=bindings[x['seat'],x['goal']]
            stream.append(dict(kind='cache',sourceSeq=seq,executionSeq=x['seq'],seat=x['seat'],
                               frame=row['frame'],binding=src,target=x['goal']))
        if i not in lookup:continue
        q=lookup[i]
        c=q['context']
        a,n,goal=q['seat'],q['seq'],q['target']
        wire=json.loads(x['wire'],object_pairs_hook=h.strict)
        out=events[q['neural']-1]['data']
        choice=events[q['choice']-1]['data']
        need(same(wire,dict(context=c,packet=q['packet'])) and q['wire']==x['binding']==out['ticket']['binding']
             and same(out['ticket'],q['ticketData']) and digest(out['ticket'])==q['ticket']
             and choice['ticket']==out['ticket'] and q['choice']==q['neural']+1,'ticket provenance')
        need(all(same(q[k],out[k]) for k in ('counter','draw','probability','index','target')) and
             all(same(c[k],q[k]) for k in ('seat','call','seq','frame')) and q['frame']==row['frame']
             and same(choice['index'],q['consumed']) and same(choice['index'],q['index'])
             and goal==choice['target'] and q['count']==len(c['legal']) and q['pg'] is (sum(q['mask'])>1),'consumption')
        rank=data(q['rank'],'ranks')
        prev=q['previous']
        need(rank['pick']['actual']==goal and rank['legal']==c['legal'] and rank['seat']==a and
             data(q['before'],'before')==dict(seat=a,previous=prev) and
             data(q['returnLine'],'return')['target']==(goal or None),'rank/return')
        if prev:
            need(prev==previous[a,prev['seq']] and prev['seq']==n-1 and prev['end']<=q['frame'],'personal feedback')
        action=q['action']
        issued=None
        if c['legal']:
            ex=data(action['execution'],'execution')
            close=data(action['close'],'actions')
            cb=q['callbacks']
            need(ex==dict(seat=a,seq=n,origin=c['origin'],goal=goal,legal=c['legal']) and
                 q['closure']==close and close['actor']==a and close['episode']==game and close['seq']==n and
                 close['target']==goal and close['legal']==c['legal'] and close['start']==q['frame'] and
                 close['end']==raw[action['close']-1]['frame']<=r['verdict']['ticks'],'lifecycle')
            need(cb==[j for j,v in enumerate(raw,1) if v['channel']=='callback' and
                 v['data']['seat']==a and v['data']['seq']==n] and len(cb)==close['requests'] and
                 close['issued']==(raw[cb[0]-1]['frame'] if cb else None) and
                 all(data(j,'callback')==data(j+1,'callback_return')==data(j+2,'seek_return')==
                     dict(seat=a,seq=n,goal=goal) for j in cb),'dispatch')
            issued=bool(cb)
            previous[a,n]=close
            bindings[a,goal]=(q['wire'],n)
            delivery=action['receivedAt']
            if delivery:
                need(action['close']<delivery and data(delivery,'before')==dict(seat=a,previous=close) and
                     lookup[delivery+1]['seat']==a and lookup[delivery+1]['seq']==n+1,'receipt')
        else:need(action is None and q['closure'] is None and not q['callbacks'],'empty lifecycle')
        req={k:c[k] for k in ('game','seat','frame','seq','origin','legal')}
        req.update(wire=x['wire'],mask=q['mask'],counter=q['counter'])
        stream.append(dict(kind='sample',case='ordered-six',request=req,output=out,issued=issued,consumed=True))
    if life:
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'probe113'))
        from life import settle
        reward=settle(r,events,rule)
    else:
        reward=terminal(r,receipt,events)
    item=episode(game,stream,reward,start,model)
    need(item[0]['next']==r['nextCursor'] and item[3]<=r['verdict']['ticks'],'final cursor')
    return item


def fixture(p,name,cp,anchor):
    record,receipt=TESTS[name]
    folder=p/name
    r=stored(folder/'episode.json',record)
    s=stored(folder/'receipt.json',receipt)
    need(r['source']=='fixture-only' and s['status']=='FIXTURE_ONLY' and r['trainable'] is False
         and s['trainingEligible'] is False and s['record']==record and r['checkpoint']==anchor.state,'fixture identity')
    info,_,reward,_=decode(folder/'fixture',r,s,anchor.restore(cp),anchor.start)
    return dict(info,delivered=sum(q['previous'] is not None for q in r['requests']),
                terminals=1,reward=reward,scope='decode-only',sha=record)


def native(cp,anchor,grant,expected):
    """A reviewer must pin this exact plan, receipts and independent judgments out of band."""
    model=anchor.restore(cp)
    keys(grant,'schema state policy start entries')
    need(grant['schema']=='native-grant/1' and expected==digest(grant) and expected in AUTHORIZED,
         'no current native authorization')
    need((grant['state'],grant['policy'],grant['start'])==(anchor.state,anchor.policy,anchor.start),'grant anchor')
    cursor=anchor.start
    games=[]
    seen=set()
    for item in grant['entries']:
        keys(item,'folder journal episode plan source freeze record receipt verdict')
        p=Path(item['folder'])
        name=item['episode']
        need(name not in seen and name and item['journal'].isalnum(),'grant key')
        seen.add(name)
        job,=stored(p/'jobs.json',item['plan'])
        stored(p/'source.json',item['source'])
        stored(p/'freeze.json',item['freeze'])
        r=stored(p/'episode.json',item['record'])
        s=stored(p/'receipt.json',item['receipt'])
        admit(r,s)
        need(job['episode']==r['episode']==name and s['freeze']==item['freeze'] and
             digest(r['verdict'])==item['verdict'] and r['checkpoint']==anchor.state,'reviewed source')
        games.append(decode(p/item['journal'],r,s,model,cursor,job.get('lifeRule')))
        cursor=games[-1][0]['next']
    return games
