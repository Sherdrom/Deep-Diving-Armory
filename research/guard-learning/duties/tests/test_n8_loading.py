"""R106 no-network transport fixtures. Drive run → Window → real Native.send/poll/wait_round."""
from pathlib import Path
from unittest.mock import patch
import json, signal, sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests.test_n8_ready import Fake, online, offline, native, core, check, key, isolate

ACTIVE=online(screen='GameScreen',mainMenu=False,inRound=True)
PENDING=online(screen='LoadingScreen',mainMenu=False)
TIMEOUT=offline()


class Loading(Fake):
    def __init__(self,name,statuses,ack):
        super().__init__([],name)
        self.plan.update(server=str(native.EXE),round=106,limits=dict(dispatchReserve=345))
        self.isolation_digest='sealed'
        self.business_start=0.
        self.answers=iter(statuses)
        self.ack=ack
        self.emitted=[]
        self.records=[]
        self.stored={}

    def inputs(self,job):
        self.job=job
        self.folder=Path('fake')/job['episode']
        return self.build(),job['sub']

    def pause_load(self,duration):
        check(0<duration<=.5,'bounded sleep')
        self.t+=duration

    def hash_file(self,f):
        if f==native.PROFILE:
            return 'changed' if self.fault=='isolation' and self.t else self.isolation_digest
        check(f==native.GAME/self.job['start']['sub_path'],'unexpected file')
        return self.job['sub']

    def send(self,name,*,target,**args):
        if name in ('launch_game','stop_game','list_mods'):
            return super().send(name,target=target,**args)
        self.calls.append(name)
        return native.Native.send(self,name,target=target,**args)

    def request(self,method,params):
        check(method=='tools/call' and params['arguments']['target']=='server','server only')
        self.seq+=1
        op=params['name']
        if op=='game_status':
            if self.job is None:
                result=online()
            else:
                dt,result=next(self.answers)
                if self.transfer:
                    timer=signal.getitimer(signal.ITIMER_REAL)[0]
                    check(0<timer<=180.01,'finite request deadline')
                self.t+=dt
                if self.fault=='owner-drift':self.flags.append(True)
                if self.fault=='job-drift':self.job=dict(self.job,episode='another')
        elif op=='start_sub_test':
            check(params['arguments']==dict(self.job['start'],target='server'),'request binding')
            result=dict(dict(startRequested=True,mode='sandbox',inRound=False,level_seed=self.job['opening'],
                submarine='fixture',file_path=str(native.GAME/self.job['start']['sub_path'])),**self.ack)
        else:
            check(op=='run_console_command' and params['arguments']['command']=='enablecheats','early business')
            self.emitted.append(self.t)
            raise ValueError('fixture reached guarded setup')
        return dict(content=[dict(type='text',text=json.dumps(result))],isError=False)


def run_case(name,replies,reason,count,ack=None,entered=False):
    e=Loading(name,replies,ack or {})
    def store(f,x):
        check(f.name not in e.stored,'overwritten evidence')
        e.stored[f.name]=x
    def keep(f,x):
        if f.name=='health.jsonl' and x['episode']:e.records.append(x)
    with patch.object(native,'sha',e.hash_file),patch.object(native,'save',store),patch.object(native,'log',keep):
        try:core.run(e.plan,e)
        except ValueError as ex:check(str(ex)==reason,f'{name} wrong error {ex}')
        else:raise AssertionError('unexpected completion')
    check(e.calls.count('start_sub_test')==e.calls.count('launch_game')==e.reaped==1 and
          e.calls.count('stop_game')==int(name!='owner-drift'),'one shot cleanup')
    check(len(e.records)==count and sum(row['event']=='entered' for row in e.trace)==int(entered),'phase count '+name)
    check(e.emitted==([e.t] if reason=='fixture reached guarded setup' else []),'premature business')
    check(e.errors[0][1]==reason and not signal.getitimer(signal.ITIMER_REAL)[0],'first fault')
    check(all(r['clients'] is None and not r['healthFields'] and r['category']=='update-timeout'
              for r in e.records if r.get('reason')=='update-timeout'),'unknown clients or category')
    ack=e.stored['admission.json']
    check(ack['accepted']==(not reason.startswith('start ')),'admission')
    return dict(queries=count,end=e.t,reason=reason,entered=entered,issued=len(e.emitted),
                category=[r['category'] for r in e.records],reaped=e.reaped,dispatch=1)


def tests():
    isolate()
    success='fixture reached guarded setup'
    cases={
        'recover':([(3.05,TIMEOUT)]*28+[(.1,PENDING),(.2,ACTIVE),(.1,ACTIVE)],success,31,{},True),
        'deadline':([(3.5,TIMEOUT)]*45,'loading deadline',45),
        'overrun':([(179.,PENDING),(1.,ACTIVE)],'loading deadline',2),
        'seed':([], 'start seed',0,dict(level_seed='foreign')),
        'mode':([], 'start mode',0,dict(mode='mission')),
        'declined':([], 'start requested',0,dict(startRequested=False)),
        'map':([], 'start path',0,dict(file_path='/foreign/fixture.sub')),
        'sub':([], 'start sub',0,dict(submarine='foreign')),
        'boolean':([], 'start inRound',0,dict(inRound=1)),
        'owner-drift':([(.1,TIMEOUT)],'load identity',1),
        'job-drift':([(.1,TIMEOUT)],'load identity',1),
        'isolation':([(.1,TIMEOUT)],'load isolation',1),
        'client':([(.1,online(clientCount=1))],'client or missing count',1),
        'pid':([(.1,dict(TIMEOUT,pids=[45]))],'process mismatch',1),
        'offline':([(.1,offline('other'))],'loading offline',1),
        'post':([(.1,ACTIVE),(.1,TIMEOUT)],'lost health',2,{},True),
        'already':([(.1,TIMEOUT)],'lost health',1,dict(inRound=True)),
        'regress':([(.1,PENDING)],'round regressed',1,dict(inRound=True)),
        'immediate':([(.1,ACTIVE),(.1,ACTIVE)],success,2,dict(inRound=True),True),
    }
    data={k:run_case(k,*v) for k,v in cases.items()}
    check(90<data['recover']['end']<180 and data['deadline']['end']>=179.99,'clock milestones')
    print(json.dumps(dict(synthetic=True,cases=data,authority=False),sort_keys=True))


if __name__=='__main__':tests()
