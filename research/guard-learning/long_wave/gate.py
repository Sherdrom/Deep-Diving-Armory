"""One external, single-use engineering grant. No scheduler paths or approval writer."""
import os
from pathlib import Path
import re
import time

from controller import digest, encode, exclusive, read, require, save

REGISTRY = Path('/private/tmp/dda-long-wave-approvals')
PUBLISHED = 'd16036959e45b8dff9cd570c904ad2f9548f252bb48d28e99abd2f2ed1f4efe0'
ARCHIVE = 'd5a568e8801b40444f5630951fc572f0a39a1a6df57314e39eafe6425cf37474'
RECEIPT = '49c193f5f4bcfeb1306de7c8351916275ca5a50ac3deeed8201ff04fdce76f03'
STATE = 'ed1941ef1ecc048314d64cee5c21f9b9f4351aca91bca5e33d15acf71cbd2393'
MODEL = 'a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e'
SCOPE = 'isolated-long-wave'
SCHEMA = 'long-wave/1'
GROUPS = [['a', 'b']]


def key(obj):
    return digest(encode(obj))


def study(tag, source):
    require(re.fullmatch('lw[0-9a-f]{12}', tag) and re.fullmatch('[0-9a-f]{64}', source), 'study identity')
    return dict(schema='long-wave-study/1', run=tag, code=source, scope=SCOPE,
                publication=PUBLISHED, archive=ARCHIVE, receipt=RECEIPT, parent=STATE,
                model=MODEL, batch=348, step=219, seed=110, domain='long-wave/1/'+tag,
                cursor=2**52 + (int(tag[2:], 16) % 2**28)*2**23,
                groups=GROUPS, cap=4, games=8, engineStarts=2, delay=4, retries=0,
                opening=27255, lifeRule='n8-single-life/1', privateUpdates=4,
                officialUpdates=0, training=False, holdout=False, approved=False)


def validate(t, v, pin):
    p = t/'pending'
    plan = read(p/'study.json', v['study'])
    tag = plan['run']
    require(encode(plan) == encode(study(tag, plan['code'])) and key(v) == pin and
            v['study'] == v['files']['study.json'] and v['schema'] == SCHEMA and
            v['mode'] == 'series' and v['groups'] == GROUPS and v['cap'] == 4 and
            v['delay'] == 4 and set(v['table']) == {'a', 'b'} and
            v['model'] == 'hot/1' and v['parent'] == STATE and
            v['training'] is False and v['officialUpdates'] == v['updates'] == 0 and
            v['privateUpdates'] == 4 and 'authorization' not in v and
            v['fork'] == v['files']['fork.json'] and Path(v['root']).name == tag, 'study scope')
    root = Path(v['root'])
    require(root.parent.parent == Path('/private/tmp') and
            re.fullmatch(r'dda-resident\.[a-zA-Z0-9]{8}', root.parent.name), 'study root')
    for name in GROUPS[0]:
        require(v['table'][name]['keys'] ==
                [f"res-{root.parent.name.split('.')[-1]}-{tag}-{name}-{i}-L" for i in range(4)],
                'study keys')
    cp = read(p/'fork.json', v['fork'])
    require(cp['cursor'] == plan['cursor'] and key(dict(cp, cursor=12441)) == STATE
            and cp['policy'] == MODEL and cp['step'] == 219, 'non-isolated fork')
    return plan


def check_grant(g, v, pin, approval):
    require(type(g) is dict and type(g.get('expires')) is int and key(g) == approval and
            encode(g) == encode(dict(schema='long-wave-approval/1', request=pin,
                study=v['study'], run=Path(v['root']).name, parent=STATE, fork=v['fork'],
                engineStarts=2, cap=4, games=8, delay=4, retries=0, privateUpdates=4,
                officialUpdates=0, training=False, expires=g['expires'])), 'external grant mismatch')


def external(t, v, pin, approval):
    require(t == Path(v['root']) and REGISTRY.is_dir() and REGISTRY.resolve() == REGISTRY and
            REGISTRY.stat().st_uid == os.getuid() and REGISTRY.stat().st_mode & 0o777 == 0o700,
            'private approval directory')
    f = REGISTRY/(t.name+'.json')
    require(not os.path.lexists(t/'revoked') and not os.path.lexists(f.with_suffix('.revoked'))
            and f.is_file() and not f.is_symlink() and f.stat().st_nlink == 1 and
            f.stat().st_uid == os.getuid() and f.stat().st_mode & 0o777 == 0o600, 'absent or revoked')
    grant = read(f, approval)
    check_grant(grant, v, pin, approval)
    require(time.time() < grant['expires'], 'expired')
    return grant


def spent(t):
    return REGISTRY/(t.name+'.spent.json')


def registration(v, pin, approval, expires):
    return dict(schema='long-wave-claim/1', run=Path(v['root']).name, study=v['study'],
                request=pin, approval=approval, expires=expires, keys=v['table'])


def validate_claim(t, v, pin, approval):
    claim = read(t/'claim.json')
    require(claim == registration(v, pin, approval, claim['expires']), 'wrong consumption')
    return claim


def reservation(pin, window):
    return dict(request=pin, window=key(window), games=window['games'], index=window['n'],
                start=window['start'], state=window['state'])


class Lease:
    """Host-only pair receipts, confined to the disposable dispatcher's batch directory."""
    def __init__(self, v):
        self.t, self.v, self.pin = Path(v['root']), v, key(v)
        self.plan = validate(self.t, v, self.pin)
        self.approval = read(self.t/'claim.json')['approval']
        self.claim = validate_claim(self.t, v, self.pin, self.approval)
        self.next = 0
        self.active = None
        self.check()

    def check(self):
        g = external(self.t, self.v, self.pin, self.approval)
        require(self.claim == read(spent(self.t)) == read(self.t/'claim.json')
                and self.claim['expires'] == g['expires'], 'lost approval fence')

    def reserve(self, w, job):
        self.check()
        i = self.next
        require(self.active is None and 0 <= i < 4 and w['n'] == i and w['names'] == GROUPS[0]
                and w['step'] == 219+i and w['batch'] == 'pair-'+str(i)
                and w['games'] == [self.v['table'][k]['keys'][i] for k in GROUPS[0]]
                and self.plan['cursor'] <= w['start'] < self.plan['cursor'] + 2**23
                and (i or (w['state'], w['start']) == (self.v['fork'], self.plan['cursor']))
                and job.resolve() == job and job.parent.parent == self.t/'hot'
                and job.name == 'batch-%05d' % (i+1) and read(job/'window.json') == w, 'pair order')
        save(job/'reserved.json', reservation(self.pin, w))
        self.active = job

    def consume(self, w, job, inputs):
        self.check()
        require(job == self.active and self.next == w['n'] and
                read(job/'reserved.json') == reservation(self.pin, w) and
                digest((job/'input.json').read_bytes()) == inputs, 'pair substitution')
        save(job/'consumed.json', dict(window=key(w), inputs=inputs))
        self.next += 1
        self.active = None


def preflight(t, v, pin):
    import control as c
    plan = validate(t, v, pin)
    d = t/'pending'
    build = read(d/'build.json')
    require(c.pin(t.parent/'template.json') == v['template'] and
            c.hashes(d/'projected') == build['registered'] and
            c.key(c.inventory(t/'tree')) == v['tree'] and
            c.pin(t/'tree/Probe.dll') == build['entry'] and c.pin(t/'tree/Probe') == build['host']
            and v['helper'] == build['observer'], 'deploy drift')
    original = c.baseline()
    for name in GROUPS[0]:
        p = t/'output'/name
        z = read(p/'freeze.json')
        c.spec122.check(p, False, prelaunch=True)
        require(original == z['base'] and key(z) == v['table'][name]['freeze']
                and c.check_tree(t/'tree', read(p/'engine.json')) == z['inventory'], 'worker tree')
    return plan


def launch(t, v, pin, approval, base, begin):
    import waves
    external(t, v, pin, approval)
    preflight(t, v, pin)
    with exclusive(REGISTRY):
        g = external(t, v, pin, approval)
        claim = registration(v, pin, approval, g['expires'])
        save(spent(t), claim)
        save(t/'claim.json', claim)
        consumed = time.clock_gettime(time.CLOCK_MONOTONIC)
        waves.launch(t, v, pin, base)
        external(t, v, pin, approval)
        save(t/'complete.json', dict(claim=key(claim), window=key(read(t/'window.json')), at=time.time(),
             begin=begin, consumed=consumed, end=time.clock_gettime(time.CLOCK_MONOTONIC)))
