"""111/engineering files are never consulted. Data-only pins and 112-V fixture ledger."""
import hashlib
import io
import json
import math
import sys
import zipfile
from pathlib import Path

VERSION = 'whole-return-oracle/112-V.1'
SNAPSHOT = '0912ba9853856331891727ff795d4d21b946ba08'
ZIP = 'policy110-20261214-8FdRtjJx.zip'
ARCHIVE = Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'/ZIP
ZSHA = '0db9e89df6bbcd409c725f043dbf2bb243964b6686278937e2584d7c5e7c7996'
RECEIPT = 'e01bed9357ac39b51cd03dc696ebd5246e18f076fac999b6b090568404b64d91'
STATE = '46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9'
MODEL = '845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6'
FREEZE = 'fb5668ead217730712b2a1e68f72381aad118c6d318487dbd66a14327f9823e1'
HERE = Path(__file__).resolve().parent
CODE = ['vectors.py','reference.py','review.py','inspect112.py']
TOL = 2e-12
EPS = 1e-5
# Each tuple is (frame, seat, published case, issued). For delivery/cache
# the last entry references an earlier event by zero-based ordinal in this episode.
SCHEDULE = [
    ('long',1,[(1,0,'empty',None),(1,1,'anchor',True),(1,0,'mask',True),
               (2,1,'delivery',1),(2,1,'one',False),(3,0,'twin',True),
               (3,1,'reverse',True),(4,0,'cache',5),(4,0,'tri',False),
               (5,1,'only',True),(6,0,'wide',True),(6,1,'swap',False),
               (7,1,'delivery',9),(7,1,'mask',True),(8,0,'anchor',True)]),
    ('short',-1,[(1,1,'reverse',False),(2,0,'tri',True),(3,0,'delivery',1),(3,0,'empty',None)]),
    ('forced',1,[(1,0,'one',True),(1,0,'only',False),(2,1,'empty',None),(3,1,'one',True)]),
    ('quiet',-1,[])]
# Single-field changes on the very same data, never new queries. Event indices include side events.
FAULTS = [
    ('version','schema','wrong'),
    ('snapshot','policy','00'),
    ('checkpoint','state','00'),
    ('cursor','start',159),
    ('truncated','games/0/terminal/complete',False),
    ('unsigned','games/0/terminal/accepted',False),
    ('reward','games/0/terminal/reward',0),
    ('terminal-key','games/0/terminal/episode','short'),
    ('episode-order','games/1/episode','long'),
    ('event-count','games/0/events/14',{'delete':True}),
    ('cursor','games/0/events/2/output/counter',161),
    ('draw','games/0/events/1/output/draw',0.125),
    ('probability','games/0/events/2/output/probability',0.0),
    ('distribution','games/0/events/2/output/evaluation/probabilities/0',0.1),
    ('legal-mask','games/0/events/2/request/mask/0',True),
    ('legal-order','games/0/events/2/request/legal/0',101),
    ('disabled','games/0/events/2/output/index',0),
    ('duplicate-ticket','games/0/events/2/output/ticket',{'copy':'games/0/events/1/output/ticket'}),
    ('ticket-seat','games/0/events/2/output/ticket/seat','h1'),
    ('consumption','games/0/events/8/consumed',False),
    ('empty-action','games/0/events/0/output/index',0),
    ('forced-mass','games/0/events/9/output/probability',0.999),
    ('event-link','games/0/events/3/seat','h0'),
    ('event-link','games/0/events/7/binding','bad')
]


def need(ok,why):
    if not ok:
        raise ValueError(why)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def typesafe(x):
    if isinstance(x,dict):
        need(all(type(k) is str for k in x),'non-string key')
        for val in x.values():
            typesafe(val)
    elif isinstance(x,(list,tuple)):
        for v in x:
            typesafe(v)
    elif type(x) is float:
        need(math.isfinite(x),'non-finite')
    else:
        need(type(x) in (int,str,bool,type(None)),'type')


def compact(x):
    typesafe(x)
    return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)


def encoded(x):
    return (compact(x)+'\n').encode()


def parse(raw):
    def unique(pairs):
        need(len(dict(pairs))==len(pairs),'duplicate key')
        return dict(pairs)
    x=json.loads(raw,object_pairs_hook=unique)
    typesafe(x)
    return x


def write(p,x):
    with p.open('xb') as f:
        f.write(encoded(x))


def origin(archive):
    raw=archive.read_bytes()
    need(sha(raw)==ZSHA,'archive')
    hashes={}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        def get(k,pin):
            need(z.namelist().count(k)==1,'archive member')
            r=z.read(k)
            hashes[k]=sha(r)
            need(hashes[k]==pin,k)
            return r
        receipt=parse(get('receipt.json',RECEIPT))
        freeze=parse(get('freeze.json',FREEZE))
        finish=parse(get('finish.json','bbda53049b4750d660b0b80ccdf6371e99c0f8c22a155ca6ed7b2e798dcb6cc3'))
        for path in ['policy110/head.py','policy110/Residual.cs','policy110/task.py',
                     'policy110/CONTRACT.md','probe109/Policy.cs','probe109/policy.json']:
            get(path,freeze['sources'][path])
        state=parse(get('primary/state-8.json',STATE))
        model=parse(get('primary/model-8.json',MODEL))
        get('replica/model-8.json',MODEL)
        get('replica/state-8.json',STATE)
    need(receipt['status']=='PASS' and receipt['scope']=='synthetic-only' and
         receipt['nativeAcceptance'] is False and receipt['freeze']==finish['freeze']==FREEZE and
         receipt['final']==receipt['chain'][8]==MODEL and finish['final']==STATE,'provenance')
    need(state['schema']=='six-checkpoint/1' and state['policy']==sha(encoded(state['model']))==MODEL
         and state['step']==model['step']==8 and model['parent']==receipt['chain'][7]
         and model['schema']=='ordered-six-residual/1' and model['base']==[1,0,0,4,1,0.5]
         and state['cursor']==receipt['draws']==160 and state['seed']==110
         and len(model['theta'])==len(state['velocity'])==64 and all(abs(x)<=4 for x in model['theta'])
         and any(state['velocity']) and state['optimizer']==freeze['optimizer'],'frozen state')
    return hashes,freeze['cases'],model


def design(archive):
    hashes,cases,model=origin(archive)
    plan=dict(schema=VERSION,snapshot=SNAPSHOT,archive=ZSHA,members=hashes,code={k:sha((HERE/k).read_bytes()) for k in CODE},
              fixtures=SCHEDULE,failures=FAULTS,matrices=sha(encoded(cases)),start=160,seed=110,
              rule='ordered sample/110/counter; all fresh port consumes including empty and forced; cache/delivery no draw',
              normalization='sum log-policy derivatives per episode, times one signed return, mean over all four including quiet',
              noSignal='forced + quiet sub-batch from same ledger, return SKIP_NO_SIGNAL; no optimizer step',
              sign='negate existing returns at fixed actions. No sampling or additional episodes',
              bounds=dict(forward=TOL,gradient=TOL,centralMaxStrict=1e-8,epsilon=EPS),
              budget=dict(sequences=4,requests=19,negative=len(FAULTS),primary=1,independent=1),
              authorization=False,syntheticOnly=True)
    return plan,cases,model


def locked(p,archive):
    plan,cases,model=design(archive)
    need((p/'design.json').read_bytes()==encoded(plan),'design drift')
    return cases,model


if __name__=='__main__':
    folder=Path(sys.argv[1])
    plan,_,_=design(Path(sys.argv[2]) if len(sys.argv)>2 else ARCHIVE)
    write(folder/'design.json',plan)
    print('SEALED',sha(encoded(plan)))
