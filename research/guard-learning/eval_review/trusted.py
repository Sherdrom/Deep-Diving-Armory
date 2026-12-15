"""Frozen, local-only readers. Never import from the submitted archive."""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
CODE = 'ea640918924aa361e199b8a33a5112cc6a1854161fee56511fab99a7fbd0c10b'
READER = '92fd73bd049a20e261b66731be42edefc6e63df67d38967ca9097cf0819fac31'
SPEC = 'c60d3d6f22e8a94cfd9dac626fe37e23c39647ea67b94081751b4cf16caa6026'
DDA = 'LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
BUILD = '0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d'
PROFILE = '0f3f5d5477f04f9f4ec5876ab014ce172902ad7eb58a96d962b6db834291b1fa'
SOURCE = 'eadaaa1b138f408fef917e7873f6c3b01f53835cbdfcfafe0ffbc98952e7d72d'
SOURCE_ZIP = 'probe131-stop-20261215-5sfTKl9N.zip'
ARCHIVES = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'


def sha(data):
    return sha256(data).hexdigest()


def local(name, rel, pin):
    path = ROOT/rel
    if path.resolve()!=path or sha(path.read_bytes())!=pin or name in sys.modules:
        raise ValueError('untrusted local reader '+name)
    spec = importlib.util.spec_from_file_location(name,path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


sc = local('review_score','eval_splits/score.py','e4b40c85dc1f27883b489e2192b1d7085845eddb99e3bb6828d7d8c83f78cd78')
head = local('head','policy110/head.py','27093c09960c3752c25ca4fb93da0c83e94ce1d75f3412544e48d4b85eb0b2ba')
spec = local('review_spec','native_eval/evalspec.py',SPEC)
life = local('review_life','probe113/life.py','62d3d89b96fee0f07c9f567f1778a7a88071bb7036c8efaab5aaa8dd2796133f')
reader = local('review_pair','native_eval/review_eval.py',READER)
need, equal, key, encode = sc.require, sc.exact, head.digest, sc.encode


def unpack(b):
    obj = json.loads(b,object_pairs_hook=sc.pairs)
    encode(obj)  # reject non-finite numbers even in unprojected fields
    return obj


def one(ev,kind):
    rows = [r['data'] for r in ev if r['kind']==kind]
    need(len(rows)==1,'expected one '+kind)
    return rows[0]


def resources(path):
    # prepare135.seed takes this source record from archive(1). Bind embedded
    # build inputs to the exact DLL, never to the old 107 binary or score.stage.
    name = 'evidence/pending/source.json'
    with zipfile.ZipFile(path) as z:
        need(z.namelist().count(name)==1,'build witness')
        b = z.read(name)
    need(sha(b)==SOURCE,'source witness')
    src = unpack(b)
    need(src['dda']==BUILD,'different observed DLL')
    tree = src['tree']
    directory = '.AssemblyCSharpSource/DDACsSource/'
    for rel,digest in [
        ('ServerProject/MacServer.csproj','f294a91ec09e3a9bde04bbb2a5655118f9a6000f2b0d7d792294baeb9a4f79ac'),
        ('ServerProject/ServerItems.props','e479b455184e7642843ad83c38078f1d2018de9b8166b938903a32ce2c75eb2b'),
        ('SharedProject/SharedItems.props','96d4d2d3b7fc46578dfca4d3f313fe1d688ec9cb8dce101b6afd4ebea5a2a99d')]:
        need(tree[directory+rel]==digest,'resource declaration')
    return {'DDA.'+label+'Weights':tree['research/guard-learning/duties/'+rel] for label,rel in
            [('HunterPatrol','route-v6.json'),('HunterTraversal','models/traversal-v7.json')]}


def bundle(stream, pin):
    """Accept exactly archive_eval's sorted inventory. No extraction, no execution."""
    h = sha256()
    for chunk in iter(lambda:stream.read(1<<20),b''):
        h.update(chunk)
    need(h.hexdigest()==pin,'archive digest')
    with zipfile.ZipFile(stream) as z:
        files = {}
        for item in z.infolist():
            name = item.filename
            need(name.startswith('evidence/') and name==item.orig_filename and
                 all(p not in ('','.','..') for p in name.split('/')) and
                 not any(c in name for c in '\\'+'\r\n') and not item.is_dir() and
                 (item.external_attr>>16)&0o170000 in (0,0o100000),'archive member')
            rel = name[9:]
            need(rel not in files,'duplicate member')
            files[rel] = z.read(item)
    sums = files.pop('SHA256SUMS')
    need(sums==''.join(sha(v)+'  '+k+'\n' for k,v in sorted(files.items())).encode(),'archive inventory')
    need(all(k.startswith('run/') or k in ('review_eval.py','receipt.json','verify.sh') for k in files),
         'archive root')
    return files


def source(files, item):
    req,approval = item['request'],item['approval']
    need(sha(files['review_eval.py'])==READER and sha(files['receipt.json'])==item['receipt'] and
         files['verify.sh']==f'set -eu\npython3 -I -B -S review_eval.py run {req} {approval}\n'.encode(),
         'reader or receipt')
    pending = {k[12:]:b for k,b in files.items() if k.startswith('run/pending/')}
    need(sha(pending.pop('request.json'))==req,'request')
    v = unpack(files['run/pending/request.json'])
    equal({k:sha(b) for k,b in pending.items()},v['files'],'pending tree')
    for k,h in v['expected'].items():
        need(sha(files['run/output/'+k])==h,'output seal '+k)
    for name,h in [('dependencies.json',spec.BASE),('source/evalspec.py',SPEC),
                   ('source/evalguard.py','c3de966353a2f4aa8fa7ba2c03be3893d36971c03919a49056261b627c73b9f5'),
                   ('source/life.py','372a2e56ed37f67b77cd0ed14af2102677292552c38ecc74dc8afc4f5fadf676'),
                   ('source/head.py','e9eaaabf1b6df88ee40dc755c76629e5a387f616a82e857019c0073926af5696')]:
        need(v['files'][name]==h,'reader version '+name)
    e,engine = (unpack(pending[k+'.json']) for k in ('eval','engine'))
    spec.validate(e,engine)
    n = len(e['seeds'])
    need(e['code']==CODE and engine[DDA]==BUILD and key(e['template']['profile'])==PROFILE and
         v['schema']=='native-eval-release/1' and v['evaluation']==key(e)==sha(pending['eval.json'])
         and v['cap']==n and v['mode']==('duo' if n==1 else 'pair') and v['model']=='frozen-eval/1'
         and v['groups']==[['a','b']] and v['delay']==4 and v['training'] is False and v['updates']==0
         and Path(v['root']).name==e['run'] and set(v['table'])==set(spec.LANES),'release')
    r = unpack(files['receipt.json'])
    c = unpack(files['run/eval-claim.json'])
    need(c['run']==e['run'] and c['evaluation']==key(e) and c['request']==req and
         c['approval']==approval and 0<c['at']<c['expires'],'claim')
    attested = dict(schema='native-eval-approval/1',run=e['run'],request=req,evaluation=key(e),
                    allow=e['allow'],seeds=e['seeds'],lanes=e['lanes'],engineStarts=2,delay=4,retries=0,
                    games=2*n,training=False,updates=0,expires=c['expires'])
    need(key(attested)==approval,'attested scope')
    summary = unpack(files['run/summary.json'])
    wave = unpack(files['run/wave-a-b/signed.json'])
    equal(summary,r['engine'],'summary')
    need(summary['status']=='PASS' and summary['request']==req and summary['jobs']==2*n
         and summary['training'] is summary['authorized'] is False and summary['updates']==0
         and summary['hashes']==[key(wave)] and wave['launchGap']>=4
         and len(wave['members'])==len(summary['workers'])==len(set(summary['workers']))==2,
         'wave binding')
    sc.fields(r['raw'],'a b')
    expected = dict(schema='native-eval-receipt/1',status='PASS_NATIVE_EVALUATION',request=req,
                    approval=approval,evaluation=key(e),run=e['run'],registry=e['allow'],
                    collection=e['registry']['set'],lanes=e['lanes'],pairs=reader.paired(e,r['records']),
                    records=r['records'],raw=r['raw'],direction='a-b',engineRandomnessLocked=False,
                    holdout=False,authorized=False,trainable=False,updates=0,trainingDraws=0,engine=summary)
    equal(r,expected,'receipt scope / pairs')
    return v,e,engine,r,wave['members']
