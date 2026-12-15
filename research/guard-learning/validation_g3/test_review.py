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
from calculus import calculate, calculate_stream, compare, pin
from export_batch import parse, frozen, review_game, encode, TAGS
from g3_reader import distribution, Replay
from native_review import journal, extract, split_rows, clocks
from review_step import deltas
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

    def test_gate_and_exit_deadlines(self):
        wave=dict(begin=101,end=5101)
        window=dict(begin=100,end=5101,reviewed=10001)
        gates=[[dict(begin=101+200*i,acquired=110+200*i+40*j,
                     reviewed=148+200*i+40*j,sent=150+200*i+40*j)
                for i in range(25)] for j in range(4)]
        clocks(window,wave,gates)  # total time over 6000, both windows in range
        for change in (dict(reviewed=10501),dict(begin=-900),dict(end=5110)):
            with self.assertRaises(ValueError):
                clocks(dict(window,**change),wave,gates)
        for change in (dict(acquired=147),dict(reviewed=149),dict(sent=521)):
            bad=deepcopy(gates)
            bad[1][0].update(change)
            with self.assertRaises(ValueError):
                clocks(window,wave,bad)
        long=deepcopy(gates)
        long[3][-1].update(acquired=4901,reviewed=5081,sent=5082)
        with self.assertRaises(ValueError):
            clocks(window,wave,long)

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
        c=parse(self.files,"samples/d23")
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

    def test_numeric_order_and_reset(self):
        games=self.batch["games"]
        self.assertEqual([g["tag"] for g in games],list(TAGS))
        for lane in "abcd":
            for n in (0,9,10,24):
                tag=lane+str(n)
                c=parse(self.files,"samples/"+tag)
                for seat in ("h0","h1"):
                    draws=[r["data"]["g3"]["draw"] for r in c["graph"] if r["seat"]==seat
                           and r["kind"]=="proposal" and r["data"]["g3"]["draw"] is not None]
                    self.assertEqual(draws,list(range(1,len(draws)+1)))
                self.assertEqual(review_game(**c)["behavior"]["tag"],tag)
                for bad in (lane+"0"+str(n),lane+"25","e0"):
                    with self.assertRaises(ValueError):
                        review_game(**dict(c,tag=bad))
        with self.assertRaises(ValueError):
            calculate(dict(self.batch,games=sorted(games,key=lambda g:g["tag"])))

    def test_canonical_stream(self):
        f=io.BytesIO()
        header={k:v for k,v in self.batch.items() if k!="games"}
        ref=calculate_stream(header,iter(self.batch["games"]),f)
        self.assertEqual(f.getvalue(),encode(self.batch))
        self.assertEqual(ref[0]["data"],pin(f.getvalue()))
        self.assertEqual((ref[0]["samples"],ref[0]["denominator"]),(99,200))

    def test_episode_blocks(self):
        order=list(TAGS[:25])
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"stream"
            lines=[encode(dict(game=x)) for x in ("","a0","a0","a9","a10","a24")]
            path.write_bytes(b"".join(lines))
            groups=list(split_rows(path,"game",order,pin(path.read_bytes())))
            self.assertEqual(len(groups),25)
            self.assertEqual([i for i,g in enumerate(groups) if g],[0,9,10,24])
            with self.assertRaises(ValueError):
                list(split_rows(path,"game",order,"0"*64))
            for bad in ("a0","b1","a01","a25"):
                path.write_bytes(b"".join(lines)+encode(dict(game=bad)))
                with self.assertRaises(ValueError):
                    list(split_rows(path,"game",order,pin(path.read_bytes())))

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

    def test_published_delta_check(self):
        # Analytic scalar examples only. No model or actual step.
        base=[0.]*65
        for x,expected in ((0.,0.),(.5,-.0015),(2.,-.003)):
            result=deltas(base,[x]+[0.]*64,[expected]+[0.]*64)
            self.assertEqual(result["error"],0)
        for v in ([0.]*64,[.003]+[0.]*64,[-.003]+[0.]*63+[1e-8]):
            with self.assertRaises(ValueError):
                deltas(base,[2.]+[0.]*64,v)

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
        c=parse(self.files,"samples/d23")
        with self.assertRaises(ValueError):
            journal(c["graph"],c["runtime"],[])


if __name__=="__main__":
    A,B=map(lambda v:Path(v).resolve(),sys.argv[1:3])
    unittest.main(argv=[sys.argv[0]]+sys.argv[3:])
