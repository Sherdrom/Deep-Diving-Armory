"""Pinned input identities. No online enrollment, optimizer or launcher."""
import hashlib,json,os,re
from pathlib import Path

KEY='p117-27255-01'
TEST='fixture-only-117'
PIN='95e6d8a8afa070163bb8894af57452227766a345fd892ff6ce8acf4e82ef9bad'
JOB='9f27cccc9593b6262d920de17278bc2de042f03800af3d37b45f2e4429b88baf'
FPIN='e16cb87ebe0eaf86b3bad950e25ed2a0628ffaad3797e636b210fbf04b666208'
FJOB='559a3e872de339728b8729b3862dd42106238de9d350a6f1ef0f7f6210fd691f'
MODEL='3b626f7894531c7d4d31b93c3c377ff345af57bbda36d4ca95b6623d03bc4d8e'
STATE='5dba222310088ce86ce2d8a0d840c9e650e07599bfa2b2d6fb86803d0d4d9749'
ANCHOR='46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9'
PARENT='845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6'
COMMIT='ba685682ffe52f62f88fc271debad3d32f25edd5'
A='probe115-pass-20261214-JN9StBSI'
E='probe116-offline-20261214-wge3zSBz'
V='team-feedback-116V-cQUVwmb9'
PACKS={A:'01ff56c8ddd7d17f8afac54f7c311026efbbe1daf4da46971f79e6b8bef1fa75',
       E:'89428cfcd2b97fcb73fb22e82548187c144eb6a56ea8e97a32501c98018aa080',
       V:'0e0a62e3e99a5cfb9701c70acf82b7c61992f59ed5ec10a4cd45fc085025489c'}
RECEIPTS={A:'0bbd807f1d25351f5da2b71dbf162ff1c937c56e48ea3093b6bf09e7fcea09cb',
          E:'769c25ccdf2042b247b64df03d61b97cfd1a8661d40ca5afe6f7a936358114ab',
          V:'74f278aaba54ed3baf6dcc1d7f93980853a5d1675a87b55b7eab34c91a9d7068'}
FILES='CONTRACT.md release117.py build117.py preflight117.py run117.py reload117.py package117.py'.split()
def need(test,why):
    if not test:raise ValueError(why)
def root(arg):
    t=Path(arg)
    need(t.resolve()==t and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p117\.[A-Za-z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private root')
    return t
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def put(p,obj):p.write_bytes((json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode())
def hashes(p):return {str(x.relative_to(p)):sha(x) for x in sorted(p.rglob('*')) if x.is_file()}
def pins(p,fixture):
    expected={'jobs':FJOB if fixture else JOB,'plan':FPIN if fixture else PIN,'parent':ANCHOR,'state':STATE,'policy':MODEL}
    need(all(sha(p/(k+'.json'))==h for k,h in expected.items()),'five approved inputs')
    plan=read(p/'plan.json')
    need(plan['episode']==(TEST if fixture else KEY) and plan['parent']==PARENT and plan['previous']==ANCHOR and
         (plan['step'],plan['seed'],plan['cursor'])==(9,110,204),'parent, step and stream')
    return expected

def identity(p,fixture):
    import plan116 as h
    pins(p,fixture)
    h.check(p,fixture)
    need(h.NATIVE==frozenset([PIN]) and h.TESTS=={'fixture':FPIN},'release authority')
    src=read(p/'source.json')
    need(src['baseCommit']==COMMIT and all(src['archives'][k]==v for k,v in PACKS.items()),'build roots')
    for k,hsh in RECEIPTS.items():need(sha(p/'chain'/(k+'.json'))==hsh,'receipt '+k)
    v=read(p/'chain'/(V+'.json'))
    a=read(p/'chain'/(A+'.json'))
    need(v['source']==PACKS[A] and v['episode']==a['episode']=='p115-27255-01' and v['step']==[8,9] and
         v['cursor']==[160,204] and v['updates']==1 and v['activeAuthorization'] is False and
         v['checkpoint']==v['files']['state-9.json']==STATE and v['files']['model-9.json']==MODEL and
         a['decoded']['draws']==44 and a['decoded']['next']==204 and a['reward']==v['reward']==-1,'consumed parent')
    build=read(p/'build117.json')
    for rel,d in build['inputs'].items():need(sha(p/rel)==d,'compiler input '+rel)
    need(build['productionDefines']==[] and build['realPlan']==PIN and build['fixturePlan']==FPIN and
         build['host']=='6e837e799404788f3d470df9e3739c45ca7482614bec008cdc16a321d6c20888' and
         build['dda']==src['dda']=='2af4145a79e24392a7d015070bcf3744b505754746f42a6e02b893548bda25e4','compiled release')
    trust=(p/'source/Trust116.cs').read_text()
    need(trust.count(PIN)==trust.count(FPIN)==1 and PIN in trust.split('#else')[1] and
         FPIN in trust.split('#else')[0] and '#define OFFLINE116' not in (p/'entry.cs').read_text(),'trust scopes')
    engine=read(p/'engine.json')
    need(engine['Probe.dll']==build['fixture' if fixture else 'entry'] and engine['Probe']==build['host'],'host and entry')
