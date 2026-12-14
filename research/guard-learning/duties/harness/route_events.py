"""Personal sidecar for a single native Choose call. No outcomes are inferred."""
import json
from math import isfinite

from harness.experience import check, encode, fields, key, uint, SEATS, SCHEMA, TASK as OLD_TASK

TASK='n8-route-options/1'
FEATURES='route-descriptor/1'
COLUMNS=('own_age24','received_age24','reservation_age5','inverse_hops','neighbor_age24','degree5')


def observation(context, packet):
    """Snapshot at selection time. packet=None means collection disabled."""
    fields(context,'game','opening','geometry','frame','seat','seq','call','origin','legal')
    check(all(type(context[k]) is str and context[k] for k in ('game','opening','geometry'))
          and context['seat'] in SEATS and uint(context['frame'])
          and all(uint(context[k]) and context[k]>0 for k in ('seq','call','origin')),'identity')
    legal=context['legal']
    check(type(legal) is list and all(uint(i) and i>0 and i!=context['origin'] for i in legal)
          and len(legal)==len(set(legal)),'legal ids')
    if packet is None:
        values=[[None]*6 for _ in legal]
    else:
        fields(packet,'version','rows')
        check(packet['version']==FEATURES and type(packet['rows']) is list
              and len(packet['rows'])==len(legal),'packet version or width')
        values=[]
        for candidate,row in zip(legal,packet['rows']):
            fields(row,'id','values')
            x=row['values']
            check(uint(row['id']) and candidate==row['id'] and type(x) is list and len(x)==6,'wrong candidate')
            check(all(v is None or type(v) in (int,float) and isfinite(v) and 0<=v<=1 for v in x),'range')
            check((x[3] is None or x[3] in {1/n for n in range(1,7)}) and
                  (x[5] is None or x[5] in {n/5 for n in range(1,6)}),'structural descriptor')
            values.append(x[:])
    status=('empty' if not legal else 'disabled' if packet is None else
            'missing' if any(None in row for row in values) else 'complete')
    # Match the original v1 observation without inventing an execution or a closure.
    old=dict(kind='observe',game=context['game'],seat=context['seat'],seq=context['seq'],
             frame=context['frame'],payload=dict(origin=context['origin'],legal=legal))
    return dict(kind='route_observe',task=TASK,features=FEATURES,context=context,
                previous_contract=key(old) if legal else None,status=status,values=values)


def model_input(obs):
    """No time, IDs, salt, ranks, scores, target or global state. Reject legacy input."""
    check(obs.get('task')==TASK and obs.get('features')==FEATURES,'incompatible observation')
    rows=obs['values']
    packet=None if obs['status']=='disabled' else dict(version=FEATURES,rows=[
        dict(id=i,values=x) for i,x in zip(obs['context']['legal'],rows)])
    check(encode(observation(obs['context'],packet))==encode(obs),'altered observation')
    return dict(task=TASK,version=FEATURES,columns=list(COLUMNS),values=[x[:] for x in rows],
                mask=[[v is not None for v in x] for x in rows],legal=[True]*len(rows),
                usable=obs['status']=='complete')


def join(opening, before, obs):
    """Pass the validated R88 open and observe events (observer side only)."""
    c=obs['context']
    check(opening['kind']=='open' and opening['schema']==SCHEMA and opening['task']==OLD_TASK
          and all(opening[k]==c[k] for k in ('opening','geometry','game'))
          and obs['previous_contract']==key(before),'personal event binding')
    return model_input(obs)


class Recorder:
    """Each observer record is followed by a separately bound choice or empty marker."""
    def __init__(self,sink):
        self.sink=sink
        self.pending=None
        self.last={}
        self.games={}
        self.frames={}

    def observe(self,context,packet):
        check(self.pending is None,'missing previous choice')
        obs=observation(context,packet)
        self.accept(obs)
        return key(obs),model_input(obs)

    def choice(self,ticket,target):
        check(self.pending is not None,'no observation')
        c=self.pending['context']
        check(target is None and not c['legal'] or uint(target) and target in c['legal'],'unknown target')
        self.accept(dict(kind='route_choice',ticket=ticket,target=target,
                         index=None if not c['legal'] else c['legal'].index(target)))

    def accept(self,event):
        raw=encode(event)
        row=json.loads(raw)
        if self.pending is None:
            model_input(row)
            c=row['context']
            game=c['game']
            identity=(c['opening'],c['geometry'])
            check(self.games.setdefault(game,identity)==identity,'opening mismatch')
            check(c['frame']>=self.frames.get(game,0),'reversed frame')
            self.frames[game]=c['frame']
            seat=game,c['seat']
            prev=self.last.get(seat)
            check(c['call']==(prev['call']+1 if prev else 1)
                  and (not prev or (prev['frame']<=c['frame'] and c['seq']>=prev['seq']+bool(prev['legal']))),
                  'duplicate or reordered call')
            self.last[seat]=c
            self.pending=row
        else:
            fields(row,'kind','ticket','target','index')
            legal=self.pending['context']['legal']
            check(row['kind']=='route_choice' and row['ticket']==key(self.pending),'choice binding')
            index=row['index']
            check((not legal and index is None and row['target'] is None) or
                  (uint(index) and index<len(legal) and uint(row['target']) and legal[index]==row['target']),
                  'choice index')
            self.pending=None
        if self.sink is not None:
            self.sink.write(raw)

    def finish(self):
        check(self.pending is None,'missing label')


def read(lines):
    stream=Recorder(None)
    for line in lines:
        row=json.loads(line)
        check(encode(row)==line,'event encoding')
        stream.accept(row)
        yield row,model_input(row) if stream.pending else None
    stream.finish()


def prefix(lines,game,seat,call):
    for line in lines:
        r=json.loads(line)
        if r['kind']=='route_observe':
            c=r['context']
            if (c['game'],c['seat'],c['call'])==(game,seat,call):
                return model_input(r)
    raise ValueError('no observation')


def unpack(envelope):
    """Check the exact C# wire bytes before extracting the local channels."""
    from hashlib import sha256
    fields(envelope,'wire','binding')
    wire=envelope['wire']
    check(sha256(wire.encode()).hexdigest()==envelope['binding'],'native digest')
    event=json.loads(wire)
    fields(event,'context','packet')
    return event['context'],event['packet']


def before_rank(writer,envelope,opening):
    """Bind an isolated N8 bridge line to a trusted episode, before consuming any rank."""
    c,packet=unpack(envelope)
    check(opening['kind']=='open' and opening['schema']==SCHEMA and opening['task']==OLD_TASK and
          all(c[k]==opening[k] for k in ('game','opening','geometry')),'wrong opening')
    return writer.observe(c,packet)


def after_rank(writer,ticket,rank):
    """Observer-side join to a non-intervention N8 ranks line. Never expose rank to the model."""
    check(writer.pending is not None and ticket==key(writer.pending),'pending observation')
    c=writer.pending['context']
    check(rank['episode']==c['game'] and rank['room']==c['origin'] and
          all(encode(rank[k])==encode(c[k]) for k in ('seat','seq','frame','legal')),'misaligned rank')
    selected=rank['pick']['actual']
    check(selected==rank['original'] and uint(selected),'native choice was replaced')
    writer.choice(ticket,selected if selected else None)
