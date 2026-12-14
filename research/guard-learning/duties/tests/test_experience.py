"""Synthetic, non-game tests of the exact writer → subprocess → audit → receipt path."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from harness import experience as ev,experience_study as study


def fixture():
    t={k:[] for k in ('episodes','actions','ranks','senses','closure','referee','starts')}
    t['design']=dict(build='fixture-build',jobs=[])
    for run in (1,2):
        tag=f'run-{run}-77'
        game='synthetic-'+tag
        end=5400 if run==1 else 30
        ids=[3,7]
        counts=dict(h0=3,h1=1) if run==1 else dict(h0=0,h1=0)
        t['design']['jobs'].append(dict(seed=77,tag=tag,tier=8,mode='N'))
        t['episodes'].append(dict(episode=game,layout='micro:6:9',actors=['h0','h1'],counts=counts,
                                  won=run==2,truncated=False,end=end))
        t['starts'].append(dict(episode=game,ids=ids))
        t['closure'].append(dict(episode=game,counts=counts,sampled=end,end=end,lost=False,fallbacks=0))
        victim=dict(dead=False,down=run==2,lastattacker=7 if run==2 else None)
        t['referee'].append(dict(fixture=dict(home=6,target=9,layout='micro'),hunters=ids,entrant=9,
            seed=77,build='fixture-build',arm='station',gates=[],at90=dict(ticks=end,win=run==2,final={'9':victim})))
        t['senses'].append(dict(episode=game,observations=[]))
        if run==2:
            continue
        for a,k,prior,start,issue,stop,room,legal,pick,status,reason in [
                (0,1,None,2,2,6,6,[8,11],11,'completed','entered'),
                (1,1,None,2,2,end,6,[8,10,12],8,'censored','episode_end'),
                (0,2,1,6,8,12,11,[1,4,7],4,'failed','native_deadline'),
                (0,3,None,12,None,18,11,[4,7],7,'interrupted','contact')]:
            seat=f'h{a}'
            t['actions'].append(dict(episode=game,actor=seat,seq=k,previousSeq=prior,start=start,issued=issue,
                end=stop,origin=room,legal=legal,target=pick,outcome=status,reason=reason,requests=int(issue is not None),
                samples=0,roomChanges=0,openPath=0,unreachable=0,lastRoom=pick if status=='completed' else room))
            t['ranks'].append(dict(episode=game,frame=start,seat=seat,id=ids[a],seq=k,room=room,
                legal=legal,scores=[9 if r==pick else -4 for r in legal],original=pick,pick=dict(actual=pick),
                previousSeq=prior))
            t['senses'][-1]['observations'].append([start,ids[a],0,False])
    crew=[]
    for duty in ('01','11'):
        receipts={name:f'DDAWING id={i+1} role={role} bit={1-i} bias={duty[i]} weight=0 patrol={duty[i]}'
                  for i,(name,role) in enumerate([('resident','outpost'),('hunter','hunter')])}
        trace=[[at,{'1':dict(hull=l,removed=False),'2':dict(hull=r,removed=False)}]
               for at,l,r in [(0,1,3),(90,2,3),(180,2,8),(360,5,8)]]
        crew.append(dict(ids=[1,2],trace=trace,receipts=receipts,arm=duty))
    return dict(timeline=t,crew=crew)


def invoke(root,data,mode='fixture',success=True):
    cmd=[sys.executable,'-B','-m','harness.experience_study',str(root),mode,'demo']
    p=subprocess.run(cmd,input=ev.encode(data),capture_output=True)
    if (p.returncode==0)!=success:
        raise AssertionError(p.stderr.decode())
    return p.stdout


class Contract(unittest.TestCase):
    def test_full_receipt_and_read_only(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            blob=fixture()
            receipt=invoke(root,blob)
            self.assertEqual(invoke(root,blob,'fixture-verify'),receipt)
            report=study.load(root/'audit.json')
            self.assertEqual(report['coverage']['valid'],2)
            self.assertEqual(report['coverage']['delivered'],1)
            self.assertEqual(report['positive']['steps'],24)
            self.assertTrue(study.load(root/'receipt.json')['fixture'])
            rows=(root/'events.jsonl').read_bytes().splitlines(True)
            pre=ev.personal_prefix(rows,'h0',3)
            self.assertIsNone(pre['view'].obs.previous)
            self.assertEqual(pre['tensor']['values'][0],[1]+[None]*5)
            self.assertEqual(ev.personal_prefix(rows,'h0',2)['view'].obs.previous.frames,4)
            self.assertIsNone(next(v['outcome_label'] for k,v in ev.decisions(rows) if k[1]=='h1'))
            (root/'station.json').write_bytes(b'[]\n')
            invoke(root,blob,'fixture-verify',False)

    def test_false_provenance(self):
        for kind in ('rank','closure','seat','injected'):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as d:
                blob=fixture()
                t=blob['timeline']
                if kind=='rank':
                    t['ranks'][0]['original']=8
                elif kind=='closure':
                    t['closure'][0]['counts']=dict(h0=2,h1=2)
                elif kind=='seat':
                    t['starts'][0]['ids']=[7,3]
                else:
                    t['actions'][-1]['previousSeq']=2
                invoke(d,blob,success=False)
                self.assertTrue((Path(d)/'STOP.json').is_file())
                self.assertFalse((Path(d)/'receipt.json').exists())

    def test_bad_event_order_and_binding(self):
        with tempfile.TemporaryDirectory() as d:
            invoke(d,fixture())
            raw=(Path(d)/'events.jsonl').read_bytes().splitlines(True)
            for kind,changes in [('open',{'schema':'personal-events/0'}),('open',{'task':'wing-duty-prefix/1'}),
                     ('observe',{'seat':'h2'}),('observe',{'seq':2}),('issue',{'frame':1}),
                     ('choose',{'seat':'h1'}),('verdict',{'won':None}),('close',{'frame':5401})]:
                records=list(map(json.loads,raw))
                next(r for r in records if r['kind']==kind).update(changes)
                with self.assertRaises(ValueError):
                    list(ev.read_events(map(ev.encode,records)))
            for kind,changes in [('choose',dict(index=0)),('choose',dict(ticket='old')),('choose',dict(target=8)),
                    ('observe',dict(legal=[11,8])),('observe',dict(legal=[8,8])),
                    ('observe',dict(teacher=11)),('deliver',dict(previous_seq=2)),
                    ('close',dict(outcome='failed')),('close',dict(outcome='censored',reason='episode_end'))]:
                records=list(map(json.loads,raw))
                next(r for r in records if r['kind']==kind)['payload'].update(changes)
                with self.assertRaises(ValueError):
                    list(ev.read_events(map(ev.encode,records)))
            for invalid in (raw[:-1],raw+raw,raw[:3]+raw[2:],raw[:2]+raw[3:]):
                with self.assertRaises(ValueError):
                    list(ev.read_events(invalid))

    def test_streaming_reset(self):
        log=BytesIO()
        w=ev.Stream(log)
        for game in ('g','h'):
            w.begin(game,'opening','layout','synthetic',0)
            seen=w.observe(3,'h1',1,10,[6,3])
            self.assertIsNone(seen['view'].last_target)
            self.assertEqual(seen['tensor']['mask'],[[False]*6]*2)
            w.choose(3,'h1',1,seen['ticket'],1,3)
            w.close(8,'h1',1,3,'interrupted','contact')
            w.finish(30,False,False,{'h0':0,'h1':1})
        w.eof()
        self.assertEqual(len(list(ev.decisions(log.getvalue().splitlines(True)))),2)

    def test_shape_alone_is_not_authority(self):
        x=dict(role=0,own_bit=1,executed_duty=1,changed_room=0)
        for task,seat,data in [(ev.TASK,'outpost',x),(study.STATION,'h0',x),(study.STATION,'hunter',x),
                (study.STATION,'outpost',dict(x,terminal=True)),(study.STATION,'outpost',dict(x,own_bit=None))]:
            with self.assertRaises(ValueError):
                study.station_input(task,seat,[data]*6)


if __name__=='__main__':
    unittest.main()
