"""Pure rejection and replay controls. Never construct an accepted registration or approval."""
from copy import deepcopy
import io
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from audit_offline import BCL, HOST, LEARN, unpack
from calculus import calculate, compare
from export_batch import parse, frozen, review_game
from g3_reader import distribution, Replay
from native_review import journal, extract
from readiness import check_kit, fresh, inside, read, strict, workspace


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        p=Path(cls.temp.name).resolve()
        unpack(A,HOST,p/"host","evidence/")
        unpack(B,LEARN,p/"learner","")
        cls.files=frozen(p/"host/bcl",BCL)
        cls.batch=strict(read(p/"learner/evidence/batch.json"))
        cls.measured=strict(read(p/"learner/evidence/preflight-detail.json"))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_wrong_slot_and_mode(self):
        args=parse(self.files,"samples/a0")
        for change in ({"tag":"b1"},{"mode":"shadow"},{"actors":[52,31]},{"game":"bcl-other-a-0-L"}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                review_game(**dict(args,**change))

    def test_mutations_even_in_joint_copy(self):
        changes=[("proposal","g3",{"draw":True}),("proposal","g3",{"reason":"forced"}),
                 ("proposal","g3",{"u":.75}),("proposal","g3",{"p":[0.,0.,1.]}),
                 ("proposal","g3",{"chosenProb":.5}),("proposal","g3",{"logProb":0}),
                 ("proposal","g3",{"contract":"f"*64}),("proposal","g3",{"tag":"a1"}),
                 ("proposal",None,{"choice":"keep"}),("proposal",None,{"index":0}),
                 ("observation",None,{"before":[.01]*64}),("rank_bind",None,{"target":10}),
                 ("commit",None,{"before":{}}),("commit","task",{"kind":"investigate"}),
                 ("keep",None,{"deadline":10.}),("return",None,{"goal":10})]
        for kind,nested,patch in changes:
            case=parse(self.files,"samples/a0")
            for stream in ("graph","joint"):
                d=next(r["data"] for r in case[stream] if r["schema"]=="intent-graph/1" and
                       r["kind"]==kind)
                (d[nested] if nested else d).update(patch)
            with self.subTest(change=(kind,patch)),self.assertRaises(ValueError):
                review_game(**case)

    def test_actual_adoption(self):
        for target in ("g2","wire","host","caller","truncated"):
            c=parse(self.files,"samples/a0")
            if target=="g2":
                for key in ("modules","joint"):
                    next(r for r in c[key] if r["kind"]=="point")["data"]["goal"]=10
            if target=="wire":
                next(r for r in c["runtime"] if r["channel"]=="route_inputs")["data"]["wire"]+=" "
            if target=="host":
                next(r for r in c["events"] if r["kind"]=="choice")["data"]["target"]=10
            if target=="caller":
                c["records"][0]["counter"]=1
            if target=="truncated":
                c["joint"].pop()
            with self.subTest(target=target),self.assertRaises(ValueError):
                review_game(**c)

    def test_empty_keeps_rank(self):
        c=parse(self.files,"samples/b1")
        self.assertEqual(review_game(**c)["behavior"]["reasons"]["empty"],1)
        c["records"].clear()
        with self.assertRaises(ValueError):
            review_game(**c)

    def test_same_ticket_cue(self):
        # A cue that sampled keep still uses the one opportunity. A different
        # seat or new ticket has its own opportunity even at the same frame.
        q=Replay("a0")
        ob=dict(ids=[20,30],goal=0,task={"id":3,"seq":5,"goal":20},legal=[30],mask=[True],
                signal={"goal":30,"covered":False,"confirmed":True})
        y=dict(keepScore=30.,scores=[0.])
        def play(seat,n,used):
            expected=distribution(tag=q.tag,seat=seat,nextDraw=n,legal=[30],mask=[True],
                                  keep=20,signal=ob["signal"],cueUsed=used,**y)
            self.assertEqual(expected["choice"],"keep")
            q.decide(seat,ob,y,dict(data=expected))
        play("h0",1,False)
        with self.assertRaisesRegex(ValueError,"reason"):
            play("h0",2,False)
        play("h0",2,True)
        play("h1",1,False)
        ob["task"]["id"]=4
        ob["task"]["seq"]=6
        play("h0",2,False)
        self.assertEqual(q.stats()["draws"],3)

    def test_no_signal_and_missing_games(self):
        for mode in ("empty","missing","copied","wrong_time"):
            b=deepcopy(self.batch)
            if mode=="empty":
                for g in b["games"]:
                    g["graph"]=[]
            if mode=="missing":
                b["games"].pop()
            if mode=="copied":
                b["games"][0]=b["games"][2]
            if mode=="wrong_time":
                b["games"][1]["terminal"]["frame"]=60
            with self.subTest(mode=mode),self.assertRaises(ValueError):
                calculate(b)

    def test_per_component_and_denominator(self):
        ref=calculate(self.batch)
        for name in ("gradient","clipped"):
            for i in range(65):
                report=deepcopy(self.measured)
                report[name][i]+=1e-6
                with self.assertRaises(ValueError):
                    compare(self.batch,ref,report)
        for bad in ({"samples":3},{"denominator":4},{"loss":0}):
            with self.assertRaises(ValueError):
                compare(self.batch,ref,dict(self.measured,**bad))

    def test_no_promotion(self):
        for imprecise in ({},self.measured,self.batch,{"schema":"patrol-g3-kit-review/1"}):
            with self.assertRaises(ValueError):
                check_kit(imprecise)
        for path in ("../x","/tmp/x","x//y","a/../b"):
            with self.assertRaises(ValueError):
                inside(path)
        with self.assertRaises(ValueError):
            workspace(Path(self.temp.name))
        fresh()

    def test_wrong_archive_and_unfinished_seal(self):
        for name in ("../file","evidence/../file","evidence/file"):
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,"w") as z:
                z.writestr(name,b'x')
                z.writestr('evidence/SHA256SUMS',b'')
            with self.assertRaises(ValueError),zipfile.ZipFile(buf) as z,tempfile.TemporaryDirectory() as tmp:
                extract(z,Path(tmp).resolve())
        c=parse(self.files,"samples/b1")
        with self.assertRaises(ValueError):
            journal(c["graph"],c["runtime"],[])


if __name__=="__main__":
    A,B=map(lambda v:Path(v).resolve(),sys.argv[1:3])
    unittest.main(argv=[sys.argv[0]]+sys.argv[3:])
