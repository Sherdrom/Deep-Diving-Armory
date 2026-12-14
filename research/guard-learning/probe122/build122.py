"""Generate private code from verified archives, no engine invocation."""
from pathlib import Path
import sys,shutil,subprocess,os
sys.path.insert(0,str(Path(__file__).resolve().parent))
from spec122 import *

def copy(a,b):
    b.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(a,b)

def stage_build(t):
    sys.path.insert(0,str(HERE.parent/'probe109'))
    import prepare as old
    stage=old.stage
    p=t/'evidence'
    a=t/A
    for k,h in ARCHIVES.items():need(pin(ARCH/(k+'.zip'))==h,k)
    old.prior()
    def adapter(s):
        old.bridge(t,s)
        return (a/'source/ChoiceBridge.cs').read_text()
    stage.adapter=adapter
    args=stage.b.arguments
    stage.b.arguments=lambda src:[*args(src),f'-p:PathMap={src}=/__DDAProbe109/compile']
    stage.prepare(t)
    s=read(p/'source.json')
    prev=read(a/'source.json')
    need(s['dda']==prev['dda']==DDA and s['tree']==prev['tree'] and s['adapter']==prev['adapter'],'same N build')
    g=t/'tree'
    j,=[x for x in read(p/'jobs.json') if x['seed']==27255]
    need(dict(j,episode='old',lifeRule=RULE)==dict(read(a/'native/plan.json')['scenario'],build=DDA,episode='old'),'opening')
    for d in (g,p):(d/'jobs.json').unlink()
    engine=read(p/'engine.json')
    del engine['jobs.json']
    prior=read(a/'engine.json')
    changed={k for k in set(engine)|set(prior) if engine.get(k)!=prior.get(k)}
    print('stage',changed,flush=True)
    need(changed<={ 'serversettings.xml','Probe','Probe.dll'},'version map')
    stage.put(p/'engine.json',engine)
    for k in ('contract.py','Life.cs','ChoiceBridge.cs','route-v6.json','host.c','host115.c','observe115.c','watch.py'):
        copy(a/'source'/k,p/'source'/k)
    for k in ('source.json','engine.json','receipt.json','native/plan.json'):
        name={'receipt.json':'denial121.json','native/plan.json':'plan121.json'}.get(k,k)
        copy(a/k,p/'history'/name)
    for k in ('receipt120.json','collection.json','jobs.json','reference.json'):copy(a/'history'/k,p/'history'/k)
    copy(t/B/'diagnostic.json',p/'history/diagnostic108.json')
    copy(HERE/'permit.json',p/'source/permit.json')
    for test in (True,False):
        f=p/('dry' if test else 'native')
        f.mkdir()
        for name,v in zip(('plan','permit','jobs'),release(p,test)):write(f/(name+'.json'),v)
        print(key(check(p,test)[0]))

def readers(t):
    a=t/A/'source'
    d=t/'evidence/source'
    for name in ('judge107.py','life.py'):copy(a/name,d/name)
    src=(a/'journal.py').read_text()
    val=(a.parent/'policy110/head.py').read_text()
    val=val[val.index('def validate_input'):val.index('def linear(')]
    src=section(src,'def history','def validate_choice','def real(v):return type(v) in (int,float) and math.isfinite(v)\n'+val)
    src=src.replace('    import head\n','').replace('head.validate_input','validate_input')
    src=section(src,"        need(j['arm']=='L'",'    target=legal',"        raise ValueError('N only')\n")
    src=once(src,"    current=None","    inside=[]\n    current=None")
    src=once(src,"        if k=='switches':","""        if current and pending is None:
            need(k in ('actions','before','route_inputs','return') and t==current[1],'rank window')
        if k=='switches':""")
    src=once(src,"            current=(seat,t,d['origin'])","""            current=(seat,t,d['origin'])
            entered=pos
            expiry=None""")
    src=once(src,"line(pos-1,'enter')['seat']==seat","""pos==entered+1+(expiry is not None) and
                 line(entered,'enter')['seat']==seat and line(entered,'enter')['call']==clocks[seat] and
                 (expiry is None or encode(d['previous'])==encode(expiry)==encode(line(pos-1,'actions')))""")
    src=once(src,'            closed[k2]=d',"""            if current and pending is None:
                need(pos==entered+1 and expiry is None and (seat,t)==current[:2] and active.get(seat) is x
                     and d['seq']==count[seat] and x['start']<t and x['received'] is None and
                     (d['outcome'],d['reason'])==('failed','native_deadline') and
                     encode(line(pos+1,'before'))==encode(dict(seat=seat,previous=d)),'deadline inside call')
                line(pos+2,'route_inputs')
                expiry=d
                inside.append(dict(enter=entered,frame=t,call=clocks[seat],seat=seat,previous=d['seq']))
            closed[k2]=d""")
    src=once(src,"if j['scope']==SCOPE:need(","if j['scope']=='fixture-residency':need(")
    src=once(src,"dict(choose=sum(clocks.values())","dict(deadlines=inside,choose=sum(clocks.values())")
    (d/'journal.py').write_text(src)
    r=(a/'review121.py').read_text()
    fn=r[r.index('def one('):r.index('def tail(')]+r[r.index('def score_check'):r.index('def process(')]+r[r.index('def engine'):r.index('def verify_gate')]
    fn=once(fn,"and not s['inactive']","and 0<=s['inactive']<=6")
    fn=once(fn,'grant,test,exe):','grant,test,exe,pre):')
    fn=once(fn,"    need(one(ev,'binding')==binding(j,grant,[job]),'deployment binding')","    need(j['arm']=='N','route source')")
    fn=once(fn,'else engine(p,ev,job,exe,first)','else engine(p,pre+ev,job,exe,first)')
    fn=section(fn,"    sys.path.insert(0,str(p/'policy110'))","    records,executions,summary","    model=None\n")
    fn=once(fn,"one(ev,'done')['cursor']","one(ev,'round_end' if any(x['kind']=='round_end' for x in ev) else 'done')['cursor']")
    fn=section(fn,"    if test:\n        need(summary['choose']","    opening=dict(")
    fn=fn.replace('route-evaluation-only/121','resident-diagnostic/122')
    (d/'decode.py').write_text('import struct,math,journal,life,judge107\nfrom pathlib import Path\nfrom spec122 import *\n'+fn.rstrip()+'\n')
    (d/'verify115.py').write_text(once((a/'verify115.py').read_text(),'from review121 import','from audit122 import'))
    m=(a/'monitor115.py').read_text()
    m=once(m,"            if not (cwd/'exit.ready').exists():continue","""            v.checkpoint(cwd,d,w,fixture,sample)
            if not (cwd/'exit.ready').exists():continue""")
    (d/'monitor115.py').write_text(m)
    copy(HERE/'spec122.py',d/'spec122.py')

def generate(t):
    a=t/A/'source'
    d=t/'evidence/source'
    s=(a/'Entry.cs').read_text()
    s=section(s,'        Need(Binding.Game','        var message=')
    s=section(s,'        Need(AppDomain.CurrentDomain.GetData("probe.evaluate")','        Emit("ready"')
    s=once(s,'deadline=game==""?180:Now+180;', 'deadline=Old.Count==0?180:Math.Min(555,Now+177);')
    s=section(s,'        Command("stage actionend"','    static IList Coroutines','    }\n')
    q=(t/B/'source/Probe.cs').read_text()
    s=section(s,'    static void Clear()','}\nstatic partial class Probe',q[q.index('    static void DropScratch'):q.index('    // Bounded development')])
    s=section(s,'            dev=args','            return 0;', '            dev=false;\n            RunBatch();\n')
    (d/'Entry.cs').write_text(s)
    b=(a/'Binding.cs').read_text()
    b=section(b,'using static Residual;', '    internal static object Graph','using static Resident;\nstatic class Binding\n{\n')
    (d/'Binding.cs').write_text(b.replace('Trust121.','Trust.'))
    for test in (True,False):
        plan,r,jobs=check(t/'evidence',test)
        constants=dict(Plan=key(plan),Permit=key(r),Baseline=WEIGHTS,Jobs=key(jobs))
        text='static class Trust\n{\n'
        for k,v in constants.items():text+='    internal const string '+k+'="'+v+'";\n'
        for name,items in [('Job',plan['jobs']),('Deployed',jobs)]:
            text+='    internal static readonly string[] '+name+'=['+','.join('"'+key(j)+'"' for j in items)+'];\n'
        (d/('FlowTrust.cs' if test else 'NativeTrust.cs')).write_text(text+'}\n')
    for k in ('Resident.cs','Cleanup.cs','Flow.cs'):copy(HERE/k,d/k)
    fake=(HERE.parent/'duties/training/LinkProbe.cs.in').read_text().split('// Same additive taps')[0]
    fake=once(fake,'public bool IsDead => false;', 'public bool IsDead { get; set; }')
    (d/'WorldTypes.cs').write_text(fake)
    for f in (t/A/'seam').glob('*.cs'):copy(f,d/f.name)

def compile_all(t):
    sys.path.insert(0,str(HERE.parent/'probe108'))
    import stage
    p=t/'evidence'
    readers(t)
    generate(t)
    g=t/'tree'
    s=p/'source'
    inc=t/'bcl'
    inc.mkdir(exist_ok=True)
    (t/'bin').mkdir(exist_ok=True)
    e=read(p/'engine.json')
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    common=[s/(v+'.cs') for v in ('Resident','Binding','Life')]
    fake=[s/f.name for f in sorted((t/A/'seam').glob('*.cs'))]+[s/'WorldTypes.cs',s/'ChoiceBridge.cs']
    def compile_cs(target,extra,libs):
        subprocess.run([stage.b.old.DOTNET,stage.b.old.CSC,'-nologo','-noconfig','-nostdlib+','-optimize+',
            '-langversion:latest','-deterministic+','-nullable:annotations','-target:exe','-out:'+str(target),
            *['-r:'+str(k) for k in refs],*libs,*common,*extra],cwd=t,check=True,timeout=60)
    compile_cs(g/'Probe.dll',[s/'Entry.cs',s/'Cleanup.cs',s/'NativeTrust.cs'],['-r:'+str(g/(n+'.dll')) for n in
           ('DedicatedServer','BarotraumaCore','Farseer.NetStandard','XNATypes','Lidgren.NetStandard')])
    compile_cs(inc/'Flow.dll',[s/'Flow.cs',s/'FlowTrust.cs',*fake],['-resource:'+str(s/'route-v6.json')+',DDA.HunterPatrolWeights'])
    (inc/'host.c').write_text((s/'host.c').read_text().replace('./Probe','./Flow'))
    copy(s/'host115.c',inc/'host115.c')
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
            copy(g/name,inc/name)
    (inc/'Flow.deps.json').unlink(missing_ok=True)
    write(inc/'Flow.deps.json',dict(runtimeTarget=deps['runtimeTarget'],compilationOptions={},
        targets={target:{k:core,'Flow/1.0.0':dict(runtime={'Flow.dll':{}})}},
        libraries={k:deps['libraries'][k],'Flow/1.0.0':deps['libraries']['Probe/1.0.0']}))
    copy(g/'Probe.runtimeconfig.json',inc/'Flow.runtimeconfig.json')
    e.update({'Probe':pin(g/'Probe'),'Probe.dll':pin(g/'Probe.dll')})
    need(e['Probe']==read(t/A/'engine.json')['Probe'],'host')
    stage.put(p/'engine.json',e)
    for k in ('host.c','host115.c'):(inc/k).unlink()
    build=dict(bin=hashes(t/'bin'),bcl=hashes(inc),engine=pin(p/'engine.json'),dda=DDA,host=e['Probe'],
               entry=e['Probe.dll'],registered=[f.name for f in common]+['Entry.cs','Cleanup.cs','NativeTrust.cs'],
               inherited=hashes(t/A/'seam'),base=read(p/'source.json')['base'])
    (p/'build.json').write_bytes(encode(build))
    print('private entries',build['entry'],build['bcl']['Flow.dll'])

if __name__=='__main__':
    t=root(sys.argv[1])
    need(not (t/'evidence/native/freeze.json').exists(),'sealed')
    if sys.argv[2]=='stage':stage_build(t)
    elif sys.argv[2]=='build':compile_all(t)
    else:raise ValueError('offline mode')
