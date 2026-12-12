from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

from harness import opening_queue as queue, queue_timing
from patrol import route_native


def row(seed,arm,n):
    return dict(seed=seed,arm=arm,n=n)


@skipUnless(os.name=="posix","Shared local queues require POSIX advisory locks")
class QueueTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name)/"run.jsonl"
        self.plan = [(seed,arm) for seed in range(12) for arm in ("a","b","c")]

    def read(self):
        return list(map(json.loads,self.out.read_text().splitlines()))

    def test_competing_workers_keep_each_opening_in_order(self):
        barrier = Barrier(4,timeout=10)
        def run(worker):
            first = True
            def play(seed,arm,n):
                nonlocal first
                if first:
                    first = False
                    barrier.wait()
                return row(seed,arm,n)
            queue.collect(self.out,str(worker),self.plan,{},play)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(run,range(4)))
        rows = self.read()
        self.assertEqual(len(rows),len(self.plan))
        self.assertEqual(len({r["worker"] for r in rows}),4)
        for seed in range(12):
            group = [r for r in rows if r["seed"]==seed]
            self.assertEqual(len({r["worker"] for r in group}),1)
            self.assertEqual([(r["arm"],r["n"]) for r in group],[("a",3),("b",0),("c",0)])

    def test_resume_uses_original_worker_and_checks_protocol(self):
        def fail(seed,arm,n):
            if arm=="b":
                raise RuntimeError("stopped")
            return row(seed,arm,n)
        with self.assertRaisesRegex(RuntimeError,"stopped"):
            queue.collect(self.out,"one",self.plan,{},fail)
        self.assertEqual(queue.collect(self.out,"two",self.plan,{},row),{0:"one"})
        with self.assertRaisesRegex(ValueError,"Different schedule"):
            queue.collect(self.out,"one",self.plan,dict(contract=True),row)
        self.assertEqual(queue.collect(self.out,"one",self.plan,{},row),{})
        queue.collect(self.out,"three",self.plan,{},lambda *_:self.fail("Duplicate launch"))
        self.assertEqual(len(self.read()),len(self.plan))
        self.assertEqual([r["n"] for r in self.read() if not r["seed"]],[3,2,0])

    def test_duplicate_worker_and_truncated_result(self):
        queue.collect(self.out,"one",self.plan,{},row)
        with queue.lock(self.out.with_name(self.out.name+".queue")/"worker-one"):
            with self.assertRaisesRegex(RuntimeError,"already running"):
                queue.collect(self.out,"one",self.plan,{},row)
        with self.out.open("a") as f:
            f.write('{"seed":0')
        with self.assertRaisesRegex(ValueError,"Incomplete"):
            queue.collect(self.out,"one",self.plan,{},row)

    def test_route_collector_recycles_between_groups_and_skips_finished_work(self):
        events = []
        def play(m,seed,arm,contract,model):
            events.append(seed)
            return dict(seed=seed,arm=arm,fixture=route_native.opening(seed),ticks=30,at90={})
        args = SimpleNamespace(queue_worker="worker",out=self.out,contract=True)
        plan = [(s,a) for s in (1,2,3) for a in ("rule","adaptive","route","follow")]
        with patch.object(route_native,"TrialServer") as server, patch.object(route_native,"episode",play), \
                patch.object(route_native,"close") as close,redirect_stdout(StringIO()):
            server.return_value.call.return_value = {}
            server.return_value.recycle.side_effect = lambda: events.append(0)
            for _ in range(2):
                route_native.collect_queue(args,plan,"test",None,None)
            server.assert_called_once()
            close.assert_called_once_with(server.return_value,True)
        self.assertEqual(events,[1]*4+[0]+[2]*4+[0]+[3]*4)


class TimingTests(TestCase):
    def test_native_smoke_kept_arm_order_and_full_clock(self):
        root = queue_timing.ARCHIVES.parent/"results"/"patrol"
        raw = (root/"queue-smoke.jsonl").read_bytes()
        protocol = (root/"queue-protocol.json").read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),"1d0c636827b3f8b1b8c7b1151c2a67bf80caa1895a3d21acf9c467cfa84698d3")
        self.assertEqual(sha256(protocol).hexdigest(),"34f09cdb8b6cd81b36a539a9c157aa7fe2de4f2ee442bc14c08bd67df8ad78df")
        plan,meta = json.loads(protocol)
        rows = list(map(json.loads,raw.splitlines()))
        self.assertEqual(sorted([[r["seed"],r["arm"]] for r in rows],key=lambda x:x[0]),plan)
        self.assertEqual({r["build"] for r in rows},{meta["build"]})
        self.assertEqual({(r["seed"],r["worker"]) for r in rows},
                         {(22803,"s1"),(22804,"s0"),(22805,"s1")})
        self.assertEqual(sum(r["at90"]["ticks"]==5400 for r in rows),2)
        with redirect_stdout(StringIO()):
            for observations in (rows,[dict(r,**r["at90"]) for r in rows]):
                route_native.report(observations,22803,3,["rule","adaptive"])

    def test_real_timings_include_both_faster_and_slower_batches(self):
        data = queue_timing.timings()
        total = data["sum"]
        self.assertEqual((total["rounds"],total["openings"]),(240,108))
        self.assertAlmostEqual(total["fifo"],1362.204,places=3)
        self.assertAlmostEqual(total["fixed"],1399.740,places=3)
        self.assertEqual(sum(r["fixed"]<r["fifo"] for r in data.values()),2)
        self.assertTrue(all(r["ideal"]<=min(r["fixed"],r["fifo"],r["distance"]) for r in data.values()))

    def test_seed_cannot_be_split(self):
        r = dict(worker=0,arm="patrol",land=True,seed=3,build="test",fixture={},wall=1.)
        with self.assertRaisesRegex(ValueError,"Split"):
            queue_timing.replay([r,dict(r,worker=1,land=False)],1)
