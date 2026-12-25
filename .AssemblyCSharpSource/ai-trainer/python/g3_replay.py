"""Validate six projected G1 row kinds. Full native custody/terminal verification is upstream."""
from collections import Counter
from dataclasses import dataclass,field
import re

import g3_core as c
from graph_network import domain, finite, match, require, same

def clamp(x):
    return min(1.,max(0.,x))


def observation(d, task, last_time, previous_gap, issued):
    """Rebuild 14+16+6 from the contemporaneous primitives, never from the proposal."""
    ids,at,links=d["ids"],d["at"],d["links"]
    dist,legal=domain(ids,links,at)
    require(ids[at]==d["origin"] and same(d["legal"],[ids[i] for i in legal]), "observation legal")
    now=d["now"]
    require(finite(now) and now>=0 and (last_time is None or last_time<=now), "time")
    can=d["canKeep"]
    require(type(can) is bool, "keep flag")
    goal=d["dest"] if can else None
    if can:
        require(d["cache"] and task and ids[goal]==task["goal"] and
                (goal==at or d["active"]==task["seq"]) and d["deadline"]>now, "stale keep")
    signal=d["signal"]
    nodes=[]
    for i,room in enumerate(ids):
        row=[]
        for key,scale in (("own",24),("peer",24),("claim",5)):
            age=d[key][i]
            require(age is None or finite(age) and age>=0, "visit age")
            row.extend([1. if age is None else clamp(age/scale),float(age is not None)])
        hops=dist.get(i,0)
        nodes.append(row+[1./hops if hops else 0.,clamp(len(links[i])/5),int(i==at),int(i==goal),
            int(signal is not None and signal["goal"]==room),clamp(d["width"][i]/2000),
            clamp(d["height"][i]/500),clamp(d["gap"][i]/1500)])
    match(d["x"],nodes,"node input")
    progress=can and previous_gap is not None
    scene=[int(can),clamp((d["deadline"]-now)/6) if can else 0.,
           clamp((now-task["issuedAt"])/6) if can else 0.,nodes[goal][13] if can else 0.,
           int(progress),max(-1.,min(1.,(previous_gap-d["gap"][goal])/375)) if progress else 0.,
           int(d["path"] is not None),int(d["path"] is False),int(can and at==goal),
           0. if last_time is None else clamp(now-last_time),int(signal is not None),
           clamp(signal["age"]/4) if signal else 0.,clamp(signal["duration"]) if signal else 0.,
           int(bool(signal and signal["confirmed"])),int(bool(signal and signal["covered"])),
           int(can and issued)]
    match(d["scene"],scene,"scene input")
    return dict(d,x=nodes,scene=scene,goal=goal)


require, exact, near = c.require,c.exact,c.near
ROW = 'schema game seat actor frame event mode kind taskId call seq data'
DATA = {
    'observation': 'origin now deadline cache task signal ids defaults links at dest own peer claim '
                   'gap path legal mask canKeep x scene extra before vitality maximum oxygen width height '
                   'available delivered active issued',
    'proposal': 'choice goal index legal viaRank source after value fused scores mask keepScore g3',
    'rank_bind': 'proposal viaRank origin rankCall rankSeq binding legal index target source choice',
    'commit': 'proposal before task binding source',
    'keep': 'proposal task deadline',
    'return': 'ranked goal proposal binding',
}
TASK = 'id seq kind goal original point start issuedAt deadline gap phase binding originalDeadline'
HEX = re.compile('[0-9a-f]{64}')


def keys(obj,fields,why):
    require(type(obj) is dict and obj.keys()==set(fields.split() if type(fields) is str else fields),why)


def task_ref(task):
    return (task['id'],task['seq']) if task else (None,None)


def owner(r,t):
    exact([r['taskId'],r['seq']],list(task_ref(t)),'row task identity')


def check_task(t):
    keys(t,TASK,'task fields')
    require(all(c.positive(t[n]) for n in ('id','seq','goal','original','point')) and
            type(t['start']) is int and t['start']>=0 and
            all(c.finite(t[k]) for k in ('issuedAt','deadline','gap','originalDeadline')) and
            t['gap']>=0 and t['phase'] in ('requested','transit','final') and
            t['kind'] in ('patrol','investigate') and HEX.fullmatch(t['binding']), 'task metadata')


@dataclass
class Seat:
    tag: str
    game: str
    who: str
    actor: int
    h: list = field(default_factory=lambda:[0.]*64)
    task: object = None
    now: object = None
    events: int = 0
    calls: int = 0
    ranks: int = 0
    commits: int = 0
    draws: int = 0
    triggered: set = field(default_factory=set)
    reasons: Counter = field(default_factory=Counter)

    def snapshot(self,d,frame):
        t = d['task']
        if t is not None:
            check_task(t)
            require(self.task is not None,'orphan task')
            # The projection omits seek, enter_room, end and deadline refresh.
            # The task may have ended, but a different task needs a commit.
            exact(t, dict(self.task,phase=t['phase'],deadline=t['deadline']),'previous task')
        require(type(d['cache']) is bool and type(d['dest']) is int and
                (d['path'] is None or type(d['path']) is bool) and c.finite(d['deadline']),
                'snapshot shape')
        require(type(d['active']) is int and 0<=d['active']<=self.commits and
                (d['issued'] is None or d['active']>0 and type(d['issued']) is int
                 and 0<=d['issued']<=frame),'active sequence')
        for key in ('available','delivered'):
            require(d[key] is None or c.positive(d[key]) and d[key]<=self.commits,'feedback identity')
        n = len(d['ids'])
        for col in ('own','peer','claim','defaults','width','height','gap','x'):
            require(type(d[col]) is list and len(d[col])==n,'observation '+col)
        require(all(map(c.positive,d['defaults'])) and
                all(c.finite(v) and v>=0 for col in ('width','height','gap') for v in d[col]),
                'geometry')
        if d['signal'] is not None:
            s = d['signal']
            keys(s,'goal age duration confirmed covered','signal fields')
            require(c.positive(s['goal']) and type(s['confirmed']) is type(s['covered']) is bool
                    and all(c.finite(s[k]) and s[k]>=0 for k in ('age','duration')),'signal values')
        if d['canKeep']:
            require(t is not None and 0<=d['dest']<n,'keep task')
            near(t['deadline'],d['deadline'],'keep deadline')
        near(d['before'],self.h,'GRU before')
        # IntentGate suppresses the active call's issued timestamp after entry.
        # Only a previously sent point can keep the final room lease.
        final = d['canKeep'] and d['dest']==d['at']
        issued = final or d['issued'] is not None
        require(d['path'] is None or (d['canKeep'] and issued),'path before issue')
        return observation(d,t,self.now,t['gap'] if t else None,issued)

    def decide(self,ob,out):
        task = task_ref(ob['task'])
        keep = ob['ids'][ob['goal']] if ob['canKeep'] else None
        return c.behavior(tag=self.tag,seat=self.who,nextDraw=self.draws+1,
                          cueUsed=task in self.triggered,keep=keep,keepScore=out['keepScore'],
                          legal=ob['legal'],mask=ob['mask'],scores=out['scores'],signal=ob['signal'])

    def consume(self,w,rows,terminal,bindings):
        self.calls += 1
        if len(rows)==1:
            exact(rows[0]['data'],dict(ranked=False,goal=None,proposal=None,binding=None),'no-room return')
            owner(rows[0],None)
            self.task = None
            self.reasons['no_observation']+=1
            return None
        require([r['kind'] for r in rows[:2]]==['observation','proposal'], 'call prefix')
        o,p = rows[:2]
        obs = self.snapshot(o['data'],o['frame'])
        prior = obs['task']
        owner(o,prior)
        owner(p,prior)
        out = c.ref.forward(w,obs,self.h)
        near(obs['extra'],out['extra'],'extra')
        data = p['data']
        for name in ('scores','keepScore','value','after','fused'):
            near(data[name],out[name],'G1 '+name)
        for name in ('legal','mask'):
            exact(data[name],obs[name],name)
        # Rebuild from personal history. A change in the discrete winner is never
        # resolved by choosing whichever float implementation matches the receipt.
        decision = self.decide(obs,out)
        c.verify_decision(data,decision)
        c.verify_decision(data,self.decide(obs,data))
        choice,goal,g = decision['choice'],decision['goal'],decision['g3']
        ranked = choice!='keep'
        require(data['source']=='graph' and data['viaRank'] is ranked,'choice source')
        kinds = ['observation','proposal']
        if ranked:
            kinds.append('rank_bind')
        if goal is not None:
            kinds.append('commit' if ranked else 'keep')
        exact([r['kind'] for r in rows],kinds+['return'],'adoption sequence')
        binding = None
        if ranked:
            r = rows[2]
            owner(r,prior)
            b = r['data']
            self.ranks += 1
            binding = b['binding']
            require(type(binding) is str and HEX.fullmatch(binding) and binding not in bindings,
                    'duplicate or invalid binding')
            bindings.add(binding)
            exact(b,dict(proposal=p['event'],viaRank=True,origin=obs['origin'],rankCall=self.ranks,
                         rankSeq=self.commits+1,binding=binding,legal=obs['legal'],index=decision['index'],
                         target=goal or 0,source='graph',choice=choice),'rank identity')
        t = None
        if goal is not None:
            r = rows[-2]
            a = r['data']
            t = a['task']
            check_task(t)
            owner(r,t)
            exact(a['proposal'],p['event'],'adoption link')
            j = obs['ids'].index(goal)
            if ranked:
                self.commits += 1
                require(a['source']=='graph' and a['binding']==binding,'commit source')
                exact(a['before'],prior,'commit prior')
                exact(t,dict(t,id=self.commits,seq=rows[2]['data']['rankSeq'],kind=choice,goal=goal,
                             original=obs['defaults'][j],start=p['frame'],phase='requested',binding=binding),
                      'committed task')
                near(t['issuedAt'],obs['now'],'task start')
                near(t['originalDeadline'],obs['now']+6.,'original deadline')
                near(t['deadline'],t['originalDeadline'],'commit deadline')
            else:
                near(a['deadline'],obs['deadline'],'held deadline')
                near(t['gap'],obs['gap'][j],'held gap')
                exact(t,dict(prior,deadline=a['deadline'],gap=t['gap']),'keep identity')
        owner(rows[-1],t)
        exact(rows[-1]['data'],dict(ranked=ranked,goal=goal,proposal=p['event'],binding=binding),
              'actual return')
        self.h,self.task,self.now = out['after'],t,obs['now']
        self.reasons[g['reason']]+=1
        if g['draw'] is None:
            return None
        self.draws+=1
        if g['reason']=='cue':
            self.triggered.add(task_ref(prior))
        features = c.readouts(w,obs,out,decision)
        loss = c.credit(*features,out['value'],p['frame'],terminal['frame'],terminal['win'])
        return dict(tag=self.tag,game=self.game,seat=self.who,actor=self.actor,
                    event=p['event'],frame=p['frame'],call=self.calls,reason=g['reason'],
                    draw=g['draw'],u=g['u'],choice=choice,index=decision['index'],goal=goal,
                    prior=list(task_ref(prior)),actual=list(task_ref(t)),**loss)


def game_rows(cfg,w,game,tag,bindings):
    spec = cfg['trajectory']
    keys(game,spec['gameFields'],'game fields')
    name,actors,end = game['game'],game['actors'],game['terminal']
    require(type(name) is str and name.strip() and game['tag']==tag,'game tag')
    exact(game['seed'],cfg['seed'],'seed')
    require(type(actors) is list and len(actors)==2 and all(map(c.positive,actors)) and
            len(set(actors))==2,'roster')
    keys(end,spec['terminalFields'],'terminal fields')
    require(type(end['frame']) is int and 0<=end['frame']<=cfg['frameCap'] and
            end['frame']%30==0 and type(end['win']) is bool,'terminal')
    people = {s:Seat(tag,name,s,id_) for s,id_ in zip(c.SEATS,actors)}
    frame, current, terms = 0, [], []
    require(type(game['graph']) is list,'graph array')
    for i,r in enumerate(game['graph'],1):
        try:
            keys(r,ROW,'row fields')
            who,kind,f = r['seat'],r['kind'],r['frame']
            require(r['schema']=='intent-graph/1' and r['mode']=='active' and
                    r['game']==name and who in people and kind in spec['graphKinds'],'row owner')
            s = people[who]
            exact(r['actor'],s.actor,'actor')
            require(c.positive(r['event']) and r['event']>s.events and
                    type(f) is int and frame<=f<=end['frame'] and
                    c.positive(r['call']) and r['call']==s.calls+1,'event clock or call')
            keys(r['data'],DATA[kind],kind+' fields')
            if current:
                require(current[0]['seat']==who and frame==f,'overlapping turn')
            frame,s.events = f,r['event']
            current.append(r)
            require(len(current)<=5,'missing return')
            if kind=='return':
                term = s.consume(w,current,end,bindings)
                if term:
                    terms.append(term)
                current = []
        except (ValueError,KeyError,IndexError,TypeError,OverflowError) as e:
            raise ValueError(f'{tag}/graph[{i}] {r.get("seat") if type(r) is dict else "?"}: {e}') from e
    require(not current,'truncated turn '+tag)
    seats = {k:dict(actor=s.actor,calls=s.calls,rankCalls=s.ranks,commits=s.commits,
                    samples=s.draws,counts=dict(s.reasons)) for k,s in people.items()}
    return dict(tag=tag,game=name,terminal=end,seats=seats),terms
