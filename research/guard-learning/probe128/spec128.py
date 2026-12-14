"""Single-use release for a pair. An observed result cannot supply a grant."""
import os,sys,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import chain
from contract import encode,key,sha,pin,need,read,write,hashes,strict,RULE,WEIGHTS
ARCH=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
ARCHIVE='probe127-pass-20261214-STuXVHZe.zip'
HASH='8d361a062e0473775ff3c467cf17fbbbd6a0f42abec0fec49218c6bd2c4b1331'
FREEZE='b1bfeb2edf2c9f68ef1ac5db14d3bc7fba64e49baa901a768389216bdfcbb51c'
RECEIPT='2c678d5cedafac9093d4294dcc86f4f1ac0fe1c40b9aeea5416582486019f123'
GUARD='4e922531499faae19953d3b31d850bfd21c10ea2de7e6105bc6ed99a82b4a95e'
DDA='0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d'
DDAFILE='LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
KEYS=['P1','P2']
BATCH='p128-27255-pair-01'
GAMES=['p128-27255-P1-L','p128-27255-P2-L']
TREE='cbff7555077e482dd8ad35d844dac4541fcd434495a356c9ca8d4ba9fd9f2d50'
EDGES=['4b5796724a08a509e9e49d5bb22aa2cfad82d681d3f38cef50fa168df06fcb92',
       'e87b394672184f66d3253a5644b6ad8735d6e20a1d5231724b55e735ee95dba9',
       'f6e75dc4903aa72c33af4229f23a7d9742cca105c32c685ab3cd8d978a5621e3']
PARENT,MODEL=chain.PARENT,chain.MODEL
START=229
SOURCES='assemble.py adapt.py spec128.py policy.py chain.py export.py cases.py permit.json README.md verify.sh'.split()
FILES=SOURCES+['batch.py','macos_pressure.py','meter.py','check128.py','offline.py','lineage.py','Resident.cs']
LIMITS=dict(disk=12*2**30,pressure=GUARD,physical=12*2**30,rss=2560*2**20,one=1536*2**20,
            total=900,process=600,watch=565,load=177,gate=24,grace=5)

def root(path):
    t=Path(path)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-probe128\.[a-zA-Z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private')
    need(not (t/'evidence/native/freeze.json').exists() and not (t.parent/('dda-p128-spent-'+PERMIT)).exists(),'consumed')
    return t

def plan_for(o,test=False):
    tag='fixture' if test else 'native'
    batch=('fixture-' if test else '')+BATCH
    jobs=[dict(x,ordinal=i,arm='L',scope=tag,pair=batch,episode=('fixture-' if test else '')+GAMES[i],
               model=MODEL,source='sampled-residual',stream=dict(seed=110,start=START,stride=2,slot=i))
          for i,x in enumerate(o['jobs'])]
    return dict(o,schema='striped-capture/1',scope=tag,batch=batch,jobs=jobs,source='fixture' if test else 'native-reviewed',
        guard=GUARD,lineage=TREE,step=11,seed=110,cursor=START,depth=3,model=MODEL,state=PARENT,
        parent='adccd5fc672b6a8698bd0ebd7d9f476f0d8a0d07fe380bf8d9f2bff62ea93265',
        previous='77ca2fc889f95d31877b6d11b7f9feae745af37821cd91051eb4a72481755e84')

def grant(o,test):
    return dict(schema='striped-capture-permit/1',plan=key(o),batch=o['batch'],jobDigests=list(map(key,o['jobs'])),
        state=PARENT,model=MODEL,guard=GUARD,lineage=TREE,prior=RECEIPT,source=chain.R120,seed=110,start=START,stride=2,
        engineStarts=0 if test else 2,maxParallel=2,maxGames=2,gamesPerProcess=1,delayMs=4000,retries=0,
        training=False,updates=0,fixture=test)

PLAN='544e59fd13661424248d2900b6b064050052a59237500416d981d8bffd112a49'
PERMIT='2087d5fed6b8d7e7ed7da0257264b7f3ff7d2d8eabcdecba008ad0162eb90f4e'

def release(p,test):
    h=p/'history'
    old=read(h/'receipt127.json')
    need(pin(h/'receipt127.json')==RECEIPT and old['status']=='PASS' and
         old['plan']==pin(h/'plan127.json') and old['freeze']==FREEZE==pin(h/'freeze127.json'),'127 history')
    o=plan_for(read(h/'plan127.json'),test)
    g=grant(o,test)
    need(pin(p/'source/macos_pressure.py')==GUARD and pin(p/'source/route-v6.json')==WEIGHTS and
         pin(p/'source/permit.json')==PERMIT and (test or (key(o)==PLAN and key(g)==PERMIT)) and
         o['native']==o['training']==[] and o['scenario']=={k:v for k,v in read(h/'jobs.json')[0].items() if k!='episode'}
         and len(o['jobs'])==2 and o['scenario']['seed']==27255 and o['scenario']['lifeRule']==RULE,'grant')
    return o,g,[dict(o['scenario'],episode=x['episode'],build=DDA) for x in o['jobs']]

def authority(o):
    a=dict(schema='lineage-release/1',root='46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9',
           edges=dict.fromkeys(EDGES,'native'),fixture=[],native=[])
    a[o['scope']]=[key(o)]
    return a

def assets(p,test):
    f=p/('dry' if test else 'native')
    return {**{name+'.json':p/'chain'/(name+'.json') for name in ('model','state','parent','original','lineage')},
            'authority.json':f/'authority.json'}

def check(p,test):
    f=p/('dry' if test else 'native')
    o,g,jobs=release(p,test)
    for k,v in zip(('plan','permit','jobs','authority'),(o,g,jobs,authority(o))):
        need(pin(f/(k+'.json'))==key(v),k+' mismatch')
    return o,g,jobs

def parent(p):
    tree,prior,cp=chain.verify(p,EDGES)
    need(key(tree)==TREE and all(pin(p/'chain'/(n+'.json'))==key(x)
         for n,x in [('state',cp),('model',cp['model']),('parent',prior)]) and
         pin(p/'chain/original.json')=='3bee3c8ac628b59c90706660ab0e7a017861a1b92ea93c4f7e514898d14ea754','policy inputs')
    return cp

def consumption(z):
    return dict(plan=z['plan'],permit=z['permit'],freeze=key(z),jobs=z['deployment'],slots=key(z['slots']))

def individual(z,i):
    return dict(consumption(z),ordinal=i,slot=key(z['slots'][i]))
