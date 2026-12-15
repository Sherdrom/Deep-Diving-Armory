"""No engine, permanent locks, or policy updates."""
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from controller import Dispatcher, read, require, save, summary
import series
import quarantine
from series import lease, key


class Fake:
    def __init__(self, arch, plan):
        self.calls = 0
        self.width = 2
        self.arch = arch
        self.id = key(plan)
        grant = dict(schema='bounded-pair-approval/1', plan=self.id, expires=int(time.time())+60,
                     scope='collect-and-update-only')
        self.grant_pin = key(grant)
        self.grants = arch/'scheduler-approvals'
        self.grants.mkdir(exist_ok=True)
        save(self.grants/(self.id+'.json'),grant)

    def prepare(self, parent, index):
        auth = dict(wave=index+1, plan=self.id, grant=self.grant_pin, firstBatch=143+2*index)
        w = dict(batch='test-%d'%index, authorization=auth, state=parent['state'],
                 step=parent['step'], model=parent['model'], start=parent['cursor'])
        return dict(window=w)

    def execute(self, proposal, job, before):
        before()
        self.calls += 1
        w = proposal['window']
        cap = min(2, read(job.parent/'plan.json')['pairBatches']-2*(self.calls-1))
        request = dict(authorization=w['authorization'], parent=w['state'], fork=w['state'], cap=cap,
                       officialUpdates=cap,privateUpdates=0,groups=[['a','b']])
        save(job/'release.json',dict(request=key(request)))
        gate = lease.Lease(request)
        state = w['state']
        for i in range(cap):
            games = [f'{self.calls}-{i}-{g}' for g in 'ab']
            local = dict(n=i,state=state,games=games,step=w['step']+i,model=w['model'],start=w['start']+4*i)
            path = job/('batch-%05d'%(i+1))
            path.mkdir()
            save(path/'window.json',local)
            gate.reserve(local,path)
            save(path/'input.json',games)
            gate.consume(local,path,key(games))
            child = dict(parent=state,cursor=local['start']+4)
            save(path/'child.json', child)
            state = key(child)
        self.gate,self.w,self.job = gate,local,path
        result = dict(state=state,step=w['step']+cap,cursor=w['start']+4*cap,model=key(state))
        save(job/'seal.json',result)
        return job/'seal.json'

    def verify(self,item,job):
        w = item['window']
        child = read(job/'seal.json',item['hash'])
        cap = child['step']-w['step']
        require(series.verify_locks(job, self.gate.release,w['authorization'],w['state'],cap)==child['state'], 'head')
        return dict(batch=w['batch'],status='PASS',pairs=min(cap,self.width),start=w['start'],previous=w['state'],
                    child=child,draws=4*cap-1,retired=1,multi=2*cap,valid=2*cap)

    def check_code(self):
        pass

    authorize = check_code


class Test(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.arch = Path(d.name)
        for module,k in ((series,'ARCH'),(lease,'ARCH'),(lease,'TMP')):
            task = patch.object(module,k,self.arch)
            task.start()
            self.addCleanup(task.stop)
        p = dict(schema=series.SCHEMA,parent=dict(state=key(1),model=key(2),step=23,cursor=793),
                 pairsPerWindow=2,firstBatch=143,batches=2,pairBatches=4,seconds=300)
        self.backend = Fake(self.arch,p)
        self.d = Dispatcher(self.arch/'scheduler',p,self.backend)

    def test_complete_and_reentry(self):
        state = self.d.drive()
        out = summary(state)
        self.assertEqual((state['phase'],out['batches'],out['accepted'],out['updates'],
                          out['parent']['cursor'],out['parent']['step']), ('COMPLETE',4,8,4,809,27))
        self.assertEqual(self.d.drive(),state)
        self.assertEqual(self.backend.calls,2)
        self.assertEqual(len(list(self.arch.glob('dda-*'))),24)

    def test_partial_window(self):
        self.backend.width = 1
        with self.assertRaisesRegex(ValueError,'partial window'):
            self.d.drive()
        self.assertEqual(self.d.drive()['phase'],'FAILED')
        self.assertEqual(self.backend.calls,1)

    def test_declared_last_pair(self):
        p = dict(self.d.plan, pairBatches=3)
        backend = Fake(self.arch,p)
        d = Dispatcher(self.arch/'scheduler',p,backend)
        s = summary(d.drive())
        self.assertEqual((s['phase'],s['accepted'],s['updates'],s['parent']['cursor']), ('COMPLETE',6,3,805))
        self.assertEqual(len(list(self.arch.glob('dda-*'))),18)
        self.assertEqual(summary(d.drive()),s)
        self.assertEqual(backend.calls,2)

    def test_revocation_or_reuse(self):
        self.d.drive()
        with self.assertRaisesRegex(ValueError,'expired lease'):
            self.backend.gate.check()
        with patch.object(self.backend.gate,'check'):
            with self.assertRaisesRegex(ValueError,'prior claim'):
                self.backend.gate.reserve(self.backend.w,self.backend.job)
            with self.assertRaisesRegex(ValueError,'different consumption'):
                self.backend.gate.consume(self.backend.w,self.backend.job,key(1))

    def test_unknown_parent_and_odd_budget(self):
        with patch.object(series,'load_parent',return_value=({},None,149)):
            p = series.plan('x','x',43,60)
            self.assertEqual((p['batches'],p['maxGames'],p['firstBatch']), (22,86,150))
        with self.assertRaisesRegex(ValueError,'parent name'):
            series.plan('../x','x',2,60)

    def test_retiring_a_failed_pair_requires_complete_accounting(self):
        p = self.arch/'slot'
        p.mkdir()
        (p/'capture').mkdir()
        cp = dict(state=key('s'),model=key('m'),cursor=121)
        sample = dict(pid=57,ip=0,children=0,code=0,exe='test')
        save(p/'observed.json',dict(pid=57,waitPid=57,gone=True,exit=-9,samples=[sample],fault='aborted'))
        save(p/'finish.json',dict(pid=57,deleted=True,absent=dict(code=1),first=dict(admitted=0),base='f'))
        save(p/'freeze.json',dict(base='f',exe='test'))
        a=dict(slot=1,game='example',model=cp['model'],state=cp['state'],start=121)
        save(p/'packet0.json',a)
        def event(k, at, **data):
            return series.encode(dict(kind=k,pid=57,game='example',tick=at,mono=at,data=data))
        start=event('binding',0,packet=key(a),episode='example')
        end=event('life_endpoint',30,terminal=True,decisions=2)
        log=p/'capture/events.jsonl'
        def proposals(x,y):
            return event('proposal',2,sample=dict(counter=x))+event('proposal',6,sample=dict(counter=y))
        log.write_bytes(start+proposals(122,124)+end)
        self.assertEqual(quarantine.verify_slot(p,1,'example',cp)['counter'],[122,124])
        for invalid in (proposals(121,123)+end, proposals(122,126)+end, proposals(122,122)+end,
                        end+proposals(122,124)+event('ack',31)):
            log.write_bytes(start+invalid)
            with self.assertRaises(ValueError):
                quarantine.verify_slot(p,1,'example',cp)
        log.write_bytes(start+proposals(122,124)+end)
        save(p/'packet1.json',a)
        with self.assertRaisesRegex(ValueError,'already released'):
            quarantine.verify_slot(p,1,'example',cp)

    def test_cancelled_peer_needs_a_closed_request_prefix(self):
        p = self.arch/'peer'
        (p/'capture').mkdir(parents=True)
        def write(name,rows):
            b=b''.join(map(series.encode,rows))
            (p/'capture'/(name+'.jsonl')).write_bytes(b)
            return series.digest(b)
        ctx=dict(game='g',seat='h0',seq=1,call=1,frame=2)
        wire=series.encode(dict(context=dict(ctx,legal=[5,6]))).decode()
        ticket=dict(ctx,binding=series.digest(wire.encode()))
        side=dict(wire=wire,binding=ticket['binding'])
        rank=dict(episode='g',seat='h0',seq=1,frame=2,legal=[5,6])
        log=[dict(kind='proposal',data=dict(ticket=ticket,sample=dict(index=0))),
             dict(kind='choice',data=dict(n=1,index=0,ticket=ticket)),
             dict(kind='life_motion',game='g',tick=5)]
        save(p/'stopped-prefix.json',dict(whole=write('events',log),completeLines=3,totalLines=3))
        write('route_inputs',[side])
        write('ranks',[rank])
        runtime=[dict(episode='g',ordinal=n,frame=frame,channel=k,data=data)
                 for n,(k,frame,data) in enumerate([('route_inputs',2,side),('ranks',2,rank),('return',5,{})],1)]
        write('runtime',runtime)
        self.assertEqual(quarantine.cancelled_prefix(p,log,'g')['lastTick'],5)
        for bad in [runtime[:-1],runtime+[dict(runtime[-1],ordinal=4,channel='enter')],
                    [runtime[0],runtime[2]]]:
            write('runtime',bad)
            with self.assertRaises(ValueError):
                quarantine.cancelled_prefix(p,log,'g')
        write('runtime',runtime)
        write('route_inputs',[dict(side,binding='changed')])
        with self.assertRaisesRegex(ValueError,'sidecar mismatch'):
            quarantine.cancelled_prefix(p,log,'g')

    def test_cold_cancel_requires_a_single_intact_boot_and_no_game(self):
        p = self.arch/'peer'
        cap = p/'capture'
        cap.mkdir(parents=True)
        engine = {'DedicatedServer.dll':key(0), 'Probe.dll':key(1)}
        f = dict(exe='/tmp/world/Probe',entry=key(1),engine=key(engine),base={})
        cp = dict(step=95,cursor=5401,state=key(2),model=key({}))
        args = (p,1,'peer-game',cp)
        cancel = dict(pid=42,game='peer-game',admitted=0,at=19,reason='ValueError: cancelled')
        sample = dict(pid=42,ip=0,children=0,code=0,exe=f['exe'])
        obs = dict(pid=42,waitPid=42,reapedAt=20,started=1,exit=-9,gone=True,
                   staged=None,fault=cancel['reason'],samples=[sample])
        boot = dict(kind='boot',mono=3,tick=0,worlds=0,pid=42,game='',data=dict(
            exe=f['exe'],engine='/tmp/world/DedicatedServer.dll',sha=key(0),entry=key(1)))
        for file,record in [('observed',obs),('engine',engine),('first',cancel),('freeze',f),
                            ('finish',dict(pid=42,deleted=True,absent=dict(code=1),first=cancel,base={})),
                            ('created',dict(at=2,pid=42,job='peer-game',freeze=key(f))),
                            ('packet0',dict(cp,game='peer-game',slot=1,index=0,start=5401,weights='{}\n'))]:
            save(p/(file+'.json'),record)
        def write(event):
            save(cap/'events.jsonl',event,replace=True)
            save(p/'stopped-prefix.json',dict(whole=key(event),completeLines=1,totalLines=1,
                                               starts=0,diagnosis=[]),replace=True)
        write(boot)
        result = quarantine.verify_slot(*args)
        self.assertEqual((result['counter'],result['bootOnly'],result['end']),([],True,None))
        for changed in (dict(boot,game='peer-game'),dict(boot,mono=22),dict(boot,pid=43),
                        dict(boot,data=dict(boot['data'],entry=key(9)))):
            write(changed)
            with self.assertRaises(ValueError):
                quarantine.verify_slot(*args)
        write(boot)
        for output in [p/'decision0.json',p/'gate0.ready',cap/'runtime.jsonl']:
            output.touch()
            with self.assertRaisesRegex(ValueError,'boot-only prefix'):
                quarantine.verify_slot(*args)
            output.unlink()
        save(p/'observed.json',dict(obs,staged=4),replace=True)
        with self.assertRaisesRegex(ValueError,'cold cancellation'):
            quarantine.verify_slot(*args)
        save(p/'observed.json',obs,replace=True)
        (cap/'events.jsonl').write_bytes(series.encode(boot).rstrip(b'\n'))
        with self.assertRaisesRegex(ValueError,'boot-only prefix'):
            quarantine.verify_slot(*args)

    def test_provisional_update_is_bound_but_never_promoted(self):
        parent = dict(state=key('before'),cursor=7,step=23,model=key('old'))
        auth = dict(firstBatch=150)
        w = dict(parent,n=0,games=['a','b'],start=7)
        d = self.arch/'provisional'
        d.mkdir()
        counters = [[7,9],[8]]
        slots = [dict(game=g,counter=c) for g,c in zip(w['games'],counters)]
        child = dict(previous=parent['state'],model=dict(theta=[0]),cursor=11,step=24)
        child['policy'] = key(child['model'])
        claim = lease.reservation(auth,w,key('release'))
        inputs = dict(episodes=[dict(requests=[dict(counter=j) for j in seq]) for seq in counters])
        metrics = dict(updated=True,updates=1,parentState=parent['state'],childState=key(child),
                       next=11,used=[7,8,9],skipped=[10])
        row = dict(window=key(w),inputs=key(inputs),previous=parent['state'],status='PASS',
                   metrics=key(metrics),child=dict(state=key(child),step=24,model=child['policy'],cursor=11))
        for name,value in [('window',w),('input',inputs),('metrics',metrics),('reservation',claim),
                           ('consumption',dict(reservation=key(claim),inputs=key(inputs))),('child',child)]:
            save(d/(name+'.json'),value)
        def inspect(first=row,wire=slots):
            return quarantine.provisional(d,first,parent,auth,key('release'),wire)
        self.assertEqual(inspect()['discarded'],row['child'])
        self.assertEqual(parent['step'],23)
        with self.assertRaisesRegex(ValueError,'provisional inputs'):
            inspect(wire=[dict(slots[0],counter=[7]), slots[1]])
        with self.assertRaisesRegex(ValueError,'provisional accounting'):
            inspect(dict(row,child=dict(row['child'],cursor=10)))
        bad = dict(metrics,skipped=[9])
        (d/'metrics.json').write_bytes(series.encode(bad))
        with self.assertRaisesRegex(ValueError,'provisional accounting'):
            inspect(dict(row,metrics=key(bad)))


if __name__ == '__main__':
    unittest.main()
