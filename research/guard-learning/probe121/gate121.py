"""Immutable independent release. Neither history nor a proposed job can grant a run."""
import sys,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE if (HERE/'contract.py').exists() else HERE.parent/'probe120'))
from contract import *
B='probe120-offline-20261214-4nOEnsfB'
ARCHIVES={**PACKS,B:'6ce17a4299f19557c6ca7a4b699706028e1f088fe3911c9060c434af77af0f4d'}
HOME=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
PERMIT='d31126c6b5c3d44880a59ed62e7997600433eb675b3c9190ab227c7ed84812e8'
PLAN='019b722caa208b2b7eece4c5f2b8cf076727361ae041eef57994366141d2f89a'
TEMPLATE='d3a4733d0823a57d64eaed45b2dd92b1e0b2f2a18d3076a0b7edc6b551390fa0'
BASE120='c9096b84f637e767aa4a12ac0421f8e0a8858de36a2012704ffb1f616ef1ce10'
FROZEN='0525f1f00196247c9c6e9f87a83777f90e0e45e69ecaca80f732c6ef2bdcfdbc'
RECEIPT='d9718457049aae3a2ff1060484d4bccaae22ae9530e3a90effca05f24aa970ed'
LINE='004df3684c989f37be8bb1a1811a6b92484d93bacc361906a5399b7f96dc39a9'
PAIR='p121-27255-01'
NATIVE_SCOPE='native-development-evaluation'
OLD='3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754'
BRIDGE='b65a62f0f67b2aabb65eef446502f6a31d9e2f8600399e7ecb715680d2a8a754'
DDAFILE='LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
FILES121='permit.json gate121.py Binding.cs build121.py review121.py run121.py verify.sh CONTRACT.md'.split()
def root(s):
    t=Path(s)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p121\.[a-zA-Z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private')
    return t

def release(p,test=False):
    h=p/'history'
    plan=read(h/'base120.json')
    need(pin(h/'base120.json')==key(plan)==BASE120 and plan==schedule(p) and
         pin(h/'freeze120.json')==FROZEN and pin(h/'receipt120.json')==RECEIPT and
         pin(h/'lineage.json')==LINE and pin(h/'jobs.json')==PINS['jobs'] and
         pin(h/'collection.json')==PINS['receipt'] and pin(h/'model.json')==MODEL and
         pin(h/'state.json')==STATE and pin(h/'update.json')==UPDATE and pin(p/'probe109/policy.json')==OLD
         and pin(p/'source/route-v6.json')==WEIGHTS and pin(p/'source/ChoiceBridge.cs')==BRIDGE,'frozen ancestors')
    links=read(h/'lineage.json')['links']
    need(len(links)==2 and key(links[-1]['model'])==MODEL and key(links[-1]['state'])==STATE,'lineage')
    plan.update(scope=NATIVE_SCOPE,development=True,jobs=plan['jobs'][:2])
    for j in plan['jobs']:
        j.update(scope=NATIVE_SCOPE,pair=PAIR,episode=PAIR+'-'+j['arm'])
        if j['stream']:j['stream']['pair']=PAIR
    r=dict(baseline=WEIGHTS,batch=1,contract=RECEIPT,engineStarts=2,jobDigests=list(map(key,plan['jobs'])),
        model=MODEL,plan=key(plan),retries=0,schema='route-eval-permit/1',source=PINS['receipt'],state=STATE,
        template=PINS['jobs'],training=False,updates=0)
    need(key(plan['scenario'])==TEMPLATE and key(plan)==PLAN and key(r)==PERMIT==pin(p/'source/permit.json')
         and read(p/'source/permit.json')==r,'external release')
    if test:
        plan.update(scope='fixture-eval121',jobs=schedule(p,True)['jobs'])
        r=dict(schema='bcl-only/121',plan=key(plan),engineStarts=0,jobDigests=list(map(key,plan['jobs'])),training=False)
    return plan,r

def check(plan,grant,jobs,test):
    expected,permit=jobs
    need(key(grant)==key(permit) and key(plan)==key(expected)==grant['plan'] and
         grant['engineStarts']==(0 if test else 2) and [j['arm'] for j in plan['jobs']]==['N','L'] and
         grant['jobDigests']==list(map(key,plan['jobs'])) and not plan['native'] and not plan['training'] and
         not any(j['authorized'] or j['trainable'] for j in plan['jobs']),'plan or grant')

def deployed(plan,j,build):
    return [dict(plan['scenario'],episode=j['episode'],build=build)]
def binding(j,r,job):
    return dict(episode=j['episode'],source=j['source'],model=j['model'],stream=j['stream'],arm=j['arm'],
        job=key(j),deployment=key(job),plan=r['plan'],permit=key(r),state=STATE if j['arm']=='L' else None,
        baseline=WEIGHTS,cursor=0,trainable=False,authorized=False)

def sentinel(p):
    # A separately pinned observation BEFORE preflight. No current installation file
    # may replace its staged counterpart. Both source maps remain in evidence.
    x=read(p/'source.json')['base']
    need(key(x)=='c5f0700b4a7c0e17c0b481dd5ddd14b7fbb1f7eccf8176f0165b6a66e39b6225' and
         x==read(p/'history/source.json')['base'] and
         pin(p/'history/engine.json')=='f01b05ce63f00279d4b8031acf462c6b560811a4920a2be48483d3014f363029','119 original')
    return dict(x,config='edd5742e40df4d03e4f33caf44f38367935eedc6d6455ecfb114fbd1fdc9ebc3',
        data='6f2f1083844f5a044a6d35cdb060c775ee68ff8856ddb52b98847eef6e2f4e75')
