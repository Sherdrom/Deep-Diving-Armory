"""R125 is a fixed two-key release. No input can grant extra starts."""
import os,re,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE if (HERE/'contract.py').exists() else HERE.parent/'probe120'))
from contract import encode,key,sha,pin,need,read,write,hashes,strict,RULE,WEIGHTS
ARCH=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
ARCHIVE='probe124-stop-20261214-v2L7yXu2.zip'
HASH='5ae88beba2cfe981f6d97a0f6e89bd9c222d11f8faa2db63a769ff7b76c1bce2'
FREEZE='9f368b003d2afa707ca97b41784b82d678522bcb8c11eee6527cb622c6f51a56'
RECEIPT='5d03bac47600bf60fc53b3302e707fd6b816626a651ecb46875b953dd83b3f0a'
PLAN='7f5e39c420a326c516200a7367070f1bbd22e8d508f99895b061a8cb623456ff'
PERMIT='fc8e5ede074fc4493573e1c06f3288f7f2e636a2584b86b3cb6f1756a14cd548'
DDA='0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d'
DDAFILE='LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
KEYS=['P1','P2']
WAVES=[[0,1]]
SCOPE='native-staggered-resource'
FILES='build125.py spec125.py batch.py meter.py check125.py permit.json CONTRACT.md verify.sh'.split()
LIMITS=dict(disk=12*2**30,pressure=1,physical=12*2**30,rss=2560*2**20,one=1536*2**20,
            total=900,process=600,watch=565,load=177,gate=24,grace=5)
def root(path):
    t=Path(path)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p125\.[a-zA-Z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private')
    need(not (t/'evidence/native/freeze.json').exists() and not (t.parent/('dda-p125-spent-'+PERMIT)).exists(),'consumed')
    return t

def plan_for(o):
    jobs=[dict(o['jobs'][0],scope=SCOPE,episode='p125-27255-'+k+'-N',ordinal=i) for i,k in enumerate(KEYS)]
    o=dict(o,schema='staggered-resource/1',scope=SCOPE,jobs=jobs,waves=WAVES,delayMs=4000)
    need(key(o)==PLAN,'approved plan')
    return o

def release(p,test):
    h=p/'history'
    prev=read(h/'receipt124.json')
    need(pin(h/'receipt124.json')==RECEIPT and prev['status']=='STOP' and
         prev['plan']==pin(h/'plan124.json') and prev['freeze']==FREEZE==pin(h/'freeze124.json'),'history')
    o=plan_for(read(h/'plan124.json'))
    grant=dict(baseline=pin(p/'source/route-v6.json'),batch=1,contract=pin(h/'receipt120.json'),engineStarts=2,
          jobDigests=list(map(key,o['jobs'])),model=None,plan=key(o),retries=0,schema='staggered-resource-permit/1',
          source=pin(h/'collection.json'),state=None,template=pin(h/'jobs.json'),training=False,updates=0,maxGames=2,
          maxParallel=2,gamesPerProcess=1,sourceBatch=RECEIPT)
    need(key(grant)==PERMIT==pin(p/'source/permit.json') and grant==read(p/'source/permit.json') and
        o['scenario']=={k:v for k,v in read(h/'jobs.json')[0].items() if k!='episode'} and o['native']==o['training']==[] and
        all(not j['authorized'] and not j['trainable'] and j['arm']=='N' and j['source']=='native-route-v6'
            and j['model']==j['stream']==j['pair']==None for j in o['jobs']),'independent authority')
    if test:
        o.update(scope='fixture',jobs=[dict(j,scope='fixture',episode='dry-'+j['episode']) for j in o['jobs']])
        grant=dict(schema='bcl/125',engineStarts=0,plan=key(o),training=False,jobDigests=list(map(key,o['jobs'])))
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
