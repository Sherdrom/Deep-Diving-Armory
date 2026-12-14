"""Two finite diagnostic worlds. External pin and exact N-only contract."""
import sys,os,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE if (HERE/'contract.py').exists() else HERE.parent/'probe120'))
from contract import encode,key,sha,pin,need,read,write,hashes,strict,RULE,WEIGHTS
A='probe121-stop-20261214-EykU9Zht'
B='probe108-20261214-uj4IVRne'
ARCHIVES={A:'d16cb8683f0000b6ddca24f3d37968f9af94ea8fbfb967b13750259bbcffe8f8',
          B:'1330f381e6bd5c2a1ba0e744c3909a02eab2d702df1c34ce11aa6331cf0c9e46'}
ARCH=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
PERMIT='145c2876d41502ec7fa9acf1623302ddf5e72da71015e36a07f1a20842ceefd3'
PLAN='065928e86c2fbf41a050f2e513299a1249bcaf20f079789099c8b326ef2abf1a'
OLD='019b722caa208b2b7eece4c5f2b8cf076727361ae041eef57994366141d2f89a'
DENIAL='44e59decc342d884f5b57d5b700a948700ea7ebe4ed7f29804224e7e7ad899a9'
DDA='0fc717482d4bf7c59f3293f77c39baf15b4a61d8d4e1e259474fab36422d108d'
DDAFILE='LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
SCOPE='native-residency-diagnostic'
GAMES=['p122-27255-01-N','p122-27255-02-N']
FILES='permit.json spec122.py build122.py Resident.cs Cleanup.cs Flow.cs audit122.py run122.py verify.sh CONTRACT.md'.split()
def root(path):
    t=Path(path)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p122\.[a-zA-Z0-9]{8}',t.name)
        and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private')
    return t

def release(p,test):
    h=p/'history'
    o=read(h/'plan121.json')
    need(pin(h/'plan121.json')==OLD and pin(h/'denial121.json')==DENIAL and read(h/'denial121.json')['status']=='STOP'
        and pin(h/'diagnostic108.json')=='c1ee34d1856ab487ac7fed346b3824c5d569caf96270ff84afc382518194051e','frozen origins')
    n=o['jobs'][0]
    o.update(jobs=[dict(n,ordinal=i,pair=None,episode=e,scope=SCOPE) for i,e in enumerate(GAMES)],
             scope=SCOPE,schema='resident-probe/1',comparison=None)
    grant=dict(baseline=pin(p/'source/route-v6.json'),batch=1,contract=pin(h/'receipt120.json'),engineStarts=1,
               jobDigests=list(map(key,o['jobs'])),model=None,plan=key(o),retries=0,schema='resident-probe-permit/1',
               source=pin(h/'collection.json'),state=None,template=pin(h/'jobs.json'),training=False,updates=0,maxGames=2)
    need(key(o)==PLAN and key(grant)==PERMIT==pin(p/'source/permit.json') and grant==read(p/'source/permit.json')
        and o['scenario']=={k:v for k,v in read(h/'jobs.json')[0].items() if k!='episode'} and
        all(not j['authorized'] and not j['trainable'] and j['arm']=='N' and j['source']=='native-route-v6'
            and j['model']==j['stream']==j['pair']==None for j in o['jobs']),'independent authority')
    if test:
        o.update(scope='fixture-residency',jobs=[dict(j,scope='fixture-residency',episode='fixture2-'+j['episode']) for j in o['jobs']])
        grant=dict(schema='bcl-residency/122',engineStarts=0,plan=key(o),training=False,jobDigests=list(map(key,o['jobs'])))
    return o,grant,[dict(o['scenario'],episode=j['episode'],build=DDA) for j in o['jobs']]

def check(p,test):
    f=p/('dry' if test else 'native')
    expected=release(p,test)
    for k,v in zip(('plan','permit','jobs'),expected):need(pin(f/(k+'.json'))==key(v),k+' mismatch')
    return expected

def once(s,a,b):
    need(s.count(a)==1,'anchor '+a[:50])
    return s.replace(a,b)

def section(s,a,b,repl=''):
    return once(s,s[s.index(a):s.index(b,s.index(a))],repl)
