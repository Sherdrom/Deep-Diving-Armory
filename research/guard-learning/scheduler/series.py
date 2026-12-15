"""Bounded two-worker backend. Publish only after both pairs survive offline readback."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

from controller import digest, encode, read, require, save
import pairs

ROOT, ARCH, PY = pairs.ROOT, pairs.ARCH, pairs.PY
HOT = ROOT/'hotcheck'
sys.path.insert(0, str(HOT))
import lease
import learner

SCHEMA = 'bounded-resident/1'
FINISHED = r'resident-finished-(\d+)-[0-9a-f]{16}\.json'


def source_pin():
    sources = {}
    for directory in ('scheduler', 'resident', 'hotcheck', 'host_guard', 'policy110', 'probe135'):
        for p in (ROOT/directory).iterdir():
            if p.suffix in ('.py','.cs','.c','.json','.sh') and p.is_file():
                sources[str(p.relative_to(ROOT))] = digest(p.read_bytes())
    return digest(encode(sources))


def key(data):
    return digest(encode(data))


def load_parent(name, pin, *, check_cold=False):
    """Read a historical cold checkpoint or a fully published resident child."""
    f = read(ARCH/name, pin) if Path(name).name == name else None
    require(f is not None, 'invalid parent name')
    match = re.fullmatch(FINISHED, name)
    if not match:
        tag, anchor = pairs.HISTORY[-1]
        require((name, pin) == ('finished-'+tag+'.json', anchor), 'unregistered cold parent')
        ref = pairs.reference(name, pin)
        if check_cold:
            pairs.independent(ARCH/name, pin, f)
        number = int(tag.split('V')[0])
        pack = f['update']
        member = pack['paths']['state']
    else:
        number = int(match[1])
        require(f['schema']=='resident-finished/1' and f['status']=='PASS' and
                f['lastBatch']==number and f['authorization']['firstBatch']==number-1 and
                f['authorization']['plan'][:16]==name[-21:-5], 'resident parent')
        pack, member = f['archive'], f['member']
        ref = dict(f['head'], file=name, pin=pin, receipt=f['receipt'])
    path = ARCH/pack['file']
    require(path.parent == ARCH and not path.is_symlink() and digest(path.read_bytes())==pack['sha256'],
            'checkpoint bundle')
    with zipfile.ZipFile(path) as z:
        cp = learner._snapshot(pairs.review.canon(z.read(member)))
        if match:
            raw = z.read('evidence/receipt.json')
            r = pairs.review.canon(raw)
            require(digest(raw)==ref['receipt'] and r['status']=='PASS_RESIDENT_TRAINING'
                    and r['training']['parent']==f['head'] and r['authorization']==f['authorization']
                    and r['parent']==f['previous']['state'] and r['request']==f['request']
                    and r['officialUpdates']==2, 'published head')
    require((key(cp), cp['policy'], cp['step'], cp['cursor']) ==
            (ref['state'], ref['model'], ref['step'], ref['cursor']) and cp['step']==number-119
            and 793 <= cp['cursor'] < 2**44, 'checkpoint identity')
    return ref, cp, number


def plan(name, pin, batches, seconds):
    require(type(batches) is int and batches>0 and not batches%2 and
            type(seconds) is int and seconds>0, 'resident training requires whole four-game waves')
    parent, _, number = load_parent(name, pin)
    return dict(schema=SCHEMA, parent=parent, code=source_pin(), backend='resident',
                algorithm='132-V', scenario=27255, firstBatch=number+1,
                topology=dict(mode='series', waves=[['a','b']], maxGamesPerProcess=2,
                              maxParallel=2, policy='L', stagger=4),
                batches=batches//2, pairsPerWindow=2, pairBatches=batches, seconds=seconds,
                maxGames=2*batches, maxUpdates=batches, retries=0, deployment=False, promotion=False)


def verify_locks(folder, request, auth, start):
    for i in range(2):
        batch = folder/('batch-%05d' % (i+1))
        window = read(batch/'window.json')
        r = lease.reservation(auth, window, request)
        require(window['n']==i and window['state']==start and read(batch/'reservation.json')==r
                and read(ARCH/'scheduler-claims'/(start+'.json'))==r, 'durable parent reservation')
        result = dict(reservation=key(r), inputs=digest((batch/'input.json').read_bytes()))
        require(read(batch/'consumption.json') == result, 'unbound input')
        names = lease.markers(r)
        for name in names:
            require(read(lease.TMP/name)==(result if name==names[-1] else r), 'missing claim')
        start = digest((batch/'child.json').read_bytes())
    return start


def replay(path, seal, window):
    """Re-extract the sealed files, recheck all hashes and repeat the release reader offline."""
    pin = seal['request']
    auth = window['authorization']
    require(not path.is_symlink() and digest(path.read_bytes())==seal['sha256'], 'changed wave')
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        root = Path(work)/'evidence'
        with zipfile.ZipFile(path) as z:
            members = z.namelist()
            require(len(set(members))==len(members) and all(
                k.startswith('evidence/') and '..' not in Path(k).parts for k in members), 'archive paths')
            z.extractall(work)
        actual = {str(p.relative_to(root)):digest(p.read_bytes()) for p in root.rglob('*') if p.is_file()}
        del actual['SHA256SUMS']
        expected = {k:v for v,k in (line.split('  ',1) for line in (root/'SHA256SUMS').read_text().splitlines())}
        require(expected==actual, 'archive manifest')
        request = read(root/'run/pending/request.json', pin)
        require(request['authorization']==auth and request['parent']==window['state']
                and request['files']['source/lease.py']==digest((HOT/'lease.py').read_bytes()), 'wave scope')
        raw = subprocess.check_output(PY+[HOT/'review.py',root/'run',pin], timeout=240)
        require(raw==(root/'receipt.json').read_bytes(), 'readback mismatch')
        r = pairs.review.canon(raw)
        require(r['status']=='PASS_RESIDENT_TRAINING' and r['request']==pin
                and r['authorization']==auth and r['parent']==window['state']
                and r['officialUpdates']==2 and r['distinctGames']==4, 'partial training')
        log = r['training']
        folder = root/'run/hot'/log['id']
        require(verify_locks(folder,pin,auth,r['parent'])==log['parent']['state'], 'last state')
        child = folder/'batch-00002/child.json'
        return r, str(child.relative_to(work))


class Training(pairs.Training):
    workspace = None

    def check_code(self):
        require(self.plan['code']==source_pin(), 'training implementation changed')

    def prepare(self, parent, index):
        ref, cp, number = load_parent(parent['file'], parent['pin'], check_cold=True)
        first = self.plan['firstBatch']+2*index
        require(ref==parent and first==number+1 and 0 <= index < self.plan['batches'], 'wrong successor')
        require(not os.path.lexists(ARCH/'scheduler-claims'/(ref['state']+'.json')) and
                not os.path.lexists(lease.TMP/('dda-pair-update-'+ref['state'])), 'spent parent')
        auth = dict(plan=self.pin, grant=self.grant_pin, wave=index+1, firstBatch=first)
        w = dict(state=ref['state'], model=ref['model'], step=ref['step'], start=ref['cursor'],
                 batch='p%d-%d-27255-L' % (first,first+1), authorization=auth)
        return dict(window=w, checkpoint=cp)

    def execute(self, proposal, job, before):
        w = proposal['window']
        if self.workspace is None:
            self.workspace = Path(subprocess.check_output(
                ['/usr/bin/mktemp','-d','/private/tmp/dda-resident.XXXXXXXX'],text=True).strip())
            subprocess.run(PY+[ROOT/'resident/bootstrap.py', self.workspace], stdout=sys.stderr,
                           check=True, timeout=300)
        tag = 'w%03d' % w['authorization']['wave']
        t = self.workspace/tag
        save(job/'work.json', dict(path=str(t)))
        config = dict(checkpoint=proposal['checkpoint'], state=w['state'], authorization=w['authorization'])
        save(job/'input.json', config)
        before()
        subprocess.run(PY+[HOT/'prepare.py',self.workspace,tag,job/'input.json',key(config)],
                       check=True, stdout=sys.stderr, timeout=240)
        pin = digest((t/'pending/request.json').read_bytes())
        req = read(t/'pending/request.json',pin)
        require(req['authorization']==w['authorization'] and req['parent']==w['state']
                and req['officialUpdates']==2 and req['groups']==[['a','b']], 'release scope')
        save(job/'release.json', dict(request=pin))
        before()
        subprocess.run(PY+[t/'pending/source/run.py',pin], check=True, stdout=sys.stderr, timeout=960)
        self.check_code()
        archive = job/'training.zip'
        subprocess.run(PY+[HOT/'archive.py',t,pin,archive], check=True, stdout=sys.stderr, timeout=360)
        seal = job/'seal.json'
        save(seal, dict(request=pin,sha256=digest(archive.read_bytes())))
        return seal

    def verify(self, item, job):
        begin = time.monotonic()
        w = item['window']
        auth = w['authorization']
        first = self.plan['firstBatch']+2*(item['identity']['index']-1)
        require(Path(item['path'])==job/'seal.json' and auth==dict(plan=self.pin, grant=self.grant_pin,
                wave=item['identity']['index'], firstBatch=first), 'wave identity')
        seal = read(job/'seal.json',item['hash'])
        require(read(job/'release.json')==dict(request=seal['request']), 'release digest')
        archive = job/'training.zip'
        r, member = replay(archive, seal, w)
        s = r['training']
        head = s['parent']
        require(head['step']==w['step']+2 and head['cursor']==w['start']+s['draws']+s['retired']
                and s['updates']==s['batches']==2 and s['accepted']==4, 'incomplete pair chain')
        suffix = '%04d-%s' % (first+1,self.pin[:16])
        name = 'resident-finished-'+suffix+'.json'
        pack = dict(file='resident-wave-'+suffix+'.zip',sha256=seal['sha256'])
        info = dict(schema='resident-finished/1',status='PASS',previous=item['parent'],head=head,
                    authorization=auth,archive=pack,member=member,receipt=key(r),request=r['request'],
                    lastBatch=first+1)
        # Use one inode for the staging and durable copies. A crash can re-read a sealed wave.
        if not os.path.lexists(ARCH/pack['file']):
            os.link(archive, ARCH/pack['file'])
            pairs.sync(ARCH)
        pairs.publish(archive, ARCH/pack['file'], pack['sha256'])
        if not os.path.lexists(ARCH/name):
            save(ARCH/name, info)
        ref, cp, _ = load_parent(name,key(info))
        outcomes = [y for b in r['batches'] for y in b['rewards']]
        print('accepted', auth['wave'], w['batch'], 'step',cp['step'],'cursor',cp['cursor'],
              'outcomes',outcomes,'draws',s['draws'],file=sys.stderr, flush=True)
        if self.workspace:
            t = self.workspace/('w%03d' % auth['wave'])
            if t.exists() and not list(t.glob('unit-*')):
                shutil.rmtree(t)
        return dict(batch=w['batch'], previous=w['state'], start=w['start'], status='PASS',
                    pairs=2,child=ref,archive=pack,draws=s['draws'],retired=s['retired'],
                    multi=s['multi'],valid=s['valid'],frames=r['engine']['trial']['frames'],
                    outcomes=outcomes,reviewSeconds=time.monotonic()-begin)

    def close(self):
        if self.workspace and (self.workspace/'template.json').is_file() and not list(self.workspace.glob('w[0-9]*')):
            shutil.rmtree(self.workspace)
