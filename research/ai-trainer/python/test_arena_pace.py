"""Aggregate timing checks, with no per-match targets or policy updates."""
import unittest
from unittest.mock import patch
from pathlib import Path

from arena_pace import compare, outcome, start, summary
from maps import build
from selfplay_train import eval_5v5, library


def game(sight, a, b, seconds=120.):
    return dict(sight=sight, alive0=a, alive1=b, timeout=min(a, b) > 0, seconds=seconds, down=None)


class PaceTests(unittest.TestCase):
    def test_explicit_window_does_not_pick_an_overlapping_zone(self):
        rooms = {i: dict(center=[i, 0]) for i in range(1, 9)}
        graph = {i: {j for j in rooms if abs(i - j) == 1} for i in rooms}
        with patch("maps.extract", return_value=(rooms, graph, {}, "Path", {})):
            window = [2, 3, 4, 5, 6, 7]
            row, = build(Path("arena.sub"), {}, window=window)
            self.assertEqual(row["ids"], window)
            self.assertEqual(row["links"][0], [1])
            with self.assertRaises(ValueError):
                list(build(Path("arena.sub"), {}, window=window + [99]))

    def test_mutually_exclusive_causes_and_inclusive_duration(self):
        n = summary([game(None, 5, 5), game(1, 3, 3), game(.25, 1, 5),
                     game(20, 3, 2), game(10, 0, 3, 20.)])
        self.assertEqual((n["noContact"], n["stalemate"], n["remnants"]), (1, 1, 2))
        self.assertEqual((n["games"], n["timeouts"], n["meanSeconds"]), (5, 4, 100.))
        self.assertEqual(n["sight"]["games"], 4)

    def test_both_acceptance_limits_and_missing_cases(self):
        native = [game(1, 0, 4, 80)] * 10
        sim = [game(1, 0, 4, 70)] * 7 + [game(1, 1, 3)] * 3
        self.assertTrue(compare(native, sim)["passed"])
        self.assertFalse(compare(native, [game(1, 0, 4, 91)] * 10)["passed"])
        self.assertFalse(compare(native, [game(1, 1, 3)] + sim[1:])["passed"])
        with self.assertRaises(ValueError):
            compare(native, sim[:-1])

    def test_input_contains_only_pre_release_fields(self):
        job = dict(arm="mirror", map="test", home=1, target=2, seed=1, tier=7, team0Neural=True,
                   team1Neural=True, maxFrames=7200, recordTraj=False, openingStats=True,
                   team0Faction="co", team1Faction="sep", team0Cmd="t0_cmd.json")
        for side in (0, 1):
            for name, key in (("G1", "g1"), ("G2", "g2"), ("Combat", "cmb"), ("Tactics", "tac")):
                job[f"team{side}{name}"] = f"t{side}_{key}.json"
        r = dict(job=job, neural0={"inferences": "1"}, neural1={"inferences": "1"},
                 opening=dict(units=[{}] * 10), winner="timeout", frames=7200, firstSight=135,
                 firstDown=None, alive0=5, alive1=5)
        self.assertEqual(start(r), start(dict(r, winner="team1", frames=4500, firstSight=None)))
        self.assertEqual(outcome(r)["sight"], 2.25)
        with self.assertRaises(ValueError):
            outcome(dict(r, frames=7199))
        with self.assertRaises(ValueError):
            start(dict(r, job=dict(job, team1Combat=None)))

    def test_observer_does_not_change_play(self):
        layout = library("validation")[0]
        args = ([layout], None, None, None, 3, 137)
        rows = []
        plain = eval_5v5(*args, seconds=2)
        self.assertEqual(plain, eval_5v5(*args, seconds=2, pace=rows))
        self.assertEqual(len(rows), 3)
        self.assertEqual(summary(rows)["timeoutRate"], plain["timeoutRate"])
        self.assertEqual(summary(rows)["meanSeconds"], plain["meanSeconds"])
