"""Checked deltas over long_wave. Never modify the source template or the original app."""
import hashlib
import importlib.util
from pathlib import Path
import subprocess
from types import ModuleType

HERE = Path(__file__).resolve().parent
OLD = HERE.parent/'long_wave'
BASE = '153959d66cc8ceeaab162dbcaa4757fd7c88ab4f51383f00b90a512e36ac46d2'
TAP = '42b00532054aecb44305ebb6be10eafc6be1cce10d04b7c4a96bc58368ba88ce'


def sha(p):
    result = hashlib.sha256()
    with p.open('rb') as f:
        for part in iter(lambda: f.read(1 << 20), b''):
            result.update(part)
    return result.hexdigest()


def load_old():
    import json
    names = ('upstream.json','wave.py','gate.py','measure.py','verify.py','project_long.py')
    table = {k:sha(OLD/k) for k in names}
    payload = (json.dumps(table,sort_keys=True,separators=(',',':'))+'\n').encode()
    if (any((OLD/k).is_symlink() for k in names) or hashlib.sha256(payload).hexdigest()!=BASE or
            sha(HERE.parent/'duties/training/RuntimeTap.cs.in')!=TAP):
        raise ValueError('unreviewed upstream')
    spec = importlib.util.spec_from_file_location('original_wave',OLD/'wave.py')
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    old.base.need(old.key(old.SOURCE)==BASE,'builder drift')
    return old


old = load_old()
h, need, key, once = old.h, old.need, old.key, old.base.once
SCHEMA = 'endurance/1'
SCOPE = 'isolated-endurance'
# process wall, outer wall, clang -arch x86_64 host (only the HARD ceiling changes)
TIERS = {
    5: (600,900,'6e837e799404788f3d470df9e3739c45ca7482614bec008cdc16a321d6c20888'),
    10: (900,1350,'40f3c577b863768cb021712cf6fb85660a9b70f0e1832e279157fcbec04f9479'),
    20: (1500,2100,'897d473c47dff4af1b19d11ab8977136454f5622da7cd8e8a3bfab05b8a03eab'),
}
TIERS[25] = TIERS[20]
NORMAL = '7f8584d9f816a880dd8d8201d115e32560ceb6307a91951b381251292c5ee335'
HOST_SOURCE = 'c3b0716fa784520cbcf7c012977b0af359d56715a16829065b7e936da83acd3e'
GRANT = 'endurance-approval/1'

# Installed only in the 25-pair lease. The outer coordinator checks the two-way
# relation and owns the registry lock. One sealed launcher owns one private root.
PAIR_CHECK = '''
_pairs = {}


def pair_bytes(path):
    import stat
    def identity(st):
        require(stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode)==0o600
                and st.st_uid==os.getuid() and st.st_nlink==1, 'unsafe pair file')
        return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns

    try:
        before = identity(path.lstat())
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            require(identity(os.fstat(fd))==before, 'replaced pair file')
            raw = f.read(1025)
            require(len(raw)<=1024 and identity(os.fstat(fd))==before==identity(path.lstat()),
                    'changed pair file')
    except OSError as exc:
        raise ValueError('missing or unreadable pair file') from exc
    return raw


def check_pair(t, pin, approval):
    import json
    raw = pair_bytes(REGISTRY/(t.name+'.quad.json'))
    pair = json.loads(raw)
    require(type(pair) is dict, 'pair record')
    peer, quad = pair.get('peer'), pair.get('quad')
    require(re.fullmatch('en[0-9a-f]{12}', t.name) and type(peer) is str and
            re.fullmatch('en[0-9a-f]{12}', peer) and peer!=t.name and
            type(quad) is str and re.fullmatch('[0-9a-f]{64}', quad) and
            raw==encode(dict(schema='endurance-pair/1', run=t.name, request=pin,
                             approval=approval, peer=peer, quad=quad)), 'pair binding')
    seal = digest(raw)
    require(_pairs.setdefault(t.name, seal)==seal, 'pair changed during run')


'''


def edits(text,*changes):
    for a,b,*n in changes:
        need(text.count(a)==(n or [1])[0],'anchor drift '+a[:80])
        text = text.replace(a,b)
    return text


def amend(p,*changes):
    p.write_text(edits(p.read_text(),*changes))


def derive(fn, changes, **bindings):
    f = h.derive(fn,changes)
    f.__globals__.update(bindings)
    return f


def load_delta():
    path = HERE.parent/'prefix_delta/project_delta.py'
    need(path.is_file() and not path.is_symlink(), 'missing incremental reader')
    spec = importlib.util.spec_from_file_location('project_delta',path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


delta = load_delta()


def after_project(source: Path, cap: int):
    """Install identical gate and cold readers on both sides of the source comparison."""
    need(cap in TIERS, 'unknown gate count')
    delta.install(source)
    amend(source/'delta.py', ("'fault' not in names", "not {'fault','life_identity_fault'}.intersection(names)"))
    amend(source/'audit122.py', ("'fault' not in kinds",
          "not {'fault','life_identity_fault'}.intersection(kinds)", 2))


def verifier():
    return once((OLD/'verify.py').read_text(),"'long-wave/1'",repr(SCHEMA))


class Projection:
    def __init__(self, cap):
        need(type(cap) is int and cap in TIERS,'allowed capacity: 25, 20, 10 or 5')
        self.cap = cap
        p,total,self.host = TIERS[cap]
        self.process, self.total = p,total
        # Normal polls every .16s, broker polls every .15s. Include wakeups,
        # two admission samples per pair and the final ownership sample.
        self.samples = 8*p+8*cap+32
        self.limits = dict(process=p,total=total,watch=p-35,perPidSamples=self.samples,
                           combinedSamples=2*self.samples,host=self.host)
        self.lease = self.gate_source()
        self.gate = ModuleType('endurance_lease')
        exec(compile(self.lease,'frozen-lease','exec'),vars(self.gate))

    def approval_fields(self):
        return ('engineStarts=2, cap=4, games=8, delay=4, retries=0, privateUpdates=4,',
                f'engineStarts=2, cap={self.cap}, games={2*self.cap}, delay=4, retries=0, '
                f'privateUpdates={self.cap}, process={self.process}, total={self.total},')

    def gate_source(self):
        n = self.cap
        source = edits((OLD/'gate.py').read_text(),
            ('dda-long-wave-approvals','dda-endurance-approvals'),
            ("'isolated-long-wave'",repr(SCOPE)),("'long-wave/1'",repr(SCHEMA)),
            ("'long-wave/1/'","'endurance/1/'"),("'lw[0-9a-f]", "'en[0-9a-f]"),
            ('long-wave-study/1','endurance-study/1'),('long-wave-claim/1','endurance-claim/1'),
            ('long-wave-approval/1',GRANT),('cursor=2**52 +','cursor=2**52 + 2**51 +'),
            ('groups=GROUPS, cap=4, games=8,',f'groups=GROUPS, cap={n}, games={2*n}, limits={self.limits!r},'),
            self.approval_fields(), ('privateUpdates=4,\n',f'privateUpdates={n},\n'),
            ('waves.launch(t, v, pin, base)','waves.launch(t, v, pin, base, begin)'),
            ("        save(t/'complete.json',", f"""        end = time.clock_gettime(time.CLOCK_MONOTONIC)
        require(begin < end < begin + {self.total}, 'total cutoff')
        save(t/'complete.json',"""),
            ('end=time.clock_gettime(time.CLOCK_MONOTONIC)))','end=end))'),
            ("v['cap'] == 4",f"v['cap'] == {n}"),("v['privateUpdates'] == 4",f"v['privateUpdates'] == {n}"),
            ('range(4)',f'range({n})'),('0 <= i < 4',f'0 <= i < {n}'),
            ("    return plan\n\n\ndef check_grant", """    b = read(p/'build.json', v['files']['build.json'])
    proof = read(p/'host.json', v['files']['host.json'])
    require(plan['limits']['host']==b['host']==proof['host']==read(p/'engine.json')['Probe']
            and proof['old']==""" + repr(TIERS[5][2]) + """
            and proof['source']==v['files']['source/host115.c']
            and proof['original']==dict(files=4391,digest='9f65fbc39f701c4676feee218c8523e47f67fc76428f144def72631f326c6ef4')
            and proof['deployed']['files']==4391
            and all(read(t/'output'/k/'freeze.json',v['table'][k]['freeze'])['inventory']==proof['deployed']
                    for k in GROUPS[0]),
            'host seal')
    return plan


def check_grant"""))
        if n == 25:
            source = edits(source,
                ('def external(t, v, pin, approval):', PAIR_CHECK+'def external(t, v, pin, approval):'),
                ('    return grant', '    check_pair(t, pin, approval)\n    return grant'),
                ('with exclusive(REGISTRY):', 'with exclusive(t):'))
        return source

    def plans(self,d,t,domain):
        build = derive(old.proj.plans, [
            ('long-wave-worker/1','endurance-worker/1'),
            ('return make(d, t, gate.GROUPS, 4)',f'return make(d, t, gate.GROUPS, {self.cap})')], gate=self.gate)
        return build(d,t,domain)

    def native(self,d,t,trust,domain):
        src = old.proj.native(d,t,trust,domain)
        # Capture the exact arguments of the rejected check. No second lookup, no change to acceptance.
        guard = 'Check(!Live(i) && current==null && !listed,"unproved disappearance");'
        amend(src/'Life.cs', (guard, '''try {
                ''' + guard + '''
            } catch(InvalidOperationException) {
                try {
                    emit("life_identity_fault",new {
                        slot=i, id=ids[i], frame=t, gone, dead, listed, unchanged,
                        live=Live(i), previouslyRemoved=removed.Contains(i),
                        occupied=current!=null, same=ReferenceEquals(actor,current),
                        registeredType=current?.GetType().FullName
                    });
                } catch(Exception) { /* A failed diagnostic write must not replace the original rejection. */ }
                throw;
            }'''))
        amend(src/'Cycle.cs',('jobs.Length==4',f'jobs.Length=={self.cap}'))
        amend(src/'HotPolicy.cs',('index<4','index<Trust.Cap'))
        amend(src/'Entry.cs',('Math.Min(555,Now+177)',f'Math.Min({self.process-45},Now+177)'),
              ('deadline=dev?180:555;',f'deadline=dev?180:Math.Min({self.process-45},before+555);'))
        amend(src/'Resident.cs',
              ('string Digest(string name)=>Hash(File.ReadAllBytes(Path.Combine(folder,name+".jsonl")));',
               '''string Digest(string name) {
            using var file=File.OpenRead(Path.Combine(folder,name+".jsonl"));
            return Convert.ToHexString(SHA256.HashData(file)).ToLowerInvariant();
        }'''))
        return src

    def host_text(self, source):
        need(sha(source)==HOST_SOURCE,'original host source')
        return once(source.read_text(),'hard>now()+590',f'hard>now()+{self.process-10}')

    def compile_host(self,d,tmp):
        tmp.mkdir()
        source = tmp/'host115.c'
        source.write_text(self.host_text(d/'source/host115.c'))
        out = tmp/'Probe'
        subprocess.run(['/usr/bin/clang','-std=c11','-D_DARWIN_C_SOURCE','-O2','-Wall','-Werror',
                        '-arch','x86_64','-I',d/'source',source,'-o',out],check=True,timeout=60)
        need(sha(out)==self.host,'compiled host identity')
        return out

    def install(self,t,d,c):
        # The cloned template keeps its original, normalized 4391-file seal.
        # The run records a separate 4391-file inventory containing the real changed host.
        p=t/'pending'
        b=old.read(p/'build.json')
        inventory=c.inventory(t/'tree')
        need(inventory['Probe.dll']==b['entry'] and inventory['Probe']==b['host']==TIERS[5][2]
             and old.read(d/'engine.json')['Probe']==b['host'],'original image')
        inventory['Probe.dll']=NORMAL
        original=dict(files=len(inventory),digest=key(inventory))
        need(original==old.read(d/'inventory.json') and original['files']==4391,'template inventory')
        out=self.compile_host(d,t/'watchdog')
        out.replace(t/'tree/Probe')
        inventory['Probe']=self.host
        old.save(p/'host.json',dict(old=b['host'],host=self.host,original=original,
                 deployed=dict(files=len(inventory),digest=key(inventory)),source=sha(t/'watchdog/host115.c')))
        old.save(p/'build.json',dict(b,host=self.host),replace=True)

    def reader(self,s,domain):
        old.proj.reader(s,domain)
        n,p,total=self.cap,self.process,self.total
        (s/'lease.py').write_text(self.lease)
        f=s/'host115.c'
        f.write_text(self.host_text(f))
        amend(s/'rules.py',("'cap': 4",f"'cap': {n}"), ("'watch': 565",f"'watch': {p-35}"),
              ("'process': 600",f"'process': {p}"), ("'total': 900",f"'total': {total}"))
        amend(s/'boundary.py',('cap=4,load=177,gate=24,watch=565,process=600',
                               f'cap={n},load=177,gate=24,watch={p-35},process={p}'))
        amend(s/'protocol.py',('(deny network*)','(deny network*)\n(deny file-read* (subpath "/private/tmp/dda-endurance-approvals"))'),
              ('long-wave-worker/1','endurance-worker/1'),('isolated-long-wave',SCOPE),
              ('len(jobs)==4',f'len(jobs)=={n}'))
        amend(s/'run.py',("'long-wave/1'",repr(SCHEMA)),("return [['a', 'b']],4",f"return [['a', 'b']],{n}"),
              ("v['cap']==4",f"v['cap']=={n}"),("v['privateUpdates']==4",f"v['privateUpdates']=={n}"))
        amend(s/'control.py',('self.begin+600',f'self.begin+{p}',2),
              ('if self.test else 565',f'if self.test else {p-35}'),('if i<4 and',f'if i<{n} and'))
        amend(s/'supervise.py', ('hard<start+590',f'hard<start+{p-10}'),
              ('        s=control.inspect(inspect,child.pid)',f"""        require(len(w['samples'])<{self.samples},'sample budget')
        s=control.inspect(inspect,child.pid)"""))
        amend(s/'verify115.py', ("w['staged']<180","w['staged']<177"), ("w['cold']<=w['started']+180","w['cold']<=w['started']+177"),
              ("w['hard']<w['began']+600",f"""w['hard']<w['began']+{p} and
         0<len(w['samples'])<={self.samples} and 0<w['limit']<={p-35} and
         abs(w['hard']+12-w['started']-w['limit'])<1e-6 and
         w['hard']<=w['began']+{p-35}-12+1e-6"""))
        amend(s/'waves.py',('wave.begin+580',f'wave.begin+{p-20}'),('wave.begin+599',f'wave.begin+{p-1}'),
              ('wave.begin<600',f'wave.begin<{p}'),('def launch(t,v,pin_,base):','def launch(t,v,pin_,base,begin):'),
              ('stop=start+900',f"stop=begin+{total}\n    need(begin<=start<stop-210,'preflight cutoff')"))
        amend(s/'wavecheck.py',("v['cap']==4",f"v['cap']=={n}"),
              ("v['privateUpdates']==4",f"v['privateUpdates']=={n}"),
              ("    created=[]",f"""    need(sum(r['site']=='host.account' for r in log)<={2*self.samples},'wave sample budget')
    created=[]"""))
        amend(s/'evidence.py',("len(read(p/'jobs.json'))==4",f"len(read(p/'jobs.json'))=={n}"),
              ("    releases=sorted(p.glob('release*.json'))", """    releases=release_order(p)"""),
              ('def outcome(p,build,test,pressure):', '''def release_order(p):
    files=list(p.glob('release*.json'))
    ordered=[p/f'release{i}.json' for i in range(len(files))]
    need(len(files)<=LIMITS['cap'] and set(files)==set(ordered)
         and all(x.is_file() and not x.is_symlink() for x in ordered),'release sequence')
    return ordered


def outcome(p,build,test,pressure):'''))
        amend(s/'broker.py', ('seconds=900',f'seconds={total}'), ("'long-wave/1'",repr(SCHEMA),2),
              ('isolated-long-wave',SCOPE), ("[['a','b']]*4",f"[['a','b']]*{n}"),
              ('))*4+i',f'))*{n}+i'), ('0 <= i < 4',f'0 <= i < {n}',2),
              ("self.request['cap']==4",f"self.request['cap']=={n}"),('if i < 3:',f'if i < {n-1}:'))
        amend(s/'pool.py', ('cap == 4',f'cap == {n}'))
        amend(s/'review_long.py',('range(4)',f'range({n})'),
              ("plan['batches']==batches",f"plan['seconds']=={total} and plan['batches']==batches"),
              ('cap = batches = 4',f'cap = batches = {n}'), ('cp["step"]==223',f'cp["step"]=={219+n}'),
              ('privateUpdates=4',f'privateUpdates={n}'), ('PASS_PRIVATE_LONG_WAVE','PASS_PRIVATE_ENDURANCE'))
        amend(s/'measure.py', ('len(decisions) == 4',f'len(decisions) == {n}'),
              ('if i < 3 else',f'if i < {n-1} else'), ('range(4)',f'range({n})'),
              ('long-wave-approval/1',GRANT), self.approval_fields(), ('28800/',f'{n*7200}/',2),
              ('four complete','all complete'),
              ('and run>0,',f'and 0<run<{total},'),
              ("return dict(pid=result['pid'],", "return dict(pid=result['pid'],sampleCount=len(observed['samples']),"),
              ("    return dict(runSeconds=run,",f"""    return dict(cap={n},processLimit={p},totalLimit={total},
                sampleLimit={self.samples},combinedSampleLimit={2*self.samples},
                samples=sum(w['sampleCount'] for w in workers),runSeconds=run,"""))

    def finish(self,s):
        (s/'verify.py').write_text(verifier())
        after_project(s,self.cap)
        for path in s.glob('*.py'):
            compile(path.read_text(),str(path),'exec')
