"""Append-only personal events. Only View and its masked projection are policy inputs."""
from dataclasses import asdict
from hashlib import sha256
import json

from harness.action_replay import Feedback,NoCounterfactual,Observation,View

SCHEMA='personal-events/1'
TASK='n8-patrol/1'
CLOCK='native-relative-frame/60Hz'
SEATS=('h0','h1')
COLUMNS=['equals_own_last_choice',None,None,None,None,None]
OUTCOMES={'completed':('entered',),'failed':('native_deadline',),
          'interrupted':('contact','policy_change','retry','reassigned'),
          'censored':('episode_end','record_lost')}


def check(condition,why):
    if not condition:
        raise ValueError(why)


def encode(value):
    return (json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def key(value):
    return sha256(encode(value)).hexdigest()


def fields(data,*keys):
    check(type(data) is dict and data.keys()==set(keys),'event fields')


def uint(n):
    return type(n) is int and n>=0


def tensor(view):
    """No room IDs, seat codes, frame numbers, ordinals, teacher scores or outcome labels."""
    prior=view.obs.previous
    local={'had_choice':view.last_target is not None,
           'origin_matches_last':None if view.last_target is None else view.obs.origin==view.last_target,
           'feedback_issued':None if prior is None else prior.issued,
           'feedback_outcome':None if prior is None else prior.outcome,
           'feedback_reason':None if prior is None else prior.reason,
           'feedback_frames':None if prior is None else prior.frames}
    values=[[None if view.last_target is None else int(c==view.last_target)]+[None]*5 for c in view.obs.legal]
    return dict(task=TASK,version='personal-view/1',local=local,known={k:v is not None for k,v in local.items()},
                columns=COLUMNS[:],values=values,mask=[[v is not None for v in row] for row in values])


class Stream:
    """Synchronous writer and checked decoder share the same causal state machine."""
    def __init__(self,sink=None):
        self.sink=sink
        self.games=set()
        self.game=None
        self.failed=False

    def begin(self,game,opening,geometry,source,round_id):
        self.accept(dict(schema=SCHEMA,task=TASK,kind='open',game=game,opening=opening,geometry=geometry,
                         source=source,round=round_id,clock=CLOCK,seats=list(SEATS)))

    def event(self,kind,frame,seat,seq,**payload):
        return self.accept(dict(game=self.game,kind=kind,frame=frame,seat=seat,seq=seq,payload=payload))

    def observe(self,frame,seat,seq,origin,legal):
        return self.event('observe',frame,seat,seq,origin=origin,legal=list(legal))

    def choose(self,frame,seat,seq,ticket,index,target):
        self.event('choose',frame,seat,seq,ticket=ticket,index=index,target=target)

    def issue(self,frame,seat,seq,target):
        self.event('issue',frame,seat,seq,target=target)

    def close(self,frame,seat,seq,target,outcome,reason):
        self.event('close',frame,seat,seq,target=target,outcome=outcome,reason=reason)

    def deliver(self,frame,seat,seq,previous_seq,result):
        self.event('deliver',frame,seat,seq,previous_seq=previous_seq,feedback=asdict(result))

    def finish(self,frame,won,truncated,counts):
        self.accept(dict(game=self.game,kind='verdict',frame=frame,won=won,truncated=truncated,counts=counts))

    def accept(self,row):
        check(not self.failed,'stream aborted')
        try:
            # Snapshot caller-owned lists, including the legal order, before exposing a decision.
            data=encode(row)
            out=self._next(json.loads(data))
            if self.sink is not None:
                self.sink.write(data)
            return out
        except Exception:
            self.failed=True
            raise

    def _next(self,row):
        kind=row['kind']
        if kind=='open':
            fields(row,'schema','task','kind','game','opening','geometry','source','round','clock','seats')
            check(self.game is None and row['game'] not in self.games and row['seats']==list(SEATS)
                  and (row['schema'],row['task'],row['clock'])==(SCHEMA,TASK,CLOCK),'identity or version')
            check(all(isinstance(row[k],str) and row[k].strip() for k in ('game','opening','geometry','source'))
                  and uint(row['round']),'source')
            self.game=row['game']
            self.games.add(self.game)
            self.frame=0
            self.slots={k:dict(n=0,stage='ready',last=None,closed=None,pending=None) for k in SEATS}
            self.deadline=None
            self.lost=False
            return
        frame=row['frame']
        check(self.game is not None and row['game']==self.game and uint(frame) and self.frame<=frame<=5400,
              'episode or clock')
        check(self.deadline in (None,frame),'censor past boundary')
        self.frame=frame
        if kind=='verdict':
            fields(row,'game','kind','frame','won','truncated','counts')
            check(type(row['truncated']) is bool and (not self.lost or row['truncated']) and
                  (row['won'] is None if row['truncated'] else type(row['won']) is bool),'terminal')
            check(all(s['stage'] in ('ready','censored') for s in self.slots.values())
                  and encode(row['counts'])==encode({k:s['n'] for k,s in self.slots.items()}),'unclosed or count')
            self.game=None
            return
        fields(row,'game','kind','frame','seat','seq','payload')
        seat,seq,p=row['seat'],row['seq'],row['payload']
        check(seat in self.slots and uint(seq) and seq>0,'seat or sequence')
        s=self.slots[seat]
        if kind in ('deliver','observe'):
            check(seq==s['n']+1,'local order')
            if kind=='deliver':
                fields(p,'previous_seq','feedback')
                fb=s['closed']
                check(s['stage']=='ready' and fb and uint(p['previous_seq']) and p['previous_seq']==s['n']
                      and fb.outcome!='censored' and fb.reason not in ('reassigned','retry') and
                      encode(p['feedback'])==encode(asdict(fb)),'delivery proof')
                s.update(stage='delivered',pending=fb,seen_at=frame)
                return
            fields(p,'origin','legal')
            check(s['stage']=='ready' or (s['stage']=='delivered' and s['seen_at']==frame),'observation order')
            candidates=p['legal']
            check(uint(p['origin']) and p['origin'] and type(candidates) is list and candidates and
                  all(uint(k) and k and k!=p['origin'] for k in candidates)
                  and len(set(candidates))==len(candidates),'legal order')
            view=View(Observation(p['origin'],tuple(candidates),s['pending']),s['last'])
            ticket=key(row)
            s.update(stage='seen',n=seq,view=view,start=frame,sent=None,pending=None,ticket=ticket)
            return dict(ticket=ticket,view=view,tensor=tensor(view))
        check(seq==s['n'],'action sequence')
        if kind=='choose':
            fields(p,'index','target','ticket')
            check(s['stage']=='seen' and frame==s['start'] and p['ticket']==s['ticket'] and
                  uint(p['index']) and p['index']<len(s['view'].obs.legal) and uint(p['target'])
                  and s['view'].obs.legal[p['index']]==p['target'],'choice binding')
            s.update(stage='chosen',last=p['target'])
            return
        check(s['stage']=='chosen' and uint(p['target']) and s['last']==p['target'],'action identity')
        if kind=='issue':
            fields(p,'target')
            check(s['sent'] is None,'duplicate issue')
            s['sent']=frame
            return
        fields(p,'target','outcome','reason')
        outcome,reason=p['outcome'],p['reason']
        check(kind=='close' and reason in OUTCOMES.get(outcome,()) and
              (outcome not in ('completed','failed') or s['sent'] is not None),'closure')
        fb=Feedback(s['last'],s['sent'] is not None,outcome,reason,frame-s['start'])
        if reason=='record_lost':
            self.lost=True
        if reason=='episode_end':
            self.deadline=frame
        s.update(stage='censored' if outcome=='censored' else 'ready',closed=fb)
        return dict(feedback=fb,valid=len(s['view'].obs.legal)>=2 and fb.issued and outcome!='censored')

    def eof(self):
        check(not self.failed and self.game is None and self.games,'incomplete stream')


def read_events(lines):
    """Observer-only iterator. A valid complete stream ends with one verdict per game."""
    state=Stream()
    for raw in lines:
        row=json.loads(raw)
        check(encode(row)==raw,'noncanonical event')
        yield row,state.accept(row)
    state.eof()


def replay(lines,choose):
    """One frame per yield. Only a seat's own pre-choice View reaches its callback."""
    frame=None
    records=[]
    for row,info in read_events(lines):
        stamp=(row['game'],row.get('frame',0))
        if stamp!=frame and records:
            yield records
            records=[]
        frame=stamp
        if row['kind']=='observe' and row['seat'] in choose:
            # Hold the entire current frame until every participating seat agrees.
            proposed=choose[row['seat']](info['view'])
            if type(proposed) is not int or proposed not in info['view'].obs.legal:
                raise NoCounterfactual(row['frame'],row['seat'],row['seq'])
            records.append((row,proposed))
        else:
            if row['kind']=='choose':
                for pre,proposed in records:
                    if proposed is not None and pre['seat']==row['seat'] and pre['seq']==row['seq']:
                        if proposed!=row['payload']['target']:
                            raise NoCounterfactual(row['frame'],row['seat'],row['seq'])
            records.append((row,None))
    if records:
        yield records


def decisions(lines):
    """Offline joins only. Never send this enriched record back to the acting person."""
    opened={}
    for row,info in read_events(lines):
        kind=row['kind']
        if kind in ('open','verdict'):
            continue
        ident=row['game'],row['seat'],row['seq']
        if kind=='observe':
            opened[ident]=dict(input=info['tensor'],frame=row['frame'],issued=None)
        elif kind=='choose':
            opened[ident]['chosen_index']=row['payload']['index']
        elif kind=='issue':
            opened[ident]['issued']=row['frame']
        elif kind=='close':
            sample=opened.pop(ident)
            status=row['payload']['outcome']
            yield ident,dict(sample,end=row['frame'],execution=status,reason=row['payload']['reason'],
                             outcome_label=None if status=='censored' else status,valid=info['valid'])


def personal_prefix(lines,seat,seq):
    """One episode only. Stops at the requested observation, before its choice or any later bytes."""
    check(seat in SEATS and uint(seq) and seq,'query')
    state=Stream()
    for raw in lines:
        row=json.loads(raw)
        if row['kind']=='verdict':
            break
        if row['kind']=='open' or row['seat']==seat:
            info=state.accept(row)
            if row['kind']=='observe' and row['seq']==seq:
                return info
    raise ValueError('missing personal prefix')
