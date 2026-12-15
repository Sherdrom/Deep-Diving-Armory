"""Mutation tests on the signed captures. Arguments are the same as for report.py."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from report import episode, report


class ControlEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        first, a, second, b = ARGS
        cls.stats = report(first, a, second, b)
        with ZipFile(second) as z:
            def get(name):
                return z.read('evidence/run/output/b/'+name)
            cls.item = json.loads(z.read('evidence/receipt.json'))['arms']['b']['rounds'][0]
            cls.model = json.loads(z.read('evidence/run/pending/intent.json'))
            cls.decision = json.loads(get('result.json'))['decisions'][0]
            cls.calls, cls.events, cls.rt = [list(map(json.loads,get('capture/'+f+'.jsonl').splitlines()))
                                            for f in ('intent0','events','runtime')]
        cls.ordered = cls.stats['windows'][1]['games'][2]['choices']
        cls.hit = next(q for q in cls.ordered if q.get('changed') and q['reason']=='entered')

    def test_control(self):
        active,shadow = self.stats['active'], self.stats['shadow']
        self.assertEqual((active['changed'],active['changedAndExecuted'],active['changedAndEntered']),
                         (41,41,6))
        self.assertEqual((shadow['suggested'],shadow['applied']),(2,0))
        self.assertEqual(active['interruptedByGate'],31)
        self.assertEqual(sum(not g['calls'] for w in self.stats['windows'] for g in w['games']),3)

    def test_wrong_pin(self):
        with self.assertRaisesRegex(ValueError, 'archive digest'):
            report(ARGS[0],'0'*64,*ARGS[2:])

    def test_slot_reversal(self):
        with self.assertRaisesRegex(ValueError, 'release binding'):
            report(*ARGS[2:],*ARGS[:2])

    def refuse(self, why, **parts):
        base = dict(model=self.model, slot='b', i=0, mode='active', item=self.item,
                    rows=self.calls, events=self.events, runtime=self.rt,decision=self.decision)
        with self.assertRaisesRegex(ValueError, why):
            episode(**dict(base,**parts))

    def test_bad_memory(self):
        for k, reason in [('x','noncausal'),('h','memory or score')]:
            rows = deepcopy(self.calls)
            rows[0][k][0] = 0.25
            self.refuse(reason, rows=rows)

    def test_incorrect_suggestion(self):
        rows = deepcopy(self.calls)
        rows[self.hit['row']-1]['suggested'] = False
        self.refuse('authority',rows=rows)

    def test_previous_action(self):
        rows = deepcopy(self.calls)
        rows[self.hit['row']-1]['activeSeq']+=1
        self.refuse('non-cache',rows=rows)

    def test_repeated_opportunity(self):
        rows = deepcopy(self.calls)
        bad = next(x for x in rows if x['reason']=='used')
        bad.update(reason='eligible',eligible=True,suggested=False,applied=False)
        self.refuse('authority|reused',rows=rows)

    def test_inconsistent_raw(self):
        for k, field, why in [('returned','target','wrong actual return'),('execution','goal','invalid replacement'),
                              ('callback','goal','dispatch'),('close','target','invalid replacement')]:
            rt = self.rt.copy()
            index = self.hit[k]-1
            rt[index] = deepcopy(rt[index])
            rt[index]['data'][field] = -99
            self.refuse(why,runtime=rt)

    def test_unearned_feedback(self):
        rt = self.rt.copy()
        ix = self.hit['delivered']-1
        rt[ix] = deepcopy(rt[ix])
        rt[ix]['data']['previous']['end'] += 1
        self.refuse('feedback',runtime=rt)

    def test_motion(self):
        row = self.calls[self.hit['row']-1]
        ix = next(i for i,e in enumerate(self.events)
                  if e['kind']=='life_motion' and e['tick']==self.hit['end'])
        ev = self.events.copy()
        ev[ix] = deepcopy(ev[ix])
        next(x for x in ev[ix]['data']['positions'] if x['id']==row['actor'])['hull'] = -1
        self.refuse('false arrival',events=ev)

    def test_missing_sample(self):
        ix = next(i for i,e in enumerate(self.events) if e['kind']=='life_sample')
        self.refuse('sample order',events=self.events[:ix]+self.events[ix+1:])

    def test_failed_cleanup(self):
        d = deepcopy(self.decision)
        d['retained'] = 1
        self.refuse('cleanup',decision=d)


if __name__ == '__main__':
    ARGS = sys.argv[1:]
    unittest.main(argv=[sys.argv[0]],verbosity=2)
