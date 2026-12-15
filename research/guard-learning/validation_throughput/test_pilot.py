"""Hand checks for the wall-clock denominator. No launcher, model or archive is loaded."""
from pathlib import Path
from hashlib import sha256
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import pilot


def stamps():
    times = {}
    for n,stage in enumerate(pilot.STAGES):
        for i,action in enumerate(("begin","end")):
            t = (1+10*n+2*i)*10**9
            times[f"{stage}.{action}.json"] = dict(stage=stage,action=action,utcNs=t,
                                                   systemMonoNs=t+50,monotonicNs=0,exit=0)
    return times


class RateTests(unittest.TestCase):
    def test_unattended_work_still_charges_pack_and_verify(self):
        x = pilot.clock(stamps().__getitem__)
        self.assertEqual((x["work_s"],x["elapsed_s"],x["gaps_s"]),(12,52,40))
        self.assertEqual((x["stage_s"]["pack"],x["stage_s"]["verify"]),(2,2))

    def test_no_credit_for_unsuccessful_command(self):
        records = stamps()
        records["verify.end.json"]["exit"] = 2
        with self.assertRaisesRegex(ValueError,"incomplete"):
            pilot.clock(records.__getitem__)

    def test_reject_reversed_or_substituted_stamp(self):
        for k,v in (("utcNs",1),("systemMonoNs",1),("stage","draft")):
            records = stamps()
            records["execute.end.json"][k] = v
            with self.assertRaises(ValueError):
                pilot.clock(records.__getitem__)

    def test_same_frames_fewer_signals(self):
        base = dict(games_h=120,frames_s=50,multi_h=2400)
        a = pilot.compare(200,base,10000,100,90)
        self.assertTrue(a["fast_enough"])
        self.assertEqual((a["games_ratio"],a["frames_ratio"],a["multi_ratio"]),(1.2,1.,.75))
        self.assertEqual(a["private_updates_h"],72)
        self.assertTrue(pilot.compare(a["limit_s"],base,4,1,0)["fast_enough"])
        self.assertFalse(pilot.compare(a["limit_s"]+.001,base,4,1,0)["fast_enough"])

    def test_no_double_charge_for_concurrency(self):
        self.assertEqual(pilot.frame_seconds([[(1,6),(10,13)],[(3,7),(10,13)]]),(9,6))
        self.assertEqual(pilot.frame_seconds([[(1,2),(4,5)],[(2,3),(6,9)]]),(6,0))
        with self.assertRaisesRegex(ValueError,"overlapping"):
            pilot.frame_seconds([[(1,5),(4,6)],[(3,5)]])

    def test_no_estimate_without_frames(self):
        with self.assertRaisesRegex(ValueError,"empty"):
            pilot.compare(1,{},0,0,0)

    def test_prefixes_count_all_prior_rounds_but_not_post_ack_tails(self):
        docs={}
        slots=[]
        for slot in "ab":
            path=f"output/{slot}/"
            events=runtime=b""
            decisions=[]
            for i in range(4):
                game=slot+str(i)
                decisions.append(dict(job=game))
                events+=b'{"kind":"binding"}\n{"kind":"round_end"}\n'
                runtime+=b'{"channel":"positions"}\n'
                gate=dict(episode=game,index=i,events=sha256(events).hexdigest(),
                          runtime=sha256(runtime).hexdigest())
                raw=json.dumps(gate).encode()
                offer=sha256(raw).hexdigest()
                docs[path+f"gate{i}.ready"]=raw
                docs[path+f"prefix{i}.json"]=json.dumps(dict(gate,beforeAck=True,offer=offer)).encode()
                docs[path+f"release{i}.json"]=json.dumps(dict(offer=offer,begin=i,sent=i+.5)).encode()
                events+=b'{"kind":"ack"}\n'
            docs[path+"capture/events.jsonl"]=events
            docs[path+"capture/runtime.jsonl"]=runtime
            slots.append(decisions)
        def measure():
            return pilot.prefix_cost(docs.__getitem__, lambda k:json.loads(docs[k]), slots)
        result=measure()
        self.assertEqual(result["pair_rows"],[6,14,22,30])
        self.assertEqual(result["repeated"],42)
        key="output/b/capture/events.jsonl"
        docs[key]=docs[key].replace(b"binding",b"edited",1)
        with self.assertRaisesRegex(ValueError,"prefix hash"):
            measure()


if __name__=="__main__":
    unittest.main()
