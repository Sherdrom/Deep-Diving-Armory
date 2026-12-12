from types import SimpleNamespace
from unittest import TestCase

from patrol import changed_destination as changed, replan_window
from station import split_arrival as split


def sample(i,room=1,**updates):
    state = dict(hull=room,dead=False,down=False,removed=False,captured=False)
    nav = dict(action="Patrol",patrol=2,seeks=i+1,issued=2,path="open",node=3,end_room=2)
    return i*30,{"a":state},{"a":SimpleNamespace(**(nav|updates))},{"a":SimpleNamespace(seeks=i)}


class SplitTests(TestCase):
    def test_measure_entry_after_changed_action_and_check_cutoff(self):
        for t in (10,11,20):
            frames = [sample(i,room=2 if i==t else 1) for i in range(t+1)]
            frames[1] = sample(1,action="Listen")
            frames[2] = sample(2,patrol=3)
            r = split.follow(frames,"a",2,0)
            self.assertEqual((r["reason"],r["action"],r["changed"]),("other","Listen",60))
            self.assertEqual((r["first"],r["ten"]),(t*30,t==20))

    def test_stale_path_and_incomplete_clocks(self):
        frames = [sample(0),sample(1,seeks=1)]
        self.assertEqual(split.follow(frames,"a",2,0)["reason"],"silent")
        with self.assertRaisesRegex(ValueError,"follow-up"):
            split.follow([sample(0),sample(2)],"a",2,0)
        frames[1][2].clear()
        with self.assertRaisesRegex(ValueError,"active patrol"):
            split.follow(frames,"a",2,0)
        with self.assertRaisesRegex(ValueError,"observed frames"):
            split.frame_check([[1,1]],frames,0,[2,3])
        self.assertIsNone(split.frame_check(None,frames,0,[2,3]))

    def test_visits_before_or_between_polls(self):
        frames = [sample(i) for i in range(12)]
        rooms = [[1,1,0,0,0] for _ in range(331)]
        rooms[7][1],rooms[31][0],rooms[330][1] = 2,2,3
        self.assertEqual(split.frame_check(rooms,frames,30,[2,3]),dict(first=[31,330],new=False))

    def test_visitors_do_not_count_as_backup(self):
        rooms = [[1,1,2,0,2] for _ in range(602)]
        rooms[300][1] = rooms[601][3] = 2
        self.assertEqual(split.team_visits(rooms,1,0,0,2),dict(peer=300,ordinary=None,prior=False))

    def test_archived_route_and_opening_counts(self):
        groups = dict(split.batches())
        old,check = [split.summarize(groups[k]) for k in ("old","check")]
        self.assertEqual((old["entries"],old["short"],old["failedRounds"]),([5,12,19],8,11))
        self.assertEqual((old["routes"],old["never"],old["mixed"]),(59,18,0))
        self.assertEqual((old["misses"],old["lateTen"],old["ten"]),(22,2,21))
        self.assertEqual((check["failed"],check["misses"],check["failedRounds"]),(11,16,7))
        self.assertEqual((check["exact"],check["prior"],check["missedEntries"],check["nativeBoth"]),(13,0,3,3))
        self.assertEqual(check["nativeMisses"],dict(changed=3,silent=1,noPath=2,other=7))
        self.assertEqual((old["team"]["covered"],check["nativeTeam"]["covered"]),(0,0))
        self.assertEqual((old["team"]["byTen"],old["team"]["ten"]),(1,21))
        self.assertEqual({(d["seed"],r["native"]) for d,r in split.failed(groups["check"]) if r["native"]},
                         {(22407,257),(22410,552),(22413,279)})
        repeats,report = split.repeat_check(groups)
        comparisons = list(split.comparisons(groups))
        self.assertEqual([(g["pairs"],g["openings"]) for g in comparisons],[(5,4),(4,3),(6,4)])
        changes = [r for g in comparisons for r in g["changed"]]
        self.assertEqual(len(changes),4)
        self.assertTrue(all(a==b for *_,a,b in changes))
        self.assertEqual((len(report["available"]),report["eligible"],len(report["matched"])),(12,4,4))
        r, = [m for m in report["matched"] if m["key"]==(21605,1,126,120)]
        self.assertEqual((r["rounds"],r["enteredRounds"],r["reasons"]),(4,0,dict(changed=6,other=1)))
        review = split.summarize(repeats)
        self.assertEqual((review["handover"],review["calls"],review["prior"]),(8,{"urgent":44},4))

    def test_model_is_frozen_before_validation_and_stops_there(self):
        result = replan_window.verified()
        self.assertEqual(result["winner"],2)
        selected = result["validation"][-1]
        self.assertEqual([g["hits"][2:] for g in selected["groups"]],[[1907,1889],[1628,1618]])
        self.assertAlmostEqual(selected["margin"],-3.5519003)
        self.assertFalse(result["passed"])
        with self.assertRaisesRegex(ValueError,"Different routes"):
            replan_window.screen(lambda *_:b"")

    def test_last_actual_fork_keeps_early_ends(self):
        check = split.last_forks(split.wait.contact_frames.archive()[0]["new"])
        self.assertEqual(check["draw"],dict(rounds=9,observed=9,someFive=9,lastFive=7))
        self.assertEqual(check["wipe"],dict(rounds=7,observed=5,someFive=5,lastFive=0))

    def test_hidden_entry_does_not_change_recipient_information(self):
        frames = [[SimpleNamespace(room=i,patrol=False,goal=0) for _ in range(401)] for i in (1,2)]
        receipts = [(0,10,1,3,None),(0,100,1,4,None)]
        def inspect():
            event, = changed.changes(frames,receipts,{(2,3)})
            return event
        self.assertEqual((inspect()["reason"],inspect()["passed"]),("adjacent",False))
        frames[0][35] = SimpleNamespace(room=3)
        frames[0][399] = SimpleNamespace(room=3)
        event = inspect()
        self.assertEqual((event["reason"],event["passed"],event["later"]),("adjacent",True,[300,None]))
        receipts[1] = (0,101,1,4,None)
        self.assertEqual(inspect()["reason"],"gap")

    def test_censored_but_observed_visit_cannot_be_an_omission(self):
        rows,eligible = changed.verified()
        self.assertFalse(eligible)
        self.assertEqual([(x["adjacent"],x["visited"],x["uncertain"],x["pending"]) for x in rows],
                         [(10,5,4,1),(3,3,0,0),(2,2,0,0)])
        self.assertEqual([x["short"] for x in rows],[9,3,2])
