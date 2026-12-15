"""All process launch points in these tests are synthetic; no real registry is used."""
from contextlib import nullcontext
from io import BytesIO
from pathlib import Path
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coordinator as c
import guardcheck
import trial
from limits import (MAX_RSS, MIN_DISK, MIN_PHYSICAL, Samples, decide, encode, pin,
                    pressure_guard, read, sha, unique_workers, write)


def resource(i, pid, t, previous, seq, rss=500, retired=False):
    return dict(kind='guard', data=dict(seq=seq, scope='wave-a-b', previous=previous, at=t,
        injected=None, hit=[], errors={}, ordinal=i, pid=pid, one=rss,
        site='wait4.peak' if retired else 'host.account'))


def streams():
    prev = '0'*64
    for n, i in enumerate([0,1,0,1], 1):
        x = resource(i,100+i,n,prev,n,retired=n>=3)
        prev = sha(encode(x['data']))
        yield x


def host(level=1):
    return dict(physical=MIN_PHYSICAL,disk=MIN_DISK,pressure=level)


def lane(folder, ix):
    name = 'en'+format(ix,'012x')
    root = folder/('w'+str(ix))/name
    root.mkdir(mode=0o700,parents=True)
    return dict(run=name, root=str(root), code='e'*64, domain=name, cursor=2**23*ix,
                request='a'+name, fork='b'+name, study='c'+name,
                keys=[name+'-'+str(j) for j in range(50)])


class TestQuad(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.registry = self.root/'test-registry'
        self.registry.mkdir(mode=0o700)
        self.items = [lane(self.root,i) for i in [1,2]]
        self.plan = dict(controllers=self.items)
        self.tag = sha(encode(self.plan))

    def credentials(self):
        pins = []
        for n, x in enumerate(self.items):
            g = self.registry/(x['run']+'.json')
            write(g,dict(schema='endurance-approval/1',request=x['request'],study=x['study'],
                  run=x['run'],parent=c.PARENT,fork=x['fork'],engineStarts=2,cap=25,games=50,
                  delay=4,retries=0,privateUpdates=25,process=1500,total=2100,officialUpdates=0,
                  training=False,expires=3000))
            pins.append(pin(g))
            write(self.registry/(x['run']+'.quad.json'),
                  dict(schema='endurance-pair/1',run=x['run'],request=x['request'],approval=pins[-1],
                       peer=self.items[1-n]['run'],quad=self.tag))
        return pins

    def test_disjoint(self):
        c.disjoint(self.items)
        a,b = self.items
        for k in a:
            with self.subTest(k=k), self.assertRaises(ValueError):
                c.disjoint([a,dict(b,**{k:a[k] if k!='code' else 'wrong'})])
        with self.assertRaises(ValueError):
            c.disjoint([a,dict(b,cursor=a['cursor']+2**23-1)])

    def test_approval(self):
        hashes = self.credentials()
        def verify(t=1):
            return c.validate_grants(self.plan,self.tag,hashes,self.registry,t)
        self.assertEqual(len(verify()),2)
        with self.assertRaisesRegex(ValueError, 'expiry'):
            verify(900)
        for suffix in ['.spent.json','.revoked']:
            f = self.registry/(self.items[0]['run']+suffix)
            f.touch()
            with self.assertRaisesRegex(ValueError, 'revoked'):
                verify()
            f.unlink()
        g = self.registry/(self.items[0]['run']+'.quad.json')
        g.chmod(0o644)
        with self.assertRaisesRegex(ValueError, 'private'):
            verify()
        g.chmod(0o600)
        g.write_bytes(encode(dict(read(g),peer=self.items[0]['run'])))
        with self.assertRaisesRegex(ValueError, 'pair proof'):
            verify()

    def test_pressure(self):
        m = pressure_guard()
        for t,level,tick,bad in [(0,2,'dispatch',False),(1,4,'watch',False),
                                 (5.999,4,'watch',False),(6,4,'watch',True),
                                 (7,1,'watch',False),(8,4,'dispatch',True),(9,0,'watch',True)]:
            self.assertEqual(bool(decide(m,tick,t,host(level),MAX_RSS)[1]),bad)
        self.assertEqual(decide(m,'watch',10,dict(host(),disk=0),MAX_RSS+1)[1],['disk','rss'])

    def test_tail(self):
        path = self.root/'ledger'
        a,b,d,e = list(streams())
        path.write_bytes(encode(a)+encode(b)[:20])
        s = Samples()
        s.tail(path)
        self.assertEqual(s.seq,1)
        self.assertFalse(s.ready(1,5))
        with path.open('ab') as f:
            f.write(encode(b)[20:])
        s.tail(path)
        self.assertEqual(s.amount(),1000)
        self.assertFalse(s.ready(2,5.9))
        self.assertFalse(s.ready(2,6))
        s.latest = {0:(500,5.9),1:(500,5.8)}
        self.assertTrue(c.joinable({'at':2,'pid':101},s,6))
        self.assertFalse(c.joinable({'at':2,'pid':222},s,6))
        with self.assertRaisesRegex(ValueError,'duplicate'):
            unique_workers([s,s])
        with path.open('ab') as f:
            f.write(encode(d)+encode(e))
        s.tail(path,True)
        self.assertEqual(s.amount(),0)
        self.assertEqual(len(s.peaks),2)
        path.write_bytes(b'')
        with self.assertRaisesRegex(ValueError,'truncated'):
            s.tail(path)

    def test_lane_refusal(self):
        a,b,*_ = streams()
        for k,x in [('hit',['rss']),('seq',3),('pid',100),('one',0),('previous','0'*64),
                    ('errors',{'disk':'missing'}),('at',0),('injected',True)]:
            s = Samples()
            s.accept(a)
            with self.subTest(k=k), self.assertRaises(ValueError):
                s.accept(dict(b,data=dict(b['data'],**{k:x})))

    def test_one_controller_fails_before_peer(self):
        hashes = self.credentials()
        write(self.root/'quad.json', self.plan)
        class Failed:
            pid,returncode = 777,1
            def poll(self): return 1
            def wait(self,timeout): return 1
        with patch.object(c,'REGISTRY',self.registry),patch.object(c,'registry_lock',nullcontext), \
             patch.object(c,'plan',return_value=self.plan),patch.object(c.time,'time',return_value=10), \
             patch.object(c,'sample',return_value=host()),patch.object(c.signal,'signal'), \
             patch.object(c,'launch',return_value=Failed()) as spawn:
            with self.assertRaisesRegex(ValueError,'controller exit'):
                c.run(self.root,self.tag,hashes)
            self.assertEqual(spawn.call_count,1)
            self.assertEqual(read(self.root/'recovery.json')['codes'],[1])
            self.assertTrue(all((Path(x['root'])/'revoked').exists() for x in self.items))
            with self.assertRaisesRegex(ValueError,'revoked'):
                c.run(self.root,self.tag,hashes)
            self.assertEqual(spawn.call_count,1)

    def test_phase_order(self):
        with self.assertRaisesRegex(ValueError,'order'):
            trial.phase(self.root,'execute',[])

    def test_two_groups_one_window(self):
        hashes = self.credentials()
        write(self.root/'quad.json', self.plan)
        pub = self.root/'published'
        pub.write_bytes(b'unchanged')
        clock, seen = [100.], []

        class Controller:
            returncode = None
            offset = 0
            prev = '0'*64
            def __init__(self, n, root):
                self.n, self.t, self.pid = n, root, 800+n
                (root/'wave-a-b').mkdir()
                (root/'output/b').mkdir(parents=True)
                write(root/'output/b/created.json',dict(at=clock[0],pid=101+2*n))

            def poll(self):
                if self.returncode is not None:
                    return self.returncode
                end = len(seen)==2 and clock[0]-seen[1] >= 2
                with (self.t/'wave-a-b/resources.jsonl').open('ab') as f:
                    for i in (0,1):
                        self.offset += 1
                        value=resource(i,100+2*self.n+i,clock[0],self.prev,self.offset,retired=end)
                        self.prev=sha(encode(value['data']))
                        f.write(encode(value))
                if end:
                    write(self.t/'complete.json', {})
                    self.returncode=0
                return self.returncode

            def wait(self,timeout):
                return self.returncode

        def spawn(path, name, lane, approval):
            n = len(seen)
            seen.append(clock[0])
            self.assertEqual((name,approval), (c.DATA[n],hashes[n]))
            t = Path(lane['root'])
            for p in (t/'claim.json',self.registry/(t.name+'.spent.json')):
                write(p,dict(approval=approval))
            return Controller(n,t)

        with patch.object(c,'REGISTRY',self.registry),patch.object(c,'registry_lock',nullcontext), \
             patch.object(c,'plan',return_value=self.plan),patch.object(c.time,'time',return_value=10), \
             patch.object(c,'sample',return_value=host()),patch.object(c.signal,'signal'), \
             patch.object(c,'PUBLIC_FILE',pub),patch.object(c,'PUBLICATION',pin(pub)), \
             patch.object(c,'now',side_effect=lambda:clock[0]), \
             patch.object(c.time,'sleep',side_effect=lambda d:clock.__setitem__(0,clock[0]+0.5)), \
             patch.object(c,'launch',side_effect=spawn):
            c.run(self.root,self.tag,hashes)
        self.assertEqual(seen,[100,104])
        end=read(self.root/'complete.json')
        self.assertEqual(end['peak'],2000)
        self.assertGreater(end['allFour'],0)

        log = (self.root/'host.jsonl').read_bytes()
        launches = [read(self.root/(name+'.launch.json')) for name in c.DATA]
        def replay(payload=log, dispatches=launches, tail=b''):
            pairs = []
            for i, lane in enumerate(self.items):
                data = (Path(lane['root'])/'wave-a-b/resources.jsonl').read_bytes()
                workers = [dict(at=seen[i],pid=100+2*i+j) for j in (0,1)]
                pairs.append((workers, BytesIO(data+tail)))
            return guardcheck.walk(BytesIO(payload),pairs,dispatches,end)

        self.assertEqual(replay()['workers'],[100,101,102,103])
        with self.assertRaisesRegex(ValueError, 'unconsumed'):
            replay(tail=b'{}\n')
        with self.assertRaisesRegex(ValueError, 'dispatch linkage'):
            replay(dispatches=[launches[0],dict(launches[1],at=102)])
        for change, msg in ((dict(rss=10),'resource decision'),
                            (dict(positions=[0,1]),'log position'),
                            (dict(previous='1'*64),'host chain'),
                            (dict(site='watch'),'stagger rule')):
            with self.subTest(change=change),self.assertRaisesRegex(ValueError,msg):
                first,rest = log.split(b'\n',1)
                replay(encode(dict(json.loads(first),**change))+rest)


if __name__ == '__main__':
    os.umask(0o077)
    unittest.main()
