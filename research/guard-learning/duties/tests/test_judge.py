import unittest
from harness.native import Judge


def actor(room, *, down=False, dead=False, captured=False, removed=False):
    return dict(hull=room,down=down,dead=dead,captured=captured,removed=removed)


class RaidOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.judge = Judge([1,2],[3],{100})
        self.states = {1:actor(100),2:actor(200),3:actor(100),4:actor(100)}
        self.assertIsNone(self.judge.update(self.states,0))

    def test_rescue_then_wipe_excludes_uninvolved_crew(self):
        self.states[1] = actor(100,down=True)
        self.assertIsNone(self.judge.update(self.states,20))
        self.states[1] = actor(100)
        self.assertIsNone(self.judge.update(self.states,130))
        self.states[1] = actor(100,dead=True)
        self.assertIsNone(self.judge.update(self.states,150))
        self.assertIsNone(self.judge.update(self.states,269))
        self.assertEqual(self.judge.update(self.states,270),"wipe")
        self.assertEqual(self.judge.joined,{1})

    def test_reentry_cancels_retreat(self):
        self.states[1] = actor(200)
        self.assertIsNone(self.judge.update(self.states,30))
        self.states[2] = actor(100)
        self.assertIsNone(self.judge.update(self.states,200))
        self.states[2] = actor(200)
        self.assertIsNone(self.judge.update(self.states,240))
        self.assertIsNone(self.judge.update(self.states,479))
        self.assertEqual(self.judge.update(self.states,480),"withdraw")

    def test_only_designated_garrison_counts(self):
        self.states[4] = actor(100,dead=True)
        self.states[3] = actor(100,down=True)
        self.assertEqual(self.judge.update(self.states,900,last=True),"draw")
        for flag in ("removed","dead","captured"):
            self.states[3] = actor(100,**{flag:True})
            self.assertEqual(self.judge.update(self.states,901),"cleared")

    def test_both_required_defenders_must_be_cleared(self):
        judge = Judge([1, 2], [3, 4], {100})
        self.states[3] = actor(100, dead=True)
        self.states[4] = actor(100, down=True)
        self.assertIsNone(judge.update(self.states, 30))
        self.states[4] = actor(100, captured=True)
        self.assertEqual(judge.update(self.states, 60), "cleared")

    def test_two_entrants_in_zone_need_a_simultaneous_wipe(self):
        self.states[2] = actor(100)
        self.assertIsNone(self.judge.update(self.states,30))
        self.states[1] = actor(100,down=True)
        self.assertIsNone(self.judge.update(self.states,180))
        self.states[2] = actor(100,down=True)
        self.assertIsNone(self.judge.update(self.states,210))
        self.states[1] = actor(100)
        self.assertIsNone(self.judge.update(self.states,300))
        self.states[1] = actor(100,down=True)
        self.assertIsNone(self.judge.update(self.states,330))
        self.assertEqual(self.judge.update(self.states,450),"wipe")


if __name__ == "__main__": unittest.main()
