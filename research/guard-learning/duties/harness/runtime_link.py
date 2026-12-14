"""N8 runtime journal v1. A receiver needs only registration, ordered native taps, then the referee."""
from hashlib import sha256
import json
import sys

from harness import experience as legacy, route_events as route
from harness.decision_link import project, referee
from harness.action_rollout import assemble
from harness.experience import SEATS, check, encode, fields, key, uint

VERSION='n8-runtime-link/1'


def stream(messages):
    """Yield each personal input before pulling the next message. Consume through EOF before acceptance."""
    it=iter(messages)
    games=set()
    for registration in it:
        fields(registration,'game','opening','geometry','hunters','entrant','version','source')
        g=registration
        ids=g['hunters']
        name=g['game']
        check(name not in games and name and g['version']==VERSION and g['source']=='synthetic'
              and len(ids)==2 and len(set(ids+[g['entrant']]))==3 and all(uint(i) and i for i in ids+[g['entrant']]),
              'opening registration')
        games.add(name)
        yield from episode(g,it)
    check(games,'empty stream')


def episode(g,it):
    name,ids=g['game'],g['hunters']
    frame=serial=0
    slots={s:dict(outer=0,rank=0,last=None,target=None,starts=[],closed=[]) for s in SEATS}
    actions=[]
    writer=route.Recorder(None)
    opening=dict(kind='open',schema=legacy.SCHEMA,task=legacy.TASK,game=name,opening=g['opening'],
                 geometry=g['geometry'],round=93,source=g['source'],clock=legacy.CLOCK,
                 seats=list(SEATS),link=VERSION,trainable=False)

    def pull(*allowed,nested=True):
        nonlocal frame,serial
        row=next(it,None)
        fields(row,'episode','ordinal','frame','channel','data')
        serial+=1
        t=row['frame']
        check(row['episode']==name and row['ordinal']==serial and uint(t) and frame<=t<=5400 and
              (not nested or t==frame) and row['channel'] in allowed,'order/clock/scope '+str(serial))
        frame=t
        return row['channel'],row['data']

    def emit(kind,**d):
        return dict(kind=kind,game=name,frame=frame,**d)

    def finish(d,actor=None):
        a=d['actor']
        s=slots[a]
        check(actor in (None,a) and d['episode']==name and d['seq']==len(s['closed'])+1<=len(s['starts'])
              and d['end']==frame,'receipt order')
        x,sent=s['starts'][d['seq']-1]
        check(all(x[k]==d[k] for k in ('origin','target','legal','previousSeq'))
              and d['start']==x['frame'] and d['requests']==len(sent) and
              d['issued']==(sent[0] if sent else None),'receipt binding')
        s['closed'].append(d)
        actions.append(d)
        return emit('close',seat=a,seq=d['seq'],receipt=key(d),outcome=d['outcome'],
                    reason=d['reason'],issued=d['issued'],requests=len(sent))

    def start(a,origin,target,legal,ticket=None,prev=None):
        _,d=pull('execution')
        n=len(slots[a]['starts'])+1
        check(d==dict(seat=a,seq=n,origin=origin,goal=target,legal=legal) and origin>0 and
              target>0 and origin!=target,'execution origin/rank')
        event=emit('start',seat=a,seq=n,origin=origin,target=target,legal=legal,ticket=ticket,previousSeq=prev)
        slots[a]['starts'].append((event,[]))
        return event

    _,d=pull('starts')
    check(d['episode']==name and d['ids']==ids,'roster')
    yield opening
    while True:
        kind,d=pull('enter','seek_enter','switches','actions','closure',nested=False)
        if kind=='closure':
            closure=d
            break
        if kind=='actions':
            yield finish(d)
            continue
        if kind=='switches':
            s=slots[d['actor']]
            check(d['episode']==name and d['frame']==frame and len(s['closed'])<d['seq']==len(s['starts']),'switch')
            continue
        a=d['seat']
        s=slots[a]
        n=len(s['starts'])
        live=n>len(s['closed'])
        if kind=='seek_enter':
            target=d['goal']
            check(target==s['target']==s['last'] and target and d['active']==(n if live else 0),'seek scope')
            if not live:
                yield start(a,d['origin'],target,None)
                n+=1
            x,sent=s['starts'][-1]
            check(target==x['target'] and (not sent or sent[-1]<frame),'target or repeat dispatch')
            for tag in ('callback','callback_return','seek_return'):
                _,ev=pull(tag)
                check(ev==dict(seat=a,seq=n,goal=target),'callback or Dispatch return')
            sent.append(frame)
            yield emit('request',seat=a,seq=n,target=target,attempt=len(sent))
            continue

        s['outer']+=1
        check(d['call']==s['outer'] and d['origin']>0,'Choose entry')
        kind,v=pull('before','return','actions')
        if kind=='return':
            check(v==dict(seat=a,call=d['call'],target=s['target']) and s['target'],'unsupported return')
            yield emit('cache',seat=a,outer=d['call'],target=s['target'])
            continue
        if kind=='actions':
            yield finish(v,a)
            _,v=pull('before')
        prev=s['closed'][-1] if n and len(s['closed'])==n else None
        check(v==dict(seat=a,previous=prev) and (not prev or prev['outcome']!='censored'),'false delivery')
        _,wire=pull('route_inputs')
        s['rank']+=1
        ticket,_=route.before_rank(writer,wire,opening)
        obs=writer.pending
        c=obs['context']
        check((a,frame,d['origin'],s['rank'],n+1)==tuple(c[k] for k in ('seat','frame','origin','call','seq')),
              'ranking identity')
        legal=c['legal']
        check(obs['status']==('complete' if legal else 'empty'),'missing descriptors')
        entry=emit('input',seat=a,outer=d['call'],call=s['rank'],proposed=n+1,binding=wire['binding'],
                   ticket=ticket,context=c,previousSeq=prev['seq'] if prev else None,
                   delivery=key(prev) if prev else None,model=project(obs,prev,s['last']))
        handle=key(entry)
        yield entry
        _,rank=pull('ranks')
        check(rank['id']==ids[SEATS.index(a)] and rank['previousSeq']==entry['previousSeq'],'rank identity')
        route.after_rank(writer,ticket,rank)
        target=rank['pick']['actual']
        check(bool(target)==bool(legal),'empty selection')
        s['target']=target or None
        if legal:
            s['last']=target
            yield emit('select',seat=a,seq=n+1,ticket=handle,index=legal.index(target),target=target)
            yield start(a,d['origin'],target,legal,handle,entry['previousSeq'])
            if len(s['closed'])<n:
                _,result=pull('actions')
                yield finish(result,a)
        else:
            yield emit('empty',seat=a,ticket=handle)
        _,ret=pull('return')
        check(ret==dict(seat=a,call=d['call'],target=s['target']),'Choose return')

    counts={a:len(s['starts']) for a,s in slots.items()}
    check(closure['episode']==name and closure['end']==closure['sampled']==frame and not closure['fallbacks']
          and closure['counts']==counts=={a:len(s['closed']) for a,s in slots.items()},'incomplete capture')
    for channel in ('senses','positions'):
        _,meta=pull(channel)
        check(meta['episode']==name,'telemetry identity')
    writer.finish()
    final=next(it,None)
    fields(final,'judge','registration','source')
    ref=final['judge']
    check(final['source']=='independent-synthetic-at90/1' and final['registration']==key(g)
          and ref['episode']==name and ref['hunters']==ids and ref['entrant']==g['entrant']
          and (ref['at90'] is None)==closure['lost'],'endpoint scope')
    won=None
    if not closure['lost']:
        ticks,result,_=referee()(ref,ref['at90'],5400)
        check(ticks==frame>0,'endpoint clock')
        won=bool(result)
    team=dict(episode=name,actors=list(SEATS),counts=counts,end=frame,truncated=closure['lost'],
              won=won,layout=g['geometry'])
    assemble([team],actions)
    yield emit('verdict',truncated=closure['lost'],won=won,counts=counts,source=key(ref))


def receive(lines,sink):
    incoming=sha256()
    outgoing=sha256()
    def messages():
        for raw in lines:
            incoming.update(raw)
            yield json.loads(raw)
    for event in stream(messages()):
        line=encode(event)
        outgoing.update(line)
        sink(line)
    return dict(version=VERSION,incoming=incoming.hexdigest(),outgoing=outgoing.hexdigest(),trainable=False)


if __name__=='__main__':
    referee()
    # No access to plans, answers, environment files or process launch after imports.
    def guard(name,args):
        if name in ('open','subprocess.Popen','os.system') or name.startswith(('socket.','os.exec')):
            raise RuntimeError('stdin only')
    sys.addaudithook(guard)
    def send(data):
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
    # Pull handshake. A native rank or judge cannot already be buffered when the input is emitted.
    def pull_lines():
        while True:
            send(b"NEXT\n")
            raw=sys.stdin.buffer.readline()
            if not raw:
                return
            yield raw
    stamp=receive(pull_lines(),send)
    sys.stderr.buffer.write(encode(stamp))
