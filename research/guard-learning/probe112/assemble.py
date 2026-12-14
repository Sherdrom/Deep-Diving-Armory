"""Build one private copy. The no-engine assembly shares the emitted production code."""
import os, re, shutil, subprocess, sys
from pathlib import Path
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'probe111'
sys.path.insert(0,str(OLD))
import build as base
from build import put,read,need,sha,hashes,once
from proof import MODEL,STATE
from launch import check,mirror
from watch import inspector,now,append,supervise

PRIOR='probe111-stop-20261214-TbJObaaR'
ARCHIVE='9d2ef4d56694aedb0a11956980d23b08646212abb70a8bc287454562883828aa'
EPISODE='p112-27255-01'
TEST='fixture-only-112'
FILES='assemble.py edges.py fixture.py precheck.py audit.py batch.py package.py CONTRACT.md'.split()
REUSE='audit111.py proof.py guard.c observe.c watch.py small.py Session.cs build.py launch.py'.split()


def root(s):
    t=Path(s)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p112\.[a-zA-Z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private path')
    return t


def entry():
    src=base.entry()
    boot=src[src.index('        Emit("boot",'):src.index('        var message=DebugType')]
    obj=boot.split('Emit("boot",')[1].strip()[:-2]
    src=once(src,'    static void Boot()','    static object BootInfo() => '+obj+';\n    static void Boot(string episode)')
    src=once(src,boot,'''        Emit("boot",BootInfo());
        Emit("binding",new {episode,cursor=port.Cursor,policy=policyHash,state=Session111.State});
''')
    src=once(src,'''            Emit("binding",new {cursor=port.Cursor,policy=policyHash,state=Session111.State});
            Boot();''','''            Boot(job.GetProperty("episode").GetString());''')
    return once(src,'"probe111".ToIdentifier()', '"probe112".ToIdentifier()')


def no_engine(src):
    def part(start,end):
        a=src.index(start)
        return src[a:src.index(end,a)]
    # Include the exact compiled Main, Boot prologue, Emit, and Evaluate, including both
    # port.Choose and its receipt. Only the game-dependent methods have fixture bodies.
    return (src[:src.index('using Barotrauma;')]+'''
static partial class Probe {
    static readonly Stopwatch Clock=Stopwatch.StartNew();
    static readonly string Output=Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT");
    static readonly List<string> Errors=new();
    static JsonElement Script=>JsonDocument.Parse(File.ReadAllBytes("script.json")).RootElement;
    static object BootInfo()=>Script.GetProperty("boot");
    static void Offline() {}
    static void Clear()=>Emit("clear",Script.GetProperty("clear"));
    static void Play(JsonElement job) {
        foreach(var e in Script.GetProperty("frames").EnumerateArray()) {
            string kind=e.GetProperty("kind").GetString();
            if(kind=="load") game=job.GetProperty("episode").GetString();
            worlds=e.GetProperty("worlds").GetInt32();
            tick=e.GetProperty("tick").GetInt32();
            var d=e.GetProperty("data");
            if(kind=="request") {
                var c=d.GetProperty("context");
                int[] legal=c.GetProperty("legal").Deserialize<int[]>();
                Evaluate(d.GetRawText(),c.GetProperty("seat").GetString(),c.GetProperty("seq").GetInt32(),
                    tick,c.GetProperty("origin").GetInt32(),legal.FirstOrDefault(),legal,new double[legal.Length]);
            } else Emit(kind,d);
        }
    }
'''+part('    static int worlds,','    static Action<float>[] pre,post;')+
        part('    static void Need(', '    static Action<float>[] Hooks(')+
        part('    static void Boot(string episode)','        var message=DebugType')+'    }\n'+
        part('    static Session111 port;', '    static Character[] roster;')+src[src.index('    static int Main('):])


def build(t):
    archive=base.ARCH/(PRIOR+'.zip')
    need(sha(archive)==ARCHIVE,'111 drift')
    with ZipFile(archive) as z:
        for name in REUSE:need(z.read(PRIOR+'/source/'+name)==(OLD/name).read_bytes(),name)
    (t/'bin').mkdir()
    base.prev.prepare(t)
    p=t/'evidence'
    base.dependencies(p)
    (p/'prefix.json').unlink()  # 109 compatibility cases are not part of this run
    shutil.copyfile(p/'original.json',p/'probe109/policy.json')
    need(read(p/'source.json')['dda']==read(p/'prior.json')['originalDda'],'DDA')
    job,=[j for j in read(p/'jobs.json') if j['seed']==27255]
    put(p/'jobs.json',[dict(job,episode=EPISODE)])
    ref=read(p/'reference.json')[0]
    put(p/'reference.json',[dict(job=ref['job'],initial=ref['initial'])])
    (p/'probe111').mkdir()
    for name in REUSE:shutil.copyfile(OLD/name,p/'probe111'/name)
    src=entry()
    (p/'entry.cs').write_text(src)
    (p/'Fixture.cs').write_text(no_engine(src))
    g=t/'tree'
    for cmd in [
        ['-arch','x86_64','-I',base.prev.OLD,OLD/'guard.c','-o',g/'Probe'],
        ['-arch','x86_64','-DFIXTURE',OLD/'guard.c','-o',t/'bin/Tiny'],
        ['-dynamiclib',OLD/'observe.c','-o',t/'bin/observe.dylib']]:
        subprocess.run(['clang','-O2',*cmd],check=True,cwd=t)
    files=read(p/'engine.json')
    files['Probe']=sha(g/'Probe')
    files['Probe.dll']=base.compile_cs(t,False)
    put(p/'engine.json',files)
    print('engine entry',files['Probe.dll'])
    compile_fixture(t)


def compile_fixture(t):
    p=t/'evidence'
    need(entry()==(p/'entry.cs').read_text(),'production source')
    (p/'Fixture.cs').write_text(no_engine(entry()))
    refs=sorted(Path('/usr/local/share/dotnet/packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0').glob('*.dll'))
    subprocess.run([base.b.old.DOTNET,base.b.old.CSC,'-nologo','-noconfig','-nostdlib+','-optimize+',
        '-deterministic+','-langversion:latest','-target:exe','-out:'+str(t/'bin/Flow.dll'),
        *['-r:'+str(f) for f in refs],base.P109/'Policy.cs',base.P110/'Residual.cs',OLD/'Session.cs',p/'Fixture.cs'],
        cwd=t,check=True)
    put(t/'bin/Flow.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',
        framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))))


def pin(t):
    p=t/'evidence'
    need((p/'entry.cs').read_text()==entry() and (p/'Fixture.cs').read_text()==no_engine(entry()),'C# drift')
    q=p/'source'
    q.mkdir(exist_ok=True)
    for k in FILES:shutil.copyfile(HERE/k,q/k)
    for k in REUSE:need(sha(OLD/k)==sha(p/'probe111'/k),'111 drift')
    for k in ('Policy.cs','Single.cs','prepare.py','receipt.py','boundary.py','decisions.py'):
        need(sha(base.P109/k)==sha(p/'probe109'/k),k)
    for k in ('head.py','Residual.cs'):need(sha(base.P110/k)==sha(p/'policy110'/k),k)


if __name__=='__main__':
    build(root(sys.argv[1]))
