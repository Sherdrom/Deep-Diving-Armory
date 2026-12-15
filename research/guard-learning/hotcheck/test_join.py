"""No engine or locks outside the temporary fixture. Exercise the production packet barrier."""
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace as Box
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_review import parent, put
from review import encode, read, check_cold_join, check_clear_join
import broker


class Joined(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.hosts = []
        b = self.b = broker.Broker.__new__(broker.Broker)
        b.current, b.lease, b.pairs, b.loaded = 0, Box(check=lambda:None), [['a','b']], {}
        b.failure, b.condition, b.cp, b.t = None, threading.Condition(), parent(), self.root
        b.request = dict(groups=b.pairs)
        b.keys = {}
        for i,name in enumerate('ab'):
            game = 'g'+name
            b.keys[name] = dict(keys=[game])
            p,w = self.root/'output'/name,self.root/('unit-'+name)
            p.mkdir(parents=True)
            (w/'capture').mkdir(parents=True)
            sample = dict(pid=80+i,at=21,kind='live',exe=name)
            h = Box(p=p,w=w,name=name,pid=80+i,exe=name,jobs=[dict(episode=game)],
                    status=dict(pid=80+i,staged=None,samples=[sample],cold=177,stageSend=140))
            self.hosts.append(h)
            b.deliver(h,0)
            self.assertFalse((w/'packet0.json').exists())
        self.a, self.c = self.hosts
        self.now = 23.
        mock = patch.object(broker.time,'clock_gettime',lambda clock:self.now)
        mock.start()
        self.addCleanup(mock.stop)

    def ready(self,h,t,**overrides):
        rows = [dict(kind=k,game='',pid=h.pid,tick=0,mono=t) for k in ('boot','hook','hook','content','ready')]
        data = dict(peer=None,started=False,steam=False,clients=0,errors=[])
        rows[-1]['data'] = dict(data, **overrides)
        (h.w/'capture/events.jsonl').write_bytes(b''.join(map(encode,rows)))

    def joined(self):
        self.ready(self.a,22.)
        self.assertFalse(self.b.start_ready(self.a))
        self.now += 77
        self.assertFalse(self.b.start_ready(self.a))
        self.assertFalse(self.b.start_ready(self.c))
        self.assertFalse((self.a.w/'packet0.json').exists())
        self.ready(self.c,99.)
        for h in (self.c,self.a):
            self.assertTrue(self.b.start_ready(h))
            self.assertTrue(self.b.start_ready(h))
            packet = h.w/'packet0.json'
            self.assertEqual(read(packet),read(h.p/'packet0.json'))
            obs = dict(h.status,staged=140)
            put(h.p/'observed.json', obs)
            data = dict(index=0,packet=broker.hot.key(read(packet)))
            binding = dict(pid=h.pid,kind='binding',mono=101.,data=data)
            (h.p/'capture').mkdir()
            (h.p/'capture/events.jsonl').write_bytes((h.w/'capture/events.jsonl').read_bytes()+encode(binding))

    def test_77_second_startup_skew(self):
        self.joined()
        check_cold_join(self.root)
        path = self.a.p/'cold-join.json'
        proof = read(path)
        for bad in [dict(at=98.),dict(at=102.),dict(sample=0),dict(packet='bad'),dict(workers={})]:
            put(path,dict(proof,**bad))
            with self.assertRaises(ValueError):
                check_cold_join(self.root)

    def after_stage(self):
        self.joined()
        self.b.request['cap'] = 2
        self.b.cleared = {}
        self.now = 161.
        for h in self.hosts:
            h.status.update(nonce='test'+h.name, hard=580., staged=140.)
            h.status['samples'].append(dict(pid=h.pid,kind='live',exe=h.exe,at=160.))
            put(h.p/'observed.json',h.status)
            put(h.p/'jobs.json',h.jobs)

    def settled(self, h, t):
        stamp = broker.queue.digest(f"{h.pid}:{h.status['nonce']}:{h.jobs[0]['episode']}".encode())
        (h.w/'pair.ready').write_text(stamp)
        row = dict(pid=h.pid, game=h.jobs[0]['episode'], kind='retention', mono=t, data=dict(index=0))
        with (h.w/'capture/events.jsonl').open('ab') as f:
            f.write(encode(row))

    def test_slow_peer_and_independent_review(self):
        self.after_stage()
        self.settled(self.a,160.)
        self.assertFalse(self.b.clear_ready(self.a,self.a.w))
        self.now = 247.
        for h in self.hosts:
            self.assertFalse(self.b.clear_ready(h,h.w))
            self.assertFalse((h.w/'pair.open').exists())
        self.settled(self.c,246.)
        for h in (self.c, self.a):
            self.assertTrue(self.b.clear_ready(h,h.w))
            self.assertEqual(read(h.w/'pair.open'),(h.w/'pair.ready').read_text())
            self.assertFalse((h.w/'gate0.ack').exists())
            self.assertFalse((h.w/'packet1.json').exists())
            end = dict(pid=h.pid,game=h.jobs[0]['episode'],kind='round_end',mono=248.,data=dict(index=0))
            (h.p/'capture/events.jsonl').write_bytes((h.w/'capture/events.jsonl').read_bytes()+encode(end))
        check_clear_join(self.root)
        log = self.a.p/'clear-join.json'
        proof = read(log)
        for bad in [dict(at=245.),dict(at=249.),dict(sample=False),dict(workers={})]:
            put(log,dict(proof,**bad))
            with self.assertRaises(ValueError):
                check_clear_join(self.root)

    def test_pair_clock_and_cancel(self):
        self.after_stage()
        self.settled(self.a,160.)
        self.assertFalse(self.b.clear_ready(self.a,self.a.w))
        self.now = 280.
        self.settled(self.c,279.)
        with self.assertRaisesRegex(ValueError,'cleanup timeout'):
            self.b.clear_ready(self.c,self.c.w)
        self.b.abort(ValueError('peer stopped'))
        with self.assertRaisesRegex(ValueError,'cancelled'):
            self.b.clear_ready(self.a,self.a.w)
        self.assertFalse(any((h.w/'pair.open').exists() for h in self.hosts))

    def test_preoffer_marker(self):
        self.after_stage()
        self.settled(self.a,160.)
        put(self.a.w/'gate0.ready',{})
        with self.assertRaisesRegex(ValueError,'early pair'):
            self.b.clear_ready(self.a,self.a.w)
        self.settled(self.c,160.)
        self.c.status['nonce'] = self.a.status['nonce']
        with self.assertRaisesRegex(ValueError,'marker identity'):
            self.b.clear_ready(self.c,self.c.w)

    def test_changing_ready_prefix(self):
        self.ready(self.a,19.)
        self.assertFalse(self.b.start_ready(self.a))
        self.ready(self.a,20.)
        with self.assertRaisesRegex(ValueError,'prefix changed'):
            self.b.start_ready(self.a)

    def test_cold_cutoff_and_abort(self):
        self.ready(self.a,22.)
        self.now=177.
        with self.assertRaisesRegex(ValueError,'deadline'):
            self.b.start_ready(self.a)
        self.now=30.
        self.b.abort(ValueError('cancel'))
        with self.assertRaisesRegex(ValueError,'cancelled'):
            self.b.start_ready(self.a)
        self.assertFalse((self.a.w/'packet0.json').exists())

    def test_foreign_and_early(self):
        self.ready(self.a,22.,clients=1)
        with self.assertRaisesRegex(ValueError,'offline condition'):
            self.b.start_ready(self.a)
        self.ready(self.a,22.)
        self.a.status['pid']+=5
        with self.assertRaisesRegex(ValueError,'identity'):
            self.b.start_ready(self.a)
        put(self.a.w/'packet0.json', {})
        with self.assertRaisesRegex(ValueError,'premature packet'):
            self.b.start_ready(self.a)

    def test_swap_packet(self):
        for h in self.hosts:
            self.ready(h,22.)
        self.assertFalse(self.b.start_ready(self.a))
        put(self.c.p/'packet0.json',read(self.a.p/'packet0.json'))
        with self.assertRaisesRegex(ValueError,'changed cold packet'):
            self.b.start_ready(self.c)
        self.assertFalse((self.c.w/'packet0.json').exists())


if __name__=='__main__':
    unittest.main()
