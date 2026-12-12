from unittest import TestCase

from patrol import empty_water as water


class EmptyWaterTests(TestCase):
    def setUp(self):
        self.data = water.read()

    def test_same_arrival_bins_do_not_override_changed_environment(self):
        report = water.report(self.data)
        self.assertEqual((report["faster"],len(report["detail"])),(12,12))
        self.assertAlmostEqual(report["saved"],.6095573,places=6)
        self.assertEqual(report["same"],dict(doors=12,wet=12,chars=12,own=12,items=0,total=0,
                                             kinds=0,path=12,five=12,twelve=12))
        self.assertFalse(report["passed"])
        arrived = [(r["full"]["first"],r["empty"]["first"]) for r in report["detail"]
                   if r["full"]["twelve"]]
        self.assertEqual((len(arrived),max(abs(x-y) for x,y in arrived)),(6,47))

    def test_mode_or_submarine_change_is_rejected(self):
        self.data["water"][1]["empty"] = False
        with self.assertRaisesRegex(ValueError,"schedule"):
            water.report(self.data)
        self.data["water"][1]["empty"] = True
        self.data["water"][1]["before"]["local"]["own"] = "other"
        with self.assertRaisesRegex(ValueError,"authored"):
            water.report(self.data)

    def test_coordinate_offsets_cannot_hide_route_changes(self):
        self.data["shift"][1]["before"]["shift"]["dy"] = "16000"
        with self.assertRaisesRegex(ValueError,"topology"):
            water.report(self.data)
        self.data["shift"][1]["before"]["shift"]["dy"] = "15000"
        self.data["water"][2]["before"]["local"]["routes"] = "other"
        with self.assertRaisesRegex(ValueError,"translation"):
            water.report(self.data)

    def test_incomplete_frame_data_or_retargeting_do_not_count_as_stalls(self):
        track = self.data["water"][0]["tracks"][0]
        track["frames"][314][3] = 0
        with self.assertRaisesRegex(ValueError,"Command changed"):
            water.report(self.data)
        track["frames"].pop()
        with self.assertRaisesRegex(ValueError,"sample"):
            water.report(self.data)

    def test_missing_or_repeated_workers_cannot_be_paired(self):
        self.data["water"][-1] = self.data["water"][-2]
        with self.assertRaisesRegex(ValueError,"reordered"):
            water.report(self.data)

    def test_matching_seeds_can_change_dynamic_items_even_with_a_level(self):
        scenes = water.repeated_scenes(self.data)
        self.assertEqual(scenes["previous"]["points"],dict(pairs=24,sameItems=12))
        self.assertEqual(scenes["previous"]["sides"],dict(pairs=24,sameItems=3))
        self.assertEqual(scenes["repeat"]["full"],dict(pairs=4,sameItems=0,sameTypes=1))
        self.assertEqual(scenes["repeat"]["empty"],dict(pairs=4,sameItems=4,sameTypes=4))
        self.assertLess(water.startup()["failed"],90)
