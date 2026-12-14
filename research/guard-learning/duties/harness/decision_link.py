"""N8 ordered mirror adapter. Consumer hooks see only project(), never the audit envelope."""
import ast
from functools import lru_cache
import json
from pathlib import Path

from harness import experience as legacy, route_events as route
from harness.action_replay import Feedback, Observation, View
from harness.action_rollout import assemble
from harness.experience import SEATS, check, encode, fields, key

VERSION='n8-linked-observations/1'


@lru_cache(None)
def referee():
    # Extract only the original pure judge. The surrounding module imports game-side tooling.
    p=Path(__file__).with_name('room_proxy.py')
    funcs=[n for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef)
           and n.name in ('hunter_end','check')]
    scope={}
    exec(compile(ast.Module(body=funcs,type_ignores=[]),str(p),'exec'),scope)
    return scope['hunter_end']


def project(obs,previous,last):
    c=obs['context']
    fb=None if previous is None else Feedback(previous['target'],previous['issued'] is not None,
        previous['outcome'],previous['reason'],previous['end']-previous['start'])
    own=legacy.tensor(View(Observation(c['origin'],tuple(c['legal']),fb),last))
    return dict(version=VERSION,personal=own,candidates=route.model_input(obs))


def games(lines,episodes):
    """Split the single ordered journal. Neither file order across channels nor frame ties are joins."""
    it=iter(lines)
    seen=set()
    for game in episodes:
        name=game['game']
        check(name not in seen,'duplicate episode')
        seen.add(name)
        rows=[]
        for line in it:
            row=json.loads(line)
            fields(row,'episode','frame','channel','data')
            check(row['episode']==name,'cross-episode data')
            rows.append(row)
            if row['channel']=='endpoint':
                break
        check(rows and rows[-1]['channel']=='endpoint','missing endpoint marker')
        yield game,rows
    check(next(it,None) is None,'trailing episode')


def events(g,rows):
    """Incremental receiver. Emit observation before reading the rank or any later record."""
    name=g['game']
    script=g.get('ops')  # Optional in a streaming receiver. The independent study always checks it.
    opening=dict(kind='open',schema=legacy.SCHEMA,task=legacy.TASK,game=name,
                 opening=g['opening'],geometry=g['geometry'],round=92,source='synthetic',
                 clock=legacy.CLOCK,seats=list(SEATS))
    writer=route.Recorder(None)
    slots={k:dict(n=0,calls=0,ranks=0,closed=[],executions={},last=None,target=None) for k in SEATS}
    actions=[]
    channel=None
    step=frame=0
    op=choice=pending=closure=None
    expected=[]
    def emit(kind,**data):
        return dict(kind=kind,game=name,frame=frame,**data)
    for row in rows:
        prev_channel=channel
        check(prev_channel!='endpoint','after terminal')
        channel,d=row['channel'],row['data']
        check(row['episode']==name and frame<=row['frame']<=5400,'episode or clock')
        frame=row['frame']
        if expected:
            check(channel==expected.pop(0),'missing or reordered event '+channel)
        if prev_channel is None:
            check(channel=='starts' and frame==0,'no start')
        if channel=='starts':
            check(prev_channel is None and d['episode']==name and len(set(d['ids']))==len(d['ids'])==2,'start')
            ids=d['ids']
            yield dict(**opening,link=VERSION,trainable=False)
        elif channel=='world':
            check(choice is None and pending is None and closure is None and d['index']==step+1
                  and (script is None or (step<len(script) and d['op']==script[step]))
                  and d['op'][0]==frame and d['op'][1] in (0,1),'script order')
            step+=1
            op=d['op'][2]
            seat=SEATS[d['op'][1]]
            slot=slots[seat]
            if op=='choose':
                expected=['enter']
            if op=='seek':
                check(slot['target'] is not None,'missing goal')
                expected=['execution'] if len(slot['closed'])==slot['n'] else ['callback']
        elif channel=='enter':
            slot['calls']+=1
            check(op=='choose' and prev_channel=='world' and d['seat']==seat and
                  d['call']==slot['calls'],'outer call')
            choice=d
        elif channel=='before':
            check(choice and d['seat']==seat and prev_channel in ('enter','actions'),'receipt outside choice')
            previous=slot['closed'][-1] if slot['n'] and len(slot['closed'])==slot['n'] else None
            check(d['previous']==previous and (not previous or previous['outcome']!='censored'),'false delivery')
            expected=['route_inputs','ranks']
        elif channel=='route_inputs':
            check(choice and prev_channel=='before','missing snapshot')
            c,_=route.unpack(d)
            slot['ranks']+=1
            check((c['seat'],c['call'],c['seq'],c['frame'],c['origin'])==
                  (seat,slot['ranks'],slot['n']+1,frame,choice['origin']),'call identity')
            ticket,_=route.before_rank(writer,d,opening)
            obs=writer.pending
            view=project(obs,previous,slot['last'])
            check(not c['legal'] or view['candidates']['usable'],'incomplete descriptors')
            entry=emit('input',seat=seat,outer=choice['call'],call=c['call'],proposed=c['seq'],
                       binding=d['binding'],ticket=ticket,context=c,previousSeq=previous['seq'] if previous else None,
                       delivery=key(previous) if previous else None,model=view)
            handle=key(entry)
            yield entry
        elif channel=='ranks':
            check(prev_channel=='route_inputs' and d['id']==ids[SEATS.index(seat)] and
                  d['previousSeq']==entry['previousSeq'],'rank delivery')
            route.after_rank(writer,ticket,d)
            selected=d['pick']['actual']
            check(bool(selected)==bool(d['legal']),'invalid selection')
            if selected:
                slot['last']=selected
                pending=dict(seat=seat,seq=d['seq'],origin=c['origin'],goal=selected,legal=c['legal'])
                expected=['execution']
                yield emit('select',seat=seat,seq=d['seq'],ticket=handle,index=c['legal'].index(selected),target=selected)
            else:
                expected=['return']
                yield emit('empty',seat=seat,ticket=handle)
        elif channel=='execution':
            seq=slot['n']+1
            ranked=d['legal'] is not None
            if ranked:
                check(prev_channel=='ranks' and pending==d,'execution misbound')
            else:
                check(op=='seek' and prev_channel=='world' and slot['last']==slot['target']==d['goal'] and
                      len(slot['closed'])==slot['n'] and pending is None,'not a cached resumption')
                expected=['callback']
            check(d['seat']==seat and d['seq']==seq,'execution order')
            slot['n']=seq
            x=emit('start',seat=seat,seq=seq,origin=d['origin'],target=d['goal'],legal=d['legal'],
                   ticket=handle if ranked else None,previousSeq=entry['previousSeq'] if ranked else None)
            slot['executions'][seq]=(x,[])
            pending=None
            yield x
        elif channel=='return':
            check(choice and d['seat']==seat and d['call']==choice['call'] and not pending,'return order')
            cached=prev_channel=='enter'
            check(d['target']==(slot['target'] if cached else selected or None),'choice returned')
            slot['target']=d['target']
            if cached:
                check(d['target'] is not None,'unsupported non-planning call')
                yield emit('cache',seat=seat,outer=d['call'],target=d['target'])
            choice=None
        elif channel=='callback':
            check(op=='seek' and prev_channel in ('world','execution') and d['seat']==seat and
                  d['seq']==slot['n']>len(slot['closed']) and d['goal']==slot['target'],'callback mismatch')
            action,requests=slot['executions'][d['seq']]
            check(d['goal']==action['target'] and (not requests or requests[-1]<frame),'request retry')
            requests.append(frame)
            expected=['seek_return']
            yield emit('request',seat=seat,seq=d['seq'],target=d['goal'],attempt=len(requests))
        elif channel=='seek_return':
            check(prev_channel=='callback' and d==dict(seat=seat,seq=slot['n'],goal=slot['target']),'failed callback')
        elif channel=='actions':
            a=d['actor']
            s=slots[a]
            check(d['episode']==name and d['seq']==len(s['closed'])+1<=s['n'] and d['end']==frame,'closure order')
            x,requests=s['executions'][d['seq']]
            check(all(d[k]==x[k] for k in ('seq','origin','target','legal','previousSeq')) and
                  x['frame']==d['start'] and d['requests']==len(requests) and
                  d['issued']==(requests[0] if requests else None),'closure evidence')
            s['closed'].append(d)
            actions.append(d)
            yield emit('close',seat=a,seq=d['seq'],receipt=key(d),outcome=d['outcome'],reason=d['reason'],
                       issued=d['issued'],requests=len(requests))
        elif channel=='closure':
            check(not closure and not choice and not pending and d['episode']==name and
                  d['sampled']==frame==d['end']==g['end'] and d['lost']==g['lost'] and not d['fallbacks']
                  and (script is None or step==len(script)) and d['counts']=={a:s['n'] for a,s in slots.items()},'closure')
            closure=d
            expected=['senses','positions','endpoint']
        elif channel in ('senses','positions'):
            check(closure and d['episode']==name,'telemetry')
        elif channel=='endpoint':
            check(closure and d==g['endpoint'] and d['episode']==name and d['hunters']==ids
                  and d['entrant'] not in ids and (d['at90'] is None)==closure['lost'],'referee binding')
            won=None
            if not closure['lost']:
                t,win,_=referee()(d,d['at90'],5400)
                check(t==frame>0,'referee clock')
                won=bool(win)
            team=dict(episode=name,actors=list(SEATS),counts=closure['counts'],end=frame,
                      truncated=closure['lost'],won=won,layout=g['geometry'])
            assemble([team],actions)
            writer.finish()
            yield emit('verdict',won=won,truncated=closure['lost'],counts=team['counts'],source=key(d))
        else:
            raise ValueError('unexpected channel '+channel)
    check(not expected and channel=='endpoint','incomplete history')


def convert(lines,episodes,sink):
    for g,rows in games(lines,episodes):
        for event in events(g,rows):
            sink.write(encode(event))


def readback(lines,episodes,raw):
    """Always rebind the persisted events to their source before use."""
    it=iter(lines)
    for g,rows in games(raw,episodes):
        for item in events(g,rows):
            check(next(it,None)==encode(item),'event evidence mismatch')
            yield item
    check(next(it,None) is None,'duplicate suffix')
