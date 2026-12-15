"""The controlled, hand-authored location is a test input, never a native observation."""
from pathlib import Path
import sys
import unittest
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import native_report as report
import offline


archive = None


class Trace(unittest.TestCase):
    def setUp(self):
        if archive is None:
            self.skipTest("pass the pinned BCL ZIP on the CLI")
        self.z = zipfile.ZipFile(archive)
        self.addCleanup(self.z.close)

    def chain(self,actor=31,frame=20,x=860):
        source,_ = offline.inputs(self.z,"fit","active")
        return report.movement(source["graph"],source["point"],list(report.number(source["events"])),
                               list(report.number(source["runtime"])),{(actor,frame):(1,dict(x=x,y=0))})[0]

    def test_location(self):
        r, = self.chain()
        self.assertEqual((r["decision"],r["progress"],r["obsGap"]),("keep",0.16,540))
        self.assertGreater(r["memoryDelta"],0)

    def test_not_same_actor(self):
        self.assertEqual(self.chain(actor=52),[])

    def test_not_before(self):
        self.assertEqual(self.chain(frame=21),[])

    def test_different_gap(self):
        self.assertEqual(self.chain(x=830),[])

    def test_age(self):
        def messages(name):
            case,_=offline.inputs(self.z,name,"active")
            return report.receipts(case["graph"],case["modules"])
        m=messages("radio")[0]["updates"][0]
        self.assertEqual(m["verified"],["peer","claim"])
        self.assertEqual(messages("mute"),[])

    def test_release_limit(self):
        import inspect_window
        self.assertEqual(inspect_window.LIMITS["gate"],180)
        self.assertEqual(inspect_window.LIMITS["cap"],2)

    def test_joint_successor_counts(self):
        from collections import Counter
        for mode in ("active","shadow"):
            cases = {k.split("/")[2] for k in self.z.namelist()
                     if k.startswith("evidence/"+mode+"/") and k.endswith("/runtime.jsonl")}
            self.assertEqual(len(cases),40)
            counts = Counter()
            for case in sorted(cases):
                s,_ = offline.inputs(self.z,case,mode)
                result = report.describe(case,mode,s["graph"],s["modules"],s["point"],
                                         list(report.number(s["events"])),list(report.number(s["runtime"])),{},{})
                self.assertFalse(result["chains"])
                counts.update(result["counts"])
            self.assertEqual([counts[k] for k in ("space.changed","state.addedThenObserved",
                             "state.addedThenDisplaced","interaction.acceptedThenClimbed")],
                             [1,69,1,1] if mode=="active" else [0,0,0,0])


if __name__=="__main__":
    archive=Path(sys.argv.pop(1))
    offline.pinned(archive.read_bytes(),offline.ZIP)
    unittest.main()
