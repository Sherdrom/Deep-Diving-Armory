from dataclasses import replace
from unittest import TestCase

from station import joint_patrol, path_wait as wait


def failed(i):
    return wait.Reading(30*i,1,2,True,"unreachable",0,0)


class PathWaitTests(TestCase):
    def test_empty_idle_and_stale_requests_break_a_run(self):
        a = [failed(i) for i in range(10)]
        for changes in (dict(fresh=False),dict(path="none"),dict(node=34)):
            rows = [replace(r,**changes) if i%3==2 else r for i,r in enumerate(a)]
            self.assertEqual([h["count"] for h in wait.triggers(rows,False)],[1,2])

    def test_later_recovery_only_affects_the_label(self):
        series = [failed(i) for i in range(10)]
        first = list(wait.triggers(series,False))[2]
        for goal,result in ((2,"early"),(3,"node")):
            rows = series[:3]+[replace(failed(3),path="open",node=12,end=goal)]
            hit = list(wait.triggers(rows,False))[2]
            self.assertEqual((first["at"],hit["at"],first["label"],hit["label"]),(60,60,"wait",result))
        self.assertEqual(list(wait.triggers(series[:3],False))[2]["label"],"short")

    def test_boundary_and_missing_samples(self):
        arrival = lambda i: replace(failed(i),room=2,goal=0,fresh=False)
        for n,arrived in ((9,True),(10,False),(15,False)):
            windows = list(wait.windows([failed(i) for i in range(n)]+[arrival(n)]))
            self.assertEqual(len(windows),1)
            self.assertEqual((len(windows[0][0]),windows[0][2]),(min(n,10),arrived))
        with self.assertRaisesRegex(ValueError,"clock"):
            list(wait.windows([failed(0),failed(2)]))

    def test_changed_action_and_repeated_choice_cannot_join_attempts(self):
        rows = [replace(failed(0),options=(2,3)),failed(1),
                replace(failed(2),goal=0,fresh=False),failed(3),
                replace(failed(4),options=(2,4)),failed(5)]
        self.assertEqual([(len(a),b,c) for a,b,c in wait.windows(rows)],
                         [(2,(2,3),False),(1,(),False),(2,(2,4),False)])

    def test_same_seed_cannot_qualify_twice(self):
        r = dict(kind="multi",seed=1,layout="A",source=1,goal=2,options=(2,3),
                 hits=list(wait.triggers([failed(i) for i in range(10)],False)))
        self.assertIsNone(wait.select([r,r]))
        self.assertEqual(wait.select([r,dict(r,seed=2)]),2)
        self.assertIsNone(wait.select([r,dict(r,seed=2,options=(2,))]))

    def test_wait_screen_does_not_qualify(self):
        old = wait.audit((row,None) for row in wait.second_contact.paired_rows())
        self.assertIsNone(wait.select(old[1]))
        result = wait.summarize(old)
        self.assertEqual(result["rounds"],80)
        self.assertEqual([s["early"] for s in result["counts"]["multi"]],[15,10,5,2,1,0])
        self.assertEqual(result["counts"]["choice"][2]["seeds"],[21009])
        self.assertEqual(result["fromChoice"][2]["seeds"],[21009,21609])
        check = wait.summarize(wait.audit((r,None) for r in wait.contact_frames.archive()[0]["new"]))
        self.assertEqual(check["rounds"],16)
        self.assertEqual(check["counts"]["multi"][1]["arrived"],1)
        self.assertFalse(any(s["wait"] for s in check["counts"]["choice"]))
        self.assertEqual(check["fromChoice"][2]["seeds"],[22401])

    def test_repeats_check_polling_gaps_without_adding_independent_starts(self):
        replay = wait.summarize(wait.audit(wait.repeated()))
        self.assertEqual(replay["rounds"],64)
        self.assertEqual(replay["fromChoice"][2]["seeds"],[22401])
        self.assertEqual(replay["fromChoice"][2]["wait"],12)
        self.assertEqual(replay["frames"][1],dict(n=17,verified=17,changed=9,recovered=0))

    def test_same_goal_is_not_simultaneous_entry(self):
        batches = dict(joint_patrol.groups())
        old = joint_patrol.summarize(batches["original"])
        self.assertEqual((old["active"],old["forks"],old["same"]),(421,80,3))
        self.assertEqual(old["sameRounds"],{"wipe":3})
        check = joint_patrol.summarize(batches["check"])
        self.assertEqual((check["active"],check["forks"],check["same"]),(254,37,5))
        self.assertEqual((check["together"],check["apart"],check["bothNew"]),(0,2,2))
        self.assertEqual((check["newCompleteByEntries"],check["newShort"]),([5,6,2],3))
        self.assertEqual(check["byTen"],{"draw":1})
        r = next(r for r in batches["check"] if r["seed"]==22401)
        d, = [a for a in r["decisions"] if a["same"]]
        self.assertEqual((d["tick"],d["first"],d["complete"]),(870,[1020,1110],True))

    def test_early_end_is_not_padded_to_five_seconds(self):
        stream = [failed(i) for i in range(10)]
        stream[-1] = replace(stream[-1],room=2)
        observed = joint_patrol.follow([stream,stream],0)
        self.assertEqual(observed,dict(first=[270,270],shared=True,complete=False))
