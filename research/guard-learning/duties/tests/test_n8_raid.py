"""R107: scripted external boundary, real controller, native reply parser and process-separated reader."""
from pathlib import Path
from unittest.mock import patch
from copy import deepcopy
import json,sys,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from patrol import n8_native_edge as live, n8_controller as core
from harness import raid_wire as wire, raid_audit, n8_intake as intake
from harness.experience import check,key,encode
from tests.test_n8_controller import plan,Edge

IDS=[31,52,88]
CMD='ddaai raidstate 31 52 88'


class MockRPC(live.Native):
    source='synthetic'
    def owner(self):return dict(pid=44)
    def request(self,m,p):
        check(m=='tools/call' and p==dict(name='run_console_command',arguments=dict(command=CMD,target='server')),
              'framing')
        self.seq+=1
        return dict(content=[dict(text=json.dumps(self.reply))])
    def reset(self,d,j):
        self.job=j
        self.g=dict(game=j['episode'],hunters=IDS[:2],entrant=IDS[2])
        self.pid=44
        self.polls=[]
        self.folder=d
        self.active=True
        self.zero=self.frames=self.cursor=0
    def poll_fixture(self,t,fault):
        self.frames=t
        self.sim=t/60
        text=[CMD,'unrelated-private-content']
        for i,a in enumerate(IDS):
            dead=(i==0 and fault in ('short','both','reuse','double') and t>=30 or
                  i==1 and (fault=='both' and t>=60 or fault=='double' and t>=30))
            down=i==2 and t==600 and self.job['episode']=='dev-split'
            line=(f'DDARAID id={a} removed=False dead={dead} down={down} captured=False '
                  f'lastattacker={52 if down else 0} hull={self.job["rooms"][i]} entrantVitalityLoss=0.003 demand=2,none,0')
            if t>=60 and ((fault in ('short','both','double','early') and i==0)
                      or fault=='double' and i==1 or fault=='entrant' and i==2
                      or fault=='reuse' and i==0 and t==60):
                line=f'DDARAID id={a} removed=True'
            text.append(line)
        if fault=='missing':text.pop()
        if fault=='duplicate':text[2]=text[3]
        if fault=='key':text[-1]+=' dead=True'
        if fault=='typed':text[-1]=text[-1].replace('dead=False','dead=FALSE')
        if fault=='novalue':text[2]=text[2].replace(' hull=101','')
        if fault=='prefix':text[2]='invalid '+text[2]
        if fault=='partial':text[2]='DDARAID id=31 removed=True down=True'
        if fault=='falsekey':text[2]=text[2].replace('dead=','undead=')
        n=1000+self.seq*10
        self.reply=dict(seq=n+len(text),more=fault=='more',truncated=fault=='truncated',
            entries=[dict(seq=n+i,level='info',time='fixture',text=x) for i,x in enumerate(text,1)])
        if fault=='seq':self.reply['entries'][-1]['seq']-=1
        return self.send('run_console_command',command=CMD,target='server')


class Flow(Edge):
    def __init__(self,d,script,fault):
        super().__init__(script)
        self.problem=fault
        self.home=d
        self.plan=plan()
        self.plan['round']=107
        self.edge=MockRPC(self.plan)
        self.certs=[]
    def isolation(self):
        return dict(plan=key(self.plan),source='synthetic',checks=dict.fromkeys(core.ISOLATION,True))
    def register(self,g):
        super().register(g)
        d=self.home/g['game']
        d.mkdir()
        self.edge.reset(d,self.job)
        live.save(d/'dispatch.json',dict(job=self.job,pid=44))
        live.save(d/'registration.json',g)
        self.edge.active=False
        self.edge.poll_fixture(0,'ok')
        self.edge.active=True
    def send(self,op,*,target,**args):
        if op=='run_console_command' and args.get('command')==CMD:
            return self.edge.poll_fixture(self.clock,self.problem if self.job==self.plan['jobs'][0] else 'ok')
        return super().send(op,target=target,**args)
    def collect(self,j):
        check(not self.in_round,'not clear')
        self.samples=self.edge.polls
        packet=super().collect(j)
        ref=packet['referee']
        ref['judge']['at90']['final']=self.samples[-1]['states']
        diag=self.problem=='short' and j==self.plan['jobs'][0]
        if diag:ref['source']=wire.DIAG
        d=self.edge.folder
        live.save(d/('diagnostic-terminal.json' if diag else 'referee.json'),ref)
        raw=packet['runtime']
        for channel in ['runtime']+intake.CHANNELS:
            data=raw if channel=='runtime' else [x['data'] for x in raw if x['channel']==channel]
            (d/(channel+'.jsonl')).write_bytes(b''.join(map(encode,data)))
        cert=live.receive_raid(d,'fixture')
        self.certs.append(cert)
        if diag:packet.update(certificate=cert,slices=intake.lines(d/'slices.jsonl'))
        return packet


def run(base,fixture,case):
    d=base/case
    d.mkdir()
    edge=Flow(d,fixture,case)
    with patch.object(live,'OUT',d):
        reports=core.run(edge.plan,edge)
    check(edge.calls.count('start_sub_test')==2 and edge.calls.count('end_round')==2 and edge.reaped==1,
          'clear and reset')
    check([x['ticks'] for x in edge.certs]==[600,5400] and [x['diagnostic'] for x in edge.certs]==[case=='short',False],
          'endpoint certificate')
    check([x['valid_with_endpoint'] for x in reports]==[None if case=='short' else 4,0],'eligibility')
    return edge.certs


def main(root,fixture):
    results={}
    for case in ['ok','short']:
        results[case]=run(root,fixture,case)
    faults={'missing':'raid line count','duplicate':'role order','key':'duplicate dead','typed':'type dead',
            'novalue':'missing hull','prefix':'syntax','partial':'missing dead captured lastattacker hull',
            'more':'envelope','truncated':'envelope','seq':'entry sequence','falsekey':'syntax',
            'both':'termination ambiguous','early':'short without dead hunter','entrant':'short without dead hunter',
            'reuse':'actor reappeared'}
    negatives={}
    for name,reason in faults.items():
        folder=root/name
        folder.mkdir()
        e=Flow(folder,fixture,name)
        with patch.object(live,'OUT',folder):
            try:core.run(e.plan,e)
            except ValueError as ex:
                check(reason in str(ex),'wrong rejection '+name+' '+str(ex))
            else:raise AssertionError('admitted '+name)
        check(e.calls.count('start_sub_test')==1 and e.reaped==1 and not e.certs,'stop')
        d=e.edge.folder
        failed=intake.load(d/'wire-rejection.json')
        check(failed['digest']==key(intake.lines(d/'slices.jsonl')[-1]) and
              b'unrelated-private-content' not in (d/'slices.jsonl').read_bytes(),'persist before refusal')
        negatives[name]=failed['reason']
    d=root/'short'/'dev-split'
    frames=intake.lines(d/'slices.jsonl')
    for k,v in [('pid',12),('episode','other'),('rpc',0),('command','other')]:
        changed=deepcopy(frames)
        changed[-1][k]=v
        try:raid_audit.certify(plan()['jobs'][0],44,fixture['dev-split']['registration'],changed,
              intake.lines(d/'polls.jsonl'),intake.load(d/'diagnostic-terminal.json'),True)
        except ValueError as ex:check(str(ex)=='rpc identity','cause')
        else:raise AssertionError('cross-bound '+k)
        negatives['cross-'+k]='rpc identity'
    for variant,expect in [('ambiguous','ambiguous outcome'),('identity','identity reuse')]:
        f=deepcopy(frames)
        pp=intake.lines(d/'polls.jsonl')
        for j in ([2] if variant=='ambiguous' else [1]):
            idx=1 if variant=='ambiguous' else 0
            item=f[j+1]['entries'][2+idx]['rows'][0]
            token=next(y for y in item['tokens'] if y['name']=='dead')
            val=variant=='ambiguous'
            token.update(raw=str(val),digest=key('dead='+str(val)))
            pp[j]['states'][str(IDS[idx])]['dead']=val
        if variant=='identity':
            pp[1]['states']['31']['dead']=True
            f[2]=deepcopy(frames[2])
            f[3]['entries'][2]['rows']=deepcopy(frames[1]['entries'][2]['rows'])
            pp[2]['states']['31']=deepcopy(pp[0]['states']['31'])
        try:raid_audit.certify(plan()['jobs'][0],44,fixture['dev-split']['registration'],f,
                    pp,intake.load(d/'diagnostic-terminal.json'),True)
        except ValueError as ex:check(str(ex)==expect,'auditor reason '+str(ex))
        else:raise AssertionError(variant)
        negatives['audit-'+variant]=expect
    return dict(synthetic=True,authority=False,flows=results,blocked=negatives)


if __name__=='__main__':
    def offline(event,args):
        if event.startswith(('socket.','os.exec','os.spawn')) or event=='os.system':raise RuntimeError('offline')
        if event=='subprocess.Popen':
            cmd=args[1]
            check(cmd[:3]==[sys.executable,'-I','-B'] and Path(cmd[3]).name in
                 ('test_n8_controller.py','raid_audit.py') and cmd[-1] in ('preflight','fixture'),'child allowlist')
    sys.addaudithook(offline)
    fixture=intake.load(Path(sys.argv[1]))
    root=Path(sys.argv[2])
    root.mkdir()
    sys.stdout.buffer.write(encode(main(root,fixture)))
