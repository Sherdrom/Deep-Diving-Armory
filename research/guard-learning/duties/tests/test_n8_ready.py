"""No transport or socket. Exercise the real R104 controller and status parser with memory replies."""
import sys,json,signal
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from patrol import n8_ready as ready, n8_controller as core, n8_native_edge as native
from tests.test_n8_controller import isolate, Edge as World,plan
from harness.experience import check, key

TIMEOUT='Game 504: {"error":"Game update timed out after 3 seconds."}'

def offline(reason=TIMEOUT,approval=None):
    return dict(running=True,pids=[44],online=False,approvalStatus=approval,reason=reason,buildApprovalForm=False)

def online(**diff):
    h=dict(pid=44,alive=True,screen='NetLobbyScreen',inRound=False,isMultiplayer=True,connected=True,
           connecting=False,localCharacterId=None,clientCount=0,mainMenu=True,pendingLogs=0,seq=11)
    return dict(running=True,pids=[44],online=True,health=dict(h,**diff),buildApprovalForm=False)


class Fake(native.Native):
    def __init__(self,replies,scenario):
        p=plan()
        p['source']=self.source
        for j in p['jobs']:
            j['opening']=j['start']['level_seed']='dda-duty-'+str(j['seed'])
            j['fixture'].update(home=101,target=109)
            j['rooms']=[101,101,109]
        super().__init__(p)
        self.t=0
        self.responses=iter(replies)
        self.fault=scenario
        self.calls=[]
        self.errors=[]
        self.trace=[]
        self.reaped=0
        self.flags=[]
    def now(self):return self.t
    def isolation(self):return dict(plan=key(self.plan),source=self.source,checks=dict.fromkeys(core.ISOLATION,True))
    def prepare(self,p):
        return dict(path=p['host'],isolated=True,exclusive=True,plan=key(p),group=42,pid=43)
    def log(self,row):self.trace.append(row)
    def bind(self,h):
        self.pid=44
        return self.owner()
    def owner(self):
        return dict(pid=self.pid,path=self.plan['server'],host=43,group=42 if not self.flags else 99)
    def startup_listener(self):pass
    def wait_pending(self):self.t+=0.5
    def attest(self,owner,stage='native'):return key(owner)
    def snapshot(self,mods):return mods
    def build(self):return self.plan['build']
    def inputs(self,job):raise ValueError('fixture end')
    def send(self,name,*,target,**args):
        check(target=='server','routing')
        self.calls.append(name)
        if name=='launch_game':
            self.launch_time=self.t
            self.awaiting=True
            return dict(launchRequested=True)
        if name=='list_mods':
            w=World()
            w.plan=self.plan
            return w.send(name,target=target)
        if name=='stop_game':
            if self.fault=='double':raise ValueError('shutdown failed')
            return dict(running=False)
        check(name=='game_status','unexpected operation')
        return super().send(name,target=target,**args)
    def request(self,method,params):
        check(method=='tools/call' and params==dict(name='game_status',arguments={'target':'server'}),'wire')
        if self.fault=='owner':self.flags.append(True)
        if self.fault=='deadline':self.t+=121
        return dict(content=[dict(type='text',text=json.dumps(next(self.responses)))],isError=False)
    def record_failure(self,stage,exc,phase):self.errors.append([stage,str(exc),phase])
    def reap(self,host):
        self.reaped+=1
        return True


def flow(scenario,replies,reason,queries,empty=False):
    edge=Fake(replies,scenario)
    with patch.object(native,'log') as sink:
        try:core.run(edge.plan,edge)
        except ValueError as e:check(str(e)==reason,f'{scenario} wrong reason {e}')
        else:raise AssertionError('unexpected admission')
    check(edge.errors[0][:2]==['business',reason] and edge.calls.count('game_status')==queries,'count or cause')
    check(edge.reaped==1 and edge.calls.count('launch_game')==1 and edge.calls.count('stop_game')==int(scenario!='owner'),'close')
    check(any(e['event']=='empty' for e in edge.trace)==empty,'lobby')
    check((['shutdown','shutdown failed','closing'] in edge.errors)==(scenario=='double'),'double')
    check(TIMEOUT not in str(sink.call_args_list) and 'private string' not in str(sink.call_args_list),'redaction')
    return dict(queries=queries,lobby=empty,errors=edge.errors,reaped=edge.reaped)


def tests():
    isolate()
    ok=online()
    bad=online()
    del bad['health']['clientCount']
    initializing=online(screen=None,connected=False,isMultiplayer=False,mainMenu=False)
    timed=offline()
    results={n:flow(n,*args) for n,args in [
        ('eventual',([timed,initializing,ok,ok],'fixture end',4,True)),
        ('bounded',([timed]*60,'readiness limit',60)),
        ('owner',([ok],'owner drift',1)),
        ('pid',([dict(ok,pids=[45])],'process mismatch',1)),
        ('clients',([online(clientCount=1)],'client or missing count',1)),
        ('lost',([ok,timed],'lost health',2,True)),
        ('lost-in-binding',([initializing,timed],'lost health',2)),
        ('double',([online(inRound=True,mainMenu=False)],'unexpected round',1)),
        ('missing',([offline('private string','Missing')],'offline plugin-missing',1)),
        ('disabled',([offline('private string','Disabled')],'offline plugin-disabled',1)),
        ('malformed',([bad],'health shape',1)),
        ('unknown',([offline('private string')],'offline unclassified',1)),
        ('fake',([online(alive=False)],'health identity',1)),
        ('deadline',([timed],'readiness deadline',1)),
    ]}
    secret='c5'*32
    xml=ET.tostring(ET.Element('serversettings',dict(ready.POLICY,password=secret)))
    out=ready.settings(xml,secret)
    check(out['RequireAuthentication']=='False' and secret not in str(out),'privacy')
    invalid=[xml.replace(b' RequireAuthentication="False"',b''),
             xml.replace(b' RequireAuthentication="False"',b' RequireAuthentication="True"'),
             xml.replace(b' port=',b' requireauthentication="True" port='),
             xml.replace(b' port=',b' RequireAuthentication="False" port='),
             xml.replace(b'IsPublic="False"',b'IsPublic="True"'),
             xml.replace(secret.encode(),b'')]
    for sample in invalid:
        try:ready.settings(sample,secret)
        except (ValueError,ET.ParseError):pass
        else:raise AssertionError('accepted bad configuration')
    check(signal.getitimer(signal.ITIMER_REAL)==(0,0),'timer')
    print(json.dumps(dict(synthetic=True,flows=results,settings_rejected=len(invalid)),sort_keys=True))

if __name__=='__main__':tests()
