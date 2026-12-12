from copy import deepcopy
from dataclasses import replace
from unittest import TestCase

from patrol import hunt_choices as hunt, reported_visit
from station import first_choice as fork
from station.path_wait import Reading


def poll(i, room=1, goal=2):
    return Reading(30*i,room,goal,True,"open",1,goal,(2,3))


class FirstChoiceTests(TestCase):
    def test_never_bridge_a_gap_or_count_a_pause(self):
        rooms = [1,1,2,0,1,1,2,1,1,1,1,1]
        walk = fork.trajectory(rooms,30,2,30)
        self.assertEqual(walk["first"],60)
        self.assertEqual([(r["tick"],r["reverse"]) for r in walk["returns"]],
                         [(180,False),(210,True)])
        self.assertTrue(all(r["after"] for r in walk["returns"]))

    def test_fresh_command_and_directed_detour(self):
        g = {1:[2],2:[1,3],3:[1]}
        self.assertEqual(fork.reason(g,poll(0,goal=3),2,None),"required")
        g[1].append(3)
        self.assertEqual(fork.reason(g,poll(0,goal=3),2,None),"bypass")
        self.assertEqual(fork.reason(g,poll(0),2,(1,2,(2,3))),"directWithAlternative")
        self.assertEqual(fork.reason(g,poll(0),2,(3,2,(2,3))),"directUnconfirmed")
        self.assertEqual(fork.reason(g,replace(poll(0),fresh=False),2,None),"unknown")
        self.assertEqual(fork.reason(g,poll(0,goal=4),2,None),"unknown")

    def test_tied_actors_share_one_opening_and_censor_as_a_unit(self):
        graph = {1:[2,3],2:[1],3:[1]}
        streams = {k:[poll(i,goal=3 if i else 2) for i in range(11)] for k in "ab"}
        choices = {(0,k):(1,2,(2,3)) for k in "ab"}
        row = fork.opening(1,False,graph,streams,choices)
        self.assertEqual(len(row["walks"]),2)
        self.assertEqual(fork.summarize([row])["lost"]["events"]["changed"],1)
        short = {k:v[:-1] for k,v in streams.items()}
        self.assertEqual(fork.opening(1,True,graph,short,choices)["status"],"short")
        self.assertEqual(fork.opening(1,True,graph,short,{})["status"],"absent")

    def test_native_brief_crossing_precedes_apparent_change(self):
        stream = [poll(i,goal=3 if i else 2) for i in range(11)]
        rooms = [1]*301
        rooms[12:15] = [2]*3
        walk = fork.follow(stream,0,{}, {},rooms)
        self.assertEqual(walk["changed"],30)
        self.assertIsNone(walk["native"]["changed"])
        self.assertEqual(walk["native"]["returns"][0]["via"],3)
        rooms[30] = 2
        with self.assertRaisesRegex(ValueError,"disagree"):
            fork.follow(stream,0,{}, {},rooms)

    def test_two_original_batches(self):
        old,new = dict(fork.batches()).values()
        self.assertEqual([len(old),len(new)],[32,16])
        a,b,c = fork.summarize(old),fork.summarize(new),fork.summarize(new,True)
        self.assertEqual(a["won"]["windows"],dict(short=10,full=12))
        self.assertEqual(b["won"]["windows"],dict(absent=2,full=5))
        for group,counts in zip((a,b,c),[(3,4,7),(2,3,4),(4,1,5)]):
            lost = group["lost"]["events"]
            self.assertEqual((lost["repeat"],lost["changed"],lost["either"]),counts)
        self.assertEqual((a["possible"], b["possible"], c["possible"]),(["either"],[],["arrived"]))

    def test_training_screen(self):
        rows, best = reported_visit.verified()
        self.assertIsNone(best)
        self.assertEqual([round(r["margin"],2) for r in rows],[0,-4.31,-36.01,-84.74,-4.01])

    def test_repeats_exclude_short_runs_and_timer_experiments(self):
        groups = fork.repeat_check([r for _,batch in fork.batches() for r in batch],True)
        self.assertEqual(groups["skipped"],dict(tenSeconds=6,experimentalTimer=20))
        self.assertEqual((groups["all"]["n"],groups["full"]["n"]),(38,25))
        self.assertEqual(groups["route"]["changedSeeds"],[21600,21606])
        self.assertEqual((groups["route"]["n"],groups["route"]["flips"]),(19,3))
        self.assertEqual((groups["timed"]["n"],groups["timed"]["seeds"]),(2,1))
        self.assertEqual(sorted(r["difference"]["offset"] for r in groups["routes"] if r["flipped"]),
                         [60,90,210])
        self.assertEqual(groups["fields"],dict(room=3,goal=8,fresh=6))
        self.assertEqual(groups["actions"],{"Listen/Patrol":8})
        checks = [r["difference"]["after"]["updates"] for r in groups["routes"]
                  if r["seed"]==22401 and r["difference"]]
        self.assertEqual(sorted(c["urgent"] for c in checks),[23,28,30,30])


class HuntTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pairs = list(hunt.pairs())

    def test_real_records_and_both_clocks(self):
        rows = [hunt.inspect(r,old) for r,old in self.pairs]
        result = hunt.summarize(rows)
        self.assertEqual((result["polls"],result["decisions"],result["sameTick"]),(328,72,72))
        self.assertEqual((result["matched"],result["retry"],result["known"]),(64,7,32))
        self.assertEqual((result["arrived"],result["sampled"]),(52,49))
        self.assertEqual(rows[0]["decisions"][0]["arrival"],dict(tick=136,left=145,sampled=False))
        self.assertIsNone(rows[0]["walks"][0]["first"])
        self.assertEqual((result["mapDiff"],result["changed"]),(1,3))
        self.assertEqual([len(r["walks"]) for r in rows],[1,0,2,1])

    def test_both_outcomes_and_movement_must_match(self):
        original,old = self.pairs[2]
        for field in ("early","late","move","short"):
            r = deepcopy(original)
            if field=="early":
                r["win"] = not r["win"]
            elif field=="late":
                r["at90"]["ticks"] -= 30
            elif field=="move":
                r["movement"][1][1] += 1
            else:
                r["observations"].pop()
            with self.assertRaises(ValueError):
                hunt.inspect(r,old)

    def test_reject_missing_event_wrong_memory_choice_clock_or_move(self):
        original,old = self.pairs[0]
        for a,b in (("1,4:","1,3:"),("42-0-","42-2-"),(",0,42,",",0,71,"),
                    ("d,1,1","d,55,1"),("s,1,1,97,42","s,1,1,97,71")):
            r = deepcopy(original)
            pair = r["observations"][1][1][str(r["hunters"][0])]
            self.assertIn(a,pair[1])
            pair[1] = pair[1].replace(a,b)
            with self.assertRaises(ValueError):
                hunt.inspect(r,old)
