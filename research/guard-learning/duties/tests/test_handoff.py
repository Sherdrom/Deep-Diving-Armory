from contextlib import redirect_stdout
import io
import itertools
from pathlib import Path
import signal
import sys
import tempfile
import unittest
from unittest.mock import patch

from patrol.handoff import (FORCED, NEAREST, TEST, TRAIN, actions, fit, fixture, joint_policies,
                     main, replay, required_defenders, rows_at, score_run, training_groups, verify_encounter)


class HandoffTests(unittest.TestCase):
    def test_only_required_mission_roles_count_toward_clearance(self):
        ids = [10, 11, 12, 13, 14]
        self.assertEqual(required_defenders({"ordinary": 105}, ids), [10])
        f = {"ordinary": 105, "missionCast": {"ordinary": {}, "resident": {}}}
        self.assertEqual(required_defenders(f, ids), [10, 13])
        with self.assertRaises(ValueError):
            required_defenders({"missionCast": {"ordinary": {}}}, ids)
        with self.assertRaises(ValueError):
            required_defenders({"missionCast": {"entrant": {}}}, ids)

    def test_encounter_judge_rejects_truncated_and_duplicate_samples(self):
        row = rows_at(Path(__file__).resolve().parents[1] / "results/patrol/handoff-transfer.jsonl")[0]
        verify_encounter(row, row["fixture"])
        with self.assertRaises(ValueError):
            verify_encounter(dict(row, trace=row["trace"][:1], end=None), row["fixture"])
        with self.assertRaises(ValueError):
            verify_encounter(dict(row, trace=[row["trace"][0], *row["trace"]]), row["fixture"])

    def test_interrupted_collection_finishes_and_resumes(self):
        def sample(server, seed, f, arm, model):
            if interrupt:
                signal.raise_signal(signal.SIGINT)
            return dict(seed=seed, fixture=f, arm=arm)
        with tempfile.TemporaryDirectory() as tmp:
            records = Path(tmp)/"pilot.jsonl"
            argv = ["handoff.py","pilot",str(records),"--recycle-every","2"]
            with patch.object(sys,"argv",argv), patch("patrol.handoff.TrialServer") as factory, \
                 patch("patrol.handoff.episode",side_effect=sample), patch("patrol.handoff.close") as close, redirect_stdout(io.StringIO()):
                server = factory.return_value
                server.call.return_value = {"running":False}
                interrupt = True
                with self.assertRaises(SystemExit) as exit_status:
                    main()
                self.assertEqual(exit_status.exception.code,130)
                self.assertEqual(len(rows_at(records)),1)
                close.assert_called_once_with(server,True)
                interrupt = False
                main()
                rows = rows_at(records)
                self.assertEqual(len({(r["seed"], r["arm"]) for r in rows}),4)
                self.assertEqual(len(rows),4)
                server.recycle.assert_called_once()

    def test_offline_screen_matches_explicit_decisions(self):
        f = [dict(hn=h, en=e) for h,e in itertools.product((0,1), repeat=2)]
        all_rules = {}
        for w in itertools.product(range(-2,3), repeat=6):
            key = tuple(FORCED.index(actions(w, point)) for point in f)
            all_rules[key] = min(all_rules.get(key, (float("inf"), ())), (sum(map(abs, w)), w))
        self.assertEqual(joint_policies(), all_rules)

        records = rows_at(Path(__file__).resolve().parents[1] / "results/patrol/handoff-train.jsonl")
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
