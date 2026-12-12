import json
from collections import Counter
from dataclasses import replace
from fractions import Fraction
from unittest import TestCase
from zipfile import ZipFile

from patrol import first_fork, reach
from station import second_contact as audit
from station.survey import decode


def actor(hull):
    return dict(hull=hull, down=False, dead=False, removed=False, captured=False)


class ContactTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(audit.replay())
        cls.hand = {r["seed"]: r for r in cls.rows if r["arm"] == "patrol"}

    def test_archive_matches_and_all_polls_included(self):
        self.assertEqual(self.rows, list(map(json.loads, audit.RESULT.read_text().splitlines())))
        self.assertEqual(sum(r["last"]//30+1 for r in self.rows), 3155)
        self.assertTrue(all(a != b for a, b in (r["origins"] for r in self.hand.values())))
        self.assertEqual(Counter((r["outcome"], r["both"] is None) for r in self.rows),
                         {("wipe", False): 56, ("draw", True): 13, ("draw", False): 11})
        self.assertFalse(any("report" in r["before"] for r in self.rows))

    def test_id_order_tied_and_unobserved_are_distinct(self):
        self.assertIsNone(self.hand[21000]["first"])
        self.assertEqual(self.hand[21000]["gap"], 0)
        self.assertEqual(self.hand[21605]["first"], 1)
        self.assertIsNone(self.hand[21605]["both"])
        self.assertEqual(self.hand[21605]["gap"], 1770)
        self.assertEqual(self.hand[21613]["before"], {"sharedReport": 180})
        self.assertEqual(self.hand[21613]["switch"]["resident"]["travel"]["result"], "shared")

    def test_follow_same_recipient_until_move_entry_or_end(self):
        responses = self.hand[21003]["received"]
        self.assertEqual(responses["hunter"]["end"], "moved")
        self.assertNotIn("requested", responses["hunter"])
        self.assertEqual(responses["ordinary"]["path"], 780)
        self.assertEqual(responses["resident"]["until"], 1770)
        self.assertEqual(responses["resident"]["end"], "entered")
        self.assertEqual(self.hand[21609]["received"]["ordinary"]["end"], "ended")
        self.assertEqual(self.hand[21613]["received"]["ordinary"]["requested"], 1560)

    def test_missing_poll_and_wrong_pair_fail_closed(self):
        with ZipFile(audit.STATION) as archive:
            rows = list(reach.read(archive, "validation"))
        rows[0]["survey"][4].pop(str(rows[0]["ids"][3]))
        with self.assertRaisesRegex(ValueError, "Missing resident"):
            audit.audit(rows[0], {})
        next(r for r in rows[1:] if r["seed"] == rows[0]["seed"])["exit"] += 1
        with self.assertRaisesRegex(ValueError, "starting conditions"):
            list(audit.openings(rows, 21000, ("patrol", "progress"), audit.VALIDATION_BUILD))

    def test_trigger_uses_new_report_and_new_order_only(self):
        initial = decode("1,0,0,Patrol,Report,0,7,1,1,7,0,,8,1,8,none,0,0,0,0")
        new = replace(initial, clue=9, reports=2, accepted=2, last_report=9, seeks=2)
        def attempt(reading, source=4):
            return audit.switch([(0, actor(source), initial), (30, actor(5), reading)])
        self.assertEqual(attempt(new)["room"], 9)
        self.assertIsNone(attempt(new, 9))
        for variant in (replace(new, seeks=1), replace(new, accepted=1), replace(new, age=120),
                        replace(new, last_report=7, clue=7), replace(new, issued=9, patrol=9)):
            self.assertIsNone(attempt(variant))

    def test_reentry_or_replacement_does_not_count_as_continuous_presence(self):
        def check(rooms, eta=60):
            frames = [(30*i, {"x": actor(h), "y": actor(k)}, {}, {}) for i, (h, k) in enumerate(rooms)]
            return audit.stay(frames, 0, eta, "x", "y", 4)
        self.assertEqual(check([(4, 3), (3, 4), (4, 3)]), "moved")
        self.assertEqual(check([(4, 3)]), "ended")
        self.assertEqual(check([(4, 3)]*3), "present")
        self.assertEqual(self.hand[21608]["switch"]["hunter"]["allowance"]["result"], "moved")

    def test_first_decision_and_fixed_screen(self):
        self.assertEqual(audit.advantage(self.hand[21001]["fork"]), Fraction(2, 3))
        self.assertEqual(self.hand[21615]["fork"]["status"], "multiple")
        self.assertEqual(self.hand[21605]["fork"]["status"], "unstable")
        a, b = [s for s in audit.summary(self.rows) if s["arm"] == "patrol"]
        self.assertEqual((a["meanHopsSaved"], b["meanHopsSaved"]), ("1/6", "11/36"))
        self.assertEqual(a["retained"]["travel"], [])
        self.assertEqual(b["retained"]["travel"], [21600, 21608])

    def test_arrival_after_interruption_is_separate_from_unbroken_arrival(self):
        starts = [g for r in self.hand.values() for g in r["legs"].values()]
        self.assertEqual(Counter(len(g["changes"]) for g in starts), {0: 10, 1: 7, 2: 47})
        self.assertEqual(sum(r["legs"][role]["source"] != room for r in self.hand.values()
                             for role, room in zip(audit.ROLES, r["origins"])), 5)
        matches = [g for g in starts if g["changes"] and g["changes"][0][1] == g["goal"]]
        self.assertEqual((len(matches), sum("interrupted" not in g for g in matches)), (40, 20))
        pauses = [g["interrupted"] for g in starts if "interrupted" in g]
        self.assertEqual(len(pauses), 39)
        self.assertEqual(sum(p["action"]=="Listen" and p["cue"]=="Report" for p in pauses), 20)
        self.assertEqual([s for s,r in self.hand.items() if "sameGoal" in r["overlap"]],
                         [21000, 21607, 21608, 21612])


class ForkTests(TestCase):
    def setUp(self):
        self.forks, self.origins = (list(map(json.loads, f.read_text().splitlines()))
                                    for f in (first_fork.FORK, first_fork.ORIGIN))

    def test_old_references_reproduce_and_origin_control_is_inactive(self):
        groups = list(first_fork.summaries(self.forks, self.origins))
        self.assertEqual(sum(r["branches"] for r in self.forks), 217842)
        slow, = [r for r in groups if r["size"]=="six" and r["profile"]=="slow" and r.get("apart")]
        self.assertEqual(slow["hits"], [2300, 2254, 2521, 2520, 2521, 2436])
        self.assertEqual((slow["initial"], slow["changed"], slow["radioOnly"]), (372, 0, [68, 65]))

    def test_reject_mismatched_control(self):
        next(r for r in self.forks if r["duo"])["hits"][0] += 1
        with self.assertRaisesRegex(ValueError, "reference differs"):
            first_fork.validate(self.forks, self.origins)

    def test_reject_discordant_same_room_recheck_even_if_totals_match(self):
        row = next(r for r in self.origins if r["apart"] and r["joint"][0] and r["joint"][63])
        row["joint"][0] -= 1
        row["joint"][63] -= 1
        row["joint"][4] += 1
        row["joint"][59] += 1
        with self.assertRaisesRegex(ValueError, "recheck affected"):
            first_fork.validate(self.forks, self.origins)
