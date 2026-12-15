"""In-memory tests plus an opt-in replay of the two approved historical inputs."""
import contextlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import four


def group(tag, lag, pid):
    """Synthetic output of one completed single-ZIP audit, indexed locally."""
    run = "en" + tag*12
    domain = "endurance/1/" + run
    workers = {s: dict(pid=pid+i, start=101+lag, created=102+lag, reaped=359+lag,
                       finish=360+lag, peakRSS=200) for i, s in enumerate("ab")}
    parent = dict(state=tag+"-0", cursor=2**52+1000*pid, step=219, model=audit.MODEL)
    pairs = []
    for j in range(25):
        child = dict(state=tag+str(j+1), cursor=parent["cursor"]+4, step=220+j, model=tag+str(j))
        slots = {}
        for i, s in enumerate("ab"):
            start = 110+10*j+i+lag
            slots[s] = dict(pid=pid+i, step=219+j, domain=domain, game=f"{tag}-{s}-{j}",
                            pending=0, live=0, stopped=1, clearMemory=dict(heap=19, rss=88),
                            clock=dict(stage=start, life_endpoint=start+6))
        pairs.append(dict(pair=j+1, child=child, parent=parent, slots=slots))
        parent = child
    r = dict(status="TIMING_AND_BOUNDARIES_MATCH", sourceStatus="PASS_PRIVATE_ENDURANCE",
             schema="endurance/1", scope="isolated-endurance", cap=25, deltaReceipts=50,
             switches=48, domain=domain, pairs=pairs, head=parent, workers=workers,
             cycles=dict(games=50, privateUpdates=25, frames=270000, early=0, valid=60, multi=70),
             consumed=75, retired=25, checks=40, warnings=0, request="req"+tag,
             receiptSHA256="receipt"+tag, sampledCombinedPeak=300, sumOfPeaks=400)
    return dict(audit=r, samples=[[(115, 130)], [(115.1, 120)]], run=run,
                privateID="hot"+tag, pin=tag*64, offset=1000.0,
                window=(100+lag, 360+lag), complete=(99+lag, 361+lag))


class JointTests(unittest.TestCase):
    def setUp(self):
        self.a = group("a", 0, 11)
        self.b = group("b", 2, 13)

    def join(self):
        return four.combine(self.a, self.b, 300, 400, True)

    def test_complete_25_and_sweep(self):
        r = self.join()
        self.assertEqual(r["play"]["secondsByCount"], [37, 50, 50, 50, 75])
        self.assertEqual(r["play"]["longestFull"], [113, 116])
        self.assertEqual(r["window"]["intersection_s"], 258)
        self.assertEqual(r["play"]["fullIntervals"], 25)
        self.assertEqual(r["sumOfWait4PeaksBytes"], 800)
        self.assertEqual(r["nearTimeRSS"]["peak"]["bytes"], 500)
        self.assertEqual([r["totals"][k] for k in ("games", "privateUpdates", "switches",
                                                   "cleanRounds", "reapedProcesses")],
                         [100, 50, 96, 100, 4])
        self.assertEqual([v["head"]["step"] for v in r["groups"].values()], [244, 244])
        self.assertEqual(r["rates"]["work"]["gamesPerHour"], 1200)
        self.assertEqual(r["rates"]["elapsed"]["updatesPerHour"], 450)

    def test_touching_edges_and_idle(self):
        s = four.sweep([[(1, 2)], [(2, 4)], [(1, 4)], [(1, 4)]], 0, 5)
        self.assertEqual(s["secondsByCount"], [2, 0, 0, 3, 0])
        self.assertIsNone(s["longestFull"])
        with self.assertRaisesRegex(ValueError, "play order"):
            four.sweep([[(1, 3), (2, 5)], [], [], []], 0, 7)

    def test_rss_no_stale_or_future_sample(self):
        rows = [[(1, 4), (3, 1)], [(1.25, 1)], [(1, 1)], [(1, 5)]]
        self.assertEqual(four.rss_join(rows, 0, 6)["peak"]["bytes"], 11)
        rows[1] = [(1.2501, 1)]
        self.assertIsNone(four.rss_join(rows, 0, 6)["peak"])
        self.assertIsNone(four.rss_join([[(1, 1)]]*4, 0, 1)["peak"])

    def test_pid_sample_and_birth(self):
        w = self.a["audit"]["workers"]["a"]
        s = dict(pid=11, birth=1101500000, ip=0, children=0, rssAt=103, rss=42, kind="live")
        o = dict(pid=11, birth=s["birth"], exit=0, waitPid=11, gone=True,
                 maxRSSBytes=200, samples=[s])
        self.assertEqual(four.samples_for(o, w, 1000), [(103, 42)])
        with self.assertRaisesRegex(ValueError, "birth/complete"):
            four.samples_for(o, w, 1002)
        with self.assertRaisesRegex(ValueError, "RSS owner.pid"):
            four.samples_for(dict(o, samples=[dict(s, pid=99)]), w, 1000)

    def test_pin_status_and_missing_data(self):
        for key, value in (("cap", 20), ("sourceStatus", "STOP"), ("deltaReceipts", 49),
                           ("switches", 47)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "incomplete group."+key):
                b = group("b", 2, 13)
                b["audit"][key] = value
                four.combine(self.a, b, 300, 400, True)
        self.b["audit"]["pairs"].pop(9)
        with self.assertRaisesRegex(ValueError, "pair count"):
            self.join()

    def test_chain_and_domain(self):
        for key in ("privateID", "pin"):
            b = dict(self.b, **{key: self.a[key]})
            with self.assertRaisesRegex(ValueError, "duplicate"):
                four.combine(self.a, b, 300, 400, True)
        b = group("a", 2, 13)
        b["pin"] = "b"*64
        b["audit"].update(request="b", receiptSHA256="b")
        with self.assertRaisesRegex(ValueError, "duplicate domain"):
            four.combine(self.a, b, 300, 400, True)
        self.b["audit"]["pairs"][0]["parent"]["model"] = "foreign"
        with self.assertRaisesRegex(ValueError, "private parent.model"):
            self.join()

    def test_reused_pid_and_cursor(self):
        self.b = group("b", 2, 12)
        with self.assertRaisesRegex(ValueError, "duplicate PID"):
            self.join()
        self.b = group("b", 2, 11)
        with self.assertRaisesRegex(ValueError, "overlapping reservations"):
            self.join()

    def test_wrong_game_or_cleanup(self):
        slot = self.b["audit"]["pairs"][10]["slots"]["b"]
        slot["game"] = "a-a-0"
        with self.assertRaisesRegex(ValueError, "duplicate game"):
            self.join()
        slot["live"] = 1
        with self.assertRaisesRegex(ValueError, "lane.live"):
            self.join()

    def test_bad_clocks(self):
        for work, elapsed, same in ((260, 300, True), (300, 299, True), (300, 400, False),
                                    (float("inf"), float("inf"), True)):
            with self.assertRaisesRegex(ValueError, "external work|clock not confirmed"):
                four.combine(self.a, self.b, work, elapsed, same)
        self.b["offset"] += 0.2
        with self.assertRaisesRegex(ValueError, "inconsistent complete clocks"):
            self.join()
        self.b = group("b", 260, 13)
        with self.assertRaisesRegex(ValueError, "no common window"):
            self.join()

    def test_limits(self):
        lim = dict(process=1500, total=2100, perPidSamples=12232, combinedSamples=24464)
        state = dict(started=20, deadline=2120, changed=2100)
        audit.limits25(dict(limits=lim), state)
        for k in lim:
            with self.assertRaisesRegex(ValueError, "25 limits."+k):
                audit.limits25(dict(limits=dict(lim, **{k: lim[k]-1})), state)
        obs = dict(began=0, reapedAt=1500, samples=range(12232))
        audit.observed25(obs)
        with self.assertRaisesRegex(ValueError, "sample budget"):
            audit.observed25(dict(obs, samples=range(12233)))
        with self.assertRaisesRegex(ValueError, "process budget"):
            audit.observed25(dict(obs, reapedAt=1500.1))

    def test_cli_never_print_partial_rates(self):
        args = ["A", "B", "--sha-a", "a"*64, "--sha-b", "b"*64,
                "--work-seconds", "300", "--elapsed-seconds", "400", "--same-clock"]
        for good in (True, False):
            if not good:
                self.b["audit"]["sourceStatus"] = "STOP"
            out, err = io.StringIO(), io.StringIO()
            with patch.object(four, "read_group", side_effect=[self.a, self.b]), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = four.main(args)
            if good:
                self.assertEqual((rc, json.loads(out.getvalue())["play"]["allFour_s"]), (0, 75))
            else:
                self.assertEqual((rc, out.getvalue(), json.loads(err.getvalue())["stage"]),
                                 (1, "", "joint"))


@unittest.skipUnless("--archives" in sys.argv, "pass --archives to read only 10/20")
class Archives(unittest.TestCase):
    def test_old_chain_only(self):
        root = Path.home() / "Library/Application Support/Deep-Diving-Armory/ResearchArchives"
        for cap, name, pin, frames, multi in (
            (10, "resident-ten-20261215-en7d77d8f392be.zip",
             "bdee361750ab9c7563ba5d236ef93f2c6497ef8a5f7208462706b7e12f02d685", 102750, 415),
            (20, "resident-twenty-20261215-en0aca3d333b42.zip",
             "b5d8b3cda95eea462b6642525c3075dac0ecc8e00501450eb44562940460213b", 186930, 801)):
            with self.subTest(cap=cap):
                g = four.read_group(root/name, pin, cap)
                summary, lanes, games = four.chain(g, cap)
                self.assertEqual(summary["totals"]["frames"], frames)
                self.assertEqual(summary["totals"]["multi"], multi)
                self.assertEqual(sum(map(len, lanes)), len(set(games)))
                self.assertEqual(len(games), 2*cap)
                self.assertEqual(summary["head"]["step"], 219+cap)
                with self.assertRaisesRegex(ValueError, "incomplete group.cap"):
                    four.chain(g)


if __name__ == "__main__":
    if "--archives" in sys.argv:
        sys.argv.remove("--archives")
    unittest.main()
