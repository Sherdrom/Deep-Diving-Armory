"""Offline compiles. Never execute the engine-linked library."""
from pathlib import Path
import sys,os,subprocess,json,hashlib
from adapter import generate,bridge,ROOT
dotnet='/usr/local/share/dotnet/dotnet'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def compile_args(refs,mode,output,src):
    return [dotnet,'/usr/local/share/dotnet/sdk/11.0.101/Roslyn/bincore/csc.dll','-nologo','-noconfig',
        '-nostdlib+','-optimize+','-deterministic+','-langversion:latest','-target:'+mode,'-out:'+str(output),
        *['-r:'+str(f) for f in refs],*src]
def env(t):
    return dict(PATH='/usr/bin:/bin',HOME=str(t),TMPDIR=str(t),DOTNET_EnableDiagnostics='0',DOTNET_CLI_TELEMETRY_OPTOUT='1')
def build(t,p):
    t.mkdir()
    (t/'Entry.cs').write_text(generate(p/'entry.cs'))
    game=ROOT.parents[4]
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    libs=[game/(name+'.dll') for name in ('DedicatedServer','BarotraumaCore','Farseer.NetStandard','XNATypes','Lidgren.NetStandard')]
    wanted=json.loads((p/'engine.json').read_bytes())
    assert all(sha(f)==wanted[f.name] for f in libs)
    src=[p/'probe109/Policy.cs',p/'policy110/Residual.cs',p/'probe111/Session.cs',t/'Entry.cs',ROOT/'Life.cs']
    subprocess.run(compile_args(refs+libs,'library',t/'Private.dll',src),check=True,cwd=t,env=env(t))
    return dict(entry=sha(t/'Entry.cs'),library=sha(t/'Private.dll'),refs={f.name:sha(f) for f in libs})
if __name__=='__main__':
    t=Path(sys.argv[1])
    out=build(t,Path(sys.argv[2]))
    (t/'build.json').write_text(json.dumps(out,sort_keys=True)+'\n')
    print(out)
