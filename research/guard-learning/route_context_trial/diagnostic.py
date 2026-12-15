"""Portable release checks used by the private host. No authority issuer or training entry."""
import hashlib
import os
import re
import zipfile
from head import need, digest as key, valid_sha, encode, sha


def publication(f):
    auth = f['authorization']
    need(set(f)==set('schema status previous head authorization archive member receipt request lastBatch'.split())
         and set(auth)=={'plan','grant','wave','firstBatch'} and valid_sha(auth['plan'])
         and valid_sha(auth['grant']) and type(auth['wave']) is int and auth['wave']>0
         and valid_sha(f['request']) and f['member'].startswith('evidence/run/hot/')
         and f['member'].endswith('/child.json'), 'not a published training wave')


def chain(e, root):
    """Check the independently named publications again before spending the grant."""
    from evalspec import exact, load
    refs = []
    for lane in ('a', 'b'):
        pub = e['lanes'][lane]['published']
        match = re.fullmatch(r'resident-finished-([0-9]{4,})-([a-f0-9]{16})\.json', pub['file'])
        need(match and valid_sha(pub['pin']), 'resident publication required')
        f = load(root/pub['file'], pub['pin'])
        publication(f)
        number, tag = int(match[1]), match[2]
        suffix = match[1]+'-'+tag
        pack = f['archive']
        need(f['schema']=='resident-finished/1' and f['status']=='PASS' and f['lastBatch']==number and
             f['authorization']['plan'][:16]==tag and number-f['authorization']['firstBatch'] in (0,1)
             and pack['file']=='resident-wave-'+suffix+'.zip' and valid_sha(pack['sha256']), 'publication identity')
        exact(pub, dict(file=pub['file'], pin=pub['pin'], receipt=f['receipt'],
                        **{k:f['head'][k] for k in ('state','model','step')}), 'publication mismatch')
        if refs:
            exact(f['previous'], refs[0], 'not the direct published child')
            need(f['authorization']['firstBatch']==first+1 and number-first in (1,2)
                 and pub['step']==refs[0]['step']+number-first, 'publication interval')
        first = number
        refs.append(dict(f['head'], file=pub['file'], pin=pub['pin'], receipt=f['receipt']))
        path = root/pack['file']
        need(path.resolve()==path and path.is_file(), 'publication archive')
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            for chunk in iter(lambda:stream.read(1024*1024), b''):
                digest.update(chunk)
        need(digest.hexdigest()==pack['sha256'], 'publication archive changed')
        # No optimizer or scheduler import on the host. The publication pins both members.
        need(zipfile.is_zipfile(path), 'invalid publication ZIP')
        with zipfile.ZipFile(path) as z:
            for member,expected in [('evidence/receipt.json',pub['receipt']), (f['member'],pub['state'])]:
                need(z.namelist().count(member)==1 and sha(z.read(member))==expected, 'published member')


def check(t, v, e, contract=None):
    if contract is None:
        import evalspec as contract
    load, exact = contract.load, contract.exact
    from reach_id import API
    d = t/'pending'
    need(v['schema']=='route-context-release/1' and v['mode']=='pair' and v['cap']==2 and
         v['groups']==[['a','b']] and v['delay']==4 and v['model']=='frozen-eval/1' and
         v['training'] is False and v['updates']==0 and e['run']==t.name and
         not any(os.path.lexists(t/name) for name in ('eval-claim.json','context-claim.json','bcl','pending/offline.json')),
         'exclusive diagnostic scope')
    manifest = load(d/'observation.json',v['observation'])
    build = load(d/'build.json')
    engine = load(d/'engine.json')
    contract.validate(e,engine)
    need(manifest['schema']=='route-context-source/1' and manifest['fixture'] is False and
         manifest['training'] is manifest['authorized'] is False and manifest['updates']==0 and
         key(e)==manifest['evaluation']==v['evaluation'] and manifest['api']['upstream']==e['code']
         and key(manifest['api'])==API and 'fixture' not in build and build['entry']==engine['Probe.dll']
         and build['observer']==v['helper'] and build['registered']==manifest['managed'], 'unbound observer or image')
    for prefix, field in [('source','readers'),('projected','managed')]:
        exact({k[len(prefix)+1:]:p for k,p in v['files'].items() if k.startswith(prefix+'/')},
              manifest[field], 'unbound '+field)
    for k in contract.LANES:
        p = t/'output'/k
        docs = contract.worker(p)
        same = {name:key(docs[name]) for name in ('plan','jobs','permit')}
        same['keys'] = [j['episode'] for j in docs['plan']['jobs']]
        exact(manifest['workers'][k],same,'observation assignment')
        z = load(p/'freeze.json',v['table'][k]['freeze'])
        exact(v['table'][k],dict(same,freeze=key(z)),'assignment')
        need(z['name']==k and z['engineStarts']==1 and z['engine']==key(engine) and
             all(z[field]==build[field] for field in ('host','entry','observer')), 'worker image')


def deployment(t, v):
    from evalspec import load
    base = load(t.parent/'template.json',v['template'])
    build = load(t/'pending/build.json')
    need(set(base)==set('archives original source inventory count host observer sources projected'.split())
         and base['count']==4390 and base['host']==build['host'] and base['observer']==build['observer']
         and build['metadata']['Probe.dll']['sha']==build['entry'], 'not a native template')


def authority(e, request, observation, grant, at):
    need(type(grant) is dict and type(grant.get('expires')) is int and 0<at<grant['expires']
         and valid_sha(request) and valid_sha(observation), 'missing or expired approval')
    expected = dict(schema='route-context-approval/1',run=e['run'],request=request,observation=observation,
                    evaluation=key(e),allow=e['allow'],seeds=e['seeds'],lanes=e['lanes'],engineStarts=2,
                    games=4,delay=4,retries=0,training=False,holdout=False,updates=0,expires=grant['expires'])
    need(encode(grant)==encode(expected),'diagnostic approval mismatch')
