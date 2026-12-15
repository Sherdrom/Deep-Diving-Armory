"""Adversarial tests over the engineering BCL corpus. No game or policy calls."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bcl import load
from authority_reader import review_authority


def case(name="native", mode="active"):
    path = ROOT/mode/("ladder_"+name)
    return load(path if path.exists() else ROOT/"extra"/mode/path.name)


class Review(unittest.TestCase):
    def test_first_reason_and_scope(self):
        r = review_authority(**case())
        self.assertEqual((r["callbacks"], r["tasks"], r["byTask"]["native"]), (4,1,1))
        self.assertEqual(r["first"], {"no_continuation":2,"native_attempt":2})
        self.assertEqual(r["counts"]["seek.failed_no_module_retry"], 4)
        self.assertEqual(r["byTask"]["failed_no_module_retry"], 1)
        r = review_authority(**case("scope"))
        for k in ("attempt.nested.not_run", "attempt.native.true", "seek.earlier_outside"):
            self.assertGreater(r["counts"][k],0)
        self.assertNotIn("seek.positive_chain", r["counts"])

    def test_reply_is_not_motion(self):
        for name in ("idle","failed","climbed"):
            r = review_authority(**case(name))["byTask"]
            self.assertIn("g2_return."+("false" if name=="failed" else "true"), r)
            self.assertEqual("g2_climbing" in r, name=="climbed")
        r = review_authority(**case("missing"))
        self.assertEqual(r["first"]["missing_status"],2)
        self.assertNotIn("occupied",r["byTask"])
        self.assertNotIn("applied",review_authority(**case("climbed","shadow"))["byTask"])

    def test_alternate_object(self):
        x = case()
        a = x["authority"]
        for r in a[1:3]:
            r["data"].update(item=751, current=False, next=False)
        a[4]["data"]["raw"]["attempted"]=False
        a[4]["data"]["flags"]["spent"]=False
        r = review_authority(**x)
        self.assertEqual(r["counts"]["native.different"],1)
        self.assertEqual(r["counts"]["seek.failed_no_module_retry"],3)
        self.assertEqual(r["examples"]["native_different"]["item"],751)

    def test_counterfactual_chain_requires_all_links(self):
        x = case()
        a = x["authority"]
        a[2]["data"].update(ran=False, result=None)
        self.assertEqual(review_authority(**x)["counts"]["attempt.native.not_run"],1)
        a[2]["data"].update(ran=True, result=True)
        self.assertNotIn("positive_chain",review_authority(**x)["byTask"])
        a[5]["data"]["body"].update(secondary=750, climbing=True)
        p = review_authority(**x)["examples"]["positive_chain"]
        self.assertEqual([p[k] for k in ("attempt","returned","motion","observation","decision")],
                         [2,3,1,11,12])
        a[5]["data"]["body"]["secondary"]=751
        self.assertNotIn("positive_chain",review_authority(**x)["byTask"])

    def test_truncation_is_not_follow_through(self):
        for name, why in (("dead","dead"),("stop","round_end"),("cut","task_end")):
            r = review_authority(**case(name))["byTask"]
            self.assertIn("cut."+why,r)
            self.assertNotIn("physical_next",r)
            self.assertNotIn("decision_with_feedback",r)

    def test_no_task_and_removed(self):
        if not (ROOT/"extra").is_dir():
            self.skipTest("requires the extended 92-case corpus")
        r = review_authority(**case("notask"))
        self.assertEqual((r["tasks"],r["callbacks"],r["attempts"]),(0,0,1))
        self.assertEqual(r["byTask"],{})
        x = case("gone")
        self.assertIn("cut.removed",review_authority(**x)["byTask"])
        x["events"][0]["kind"] = "life_end"
        with self.assertRaisesRegex(ValueError,"authority unwitnessed retirement"):
            review_authority(**x)

    def test_reject_at_evidence_boundary(self):
        # Zero-based paths into the fixture, expected failure at the indicated boundary.
        mutations = [
            ("native","authority.0.actor",True,"actor"),
            ("native","authority.1.ordinal",1,"ordinal"),
            ("native","authority.1.game","foreign","identity"),
            ("native","authority.1.taskId",2,"prefix taskId"),
            ("native","authority.1.seq",3,"prefix seq"),
            ("native","authority.1.proposal",99,"prefix proposal"),
            ("native","authority.0.data.joint",999,"chronology"),
            ("native","authority.4.graphEvent",7,"prefix graphEvent"),
            ("native","authority.4.moduleOrdinal",7,"prefix moduleOrdinal"),
            ("native","authority.1.data.source","outside","call source"),
            ("native","authority.1.data.current",False,"attempt object"),
            ("native","authority.1.data.result",False,"premature response"),
            ("native","authority.2.data.ran",False,"return status"),
            ("native","authority.2.data.seen",False,"observer frame"),
            ("native","authority.2.data.type","other","return type"),
            ("native","authority.0.seek",2,"seek number"),
            ("native","authority.4.data.raw.continuation",[1,1,1,0],"continuation"),
            ("native","authority.4.data.flags.native_attempt",False,"flag native_attempt"),
            ("native","authority.4.data.flags.status",True,"late check status"),
            ("native","authority.4.data.raw.geometry",False,"geometry"),
            ("native","authority.4.data.raw.currentMatch",True,"ladder getter order"),
            ("native","authority.4.data.reason","native_attempt","gate original"),
            ("native","authority.5.data.body.x",-99,"independent motion"),
            ("native","authority.5.data.from",2,"from"),
            ("native","authority.5.frame",1,"joint clock"),
            ("native","events.0.data.positions.0.id",52,"independent motion"),
            ("native","events.0.data.positions.0.y",False,"motion fields"),
            ("native","events.0.tick",True,"invalid motion tick"),
            ("native","records.0.ticket.binding","other","ticket"),
            ("native","runtime.9.data.seq",999,"callback pairing"),
            ("scope","authority.4.data.parent",None,"call parent"),
            ("scope","authority.5.data.result",False,"return status"),
            ("scope","authority.5.data.call",2,"return call"),
            ("dead","events.0.data.key.id",52,"unwitnessed retirement"),
            ("cut","authority.3.data.reason","dead","unwitnessed retirement"),
            ("missing","authority.10.data.flags.occupied",None,"unproven first check occupied"),
            ("climbed","authority.12.data.result",False,"G2 result"),
        ]
        for name, path, value, expected in mutations:
            with self.subTest(name=name,path=path):
                x = case(name)
                obj = x
                *steps, k = path.split(".")
                for field in steps:
                    obj = obj[int(field) if field.isdecimal() else field]
                self.assertIn(k,obj)
                obj[k]=value
                with self.assertRaisesRegex(ValueError,"^authority "+expected):
                    review_authority(**x)

    def test_unseen_attempt_and_retirement(self):
        x = case("scope")
        # The late outside invocation writes nothing. Other calls in the same
        # frame already account for the G2 last-seen flag.
        x["authority"][10]["data"]["seen"] = False
        result = review_authority(**x)
        self.assertEqual(result["counts"]["attempt.unseen"],1)
        self.assertEqual(result["counts"]["attempt.outside.true"]+
                         result["counts"].get("attempt.outside.false",0),5)
        self.assertEqual(result["byTask"]["native_ran"],1)
        x = case("dead")
        x["events"].append(x["events"][0].copy())
        with self.assertRaisesRegex(ValueError, "^authority duplicate retirement"):
            review_authority(**x)

    def test_missing_evidence(self):
        for channel, i, error in (("authority",-1,"incomplete capture"),
                                  ("authority",2,"open interaction"),("events",0,"next tick")):
            x = case()
            x[channel].pop(i)
            for j, row in enumerate(x["authority"],1):
                row["ordinal"] = j
            with self.assertRaisesRegex(ValueError, "^authority "+error):
                review_authority(**x)


if __name__=="__main__":
    ROOT = Path(sys.argv.pop(1))
    unittest.main()
