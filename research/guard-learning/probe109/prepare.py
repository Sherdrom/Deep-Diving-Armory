"""Offline build only. Import the R108 private staging recipe unchanged."""
from pathlib import Path
import os, sys, json, shutil, re, subprocess
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'probe108'
sys.path.insert(0,str(OLD))
import stage, reference
from stage import b,n,sha,put,need
ARCH108=stage.ARCHIVE.with_name('probe108-20261214-uj4IVRne.zip')
BASE108='1330f381e6bd5c2a1ba0e744c3909a02eab2d702df1c34ce11aa6331cf0c9e46'
SOURCES=('Probe.cs','stage.py','reference.py','run.py','host.c','verify.py')

def root(s):
    t=Path(s)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p109\.[a-zA-Z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private directory')
    return t

def prior():
    need(sha(ARCH108)==BASE108,'R108 archive')
    with ZipFile(ARCH108) as z:
        for f in SOURCES:
            need(z.read('source/'+f)==(OLD/f).read_bytes(),'R108 drift '+f)

def once(s,a,b):
    need(s.count(a)==1,'anchor '+a)
    return s.replace(a,b)

CALL='Func<string,string,int,int,int,int,int[],double[],int>'

def bridge(t,code):
    # Replace only the observation-only assertion in this isolated 107 copy.
    f=t/'compile/source'/b.AI/'HunterPatrol.cs'
    f.write_text(once(f.read_text(),'''        if (destination>=0 && selected!=map.Rooms[destination].ID)
            throw new InvalidOperationException("Observation changed native decision");''','''        if (destination>=0 && selected!=map.Rooms[destination].ID) {
            if (!legal.Contains(selected)) throw new InvalidOperationException("Illegal route");
            destination=Array.FindIndex(map.Rooms,h=>h.ID==selected);
            if (destination<0) throw new InvalidOperationException("Missing route");
        }'''))
    code=once(code,'private static int calls;', 'private static int calls;\n    private static string? pending;')
    code=once(code,'Write("route_inputs",RouteCapture.Seal(context,capture.Snapshot(mapId,legal)));','''if (pending!=null) throw new InvalidOperationException("pending");
        var packet=capture.Snapshot(mapId,legal);
        var sealedInput=RouteCapture.Seal(context,packet);
        pending=System.Text.Json.JsonSerializer.Serialize(new {context,packet});
        Write("route_inputs",sealedInput);''')
    return once(code,'Write("ranks",new {episode, frame, seat=',f'''var evaluate=({CALL})AppDomain.CurrentDomain.GetData("probe.evaluate")!;
        int index=evaluate(pending ?? throw new InvalidOperationException("missing"),Who(c),ex.Count+1,
            frame,room,original,legal.ToArray(),scores.ToArray());
        pending=null;
        if (legal.Length==0 ? index!=-1 : (uint)index>=legal.Length) throw new InvalidOperationException("index");
        pick=pick with {{ Actual=index==-1?0:legal[index], Status="external" }};
        Write("ranks",new {{episode, frame, seat=''')

def entry():
    code=(OLD/'Probe.cs').read_text()
    def cut(a,z):
        nonlocal code
        code=once(code,code[code.index(a):code.index(z,code.index(a))],'')
    cut('    // Synchronous baseline','    static void Pump')
    cut('    // Engine scratch','    static void Clear')
    cut('        var watch=new','        double start=Now;')
    code=code[:code.index('    static int Main')]+'}\n'+(HERE/'Single.cs').read_text()
    for a,z in [('static class Probe','static partial class Probe'),
      ('(Func<string,double[],int>)EvaluateN',f'({CALL})Evaluate'),
      ('health=c.Vitality,dead=', 'removed=c.Removed,captured=c.LockHands && c.Submarine==Submarine.MainSub,health=c.Vitality,loss=Loss(c),dead='),
      ('int[] ids=Stage(job);','''int[] ids=Stage(job);
        roster=ids.Select(id=>(Character)Entity.FindEntityByID((ushort)id)).ToArray();
        last=new State[3];
        foreach(var c in roster) c.OnDeath+=Death;
        Track(ids);'''),
      ('tick++; Step(1);','tick++; Step(1); Track(ids);'),
      ('Old.AddRange(watch);','foreach(var actor in roster) actor.OnDeath-=Death;'),
      ('        DropScratch();\n        if(dev) Retainers();',''),
      ('"probe108".ToIdentifier()', '"probe109".ToIdentifier()')]:
        code=once(code,a,z)
    return code

def build(t):
    prior()
    g=t/'tree'
    p=t/'Probe.cs'
    p.write_text(entry())
    refs=list((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    refs+=[g/(f+'.dll') for f in ['DedicatedServer','BarotraumaCore','Farseer.NetStandard','XNATypes','Lidgren.NetStandard']]
    subprocess.run([b.old.DOTNET,b.old.CSC,'-nologo','-noconfig','-nostdlib+','-langversion:latest',
        '-optimize+','-deterministic+','-target:exe','-out:'+str(g/'Probe.dll'),
        *['-r:'+str(f) for f in refs],p,HERE/'Policy.cs'],check=True,cwd=t)
    put(t/'build.json',{f.name:sha(f) for f in [HERE/'prepare.py',HERE/'Single.cs',HERE/'Policy.cs',p,g/'Probe.dll']})
    print('entry',sha(g/'Probe.dll'))

def prepare(t):
    prior()
    stage.adapter=lambda code: bridge(t,code)
    arguments=b.arguments
    b.arguments=lambda src: [*arguments(src),f'-p:PathMap={src}=/__DDAProbe109/compile']
    try:stage.prepare(t)
    finally:b.arguments=arguments
    reference.extract(t)
    out=t/'evidence'
    jobs=json.loads((out/'jobs.json').read_bytes())
    for j in jobs:j['episode']='p109-'+str(j['seed'])
    put(out/'jobs.json',jobs)
    (t/'tree/jobs.json').unlink() # Each clone receives just its own opening.
    files=json.loads((out/'engine.json').read_bytes())
    del files['jobs.json']
    put(out/'engine.json',files)

if __name__=='__main__':
    t=root(sys.argv[1])
    if sys.argv[2]=='prepare':prepare(t)
    elif sys.argv[2]!='build':raise SystemExit('prepare | build')
    build(t)
