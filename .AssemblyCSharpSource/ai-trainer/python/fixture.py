"""Handmade G1-shaped input for a zero-step readiness check. No native sources."""
from contextlib import contextmanager
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import g3_core as c
from graph_torch import Policy


@contextmanager
def expanded_models(models):
    """Check the frozen inputs before expanding the original G1 for both v4 readers."""
    cfg = c.ref.strict(c.checked(c.MODELS/'g3_contract.json', c.PIN))
    graph = Policy.load_or_expand(c.checked(c.MODELS/'g1_model.json', cfg['graphModel'])).export()
    modules = c.checked(c.MODELS/'g2_model.json', cfg['modulesModel'])
    contract = c.encode(dict(cfg, graphModel=c.sha(graph)))
    (models/'g1_model.json').write_bytes(graph)
    (models/'g2_model.json').write_bytes(modules)
    (models/'g3_contract.json').write_bytes(contract)
    with patch.object(c, 'MODELS', models), patch.object(c, 'PIN', c.sha(contract)):
        yield


def graph_input(observation):
    """Keep the G3 record at 14+16+6, supplying v4 defaults only at inference."""
    return dict(observation, x=[row + [0.]*4 for row in observation['x']],
                extra=observation['extra'] + [1.,0.,0.,0.,0.,1.,0.])


class Script:
    def __init__(self,w,game,who):
        self.w,self.game,self.who = w,game,who
        self.task = self.last = None
        self.calls = self.event = self.missions = self.ranks = self.draws = 0
        self.h = [0.]*64
        self.used = set()

    def emit(self,frame,kind,data):
        self.event+=1
        self.game['graph'].append(dict(schema='intent-graph/1',game=self.game['game'],seat=self.who,
            actor=self.game['actors'][c.SEATS.index(self.who)],frame=frame,event=self.event,
            mode='active',kind=kind,taskId=self.task and self.task['id'],seq=self.task and self.task['seq'],
            call=self.calls,data=data))
        return self.event

    def turn(self, frame, *, clue=False, covered=False, only=False, empty=False, final=False, clear=False):
        self.calls+=1
        self.event+=1  # filtered enter
        if clear:
            self.task=None
        now=frame/60.
        if self.task:
            self.task=dict(self.task,phase='final' if final else 'transit')
        t=self.task
        ids = [101] if empty else [101,202,303,404]
        n=len(ids)
        links = [list(range(1,n))]+[[0] for _ in range(1,n)]
        dest = ids.index(t['goal']) if t else -1
        at = dest if final else 0
        goal = t and t['goal']
        dist,domain = c.ref.domain(ids,links,at)
        legal = [ids[i] for i in domain]
        mask = [not final and x!=goal and (not only or j==0) for j,x in enumerate(legal)]
        signal = None
        if clue:
            signal=dict(goal=next(x for x in legal if x!=goal),age=.125,duration=.25,
                        confirmed=True,covered=covered)
        gap = [0. if j==at and not final else 220. if j==dest else 360. for j in range(n)]
        own = [0. if i==at else None for i in range(n)]
        # Old room data at the alternative makes the fixture genuinely asymmetric.
        if clue:
            own[ids.index(signal['goal'])]=.25
        x = []
        for i,r in enumerate(ids):
            x.append([1. if own[i] is None else own[i]/24,int(own[i] is not None),
                      1.,0,1.,0,1./dist[i] if i!=at else 0.,len(links[i])/5.,
                      int(i==at),int(i==dest),int(bool(signal and signal['goal']==r)),
                      .3,.4,gap[i]/1500])
        deadline = t['deadline'] if t else now+6
        scene=[int(bool(t)),(deadline-now)/6 if t else 0.,(now-t['issuedAt'])/6 if t else 0.,
               gap[dest]/1500 if t else 0., int(bool(t)),(t['gap']-gap[dest])/375 if t else 0.,
               int(bool(t)),0,int(final),0. if self.last is None else min(1.,now-self.last),
               int(clue),.125/4 if clue else 0.,.25 if clue else 0.,int(clue),int(covered),int(bool(t))]
        d=dict(origin=ids[at],now=now,deadline=deadline,cache=bool(t),task=t,signal=signal,ids=ids,
               defaults=[x+1000 for x in ids],links=links,at=at,dest=dest,own=own,peer=[None]*n,
               claim=[None]*n,gap=gap,path=True if t else None,legal=legal,mask=mask,canKeep=bool(t),
               x=x,scene=scene,extra=[.8,1.,.95,1.,len(legal)/64,0.],before=self.h,
               vitality=80,maximum=100,oxygen=95,width=[600]*n,height=[200]*n,
               available=None,delivered=None,active=t['seq'] if t and not final else 0,
               issued=t['start'] if t and not final else None)
        self.emit(frame,'observation',d)
        out=c.ref.forward(self.w,graph_input(dict(d,goal=dest if t else None)),self.h)
        b=c.behavior(tag=self.game['tag'],seat=self.who,nextDraw=self.draws+1,
                     cueUsed=self.missions in self.used,keep=goal,keepScore=out['keepScore'],
                     legal=legal,mask=mask,scores=out['scores'],signal=signal)
        self.draws+=int(b['g3']['draw'] is not None)
        if b['g3']['reason']=='cue':
            self.used.add(self.missions)
        ranked=b['choice']!='keep'
        proposal=self.emit(frame,'proposal',dict(b,legal=legal,mask=mask,viaRank=ranked,source='graph',
                       **{k:out[k] for k in ('after','fused','scores','keepScore','value')}))
        binding=None
        if ranked:
            self.ranks+=1
            self.event+=1  # filtered feedback
            binding=c.sha(c.encode(['synthetic',self.game['game'],self.who,self.ranks]))
            self.emit(frame,'rank_bind',dict(proposal=proposal,viaRank=True,origin=d['origin'],
                      rankCall=self.ranks,rankSeq=self.missions+1,binding=binding,legal=legal,
                      index=b['index'],target=b['goal'] or 0,source='graph',choice=b['choice']))
            if b['goal'] is None:
                self.event+=1  # filtered empty
                self.task=None
            else:
                if t:
                    self.event+=1  # filtered task end
                self.missions+=1
                i=ids.index(b['goal'])
                self.task=dict(id=self.missions,seq=self.missions,kind=b['choice'],goal=b['goal'],
                        original=d['defaults'][i],point=d['defaults'][i],start=frame,issuedAt=now,
                        deadline=now+6,gap=gap[i],phase='requested',binding=binding,originalDeadline=now+6)
                self.emit(frame,'commit',dict(proposal=proposal,before=t,task=self.task,
                                             binding=binding,source='graph'))
        else:
            self.task=dict(t,gap=gap[dest])
            self.emit(frame,'keep',dict(proposal=proposal,task=self.task,deadline=deadline))
        self.emit(frame,'return',dict(ranked=ranked,goal=b['goal'],proposal=proposal,binding=binding))
        self.last,self.h=now,out['after']
        self.event+=1  # filtered seek / later lifecycle event


def fixture():
    cfg,w=c.parents()
    games=[]
    # This deliberately sparse, independent fixture is not the common BCL suite.
    # 96 whole games have no proposals, but their seats retain their normal weight.
    for tag in c.TAGS:
        frame,win={'a0':(120,True),'b0':(240,False),'d24':(5400,True)}.get(tag,(5400,False))
        game=dict(tag=tag,game='synthetic-g3-'+tag,seed=27255,actors=[7,9],
                  terminal=dict(frame=frame,win=win),graph=[])
        games.append(game)
        x,y = (Script(w,game,s) for s in c.SEATS)
        if tag=='a0':
            x.turn(1)
            y.turn(1)
            x.turn(3,clue=True)
            y.turn(3,clue=True)
            x.turn(6,clue=True)
            y.turn(8,final=True)
        elif tag=='a1':
            x.turn(10,empty=True)
            x.turn(30,only=True)
            x.turn(35,clue=True,covered=True)
            y.turn(45)
            y.turn(50,clue=True)
            y.turn(55,clue=True)
        elif tag=='b0':
            x.turn(5,only=True)
            x.turn(7,clue=True)
            x.turn(200,clear=True)
        elif tag=='d24':
            y.turn(5399,only=True)
    return dict(schema=cfg['trajectory']['schema'],batch=cfg['batch'],contract=c.PIN,
                graphModel=cfg['graphModel'],modulesModel=cfg['modulesModel'],
                source='synthetic',archive=None,games=games)


if __name__=='__main__':
    with TemporaryDirectory() as tmp, expanded_models(Path(tmp)):
        sys.stdout.buffer.write(c.encode(fixture()))
