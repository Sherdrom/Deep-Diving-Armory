from unittest import TestCase
from zipfile import ZipFile
import json

from patrol.coverage import (DUTIES, LAYOUT, MODELS, bounds, delivery, evaluate,
                             native_attempt, opening_check, progress_check, read, selection)
from station.connectivity import snapshot_maps


class CoverageTest(TestCase):
    @classmethod
    def setUpClass(cls):
        with ZipFile(DUTIES/"archives/station-survey-native.zip") as z:
            cls.network = list(map(json.loads, z.open("network.jsonl")))
            cls.validation = list(map(json.loads, z.open("validation.jsonl")))
            cls.graphs = snapshot_maps(cls.network + list(map(json.loads, z.open("calibration.jsonl"))))

    def test_frozen_weights_and_tied_window(self):
        train, window = read("train"), read("window")
        first, second = selection(train, window)
        self.assertEqual(first, json.loads((MODELS/"patrol-coverage.json").read_bytes()))
        self.assertEqual(second["Weights"], first)
        self.assertEqual(second["Window"], 3)
        window[-2:] = reversed(window[-2:])
        with self.assertRaises(ValueError):
            selection(train, window)

    def test_confirmation_uses_both_profiles_and_local_only_once(self):
        for name, regular in (("test", False), ("confirm", True)):
            rows = read(name)
            self.assertEqual(evaluate(rows, "regular")[2], regular)
            totals, labels, passed = evaluate(rows, "slow")
            self.assertFalse(passed)
            for duo in (False, True):
                for moving in (True, False):
                    self.assertEqual(labels[duo, moving]["n"], 3072)
                for key in ("hand", "released", "full", "next", "mute"):
                    self.assertEqual(sum(labels[duo, m][key] for m in (True, False)), totals["six", duo][key])
        self.assertEqual(totals["six", False]["full"]-totals["six", False]["hand"], 179)
        self.assertEqual((totals["six", True]["fullOnly"], totals["six", True]["nextOnly"]), (31, 36))

    def test_unreceived_room_report_and_joint_table_cannot_drift(self):
        rows = read("test")
        r = next(x for x in rows if x["profile"] == "regular" and not x["local"])
        detail = r["detail"]
        key = next(iter(detail))
        detail[str(int(key) ^ 64)] = detail.pop(key)
        with self.assertRaisesRegex(ValueError, "undelivered"):
            evaluate(rows, "regular")
        rows = read("confirm")
        next(r for r in rows if r["profile"] == "slow")["detail"].clear()
        with self.assertRaisesRegex(ValueError, "Joint counts"):
            evaluate(rows, "slow")

    def test_equal_map_expectations_and_all_junctions(self):
        data = read("expected")
        result = bounds(data, self.graphs)
        hand, actual, best = result["slow"]
        self.assertAlmostEqual(actual-hand, .03238933578817)
        self.assertAlmostEqual(best-hand, .03253344204731)
        self.assertLess(actual, best)
        data[0]["starts"].pop()
        with self.assertRaises(ValueError):
            bounds(data, self.graphs)

    def test_openings_match_native_candidates_without_using_visitor_as_input(self):
        data = read("openings")
        graph = self.graphs[LAYOUT]
        result = opening_check(data, self.network, self.validation, graph)
        self.assertEqual((result[21001]["initial"], result[21011]["initial"]), (23, 8))
        self.assertEqual([result[s]["revised"] for s in (21001, 21011)], [120, 124])
        native = native_attempt(self.validation, result, self.network)
        self.assertEqual((native["request"], native["changed"], native["arrived"]), (630, (930, 120), False))
        self.assertEqual(native["path"], list(range(660, 901, 30)))
        self.assertEqual(native["entry"], (1487, -220))
        self.assertEqual(native["distances"], [2192, 2053, 1913, 1773, 1634, 1494, 1354, 1215, 1076])
        data[0]["revised"] = data[0]["start"]
        with self.assertRaises(ValueError):
            opening_check(data, self.network, self.validation, graph)

    def test_radio_plan_follow_through(self):
        rows = read("delivery")
        totals = delivery(rows)
        self.assertEqual(totals["slow", "all"], [2664, 19512, 1524, 3472, 7140, 4940])
        self.assertEqual(sum(totals["regular", "all"]), 45738)
        rows[0]["early"][0] += 1
        with self.assertRaises(ValueError):
            delivery(rows)

    def test_progress_holds_original_pairs_fixed(self):
        rows = read("delivery")
        result = progress_check(rows, read("confirm"))["slow"]
        self.assertEqual((result["full"], result["next"], result["progress"]), (1708, 1713, 1708))
        self.assertEqual((result["forecastMissed"], result["confirmedMissed"]), (468, 200))
        self.assertEqual((result["gained"], result["lost"]), (20, 20))
        rows[0]["paired"][0] -= 1
        rows[0]["paired"][1] += 1
        with self.assertRaisesRegex(ValueError, "changed a frozen result"):
            progress_check(rows, read("confirm"))
