"""One-way seal and read-only verification. No game import or host invocation on verify."""
from pathlib import Path
from hashlib import sha256
import sys
from harness.experience import check,encode,key
from harness.n8_intake import load,lines,review
from patrol.route_study import guard,put

def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def snapshot(root):
    return {str(f.relative_to(root)):sha(f) for f in sorted(root.rglob('*')) if f.is_file()}


def sealed(root):
    manifest=root/'sealed.sha256'
    for line in manifest.read_text().splitlines():
        expected,rel=line.split(maxsplit=1)
        check(sha(root/rel)==expected,'sealed '+rel)
    return sha(manifest)


def seal(root):
    from patrol.n8_session import (WD, EXE, GAME, MOD, PACK, ROOT, CAP, PORT, DLL, HOST,
                                   ft, baseline, sources, clean_env)
    from patrol.n8_copy import isolate_driver,IDENTITY,PREV,DESIGN
    from xml.etree import ElementTree as ET
    from tests.test_n8_session import test_contract,test_files
    import shutil
    import subprocess
    check(root==PACK and not any(CAP.iterdir()) and not (root/'launch.json').exists(),'prelaunch only')
    plan=load(root/'plan.json')
    check(plan['jobs']==sources(root) and plan['work']==str(ROOT) and load(root/'origin.json')==baseline(),'origin')
    check(not any(f.is_symlink() for f in GAME.rglob('*')),'link')
    check(not (GAME/'Barotrauma').exists() and not (GAME/'serversettings.xml').exists(),'server only')
    check(ET.parse(GAME/'config_player.xml').getroot().get('savepath')==str(ROOT/'saves'),'save path')
    check([e.get('assemblypath') for e in ET.parse(MOD/'PluginInfo.xml').getroot()
           if e.get('platforms')=='Mac' and e.get('targets')=='Server']==['%ModDir%/'+DLL],'mac loader')
    check(sha(MOD/DLL)==plan['build'],'loaded image')
    check(isolate_driver(ROOT)==WD,'driver')
    test_contract()
    pre=test_files()
    # Run the same driver imports from the synthetic-free copied work tree. No MCP or game.
    probe="""import sys
from patrol.n8_session import sm,ft,load,PACK,ROOT,MOD
from harness.n8_intake import native_receiver
hunt=sm.load_hunt(ROOT)
ft.configure(hunt)
assert sm.MOD==hunt.MOD==MOD
assert all(hunt.opening(j['seed'])==j['fixture'] for j in load(PACK/'plan.json')['jobs'])
native_receiver()
"""
    subprocess.run([sys.executable,'-B','-c',probe],cwd=WD,env=clean_env(),check=True)
    put(root/'preflight.json',dict(fixture=pre,wrong_episode=True,wrong_verdict=True,wrong_actor=True,
                   wrong_clock=True,synthetic_blocked=True,driver_import=True,zero_live=True))
    deps={str(f.relative_to(ROOT)):sha(f) for f in (
        ROOT/'restrict.sb',EXE,GAME/'DedicatedServer.dll',GAME/HOST,MOD/DLL,MOD/'PluginInfo.xml',
        GAME/'config_player.xml',ROOT/'server-template.xml',GAME/'LocalMods/BarotraumaMCP/bin/Mac/Server/BarotraumaMCPServer.dll',
        *sorted((ROOT/'test').rglob('*.py')),*sorted(WD.parent.rglob('*.py')),*sorted(WD.rglob('*.json')),
        *sorted(WD.rglob('*.b64')))}
    put(root/'prebound.json',dict(ports=[PORT,PORT+1,PORT+2],design=sha(DESIGN),prior=IDENTITY,
         deps=deps,md=sha(PREV/'receipt.json'),host='stdio:target=server',data='native-development',
         new_profile='nonpublic/password-256/no UPnP/no restart',trigger='independent complete prior receipt',
         receipt='per-episode at90; full receive then process, sockets and pre-state',trainable=False))
    for path in ['patrol/n8_copy.py','patrol/n8_session.py','patrol/n8_receipt.py','harness/n8_intake.py',
                 'tests/test_n8_session.py','studies/n8-native.md']:
        q=root/path
        q.parent.mkdir(exist_ok=True)
        shutil.copyfile(path,q)
    # These inputs remain at the checked research paths, not copied into the evidence ZIP.
    paths=['harness/'+name+'.py' for name in ['runtime_link','room_proxy','decision_link','experience',
           'route_events','action_rollout','action_replay']]+['patrol/'+name+'.py' for name in
           ['link_study','link_review','route_review','route_study','route_capture']]+['tests/test_decision_link.py']
    put(root/'reader.json',{n:sha(Path(n)) for n in paths})
    entries=snapshot(root)
    with (root/'sealed.sha256').open('x') as out:
        for n,h in entries.items():out.write(h+'  '+n+'\n')
    return sealed(root)


def report(root):
    h=sealed(root)
    check(load(root/'locked.json')==dict(seal=h),'launch lock')
    for k,v in load(root/'reader.json').items(): check(sha(Path(k))==v,'reader '+k)
    plan=load(root/'plan.json')
    check([v['seed'] for v in plan['jobs']]==[27255,27262] and
          plan['build']==sha(root/'build/intermediate.pe'),'fixed N8')
    cleanup=load(root/'cleanup.json')
    present=lambda name:(root/name).is_file()
    starts=int(present('launch.json'))
    launched=load(root/'launch.json') if starts else {}
    closed=cleanup['owned_absent'] and cleanup['ports_free']
    intact=cleanup['originals_unchanged'] and cleanup['after']==load(root/'origin.json')
    check(closed,'shutdown missing')
    dispatches=sorted(root.glob('episode*/dispatch.json'))
    check(len(dispatches)<=2 and (not starts or launched['attempt']==1 and launched['target']=='server'),'budget')
    valid=[]
    for i,f in enumerate(dispatches):
        job=plan['jobs'][i]
        check(f.parent.name=='episode'+str(i+1) and load(f)['job']==job,'dispatch binding')
        if (f.parent/'audit.json').exists():
            pid=load(root/'identity.json')['pid']
            check(pid==load(f)['pid'],'audit process')
            events,stats=review(f.parent,job,pid)
            check(events==lines(f.parent/'personal.jsonl') and stats==load(f.parent/'audit.json'),'replay')
            valid.append(stats)
        else: check(i==len(dispatches)-1,'second despite failed audit')
    good=cleanup['worker_ok'] and intact and cleanup['seconds']<900 and starts==1 and len(valid)==2
    if good:
        run=load(root/'identity.json')
        health=lines(root/'health.jsonl')
        check(run['path']==launched['exe'] and run['server']==cleanup['after']['server'] and
              run['pid']>0 and health and all(s['pid']==run['pid'] and s['clients']==0 for s in health)
              and all(any(s['job']==q['episode'] and s['round'] for s in health) for q in valid)
              and load(root/'loaded.json')['dll']==plan['build'],'live identity')
    qualified=sum(x['valid_with_endpoint'] for x in valid) if good else 0
    return dict(status='accepted' if good else 'STOP',seal=h,attempts=starts,dispatches=len(dispatches),
        closed=closed,unchanged=intact,episodes=[dict(episode=x['episode'],audit=key(x),counts=x['counts'],
        at90=x['at90']) for x in valid],valid=qualified,any_usable=qualified>0,trainable=False,
        old_stop='unchanged',league=69,excluded=1856,cleanup=key(cleanup))


if __name__=='__main__':
    action,folder=sys.argv[1:]
    root=Path(folder).resolve()
    if action=='seal':
        print(seal(root))
    elif action=='sign':
        r=report(root)
        print(put(root/'receipt.json',r),r)
    elif action=='verify':
        guard(True)
        for line in (root/'SHA256SUMS').read_text().splitlines():
            expected,rel=line.split(maxsplit=1)
            check(sha(root/rel)==expected,'material '+rel)
        receipt=report(root)
        check(receipt==load(root/'receipt.json'),'re-entry')
        print('Read-only evidence checked',key(receipt),receipt)
    else: raise ValueError('command')
