"""Offline staged gate rehearsal against the pinned two-worker, eight-game archive."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import project_delta

LIB = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
SOURCE = LIB/'resident-four-20261215-lw133b9a545cfa.zip'
DIGEST = '8704c497fd9d7c8f1a42e04b0b20b46c0f8295e82b4f9e75bd7a4fdff692ef01'


def require(value, label):
    if not value:
        raise ValueError(label)


def unpack(t, baseline=False):
    require(hashlib.sha256(SOURCE.read_bytes()).hexdigest() == DIGEST, 'fixture archive')
    with zipfile.ZipFile(SOURCE) as z:
        z.extractall(t)
    root = t/'evidence/run'
    src = root/'pending/source'
    # No commands from the modified tree are executed. Import only the readers
    # and the class which owns the gates, never the boot or signing entry point.
    shutil.copytree(src, t/'candidate')
    if not baseline:
        project_delta.install(t/'candidate')
    sys.path.insert(0,str(t/'candidate'))
    return root


class Stream:
    def __init__(self, pristine, scratch, slot, baseline=False):
        from contract import read
        import control, run, judge107
        self.baseline = baseline
        self.orig = pristine/'output'/slot
        self.w = scratch/('unit-'+slot)
        self.raw = self.w/'capture'
        self.raw.mkdir(parents=True)
        self.p = scratch/'output'/slot
        self.p.mkdir(parents=True)
        d = scratch/'pending'
        d.mkdir(exist_ok=True)
        shutil.copyfile(pristine/'pending/build.json',d/'build.json')
        for x in self.orig.iterdir():
            if x.name == 'capture' or x.name.startswith(('decision','trace','prefix')):
                continue
            (shutil.copytree if x.is_dir() else shutil.copyfile)(x, self.p/x.name)
        self.i = 0
        self.jobs = read(self.orig/'jobs.json')
        shutil.copyfile(self.orig/'jobs.json',self.w/'jobs.json')
        self.status = read(self.orig/'observed.json')
        self.files = {k: iter((self.orig/'capture'/(k+'.jsonl')).read_bytes().splitlines(True))
                      for k in ('events','runtime',*judge107.CHANNELS)}
        case = run.guarded(control)
        h = self.host = case.__new__(case)
        h.p,h.w,h.t,h.d,h.test = self.p,self.w,scratch,d,False
        h.admitted = []
        if not baseline:
            import delta
            h.delta=delta.Progress(h.w,h.p)
        h.game = self.jobs[0]['episode']
        h.z = read(h.p/'freeze.json')
        h.exe,h.pid = h.z['exe'],self.status['pid']
        h.check = lambda site: dict(site=site, hit=[], raw=dict(pressure=1,
                                    physical=16*2**30,disk=40*2**30))

    def emit(self):
        from contract import read
        i, data = self.i, {}
        if i == len(self.jobs):
            data['events'] = b''.join(self.files['events'])
        else:
            name = self.jobs[i]['episode']+'.registration'
            shutil.copyfile(self.orig/'capture'/name,self.raw/name)
            for tape,label,stop in (('events','kind','round_end'),('runtime','channel','positions')):
                for line in self.files[tape]:
                    data.setdefault(tape,bytearray()).extend(line)
                    kind = json.loads(line)[label]
                    if tape=='runtime' and kind in self.files and kind not in ('events','runtime'):
                        data.setdefault(kind,bytearray()).extend(next(self.files[kind]))
                    if kind == stop:
                        break
            require(read(self.orig/f'gate{i}.ready')['index'] == i,'test gate')
        for k,buf in data.items():
            with (self.raw/(k+'.jsonl')).open('ab') as f:
                f.write(buf)

    def advance(self):
        from contract import read, need
        h, i = self.host,self.i
        complete = i == len(self.jobs)
        s = self.status['samples'][-1].copy()
        def sample():
            return s.copy()
        import control
        if self.baseline:
            control.mirror(self.w,self.p)
        else:
            h.delta.snapshot(h.admitted)
        h.admitted = h.verify(self.status,sample,complete)
        if not complete:
            for k in ('decision','trace'):
                name = f'{k}{i}.json'
                need((self.orig/name).read_bytes() == (self.p/name).read_bytes(),'legacy '+name)
            name = f'prefix{i}.json'
            q = read(self.p/name)
            if not self.baseline:
                q.pop('delta')
            need(q == read(self.orig/name),'legacy prefix')
        else:
            result = read(self.orig/'result.json')
            import verify115
            tail = verify115.tail if self.baseline else h.delta.tail
            need(tail(self.raw,h.game,h.pid,False)==result['handoff']['tail'],'legacy final digest')
            need(all(next(stream, None) is None for stream in self.files.values()),'unread tape')
        self.i += 1

    def finish(self):
        from contract import read, encode
        import evidence, audit
        require(self.i == 1+len(self.jobs),'missing gate')
        for name in ('resources.jsonl','ledger.json'):
            d = self.host.t/'wave-a-b'
            d.mkdir(exist_ok=True)
            shutil.copyfile(self.orig.parent.parent/'wave-a-b'/name,d/name)
        shutil.copyfile(self.orig.parent.parent/'pending/request.json',self.host.t/'pending/request.json')
        actual = evidence.outcome(self.p,read(self.host.d/'build.json'),False,None)
        require(encode(actual) == (self.orig/'result.json').read_bytes(),'cold replay')
        expected = read(self.orig.parent.parent/'wave-a-b/signed.json')['members']['ab'.index(self.p.name)]
        require(encode(audit.worker(self.p,self.host.d)) == encode(expected),'worker receipt')


def run(t, baseline):
    root = unpack(t,baseline)
    import review_long, measure, journal
    from contract import read
    working = t/'check'
    both = [Stream(root,working,name,baseline) for name in ('a','b')]
    elapsed = {'a': [],'b': []}
    results = {}
    for s in both:
        name = s.p.name
        for i in range(len(s.jobs)+1):
            s.emit()
            a=time.perf_counter()
            s.advance()
            elapsed[name].append(time.perf_counter()-a)
        a=time.perf_counter()
        s.finish()
        results[name]=time.perf_counter()-a
    a=time.perf_counter()
    phases = {'a':[], 'b':[]}
    if baseline:
        for i in range(4):
            review_long.check_clear_join(working,i)
        for s in both:
            phases[s.p.name] = journal.rows(s.p/'capture/events.jsonl')
    else:
        import cold
        joins={name:cold.joins(working/'output'/name,phases[name]) for name in phases}
        for i in range(4):
            review_long.check_clear_join(working,i,joins)
        require(all(next(stream,None) is None for stream in joins.values()),'extra join')
    for s,ref in zip(both,read(root.parent/'receipt.json')['measurements']['workers']):
        decisions = read(s.orig/'result.json')['decisions']
        require(measure.timeline(s.p,phases[s.p.name],decisions)==ref, 'phase table')
    joined=time.perf_counter()-a
    print(json.dumps(dict(reader='original' if baseline else 'delta', python=sys.version.split()[0],
                          archive=DIGEST, decisions=8,traces=8,joins=8,tails=2,workers=2,
                          gateSeconds=elapsed, receiptSeconds=results, joinSeconds=joined,
                          sumSeconds=sum(map(sum,elapsed.values())) + sum(results.values()) + joined)))


if __name__ == '__main__':
    require(sys.argv[1:] in ([],['--original']),'usage: rehearse.py [--original]')
    with tempfile.TemporaryDirectory(prefix='gate-rehearsal-') as t:
        run(Path(t).resolve(), '--original' in sys.argv)
