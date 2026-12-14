"""Prepare offline from the frozen private tree recipes. No launcher here."""
import sys,shutil,subprocess,os,json,hashlib,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from spec124 import *

def once(s,a,b):
    need(s.count(a)==1,'anchor '+a[:80])
    return s.replace(a,b)

def section(s,a,b,repl=''):
    return once(s,s[s.index(a):s.index(b,s.index(a))],repl)

def prior(t):
    a=t/'prior/evidence'
    need(pin(ARCH/ARCHIVE)==HASH and pin(a/'receipt.json')==RECEIPT and pin(a/'native/freeze.json')==FREEZE,'prior')
    need(all(pin(a/k)==v for k,v in read(a/'native/freeze.json')['files'].items()),'prior source')
    plan=plan_for(read(a/'native/plan.json'))
    need(pin(HERE/'permit.json')==PERMIT and list(map(key,plan['jobs']))==read(HERE/'permit.json')['jobDigests'],'permit')
    return a

def stage_private(t):
    a=prior(t)
    GAME=plan_for(read(a/'native/plan.json'))['jobs'][0]['episode']
    sys.path.insert(0,str(HERE.parent/'probe109'))
    import prepare as old
    stage=old.stage
    old.prior()
    def adapter(s):
        old.bridge(t,s)
        return (a/'source/ChoiceBridge.cs').read_text()
    stage.adapter=adapter
    args=stage.b.arguments
    stage.b.arguments=lambda src:[*args(src),f'-p:PathMap={src}=/__DDAProbe109/compile']
    stage.prepare(t)
    g=t/'tree'
    p=t/'evidence'
    info=read(p/'source.json')
    prev=read(a/'source.json')
    need(info['dda']==DDA==prev['dda'] and info['tree']==prev['tree'] and info['adapter']==prev['adapter'],'DDA')
    j,=[x for x in read(p/'jobs.json') if x['seed']==27255]
    need(dict(j,episode=GAME,lifeRule='n8-single-life/1')==dict(read(a/'native/jobs.json')[0],episode=GAME),'template')
    for d in (g,p):(d/'jobs.json').unlink()
    e=read(p/'engine.json')
    del e['jobs.json']
    old=read(a/'engine.json')
    diff=sorted(k for k in set(e)|set(old) if e.get(k)!=old.get(k))
    need(set(diff)<={'Probe','Probe.dll','serversettings.xml'},'private differences '+str(diff))
    stage.put(p/'engine.json',e)
    print('staged',diff)

def managed(t):
    a=prior(t)
    p=t/'evidence'
    s=p/'source'
    s.mkdir(exist_ok=True)
    h=p/'history'
    h.mkdir(exist_ok=True)
    for name in ['receipt120.json','collection.json','jobs.json','reference.json']:
        shutil.copyfile(a/'history'/name,h/name)
    for k,dst in [('engine.json','engine.json'),('native/plan.json','plan122.json'),('receipt.json','receipt122.json'),
                  ('native/freeze.json','freeze122.json')]:shutil.copyfile(a/k,h/dst)
    for k in ['contract.py','route-v6.json','Binding.cs','Life.cs','ChoiceBridge.cs','WorldTypes.cs',
              'host.c','host115.c','observe115.c','watch.py','life.py','journal.py','judge107.py',
              *read(a/'build.json')['inherited']]:
        shutil.copyfile(a/'source'/k,s/k)
    def src(k):return (a/'source'/k).read_text()
    def put(k,v):(s/k).write_text(v.rstrip()+'\n')

    import derive
    for k in ('permit.json','spec124.py','derive.py','build124.py'):shutil.copyfile(HERE/k,s/k)
    derive.managed(src,put)
    derive.reader(src,put)
    derive.supervision(src,put)
    for test,prefix in [(False,'Native'),(True,'Flow')]:
        f=p/('dry' if test else 'native')
        f.mkdir(exist_ok=True)
        plan,r,jobs=release(p,test)
        for name,v in zip(('plan','permit','jobs'),(plan,r,jobs)):(f/(name+'.json')).write_bytes(encode(v))
        check(p,test)
        constants=dict(Plan=key(plan),Permit=key(r),Baseline=WEIGHTS,Jobs=key(jobs))
        text='static class Trust\n{\n'
        for k,v in constants.items():text+='    internal const string '+k+'="'+v+'";\n'
        for name,items in [('Job',plan['jobs']),('Deployed',jobs),('Single',[[x] for x in jobs])]:
            text+='    internal static readonly string[] '+name+'=['+','.join('"'+key(j)+'"' for j in items)+'];\n'
        text+='    internal static readonly string[] Games=['+','.join(json.dumps(x['episode']) for x in jobs)+'];\n'
        put(prefix+'Trust.cs',text+'}\n')
    return a

def compile_all(t):
    a=managed(t)
    sys.path.insert(0,str(HERE.parent/'probe108'))
    import stage
    p=t/'evidence'
    g=t/'tree'
    s=p/'source'
    inc=t/'bcl'
    inc.mkdir(exist_ok=True)
    (t/'bin').mkdir(exist_ok=True)
    e=read(p/'engine.json')
    fake=[s/k for k in read(a/'build.json')['inherited']]+[s/'WorldTypes.cs',s/'ChoiceBridge.cs']
    common=[s/(v+'.cs') for v in ('Resident','Binding','Life')]
    refs=sorted((Path.home()/'.nuget/packages/microsoft.netcore.app.ref/8.0.34/ref/net8.0').glob('*.dll'))
    def compile_cs(target,extra,libs):
        subprocess.run([stage.b.old.DOTNET,stage.b.old.CSC,'-nologo','-noconfig','-nostdlib+','-optimize+',
            '-langversion:latest','-deterministic+','-nullable:annotations','-target:exe','-out:'+str(target),
            *['-r:'+str(k) for k in refs],*libs,*common,*extra],cwd=t,check=True,timeout=60)
    compile_cs(g/'Probe.dll',[s/'Entry.cs',s/'Cleanup.cs',s/'NativeTrust.cs'],['-r:'+str(g/(n+'.dll')) for n in
           ('DedicatedServer','BarotraumaCore','Farseer.NetStandard','XNATypes','Lidgren.NetStandard')])
    compile_cs(inc/'Flow.dll',[s/'Flow.cs',s/'FlowTrust.cs',*fake],['-resource:'+str(s/'route-v6.json')+',DDA.HunterPatrolWeights'])
    (inc/'host.c').write_text((s/'host.c').read_text().replace('./Probe','./Flow'))
    shutil.copyfile(s/'host115.c',inc/'host115.c')
    (t/'bin').mkdir(exist_ok=True)
    for flags in [['-arch','x86_64','-I',s,s/'host115.c','-o',g/'Probe'],
                  ['-arch','x86_64','-I',inc,inc/'host115.c','-o',inc/'Flow'],
                  ['-dynamiclib',s/'observer.c','-o',t/'bin/observe.dylib']]:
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
            shutil.copyfile(g/name,inc/name)
    (inc/'Flow.deps.json').unlink(missing_ok=True)
    write(inc/'Flow.deps.json',dict(runtimeTarget=deps['runtimeTarget'],compilationOptions={},
        targets={target:{k:core,'Flow/1.0.0':dict(runtime={'Flow.dll':{}})}},
        libraries={k:deps['libraries'][k],'Flow/1.0.0':deps['libraries']['Probe/1.0.0']}))
    shutil.copyfile(g/'Probe.runtimeconfig.json',inc/'Flow.runtimeconfig.json')
    e.update({'Probe':pin(g/'Probe'),'Probe.dll':pin(g/'Probe.dll')})
    need(e['Probe']==read(a/'engine.json')['Probe'],'host')
    stage.put(p/'engine.json',e)
    for k in ('host.c','host115.c'):(inc/k).unlink()
    build=dict(bin=hashes(t/'bin'),bcl=hashes(inc),engine=pin(p/'engine.json'),dda=DDA,host=e['Probe'],
               entry=e['Probe.dll'],registered=[f.name for f in common]+['Entry.cs','Cleanup.cs','NativeTrust.cs'],
               inherited=read(a/'build.json')['inherited'],base=read(p/'source.json')['base'])
    (p/'build.json').write_bytes(encode(build))
    print('private entries',build['entry'],build['bcl']['Flow.dll'])



def sources(t):
    p=t/'evidence'
    for k in FILES:
        b=(HERE/k).read_bytes()
        need(b.rstrip()+b'\n'==b,k+' newline')
        if k in ('permit.json','derive.py','spec124.py','build124.py'):
            need(pin(p/'source'/k)==sha(b),'rebuild '+k)
        else:(p/'source'/k).write_bytes(b)
    need(all(pin(a)==v for a,v in [(p/'source'/k,d) for k,d in read(p/'build.json')['inherited'].items()]),'inherited')

if __name__=='__main__':
    import time
    t=root(sys.argv[1])
    m,=sys.argv[2:]
    start=time.monotonic()
    if m=='stage':
        stage_private(t)
        write(t/'evidence/stageCost.json',dict(seconds=time.monotonic()-start))
    elif m=='build':
        compile_all(t)
        (t/'evidence/buildCost.json').write_bytes(encode(dict(seconds=time.monotonic()-start)))
    elif m=='sources':sources(t)
    else:raise ValueError('mode')
