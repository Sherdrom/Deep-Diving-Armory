"""Exercise the phase reader on a pinned local pair, then mutate one field at a time."""
import copy
import json
from pathlib import Path
import sys
import unittest
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import clearance as app


def fixture(name, pin):
    with (app.LIB/name).open('rb') as f:
        if app.file_hash(f) != pin:
            raise ValueError('fixture archive')
        f.seek(0)
        with zipfile.ZipFile(f) as z:
            pid = json.loads(z.read('evidence/receipt.json'))['engine']['workers'][0]
            with z.open('evidence/run/output/a/capture/events.jsonl') as rows:
                events = [e for e in map(json.loads, rows) if e['kind'] not in
                          ('life_motion','life_sample','eligibility','life_request','choice','proposal')]
    return events, pid, [e['game'] for e in events if e['kind']=='binding']


class Clearance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events, cls.pid, cls.keys = fixture(
            'resident-wave-0192-84c6dec22da32674.zip',
            'a232d13d50792916dc908a46420e1934fe581fc83a2dd5b133263bb7806a5e98')

    def test_last_tick(self):
        events, pid, keys = fixture(
            'resident-wave-0198-9f08b52693a45b46.zip',
            '984dffbbbd65775a75abdc09e28d8aedd5e5a1d365cd4aaaa9cd23a43d678bf7')
        a, b = app.slot(events, pid, keys)
        self.assertEqual((a['frames'], b['frames']), (3570, 5400))
        self.assertEqual(a['callbacks'], ['objective', 'objective', 'objectiveDone'])
        after = next(e['data'] for e in events if e['kind']=='retired_callbacks')
        witness = after['owners'][-1].pop('binding')
        with self.assertRaisesRegex(ValueError, 'unwitnessed binding'):
            app.slot(events, pid, keys)
        after['owners'][-1]['binding'] = witness
        before = next(e['data'] for e in events if e['kind']=='native_end')
        before['bindings'].pop()
        with self.assertRaisesRegex(ValueError, 'unwitnessed binding'):
            app.slot(events, pid, keys)

    def test_windows(self):
        a,b = app.slot(self.events, self.pid, self.keys)
        self.assertEqual((a['frames'],b['frames']),(5400,3690))
        self.assertAlmostEqual(sum(b[k] for k in ('beforeBinding','load','play','cleanup')),
                               61.9686921-40.3104447)
        self.assertGreater(b['play'], b['cleanup'])

    def test_conversion(self):
        # Substitute one synthetic conversion in a copy of an ordinary ledger.
        events, pid, keys = fixture(
            'resident-wave-0198-9f08b52693a45b46.zip',
            '984dffbbbd65775a75abdc09e28d8aedd5e5a1d365cd4aaaa9cd23a43d678bf7')
        b = next(e['data']['bindings'][0] for e in events if e['kind']=='native_end')
        o = next(e['data']['owners'][0] for e in events if e['kind']=='retired_callbacks')
        b.update(kind='husk', method=100686146, character=0, controller=-1, manager=-1,
                 phase=0, transformed=-1)
        o.update(method=b['method'], binding=dict(b))
        for phase in range(6):
            b.update(phase=phase, transformed=1 if phase>=4 else -1)
            o['binding'] = dict(b)
            self.assertEqual(app.slot(events, pid, keys)[0]['callbacks'][0], 'husk')
        for change in [dict(phase=3), dict(phase=6), dict(phase=True),
                       dict(character=6), dict(transformed=0), dict(transformed=6),
                       dict(transformed=-1), dict(item=0), dict(method=100685716),
                       dict(module='unknown'), dict(kind='item'), dict(controller=5)]:
            with self.subTest(case=change), self.assertRaisesRegex(ValueError, 'conversion'):
                app.conversion({**b, **change}, 6)
        o['binding']['transformed'] = True
        with self.assertRaisesRegex(ValueError, 'unwitnessed binding'):
            app.slot(events, pid, keys)

    def test_reject(self):
        for kind, path, bad, reason in [
            ('round_end',('pid',),-1,'lifecycle'),
            ('stage',('wall',),0,'worker clock'),
            ('life_endpoint',('data','terminal'),False,'no terminal'),
            ('native_end',('game',),'other','wrong round'),
            ('retired_callbacks',('data','after'),1,'queue'),
            ('cohorts',('data','rows',0,'alive'),1,'cohort'),
            ('clear',('data','old',0),True,'object retained'),
            ('clear_check',('data','counts','coroutines'),1,'active table'),
            ('between_check',('data','table','handles',0),True,'bridge not cleared'),
            ('between',('game',),'other','boundary game'),
            ('retention',('data','subscribers'),1,'subscription'),
            ('final',('data','old'),[],'object retained'),
            ('done',('kind',),'root_report','residual'),
        ]:
            with self.subTest(kind=kind):
                events = copy.deepcopy(self.events)
                target = next(e for e in events if e['kind']==kind)
                for key in path[:-1]:
                    target=target[key]
                target[path[-1]]=bad
                with self.assertRaisesRegex(ValueError,reason):
                    app.slot(events,self.pid,self.keys)


if __name__ == '__main__':
    unittest.main()
