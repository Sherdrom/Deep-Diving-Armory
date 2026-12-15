"""Pure in-memory arithmetic, scheduling, gate and rejection cases."""
import contextlib
import io
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation_sync4 import audit, lanes, ledger as l, timing as t
from validation_endurance.streams import Tape, canonical, sha
from validation_series.summary import key

DOMAIN = "sync-four/1/sf0123456789ab"
BASE = 2**52


def draw(counter):
    return (int(sha(f"{DOMAIN}/110/{counter}".encode())[:13], 16)+.5)/2**52


class Papers(dict):
    def read(self, path):
        obj = self[path[:-5]]
        return obj, key(obj)


def arithmetic_case():
    # Two equally likely rows with hidden values 0 and 1/2. Only g[56] can be nonzero.
    theta = [0.]*64
    theta[1] = math.log(3)/2
    model = dict(schema="ordered-six-residual/1", step=219, theta=theta,
                 parent="e"*64, base=[1, 0, 0, 4, 1, .5])
    velocity = [0.]*64
    velocity[56] = .125
    cp = dict(schema="six-checkpoint/1", previous="f"*64, step=219, cursor=BASE,
              model=model, policy=key(model), velocity=velocity, seed=110,
              optimizer=dict(name="momentum-ascent/1", rate=.24, momentum=.5, outputOnly=2))
    rows = [[0, b, 0, .5, 0, .2] for b in (0, 1)]
    games, stats = [], []
    for s, (name, sizes, reward, local) in enumerate(zip("abcd", ([2, 0, 1], [2], [], [2, 1]),
                                                        [1, -1, 1, 1], [.25, -.25, 0., -.25])):
        req = []
        for k, size in enumerate(sizes):
            counter = BASE+4*k+s
            index = [-1, 0, int(draw(counter) >= .5)][size]
            req.append(dict(rows=rows[:size], probabilities=[[], [1.], [.5, .5]][size],
                            scores=[2.1]*size, counter=counter, seat="h0", call=k+1,
                            index=index, draw=draw(counter)))
        ep = dict(start=BASE, model=key(model), requests=req, reward=reward, game=name, slot=s)
        games.append(dict(game=name, step=219, packetSHA="packet"+name, state=key(cp),
                          release=dict(record="record"+name), episode=ep, model=key(model),
                          domain=DOMAIN, valid=int(s < 2)))
        vec = [reward*0.]*64
        vec[56] = reward*local
        stats.append(dict(calls=dict(h0=len(req), h1=0), slot=s, game=name, draws=len(req),
                          empty=sizes.count(0), forced=sizes.count(1), multi=sizes.count(2),
                          reward=reward, signedGradient=key(vec)))
    # (+1/4 +1/4 +0 -1/4)/4 = 1/16; carried velocity 1/16. Hand-coded fixture.
    grad = [0.]*64
    grad[56] = .0625
    m = dict(model, theta=theta[:], parent=key(model), step=220)
    m["theta"][56] = .03
    child = dict(cp, model=m, policy=key(m), previous=key(cp), step=220, cursor=BASE+12)
    papers = Papers(child=child)
    papers["window"] = dict(n=0, batch="pair-0", games=list("abcd"), names=list("abcd"),
                            start=BASE, model=key(model), state=key(cp), step=219)
    win = key(papers["window"])
    papers["reserved"] = dict(index=0, request="pin", start=BASE, games=list("abcd"),
                              state=key(cp), window=win)
    papers["input"] = dict(packets=[g["packetSHA"] for g in games],
                           decisions=[g["release"]["record"] for g in games],
                           episodes=[g["episode"] for g in games], valid=2)
    inp = key(papers["input"])
    papers["consumed"] = dict(window=win, inputs=inp)
    metrics = dict(denominator=4, parentModel=key(model), parentState=key(cp), step=220,
                   childState=key(child), childModel=key(m), start=BASE, next=BASE+12, counts=[3, 1, 0, 2],
                   draws=6, multi=[1, 1, 0, 1], used=[BASE+i for i in (0, 1, 3, 4, 7, 8)],
                   skipped=[BASE+i for i in (2, 5, 6, 9, 10, 11)], slots=stats, gradient=key(grad),
                   maxScoreError=0., maxProbabilityError=0., maxGradientError=0., maxThetaError=0.,
                   maxVelocityError=0., status="PASS", updates=1, updated=True)
    papers["metrics"] = metrics
    history = dict(batch="pair-0", window=win, inputs=inp, metrics=key(metrics), draws=6, multi=3,
                   retired=6, valid=2, status="PASS", child=l.anchor(child), start=BASE,
                   previous=key(cp), began=1., prepared=2., sealed=3., ended=4.)
    return papers, "", 0, "pin", history, cp, games, DOMAIN, None


class Arithmetic(unittest.TestCase):
    def test_joint_update(self):
        child, row = l.batch(*arithmetic_case())
        self.assertEqual(row["rewards"], [1, -1, 1, 1])
        self.assertEqual(child["cursor"], BASE+12)
        self.assertEqual(row["maxAbsError"], dict(score=0., probability=0., velocity=0., weight=0.))
        self.assertEqual(len(row["skipped"]), 6)
        self.assertEqual(row["valid"], 2)
        self.assertEqual(sum(row["multi"]), 3)

    def test_numerical_derivative(self):
        cp = arithmetic_case()[5]
        m = cp["model"]
        rows = [[.1, .3, 0., .5, 1., .2], [.9, .1, .2, .2, .1, 1.]]
        # Nonzero readout exercises the hidden coordinates, too.
        m["theta"] = [math.cos(i)*.2 for i in range(64)]
        _, p, _, h = l.forward(m, rows, .25)
        grad = l.log_gradient(m["theta"], rows, p, 0, h)
        def logp(j, delta):
            w = m["theta"][:]
            w[j] += delta
            return math.log(l.forward(dict(m, theta=w), rows, .25)[1][0])
        for j in range(64):
            self.assertAlmostEqual(grad[j], (logp(j, 1e-5)-logp(j, -1e-5))/2e-5, delta=1e-9)

    def test_ledger_negatives(self):
        for field, value in (("denominator", 2), ("gradient", "bad"), ("skipped", []),
                             ("used", []), ("next", BASE+6), ("updates", 2)):
            args = arithmetic_case()
            args[0]["metrics"][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError,
                    ("NO_UPDATE" if field == "updates" else "metrics."+field)):
                l.batch(*args)
        with self.assertRaisesRegex(ValueError, "four counts"):
            l.tickets(BASE, [1, 2])
        with self.assertRaisesRegex(ValueError, "unsafe"):
            l.tickets(2**53-4, [1, 0, 0, 0])

    def test_actual_request(self):
        for k, v in (("counter", BASE+2), ("index", 0), ("probabilities", [.6, .4]),
                     ("scores", [2., 2.]), ("draw", .1)):
            args = arithmetic_case()
            args[6][0]["episode"]["requests"][0][k] = v
            with self.subTest(k=k), self.assertRaisesRegex(ValueError, k):
                l.episode(args[5], DOMAIN, 0, args[6][0]["episode"])

    def test_weight_or_carry(self):
        for k in ("weight", "velocity"):
            docs, _, _, _, _, cp, *_ = arithmetic_case()
            child = docs["child"]
            if k == "weight":
                child["model"]["theta"][56] = .015
                child["policy"] = key(child["model"])
            else:
                child["velocity"] = [0.]*64
            with self.assertRaisesRegex(ValueError, k):
                l.verify_delta(cp, child, [0.]*56+[.0625]+[0.]*7, BASE+12)

    def test_no_signal_no_update(self):
        with self.assertRaisesRegex(ValueError, "NO_SIGNAL"):
            l.old.signal([0]*4, {})

    def test_cannot_relabel_two_separate_pairs(self):
        papers, *args = arithmetic_case()
        args[3]["pairs"] = 2
        with self.assertRaisesRegex(ValueError, "commit clock"):
            l.batch(papers, *args)
        args = arithmetic_case()
        args[6][2]["episode"]["game"] = "a"
        args[0]["consumed"]["inputs"] = key(args[0]["input"])
        with self.assertRaisesRegex(ValueError, "slot binding.game"):
            l.batch(*args)
        args = arithmetic_case()
        args[6][3]["episode"]["requests"][1]["counter"] = BASE+5
        args[0]["consumed"]["inputs"] = key(args[0]["input"])
        with self.assertRaisesRegex(ValueError, "counter"):
            l.batch(*args)

    def test_slot_hash_is_required_before_batch_mean(self):
        args = arithmetic_case()
        args[0]["metrics"]["slots"][2]["signedGradient"] = key([1.]*64)
        with self.assertRaisesRegex(ValueError, "metrics.slots"):
            l.batch(*args)


class Boundary(unittest.TestCase):
    def test_worker_labels_and_remaining_fields(self):
        for name in ("worker claim", "permit"):
            for slot in "abcd":
                doc = dict(label=slot, bound=1)
                lanes.labeled(doc, name, slot, bound=1)
                for wrong in (dict(bound=1), dict(doc, label=0), dict(doc, label=slot.upper())):
                    with self.assertRaisesRegex(ValueError, name+r"\.label"):
                        lanes.labeled(wrong, name, slot, bound=1)
                with self.assertRaisesRegex(ValueError, name+r"\.bound"):
                    lanes.labeled(doc, name, slot, bound=True)

    def test_map_witness(self):
        self.assertIsNone(lanes.map_witness({}))
        self.assertEqual(lanes.map_witness({"mapSetup": {"x": 1}})["digest"], key({"x": 1}))
        with self.assertRaisesRegex(ValueError, "mapSetup object"):
            lanes.map_witness({"mapSetup": None})

    def test_resource_chain(self):
        jobs = list("abcd")
        ids = [900+i for i in range(4)]
        mem, retired, prefix = {}, {}, {}
        chunks, last = [], "0"*64

        def add(site, i):
            nonlocal last
            n = len(chunks)+1
            rss = None
            if site in ("host.account", "peer.account"):
                rss = 100+i
                mem[str(i)] = dict(pid=ids[i], at=n-0.25, bytes=rss)
            if site == "wait4.peak":
                rss = 200+i
                retired[str(i)] = dict(pid=ids[i], bytes=rss)
                del mem[str(i)]
            basis = retired if site == "wait4.peak" else mem
            e = dict(scope=l.WAVE, seq=n, previous=last, ordinal=i, pid=ids[i], one=rss,
                     site=site, phase=jobs[i], at=n, begin=n-.1, basis=basis, keys=jobs,
                     combined=sum(v["bytes"] for v in basis.values()) or None, game=jobs[i],
                     decision="normal", thresholds=t.RESOURCE, errors={}, injected=None,
                     raw=dict(physical=16<<30, disk=99<<30, pressure=1), hit=[])
            chunks.append(canonical(dict(kind="guard", data=e)))
            last = key(e)
            if site == "sign.primary":
                raw = b"".join(chunks)
                prefix["output/"+jobs[i]+"/resource-prefix"] = dict(
                    digest=sha(raw), last=last, count=n, size=len(raw))

        for i in range(4):
            for site in ("batch.before", "private.start", "private.ready", "intent", "host.before_open"):
                add(site, i)
            if i:
                add("peer.account", i-1)
            add("dispatch", i)
            add("host.account", i)
        for i in (2, 0, 3, 1):
            for site in ("host.before_release", "wait4.peak", "batch.after", "sign.primary"):
                add(site, i)
        buf = b"".join(chunks)
        ledger = dict(digest=sha(buf), last=last, count=len(chunks), service=8)
        docs = Papers({l.WAVE+"/ledger": ledger})
        docs.obj = prefix.__getitem__
        docs.z = type("Source", (), {"open": lambda self, name: io.BytesIO(buf)})()
        signed = dict(ledger=key(ledger), scope=l.WAVE, checks=len(chunks),
                      members=[dict(pid=p) for p in ids], begin=0, end=80,
                      peakSum=806, samplePeak=406, warning=0, grace=0, diskMin=99<<30)
        _, result = t.resources(docs, signed, jobs)
        self.assertEqual(result["pairSamplePeaksBytes"], {"ab": 201, "cd": 205})
        prefix["output/c/resource-prefix"]["last"] = "0"*64
        with self.assertRaisesRegex(ValueError, "resource prefix.last"):
            t.resources(docs, signed, jobs)

    def test_overlap_and_map(self):
        workers = []
        for s in range(4):
            mono = dict(binding=s, load=s+1, loaded=s+3, stage=s+4, life_endpoint=s+10,
                        clear=s+11, retention=s+12, round_end=s+13, ack=s+14)
            workers.append(dict(games=[dict(mono=mono)]))
            self.assertEqual(lanes.durations(mono)["mapLoad"], 2)
        result = t.active_intervals(workers, dict(begin=0, end=20))
        self.assertEqual(result["advance"]["secondsByCount"], [11, 2, 2, 2, 3])
        self.assertEqual(result["setup"]["workerSum_s"], 16)
        self.assertEqual(result["mapLoad"]["any_s"], 5)
        self.assertEqual(result["advance"]["allFour_s"], 3)
        self.assertEqual(result["gate"]["allFour_s"], 0)

    def test_peer(self):
        p = dict(created=dict(pid=6, at=3., job="previous"), birth=121, reaped=12.,
                 owner=5, exe="program")
        q = dict(created=dict(pid=7, at=7.1, job="current"))
        sample = dict(pid=6, birth=121, ip=0, children=0, at=7.02, rss=4,
                      parent=5, exe="program", state=2, code=0, fds=4)
        peer = dict(sample=sample, guard=44, source=p["created"], recipient="current")
        row = dict(site="peer.account", phase="peer", ordinal=1, pid=6, game="previous",
                   one=4, basis={"1": dict(at=7.02)}, at=7.04)
        refs = {44: row, 45: dict(site="dispatch", ordinal=2, at=7.05)}
        self.assertAlmostEqual(t.peer_check(peer, refs, p, q, 2, 4.1), 4.1)
        for delta, label in (({"recipient": "other"}, "source/recipient"),
                             ({"sample": dict(sample, birth=999)}, "peer alive.birth")):
            with self.assertRaisesRegex(ValueError, label):
                t.peer_check(dict(peer, **delta), refs, p, q, 2, 4.1)
        with self.assertRaisesRegex(ValueError, "peer guard.ordinal"):
            t.peer_check(peer, refs, p, q, 3, 4.1)
        refs[45]["at"] = 7.01
        with self.assertRaisesRegex(ValueError, "stagger"):
            t.peer_check(peer, refs, p, q, 2, 4.1)

    def test_critical_grace(self):
        self.assertEqual(t.pressure(2, 1, "dispatch", None), ("warning", None))
        self.assertEqual(t.pressure(4, 10, "host.account", None), ("critical-grace", 10))
        self.assertEqual(t.pressure(4, 14.9, "host.account", 10), ("critical-grace", 10))
        self.assertEqual(t.pressure(1, 15, "host.account", 10), ("normal", None))
        for site, at in (("host.account", 15), ("peer.account", 10), ("gate.send", 10)):
            with self.assertRaisesRegex(ValueError, "critical pressure"):
                t.pressure(4, at, site, 10)

    def test_rss_limits(self):
        def basis(*mb):
            return {str(i): dict(bytes=x << 20) for i, x in enumerate(mb)}
        self.assertEqual(t.rss_limits(basis(1536, 1024, 1024, 512)), [2560 << 20, 1536 << 20])
        for values, reason in (((1537,), "single"), ((1400, 1300), "pair"),
                               ((1, 2, 1500, 1200), "pair"), ((1050,)*4, "four")):
            with self.assertRaisesRegex(ValueError, reason+" RSS"):
                t.rss_limits(basis(*values))

    def test_cold_and_clear(self):
        workers = [dict(pid=s+4) for s in range(4)]
        proof = {s: dict(pid=i+4, ready=i+1) for i, s in enumerate("abcd")}
        grants = [dict(own=x, join=dict(at=5, workers=proof)) for x in proof.values()]
        t.rendezvous(workers, grants, "cold")
        grants[2]["join"]["at"] = 3
        with self.assertRaisesRegex(ValueError, "clear rendezvous"):
            t.rendezvous(workers, grants, "clear")
        with self.assertRaisesRegex(ValueError, "cold rendezvous"):
            t.rendezvous(workers, grants[:2], "cold")

    def test_blocked_cli(self):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            # Supply an in-memory ZIP so the CLI still checks the external hash.
            z = io.BytesIO()
            with audit.zipfile.ZipFile(z, "w") as f:
                f.writestr("evidence/receipt.json", b'{"status":"STOP"}')
            raw = z.getvalue()
            with patch.object(Path, "open", return_value=io.BytesIO(raw)):
                rc = audit.main(["unused", "--sha256", sha(raw)])
        self.assertEqual((rc, output.getvalue(), json.loads(errors.getvalue())["status"]),
                         (1, "", "BLOCKED"))
        self.assertEqual(json.loads(errors.getvalue())["firstDifference"], "receipt.status")

    def test_memory_and_trace(self):
        data = {k: dict(mem=dict(rss=220 << 20, heap=100 << 20))
                for k in ("clear", "retention", "between")}
        lanes.memory_gate(data, "between", dict(delta=None), None)
        lanes.memory_gate(data, "between", dict(delta=1 << 20), 99 << 20)
        data["retention"]["mem"]["heap"] = 164 << 20
        with self.assertRaisesRegex(ValueError, "memory gate retention"):
            lanes.memory_gate(data, "between", dict(delta=1 << 20), 99 << 20)

    def test_cut_and_increment(self):
        phases = [canonical({"kind": k}) for k in ("boot", "round_end", "ack", "round_end")]
        tape = Tape(io.BytesIO(b"".join(phases)), "events")
        for i in range(2):
            for _ in range(2):
                tape.next()
            cut = tape.cut()
            d = dict(first=2*i, rows=2, start=sum(map(len, phases[:2*i])),
                     end=sum(map(len, phases[:2*i+2])))
            cuts = dict(events=cut, runtime=cut)
            prefix = dict(delta=dict(events=d.copy(), runtime=d.copy()))
            self.assertTrue(audit.old.delta_check(cuts, prefix, True))
            prefix["delta"]["runtime"]["first"] += 1
            with self.assertRaisesRegex(ValueError, "delta.runtime.first"):
                audit.old.delta_check(cuts, prefix, True)
        tape.finish()

    def test_rates(self):
        self.assertEqual(audit.throughput(100, 3000, 49)["privateUpdatesPerHour"], 180)
        self.assertIsNone(audit.throughput(None, 3000, 49))


def legacy_ten(path):
    """Only exercise the common raw layers on a fixed two-slot historical archive."""
    with path.open("rb") as f, contextlib.ExitStack() as stack:
        if audit.old.digest(f) != "bdee361750ab9c7563ba5d236ef93f2c6497ef8a5f7208462706b7e12f02d685":
            raise ValueError("legacy archive SHA256")
        f.seek(0)
        src = audit.old.Evidence(stack.enter_context(audit.zipfile.ZipFile(f)))
        request = src.obj("pending/request")
        members = src.obj("wave-a-b/signed")["members"]
        hot = "hot/"+src.obj("hot/result")["id"]+"/"
        cp = src.obj("pending/fork")
        handles = []
        for s in "ab":
            base = "output/"+s+"/"
            raw = lanes.st.open_tapes(stack, src.z, audit.old.ROOT+base+"capture/")
            handles.append(dict(raw=raw, prior=src.obj(base+"created")["at"],
                                jobs=src.obj(base+"jobs"), plan=src.obj(base+"plan")))
        for n in range(10):
            directory = hot+f"batch-{n+1:05d}/"
            metrics = src.obj(directory+"metrics")
            vectors = []
            for slot, h in enumerate(handles):
                s = "ab"[slot]
                base = "output/"+s+"/"
                events, runtime, sides = h["raw"]
                dec = src.obj(base+f"decision{n}")
                pkt = src.obj(base+f"packet{n}")
                job = h["jobs"][n]
                ts, wall, data, _, ids, votes, cut = lanes.events(
                    events, n, n == 9, members[slot]["pid"], job, h["plan"]["jobs"][n],
                    request["table"][s], pkt, dec, src.obj(base+f"prefix{n}"), h["prior"])
                raw, _ = lanes.st.runtime_game(runtime, sides, job["episode"], ids, votes, dec)
                lanes.st.fields(src.obj(base+f"prefix{n}"), "raw prefix",
                                events=cut["end"]["sha256"], runtime=raw["end"]["sha256"])
                tail = "final" if n == 9 else "between"
                lanes.memory_gate(data, tail, dec["guard"], h.get("first"))
                h.setdefault("first", dec["guard"]["heap"])
                h["prior"] = ts[tail]
                for k in ("advance", "mapLoad", "setup", "gate"):
                    audit.old.near(members[slot]["stage"][n][k], lanes.durations(wall)[k], k)
                terms = []
                for j, req in enumerate(dec["episodeData"]["requests"]):
                    lanes.st.fields(req, "historical stride", counter=cp["cursor"]+2*j+slot)
                    scores, p, i, hidden = l.forward(cp["model"], req["rows"], req["draw"])
                    lanes.st.check(i == req["index"] and all(abs(x-y) <= l.EPS for x, y in
                        zip(scores+p, req["scores"]+req["probabilities"])), "historical forward")
                    if len(p) > 1:
                        terms.append(l.log_gradient(cp["model"]["theta"], req["rows"], p, i, hidden))
                v = [dec["episodeData"]["reward"]*math.fsum(x[j] for x in terms) for j in range(64)]
                lanes.st.fields(metrics["slots"][slot], "historical slot", signedGradient=key(v))
                vectors.append(v)
            grad = [math.fsum(col)/2 for col in zip(*vectors)]
            lanes.st.fields(metrics, "historical batch", denominator=2, gradient=key(grad))
            child = src.obj(directory+"child")
            l.verify_delta(cp, child, grad, metrics["next"])
            cp = child
        for h in handles:
            events, runtime, sides = h["raw"]
            for tape in (events, runtime, *sides.values()):
                tape.finish()
        print("LEGACY_ONLY", [(ev.lines, rt.lines) for ev, rt, _ in (h["raw"] for h in handles)])


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--legacy-ten":
        legacy_ten(Path(sys.argv[2]))
    else:
        unittest.main()
