from dataclasses import fields
from types import MappingProxyType
from unittest import TestCase

from harness.patrol_duel import (Board, MAPS, Policy, RUNNERS, SEEKERS, TURNS, View, matches,
                                 observe, openings, play, referee, score)


def line():
    rooms = range(1, 9)
    links = {i: tuple(j for j in rooms if abs(i - j) == 1) for i in rooms}
    d = {i: MappingProxyType({j: abs(i - j) for j in rooms}) for i in rooms}
    return Board(MappingProxyType(links), MappingProxyType(d))


def script(*targets):
    return Policy('script', lambda b, v, u: targets[len(v.trail) - 1])


class Duel(TestCase):
    def test_simultaneous_meeting_swap_exit_and_leaving_exit(self):
        b = line()
        for start, s, r, expected in [
            ((2, 4, 3), script(3), script(3), 'meet'),
            ((2, 3, 6), script(3), script(2), 'swap'),
            ((2, 4, 5), script(1), script(5), 'escape'),
            ((4, 7, 5), script(5, 4), script(6, 5), 'escape'),
            ((4, 7, 5), script(5, 6), script(6, 5), 'swap')]:
            result, trace = play(b, start, s, r, 1)
            self.assertEqual(result, expected)
            self.assertEqual(referee(b, start, trace), expected)
            for bad in (trace[:-1], trace + [(1, 1)]):
                with self.assertRaises(ValueError):
                    referee(b, start, bad)

    def test_immutable_views_no_hidden_location_or_current_move(self):
        b = line()
        hidden = observe(b, (1, 2), 5, 7)
        self.assertEqual(hidden, observe(b, (1, 2), 8, 7))
        self.assertIsNone(hidden.visible)
        self.assertEqual(observe(b, (1, 2), 4, 7).visible, 4)
        self.assertEqual({f.name for f in fields(View)}, {'trail', 'legal', 'exit', 'visible'})
        with self.assertRaises(TypeError):
            b.distance[1][2] = 0
        views = []
        r = Policy('observer', lambda _, v, u: views.append(v) or 3)
        for target in (1, 3):
            play(b, (2, 4, 3), script(target), r, 13)
        self.assertEqual(views[0], views[1])
        self.assertEqual(views[0].visible, 2)

    def test_no_illegal_or_partial_scores(self):
        for start, move in [((1, 1, 3), 2), ((1, 2, 1), 2), ((1, 7, 9), 2),
                            ((1, 7, 4), 1), ((1, 7, 4), 3), ((2, 7, 4), True)]:
            with self.assertRaises(ValueError):
                play(line(), start, script(move), script(6), 7)
        with self.assertRaises(ValueError):
            referee(line(), (1, 7, 4), [(1, 7), (4, 4)])
        with self.assertRaises(ValueError):
            list(matches(MAPS[0], seekers=SEEKERS * 2))

    def test_private_streams_timeout_and_terminal_priority(self):
        b = line()
        def record():
            left, right = [], []
            s = Policy('left', lambda _, v, u: left.append(u) or 3 - v.trail[-1])
            r = Policy('right', lambda _, v, u: right.append(u) or 15 - v.trail[-1])
            result, trace = play(b, (1, 8, 5), s, r, 314)
            self.assertEqual(len(trace), TURNS + 1)
            self.assertEqual(result, 'timeout')
            self.assertEqual(referee(b, (1, 8, 5), trace), result)
            return left, right
        left, right = record()
        self.assertNotEqual(left, right)
        self.assertEqual((left, right), record())
        observed = []
        r = Policy('right', lambda _, v, u: observed.append(u) or 15 - v.trail[-1])
        play(b, (1, 8, 5), script(*([2, 3] * 6)), r, 314)
        self.assertEqual(observed, right)
        result, trace = play(b, (1, 8, 6), script(*([2, 1] * 6)), script(*([7, 8] * 5), 7, 6), 3)
        self.assertEqual((result, len(trace)), ('escape', TURNS + 1))

    def test_pairing_disjoint_starts_and_replay(self):
        b = Board.load(MAPS[0])
        keys = openings(b, 'example', 128)
        self.assertEqual(len({frozenset(k[:2]) for k in keys}), len(keys))
        rows = list(matches(MAPS[0], per_split=1, repeats=1))
        self.assertEqual(rows, list(matches(MAPS[0], per_split=1, repeats=1)))
        self.assertEqual(len(rows), 2 * len(SEEKERS) * len(RUNNERS))
        self.assertEqual(len({r['stream'] for r in rows}), 2)
        self.assertEqual(len({r['start'] for r in rows}), 2)
        for cell in score(rows):
            self.assertEqual(cell['n'], cell['catches'] + cell['escapes'] + cell['draws'])
