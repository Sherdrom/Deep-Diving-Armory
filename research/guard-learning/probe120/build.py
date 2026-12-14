"""Build only a pure BCL fixture. Use the actual private N8 route and executor sources."""
import ast,os,shutil,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from contract import *
DUTIES=HERE.parent/'duties'
DOT=Path('/usr/local/share/dotnet')

def copy(f,g):
    g.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(f,g)

def history(t,p):
    a,b=t/A,t/V
    for name,h in PACKS.items():
        need(pin(Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'/(name+'.zip'))==h,name)
    for name,h in PINS.items():need(pin(a/(name+'.json'))==h,name)
    need(pin(b/'receipt.json')==UPDATE and pin(a/'state.json')==pin(b/'state-10.json')==STATE and
         pin(a/'policy.json')==pin(b/'model-10.json')==MODEL,'real model')
    for source,name in [(a/'jobs.json','jobs'),(a/'plan.json','spent119'),(b/'receipt.json','update'),(a/'receipt.json','collection'),
                        (b/'state-10.json','state'),(b/'model-10.json','model')]:
        copy(source,p/'history'/(name+'.json'))
    for f in ('policy110/head.py','probe109/policy.json','policy113/admission.py','policy113/whole.py'):
        copy(a/f,p/f)
    # Only rename the proposal channel, keeping single-life identity, raw and first-stop checks.
    s=(a/'probe113/life.py').read_text()
    s=s[:s.index('def settle(')]
    (p/'source/life.py').write_text(s.replace('neural','proposal').rstrip()+'\n')
    write(p/'historical.json',dict(archives=PACKS,collection=PINS,update=UPDATE,model=MODEL,state=STATE,
        velocity=key(read(b/'state-10.json')['velocity']),updates=0,priorSuffixImported=False))
    return a

def source(a,p):
    sys.path.insert(0,str(DUTIES))
    from patrol.runtime_source import common
    from patrol.route_capture import once,NATIVE as ai
    os.chdir(DUTIES)
    src=common()
    # Recover the exact legal override used by R119 without importing any launcher.
    tree=ast.parse((HERE.parent/'probe109/prepare.py').read_text())
    patch,=[x for x in ast.walk(tree) if isinstance(x,ast.Call) and isinstance(x.func,ast.Name)
           and x.func.id=='once' and isinstance(x.args[1],ast.Constant) and 'Observation changed native' in x.args[1].value]
    src['HunterPatrol']=once(src['HunterPatrol'],*map(ast.literal_eval,patch.args[1:]))
    tree=read(a/'source.json')['tree']
    src['ChoiceBridge']=(a/'ChoiceBridge.cs').read_text()
    originals={}
    for name,text in src.items():
        expected,=[v for k,v in tree.items() if k.endswith('/'+name+'.cs')]
        need(sha(text.encode())==expected,name)
        originals[name]=expected
    need(originals['HunterPatrol']==DDA and pin(DUTIES/'route-v6.json')==WEIGHTS,'route baseline')
    # The same Rank calls the synchronous port in both modes. In N the returned index
    # is audit-only. The original PatrolChoice.Pick object passes through unchanged.
    src['ChoiceBridge']=once(src['ChoiceBridge'],
        '        pick=pick with { Actual=index==-1?0:legal[index], Status="external" };',
        '''        if (AppDomain.CurrentDomain.GetData("eval120.learned") is not bool learned)
            throw new InvalidOperationException("unbound arm");
        if (learned) pick=pick with { Actual=index==-1?0:legal[index], Status="external" };
        else if (pick.Actual!=original || original!=(index==-1?0:legal[index]))
            throw new InvalidOperationException("N observer changed route");''')
    # The bare control uses untouched DDA logic, with renamed classes to coexist in the same binary.
    for name in ('HunterPatrol','PatrolRoute'):
        text=(ai/(name+'.cs')).read_text()
        if name=='HunterPatrol':
            text=once(text,'internal enum PatrolStyle { Original, Coordinated, Survey, Learned }','')
            text=text.replace('HunterPatrol','BareHunterPatrol').replace('DDA.BareHunterPatrolWeights','DDA.HunterPatrolWeights')
        src['Bare'+name]=text.replace('PatrolRoute','BarePatrolRoute')
    stub=(DUTIES/'training/LinkProbe.cs.in').read_text().split('// Same additive taps')[0]
    src['WorldTypes']=once(stub,'public bool IsDead => false;','public bool IsDead { get; set; }')
    src['Policy']=(a/'probe109/Policy.cs').read_text()
    src['Life']=(a/'probe113/Life.cs').read_text()
    src['Residual']=once((a/'policy110/Residual.cs').read_text(),
                         'Residual.Draw("sample",counter.Value)','EvalDraw.Unit(counter.Value)')
    for name,s in src.items():(p/'source'/(name+'.cs')).write_text(s.rstrip()+'\n')
    copy(DUTIES/'route-v6.json',p/'source/route-v6.json')
    return originals

def prepare(t,dev):
    p=t/('debug' if dev else 'evidence')
    (p/'source').mkdir(parents=True)
    for name in FILES:
        f=HERE/name
        need(f.read_bytes().rstrip()+b'\n'==f.read_bytes(),'newline '+name)
        copy(f,p/('' if name=='verify.sh' else 'source')/name)
    a=history(t,p)
    src=source(a,p)
    plan=schedule(p,dev)
    write(p/'plan.json',plan)
    allowed=','.join('"'+key(j)+'"' for j in plan['jobs'])
    (p/'source/FixtureTrust.cs').write_text('static class FixtureTrust {\n    internal const string Model="'+MODEL+
        '";\n    internal static readonly string[] Jobs={'+allowed+'};\n}\n')
    out=t/('debug-bin' if dev else 'fixture-bin')
    out.mkdir()
    exe=out/'RouteTest.dll'
    refs=sorted((DOT/'packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0').glob('*.dll'))
    need(len(refs)>100,'framework refs')
    subprocess.run([DOT/'dotnet',DOT/'sdk/11.0.101/Roslyn/bincore/csc.dll','-nologo','-noconfig','-nostdlib+',
        '-langversion:latest','-nullable:annotations','-deterministic+','-optimize+','-target:exe','-out:'+str(exe),
        *['-r:'+str(x) for x in refs],'-resource:'+str(p/'source/route-v6.json')+',DDA.HunterPatrolWeights',
        *sorted((p/'source').glob('*.cs'))],cwd=out,env=environment(out),timeout=60,check=True)
    write(out/'RouteTest.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',
          framework=dict(name='Microsoft.NETCore.App',version='11.0.1'))))
    write(p/'build.json',dict(binary=pin(exe),artifacts=hashes(out),source=hashes(p/'source'),beforeAdapter=src,
        runtime='net11.0 BCL only',base='4c55c07d61b216bd63f0e7c823996d19e5db06db',native=[],engine=False))
    print('built',pin(exe),key(plan))

def environment(w):
    return dict(HOME=str(w),TMPDIR=str(w)+'/',DOTNET_CLI_HOME=str(w),DOTNET_NOLOGO='1',DOTNET_EnableDiagnostics='0',
                DOTNET_CLI_TELEMETRY_OPTOUT='1',N8_RESEARCH_OUTPUT=str(w),PATH='/usr/bin:/bin')

if __name__=='__main__':
    need(sys.flags.isolated and sys.dont_write_bytecode and __debug__ and sys.argv[2] in ('dev','prepare'),'offline')
    prepare(scratch(sys.argv[1]),sys.argv[2]=='dev')
