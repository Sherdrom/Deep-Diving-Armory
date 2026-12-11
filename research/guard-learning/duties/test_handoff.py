import unittest

from handoff import FORCED, NEAREST, TEST, TRAIN, actions, fit, fixture, score_run


class HandoffTests(unittest.TestCase):
    def test_split_and_fixed_baseline(self):
        groups = []
        for seeds in (TRAIN,TEST):
            fixtures = [fixture(seed,seeds.start) for seed in seeds]
            self.assertEqual({(f["en"],f["hn"]) for f in fixtures},
                             {(a,b) for a in (False,True) for b in (False,True)})
            groups.append({tuple(f.values()) for f in fixtures})
            for f in fixtures:
                self.assertEqual(actions(NEAREST,f),"01" if f["en"] and not f["hn"] else "10")
        self.assertTrue(groups[0].isdisjoint(groups[1]))

    def test_counterfactual_training(self):
        rows=[]
        for s in TRAIN:
            f=fixture(s,TRAIN.start)
            for arm in FORCED:
                wanted="01" if f["en"] and not f["hn"] else "10"
                trace=[[f["elite"], f["goal"] if arm==wanted else f["hunter"]]]*24
                score,found,home=score_run(f,trace)
                initial=[f"hn={int(f['en'])} other={arm[0]} assign={arm[1]}",
                         f"hn={int(f['hn'])} other={int(f['en'])} assign={arm[0]}"]
                rows.append(dict(seed=s,arm=arm,fixture=f,build="sample",movement=trace,score=score,
                                 found=found,home=home,initial=initial))
        w=fit(rows)["weights"]
        self.assertTrue(all(actions(w,r["fixture"])==actions(NEAREST,r["fixture"]) for r in rows))
        with self.assertRaises(ValueError):
            fit(rows[:-1])
        with self.assertRaises(ValueError):
            fit([*rows[:-1],{**rows[-1],"home":-1}])
        with self.assertRaises(ValueError):
            fit([*rows[:-1],{**rows[-1],"initial":rows[-4]["initial"]}])
