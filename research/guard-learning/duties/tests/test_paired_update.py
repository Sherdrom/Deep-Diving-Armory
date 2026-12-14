"""Synthetic assertions only. No training, real starts or games."""
import unittest
from unittest.mock import patch

from harness import paired_update as u
from harness.named_report import Blocked


class Signed(unittest.TestCase):
    def test_direction_and_tie(self):
        vectors = [[0]*7]
        for j in range(4):
            x = [int(k==j) for k in range(7)]
            vectors += [x,[-v for v in x]]
        fit,versions = u.update(vectors,[1,5,1,0,5,3,3,-1,-4])
        self.assertEqual(fit['best'],1)
        self.assertEqual(versions['B'],vectors[1])
        self.assertEqual(versions['G'],[4,-5,0,3,0,0,0])
        self.assertEqual(u.update(vectors,[0]*9)[1],dict.fromkeys('ZGB',[0]*7))

    def test_real_binding_path(self):
        # Distinct identities and identical policies. The last seed must block all callbacks if damaged.
        with patch.object(u.a.duel,'play',side_effect=AssertionError):
            self.assertEqual(u.synthetic(),{'G-B':144,'G-Z':128,'B-Z':-16})
            models,directory = {},{}
            for seed in u.SEEDS:
                directory[seed] = []
                for side in u.SIDES:
                    for tag in 'ZGB':
                        m = dict(side=side,rules='room-duel/1',method=tag,weights=[0]*7,seed=seed)
                        models[u.sha(m)] = m
                        directory[seed].append([side,tag,u.sha(m),u.execution(side,m)])
            plan = dict(source=dict(test={s:['one','two'] for s in u.SIDES}))
            calls = []
            def ready(readers):
                calls.append(len(readers))
                results = {s:c(u.pre.probe(c.engine.book))['contrasts'] for s,c in readers.items()}
                result = u.summarize(results,models,2304)
                self.assertEqual([result['combined'][k]['net'] for k in u.PAIRS],[576,512,-64])
                self.assertTrue(result['support'])
            u.bound(plan,models,directory,ready)
            directory[u.SEEDS[-1]][-1][2] = 'mismatched'
            with self.assertRaises(Blocked):
                u.bound(plan,models,directory,ready)
            self.assertEqual(calls,[4])


if __name__=='__main__':
    unittest.main()
