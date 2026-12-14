"""Compile the isolated DDA, the strictly pinned evaluation entry and a disjoint BCL process."""
import sys,subprocess,shutil
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from gate121 import *

def copy(a,b):
    b.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(a,b)

def once(s,a,b):
    need(s.count(a)==1,'anchor '+a[:50])
    return s.replace(a,b)

def between(s,a,b,repl=''):
    return once(s,s[s.index(a):s.index(b,s.index(a))],repl)

def entry(a):
    s=(a/'entry.cs').read_text()
    s=between(s,'    static Session116 port;','    static Character[] roster;', '''    static void Publish(string kind,object data) {
        Offline();
        if(kind=="proposal") {
            var ticket=JsonSerializer.SerializeToElement(data).GetProperty("ticket");
            var seat=ticket.GetProperty("seat").GetString();
            Need(ticket.GetProperty("frame").GetInt32()==tick && life!=null,"clock");
            life.Request(seat=="h0"?0:seat=="h1"?1:-1,tick,ticket.GetProperty("seq").GetInt32());
        }
        if(kind=="choice") decisions++;
        Emit(kind,data);
    }
''')
    s=between(s,'        Emit("binding",','        var message=', '''        Need(Binding.Game==episode,"episode");
        Emit("binding",Binding.Data);
''')
    s=between(s,'        AppDomain.CurrentDomain.SetData("probe.evaluate"','        Emit("ready"', '''        Need(AppDomain.CurrentDomain.GetData("probe.evaluate")!=null,"missing evaluator");
''')
    s=once(s,'        Emit("stage",','''        Emit("graph",Binding.Graph(bridge.Assembly.GetType("DDA.EnemyAI.HunterPatrol",true),Submarine.MainSub,h=>((Hull)h).ID));
        Emit("stage",''')
    s=between(s,'            var bytes=File.ReadAllBytes("policy.json");','            Boot(job.', '''            Binding.Open(Publish);
''')
    return between(s,'            Emit("done",','            return 0;', '''            Need(decisions==Binding.Port.Count,"consumption");
            Emit("done",Binding.Done(worlds,Now));
''')

def fixture(q):
    s=(q/'source/Fixture.cs').read_text()
    s=between(s,'        Check(FixtureTrust.Jobs','        var sub=', '''        string game=Environment.GetEnvironmentVariable("GAME"),pair="alpha";
        bool bare=false;
        string cwd=Environment.GetEnvironmentVariable("N8_RESEARCH_OUTPUT");
        Directory.SetCurrentDirectory(cwd);
        using var log=new StreamWriter(new FileStream("events.jsonl",FileMode.CreateNew,FileAccess.Write)){AutoFlush=true};
        int t=0,pid=Environment.ProcessId;
        var time=System.Diagnostics.Stopwatch.StartNew();
        void Emit(string kind,object data)=>log.WriteLine(JsonSerializer.Serialize(new {game,pid,tick=t,worlds=t,wall=time.Elapsed.TotalSeconds,kind,data}));
        void Qualify()=>Emit("eligibility",new {declared=true,sandbox=true,clients=0,manager=true,bots="Normal",member=false,mode="outside-crew"});
        void Open(Action<string,object> decision) {
            Emit("boot",new {entry=Hash(File.ReadAllBytes(Assembly.GetExecutingAssembly().Location)),fixture=true});
            Directory.SetCurrentDirectory(Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location));
            Binding.Open(decision);
            Emit("binding",Binding.Data);
            using var j=JsonDocument.Parse(bytes);
            File.WriteAllBytes(Path.Combine(cwd,game+".registration"),JsonSerializer.SerializeToUtf8Bytes(
                new {game,geometry=S(j.RootElement,"geometry"),opening=S(j.RootElement,"opening")}));
        }
''')
    s=between(s,'        Emit("boot",new {jobHash','        if(!bare) {','''        Life life=null;
        Open(Decision);
''')
    s=once(s,'        Emit("stage",','''        Emit("graph",Binding.Graph(typeof(HunterPatrol),sub,h=>((Hull)h).ID));
        Emit("stage",''')
    s=once(s,'        var life=new Life','        Qualify();\n        life=new Life')
    s=between(s,'        var port=bare?', '        void Visit', '        var port=Binding.Port;\n')
    s=once(s,'            life.Track(t,Position);','            if(t>0) Qualify();\n            life.Track(t,Position);')
    s=between(s,'        Emit("done",','        return 0;', '''        Emit("clear",new {fixture=true});
        Emit("done",Binding.Done(t,time.Elapsed.TotalSeconds));
''')
    return s

def first(t,p):
    a,q,u=t/A,t/B,t/V
    for name,h in ARCHIVES.items():need(pin(HOME/(name+'.zip'))==h,name)
    for name,h in PINS.items():need(pin(a/(name+'.json'))==h,name)
    for k,h in read(a/'source/release.json')['archives'].items():need(pin(HOME/(k+'.zip'))==h,k)
    for k in ('model','state'):
        need(pin(u/(k+'-10.json'))==pin(q/'history'/(k+'.json'))==pin(a/('policy.json' if k=='model' else 'state.json')),k)
    for k in ('receipt','plan','freeze'):
        copy(q/(k+'.json'),p/'history'/({'plan':'base120'}.get(k,k+'120')+'.json'))
    for k in ('lineage.json','engine.json','source.json'):copy(a/k,p/'history'/k)
    for k in ('historical.json','probe109/policy.json','policy110/head.py','policy113/admission.py','policy113/whole.py'):
        copy(q/k,p/k)
    for f in (q/'history').iterdir():copy(f,p/'history'/f.name)
    for k in ('PairPort.cs','contract.py','reader.py','Fixture.cs'):
        need(pin(HERE.parent/'probe120'/k)==pin(q/'source'/k),k)
    s=p/'source'
    for k in ('PairPort.cs','Policy.cs','Residual.cs','Life.cs','ChoiceBridge.cs','contract.py','reader.py','life.py','route-v6.json'):
        copy(q/'source'/k,s/k)
    copy(HERE/'permit.json',s/'permit.json')
    copy(HERE/'Binding.cs',s/'Binding.cs')
    need(pin(u/'receipt.json')==UPDATE and pin(a/'jobs.json')==pin(q/'history/jobs.json'),'source')
    for test in (False,True):
        plan,r=release(p,test)
        check(plan,r,(plan,r),test)
        target=p/('dry' if test else 'native')
        target.mkdir()
        write(target/'plan.json',plan)
        write(target/'permit.json',r)
    print('external',key(release(p)[0]),key(release(p)[1]),flush=True)

def assemble(t,p):
    sys.path.insert(0,str(HERE.parent/'probe109'))
    import prepare as old
    old.prior()
    stage=old.stage
    q=t/B
    def adapter(s):
        old.bridge(t,s)
        return (q/'source/ChoiceBridge.cs').read_text()
    stage.adapter=adapter
    args=stage.b.arguments
    stage.b.arguments=lambda src:[*args(src),f'-p:PathMap={src}=/__DDAProbe109/compile']
    stage.prepare(t)
    g=t/'tree'
    src=read(p/'source.json')
    prev=read(p/'history/source.json')
    changes={k:[prev['tree'].get(k),h] for k,h in src['tree'].items() if h!=prev['tree'].get(k)}
    need(set(src['tree'])==set(prev['tree']) and len(changes)==1 and next(iter(changes)).endswith('/ChoiceBridge.cs')
         and src['adapter']==BRIDGE and src['dda']!=prev['dda'] and src['reference']==prev['reference'],'source diff')
    for name in read(q/'build.json')['beforeAdapter']:
        h,=[v for k,v in src['tree'].items() if k.endswith('/'+name+'.cs')]
        need(h==pin(q/'source'/(name+'.cs')) or
             h==sha((q/'source'/(name+'.cs')).read_bytes().rstrip()+b'\n') or
             (name!='ChoiceBridge' and h==read(q/'build.json')['beforeAdapter'][name]),name)
    scenario=release(p)[0]['scenario']
    selected,=[j for j in read(p/'jobs.json') if j['seed']==27255]
    need(dict(selected,episode='x',lifeRule=RULE)==dict(scenario,episode='x',build=src['dda']),'stage template')
    (p/'jobs.json').unlink()
    (g/'jobs.json').unlink()
    e=read(p/'engine.json')
    del e['jobs.json']
    oldeng=read(p/'history/engine.json')
    changed={k for k in set(e)|set(oldeng) if e.get(k)!=oldeng.get(k)}
    print('changed',sorted(changed),flush=True)
    need(changed<={DDAFILE,'Probe','Probe.dll'} and e[DDAFILE]==src['dda'],'engine drift')
    return stage,changes,e

def trust(p,test):
    plan,r=release(p,test)
    values=dict(Plan=key(plan),Permit=key(r),Model=MODEL,State=STATE,Original=OLD,Baseline=WEIGHTS)
    body=''.join(f'    internal const string {k}="{v}";\n' for k,v in values.items())
    for k,l in [('Jobs',r['jobDigests']),('Deployed',[key(deployed(plan,j,read(p/'source.json')['dda'])) for j in plan['jobs']])]:
        body+='    internal static readonly string[] '+k+'={'+','.join(map(json.dumps,l))+'};\n'
    return 'static class Trust121 {\n'+body+'}\n'

def compile_all(t,p,stage,e):
    a,q=t/A,t/B
    g=t/'tree'
    inc=t/'bcl'
    inc.mkdir()
    s=p/'source'
    (s/'Entry.cs').write_text(entry(a))
    (s/'Flow.cs').write_text(fixture(q))
    (s/'NativeTrust.cs').write_text(trust(p,False))
    (s/'FlowTrust.cs').write_text(trust(p,True))
    for k in ('host115.c','observe115.c','monitor115.py'):copy(a/'source'/k,s/k)
    for k in ('probe108/host.c','probe111/watch.py'):copy(a/k,s/Path(k).name)
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    common=[s/(v+'.cs') for v in ('Policy','PairPort','Binding','Residual','Life')]
    def compile_cs(target,extra,libs):
        subprocess.run([stage.b.old.DOTNET,stage.b.old.CSC,'-nologo','-noconfig','-nostdlib+','-optimize+',
            '-langversion:latest','-deterministic+','-nullable:annotations','-target:exe','-out:'+str(target),
            *['-r:'+str(k) for k in refs],*libs,*common,*extra],cwd=t,check=True,timeout=60)
    compile_cs(g/'Probe.dll',[s/'Entry.cs',s/'NativeTrust.cs'],['-r:'+str(g/(n+'.dll')) for n in
           ('DedicatedServer','BarotraumaCore','Farseer.NetStandard','XNATypes','Lidgren.NetStandard')])
    fake=[q/'source'/(k+'.cs') for k in (*read(q/'build.json')['beforeAdapter'],'BareHunterPatrol','BarePatrolRoute','WorldTypes')]
    compile_cs(inc/'Flow.dll',[s/'Flow.cs',s/'FlowTrust.cs',*fake],['-resource:'+str(s/'route-v6.json')+',DDA.HunterPatrolWeights'])
    (inc/'host.c').write_text((s/'host.c').read_text().replace('./Probe','./Flow'))
    copy(s/'host115.c',inc/'host115.c')
    (t/'bin').mkdir()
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
    write(inc/'Flow.deps.json',dict(runtimeTarget=deps['runtimeTarget'],compilationOptions={},
        targets={target:{k:core,'Flow/1.0.0':dict(runtime={'Flow.dll':{}})}},
        libraries={k:deps['libraries'][k],'Flow/1.0.0':deps['libraries']['Probe/1.0.0']}))
    copy(g/'Probe.runtimeconfig.json',inc/'Flow.runtimeconfig.json')
    e.update({'Probe':pin(g/'Probe'),'Probe.dll':pin(g/'Probe.dll')})
    need(e['Probe']==read(a/'engine.json')['Probe'],'host')
    stage.put(p/'engine.json',e)
    return {f.name:pin(f) for f in fake}

def safety(p,a):
    s=p/'source'
    v=(a/'source/verify115.py').read_text()
    w=(a/'probe111/audit111.py').read_text()
    r=(a/'probe114/reader114.py').read_text()
    text='from review121 import tail,rows,need,read\nimport re\n'
    text+=w[w.index('def watch('):w.index('def verify(')]
    text+=v[v.index('def attest('):v.index('def failed(')].replace('audit111.watch(w,exe)','watch(w,exe)')
    text+=r[r.index('def qualification('):r.index('def prepare(')]
    copy(a/'reference.json',p/'history/reference.json')
    orig=(a/'pinned/research/guard-learning/duties/harness/n8_intake.py').read_text()
    judge='from contract import key,need as check\n'+orig[orig.index('SOURCE='):orig.index('def load(')]
    judge+=orig[orig.index('def bound('):orig.index('def reject(')]
    (s/'judge107.py').write_text(judge.rstrip()+'\n')
    (s/'verify115.py').write_text(text.rstrip()+'\n')

def derive(p):
    # Extend only the receiver's fixture-specific assumptions. Do not transform the input tapes.
    src=p/'source'
    s=(src/'reader.py').read_text()
    s=s[:s.index('def read_arm(')]
    s=between(s,"    need(legal==[h for h in (19,", "    expected=dict(game=", "    need(legal==domain(origin),'ordered topology')\n")
    s=once(s,'    n=scores.index(max(scores))','    n=scores.index(max(scores)) if scores else -1')
    s=s.replace('legal[n]', '(legal[n] if n>=0 else 0)')
    s=once(s,'    target=legal[idx]', '    target=legal[idx] if idx>=0 else 0')
    s=between(s,"    need(raw[0]['channel']", "    need([x['channel']", """    need(raw[0]['channel']=='starts' and raw[0]['data']['episode']==game and raw[0]['data']['ids']==IDS[:2],'start')
    dead={'h'+str(x['key']['slot']):x['key']['tick'] for x in proof['deaths']}
""")
    s=once(s,"(seat!='h0' or t<7)", "(seat not in dead or t<=dead[seat])")
    s=once(s,"        if k=='enter':","""        if k=='switches':
            need(d['episode']==game and d['frame']==t and active[seat]['seq']==d['seq'],'switch')
        elif k=='enter':""")
    s=once(s,"            line(pos+1,'execution')","            line(pos+1,'execution' if pending['legal'] else 'return')")
    s=once(s,"                 d['target']==last[seat]['actual'],'returned target')",
        "                 (d['target'] is None and not pending or seat in last and (d['target'] or 0)==last[seat]['actual']),'returned target')")
    s=once(s,"need('execution' in pending and pending['seat']==seat","need(('execution' in pending)==bool(pending['legal']) and pending['seat']==seat")
    s=once(s,"    need([(x['tick'],x['data']) for x in events if x['kind']=='returned']==returns and",
           "    if j['scope']==SCOPE:need([(x['tick'],x['data']) for x in events if x['kind']=='returned']==returns and")
    s=once(s,"        e=x['execution']","        if not x['legal']:\n            x['valid']=False\n            continue\n        e=x['execution']")
    s=once(s,"bool(x['execution']['callbacks']) for x in records","bool(x['execution']['callbacks']) for x in records if x['legal']")
    s=once(s,"x['execution']['received'] is not None for x in records","x['execution']['received'] is not None for x in records if x['legal']")
    (src/'journal.py').write_text(s.rstrip()+'\n')

def main(t):
    p=t/'evidence'
    p.mkdir()
    first(t,p)
    stage,diff,e=assemble(t,p)
    fake=compile_all(t,p,stage,e)
    safety(p,t/A)
    derive(p)
    write(p/'build.json',dict(commit='7c2c7a72500aa271b53fefcb8597f2bd42a13b31',changes=diff,engine=pin(p/'engine.json'),
        dda=e[DDAFILE],entry=e['Probe.dll'],host=e['Probe'],source=hashes(p/'source'),bcl=hashes(t/'bcl'),bin=hashes(t/'bin'),
        fakeOnly=fake,production=['Entry','NativeTrust','Binding','PairPort','Life','Policy','Residual'],defines=[]))
    print('compiled',e['Probe.dll'],e[DDAFILE])

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__,'-I -B')
    main(root(sys.argv[1]))
