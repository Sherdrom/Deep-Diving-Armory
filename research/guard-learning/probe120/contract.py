"""An offline-only evaluation release. No native or training authorization."""
from pathlib import Path
import hashlib,json,os

A='probe119-pass-20261214-8lH04Ivf'
V='native-resume-118V-EFN3iXHO'
PACKS={A:'15403749ada29a09d6dc693ed6c06000c4e48431666a467733ad082057597c83',
       V:'3cb786ab08b1762f47beb316e54bed18ae6111b1c3ba71239be23d66364ea4f0'}
PINS=dict(freeze='2e729d389ed9b131cf8b6ed85aa4d4ef45553ca319f419f65daa66750808f43b',
          receipt='46cedb78e391dbfb0ab35a23baaf6d52576c0ac4b4d5d7a67019b02b415f3cff',
          episode='656fa4cb045ccd023e53ef3a0b78da7147f5a211304829b63793225f6664daf3',
          bindings='99efc3953ac119c2cb665350c109ab3490dec0d510efab9ecc8d133fe9a940be',
          plan='d480cda7b4dd7f8b7889c65d015ef437dda08a4a469b2fd5c11a98d3f2b1db56',
          authority='1d0a41f503952d6ce00f15af25283521ab0c42afd4b66916dad18003ba028897',
          jobs='791010dcdd0456b6bc62bc38e8c5f288bb160e09e44c57a48f8ec417874634d1')
UPDATE='ebbb78bea91197748faf678537a95e99f9c59fbb1a8d578920895979cdf47f2c'
MODEL='adccd5fc672b6a8698bd0ebd7d9f476f0d8a0d07fe380bf8d9f2bff62ea93265'
STATE='77ca2fc889f95d31877b6d11b7f9feae745af37821cd91051eb4a72481755e84'
DDA='b78428e628e05f06466d0b93f236c0410115b3f9a5de5988e6464802c93f10f5'
WEIGHTS='ceee942113da58fc0913f2816d59931591d2ecc2f766ebc439dfb85a56a633f1'
SCOPE='fixture-evaluation'
RULE='n8-single-life/1'
NATIVE=frozenset()
ORDER=(('alpha','NL'),('beta','LN'),('zero','LN'),('both','NL'))
FILES='contract.py build.py PairPort.cs Fixture.cs reader.py suite.py verify.sh CONTRACT.md'.split()

def need(ok,msg):
    if not ok:raise ValueError(msg)
def encode(o):return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def pin(p):return sha(p.read_bytes())
def key(o):return sha(encode(o))
def strict(items):
    d=dict(items)
    need(len(items)==len(d),'duplicate key')
    return d
def read(p):return json.loads(p.read_bytes(),object_pairs_hook=strict)
def write(p,o):
    with p.open('xb') as f:f.write(encode(o))
def hashes(p):
    return {x.relative_to(p).as_posix():pin(x) for x in sorted(p.rglob('*')) if x.is_file()}
def scratch(path):
    t=Path(path)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and t.name.startswith('dda-p120.') and
         t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private scratch')
    return t

def schedule(p,dev=False):
    template=p/'history/jobs.json'
    need(pin(template)==PINS['jobs'],'119 source template')
    original,=read(template)
    need(original['lifeRule']==RULE and original['seed']==27255 and original['mode']=='N'
         and original['tier']==8 and original['rooms']==[71,71,40],'known development opening')
    scenario={k:v for k,v in original.items() if k!='episode'}
    jobs=[]
    def add(pair,arm):
        learned=arm=='L'
        jobs.append(dict(schema='route-eval-job/1',scope=SCOPE,ordinal=len(jobs),arm=arm,pair=pair,
            episode=('fixture-debug-' if dev else 'fixture-eval-')+pair+'-'+arm,
            scenario=key(scenario),opening=scenario['opening'],geometry=scenario['geometry'],
            source={'N':'native-route-v6','L':'sampled-residual','bare':'unobserved-control'}[arm],
            model=MODEL if learned else None,stream=dict(domain='pair-eval/1',seed=120,pair=pair,start=0) if learned else None,
            trainable=False,authorized=False))
    for pair,order in (ORDER[:1] if dev else ORDER):
        for arm in order:add(pair,arm)
    if not dev:add('alpha','bare')
    return dict(schema='paired-route-evaluation/1',scenario=scenario,jobs=jobs,native=[],training=[],
                scope=SCOPE,comparison='L-N',engineRandomnessLocked=False,development=dev)

def gate(plan,expected):
    need(plan.get('schema')=='paired-route-evaluation/1' and plan.get('scope')==SCOPE,'not an evaluation plan')
    need(not NATIVE and plan.get('native')==[] and plan.get('training')==[],'permissions')
    need(encode(plan)==encode(expected),'frozen pairing')
