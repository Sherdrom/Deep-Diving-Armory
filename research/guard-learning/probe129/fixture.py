"""BCL-only: full route, reservation, end-of-life, endpoint, and acceptance. No game or host."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import resume
from bridge import base, draft, encode, get, key, need, raw, save, sha, source


def compile_fixture(p,bin_dir,inherited):
    s=p/'source'
    dotnet=Path(shutil.which('dotnet')).resolve()
    sdk=sorted(dotnet.parent.glob('sdk/11.*/Roslyn/bincore/csc.dll'))[-1]
    libs=sorted(dotnet.parent.glob('packs/Microsoft.NETCore.App.Ref/11.*/ref/net11.0/*.dll'))
    need(libs,'offline reference assemblies')
    # Skip only the sandbox probe and stagger sleep in this BCL harness. No claim of OS isolation.
    text=(s/'Flow.cs').read_text()
    start=text.index('        string other=')
    end=text.index('        int requests=',start)
    text=text[:start]+'''        Emit("boot",new {harnessOnly=true,entry=Hash(File.ReadAllBytes(Assembly.GetExecutingAssembly().Location)),fixture=true});
'''+text[end:]
    text=resume.one(text,'System.Threading.Thread.Sleep(6800);','')
    harness=bin_dir/'Harness.cs'
    harness.write_text(text)
    paths=[s/k for k in ['Resident.cs','Life.cs','Binding.cs','WorldTypes.cs','ChoiceBridge.cs','FlowTrust.cs',*inherited]]
    exe=bin_dir/'Harness.dll'
    subprocess.run([dotnet,sdk,'-nologo','-noconfig','-nostdlib+','-optimize+','-deterministic+',
        '-nullable:annotations','-target:exe','-out:'+str(exe),'-langversion:latest',
        *['-r:'+str(k) for k in libs],'-resource:'+str(s/'route-v6.json')+',DDA.HunterPatrolWeights',
        harness,*paths],cwd=bin_dir,check=True,timeout=40)
    save(bin_dir/'Harness.runtimeconfig.json',
         dict(runtimeOptions=dict(tfm='net11.0',framework=dict(name='Microsoft.NETCore.App',version='11.0.0'))))
    return exe,sha(harness.read_bytes())


def run_slot(p,i,exe,z,o,spec,unit,export):
    f=p/'dry'
    d=f/spec.KEYS[i]
    d.mkdir()
    save(d/'spent.json',spec.individual(z,i))
    w=exe.parent/spec.KEYS[i]
    w.mkdir()
    for name,path in spec.assets(p,True).items():
        shutil.copyfile(path,w/name)
    for keyname in ('plan.json','permit.json'):
        shutil.copyfile(f/keyname,w/keyname)
    save(w/'jobs.json',[get(f/'jobs.json')[i]])
    game=o['jobs'][i]['episode']
    nonce=key([game,key(z)])
    env=dict(HOME=str(w),TMPDIR=str(w),DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_EnableDiagnostics='0',
             GAME=game,N8_RESEARCH_OUTPUT=str(d),CHALLENGE=nonce)
    gate=w/'gate0.ready'
    deadline=time.monotonic()+20
    child=subprocess.Popen([shutil.which('dotnet'),exe],cwd=w,env=env,stdin=subprocess.DEVNULL)
    try:
        while not gate.exists():
            need(child.poll() is None and time.monotonic()<deadline,'fixture before gate')
            time.sleep(.01)
        watch=dict(pid=child.pid,nonce=nonce)
        def read(complete):
            result,_=unit.tapes(p,d,True,watch,z['slots'][i],1,complete)
            record,offer=result[0]
            need(offer==raw(gate.read_bytes()), 'gate offer')
            return record
        before=read(False)
        (w/'reply').write_text(sha(gate.read_bytes()))
        (w/'reply').rename(w/'gate0.ack')
        need(child.wait(timeout=10)==0,'BCL exit')
        save(d/'finish.json',dict(harnessOnly=True,pid=child.pid,exit=child.returncode))
        record=read(True)
        need(encode(record)==encode(before),'readback')
        unit.tail(d,game,child.pid,True)
        save(d/'round1.json',record)
        doc=export.episode(d,record,True)
        save(d/'episode.json',doc)
        u=dict(ordinal=i,pid=child.pid,record=key(doc),draws=doc['count'],status='FIXTURE',authorized=False,
               gate=sha(gate.read_bytes()),checked=key(record),updates=0)
        save(d/'receipt.json',u)
        ac=dict(end=time.monotonic(),receipt=key(u))
        save(d/'accepted.json',ac)
        return dict(u,receipt=key(u))
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)


def run(store,tmp,path,pin):
    rev=get(path)
    need(rev['request']['scope']=='fixture','no native mode')
    o=resume.stage(tmp,store,rev,pin,True)
    p=tmp/'evidence'
    f=p/'dry'
    sys.path.insert(0,str(p/'source'))
    import spec128 as spec
    import unit124 as unit
    import export
    need(spec.check(p,True)[0]==o,'real reader binding')
    b=tmp/'bcl'
    b.mkdir()
    files,tree=base(store)
    inherited=raw(files['build.json'])['inherited']
    exe,harness=compile_fixture(p,b,inherited)
    z=dict(plan=key(o),permit=rev['permit'],deployment=sha((f/'jobs.json').read_bytes()),
           fixture=True,harness=harness,review=pin,
           slots=[dict(ordinal=i,entry=sha(exe.read_bytes()),exe='BCL-only') for i in range(2)])
    save(f/'freeze.json',z)
    resume.reserve(tmp,o)
    save(f/'spent.json',spec.consumption(z))
    units=[run_slot(p,i,exe,z,o,spec,unit,export) for i in range(2)]
    retired=export.retirement(p,True)
    r=dict(schema='pair-harness/1',status='FIXTURE',accepted=2,training=False,trainingEligible=False,
           technicalPass=False,authorized=False,updates=0,retirement=retired,draws=len(retired['used']),
           units=units,freeze=key(z),plan=key(o),permit=z['permit'])
    save(f/'receipt.json',r)
    bindings=export.bind(p,True,r)
    save(f/'bindings.json',bindings)
    save(f/'signed.json',dict(end=time.monotonic(),bindings=key(bindings),hash=key(r),claim=key(spec.consumption(z))))
    print(o['batch'],o['step'],retired['start'],retired['next'],[u['pid'] for u in units])


if __name__=='__main__':
    root,tmp,path,pin=sys.argv[1:]
    run(Path(root),resume.work(tmp),Path(path),pin)
