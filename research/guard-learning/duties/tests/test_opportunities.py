from unittest import TestCase

from patrol import native_forecast, opportunities as op, pair_forecast


class OpportunitiesTests(TestCase):
    def test_shared_room_once_then_reentry_can_only_catch_movers(self):
        observe = op.sample_clock([[1],[0,2],[1]])
        _,_,first = observe((0,0,1,1))
        self.assertEqual(first[1],1)
        self.assertEqual(first[5],1)
        self.assertAlmostEqual(first[3],.25)
        self.assertAlmostEqual(first[2],first[6])
        self.assertAlmostEqual(first[8],.25)
        _,_,again = observe((0,0,1,1,1,1))
        self.assertEqual(again[1:4],(0,0.,0.))
        self.assertGreater(again[-1],0)
        self.assertEqual(first,observe((0,0,1,1))[2])

    def test_fork_requires_both_positions_and_identical_choice_times(self):
        before,after = [0]*20,[0]*20
        left,right = [1]*20,[1]*20
        self.assertEqual(op.fork((before,after),(left,right)),20)
        right[4] = 2
        after[6] = 2
        self.assertEqual(op.fork((before,after),(left,right)),4)
        after[5] = 2
        with self.assertRaisesRegex(ValueError,"Position"):
            op.fork((before,after),(left,right))
        right[4] = -1
        with self.assertRaisesRegex(ValueError,"clocks"):
            op.fork((before,after),(left,right))

    def test_only_preceding_report_can_define_shared_branch(self):
        graph = [[1,2],[0],[0,3],[2]]
        orders = [[1,2,1,1],[1,2,2,2]]
        self.assertEqual(op.branch(graph,[0]*4,orders,2),"shared")
        self.assertEqual(op.branch(graph,[2,0,0,0],orders,2),"visited")
        orders[0][1],orders[0][3] = 1,2
        self.assertEqual(op.branch(graph,[0]*4,orders,2),"otherNew")

    def test_quantity_and_mass_per_room_do_not_mix(self):
        quantity,quality = op.separate(dict(new=6,newMobile=.12),dict(new=4,newMobile=.16))
        self.assertAlmostEqual(quantity,.06)
        self.assertAlmostEqual(quality,-.10)
        with self.assertRaises(ValueError):
            op.separate(dict(new=0),dict(new=1))

    def test_frozen_opportunity_rows_match_both_control_batches(self):
        result = list(op.summarize(op.replay()))
        self.assertEqual(len(result),8)
        self.assertEqual(sum(sum(r["forks"]) for r in result),39312)
        for r in result:
            self.assertEqual(sum(s["n"] for s in r["exits"].values()),r["eligible"])
            if r["profile"]=="slow":
                quantity,quality = r["components"]
                self.assertGreater(quantity,0)
                self.assertLess(quantity+quality,0)


class PairForecastTests(TestCase):
    def test_protect_one_stop_even_when_all_other_counts_match(self):
        row = pair_forecast.read("options-test")[0]
        original = pair_forecast.fixed_arms(row)
        row["joint"][0]-=1
        row["joint"][4]+=1
        self.assertEqual(original,pair_forecast.fixed_arms(row))
        row["joint"][4]-=1
        row["joint"][8]+=1
        self.assertNotEqual(original,pair_forecast.fixed_arms(row))

    def test_frozen_screen_and_replication_remain_distinct(self):
        results = pair_forecast.verified()
        self.assertIsNone(results["passage-train"]["winner"])
        self.assertNotIn("passage-validation",results)
        self.assertIsNone(results["joint-validation"]["winner"])
        self.assertEqual(results["options-validation"]["winner"],2)
        self.assertTrue(all(r["passed"] for r in results["test"].values()))
        self.assertEqual(results["test"]["slow"]["radio"]["hits"][2:4],[1802,1774])
        self.assertFalse(results["repeat"]["slow"]["passed"])
        for profile,diff in (("regular",-23),("slow",-36)):
            group = results["repeat"][profile]
            comparison = group["vsProjectedNext"]["maps"].values()
            hits = group["radio"]["hits"]
            self.assertEqual(hits[2]-hits[5],diff)
            self.assertEqual(sum(g["gains"]-g["losses"] for g in comparison),diff)
            self.assertLess(sum(g["expected"] for g in comparison),0)


class NativeForecastTests(TestCase):
    def test_latest_receipt_only_and_no_guessed_intermediate_stop(self):
        from types import SimpleNamespace
        frames = [SimpleNamespace(room=30)]*720
        messages = [(2,10,20),(120,10,30),(121,20,30),(361,10,0)]
        links = {10:[20],20:[10,30],30:[20]}
        samples = list(native_forecast.snapshot(frames,messages,links,sorted(links),42))
        self.assertEqual([r[2:] for r in samples],
                         [[-1,-1],[0,-1],[1,2],[-1,-1],[0,-1],[-1,-1],[-1,-1]])

    def test_native_observations_have_safe_history_fallback(self):
        counts = native_forecast.verified()
        self.assertEqual((counts["tracks"],counts["samples"]),(96,1344))
        self.assertEqual((counts["actorsWithJump"],counts["fallback"]),(26,17))
        self.assertEqual((counts["eligible"],counts["differentFresh"]),(363,114))
        self.assertEqual(counts["differentFresh"],counts["different"])
