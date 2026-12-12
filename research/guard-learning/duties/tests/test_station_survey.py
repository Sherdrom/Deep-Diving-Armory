import json
from unittest import TestCase
from zipfile import ZipFile

from harness.maps import rooms
from station.connectivity import compare, snapshot_maps
from station.replay_survey import ARCHIVES, check_screen
from station.survey import (choices, decode, describe, extensions, ownership, progress_report,
                            report, validation_report, vessel_report)


def rows(phase):
    with ZipFile(ARCHIVES / "station-survey-native.zip") as archive:
        with archive.open(phase + ".jsonl") as raw:
            return list(map(json.loads, raw))


class SurveyTest(TestCase):
    def test_tracking_does_not_require_sharing_a_hull(self):
        data = report(rows("survey"))
        self.assertEqual(data[17025]["outcomes"], {"draw": 9})
        self.assertEqual(data[17041]["second"]["tracked"], 1)
        self.assertNotIn("shared", data[17041]["second"])
        self.assertEqual(data[17026]["second"]["tracked"], 8)

    def test_rejects_missing_or_inconsistent_observations(self):
        test = rows("survey")[0]
        test["survey"].pop()
        with self.assertRaises(ValueError):
            describe(test)
        with self.assertRaises(ValueError):
            decode("0,0,0,Patrol,None,60,0,0,2,0,0,,0,0,0,none,0,0,0,0")

    def test_direction_uses_the_recorded_tie_break(self):
        test = next(r for r in rows("direction") if r["seed"] == 17041 and r["arm"] == "bearing")
        first = next(e for e in choices(test) if e[2:4] == (95, 97))
        self.assertEqual(first[4:7], (42, 119, 119))
        test["arm"] = "patrol"
        with self.assertRaises(ValueError):
            list(choices(test))

    def test_deadline_recovery_and_missing_counter(self):
        data = rows("progress")
        contrasts = progress_report(data)[17041]["totals"]
        self.assertEqual(contrasts["bearing"]["tracked"], 0)
        self.assertEqual(contrasts["progress"]["tracked"], 4)
        self.assertEqual(len(contrasts["winGainedOnExtension"]), 3)
        row = next(r for r in data if r["seed"] == 17041 and r["arm"] == "progress")
        turn = next(e for e in extensions(row) if e["goal"] == 119)
        self.assertLessEqual(turn["since"], 60)
        row["extensions"][turn["sample"]//30][str(turn["actor"])] = "0:"
        with self.assertRaises(ValueError):
            list(extensions(row))

    def test_independent_screen_and_duplicate_pair(self):
        data = rows("validation")
        result = validation_report(data)
        self.assertFalse(result["passed"])
        self.assertEqual(result["pairedP"], 1)
        self.assertEqual(result["gainsWithChange"], [21008])
        with self.assertRaises(ValueError):
            validation_report(data + data[:1])

    def test_foreign_point_changes_are_explicit(self):
        data = rows("vessel")
        result = vessel_report(data)["totals"]
        self.assertEqual(result[17025]["owned"]["affected"], 4)
        self.assertEqual(result[17041]["owned"]["affected"], 4)
        self.assertEqual(result[17026]["owned"]["affected"], 0)
        # A decision with two ship-owned endpoints cannot justify a correction.
        row = next(r for r in data if list(ownership(r)))
        turn = next(t for t in row["vessel"] if any(not v.endswith(":") for v in t.values()))
        actor = next(a for a in turn if not turn[a].endswith(":"))
        counter, raw = turn[actor].split(":")
        group = raw.split(";")
        fields = group[0].split(",")
        fields[-3:-1] = [fields[-1]]*2
        group[0] = ",".join(fields)
        turn[actor] = counter + ":" + ";".join(group)
        with self.assertRaises(ValueError):
            list(ownership(row))


class GraphTest(TestCase):
    def test_centered_and_archived_maps(self):
        data = rows("network") + rows("calibration")
        native = snapshot_maps(data)
        self.assertEqual(len(native), 24)
        differs = {n for n, graph in native.items() if rooms(n, centered=True) != graph}
        self.assertEqual(differs, {"Kastrull", "deep_close_combat_3"})
        name = "deep_meet_on_the_battleground"
        self.assertNotEqual(rooms(name), rooms(name, centered=True))

    def test_negative_control_for_geometry_and_reassigned_ids(self):
        r = next(r for r in rows("calibration") if r["name"] == "Berilia")
        result = compare(r["name"], r["first"])
        self.assertEqual(result["remappedPoints"], 100)
        self.assertFalse(result["center"]["roomErrors"])
        r["first"]["paths"][0][4] += 1
        with self.assertRaises(ValueError):
            compare(r["name"], r["first"])

    def test_rejudge_models_from_raw_counts(self):
        with ZipFile(ARCHIVES / "station-survey-native.zip") as archive:
            for file in ("centered.json", "native.json"):
                data = json.loads(archive.read(file))
                check_screen(data)
                data["prior"]["test"]["passed"] = not data["prior"]["test"]["passed"]
                with self.assertRaises(ValueError):
                    check_screen(data)
