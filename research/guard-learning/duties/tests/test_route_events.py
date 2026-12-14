"""No game integration. Exercise the identical native-controller and signing path on tiny fixtures."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from harness import experience as old,route_events as ev
from patrol import route_capture as cap, route_study as study


def wire(c,p):
    raw=old.encode(dict(context=c,packet=p)).decode()
    return dict(wire=raw,binding=sha256(raw.encode()).hexdigest())


class Binding(unittest.TestCase):
    def setUp(self):
        self.c=dict(game='micro',opening='start',geometry='ring',frame=5,seat='h1',seq=1,call=1,
                    origin=7,legal=[17,23])
        self.p=dict(version=ev.FEATURES,rows=[dict(id=17,values=[0.1,1,1,0.5,0.2,0.4]),
                                              dict(id=23,values=[0,0.25,0.1,1,1,0.6])])
        self.rank=dict(episode='micro',frame=5,seat='h1',seq=1,room=7,legal=[17,23],
                       scores=[-1,2],original=23,pick=dict(actual=23))
        sink=BytesIO()
        prior=old.Stream(sink)
        prior.begin('micro','start','ring','fixture',89)
        self.seen=prior.observe(5,'h1',1,7,[17,23])
        self.open,self.before=map(json.loads,sink.getvalue().splitlines())

    def test_attach_preserves_prior(self):
        sink=BytesIO()
        writer=ev.Recorder(sink)
        ticket,view=ev.before_rank(writer,wire(self.c,self.p),self.open)
        self.assertEqual(self.seen['ticket'],writer.pending['previous_contract'])
        self.assertEqual(ev.join(self.open,self.before,writer.pending),view)
        self.assertNotEqual(view['columns'],self.seen['tensor']['columns'])
        self.assertTrue(view['usable'])
        ev.after_rank(writer,ticket,self.rank)
        writer.finish()
        pairs=list(ev.read(sink.getvalue().splitlines(True)))
        self.assertEqual(pairs[0][1],view)
        self.assertEqual(pairs[1][0]['index'],1)
        self.assertIsNone(pairs[1][1])
        with self.assertRaises(ValueError):
            ev.model_input(self.seen['tensor'])

    def test_missing_disabled_empty(self):
        for packet in (None,self.p):
            writer=ev.Recorder(None)
            self.p['rows'][1]['values'][2]=None
            ticket,view=writer.observe(self.c,packet)
            self.assertFalse(view['usable'])
            self.assertIsNone(view['values'][1][2])
            self.assertFalse(view['mask'][1][2])
            self.assertTrue(view['legal'][1])
            self.assertEqual(writer.pending['status'],'disabled' if packet is None else 'missing')
            ev.after_rank(writer,ticket,self.rank)
        w=ev.Recorder(None)
        token,view=w.observe(dict(self.c,legal=[]),dict(self.p,rows=[]))
        self.assertFalse(view['usable'])
        self.assertEqual(view['values'],[])
        self.assertEqual(w.pending['status'],'empty')
        w.choice(token,None)
        w.finish()

    def test_reject_drift(self):
        for k,v in [('frame',6),('seq',2),('seat','h0'),('episode','other'),('room',8),
                    ('legal',[23,17]),('original',17),('pick',dict(actual=17))]:
            w=ev.Recorder(None)
            token,_=w.observe(self.c,self.p)
            with self.subTest(k=k),self.assertRaises(ValueError):
                ev.after_rank(w,token,dict(self.rank,**{k:v}))
        for p in [dict(self.p,version='personal-view/1'),dict(self.p,rows=self.p['rows'][::-1]),
                  dict(self.p,rows=[]),dict(self.p,target=23)]:
            with self.assertRaises(ValueError):
                ev.Recorder(None).observe(self.c,p)
        for val in ([1]*5,[1,2,3,4,5,6],[1,1,0,0.7,0.5,1]):
            p=deepcopy(self.p)
            p['rows'][0]['values']=val
            with self.assertRaises(ValueError):
                ev.Recorder(None).observe(self.c,p)
        with self.assertRaises(ValueError):
            ev.before_rank(ev.Recorder(None),wire(self.c,self.p),dict(self.open,opening='other'))
        with self.assertRaises(ValueError):
            ev.unpack(dict(wire(self.c,self.p),binding='wrong'))
        w=ev.Recorder(None)
        token,_=w.observe(self.c,self.p)
        with self.assertRaises(ValueError):
            w.choice('wrong',17)
        with self.assertRaises(ValueError):
            w.finish()
        w.choice(token,23)
        with self.assertRaises(ValueError):
            w.observe(self.c,self.p)
        with self.assertRaises(ValueError):
            w.observe(dict(self.c,seat='h0',geometry='other'),self.p)

    def test_dry_wire(self):
        before=cap.bridge_changes()
        files=cap.wire(before,{'micro':['start','ring']})
        self.assertLess(files['PatrolRoute'].index('capture?.Add'),files['PatrolRoute'].index('if (score >'))
        self.assertLess(files['HunterPatrol'].index('PatrolBridge.RouteInput('),files['HunterPatrol'].index('PatrolBridge.Rank('))
        self.assertIn('Observation changed native decision',files['HunterPatrol'])
        self.assertIn('Write("route_inputs"',files['ChoiceBridge'])
        with self.assertRaises(ValueError):
            cap.wire(dict(before,PatrolRoute='bad'),{'a':['b','c']})
        with self.assertRaises(ValueError):
            cap.scratch(cap.DUTIES/'never-create')


class Pipeline(unittest.TestCase):
    def test_controller(self):
        with TemporaryDirectory(dir='/private/tmp') as tmp:
            root=Path(tmp)
            cmd=[sys.executable,'-B','-m','patrol.route_study',tmp]
            signature=subprocess.check_output(cmd+['fixture','example'])
            self.assertEqual(signature,subprocess.check_output(cmd+['fixture-verify','example']))
            self.assertEqual(json.loads((root/'audit.json').read_bytes())['status'],[True]*4)
            evidence=(root/'on.jsonl').read_bytes()
            raw=list(map(json.loads,evidence.splitlines()))
            raw[0]['scores'][0]+=1e-8
            (root/'on.jsonl').write_bytes(b''.join(map(old.encode,raw)))
            result=subprocess.run(cmd+['fixture-verify','example'],capture_output=True)
            self.assertNotEqual(result.returncode,0)
            self.assertIn(b'binary score',result.stderr)
            print('fixture controller, reader, audit and signature',signature.decode().strip())


if __name__=='__main__':
    unittest.main()
