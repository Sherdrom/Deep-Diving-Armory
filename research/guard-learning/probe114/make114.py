"""Offline integration build. No game entrypoint is invoked here."""
import re, os, shutil, sys, subprocess
from pathlib import Path
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
OLD=HERE.parent/'probe112'
sys.path[:0]=[str(OLD),str(HERE.parent/'probe113')]
import assemble as a
import adapter
from assemble import base,sha,read,put,need,hashes,MODEL,STATE,once

KEY='p114-27255-01'
RULE='n8-single-life/1'
D='probe112-partial-20261214-TXxn0ivh'
F='policy113-synthetic-20261214-gGK2vhJt'
ARCHIVES={D:'22d047149230b7bd51adfa70c5926ac4bf926c6badfa4ba0208a0695b8487c31',
          F:'68e77d503030be935cdd0db277eb09a7e07c2e031c7446426436ba26565ff34c',**base.PACKS}
FILES='make114.py Flow.cs reader114.py preflight114.py run114.py CONTRACT.md'.split()

def root(path):
    t=Path(path)
    need(t==t.resolve() and t.parent==Path('/private/tmp') and re.fullmatch(r'dda-p114\.[A-Za-z0-9]{8}',t.name)
         and t.stat().st_uid==os.getuid() and not t.stat().st_mode&0o077,'private scratch')
    return t

def pinned(t):
    for k,h in ARCHIVES.items():need(sha(base.ARCH/(k+'.zip'))==h,k)
    for name,folders in ((D,{'probe112':a.FILES,'probe111':a.REUSE}),
                         (F,{'probe113':['adapter.py','Life.cs','Native.cs.in','life.py'],
                             'policy113':['admission.py','whole.py']})):
        with ZipFile(base.ARCH/(name+'.zip')) as z:
            for folder,files in folders.items():
                for k in files:
                    rel=('source' if folder=='probe112' else folder)+'/'+k
                    need((HERE.parent/folder/k).read_bytes()==(t/name/rel).read_bytes()==z.read(name+'/'+rel),rel)
            for k in (['entry.cs'] if name==D else ['life/Entry.cs','life/ChoiceBridge.cs','life/bridge113.json','scope.json']):
                need((t/name/k).read_bytes()==z.read(name+'/'+k),k)

def source(t):
    s=adapter.generate(t/D/'entry.cs')
    need(s==(t/F/'life/Entry.cs').read_text() and a.entry()==(t/D/'entry.cs').read_text(),'entry')
    # One eligibility observation at setup and on each subsequent world step.
    s=once(s,'static string LifeEligibility(bool declared) {','''static string Qualify(bool declared,bool sandbox,int clients,bool manager,string bots,bool member) {
        bool ok=Life.Allowed(declared,sandbox,clients,manager,bots=="Normal",member);
        string mode=ok ? (manager?"outside-crew":"no-manager") : null;
        Emit("eligibility",new {declared,sandbox,clients,manager,bots,member,mode});
        return mode;
    }
    static string LifeEligibility(bool declared) {''')
    s=once(s,'''bool ok=Life.Allowed(declared,GameMain.GameSession.GameMode.Preset==GameModePreset.Sandbox,
            Rules.ConnectedClients.Count,manager,Rules.ServerSettings.BotSpawnMode.ToString()=="Normal",eligible);
        return ok ? (manager?"outside-crew":"no-manager") : null;''',
           '''return Qualify(declared,GameMain.GameSession.GameMode.Preset==GameModePreset.Sandbox,
            Rules.ConnectedClients.Count,manager,Rules.ServerSettings.BotSpawnMode.ToString(),eligible);''')
    s=once(s,'Need(LifeEligibility(true)==confirmedMode &&','Need((tick==0 || LifeEligibility(true)==confirmedMode) &&')
    return once(s,'"probe112".ToIdentifier()', '"probe114".ToIdentifier()')

def fixture_source(src):
    f=a.no_engine(src)
    body=f[f.index('    static void Play('):f.index('    static int worlds,')]
    return once(f,body,src[src.index('    static string Qualify('):src.index('    static string LifeEligibility(')]
                +(HERE/'Flow.cs').read_text())

def compile_cs(t,fixture):
    g=t/'tree'
    p=t/'evidence'
    if fixture:
        refs=Path('/usr/local/share/dotnet/packs/Microsoft.NETCore.App.Ref/11.0.1/ref/net11.0')
        output=t/'bin/Flow.dll'
    else:
        refs=Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0'
        output=g/'Probe.dll'
    libs=sorted(refs.glob('*.dll'))
    if not fixture:libs.extend(g/(n+'.dll') for n in
        ['DedicatedServer','BarotraumaCore','Farseer.NetStandard','XNATypes','Lidgren.NetStandard'])
    inputs=['probe109/Policy.cs','policy110/Residual.cs','probe111/Session.cs','probe113/Life.cs',
            'Fixture.cs' if fixture else 'entry.cs']
    subprocess.run([base.b.old.DOTNET,base.b.old.CSC,'-nologo','-noconfig','-nostdlib+','-optimize+',
        '-deterministic+','-langversion:latest','-target:exe','-out:'+str(output),
        *['-r:'+str(f) for f in libs],*[p/k for k in inputs]],cwd=t,check=True)
    return sha(output)

def prepare(t):
    pinned(t)
    (t/'bin').mkdir()
    original=base.prev.bridge
    try:
        base.prev.bridge=lambda folder,s:adapter.bridge(original(folder,s))
        base.prev.prepare(t)
    finally:base.prev.bridge=original
    p=t/'evidence'
    base.dependencies(p)
    (p/'prefix.json').unlink()
    shutil.copyfile(p/'original.json',p/'probe109/policy.json')
    ref=read(p/'reference.json')[0]
    put(p/'reference.json',[dict(job=ref['job'],initial=ref['initial'])])
    job,=[j for j in read(p/'jobs.json') if j['seed']==27255]
    put(p/'jobs.json',[dict(job,episode=KEY,lifeRule=RULE)])
    for folder,names in [('probe111',a.REUSE),('probe112',a.FILES),('probe113',['Life.cs','life.py','adapter.py']),
                         ('policy113',['admission.py','whole.py'])]:
        (p/folder).mkdir()
        for k in names:shutil.copyfile(HERE.parent/folder/k,p/folder/k)
    # Only the old unmodified monitor's six portable process-boundary tests, no prior games.
    shutil.copytree(t/D/'small',p/'small')
    bridge=read(t/F/'life/bridge113.json')
    ai=t/'compile/source'/base.b.AI
    src=read(p/'source.json')
    need(sha(ai/'ChoiceBridge.cs')==src['adapter']==bridge['generated']==sha(t/F/'life/ChoiceBridge.cs')
         and sha(ai/'HunterPatrol.cs')==bridge['hunter'] and job['build']==src['dda']!=read(p/'prior.json')['originalDda'],'full DDA')
    shutil.copyfile(ai/'ChoiceBridge.cs',p/'ChoiceBridge.cs')
    put(p/'source.json',dict(src,archives=ARCHIVES,baseCommit='f2bc8a1a998b90941a5e358ab12324ec15fbefe0',
        bridge=bridge,referenceLife=read(t/F/'scope.json')['reference'],monitorEvidence='112/small'))
    for args in [['-arch','x86_64','-I',base.prev.OLD,a.OLD/'guard.c','-o',t/'tree/Probe'],
                 ['-dynamiclib',a.OLD/'observe.c','-o',t/'bin/observe.dylib']]:
        subprocess.run(['clang','-O2',*args],check=True,cwd=t)

def compile_all(t):
    p=t/'evidence'
    need(not (p/'freeze.json').exists(),'sealed')
    src=source(t)
    (p/'entry.cs').write_text(src)
    (p/'Fixture.cs').write_text(fixture_source(src))
    engine=read(p/'engine.json')
    engine['Probe']=sha(t/'tree/Probe')
    engine['Probe.dll']=compile_cs(t,False)
    put(p/'engine.json',engine)
    print('entry',engine['Probe.dll'],'flow',compile_cs(t,True))
    put(t/'bin/Flow.runtimeconfig.json',dict(runtimeOptions=dict(tfm='net11.0',
        framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))))

if __name__=='__main__':
    t=root(sys.argv[1])
    if sys.argv[2:] == ['prepare']:prepare(t)
    elif sys.argv[2:]==['compile']:compile_all(t)
    else:raise ValueError('build phase')
