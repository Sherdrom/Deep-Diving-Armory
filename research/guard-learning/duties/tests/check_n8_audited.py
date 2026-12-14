"""Read only. Reconcile the sealed R101 probe and the failed pre-launch check."""
import ast, sys, json
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from audit101 import guard, verify_design, evaluate, F, H, J, STORE
from n8_listeners import audit

PREVIOUS='8bd6614444770f8bedee56b73369ab7878557dd74cc1b9574a3506e777a15209'
SEAL='cf15397ee761559e899e62cf70d539100d4f10ae305b77505c23d19359c8003a'

def reconcile(p):
    info=J(p/'provenance.json')
    w=p/'window'
    assert info['archive']==PREVIOUS==F(STORE/'n8-window-20261214-YPOK5e2P.zip')
    with ZipFile(STORE/'n8-window-20261214-YPOK5e2P.zip') as z:
        assert len(z.namelist())==55
        for line in z.read('SHA256SUMS').decode().splitlines():
            h,n=line.split(maxsplit=1)
            assert H(z.read(n))==h
        assert H(z.read('receipt.json'))==info['receipt']=='050ccfc83481c9ae533ff909e003ad4fe5ef64a7666cd777befd3507043bcd6f'
        assert json.loads(z.read('receipt.json'))['status']=='STOP'
        assert H(z.read('window/sealed.sha256'))==info['seal']
        assert (p/'server.sb').read_text()==z.read('server.sb').decode().replace(
            json.loads(z.read('plan.json'))['root'],J(p/'plan.json')['root'])
        assert z.read('host.runtimeconfig.json')==(p/'host.runtimeconfig.json').read_bytes()
        assert z.read('window/build/stage.json')==(w/'build/stage.json').read_bytes()
        assert json.loads(z.read('window/build/assembly.json'))['pe']==J(w/'build/assembly.json')['pe']
    assert F(p/'design.json')==SEAL and J(p/'lock.json')==dict(seal=SEAL,profile=F(p/'probe.sb'))
    plan=verify_design(p)
    r=J(p/'observations.json')
    decision=evaluate(plan,r)
    assert decision==J(p/'decision.json') and len(decision['checks'])==12 and decision['passed']
    def proc(pid,exe):
        return dict(pid=pid,path=exe,group=r['parent'],session=r['parent'])
    for phase,peer in [('bound',None),('control',r['proof']['connection'].split()[0])]:
        expected=dict(host=proc(r['parent'],'/usr/local/share/dotnet/dotnet'),
                      server=proc(r['child'],plan['root']+'/game/dotnet'),peer=peer)
        proof=audit(p,phase,expected)
        assert all(q['ok'] for q in proof.values())
        assert len(proof['udp']['rows'])==1 and len(proof['tcp']['rows'])==(3 if peer else 1)
        if peer:assert [[t['pid'],t['n']] for t in proof['tcp']['rows']]==r['tcp_endpoints']
        for ch in ('udp','tcp'):
            assert any(t.startswith('f') and t[1:].isdigit() for t in J(p/(phase+'-'+ch+'.json'))['raw']['fields'].splitlines())
    for k in ('pre','post'):
        x=J(p/(k+'-release.json'))
        assert all(x.values()) and x['check']==k and x['ports']==r['released']
        assert x['absent']=={str(r['parent']):True,str(r['child']):True}
    before=J(p/'before-removal.json')
    assert before['before']==J(p/'origin.json')==J(w/'origin.json')
    assert before['emptyCapture'] and before['credentialAbsent'] and before['config']==F(p/'host.runtimeconfig.json')
    assert before['server']==before['before']['server']
    assert before['plugin']==info['current']['bin/Mac/Server/BarotraumaMCPServer.dll']
    assert before['mod']==J(w/'plan.json')['build']==next(iter(J(w/'build/assembly.json')['tables']['output'].values()))
    assert set(before['windowInventory'])==set('build/assembly.json build/compile.log build/intermediate.pe build/stage.json origin.json plan.json source.json'.split())
    assert all(F(w/n)==h for n,h in before['windowInventory'].items() if not n.endswith(('.pe','.log')))
    assert all(F(p/n)==h for n,h in J(w/'source.json')['evidence'].items())
    assert F(w/'profile.sb')==F(p/'server.sb')
    assert before['copies']['patrol/n8_listeners.py']==F(p/'n8_listeners.py')
    assert all(F(w/n)==before['copies'][n]==h for n,h in J(p/'inputs.json').items())
    assert [dict(seed=j['seed'],key=j['episode'],geometry=j['geometry'],mode=j['mode'],tier=j['tier'])
            for j in J(w/'plan.json')['jobs']]==plan['episodes']
    assert [e['seed'] for e in plan['episodes']]==[27255,27262]
    test=(w/'test101.py').read_text().splitlines()
    live=(w/'live101.py').read_text().splitlines()
    monitor=(w/'monitor101.py').read_text().splitlines()
    fault=J(p/'fault.json')
    assert fault['frames'][-1]==['live101.py',139,'call'] and fault['observed']=="AttributeError: 'Window' object has no attribute 'job'"
    assert 'Window.__new__(Window)' in test[15] and 'obj.pid=None' in test[16] and 'obj.call' in test[18]
    assert 'self.job' in live[138] and 'self.checked(' in live[143] and 'target guard' in live[155]
    assert 'test101' in monitor[57] and 'preflight()' in monitor[64] and fault['launchSeal'] is None
    samples=ast.literal_eval((p/'fixtures.txt').read_text())
    assert samples['parser']==22 and samples['malformed']==20 and samples['mods']==3
    assert samples['synthetic']['failure']==[1,'close']
    assert J(p/'retired.json')==dict(gameAndProbeAbsent=True,onlyEvidence=True,unchanged=True)
    return dict(round=101,status='BLOCKED',stop='pre-launch fixture',design=SEAL,probe=1,ownMutex=1,gate=decision,
                listenerProbe=True,nativeListeners=None,serverOnlyHostStarts=0,launches=0,dispatches=0,valid=None,
                lobby=None,at90=None,training=False,league=69,excluded=1984,cleanup=True,
                proof={n:F(p/n) for n in ['observations.json','bound-udp.json','bound-tcp.json','control-tcp.json',
                    'control-udp.json','fault.json','window/live101.py','window/test101.py','post-release.json','retired.json']})

if __name__=='__main__':
    if not __debug__:raise SystemExit('requires assertions')
    sys.addaudithook(guard)
    p=Path(__file__).resolve().parent
    files=(p/'SHA256SUMS').read_text().splitlines()
    actual={str(n.relative_to(p)):F(n) for n in p.rglob('*') if n.is_file() and n!=p/'SHA256SUMS'}
    assert len(files)==len(actual) and all(not n.is_symlink() for n in p.rglob('*'))
    assert {n:h for h,n in (v.split(maxsplit=1) for v in files)}==actual
    assert reconcile(p)==J(p/'receipt.json')
    print('Verified BLOCKED. Probe 1, isolation 12/12. No host, server or episode. Cleanup confirmed.')
    print('receipt',F(p/'receipt.json'))
