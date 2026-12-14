"""Byte-pinned, offline source projection. No import of the native supervisor."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import zipfile

HERE=Path(__file__).resolve().parent
LIB=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
OLD=LIB/'probe131-stop-20261215-5sfTKl9N.zip'
MID=LIB/'probe132-stop-20261215-VNXwfbqo.zip'
NEW=LIB/'probe133-offline-20261215-jO9hmWqa.zip'
PINS={OLD.name:'df07da167370305746772aa7f1d70f7787396b93ee5aaf354fab31423800e106',
      MID.name:'d6226a70301b69e03d21747774d131bef71e61502a70f071d10d6c6792704470',
      NEW.name:'391e2fc0993ba657c59e89ad90f190f8ec81a991db67197b3fe6b3f39364c2f1'}
PASS='a4af065549f32c468e18b6b86199e7a0d211bf4cf700f8cbb53f97f99e1dcecf'
GAME='p134-27255-01-N'
LABEL='coldA'
DDA='LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll'
KEYS=('group','assembly','owner','field','basis')


def need(ok,msg):
    if not ok:raise ValueError(msg)


def enc(x):
    return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def key(x):
    return sha(enc(x))


def pins(p):
    return {k.name:sha(k.read_bytes()) for k in sorted(p.iterdir()) if k.is_file()}


def fixed():
    for x in (NEW,MID,OLD):
        need(sha(x.read_bytes())==PINS[x.name],x.name)
    with zipfile.ZipFile(NEW) as a:
        b=a.read('evidence/receipt.json')
        need(sha(b)==PASS and json.loads(b)['status']=='PASS-SYNTHETIC','133 receipt')
        pintext=a.read('evidence/source/pins.py').decode()
        build=json.loads(a.read('evidence/build.json'))
    with zipfile.ZipFile(MID) as a:
        manifest=json.loads(a.read('evidence/workspace.json'))
        prev={}
        for name,r in manifest.items():
            data=a.read('evidence/'+r['member'])
            need(sha(data)==r['sha256'],name)
            prev[name]=data
        fields=a.read('evidence/fields.jsonl')
        need(sha(fields)=='3a653e5e7cdc1bfdaee28506b4dba166f4a644e0b5f735e0e412a8c6f54d00b8','catalog pins')
    class Files:
        def __truediv__(self,k):
            return SimpleNamespace(read_text=lambda:prev[k].decode())
    ns=dict(__name__='frozen132',__file__=str(HERE/'project.py'))
    exec(compile(prev['project.py'],'project132.py','exec'),ns)
    ns['BASE']=Files()
    lib=SimpleNamespace(**ns)
    old=lib.history(OLD)[0]
    src=lib.project(old)
    for k in ('Fair','Identity','Paths','Reads'):
        need(sha(src[k].encode())==build['sources'][k+'.cs'],'133 source '+k)
    with zipfile.ZipFile(OLD) as a:
        base='evidence/pending/'
        ref={k[len(base):]:a.read(k) for k in a.namelist() if k.startswith(base) and
             not k.endswith('/') and not k.startswith(base+'code/')}
    return lib,old,src,ref,list(map(json.loads,fields.splitlines())),pintext


def images(data,name,pintext):
    # 133's compact Roslyn PE decoder, selecting these two modules/declarations.
    s=pintext[pintext.index('def identity('):pintext.index('    expected=')]
    s=s.replace("'Cases.dll'",repr(name+'.dll'))
    s=s[:s.index('    owners=')]+"    owners={'Store','Plain','Branch'} if name=='Fixture' else {'Probe','Cycle','Reads','Paths','Trust','Catalog'}\n"+s[s.index('    table={}'): ]
    s+='    return dict(mvid=str(uuid.UUID(bytes_le=data[g:g+16])),sha=sha(data),name=name,fields=table)\n'
    import uuid
    ns=dict(check=need,sha=sha,uuid=uuid,name=name)
    exec(s,ns)
    out=ns['identity'](data)
    need(set(out['fields'])==({'Store','Plain','Branch'} if name=='Fixture' else {'Probe','Cycle','Reads','Paths','Trust','Catalog'}),'PE declarations')
    return out


def materials(ref):
    get=lambda k:json.loads(ref[k+'.json'])
    plan=get('plans/coldA/plan')
    tag='single-cold-retention'
    job=dict(plan['jobs'][0],episode=GAME,scope=tag)
    plan.update(jobs=[job],scope=tag,cap=1,schema='cold-diagnostic/134')
    jobs=[dict(get('plans/coldA/jobs')[0],episode=GAME)]
    proposal=dict(schema='unapproved/134',source=PASS,approved=[],training=False,processes=[plan])
    deployment=dict(arm='N',bootLimit=1,gameLimit=1,reuse=0,retries=0,authorized=False,
                    label=LABEL,plan=key(plan),jobs=key(jobs),deploy=jobs)
    r=get('plans/coldA/permit')
    r.update(schema='pending-cold/134',proposal=key(proposal),deployment=key(deployment),source=PASS,
             jobDigests=[key(job)],jobs=key(jobs),plan=key(plan),reuse=0)
    r['limits']['cap']=1
    return dict(plan=plan,jobs=jobs,permit=r,proposed=proposal,deployment=deployment)


def project():
    lib,old,s,ref,rows,pintext=fixed()
    edit=lib.edit
    m=materials(ref)
    reg=m['permit']
    raw=lambda n:ref['source/'+n].decode()
    for k in ('Life','Binding'):s[k]=raw(k+'.cs')
    ns=dict(WEIGHTS=reg['baseline'],key=key,LABELS=(LABEL,))
    rules=raw('rules.py')
    exec(rules[rules.index('def trust'):rules.index('def profile')],ns)
    s['Trust']=ns['trust']({LABEL:m})
    s['Scope']=(HERE/'Scope.cs').read_text()
    s['Identity']=edit(s['Identity'],'    internal static Assembly Resolve',
        '    internal static int Context(int id)=>anchors[id].alc;\n    internal static Assembly Resolve')
    s['Resident']=edit(s['Resident'],'GetArrayLength() is 1 or 2','GetArrayLength()==1')
    cycle=edit(s['Cycle'],'jobs.Length is 1 or 2','jobs.Length==1')
    cycle=edit(cycle,'var proof=Identity.Report(Catalog.Roots);','''var roots=Reads.Roots();
        var ledger=Reads.Inventory(roots);
        var proof=Identity.Report(Catalog.Roots);''')
    cycle=edit(cycle,'Identity.Roots(Catalog.Roots)','roots')
    s['Cycle']=edit(cycle,'subscribers,proof,trace','subscribers,proof,ledger,trace')
    e=edit(s['Entry'],'        Need(ReferenceEquals(bridge.Assembly,observedGuard),"bridge assembly");',
        '''        Need(ReferenceEquals(bridge.Assembly,observedGuard),"bridge assembly");
        Reads.Attach(typeof(GameMain),typeof(DebugConsoleCore),bridge);''')
    # Keep the legacy count sites. No diagnostic pre-touch, static Clear or root assignment.
    for k in ('AchievementManager.CleanUpStaticReferences();','MapEntity.CleanUpStaticReferences();',
              'v.GetType().GetMethod("Clear",Type.EmptyTypes).Invoke(v,null);',
              'typeof(Submarine).GetField("lastPickedFixture",Flags).SetValue(null,null);'):
        e=edit(e,next(x for x in e.splitlines() if k in x)+'\n','')
    s['Entry']=e
    c=s['Cleanup']
    def splice(start,end,body):
        nonlocal c
        i=c.index(start)
        c=c[:i]+body+c[c.index(end,i):]
    splice('        var maps=','        Emit("before_clear"','')
    splice('        Guard.GetMethod("Clear"', '        var world=','')
    splice('        Rules.EntityEventManager.Clear();','        removedSubscriptions=', '''        // Only the original post-EndGame observation sites may stamp these fields.
        // Do not force-release session, spawner, registries or scratch buffers.
        if(!Rules.GameStarted && Entity.EntityCount==0 && GameMain.GameSession==null) {
            DropScratch();
            var upgraded=(HashSet<Submarine>)Field(Engine.GetType("Barotrauma.UpgradeManager",true),"upgradedSubs");
            Identity.Bind(Engine.GetType("Barotrauma.UpgradeManager",true),"upgradedSubs read");
            Emit("upgrade_observation",new {count=upgraded.Count});
        } else Emit("scratch",new {skipped=true});
''')
    c=edit(c,'pending,cached,detached,','pending,')
    # Preserve dirty evidence until the diagnostic is published. Parent still rejects
    # all dirty tables before ACK. Isolation checks remain synchronous.
    c=edit(c,'        Need(counts.All','        if(phase=="isolated" || phase=="clear_check")return;\n        Need(counts.All')
    c=edit(c,'            if(i==1) { Boundary("between"); Reads.Begin(i); }\n','')
    s['Cleanup']=c
    chosen=[r for r in rows if r['prospect'] in ('requires-runtime-stamp','check-no-cctor')]
    need(len(chosen)==len({tuple(r[k] for k in KEYS[1:4]) for r in chosen})==53,'dedup')
    need(sum(r['basis']=='observed' for r in chosen)==34,'sites')
    rawlines=old['NativeCatalog'].splitlines()
    s['NativeCatalog']='static class Catalog {\n    internal static readonly Paths.Root[] Roots={\n'+''.join(
        rawlines[r['line']-1]+'\n' for r in chosen)+'    };\n}\n'
    anchors=[]
    meta={x['name']:x for x in json.loads(ref['build.json'])['metadata'].values()}
    user={'DedicatedServer':'Barotrauma.GameMain','BarotraumaCore':'Barotrauma.Debugging.DebugConsoleCore',
          'Deep-Diving-ArmoryServer':'DDA.EnemyAI.PatrolBridge'}
    for i,r in enumerate(chosen):
        root={k:r[k] for k in KEYS}
        need(rawlines[r['line']-1].strip()=='new('+','.join(json.dumps(v) for v in root.values())+'),','root line')
        site=anchor=None
        if r['readSite']:
            f,site=r['readSite'].split('/')
            f=f.split(':')[0]
            if site=='Field':site='Cleanup.Field'
            if site=='Tables':site='Resident.Tables'
            needle='Reads.CharacterCount()' if site=='Counts.characters' else '"'+site+'"'
            lines=[j+1 for j,x in enumerate(s[f].splitlines()) if needle in x]
            need(bool(lines),'missing site '+site)
            anchor=dict(file=f+'.cs',lines=lines,source=sha(s[f].encode()))
        a=root['assembly']
        anchors.append(dict(root=root,round=0,catalogLine=i+3,oldLine=r['line'],site=site,anchor=anchor,
            token=(r['metadata'] or {}).get('token'),image=meta[a],active=user[a],witness=None,
            instance=None,context=None,condition='runtime stamp' if site else 'no type initializer'))
    probe={k+'.cs':v for k,v in s.items()}
    unit={k:s[k] for k in ('Paths','Fair','Reads','Scope','Identity','Cycle')}
    unit['Cycle']=edit(unit['Cycle'],'Paths.Trace(old.ToArray(),roots)','Paths.Trace(old.ToArray(),roots,Fixture.BeforeReplay)')
    unit['Collect']=edit(lib.unit_sources(old,s)['Collect'],'static class Resident','static partial class Resident')
    unit['Fixture']=(HERE/'Fixture.cs').read_text()
    return probe,{k+'.cs':v for k,v in unit.items()},anchors,m,ref,pintext


def supervisor(ref,m,anchors):
    """Project the cold boundary and host only. No dispatch script or authority reader."""
    keep='contract journal decode life audit122 judge107 meter macos_pressure watch supervise verify115'.split()
    raw=lambda n:ref['source/'+n].decode()
    out={n+'.py':raw(n+'.py') for n in keep}
    for n in ('host.c','host115.c','observer.c','route-v6.json'):out[n]=raw(n)
    def cut(s,a,b,x):
        return s[:s.index(a)]+x+s[s.index(b,s.index(a)):]
    p=m['permit']
    rules=raw('rules.py')
    out['rules.py']=f"""from contract import *
LABELS=({LABEL!r},)
LIMITS={p['limits']!r}
"""+rules[rules.index('def profile'):].replace('dda-review131.','dda-review134.')
    out['make.py']='from contract import key,read,need,sha\n'
    out['boundary.py']=raw('boundary.py').replace('cap=2','cap=1').replace("<=o['cap']==2","==o['cap']==1").replace('one or two','one')
    spec=raw('spec122.py')
    spec=cut(spec,"BASE='",'def checkpoint',f'''PROPOSAL={p['proposal']!r}
REVIEWED=frozenset()
EXPECTED={(p['plan'],p['jobs'],key(p))!r}


def check(p,test,prelaunch=False):
    need(not test,'native only')
    need(tuple(pin(p/(k+'.json')) for k in ('plan','jobs','permit'))==EXPECTED,'wrong batch')
    o=read(p/'plan.json')
    grant=read(p/'permit.json')
    j=read(p/'jobs.json')
    meta=read(p/('freeze.json' if prelaunch else 'manifest.json'))
    need(jobs(o)==[j[0]['episode']]==[{GAME!r}] and meta['plan']==EXPECTED[0] and
         grant['engineStarts']==grant['maxGames']==1 and not grant['reuse'] and not grant['authorized']
         and pin(p/'source/route-v6.json')==WEIGHTS,'single cold only')
    need((PROPOSAL,*EXPECTED,pin(p/'freeze.json'),meta['entry']) in REVIEWED,'new external review required')
    return o,grant,j


''')
    out['spec122.py']=spec
    e=raw('evidence.py')
    e=cut(e,'REG=','DDAFILE=', '')
    e=cut(e,'def bundles','def classify','').replace('def classify(','def base_classify(')
    e=e.replace('def resources(',f'''def classify(ev,build,test):
    import reader134
    if test:
        a=reader134.fixture_catalog(build['fixture'])
        game=ev[0]['game']
        need(game.startswith('fixture-'),'test only')
    else:
        file=Path(__file__).with_name('coverage.json')
        need(pin(file)=={key(anchors)!r},'registered roots')
        a=read(file)
        game={GAME!r}
    return reader134.extend(base_classify(ev,build,test),ev,a,game,boundary.inspect)


def resources(''').replace("len(read(p/'jobs.json'))<=2","len(read(p/'jobs.json'))==1")
    e=e.replace('import meter, boundary, macos_pressure','import boundary, macos_pressure').replace(
        'def resources(p,w,pressure):','def resources(p,w,pressure):\n    import meter')
    out['evidence.py']=e
    out['reader134.py']=(HERE/'reader134.py').read_text()
    out['coverage.json']=enc(anchors).decode()
    c=raw('control.py').replace('import supervise,','import meter,supervise,')
    # The archived digest is over the entire inventory. Verify the replacement
    # entry first, then normalize the one file in memory for that exact check.
    prev=json.loads(ref['build.json'])['entry']
    c=c.replace('    return dict(files=len(r),digest=key(r))',f'''    need(r["Probe.dll"]==e["Probe.dll"] and r["Probe.dll"]!={prev!r},"entry substitution")
    r["Probe.dll"]={prev!r}
    return dict(files=len(r),digest=key(r))''')
    c=c.replace('        self.t,self.p,self.name,self.test=',f'''        need(not test and name=={LABEL!r},"no fixture dispatcher")
        spec122.check(p,False,prelaunch=True)
        self.t,self.p,self.name,self.test=''')
    c=c.replace("                lock(self.p/f'trace{i}.json',diagnosis[-1])","""                lock(self.p/f'trace{i}.json',diagnosis[-1])
                need(not diagnosis[-1]['diagnostic134']['blocked'],'retention or incomplete')""")
    c=cut(c,"        if i==1 and len(self.jobs)==2","        request=cwd/","")
    out['control.py']=c
    for n,s in out.items():
        if n.endswith('.py'):compile(s,n,'exec')
    return out
