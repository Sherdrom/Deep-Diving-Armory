"""Handwritten boundary rows only. No native input, weight file, or model invocation."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from read import ordered, G1, G2
from ledger import authority, decision, deliver, enqueue, execution_index, join_messages, link_observations, module_event


class TestLedger(unittest.TestCase):
    def test_redirect_uses_predecision_ticket_and_mask(self):
        def turn(clue, goal, task=2, keep=10, allowed=True):
            return dict(priorTask=task, priorSeq=task, signalGoal=clue,
                        policy=dict(keep=keep, legal=[20,30], mask=[allowed,True], goal=goal))
        a = dict(game="a",seat="h0",actor=7,decisions=[
            turn(20,20,None,None), turn(20,20,1,None), turn(10,10),
            turn(20,10,allowed=False), turn(20,10), turn(20,20)])
        b = dict(a,seat="h1",actor=8,decisions=[turn(20,10)])
        result = authority([a,b])
        self.assertEqual(result["noTask"], dict(decisions=1, legalSignal=1, selected=1))
        self.assertEqual(result["notKeepable"], 1)
        self.assertEqual(result["anyRedirect"]["decisions"], 5)
        self.assertEqual(result["differentSignal"],
                         dict(decisions=3, tasks=2, selected=1, selectedTasks=1))

    def test_keep_first_and_mask(self):
        ob = dict(ids=[80,90,25], legal=[80,25], mask=[False,True], dest=1, canKeep=True)
        p = dict(legal=ob["legal"], mask=ob["mask"], scores=[8,1], keepScore=1,
                 choice="keep", goal=90, index=None, viaRank=False, source="graph")
        self.assertEqual(decision(ob,p)["options"], 2)
        with self.assertRaisesRegex(ValueError, "deterministic choice"):
            decision(ob,dict(p, choice="patrol", goal=25, index=1, viaRank=True))
        with self.assertRaisesRegex(ValueError, "actor domain"):
            decision(ob,dict(p,legal=[25,80]))

    def test_mirror_identity_and_truncation(self):
        def check(data, joint=None):
            raw = json.dumps(data).encode()
            return ordered("game", {"h0":20}, "active", 8,
                           [raw] if joint is None else joint, {G1:[raw], G2:[]})
        r = dict(schema=G1, game="game", seat="h0", actor=20, event=1, mode="active", frame=7)
        self.assertEqual(check(r)["h0"][0][:2], (1,1))
        for change in (dict(game="other"),dict(actor=22),dict(event=2)):
            with self.assertRaisesRegex(ValueError,"row owner"):
                check(dict(r,**change))
        with self.assertRaisesRegex(ValueError,"truncated"):
            check(r, [])
        with self.assertRaisesRegex(ValueError,"joint mirror"):
            check(r, [json.dumps(r).encode()]*2)

    def test_overwrite_and_same_frame_order(self):
        first = dict(joint=8, now=1.0, room=7, goal=None)
        second = dict(first, joint=9)
        inbox = {}
        enqueue(inbox,first)
        enqueue(inbox,second)
        self.assertEqual(first["visibility"]["peer"]["status"],"overwritten")
        turn = dict(obsJoint=7, frame=12, proposal=6, received=[])
        ob = dict(now=1.0, ids=[7], peer=[0], x=[[0,0,0,1]])
        with self.assertRaisesRegex(ValueError,"unconfirmed"):
            deliver(inbox,ob,turn)
        self.assertFalse(turn["received"])
        turn["obsJoint"] = 10
        deliver(inbox,ob,turn)
        self.assertEqual(turn["received"],[dict(field="peer",room=7,receiveJoint=9)])

    def test_cross_seat_binding_and_missing_send(self):
        request = dict(message=1, joint=4, frame=2, kind="request", outgoing=77, taskId=2, ownerProposal=21)
        receive = dict(message=1, joint=5, frame=2, kind="receive", goal=77, sender="h0",
                       senderTask=2, senderProposal=21, ownerProposal=23)
        sent = dict(message=1, joint=6, frame=2, kind="sent", accepted=1, goal=77)
        def pair(incoming, emitted=True):
            return {"h0":dict(events=[request.copy()]+([sent.copy()] if emitted else [])),
                    "h1":dict(events=[incoming])}
        join_messages(pair(receive.copy()))
        with self.assertRaisesRegex(ValueError,"sender"):
            join_messages(pair(dict(receive,senderProposal=23)))
        with self.assertRaisesRegex(ValueError,"missing send"):
            join_messages(pair(receive.copy(),False))

    def test_end_is_not_a_next_observation(self):
        turns = [dict(frame=17,now=4.0,obsJoint=2,returnJoint=6,proposal=3),
                 dict(frame=17,now=4.0,obsJoint=7,returnJoint=12,proposal=8)]
        link_observations(turns,17)
        self.assertEqual(turns[0]["next"]["seconds"],0)
        self.assertIsNone(turns[1]["next"]["seconds"])
        self.assertIsNone(turns[1]["next"]["proposal"])
        turns[1]["obsJoint"] = 5
        with self.assertRaisesRegex(ValueError,"next observation"):
            link_observations(turns,17)

    def test_runtime_rejects_unreturned_callback(self):
        r = dict(channel="callback", frame=1, data=dict(seat="h0",goal=19,seq=1))
        with self.assertRaisesRegex(ValueError,"truncated"):
            execution_index("h0",[(3,r)])
        with self.assertRaisesRegex(ValueError,"callback return"):
            execution_index("h0",[(3,r),(4,dict(r,channel="callback_return",frame=2))])

    def test_successor_belongs_to_trigger_not_current_interval(self):
        e = dict(frame=5,joint=15,ownerProposal=13,intervalProposal=13)
        query = dict(joint=9,event=7,frame=4,ownerProposal=3)
        r = dict(module="state",kind="successor",seq=2,data=dict(trigger=7,at=4,
                 sourceProposal=3,room=6,x0=0,y0=0,x=1,y=1))
        module_event(e,r,"active",{("state",2):query},{})
        self.assertEqual((e["ownerProposal"], e["intervalProposal"],query["successorJoint"]), (3,13,15))
        r["data"]["sourceProposal"] = 13
        with self.assertRaisesRegex(ValueError,"successor"):
            module_event(e,r,"active",{("state",2):query},{})

    def test_shadow_suggestion_never_grants_execution(self):
        row = dict(module="state",kind="query",seq=1,data=dict(score=1.,local=[0]*8,
                   goal=41,reason=None,requested=True,added=False,legacy=False,returned=False))
        e = {}
        module_event(e,row,"shadow",{}, {})
        self.assertTrue(e["suggestion"])
        self.assertFalse(e["added"])
        row["data"]["added"] = True
        with self.assertRaisesRegex(ValueError,"gait"):
            module_event(e,row,"shadow",{}, {})


if __name__ == "__main__":
    unittest.main()
