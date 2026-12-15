"""One-at-a-time damage to the previous gate, current suffix and offline proofs."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rehearse


def change(path, key, value):
    from contract import read, encode
    data = read(path)
    data[key] = value
    path.write_bytes(encode(data))


def flip(path):
    with path.open('r+b') as f:
        first = f.read(1)
        f.seek(0)
        f.write(bytes([first[0] ^ 1]))


class DeltaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = rehearse.unpack(Path(cls.tmp.name).resolve())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def staged(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        s = rehearse.Stream(self.root, Path(t.name).resolve(), 'a')
        s.emit()
        s.advance()
        s.emit()
        return s

    def reject(self, s, reason):
        with self.assertRaisesRegex(ValueError, reason):
            s.advance()
        self.assertEqual(len(s.host.admitted), 1)
        self.assertEqual(len(s.host.delta.accepted), 1)
        with self.assertRaisesRegex(ValueError,'stale delta'):
            s.host.delta.snapshot(s.host.admitted)

    def test_prior(self):
        for name in ('packet0.json','decision0.json','freeze.json','gate0.ready','trace0.json',
                     'manifest.json','jobs.json','prefix0.json'):
            with self.subTest(file=name):
                s = self.staged()
                flip(s.p/name)
                self.reject(s, 'changed gate input')
        s = self.staged()
        s.host.admitted[0]['guard']['heap'] = 1
        self.reject(s,'accepted decision changed')

    def test_files(self):
        for tape,host,why in [('starts',False,'native'),('events',False,'native'),('runtime',True,'host')]:
            with self.subTest(tape=tape):
                s = self.staged()
                flip((s.p/'capture' if host else s.raw)/(tape+'.jsonl'))
                self.reject(s, why+' prefix rewrite')
        s = self.staged()
        (s.raw/'events.jsonl').write_bytes(b'')
        self.reject(s,'truncated capture')
        s = self.staged()
        (s.raw/'actions.jsonl').unlink()
        self.reject(s,'changed native file set')
        s = self.staged()
        (s.raw/(s.jobs[2]['episode']+'.registration')).touch()
        self.reject(s,'changed native file set')
        s = self.staged()
        f = s.raw/'switches.jsonl'
        f.unlink()
        f.symlink_to(s.orig/'capture'/f.name)
        self.reject(s,'linked or non-regular')

    def test_suffix_bytes(self):
        for extra,why in [(b'{"key":{"x":0,"x":1}}\n','duplicate key'), (b'{','torn suffix')]:
            s = self.staged()
            with (s.raw/'runtime.jsonl').open('ab') as f:
                f.write(extra)
            self.reject(s,why)
        s = self.staged()
        with (s.raw/'starts.jsonl').open('ab') as f:
            f.write(b'{}\n')
        self.reject(s,'sidecar starts')

    def test_inter_round(self):
        from contract import encode, read, pin
        # Repair the outer digest so that the semantic tests cannot pass by
        # merely noticing a different byte count or prefix hash.
        for pos,field,value,why in [
            (0,'offer','0'*64,'unbound acknowledgement'),
            (0,'seconds',25,'unbound acknowledgement'),
            (2,'old',[True]+[False]*5,'revived witness'),
            (6,'old',[False,True]+[False]*4,'stale entity'),
        ]:
            with self.subTest(pos=pos,field=field):
                s = self.staged()
                f = s.raw/'events.jsonl'
                parts = f.read_bytes().splitlines(True)
                i = read(s.p/'prefix0.json')['total'] + pos
                row = json.loads(parts[i])
                row['data'][field] = value
                parts[i] = encode(row)
                f.write_bytes(b''.join(parts))
                change(s.p/'gate1.ready','events',pin(f))
                self.reject(s,why)

    def test_current(self):
        s = self.staged()
        change(s.p/'gate1.ready','nonce','0'*64)
        self.reject(s,'prefix owner')
        s = self.staged()
        change(s.p/'packet1.json','domain','wrong')
        self.reject(s,'deployment')
        import hot
        from contract import read
        with self.assertRaisesRegex(ValueError,'wrong packet'):
            hot.snapshot(s.p,read(s.p/'plan.json')['jobs'][1])

    def test_numbers(self):
        from contract import read, encode
        from cold import Prefixes
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            d = p/'capture'
            d.mkdir()
            for i in range(20):
                proof = {}
                row = {'total':i+1, 'delta':proof}
                for tape,n in [('events',1),('runtime',2)]:
                    file = d/(tape+'.jsonl')
                    block = encode({'round':i})*n
                    with file.open('ab') as stream:
                        start = stream.tell()
                        stream.write(block)
                    row[tape] = hashlib.sha256(file.read_bytes()).hexdigest()
                    proof[tape] = dict(first=i*n,rows=n,start=start,end=start+len(block))
                (p/f'prefix{i}.json').write_bytes(encode(row))
            prefixes = Prefixes(d)
            for i in range(20):
                prefixes.until(i,i+1,2*(i+1))
            for field in ('first','end','rows','start','digest'):
                file = p/'prefix10.json'
                old = file.read_bytes()
                a = read(file)
                if field == 'digest':
                    a['runtime'] = 'f'*64
                else:
                    a['delta']['runtime'][field] += 1
                file.write_bytes(encode(a))
                prefixes = Prefixes(d)
                for i in range(10):
                    prefixes.until(i,i+1,2*(i+1))
                with self.assertRaisesRegex(ValueError,'unverified'):
                    prefixes.until(10,11,22)
                file.write_bytes(old)


if __name__ == '__main__':
    unittest.main()
