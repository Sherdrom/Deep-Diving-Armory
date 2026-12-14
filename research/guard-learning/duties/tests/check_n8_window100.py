"""Read-only R100 STOP audit. No launcher, game, process or socket imports."""
from pathlib import Path
import sys, json
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from check_n8_channels import verify, guard, F, J, H, PINS, STORE, PORTS

DESIGN='a231395c8dc644894be10992b3b95b1221e1fd1c6c9714cc0e7d730a023269f0'
WINDOW='6ec65b302e5cdbc682b29744e473f9218f2fcf247f1a59114f49e3432c5b3798'

def manifest(root,name):
    pairs=[line.split(maxsplit=1) for line in (root/name).read_text().splitlines()]
    files={f:h for h,f in pairs}
    assert len(files)==len(pairs)
    for f,h in files.items():
        assert (root/f).resolve().is_relative_to(root) and F(root/f)==h
    return set(files)

def inspect_stop(p):
    w=p/'window'
    j=lambda k:J(w/(k+'.json'))
    assert F(p/'design.json')==DESIGN and F(w/'sealed.sha256')==WINDOW
    checks=verify(p)
    assert checks['passed'] and all(checks['checks'].values())
    bound=manifest(w,'sealed.sha256')
    assert j('locked')==dict(seal=WINDOW)
    assert {str(f.relative_to(w)) for f in w.rglob('*') if f.is_file()}==bound|{'sealed.sha256','health.jsonl'}|{
        n+'.json' for n in 'aborted cleanup identity launch locked observed reserved shutdown-verified stdio watch'.split()}
    assert all(F(p/name)==h for name,h in j('source')['evidence'].items())
    schedule=j('plan')
    gate=J(p/'plan.json')
    src=J(p/'source.json')
    assert schedule['version']=='N8-native-window/100' and schedule['work']==gate['root']
    assert schedule['target']=='server' and schedule['ports']==[39904,39905,39906] and schedule['mode']=='N'
    assert schedule['limit']==dict(starts=1,rounds=2,frames=5400,wall=900,cutoff=720,watchdog=780)
    assert [dict(key=t['episode'],geometry=t['geometry'],mode=t['mode'],tier=t['tier'],seed=t['seed'])
            for t in schedule['jobs']]==gate['episodes']
    assert all(t['build']==schedule['build'] for t in schedule['jobs'])
    assert schedule['prior']==[next(iter(PINS.values())),*src['ids']['93']]
    with ZipFile(STORE/next(iter(PINS))) as z:
        assert z.read('stage.json')==(w/'build/stage.json').read_bytes()
        assert json.loads(z.read('assembly.json'))['pe']==j('build/assembly')['pe']
    asm=j('build/assembly')
    assert not asm['deploy'] and list(asm['tables']['output'].values())==[schedule['build']]
    assert asm['pe']['resources']==src['build']['resources']
    h=j('prebound')
    assert h['restrict.sb']==F(w/'profile.sb')==F(p/'server.sb')
    assert h['game/'+gate['probe_host_config']]==F(p/'host.runtimeconfig.json')
    assert h['game/LocalMods/Deep-Diving-Armory/bin/Mac/Server/Deep-Diving-ArmoryServer.dll']==schedule['build']
    assert all(h['game/'+k]==v for k,v in j('source')['pins'].items())
    assert j('origin')==J(p/'origin.json') and h['game/Data/approvedassemblies.xml']==j('origin')['trust']
    assert all(v for k,v in j('preflight').items() if k!='starts') and j('preflight')['starts']==0
    assert j('reserved')['foreign']==0 and j('reserved')['available']==schedule['ports']
    host,process,launch=j('stdio'),j('identity'),j('launch')
    assert host['pid']==launch['host'] and host['host']==h['game/LocalMods/BarotraumaMCP/MCPHost/BarotraumaMCPHost.dll']
    assert launch['target']=='server' and launch['attempt']==1 and launch['ports']==schedule['ports']
    assert launch['exe']==process['path']==schedule['work']+'/game/DedicatedServer'
    assert j('observed')==dict(pid=process['pid'],path=process['path'],group=host['driver'])
    assert process['server']==h['game/DedicatedServer']==j('origin')['server']
    assert [json.loads(x) for x in (w/'health.jsonl').read_bytes().splitlines()]==[
        dict(pid=process['pid'],clients=0,round=False,job=None)]
    error=j('aborted')
    assert error['error']=='ValueError' and error['check']=='listener identity' and error['stage']=='collect'
    assert error['trace'][-2]==['live100.py','launch',113]
    code=(w/'live100.py').read_text().splitlines()
    assert 'check(lines==' in code[112] and "put(PACK/'listeners.json'" in code[114]
    a=j('cleanup')
    assert a['closed'] and a['ports'] and a['unchanged'] and not a['fallback'] and not a['worker_ok']
    assert 0<a['seconds']<780 and abs(j('watch')['deadline']-j('watch')['start']-780)<1e-6
    assert j('shutdown-verified')==dict.fromkeys('owned_absent host_absent ports_free unchanged credential_absent locks_absent'.split(),True)
    seen=J(p/'observations.json')
    ids={str(seen['parent']),str(seen['child'])}
    for phase in ('pre','post'):
        if phase=='post':ids.update((str(host['pid']),str(process['pid'])))
        release=J(p/(phase+'-release.json'))
        assert release['check']==phase and all(release.values()) and release['ports']==dict.fromkeys(PORTS,True)
        assert release['absent']==dict.fromkeys(ids,True)
    assert J(p/'retired.json')==dict(scratch_absent=True,gate_copy_removed=True,original_match=True,only_evidence=True)
    status=J(p/'window-status.json')
    assert status==dict(seal=WINDOW,status='STOP',launches=1,lobby=False,loaded=False,dispatches=0,
            audited=0,episodes=[],health_samples=1,zero_clients=True,usable=None,any_usable=None,clean=True,
            cleanup=F(w/'cleanup.json'),shutdown=F(w/'shutdown-verified.json'),training=False,league=69,excluded=1984)
    return dict(round=100,status='STOP',gateSeal=DESIGN,windowSeal=WINDOW,gate=checks['checks'],
        positiveTests=1,runtimeChecks=1,launches=1,dispatches=0,observedEmptyLobby=True,
        verifiedLobby=False,loadedPluginsVerified=False,clientSamples=1,continuousClientEvidence=False,
        stop=error['check'],failedChannel=None,at90=None,decisionDenominator=None,firstExample=None,
        training=False,league=69,excluded=1984,supervisedSeconds=a['seconds'],clean=True,
        evidence={k:F(p/k) for k in ('window-status.json','post-release.json','retired.json',
                  'window/aborted.json','window/identity.json','window/health.jsonl','observations.json')})

if __name__=='__main__':
    if not __debug__:raise SystemExit('checks required')
    sys.addaudithook(guard)
    p=Path(__file__).resolve().parent
    assert manifest(p,'SHA256SUMS')=={f.relative_to(p).as_posix() for f in p.rglob('*') if f.is_file() and f!=p/'SHA256SUMS'}
    assert all(not f.is_symlink() for f in p.rglob('*'))
    assert inspect_stop(p)==J(p/'receipt.json')
    print('Verified STOP. Both probes passed. One server launch, one empty health response, no dispatch. Cleanup confirmed.')
    print('receipt',F(p/'receipt.json'))
