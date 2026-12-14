"""Prepare offline from the frozen private tree recipes. No launcher here."""
import sys,shutil,subprocess,os,json,hashlib,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from spec123 import *

def once(s,a,b):
    need(s.count(a)==1,'anchor '+a[:80])
    return s.replace(a,b)

def section(s,a,b,repl=''):
    return once(s,s[s.index(a):s.index(b,s.index(a))],repl)

def prior(t):
    a=t/'prior/evidence'
    need(pin(ARCH/ARCHIVE)==HASH and pin(a/'receipt.json')==RECEIPT and pin(a/'native/freeze.json')==FREEZE,'prior')
    need(all(pin(a/k)==v for k,v in read(a/'native/freeze.json')['files'].items()),'prior source')
    plan=read(a/'native/plan.json')
    plan.update(jobs=[dict(plan['jobs'][0],episode=GAME,scope=SCOPE)],scope=SCOPE,schema='retention-probe/1')
    need(key(plan)==PLAN and pin(HERE/'permit.json')==PERMIT and [key(plan['jobs'][0])]==read(HERE/'permit.json')['jobDigests'],'permit')
    return a

def stage_private(t):
    a=prior(t)
    sys.path.insert(0,str(HERE.parent/'probe109'))
    import prepare as old
    stage=old.stage
    old.prior()
    def adapter(s):
        old.bridge(t,s)
        return (a/'source/ChoiceBridge.cs').read_text()
    stage.adapter=adapter
    args=stage.b.arguments
    stage.b.arguments=lambda src:[*args(src),f'-p:PathMap={src}=/__DDAProbe109/compile']
    stage.prepare(t)
    g=t/'tree'
    p=t/'evidence'
    info=read(p/'source.json')
    prev=read(a/'source.json')
    need(info['dda']==DDA==prev['dda'] and info['tree']==prev['tree'] and info['adapter']==prev['adapter'],'DDA')
    j,=[x for x in read(p/'jobs.json') if x['seed']==27255]
    need(dict(j,episode=GAME,lifeRule='n8-single-life/1')==dict(read(a/'native/jobs.json')[0],episode=GAME),'template')
    for d in (g,p):(d/'jobs.json').unlink()
    e=read(p/'engine.json')
    del e['jobs.json']
    old=read(a/'engine.json')
    diff=sorted(k for k in set(e)|set(old) if e.get(k)!=old.get(k))
    need(set(diff)<={'Probe','Probe.dll','serversettings.xml'},'private differences '+str(diff))
    stage.put(p/'engine.json',e)
    print('staged',diff)

def inventory(t):
    a=prior(t)
    g=t/'tree'
    sys.path.insert(0,str(HERE.parent/'probe108'))
    import stage
    refs=sorted(Path('/usr/local/share/dotnet/packs/Microsoft.NETCore.App.Ref').glob('11.*/ref/net11.0/*.dll'))
    meta=t/'metadata'
    meta.mkdir(exist_ok=True)
    shutil.copyfile(g/'Mono.Cecil.dll',meta/'Mono.Cecil.dll')
    dotnet=stage.b.old.DOTNET
    subprocess.run([dotnet,stage.b.old.CSC,'-nologo','-noconfig','-nostdlib+',*['-r:'+str(i) for i in refs],
        '-r:Mono.Cecil.dll','-out:Inventory.dll',HERE/'Inventory.cs'],cwd=meta,check=True,timeout=40)
    (meta/'Inventory.runtimeconfig.json').write_bytes(encode(dict(runtimeOptions=dict(tfm='net11.0',
        framework=dict(name='Microsoft.NETCore.App',version='11.0.1')))))
    e=read(a/'engine.json')
    mods=next(json.loads(y)['data']['mods'] for y in (a/'native/batch/events.jsonl').read_text().splitlines() if '"kind":"content"' in y)
    files=['DedicatedServer.dll','BarotraumaCore.dll','Farseer.NetStandard.dll','System.Private.CoreLib.dll']
    files += [m['path'].split('/game/')[1] for m in mods if m['path'].split('/')[-1].startswith(
        ('Deep-Diving','VanillaComponents','LuaCs','MoonSharp','LightInject'))]
    need(all(pin(g/k)==e[k] for k in files),'metadata sources')
    (meta/'bindings.json').write_bytes(encode({k:e[k] for k in files}))
    with (meta/'fields').open('wb') as out,(meta/'reads').open('wb') as err:
        subprocess.run([dotnet,'Inventory.dll',*[g/k for k in files]],cwd=meta,stdout=out,stderr=err,check=True,timeout=60)
    print('field candidates',len((meta/'fields').read_bytes().splitlines()))

# Already active at the original, unmodified post-clear boundary. Every other .cctor is excluded.
PROVEN={
    'host':('DedicatedServer','GameMain Networking.GameServer Character Submarine PhysicsBody GameScreen Item Hull '
        'Ragdoll MapEntity Level HumanAIController AITarget StatusEffect CharacterHealth CoroutineManager '
        'UpgradeManager Entity WayPoint Gap AchievementManager LevelObjectManager LevelTrigger Explosion Structure GameModePreset'),
    'dda':('Deep-Diving-ArmoryServer','DDA.EnemyAI.GuardSystem DDA.EnemyAI.GuardSenses DDA.EnemyAI.PatrolBridge DDA.EnemyAI.HunterPatrol DDA.EnemyAI.GuardOptics EntitySpawnerBudget.Plugin+DeferredLoadouts'),
    'dispatch':('DedicatedServer','PluginData Plugins.PluginLoader Plugins.PluginServiceProvider DebugConsole CrossThread ContentPackageManager+EnabledPackages'),
    'lua':('LuaCsForBarotraumaPluginServer','Barotrauma.LuaCs.Plugin'),
    'vce':('VanillaComponentsExpandedServer','VanillaComponentsExpanded.VCEPlugin'),
    'work':('BarotraumaCore','TaskPool'),
    'content':('DedicatedServer','ItemPrefab CharacterPrefab JobPrefab AfflictionPrefab StructurePrefab NPCSet '
        'SubmarineInfo AnimationParams RagdollParams LevelGenerationParams LevelObjectPrefab'),
    'buffers':('DedicatedServer','Items.Components.Powered Items.Components.PowerTransfer Items.Components.RepairTool '
        'Items.Components.Holdable Items.Components.Turret AIObjectiveFindThieves DelayedEffect Items.Components.Door Items.Components.LightComponent'),
}

def catalog(t,test):
    witnessed={(asm,('' if role in ('dda','vce','lua') else 'Barotrauma.')+k):role for role,(asm,items) in PROVEN.items() for k in items.split()}
    out=[]
    if test:
        for f in 'Direct Other Map Signal OnlyWeak Conditional Ephemeron Anchor MayRelease'.split():
            out.append(['fixture','Flow','GraphCases',f,'no-cctor'])
        out.append(['fixture','Flow','GraphCases+Dormant','Value','no-cctor'])
        witnessed={}
    else:
        for line in (t/'metadata/fields').read_text().splitlines():
            asm,owner,field,shape,mode=line.split('\t')
            if mode=='tls' or '<>' in owner or '+<' in owner or owner.startswith('<') or 'Steam' in owner:continue
            if any(s in shape for s in ('WeakReference','ConditionalWeakTable','DependentHandle','System.Reflection.',
                'System.Runtime.InteropServices','GCHandle','System.String[]','Microsoft.Xna.Framework.Vector','System.Type[]')):continue
            if shape in ('Barotrauma.Identifier','System.Type','System.Guid','System.DateTime'):continue
            if (asm,owner) not in witnessed and mode!='plain':continue
            role=witnessed.get((asm,owner),'plain')
            out.append([role,asm,owner,field,'no-cctor' if mode=='plain' else 'observed'])
    grouped=sorted(out)
    need(len(grouped)>=(10 if test else 100),'catalog shape')
    def obj(a):return dict(zip(('group','assembly','owner','field','basis'),a))
    f=t/'evidence'/('dry' if test else 'native')
    (f/'roots.json').write_bytes(encode(list(map(obj,grouped))))
    cs='static class Catalog\n{\n    internal static bool Witnessed(string a,string t)=>\n'
    for asm,k in sorted(witnessed):cs+='        (a=="'+asm+'" && t=="'+k+'") ||\n'
    cs+='        false;\n    internal static readonly Paths.Root[] Roots={\n'
    for row in grouped:cs+='        new('+','.join(json.dumps(s) for s in row)+'),\n'
    return cs+'    };\n}\n'

def managed(t):
    a=prior(t)
    p=t/'evidence'
    s=p/'source'
    s.mkdir(exist_ok=True)
    h=p/'history'
    h.mkdir(exist_ok=True)
    for name in ['receipt120.json','collection.json','jobs.json','reference.json']:
        shutil.copyfile(a/'history'/name,h/name)
    for k,dst in [('engine.json','engine.json'),('native/plan.json','plan122.json'),('receipt.json','receipt122.json'),
                  ('native/freeze.json','freeze122.json')]:shutil.copyfile(a/k,h/dst)
    for k in ('permit.json','spec123.py','build123.py','Inventory.cs','Paths.cs','GraphCases.cs'):shutil.copyfile(HERE/k,s/k)
    for k in ['contract.py','route-v6.json','Entry.cs','Binding.cs','Life.cs','ChoiceBridge.cs','WorldTypes.cs',
              'host.c','host115.c','observe115.c','monitor115.py','watch.py','life.py','journal.py','judge107.py',
              *read(a/'build.json')['inherited']]:
        shutil.copyfile(a/'source'/k,s/k)
    def src(k):return (a/'source'/k).read_text()
    def put(k,v):(s/k).write_text(v.rstrip()+'\n')
    put('decode.py',once(src('decode.py'),'from spec122','from spec123'))
    put('verify115.py',once(src('verify115.py'),'from audit122','from audit123'))
    put('Resident.cs',once(src('Resident.cs'),'GetArrayLength()==2','GetArrayLength()==1'))
    clean=section(src('Cleanup.cs'),'    // Diagnostic only.', '    static void Boundary(')
    clean=section(clean,'        for(int i=0;i<2;i++)','        Boundary("final");','''        Round(doc.RootElement[0],0);
        Boundary("clear");
        var trace=Paths.Trace(Old.ToArray(),Catalog.Roots);
        Emit("retention",trace);
        Isolated("rescan_check");
        Resident.Pause(0,game,decisions,Emit);
''')
    put('Cleanup.cs',clean)
    flow=section(src('Flow.cs'),'        int requests=0;', '        Boundary("final");','''        int requests=Round(0,doc.RootElement[0]);
        Boundary("clear");
        Emit("retention",GraphCases.Run());
        Emit("rescan_check",new {counts=new {actors=0},table=Tables(typeof(PatrolBridge),true),global=worlds/60d});
        Pause(0,game,requests,Emit);
''')
    put('Flow.cs',flow)
    for test,prefix in [(False,'Native'),(True,'Flow')]:
        f=p/('dry' if test else 'native')
        f.mkdir(exist_ok=True)
        plan,r,jobs=release(p,test)
        for name,v in zip(('plan','permit','jobs'),(plan,r,jobs)):(f/(name+'.json')).write_bytes(encode(v))
        check(p,test)
        constants=dict(Plan=key(plan),Permit=key(r),Baseline=WEIGHTS,Jobs=key(jobs))
        text='static class Trust\n{\n'
        for k,v in constants.items():text+='    internal const string '+k+'="'+v+'";\n'
        for name,items in [('Job',plan['jobs']),('Deployed',jobs)]:
            text+='    internal static readonly string[] '+name+'=['+','.join('"'+key(j)+'"' for j in items)+'];\n'
        put(prefix+'Trust.cs',text+'}\n')
        put(prefix+'Catalog.cs',catalog(t,test))
    shutil.copyfile(t/'metadata/bindings.json',p/'metadata.json')
    keep=('._impactRagdoll ','.cachedDelegates ','.LoadedPluginData ','.MessageHandler ','.allRagdolls ','.Pending ','.HookService ','.Services ','.DelayList ','.flashlights ','.WallList ',
          '._ownData ','.doorList ','.ActivePlantLightSources ')
    selected=[x for x in (t/'metadata/reads').read_text().splitlines() if any(k in x for k in keep)]
    (p/'inventory.json').write_bytes(encode(dict(total=len((t/'metadata/fields').read_text().splitlines()),
           catalog=pin(p/'native/roots.json'),uses=selected,inventory=pin(t/'metadata/fields'))))
    return a

def compile_all(t):
    a=managed(t)
    sys.path.insert(0,str(HERE.parent/'probe108'))
    import stage
    p=t/'evidence'
    g=t/'tree'
    s=p/'source'
    inc=t/'bcl'
    inc.mkdir(exist_ok=True)
    (t/'bin').mkdir(exist_ok=True)
    e=read(p/'engine.json')
    fake=[s/k for k in read(a/'build.json')['inherited']]+[s/'WorldTypes.cs',s/'ChoiceBridge.cs']
    common=[s/(v+'.cs') for v in ('Resident','Binding','Life','Paths')]
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    def compile_cs(target,extra,libs):
        subprocess.run([stage.b.old.DOTNET,stage.b.old.CSC,'-nologo','-noconfig','-nostdlib+','-optimize+',
            '-langversion:latest','-deterministic+','-nullable:annotations','-target:exe','-out:'+str(target),
            *['-r:'+str(k) for k in refs],*libs,*common,*extra],cwd=t,check=True,timeout=60)
    compile_cs(g/'Probe.dll',[s/'Entry.cs',s/'Cleanup.cs',s/'NativeTrust.cs',s/'NativeCatalog.cs'],['-r:'+str(g/(n+'.dll')) for n in
           ('DedicatedServer','BarotraumaCore','Farseer.NetStandard','XNATypes','Lidgren.NetStandard')])
    compile_cs(inc/'Flow.dll',[s/'Flow.cs',s/'FlowTrust.cs',s/'FlowCatalog.cs',s/'GraphCases.cs',*fake],['-resource:'+str(s/'route-v6.json')+',DDA.HunterPatrolWeights'])
    (inc/'host.c').write_text((s/'host.c').read_text().replace('./Probe','./Flow'))
    shutil.copyfile(s/'host115.c',inc/'host115.c')
    (t/'bin').mkdir(exist_ok=True)
    for flags in [['-arch','x86_64','-I',s,s/'host115.c','-o',g/'Probe'],
                  ['-arch','x86_64','-I',inc,inc/'host115.c','-o',inc/'Flow'],
                  ['-dynamiclib',s/'observe115.c','-o',t/'bin/observe.dylib']]:
        subprocess.run(['clang','-std=c11','-D_DARWIN_C_SOURCE','-O2','-Wall','-Werror',*flags],check=True,cwd=t)
    deps=read(g/'Probe.deps.json')
    target=deps['runtimeTarget']['name']
    packs=deps['targets'][target]
    k,=[x for x in packs if x.startswith('runtimepack.Microsoft.NETCore.App.Runtime.osx-x64/')]
    core=packs[k]
    for group in ('runtime','native'):
        for name in core[group]:
            if name=='createdump':continue
            need(Path(name).name==name and name.endswith(('.dll','.dylib')),'runtime')
            shutil.copyfile(g/name,inc/name)
    (inc/'Flow.deps.json').unlink(missing_ok=True)
    write(inc/'Flow.deps.json',dict(runtimeTarget=deps['runtimeTarget'],compilationOptions={},
        targets={target:{k:core,'Flow/1.0.0':dict(runtime={'Flow.dll':{}})}},
        libraries={k:deps['libraries'][k],'Flow/1.0.0':deps['libraries']['Probe/1.0.0']}))
    shutil.copyfile(g/'Probe.runtimeconfig.json',inc/'Flow.runtimeconfig.json')
    e.update({'Probe':pin(g/'Probe'),'Probe.dll':pin(g/'Probe.dll')})
    need(e['Probe']==read(a/'engine.json')['Probe'],'host')
    stage.put(p/'engine.json',e)
    for k in ('host.c','host115.c'):(inc/k).unlink()
    build=dict(bin=hashes(t/'bin'),bcl=hashes(inc),engine=pin(p/'engine.json'),dda=DDA,host=e['Probe'],
               entry=e['Probe.dll'],registered=[f.name for f in common]+['Entry.cs','Cleanup.cs','NativeTrust.cs','NativeCatalog.cs'],
               inherited=read(a/'build.json')['inherited'],base=read(p/'source.json')['base'])
    (p/'build.json').write_bytes(encode(build))
    print('private entries',build['entry'],build['bcl']['Flow.dll'])


def readers(t):
    a=prior(t)
    d=t/'evidence/source'
    for k in FILES:
        need((HERE/k).read_bytes()==(HERE/k).read_bytes().rstrip()+b'\n','newline '+k)
        shutil.copyfile(HERE/k,d/k)
    s=(a/'source/audit122.py').read_text()
    s=section(s,'def historical(t):','import judge107','import review123\n')
    s=once(s,'from spec122 import','from spec123 import')
    s=once(s,"('plan121.json','denial121.json','diagnostic108.json')","('plan122.json','receipt122.json','freeze122.json')")
    s=once(s,"kinds.count('clear')==2","kinds.count('clear')==1")
    s=once(s,"+([] if test else ['scan'])+['round_end']","+['retention','rescan_check','round_end']")
    s=section(s,"        rec['scan']=one(ev,'scan')","        measured=")
    s=once(s,"    rec.update(cleared=clear","""    empty(one(ev,'rescan_check'),test)
    rec['trace']=one(ev,'retention')
    rec['diagnostic']=review123.inspect(p,rec['trace'],test,clear['old'])
    rec.update(cleared=clear""")
    s=once(s,"label='between' if i==0 else 'final'","label='final'")
    s=once(s,"count==2 and kinds[start:]==['done'] and ev[-1]['game']==jobs[1]", "count==1 and kinds[start:]==['done'] and ev[-1]['game']==jobs[0]")
    s=once(s,'tapes(p,d,test,w,z,2,True)','tapes(p,d,test,w,z,1,True)')
    s=once(s,"len(acknowledgments)==2","len(acknowledgments)==1")
    s=section(s,"    if not test:\n        need(one(ev,'between_check')","        plan=key(plan),permit=key(r),freeze=key(z)",'''    if not test:
        times=[x['data']['global'] for x in ev if x['kind'] in ('load','stage','life_sample','isolated','clear_check','rescan_check','final_check')]
        need(all(a<=b for a,b in zip(times,times[1:])) and w['staged']<177,'time')
        need(all(not b or a for a,b in zip(record['trace']['after'],one(ev,'final')['old'])),'revival')
    return dict(schema='retention-receipt/123',status=record['diagnostic']['status'],diagnostic=record['diagnostic'],
        process=True,activeTablesEmpty=True,reuseApproved=False,boot=1,starts=0 if test else 1,
''')
    s=once(s,"between=one(ev,'between'),final=one(ev,'final'),intervalEndToBinding=gap,","final=one(ev,'final'),")
    s=s.replace("    eligible=True\n","").replace("        eligible &= not retained\n","")
    s=once(s,"executable=True,isolated=True,collected=None if test else not retained,","executable=True,clearedTables=True,retained=retained,")
    (d/'audit123.py').write_text(s)
    u=(a/'source/run122.py').read_text()
    u=once(u,'from spec122 import','from spec123 import')
    u=once(u,'import audit122 as review','import audit123 as review')
    u=once(u,'dda-p122-spent-','dda-p123-spent-')
    u=once(u,'    for k,h in ARCHIVES.items():need(pin(ARCH/(k+\'.zip\'))==h,k)',"    need(pin(ARCH/ARCHIVE)==HASH,'archive')")
    u=section(u,"    if test:\n        if not (p/'deadline.json')","        need(read(p/'precheck.json')","    if not test:\n")
    u=section(u,"        if ix and not test and 'secondStaged'","        request=cwd/","        if ix==1:return\n")
    u=section(u,'def perturb(t,f,z):','def main():')
    u=once(u,'            negatives=perturb(t,f,z)\n','')
    u=once(u,"children=count,metadata=4,mutations=negatives,\n                deadline=pin(t/'evidence/deadline.json'),",
               "children=count,metadata=3,controls=pin(f/'batch/round1.json'),")
    u=once(u,'source/audit122.py','source/audit123.py')
    u=once(u,'The child cannot start a second world until its own prefix has passed.','Exactly one round. No second world or restart.')
    (d/'runner123.py').write_text(u)

if __name__=='__main__':
    t=root(sys.argv[1])
    mode=sys.argv[2]
    if mode=='stage':stage_private(t)
    elif mode=='inventory':inventory(t)
    elif mode=='build':
        compile_all(t)
        readers(t)
    elif mode in ('dry','native'):
        p=t/'evidence'
        prior(t)
        need(pin(p/'source/build123.py')==pin(HERE/'build123.py'),'source')
        sys.path.insert(0,str(p/'source'))
        import runner123
        runner123.main()
    else:raise ValueError('mode')
