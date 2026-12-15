"""Single-core compile-only native projection, BCL-only execution and Python reader tests."""
import ast
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import project_setup as project
import report
from setup_audit import KINDS, HEAP_CAP, check, need

# No grants, jobs or launchable host in the compile fixture.
TRUST = '''static class Trust {
    internal const string Baseline="invalid";
    internal const int Cap=5;
    internal static readonly string Permit="invalid",Plan="invalid",Jobs="invalid";
    internal static readonly string[] Job={},Deployed={};
    static Trust() { throw new System.InvalidOperationException("compile only"); }
}
'''

PURE = '''
using System;
using System.Text.Json;
static class Tests {
    static void Reject(Action f) {
        try { f(); } catch (InvalidOperationException) { return; }
        throw new Exception("accepted bad boundary");
    }
    static void Main() {
        Reject(()=>new SetupProbe("demo-a-0-L",27262,5,0,1,0));
        Reject(()=>new SetupProbe("demo-a-1-L",27255,5,6,11,0));
        Reject(()=>new SetupProbe("demo-a-1-L",27255,5,0,1,0));
        Reject(()=>new SetupProbe("demo-e-0-L",27255,5,0,1,0));
        Reject(()=>new SetupProbe("demo-a-0-L",27255,6,0,1,0));
        var bad=new SetupProbe("demo-a-0-L",27255,5,0,1,0);
        Reject(()=>bad.Finish(3,0.05,false,0,0));
        Reject(()=>bad.Finish(121,0.05,true,0,0));
        if(!SetupProbe.UseOne(0,0,0,512L<<20) || SetupProbe.UseOne(0,0,0,(512L<<20)+1))
            throw new Exception("fallback");
        for(int phase=0;phase<=1;phase++) foreach(char s in (phase==0?"abcd":"ab"))
            for(int i=0;i<5;i++) {
                var a=NativeClock.Now();
                var b=NativeClock.Now();
                var p=new SetupProbe($"demo-{s}-{i}-L",27255,5,6*i,11*i+1,phase);
                var row=p.Finish(3,i*100+.05,true,a,b);
                Console.WriteLine(JsonSerializer.Serialize(row));
            }
    }
}
'''


def bad(f, why):
    try:
        f()
    except ValueError as exc:
        need(why in str(exc),'wrong failure '+str(exc))
        return
    raise AssertionError(why)


def digest(p):
    return project.sha(p.read_bytes())


def key(obj):
    return project.sha((json.dumps(obj,sort_keys=True,separators=(',',':'))+'\n').encode())


def fixture(w):
    src = w/'projected'
    src.mkdir()
    reader = w/'source'
    reader.mkdir()
    prefix = 'evidence/run/pending/'
    with report.archive(0) as z:
        meta = json.loads(z.read(prefix+'build.json'))
        for name,pin in meta['registered'].items():
            need(name == Path(name).name and name.endswith('.cs'),'registered name')
            raw = z.read(prefix+'projected/'+name)
            need(project.sha(raw)==pin,'projected hash')
            if name != 'Trust.cs':
                (src/name).write_bytes(raw)
        (reader/'protocol.py').write_bytes(z.read(prefix+'source/protocol.py'))
    (src/'Trust.cs').write_text(TRUST)
    old = (src/'Entry.cs').read_text()
    (src/'Entry.cs').write_text(old.replace('Step(180);','Step(179);'))
    bad(lambda:project.native(src),'changed setup scope')
    (src/'Entry.cs').write_text(old)
    bad(lambda:project.native(src,True),'setup phase')
    bad(lambda:project.reader(reader,2),'setup phase')
    # Exercise the second, independent source reconstruction in the user's temp root.
    with tempfile.TemporaryDirectory(prefix='map-setup-copy-') as temp:
        other = Path(temp).resolve()
        shutil.copytree(src,other/'projected')
        shutil.copytree(reader,other/'source')
        replay = dict(project.native(other/'projected'),**project.reader(other/'source'))
    pins = dict(project.native(src),**project.reader(reader))
    need(pins==replay,'nondeterministic projection')
    bad(lambda:project.native(src),'fresh projection')
    bad(lambda:project.reader(reader),'fresh projection')
    text = (src/'Entry.cs').read_text()
    need(text.count('Need(i<120,"loading coroutine"); Pump(false); pumps++;')==1 and
         text.count('new SetupProbe(')==1 and text.count('probe.Finish(')==1 and
         all(digest(src/n)==h for n,h in meta['registered'].items()
             if n not in ('Trust.cs','Entry.cs')),'scope')
    # The actual inserted check must run inside the original round gate before check_tracking.
    tree = ast.parse((reader/'protocol.py').read_text())
    fn, = (f for f in tree.body if isinstance(f,ast.FunctionDef) and f.name=='inspect_round')
    idx, = (i for i,l in enumerate(fn.body) if isinstance(l,ast.ImportFrom) and l.module=='setup_audit')
    need(fn.body[idx+2].value.func.id=='check_tracking','reader continuation')
    entry = compile(ast.Module(body=fn.body[idx:idx+2],type_ignores=[]),'reader','exec')
    return meta,src,entry,pins


def build(w,meta,src):
    dot = Path(shutil.which('dotnet')).resolve()
    sdk = sorted(dot.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
    refs = sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    libs = sorted(HERE.parents[4]/k for k in meta['refs'])
    need(digest(sdk)==meta['compiler'] and key({p.name:digest(p) for p in refs})==meta['reference']
         and all(digest(p)==meta['refs'][p.name] for p in libs),'compiler metadata')
    env = dict(PATH='/usr/bin:/bin',HOME=str(w),TMPDIR=str(w)+'/',DOTNET_CLI_HOME=str(w),
               DOTNET_PROCESSOR_COUNT='1',DOTNET_EnableDiagnostics='0',DOTNET_NOLOGO='1',
               DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_gcServer='0',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
               DOTNET_GENERATE_ASPNET_CERTIFICATE='false')
    def build_one(folder,dest,images,kind):
        cmd = [dot,sdk,'-nologo','-noconfig','-nostdlib+','-optimize+','-deterministic+',
               '-parallel-','-langversion:latest','-nullable:annotations','-target:'+kind,
               '-out:'+str(dest),'-pathmap:'+str(folder)+'=/__test']
        subprocess.run(cmd+['-r:'+str(f) for f in refs+images]+sorted(f.name for f in folder.glob('*.cs')),
                       cwd=folder,env=env,timeout=60,check=True)
    build_one(src,w/'NeverRun.dll',libs,'library')
    bcl = w/'pure'
    bcl.mkdir()
    for name in ('SetupProbe.cs','NativeClock.cs'):
        shutil.copyfile(src/name,bcl/name)
    (bcl/'Fixture.cs').write_text(PURE)
    build_one(bcl,bcl/'Fixture.dll',[],'exe')
    (bcl/'Fixture.runtimeconfig.json').write_text(json.dumps(dict(runtimeOptions=dict(tfm='net11.0',
        framework=dict(name='Microsoft.NETCore.App',version='11.0.0')))))
    output = subprocess.check_output([dot,'Fixture.dll'],env=env,cwd=bcl,timeout=30)
    return [json.loads(x) for x in output.splitlines()]


def timeline(cap):
    i = cap['index']
    game = 'demo%d-%s-%d-L'%(cap['phase'],chr(97+cap['slot']),i)
    a,b = cap['vesselStart'],cap['finish']
    stamps = (a-2,a-.01,cap['vesselEnd'],b+.01,b+1)
    layout = 'deep_meet_on_the_battleground'
    seed = 'dda-duty-27255'
    data = [dict(episode=game,index=i),dict(index=i,reinitialized=i>0),
            {'seed':seed,'sub':'LocalMods/Deep-Diving-Armory/sub/'+layout+'.sub','global':i*100},
            dict(mapSetup=cap,old=[False]*6*i,level=seed,sub=layout,round=0),
            {'inactive':0,'global':i*100+3.2,'placementStart':b+.02}]
    return [dict(kind=k,game=game,pid=100+cap['slot']+cap['phase']*10,tick=0,mono=t,data=d,
                 worlds=i*6000+(189 if k=='stage' else 0)) for k,t,d in zip(KINDS,stamps,data)]


def tests(w,caps,entry):
    need(len(caps)==30,'fixture count')
    for n,cap in enumerate(caps):
        phase,slot,i = n//20,n%20//5,n%5
        ev = timeline(cap)
        r = check(ev,i,phase)
        need((r['phase'],r['slot'],r['index'],r['single']) ==
             (phase,'abcd'[slot],i,('ad' if i%2==phase else 'bc').find(r['slot'])>=0),'cross assignment')
        if not phase:
            exec(entry,dict(ev=ev,idx=i))
        folder = w/str(phase)/'output'/r['slot']/'capture'
        folder.mkdir(parents=True,exist_ok=True)
        with (folder/'events.jsonl').open('a') as f:
            for e in ev:
                print(json.dumps(e,separators=(',',':')),file=f)
    for roots in (['0',w/'0'],['0',w/'0','1',w/'1']):
        result = report.compare(roots)
        for k,count in (('first',2),('later',8)):
            need(result[k]['assignedSingle']['n']==result[k]['assignedDouble']['n']==count,'balance')
        need(result['fallbacks']==0,'unexpected fallback')
    bad(lambda:report.compare(['1',w/'0']),'assignment')
    ev = timeline(caps[2])
    for change,why in ((dict(slot=3),'assignment'),(dict(pumps=2),'assignment'),
                       (dict(heap=HEAP_CAP+1),'collection mode'),(dict(clock=0),'loading clock'),
                       (dict(priorDead=False),'assignment'),(dict(vesselEnd=0),'inner stamps'),
                       (dict(readyGen=caps[2]['waitedGen']),'collection count'),
                       (dict(single=1),'collection mode'),(dict(phase=1),'assignment')):
        e = copy.deepcopy(ev)
        e[3]['data']['mapSetup'].update(change)
        bad(lambda:exec(entry,dict(ev=e,idx=2)),why)
    e = copy.deepcopy(ev)
    c = e[3]['data']['mapSetup']
    c.update(heap=HEAP_CAP+1,single=False,finishGen=c['waitedGen']+1)
    need(not check(e,2,0)['single'],'high heap fallback')
    c['finishGen'] -= 1
    bad(lambda:check(e,2,0),'collection count')
    bad(lambda:check(ev[1:],2,0),'phase order')
    for n,k,v,why in ((3,'old',[True]*12,'prior state'),(3,'sub','other','map'),
                      (4,'inactive',1,'prior state'),(4,'global',200,'fixed steps'),
                      (4,'placementStart',0,'inner stamps'),(1,'index',1,'script index')):
        e = copy.deepcopy(ev)
        e[n]['data'][k] = v
        bad(lambda:check(e,2,0),why)
    missing = copy.deepcopy(ev)
    del missing[3]['data']['mapSetup']
    bad(lambda:check(missing,2,0),'schema')
    ev[2]['game'] = 'other'
    bad(lambda:check(ev,2,0),'identity')


if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir='/private/tmp',prefix='map-setup-bcl-') as tmp:
        w = Path(tmp)
        meta,src,entry,pins = fixture(w)
        tests(w,build(w,meta,src),entry)
    print(json.dumps(dict(status='PASS_OFFLINE',runtime=key(project.sources()),sources=project.sources(),
                          compileFixture=pins,engineStarts=0),sort_keys=True))
