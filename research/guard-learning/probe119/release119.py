"""Trust is an installed release, separate from all staged inputs. No enrollment here."""
import hashlib,json,os,re
from pathlib import Path

HERE=Path(__file__).resolve().parent
def need(test,why):
    if not test:raise ValueError(why)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def put(p,obj):p.write_bytes((json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode())
def hashes(p):return {str(x.relative_to(p)):sha(x) for x in sorted(p.rglob('*')) if x.is_file()}
def root(arg):
    t=Path(arg)
    need(t.resolve()==t and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p119\.[A-Za-z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private root')
    return t

R=read(HERE/'release.json')
N,F=R['native'],R['fixture']
PIN,FPIN=N['plan'],F['plan']
KEY,TEST=N['episode'],F['episode']
MODEL,STATE=R['model'],R['state']
PACKS,RECEIPTS=R['archives'],R['receipts']
A=R['edges'][0]['game']
FILES='CONTRACT.md release.json release119.py inputs119.py build119.py preflight119.py run119.py reload119.py package119.py report119.py'.split()

def external(pin):
    need(pin==N['authority']!=F['authority'],'external native anchor')

def pins(p,fixture):
    spec=F if fixture else N
    expected=dict(plan=spec['plan'],jobs=spec['jobs'],authority=spec['authority'],
                  state=STATE,policy=MODEL,lineage=R['lineage'])
    for name,h in expected.items():need(sha(p/(name+'.json'))==h,'approved '+name)
    plan=read(p/'plan.json')
    need(plan['episode']==spec['episode'] and plan['depth']==len(R['edges']) and
         sha(p/'parent.json')==plan['previous'] and read(p/'parent.json')['policy']==plan['parent'],'immediate parent')
    return dict(expected,parent=plan['previous'])

def chain(p):
    import plan116 as h
    tree=h.get(p/'lineage.json')
    previous=None
    for link,edge in zip(tree['links'],R['edges']):
        s,u=link['source'],link['update']
        need(s['kind']==u['kind']=='native' and h.digest([s,u])==edge['pin'],'native lineage')
        for row,name in [(s,edge['game']),(u,edge['update'])]:
            need(row['archive']==PACKS[name] and row['receipt']==RECEIPTS[name],'archive provenance')
        d,v=[h.get(p/'receipts'/(x['receipt']+'.json')) for x in (s,u)]
        need(d['episode']==s['episode']==v['episode'] and v['status']==d['status']=='PASS' and
             d['record']==s['record'] and d['updates']==0 and not d['authorized'] and
             v['updates']==1 and not v['activeAuthorization'] and v['source']==s['archive'] and
             v['step']==[u['step']-1,u['step']] and v['cursor']==[s['start'],u['next']] and
             d['decoded']['draws']==s['draws'] and d['decoded']['start']==u['start'] and
             d['decoded']['next']==u['next'] and v['model']==u['policy'] and
             v['checkpoint']==u['state'],'consumed source and update')
        if previous:
            need(v['priorReceipt']==previous and v['sourceReceipt']==s['receipt'] and
                 v['previous']==u['previous'] and v['parent']==u['parent'],'update receipt chain')
        previous=u['receipt']

def identity(p,fixture):
    import plan116 as h
    pins(p,fixture)
    h.check(p,fixture)
    chain(p)
    src=read(p/'source.json')
    need(src['baseCommit']==R['commit'] and all(src['archives'][k]==v for k,v in PACKS.items()),'build roots')
    build=read(p/'build119.json')
    for rel,d in build['inputs'].items():need(sha(p/rel)==d,'compiler input '+rel)
    need(build['productionDefines']==[] and build['fixtureDefines']==['OFFLINE116'] and
         build['host']=='6e837e799404788f3d470df9e3739c45ca7482614bec008cdc16a321d6c20888' and
         build['dda']==src['dda']=='2af4145a79e24392a7d015070bcf3744b505754746f42a6e02b893548bda25e4','compiled release')
    trust=(p/'source/Trust116.cs').read_text()
    need(trust.count(N['authority'])==trust.count(F['authority'])==1 and N['authority'] in trust.split('#else')[1] and
         F['authority'] in trust.split('#else')[0] and '#define OFFLINE116' not in (p/'entry.cs').read_text(),'trust scopes')
    engine=read(p/'engine.json')
    need(engine['Probe.dll']==build['fixture' if fixture else 'entry'] and engine['Probe']==build['host'],'host and entry')

def claim(directory,plan,freeze):
    # Shared across private roots. Exclusive creation persists even on a partial write or crash.
    path=directory/('dda-p119-spent-'+plan)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'w') as f:
        f.write(freeze+'\n')
        f.flush()
        os.fsync(f.fileno())
    return path
