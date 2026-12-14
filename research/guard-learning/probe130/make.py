"""Produce a BCL-only test flow and an unapproved native adapter. Never execute the native build."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
ARCH=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
SOURCES={'122':('probe122-partial-20261214-X4obQemM.zip','b74b41947fc56cfdcfc7c596178222274d44c657a4dbaae46eaf75735962da43'),
         '123':('probe123-stop-20261214-rFPeO7P1.zip','c8f1f5802179a4932ea8bb3d4bfbbb7db1d6342074d6f7a2d7d3fbd2d008e4e7')}
GUARD='4e922531499faae19953d3b31d850bfd21c10ea2de7e6105bc6ed99a82b4a95e'
CASES={'coldA':1,'coldB':1,'warm':2,'leak-first':2,'leak-last':2,'delegate':2,'unknown':2,'subscription':2,'stalled':2}
def need(ok,msg):
    if not ok:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def enc(o):return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def key(o):return sha(enc(o))
def read(p):return json.loads(p.read_bytes())
def write(p,o):p.write_bytes(enc(o))
def once(s,a,b):
    need(s.count(a)==1,'anchor '+a[:52])
    return s.replace(a,b)
def section(s,a,b,text):
    return once(s,s[s.index(a):s.index(b,s.index(a))],text)


def paths(original):
    s=once(original,'string basis);','string basis,int instance=-1);')
    s=once(s,'return root.basis=="observed"','return Identity.Active(root,t) && root.basis=="observed"')
    s=section(s,'        var a=AppDomain.CurrentDomain.GetAssemblies()', '        var t=a?',
              '        var a=Identity.Resolve(r.instance,r.assembly);\n')
    s=once(s,'if(!Permitted(t,r))return null;','if(!Permitted(t,r) || !ReferenceEquals(t.Assembly,a))return null;')
    s=section(s,'                var module=AppDomain.CurrentDomain.GetAssemblies()', '                if(!Permitted(t,r)',
              '''                var module=Identity.Resolve(r.instance,r.assembly);
                var t=module?.GetType(r.owner,false,false);
                if(t==null || !ReferenceEquals(t.Assembly,module))return Result("lost-instance");
''')
    s=once(s,'var f=t.GetFields(Static).Single(x=>x.Name==e.field);','var f=Lookup(r); if(f==null)return Result("lost-root");')
    # Bounded costs include discovery and a distinct, weak-witness-only replay frame.
    s=once(s,'Nodes=630000,Reads=4500000','Nodes=150000,Reads=1000000')
    s=once(s,'watch.Elapsed.TotalSeconds>=18','watch.Elapsed.TotalSeconds>=3')
    return once(s,'Reads,seconds=18','Reads,seconds=3')


def native(entry,clean):
    entry=once(entry,'    static Type bridge;', '    static Type bridge;\n    static Assembly observedGuard;')
    entry=once(entry,'            Emit("hook",', '''            if(d.Method.DeclaringType?.FullName=="DDA.EnemyAI.GuardSystem" && d.Method.Name=="Update") {
                var actual=d.Method.Module.Assembly;
                Need(observedGuard==null || ReferenceEquals(observedGuard,actual),"competing update hooks");
                observedGuard=actual;
            }
            Emit("hook",''')
    entry=section(entry,'        var ai=AppDomain.CurrentDomain.GetAssemblies()', '        bridge=ai.GetType',
        '''        var ai=observedGuard??throw new InvalidOperationException("no actual update hook");
        Identity.Bind(typeof(GameMain),"GameMain.Init");
        Identity.Bind(typeof(DebugConsoleCore),"DebugConsoleCore.Init");
        Identity.Bind(typeof(TaskPool),"TaskPool type reference",false);
''')
    entry=once(entry,'        Need(!mods.Any', '''        Need(ReferenceEquals(bridge.Assembly,observedGuard),"bridge assembly");
        Need(!mods.Any''')
    clean=once(clean,'        Resident.Tables(bridge,true);\n        var port=', '''        cycle.Enter(index,game,tick,bridge,Old,Subscriptions(roster));
        var port=''')
    clean=once(clean,'        var world=GameMain.World;', '''        var world=GameMain.World;
        Identity.Bind(world.GetType(),"current physics world");
        Identity.Bind(Submarine.MainSub.GetType(),"MainSub");
        Identity.Bind(roster[0].GetType(),"enrolled actor");
        Identity.Bind(bridge,"resident bridge");
        Identity.Bind(Guard,"registered GuardSystem.Update");''')
    clean=once(clean,'        Emit("unloaded",','        removedSubscriptions=Subscriptions(roster);\n        Emit("unloaded",')
    clean=section(clean,'    // Diagnostic only.', '    static void Boundary', '''    static Cycle cycle;
    static int removedSubscriptions;
''')
    clean=once(clean,'        Boot("");','        cycle=new Cycle(doc.RootElement);\n        Boot("");')
    clean=once(clean,'for(int i=0;i<2;i++)','for(int i=0;i<cycle.Count;i++)')
    clean=once(clean,'            Scan();\n            Resident.Pause(i,game,decisions,Emit);',
        '            cycle.Finish(i,game,decisions,Old,removedSubscriptions,Emit);')
    clean=once(clean,'        Boundary("final");','        cycle.Complete();\n        Boundary("final");')
    clean=once(clean,'        Emit(kind,new {seconds=Now-clearing,old=Old.Select(x=>x.IsAlive).ToArray(),mem=Resident.Memory()});',
        '''        var alive=Old.Select(x=>x.IsAlive).ToArray();
        Emit(kind,new {seconds=Now-clearing,old=alive,mem=Resident.Memory()});
        if(kind!="clear")Need(!alive.Any(x=>x) && removedSubscriptions==0,"retained before reuse");''')
    return entry,clean


def flow(s):
    s=once(s,'    static string game="";','''    static string game="";
    static Cycle cycle;
    static readonly List<WeakReference> old=new();
    static double clearing;''')
    s=once(s,'seconds=0,old=Array.Empty<bool>()','seconds=watch.Elapsed.TotalSeconds-clearing,old=old.Select(x=>x.IsAlive).ToArray()')
    s=once(s,'    static int Round(','''    [System.Runtime.CompilerServices.MethodImpl(System.Runtime.CompilerServices.MethodImplOptions.NoInlining)]
    static int Round(''')
    s=once(s,'        Life life=null;', '''        cycle.Enter(index,game,tick,typeof(PatrolBridge),old,Exercise.Subscribers);
        Exercise.Subscribe();
        Life life=null;''')
    s=once(s,'        Emit("before_clear",', '''        clearing=watch.Elapsed.TotalSeconds;
        Exercise.Witness(index,old,life,nodes,sub,a);
        Emit("before_clear",''')
    s=once(s,'        Character.CharacterList.Clear();','        Exercise.Detach(index);\n        Character.CharacterList.Clear();')
    s=once(s,'        Emit("boot",new {entry=', '''        cycle=new Cycle(doc.RootElement);
        object twins=null;
        Exercise.Setup((_,data)=>twins=data);
        Emit("boot",new {twins,entry=''')
    s=once(s,'for(int i=0;i<2;i++)','for(int i=0;i<cycle.Count;i++)')
    s=once(s,'            Pause(i,game,requests,Emit);','''            if(Exercise.Case=="stalled")System.Threading.Thread.Sleep(30000);
            cycle.Finish(i,game,requests,old,Exercise.Subscribers,Emit);''')
    s=once(s,'        Boundary("final");','''        cycle.Complete();
        Exercise.Final((_,data)=>{});
        Boundary("final");''')
    return once(s,'elapsed=watch.Elapsed.TotalSeconds});','''elapsed=watch.Elapsed.TotalSeconds});
        var nonce=Environment.GetEnvironmentVariable("CHALLENGE");
        File.WriteAllText("exit.tmp",Hash(File.ReadAllBytes(Path.Combine(root,"events.jsonl")))+nonce);
        File.Move("exit.tmp","exit.ready");
        var wait=Stopwatch.StartNew();
        while(!File.Exists("exit.ack")) {
            Check(wait.Elapsed.TotalSeconds<8,"exit deadline");
            System.Threading.Thread.Sleep(5);
        }
        Check(File.ReadAllText("exit.ack")==Hash(File.ReadAllBytes("exit.ready")),"wrong exit ack");''')


def plan(base,name,count,test):
    tag='fixture-residency' if test else 'bounded-N-diagnostic'
    prefix=('fixture-' if test else '')+'p130-27255-'+name
    batch=[dict(base['jobs'][0],ordinal=i,episode=prefix+'-'+str(i+1)+'-N',scope=tag) for i in range(count)]
    return dict(base,scope=tag,schema='bounded-residence/1',jobs=batch,cap=2,model=None,
                authorized=False,training=[],updates=0)


def build(t):
    d=t/'evidence'
    src=d/'source'
    src.mkdir(parents=True)
    for name,(filename,h) in SOURCES.items():
        archive=ARCH/filename
        need(sha(archive.read_bytes())==h,name)
        with ZipFile(archive) as z:
            for k in z.namelist():
                path=t/name/k
                if k.startswith('evidence/source/') and not k.endswith('/'):
                    need(path.read_bytes()==z.read(k),'frozen bytes')
            for k in ('build.json','engine.json','native/plan.json','native/jobs.json','receipt.json'):
                need((t/name/'evidence'/k).read_bytes()==z.read('evidence/'+k),'archive contents')
    a,b=[t/k/'evidence' for k in SOURCES]
    base=read(a/'native/plan.json')
    template=read(a/'native/jobs.json')[0]
    paths_to_keep=['contract.py','route-v6.json','Binding.cs','Life.cs','WorldTypes.cs','ChoiceBridge.cs',
        'decode.py','journal.py','life.py','judge107.py','verify115.py','observe115.c',*read(a/'build.json')['inherited']]
    for k in paths_to_keep:shutil.copyfile(a/'source'/k,src/k)
    for k in ['Identity.cs','Cycle.cs','Twin.cs','Exercise.cs']:shutil.copyfile(HERE/k,src/k)
    shutil.copyfile(b/'source/NativeCatalog.cs',src/'NativeCatalog.cs')
    guard=HERE.parent/'host_guard/macos_pressure.py'
    need(sha(guard.read_bytes())==GUARD,'pressure policy')
    shutil.copyfile(guard,src/'macos_pressure.py')
    def put(k,s):
        if k.endswith('.py'):compile(s,k,'exec')
        (src/k).write_text(s.rstrip()+'\n')
    def old(k):return (a/'source'/k).read_text()
    put('Paths.cs',paths((b/'source/Paths.cs').read_text()))
    entry,clean=native(old('Entry.cs'),old('Cleanup.cs'))
    put('Entry.cs',entry)
    put('Cleanup.cs',clean)
    put('Flow.cs',flow(old('Flow.cs')))
    put('Resident.cs',once(old('Resident.cs'),'doc.RootElement.GetArrayLength()==2','doc.RootElement.GetArrayLength() is 1 or 2'))
    audit=old('audit122.py')
    audit=audit[:audit.index('def evidence(')]
    audit=section(audit,'def historical(', 'def tail(', 'import judge107\n\n')
    audit=once(audit,"+(['scan'] if not test else [])" if "+(['scan'] if not test else [])" in audit else "+([] if test else ['scan'])","+['retention']")
    audit=section(audit,"        rec['scan']=one(ev,'scan')","        measured=","")
    audit=once(audit,"label='between' if i==0 else 'final'","label='between' if i+1<len(jobs) else 'final'")
    audit=once(audit,"count==2 and kinds[start:]==['done'] and ev[-1]['game']==jobs[1]","count==len(jobs) and kinds[start:]==['done'] and ev[-1]['game']==jobs[-1]")
    audit=once(audit,"kinds.count('clear')==2","kinds.count('clear')==len(read(folder.parent/'jobs.json'))")
    put('audit122.py',audit)
    put('spec122.py',"""from contract import *
def check(p,test):
    need(test and pin(p/'plan.json')==read(p/'manifest.json')['plan'],'fixture only')
    o,r,j=[read(p/(k+'.json')) for k in ('plan','permit','jobs')]
    need(o['scope']=='fixture-residency' and r['engineStarts']==0 and r['plan']==key(o) and
         r['jobs']==key(j) and r['jobDigests']==list(map(key,o['jobs'])),'binding')
    return o,r,j
""")
    schedule={}
    for case,count in CASES.items():
        o=plan(base,case,count,True)
        jobs=[dict(template,episode=j['episode']) for j in o['jobs']]
        fixture=dict(schema='fixture-only/130',engineStarts=0,training=False,plan=key(o),jobs=key(jobs),
                     jobDigests=list(map(key,o['jobs'])))
        schedule[case]=dict(plan=o,fixture=fixture,jobs=jobs)
    write(d/'schedule.json',schedule)
    drafts=[plan(base,name,n,False) for name,n in [('coldA',1),('coldB',1),('warm',2)]]
    write(d/'proposed.json',dict(schema='unapproved-comparison/130',approved=[],processes=drafts,training=False))
    baseline=sha((src/'route-v6.json').read_bytes())
    def array(v):return '['+','.join(json.dumps(key(j)) for j in v)+']'
    dispatch=[]
    for name,item in schedule.items():
        o=item['plan']
        dispatch.append('case "'+name+'": Plan="'+key(o)+'"; Permit="'+key(item['fixture'])+'"; Jobs="'+key(item['jobs'])+'"; Job='+array(o['jobs'])+'; Deployed='+array(item['jobs'])+'; break;')
    put('Trust.cs','''static class Trust {
    internal const string Baseline="'''+baseline+'''";
    internal static readonly string Plan,Permit,Jobs;
    internal static readonly string[] Job,Deployed;
    static Trust() { switch(System.Environment.GetEnvironmentVariable("CASE")) {
'''+'\n'.join(dispatch)+'''
    default:throw new System.InvalidOperationException("unknown fixture");
    }}
}''')
    put('Closed.cs','''static class Trust {
    internal const string Plan="",Permit="",Jobs="",Baseline="";
    internal static readonly string[] Job=[],Deployed=[];
}''')
    build_binaries(t,src,a)


def build_binaries(t,s,a):
    out=t/'bin'
    out.mkdir()
    dotnet=Path(shutil.which('dotnet')).resolve()
    sdk=sorted(dotnet.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
    refs=Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0'
    need(len(list(refs.glob('*.dll')))>100,'offline references')
    env=dict(os.environ,DOTNET_EnableDiagnostics='0',DOTNET_PROCESSOR_COUNT='1',DOTNET_CLI_TELEMETRY_OPTOUT='1')
    times={}
    def compile_cs(dest,kind,files,extra=()):
        start=time.monotonic()
        subprocess.run([dotnet,sdk,'-nologo','-noconfig','-nostdlib+','-optimize+','-deterministic+',
            '-langversion:latest','-nullable:annotations','-target:'+kind,'-out:'+str(dest),'-parallel-',
            '-pathmap:'+str(t)+'=/__offline130',*['-r:'+str(f) for f in sorted(refs.glob('*.dll'))],
            *extra,*[s/k for k in files]],cwd=t,timeout=45,check=True,env=env)
        times[str(dest.relative_to(out))]=time.monotonic()-start
    for label in ('a','b'):
        (out/label).mkdir()
        compile_cs(out/label/'Twin.dll','library',['Twin.cs'],['-define:OTHER_BUILD'] if label=='b' else [])
    common=['Resident.cs','Binding.cs','Life.cs','Paths.cs','Cycle.cs','Identity.cs']
    compile_cs(out/'Flow.dll','exe',common+['Trust.cs','Flow.cs','WorldTypes.cs','ChoiceBridge.cs','Exercise.cs',
        *read(a/'build.json')['inherited']],['-resource:'+str(s/'route-v6.json')+',DDA.HunterPatrolWeights'])
    write(out/'Flow.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))))
    binary=read(a/'engine.json')
    engines={}
    for name in ('DedicatedServer','BarotraumaCore','Farseer.NetStandard','XNATypes','Lidgren.NetStandard'):
        path=HERE.parents[4]/(name+'.dll')
        need(sha(path.read_bytes())==binary[path.name],'reference fingerprint '+name)
        engines[path.name]=binary[path.name]
    compile_cs(out/'Closed.dll','exe',common+['Entry.cs','Cleanup.cs','NativeCatalog.cs','Closed.cs'],
               ['-r:'+str(HERE.parents[4]/k) for k in engines])
    # This copy is never handed to any launcher.
    image=sha((out/'Closed.dll').read_bytes())
    (out/'Closed.dll').unlink()
    subprocess.run(['clang','-std=c11','-D_DARWIN_C_SOURCE','-O2','-Wall','-Werror','-dynamiclib',
                   s/'observe115.c','-o',out/'own.dylib'],check=True,timeout=20)
    write(t/'evidence/build.json',dict(binaries={str(p.relative_to(out)):sha(p.read_bytes()) for p in out.rglob('*') if p.is_file()},
          metadataOnly=engines,closed=image,seconds=times,compiler=sha(sdk.read_bytes()),archives=SOURCES))


if __name__=='__main__':
    import time
    t=Path(sys.argv[1])
    need(t==t.resolve() and t.parent==Path('/private/tmp') and t.name.startswith('dda-probe130.')
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private root')
    build(t)
