import itertools
from pathlib import Path
import unittest

from handoff import (FORCED, NEAREST, TEST, TRAIN, actions, fit, fixture, joint_policies,
                     replay, rows_at, score_run, training_groups)


class HandoffTests(unittest.TestCase):
    def test_offline_screen_matches_explicit_decisions(self):
        f = [dict(hn=h, en=e) for h,e in itertools.product((0,1), repeat=2)]
        all_rules = {}
        for w in itertools.product(range(-2,3), repeat=6):
            key = tuple(FORCED.index(actions(w, point)) for point in f)
            all_rules[key] = min(all_rules.get(key, (float("inf"), ())), (sum(map(abs, w)), w))
        self.assertEqual(joint_policies(), all_rules)

        records = rows_at(Path(__file__).with_name("handoff-train.jsonl"))
        groups = training_groups(records)
        weights = [w for _,w in all_rules.values()]
        for share in (0,65,100):
            points = {}
            for w in weights:
                picked = [g[actions(w,g["00"]["fixture"])] for g in groups.values()]
                points[w] = [share*24*int(r["found"])+(100-share)*r["home"] for r in picked]
            def winner(omit=None):
                return min(weights, key=lambda w: (-sum(v for i,v in enumerate(points[w]) if i!=omit), sum(map(abs,w)), w))
            selected = winner()
            expected = sum(points[winner(i)][i] for i in range(len(groups)))
            result = replay(groups, share, cross_validate=True)
            self.assertEqual(result["weights"], list(selected))
            self.assertEqual(result["trainingScore"], sum(points[selected])/(2400*len(groups)))
            self.assertEqual(result["leaveOneOpeningOut"], expected/(2400*len(groups)))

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

        # Nothing distinguishes the actions for six seconds. The winning visits happen later.
        for r in rows:
            f = r["fixture"]
            r["movement"] = [[f["elite"], f["hunter"]]]*12 + r["movement"][12:]
            if r["arm"]=="00" and f["hn"]:
                r["movement"][-1] = [f["elite"], f["goal"]]
                r["score"],r["found"],r["home"] = score_run(f,r["movement"])
        groups = training_groups(rows)
        short = replay(groups, 65, seconds=6, cross_validate=True)
        self.assertEqual(short["weights"], [0]*6)
        self.assertEqual(short["leaveOneOpeningOut"], 0.35)
        self.assertEqual(short["fullHorizonLeaveOneOpeningOut"], 0.675)
        self.assertEqual(replay(groups,65,cross_validate=True)["fullHorizonLeaveOneOpeningOut"], 1.0)
