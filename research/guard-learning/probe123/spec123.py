"""Rebuild from the independently reviewed predecessor. Nothing in a capture grants permission."""
import sys,re,os
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE if (HERE/'contract.py').is_file() else HERE.parent/'probe120'))
from contract import encode,key,sha,pin,need,read,write,hashes,strict,RULE,WEIGHTS
ARCH=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
ARCHIVE='probe122-partial-20261214-X4obQemM.zip'
HASH='b74b41947fc56cfdcfc7c596178222274d44c657a4dbaae46eaf75735962da43'
FREEZE='e3c11729394566475fb2f0649c13c3cb63d7c473c7454b2e4463b6b86402c5b3'
RECEIPT='f350cecd1e5cb46b61a47e7707e503995a2a470bb44fbec4e01371a0a137cbfa'
PLAN='a82249a1ef9641aab79ff6bc03bd543730aedfd5074d7440850f2797cc96913e'
PERMIT='27f77b49c1b38210eac9b718013b49a0f2b520804604a7e8f4c38c4f2f47269b'
SCOPE='native-retention-diagnostic'
GAME='p123-27255-01-N'
DDA='0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d'
DDAFILE='LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
FILES='build123.py spec123.py Paths.cs GraphCases.cs Inventory.cs review123.py permit.json CONTRACT.md verify.sh'.split()

def root(name):
    t=Path(name)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p123\.[a-zA-Z0-9]{8}',t.name)
        and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private')
    need(not (t/'evidence/native/freeze.json').exists(),'sealed')
    return t

def release(p,test):
    h=p/'history'
    o=read(h/'plan122.json')
    prev=read(h/'receipt122.json')
    need(pin(h/'receipt122.json')==RECEIPT and prev['status']=='PARTIAL' and
         prev['plan']==pin(h/'plan122.json') and prev['freeze']==FREEZE==pin(h/'freeze122.json'),'history')
    o.update(jobs=[dict(o['jobs'][0],episode=GAME,scope=SCOPE)],scope=SCOPE,schema='retention-probe/1')
    grant=dict(baseline=pin(p/'source/route-v6.json'),batch=1,contract=pin(h/'receipt120.json'),engineStarts=1,
               jobDigests=list(map(key,o['jobs'])),model=None,plan=key(o),retries=0,schema='retention-probe-permit/1',
               source=pin(h/'collection.json'),state=None,template=pin(h/'jobs.json'),training=False,updates=0,maxGames=1,previous=RECEIPT)
    j,=o['jobs']
    need(key(o)==PLAN and key(grant)==PERMIT==pin(p/'source/permit.json') and grant==read(p/'source/permit.json')
        and o['scenario']=={k:v for k,v in read(h/'jobs.json')[0].items() if k!='episode'} and
        not j['authorized'] and not j['trainable'] and j['arm']=='N' and j['source']=='native-route-v6'
        and j['model']==j['stream']==j['pair']==None,'independent authority')
    if test:
        o.update(scope='fixture-residency',jobs=[dict(j,scope='fixture-residency',episode='proof-'+GAME)])
        grant=dict(schema='bcl-retention/123',engineStarts=0,plan=key(o),training=False,jobDigests=list(map(key,o['jobs'])))
    return o,grant,[dict(o['scenario'],episode=x['episode'],build=DDA) for x in o['jobs']]

def check(p,test):
    f=p/('dry' if test else 'native')
    expected=release(p,test)
    for k,v in zip(('plan','permit','jobs'),expected):need(pin(f/(k+'.json'))==key(v),k+' mismatch')
    return expected
