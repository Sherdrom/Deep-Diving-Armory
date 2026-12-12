from unittest import TestCase
from zipfile import ZipFile
import json

from patrol.station_draws import ARCHIVE, coverage, report


def fixture():
    def state():
        return {str(i): dict(hull=i, down=False, dead=False, captured=False, removed=False)
                for i in range(1, 6)}
    return dict(ids=list(range(1, 6)), entrants=[4, 5], exit=5, end="draw",
                trace=[[0, state()], [30, state()], [1800, state()]])


class StationDrawsTests(TestCase):
    def test_shared_room_requires_two_mobile_actors(self):
        row = fixture()
        frame = row["trace"][1][1]
        frame["1"]["hull"] = 4
        self.assertEqual(coverage(row), dict(remaining=1, unshared=0, unchanged=0))
        frame["1"]["down"] = True
        self.assertEqual(coverage(row), dict(remaining=1, unshared=1, unchanged=1))
        frame["4"]["hull"] = 6
        self.assertEqual(coverage(row), dict(remaining=1, unshared=1, unchanged=0))

    def test_incomplete_timeouts_fail(self):
        row = fixture()
        row["trace"].pop()
        with self.assertRaises(ValueError):
            coverage(row)

    def test_three_way_station_archive(self):
        with ZipFile(ARCHIVE) as archive:
            with archive.open("test.jsonl") as raw:
                rows = list(map(json.loads, raw))
        result = report(rows)
        self.assertEqual(result["allUnshared"], [17025, 17041])
        self.assertEqual(len(result["allDraw"]), 6)
        self.assertEqual(result["patrol"]["draws"], 9)
        with self.assertRaises(ValueError):
            report(rows + rows[:1])
