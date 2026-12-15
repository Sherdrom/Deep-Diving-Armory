from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parent))
from plan import native, s, score, prereg, ancestry, layout, key, panels, expand
import window

PARENT = dict(file='resident-finished-0220-fdd8950f2366b135.json',
              pin='9d451f9ccd04c9422805cb9e83e2fecae0cced295aa68c273e9756d7be104d1b')
LAST = dict(file='resident-finished-0223-2d4891e156208aaa.json',
            plan='2d4891e156208aaa312caf48aa60e7a3cdc843de3514b35dd30f389057af9ae2')


class Panel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pin = 'e0bef495011f1cb685eff4c2f836d6a9b17ca217dff436b7deefbefdf1f72e57'
        cls.protocol = prereg('dry01', PARENT, LAST, 2)
        cls.files = expand(cls.protocol,cls.pin)

    def test_canonical(self):
        for group in panels():
            self.assertNotEqual(group['input'],group['allow'])
            self.assertEqual(group['allow'],key(group['registry']))
            self.assertEqual(group['registry'],json.loads(s.raw(group['registry'])))

    def test_swapped_slots(self):
        jobs = layout('dry01')
        self.assertEqual(len({j['run'] for j in jobs}),18)
        self.assertEqual([j['series'] for j in jobs[9:]],
                         [j['series'] for j in jobs[8::-1]])
        seen=set()
        for j in jobs:
            plan = self.files[j['run']+'.json']
            measure = self.files['score-'+j['series']+'.json']
            score.recheck(measure)
            lanes = plan['lanes']
            self.assertEqual(lanes[j['childSlot']]['published']['pin'],self.pin)
            self.assertEqual(j['childSlot'],'a' if j['repeat']==1 else 'b')
            other=lanes['b' if j['childSlot']=='a' else 'a']
            self.assertEqual(other['role'],{'L/N':'N','L/follow':'F','L/L':'L'}[j['contrast']])
            if other['role']=='L':
                self.assertEqual(other['published']['pin'],PARENT['pin'])
            self.assertEqual(measure['comparison'],j['contrast'])
            self.assertFalse(measure['training'] or plan['holdout'])
            seen.update((j['series'],n,j['childSlot']) for n in plan['seeds'])
        self.assertEqual(len(seen),36)

    def test_official_draft(self):
        with tempfile.TemporaryDirectory() as t:
            for j in self.protocol['jobs'][:3]:
                doc=self.files[j['run']+'.json']
                reg=Path(t)/(j['run']+'.json')
                s.head.write(reg,doc['registry'])
                def cli(a):
                    p=a['published']
                    return ('L:'+p['file']+':'+p['pin']) if p else a['role']
                other=native.draft(j['run'],reg,doc['allow'],doc['seeds'],
                                   *(cli(doc['lanes'][k]) for k in 'ab'))
                self.assertEqual(s.raw(other),s.raw(doc))
                self.assertEqual(set(native.resolve(doc)),{'a','b'})

    def test_cursor_only_edge(self):
        edges=self.files['lineage.json']
        self.assertEqual([x['step'] for x in edges],[95,95,97])
        self.assertEqual([x['cursor'] for x in edges],[5401,5461,5573])
        self.assertEqual(edges[0]['model'],edges[1]['model'])
        self.assertNotEqual(edges[0]['state'],edges[1]['state'])

    def test_no_post_selection(self):
        for changed in (dict(maxGames=76),dict(jobs=layout('later')),dict(main='L/N'),
                        dict(finalHoldout=True),dict(retries=1),dict(training=True)):
            with self.assertRaises(ValueError):
                expand(dict(self.protocol,**changed),self.pin)
        for ref in (dict(PARENT,pin='0'*64),dict(PARENT,file=LAST['file'])):
            with self.assertRaises(ValueError):
                ancestry(LAST,self.pin,ref,2)
        with self.assertRaises(ValueError):
            ancestry(LAST,self.pin,PARENT,3)

    def test_sealed_panel_no_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for k,v in self.files.items():
                s.head.write(folder/k,v)
            index = {k:key(v) for k,v in self.files.items()}
            s.head.write(folder/'index.json',index)
            p,files = window.frozen(folder,key(index))
            self.assertEqual((p,files),(self.protocol,self.files))
            (folder/'dry01l12.json').write_bytes(s.raw(files['dry01l11.json']))
            with self.assertRaisesRegex(ValueError,'wrong bytes'):
                window.frozen(folder,key(index))

    def test_planned_subset_and_missing_grants(self):
        self.assertEqual(len(window.portion(self.protocol,13,6)),6)
        for numbers in ((0,1),(1,0),(1,7),(18,2)):
            with self.assertRaises(ValueError):
                window.portion(self.protocol,*numbers)
        with patch.object(window,'frozen',return_value=(self.protocol,self.files)), \
             patch.object(window.subprocess,'run') as launch:
            release = dict(index='mock',start=1,count=2,jobs=[dict(run=j['run']) for j in self.protocol['jobs'][:2]])
            for grants in ({}, {'dry01n11':'0'*64}, {'dry01n11':'1'*64,'dry01l11':'1'*64}):
                with self.assertRaisesRegex(ValueError,'authorization list'):
                    window.consume(None,None,'mock',release,grants,None)
            launch.assert_not_called()


if __name__=='__main__':
    unittest.main()
