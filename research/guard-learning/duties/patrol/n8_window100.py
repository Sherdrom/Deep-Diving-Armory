"""R100 only. Materialise a new, source-pinned N8 server controller after the no-game gate."""
from pathlib import Path
import os, shutil, sys
from patrol.n8_channels import ROOT, OUT, WORK, GAME, HCONFIG, need, sha, save, read, inventory, prior
from tests.check_n8_channels import verify

SEAL='a231395c8dc644894be10992b3b95b1221e1fd1c6c9714cc0e7d730a023269f0'
LIVE=ROOT/'live'
PACK=WORK/'pack'
MODULES={'runtime100':'patrol/n8_window.py','live100':'patrol/n8_live96.py',
         'monitor100':'patrol/n8_supervise.py','review100':'harness/n8_recheck.py','test100':'tests/test_n8_window.py'}

def gate():
    need(__debug__ and sha(OUT/'design.json')==SEAL and verify(OUT)['passed'],'gate')
    r=read(OUT/'pre-release.json')
    need(all(r.values()) and all(r['ports'].values()) and all(r['absent'].values())
         and prior.baseline()==read(OUT/'origin.json') and WORK.resolve()==WORK,'scope')

def build():
    gate()
    need(inventory(GAME)==read(OUT/'plan.json')['tree'] and not any((ROOT/'blank').iterdir()),'prior probe')
    parked=ROOT/'probe-done'
    parked.mkdir()
    for name in ('game','home','tmp','capture'):
        (WORK/name).rename(parked/name)
    tmp=WORK/'compile'
    tmp.mkdir()
    out=PACK/'build'
    out.mkdir(parents=True)
    prior.put(out/'stage.json',prior.build.stage(tmp))
    need(sha(out/'stage.json')==sha(prior.PREV/'stage.json'),'source')
    prior.build.compile_copy(tmp,out)
    print('Fresh build',prior.build.verify_build(out))


def replaceblock(text,start,end,new):
    need(text.count(start)==1,'template '+start)
    a=text.index(start)
    return text[:a]+new+'\n\n'+text[text.index(end,a):]

def modules():
    # Reuse only local, digest-pinned source. Never execute an old bundle or launcher.
    pins={line.split()[1]:line.split()[0] for line in (ROOT/'source/96/sealed.sha256').read_text().splitlines()}
    files={}
    for mod,path in MODULES.items():
        need(sha(Path(path))==pins[path],'template changed')
        src=Path(path).read_text().replace('n96-','n100-').replace('R96','R100')
        for m,filename in MODULES.items():
            src=src.replace(filename[:-3].replace('/','.'),m)
        files[mod]=src
    s=files['runtime100'].replace('/private/tmp/dda-n96.p3T9Rvzg',str(WORK)).replace('PORT=39864','PORT=39904')
    s=s.replace("ROOT.suffix[1:]","ROOT.parent.suffix[1:]").replace('N8-native-window/96','N8-native-window/100')
    s=replaceblock(s,'GATE=Path(','PROFILE=ROOT','')
    s=replaceblock(s,'def template():','def jobs():','''def template():
    gate=ROOT.parent/'pack'
    cfg=load(gate/'plan.json')
    check(environment()==cfg['env'] and sha(Path(SDK)/'dotnet')==cfg['host'],'gate environment')
    pins=load(gate/'source.json')['runtime']
    check(all(sha(BASE/f)==h for f,h in pins.items()),'real source')
    put(PACK/'source.json',dict(pins={f:h for f,h in pins.items() if '/Source/' not in f and f!='config_player.xml'},
        evidence={f:sha(gate/f) for f in ['design.json','decision.json','observations.json','pre-release.json',
          'plan.json','server.sb','host.runtimeconfig.json','source.json','origin.json']}))
    return (gate/'server.sb').read_text()''')
    files['runtime100']=s.replace('    PROFILE.write_text(policy)',"""    shutil.copyfile(ROOT.parent/'pack/host.runtimeconfig.json',HOSTDLL.with_suffix('.runtimeconfig.json'))
    PROFILE.write_text(policy)""")
    s=files['live100'].replace("version='96'","version='100'").replace(' and owned()=={self.pid}:',' and owned()==servers()=={self.pid}:')
    s=replaceblock(s,'def free():','def private_settings():','''def free():
    for kind in ('UDP:39904','UDP:39905','TCP:39906','UDP:39907'):
        r=subprocess.run(['/usr/sbin/lsof','-nP','-i'+kind,'-Fpn'],capture_output=True,timeout=5)
        check(r.returncode in (0,1) and not r.stderr and bool(r.stdout)==(r.returncode==0),'port visibility')
        if r.stdout:return False
    return True''')
    # On first authenticated health, bind both listeners to the actual owned executable.
    files['live100']=s.replace("        put(PACK/'lobby.json'", """        ports={}
        for channel,endpoint in [('UDP:39904','*:39904'),('TCP:39906','127.0.0.1:39906')]:
            q=['/usr/sbin/lsof','-nP','-i'+channel]
            if channel.startswith('TCP'):q+=['-sTCP:LISTEN']
            lines=subprocess.check_output(q+['-Fpn'],timeout=5).decode().splitlines()
            check(lines==['p'+str(self.pid),'n'+endpoint],'listener identity')
            ports[channel]=lines
        put(PACK/'listeners.json',ports)
        put(PACK/'lobby.json'""")
    files['review100']=files['review100'].replace("['round']=96","['round']=100").replace(
        'excluded=1856','excluded=1984').replace("v['counts']['valid']", "v['counts'].get('valid',0)").replace(
        'if accepted else 0','if results and clean and clients else None').replace('any_usable=usable>0',
        'any_usable=None if usable is None else usable>0')
    s=files['monitor100'].replace('from patrol.n8_limits96 import NETWORK','from tests.check_n8_channels import verify')
    s=replaceblock(s,'CODE=[','def inputs():',"CODE="+repr([m+'.py' for m in MODULES])+"\nLIVE=ROOT.parent/'live'")
    s=s.replace("files=[EXE,HOSTDLL,", "files=[EXE,HOSTDLL.with_suffix('.runtimeconfig.json'),HOSTDLL,")
    s=replaceblock(s,'    profile=PROFILE.read_text()', '    check(all(d.resolve()==d', '''    p=ROOT.parent/'pack'
    gate=load(p/'plan.json')
    check(verify(p)['passed'] and all(sha(p/f)==h for f,h in load(PACK/'source.json')['evidence'].items()),'gate')
    check(sha(PROFILE)==sha(p/'server.sb') and environment()==gate['env'] and
          sha(Path(SDK)/'dotnet')==gate['host'] and load(PACK/'origin.json')==load(p/'origin.json'),'same context')
    check([dict(key=j['episode'],seed=j['seed'],geometry=j['geometry'],mode=j['mode'],tier=j['tier'])
           for j in load(PACK/'plan.json')['jobs']]==gate['episodes'],'same jobs')
    for f,h in gate['tree'].items():
        if f in ('Peer.dll','dotnet') or f.endswith('/Parent.dll'):continue
        real={'Peer.runtimeconfig.json':'DedicatedServer.runtimeconfig.json',
              'host/fxr/8.0.0/libhostfxr.dylib':'libhostfxr.dylib'}.get(f,f)
        check(sha(GAME/real)==h,'same runtime '+real)
    check(all(sha(WD/f)==sha(LIVE/f) for f in CODE),'controller')''')
    s=s.replace('    isolate_driver(ROOT)','    isolate_driver(ROOT)\n    for f in CODE: shutil.copyfile(LIVE/f,WD/f)')
    s=replaceblock(s,'    with dep.ZipFile(dep.R94)','    check(all(sha(Path(n))==h for n,h in readers.items())',
        "    readers=load(ROOT.parent/'source/96/readers.json')")
    s=s.replace('shutil.copyfile(rel,dest)','shutil.copyfile(LIVE/rel,dest)').replace('sha(Path(n))==sha(PACK/n)','sha(LIVE/n)==sha(PACK/n)')
    files['monitor100']=s
    return {name+'.py':src for name,src in files.items()}

def main():
    os.umask(0o077)
    gate()
    mode=sys.argv[1:]
    files=modules()
    if mode==['stage']:
        LIVE.mkdir()
        for name,text in files.items():
            compile(text,name,'exec')
            (LIVE/name).write_text(text)
    need({f.name:f.read_text() for f in LIVE.iterdir()}==files,'driver source')
    os.environ['PYTHONPATH']=os.pathsep.join([str(LIVE),str(Path.cwd())])
    sys.path.insert(0,str(LIVE))
    if mode==['stage']:
        import runtime100
        runtime100.stage()
    elif mode==['seal']:
        import monitor100
        monitor100.seal()
    elif len(mode)==2 and mode[0]=='run':
        import monitor100
        monitor100.supervise(mode[1])
    else: raise ValueError('stage, seal, or run with one seal')

if __name__=='__main__': main()
