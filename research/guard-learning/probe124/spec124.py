"""R124 is a fixed four-key release. No input can grant extra starts."""
import os,re,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE if (HERE/'contract.py').exists() else HERE.parent/'probe120'))
from contract import encode,key,sha,pin,need,read,write,hashes,strict,RULE,WEIGHTS
ARCH=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
ARCHIVE='probe122-partial-20261214-X4obQemM.zip'
HASH='b74b41947fc56cfdcfc7c596178222274d44c657a4dbaae46eaf75735962da43'
FREEZE='e3c11729394566475fb2f0649c13c3cb63d7c473c7454b2e4463b6b86402c5b3'
RECEIPT='f350cecd1e5cb46b61a47e7707e503995a2a470bb44fbec4e01371a0a137cbfa'
PLAN='dd8af2510241e66774b9f1389460fd995ac0ed396c86cad9e2f76e54086b26ef'
PERMIT='e29e3aadff5a9fba28eeac97c91b71bd5abc4ae3ff8a84411697fa2b3203449f'
DDA='0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d'
DDAFILE='LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
KEYS=['S1','S2','P1','P2']
WAVES=[[0],[1],[2,3]]
SCOPE='native-process-throughput'
FILES='build124.py spec124.py batch.py derive.py inspect124.py permit.json CONTRACT.md verify.sh'.split()
LIMITS=dict(disk=12*2**30,pressure=1,physical=12*2**30,rss=2560*2**20,one=1536*2**20,
            total=900,process=600,watch=565,load=177,gate=24,grace=5)
def root(path):
    t=Path(path)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p124\.[a-zA-Z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private')
    need(not (t/'evidence/native/freeze.json').exists() and not (t.parent/('dda-p124-spent-'+PERMIT)).exists(),'consumed')
    return t

def plan_for(o):
    jobs=[dict(o['jobs'][0],scope=SCOPE,episode='p124-27255-'+k+'-N',ordinal=i) for i,k in enumerate(KEYS)]
    o=dict(o,schema='process-throughput/1',scope=SCOPE,jobs=jobs,waves=WAVES)
    need(key(o)==PLAN,'approved plan')
    return o

def release(p,test):
    h=p/'history'
    prev=read(h/'receipt122.json')
    need(pin(h/'receipt122.json')==RECEIPT and prev['status']=='PARTIAL' and
         prev['plan']==pin(h/'plan122.json') and prev['freeze']==FREEZE==pin(h/'freeze122.json'),'history')
    o=plan_for(read(h/'plan122.json'))
    grant=dict(baseline=pin(p/'source/route-v6.json'),batch=1,contract=pin(h/'receipt120.json'),engineStarts=4,
          jobDigests=list(map(key,o['jobs'])),model=None,plan=key(o),retries=0,schema='process-throughput-permit/1',
          source=pin(h/'collection.json'),state=None,template=pin(h/'jobs.json'),training=False,updates=0,maxGames=4,
          maxParallel=2,gamesPerProcess=1,sourceBatch=RECEIPT)
    need(key(grant)==PERMIT==pin(p/'source/permit.json') and grant==read(p/'source/permit.json') and
        o['scenario']=={k:v for k,v in read(h/'jobs.json')[0].items() if k!='episode'} and o['native']==o['training']==[] and
        all(not j['authorized'] and not j['trainable'] and j['arm']=='N' and j['source']=='native-route-v6'
            and j['model']==j['stream']==j['pair']==None for j in o['jobs']),'independent authority')
    if test:
        o.update(scope='fixture',jobs=[dict(j,scope='fixture',episode='dry-'+j['episode']) for j in o['jobs']])
        grant=dict(schema='bcl/124',engineStarts=0,plan=key(o),training=False,jobDigests=list(map(key,o['jobs'])))
    return o,grant,[dict(o['scenario'],episode=x['episode'],build=DDA) for x in o['jobs']]

def check(p,test):
    f=p/('dry' if test else 'native')
    expected=release(p,test)
    for k,v in zip(('plan','permit','jobs'),expected):need(pin(f/(k+'.json'))==key(v),k+' mismatch')
    return expected

def consumption(z):
    return dict(plan=z['plan'],permit=z['permit'],freeze=key(z),jobs=z['deployment'],slots=key(z['slots']))
def individual(z,i):
    return dict(consumption(z),ordinal=i,slot=key(z['slots'][i]))
