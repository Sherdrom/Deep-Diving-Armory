"""Produce a closed development-only N schedule in an isolated, non-reusable directory."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bootstrap as boot

HERE=boot.HERE
need,pin,write=boot.need,boot.pin,boot.write


def once(s,a,b):
    need(s.count(a)==1,'source anchor '+a[:72])
    return s.replace(a,b)


def managed(d,t,trust):
    out=t/'pending/projected'
    shutil.copytree(d/'projected',out)
    def change(file,fn):
        p=out/file
        p.write_text(fn(p.read_text()))
    (out/'Trust.cs').write_text(trust)
    for file in HERE.glob('*.cs'):
        shutil.copyfile(file,out/file.name)
    change('Resident.cs',lambda s:once(s,'GetArrayLength()==1','GetArrayLength()==Trust.Job.Length'))
    change('Cycle.cs',lambda s:once(s,'jobs.Length==1','jobs.Length>=1 && jobs.Length<=Trust.Cap'))
    def cleanup(s):
        a=s.index('        Rules.EndGame();')
        b=s.index('        roster=originalHumans=null;',a)
        s=s[:a]+'''        var witnesses=WatchRound(index,port);
        Retire(hunter,subs,witnesses);
'''+s[b:]
        s=once(s,'        Play(job);',"""        var vm=Paths.OpenScript(index,Emit);
        Cohorts.Add((index,"scripts",new[]{vm}));
        Play(job);""")
        s=once(s,'        Isolated("isolated");',"""        Paths.CloseScript(index,vm,Emit);
        Isolated("isolated");""")
        s=once(s,'            Round(doc.RootElement[i],i);' ,'''            if(i>0) { Boundary("between"); Reads.Begin(i); }
            Round(doc.RootElement[i],i);''')
        return once(s,'        Isolated(kind+"_check");','''        if(kind=="clear") {
            if(Old.Any(x=>x.IsAlive) || Cohorts.Any(x=>x.refs.Any(r=>r.IsAlive))) {
                Emit("initial_residual",new{primary=Old.Select(x=>x.IsAlive).ToArray(),
                    tracked=Cohorts.Select(x=>x.refs.Count(r=>r.IsAlive)).ToArray()});
                Paths.ScriptBoundary(Old,Cohorts,Emit);
                Resident.Collect();
            }
            Census(kind);
        }
        else Need(Cohorts.All(x=>x.refs.All(r=>!r.IsAlive)),"cohort reappeared");
        Isolated(kind+"_check");''')
    change('Cleanup.cs',cleanup)
    change('Paths.cs',lambda s:once(s,'var f=Lookup(r);','var f=Reopen(r);'))
    change('Entry.cs',lambda s:once(s,'new {kind,game,pid=Environment.ProcessId,wall=Now,',
        'new {kind,game,pid=Environment.ProcessId,mono=NativeClock.Now(),wall=Now,'))
    change('Entry.cs',lambda s:once(s,'        Command("enablecheats");',
        '        BeginItems();\n        Command("enablecheats");'))
    change('Entry.cs',lambda s:once(s,'        foreach(var hook in post) hook(Dt);',
        '        foreach(var hook in post) hook(Dt);\n        if(world) WatchItems();'))
    return out


def compile_probe(t,src,b,flags):
    dotnet=Path(shutil.which('dotnet')).resolve()
    sdk=sorted(dotnet.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    from contract import key,hashes
    need(pin(sdk)==b['compiler'] and key({p.name:pin(p) for p in refs})==b['reference'],'compiler')
    g=t/'tree'
    need(all(pin(g/f)==v for f,v in b['refs'].items()),'reference images')
    env=dict(HOME=str(t),PATH='/usr/bin:/bin',TMPDIR=str(t)+'/',DOTNET_PROCESSOR_COUNT='1',
        DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_NOLOGO='1',
        DOTNET_CLI_HOME=str(t),DOTNET_gcServer='0',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',
        DOTNET_GENERATE_ASPNET_CERTIFICATE='false')
    def csc(dest,files,libs):
        subprocess.run([dotnet,sdk,*flags['options'],'-out:'+str(dest),'-pathmap:'+str(src)+'=/__resident',
                        *['-r:'+str(p) for p in libs],*files],env=env,cwd=src,timeout=60,check=True)
    b['registered']=hashes(src)
    csc(g/'Probe.dll',sorted(b['registered']),refs+sorted(g/k for k in b['refs']))
    idx=t/'Index.dll'
    csc(idx,[HERE.parent/'probe131/Index.cs'],refs)
    write(t/'Index.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',framework=dict(
        name='Microsoft.NETCore.App',version='11.0.0'))))
    meta=json.loads(subprocess.check_output([dotnet,idx,g/'Probe.dll'],env=env,cwd=t,timeout=12))
    b['entry']=pin(g/'Probe.dll')
    b['metadata']['Probe.dll']=dict(meta,sha=b['entry'])
    b.pop('fixture',None)
    write(t/'pending/build.json',b)


def worker_plans(d,t,groups,cap):
    from contract import encode,read,key,WEIGHTS
    tag='native-residency-development'
    o=read(d/'plan.json')
    original,=read(d/'jobs.json')
    trust=['''static class Trust {
    internal const string Baseline="%s";
    internal const int Cap=%d;
    internal static readonly string Permit,Plan,Jobs;
    internal static readonly string[] Job,Deployed;
    static Trust(){ switch(System.Environment.GetEnvironmentVariable("GAME")) {'''%(WEIGHTS,cap)]
    table={}
    for wave in groups:
        for label in wave:
            p=t/'output'/label
            p.mkdir(parents=True)
            jobs=[]; deployed=[]
            for i in range(cap):
                game=f"res-{t.parent.name.split('.')[-1]}-{t.name}-{label}-{i}-N"
                jobs.append(dict(o['jobs'][0],ordinal=i,scope=tag,episode=game))
                deployed.append(dict(original,episode=game))
            plan=dict(o,schema='resident-n/1',scope=tag,jobs=jobs,cap=cap)
            permit=dict(schema='resident-scope/1',scope=tag,training=False,model=None,updates=0,
                        engineStarts=1,retries=0,maxGames=cap,authorized=False,plan=key(plan),
                        jobs=key(deployed),jobDigests=list(map(key,jobs)),label=label)
            for k,v in [('jobs',deployed),('plan',plan),('permit',permit)]:write(p/(k+'.json'),v)
            table[label]=dict(plan=key(plan),jobs=key(deployed),permit=key(permit),keys=[j['episode'] for j in jobs])
            trust.extend(['case '+json.dumps(jobs[0]['episode'])+':',
                      'Plan="'+key(plan)+'";Jobs="'+key(deployed)+'";Permit="'+key(permit)+'";',
                      'Job='+json.dumps(list(map(key,jobs)))+';Deployed='+json.dumps(list(map(key,deployed)))+';',
                      'break;'])
    trust+=['default:throw new System.InvalidOperationException("unregistered job");}}}']
    return '\n'.join(trust)+'\n',table


def main(w,tag,mode):
    start=time.monotonic()
    d=w/'pending'
    sys.path.insert(0,str(d/'source'))
    import control as c
    import project
    tpl=c.read(w/'template.json')
    need(tpl['archives']==boot.prior.ARCHIVES and tpl['projected']==c.hashes(d/'projected')
         and tpl['sources']==c.hashes(d/'source') and tpl['original']==c.key(c.baseline()),'template change')
    need(re.fullmatch('[a-z][a-z0-9]{1,15}',tag),'trial key')
    t=w/tag
    t.mkdir(mode=0o700)
    (t/'pending').mkdir()
    groups,cap=project.schedule(mode)
    trust,table=worker_plans(d,t,groups,cap)
    subprocess.run(['/bin/cp','-cR',w/'tree',t/'tree'],check=True,timeout=45)
    shutil.copytree(w/'bin',t/'bin')
    src=managed(d,t,trust)
    compile_probe(t,src,c.read(d/'build.json'),c.read(d/'Probe.build'))
    project.release(t,d,mode,groups,cap,table,start)


if __name__=='__main__':
    main(boot.root(sys.argv[1]),sys.argv[2],sys.argv[3])
