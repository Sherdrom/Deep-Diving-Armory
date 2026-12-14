"""Exclusive 127-E developer diagnostic. No legacy permit or caller-provided jobs."""
import os,re,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE if (HERE/'contract.py').exists() else HERE.parent/'probe120'))
from contract import encode,key,sha,pin,need,read,write,hashes,strict,RULE,WEIGHTS
ARCH=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
ARCHIVE='probe125-stop-20261214-IOagH2Mw.zip'
HASH='3f25eaa99833c6258d4e270fb8286ae6eb5c50339c68f9da0639fd1f9e5bd721'
FREEZE='1ad873b626c584351944bcbe3bdb2d8ca9dd707866e071464d296db8f148a18e'
RECEIPT='9c410917334f35463828070f403e2313bcd9d1450e453529736aa7fe0abab76a'
GUARD='4e922531499faae19953d3b31d850bfd21c10ea2de7e6105bc6ed99a82b4a95e'
PLAN='1b55c5f7b13a3d267b69e2a192df7fe5202227f65ec83a75029094cec068de22'
PERMIT='a2ad2bbdd487648d24c777240ba38443b9f2c06c71dd24b7bc5707e4941297de'
DDA='0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d'
DDAFILE='LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
KEYS=['P1','P2']
SCOPE='native-staggered-pressure'
SOURCES='assemble.py adapt.py spec127.py offline.py permit.json README.md verify.sh'.split()
FILES=SOURCES+['batch.py','macos_pressure.py','meter.py','check127.py']
LIMITS=dict(disk=12*2**30,pressure=GUARD,physical=12*2**30,rss=2560*2**20,one=1536*2**20,
            total=900,process=600,watch=565,load=177,gate=24,grace=5)


def root(path):
    t=Path(path)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-probe127\.[a-zA-Z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private')
    need(not (t/'evidence/native/freeze.json').exists() and not (t.parent/('dda-p127-spent-'+PERMIT)).exists(),'consumed')
    return t


def plan_for(o):
    jobs=[dict(x,scope=SCOPE,episode='p127-27255-'+k+'-N') for x,k in zip(o['jobs'],KEYS)]
    o=dict(o,schema='macos-pressure/1',scope=SCOPE,jobs=jobs,guard=GUARD)
    need(key(o)==PLAN,'approved plan')
    return o


def release(p,test):
    h=p/'history'
    prev=read(h/'receipt125.json')
    need(pin(h/'receipt125.json')==RECEIPT and prev['status']=='STOP' and prev['allReaped'] and
         prev['plan']==pin(h/'plan125.json') and prev['freeze']==FREEZE==pin(h/'freeze125.json'),'history')
    o=plan_for(read(h/'plan125.json'))
    grant=dict(baseline=pin(p/'source/route-v6.json'),batch=1,contract=pin(h/'receipt120.json'),engineStarts=2,
          jobDigests=list(map(key,o['jobs'])),model=None,plan=key(o),retries=0,schema='macos-pressure-permit/1',
          source=pin(h/'collection.json'),state=None,template=pin(h/'jobs.json'),training=False,updates=0,maxGames=2,
          maxParallel=2,gamesPerProcess=1,sourceBatch=RECEIPT,guard=GUARD)
    need(pin(p/'source/macos_pressure.py')==GUARD and key(grant)==PERMIT==pin(p/'source/permit.json')
         and grant==read(p/'source/permit.json') and o['scenario']=={k:v for k,v in read(h/'jobs.json')[0].items() if k!='episode'}
         and o['native']==o['training']==[] and all(not j['authorized'] and not j['trainable'] and j['arm']=='N'
         and j['source']=='native-route-v6' and j['model']==j['stream']==j['pair']==None for j in o['jobs']),'authority')
    if test:
        o.update(scope='fixture',jobs=[dict(j,scope='fixture',episode='dry-'+j['episode']) for j in o['jobs']])
        grant=dict(schema='bcl/127',engineStarts=0,plan=key(o),training=False,jobDigests=list(map(key,o['jobs'])))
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
