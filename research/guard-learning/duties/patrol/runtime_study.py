"""Round 93. One synthetic pass, a blind receiver, then comparison and one compile-only copy."""
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

from harness.experience import check, encode, key
from harness import runtime_link as link
from patrol import runtime_build as build, link_study as prior
from patrol.link_study import cap, digest, old, put
from patrol.runtime_source import common, driver

ZIP=prior.STORE/'decision-link-20261214-jx3pKvuh.zip'
IDENTITY='01041f8eb5fb37c487587c7bdc0a87cfb9a481463a9383349750a7e31dc7ef97'
SEAL='d684f4b101bd0ff5f90e56f2f1d293773b79606aea4cbb130536ffd72308d3fb'
HEAD='8d5dfbd9e37d232099263cb0d16302267fd651bc4803534313d8a9ce103e60cb'


def provenance():
    base=prior.sources()
    check(digest(ZIP.read_bytes())==IDENTITY,'92 package')
    with ZipFile(ZIP) as z:
        r=json.loads(z.read('receipt.json'))
        check(r['seal']==digest(z.read('sealed.sha256'))==SEAL and key(r)==HEAD and r['accepted'] and
              not r['fixture'] and digest(z.read('plan.json'))==r['plan'],'92 seal/receipt')
        for line in z.read('sealed.sha256').decode().splitlines():
            h,n=line.split()
            check(digest(z.read(n))==h,'92 archive '+n)
        for line in z.read('source.sha256').decode().splitlines():
            h,n=line.split()
            check(digest(Path(n).read_bytes())==h,'92 dependency '+n)
    return dict(zip=IDENTITY,seal=SEAL,head=HEAD,dependencies=base)


def inputs(dev):
    # Planner only. The fixed referee and engine streams never share a consumer before close.
    if dev:
        games=prior.design(True)['episodes'][:2]
    else:
        with ZipFile(ZIP) as z:
            games=json.loads(z.read('plan.json'))['episodes']
    reg=[]; drive=[]; judges=[]
    for g in games:
        reg.append(dict(game=g['game'],opening=g['opening'],geometry=g['geometry'],hunters=[31,52],
                        entrant=88,source='synthetic',version=link.VERSION))
        drive.append({k:g[k] for k in ('game','links','ops','end','lost')})
        snapshot=g['endpoint']['at90']
        judges.append(dict(episode=g['game'],registration=key(reg[-1]),at90=None if snapshot is None else
                           {k:snapshot[k] for k in ('ticks','final')}))
    choices=sum(op[2]=='choose' for g in drive for op in g['ops'])
    check((len(games),choices)==((2,8) if dev else (8,27)) and all(
        key(g['links'])==g['geometry'] for g in games),'fixture budget or geometry')
    return {'registration.json':reg,'engine.json':drive,'judges.json':judges}


def design(root,dev,write):
    data=inputs(dev)
    plan=dict(version=link.VERSION,fixture=dev,inputs={f:key(v) for f,v in data.items()},
              provenance=provenance(),common=build.hashes(common()),driver=digest(driver().encode()),
              episodes=len(data['engine.json']),calls=8 if dev else 27,training=False,full_builds=0 if dev else 1)
    for name,value in {**data,'plan.json':plan}.items():
        if write:
            put(root/name,value)
        check((root/name).read_bytes()==encode(value),'bound inputs '+name)
    return plan


def capture(root,tmp):
    engine=cap.scratch(tmp/'small')
    config=json.loads((root/'registration.json').read_bytes())
    for g in config:
        put(engine/(g['game']+'.registration'),{k:g[k] for k in ('game','opening','geometry')})
    result=build.tiny(engine,'Engine',dict(common(),EngineFixture=driver()),True)
    put(root/'small.json',result)
    subprocess.run([old.DOTNET,'Engine.dll'],cwd=engine,env=build.env(engine),
                   input=(root/'engine.json').read_bytes(),check=True)
    raw=(engine/'runtime.jsonl').read_bytes()
    with (root/'runtime.jsonl').open('xb') as f:
        f.write(raw)
    for file in engine.glob('*.jsonl'):
        if file.name!='runtime.jsonl':
            a=[r['data'] for r in map(json.loads,raw.splitlines()) if r['channel']==file.stem]
            check(a==list(map(json.loads,file.read_bytes().splitlines())),'N8 mirror '+file.stem)


def settle(reg,record):
    check(record['episode']==reg['game'] and record['registration']==key(reg),'misbound judge source')
    snap=record['at90']
    if snap is not None:
        target=snap['final'][str(reg['entrant'])]
        snap=dict(snap,win=bool((target['down'] or target['dead']) and target['lastattacker'] in reg['hunters']))
    return dict(judge=dict(episode=reg['game'],hunters=reg['hunters'],entrant=reg['entrant'],at90=snap),
                registration=key(reg),source='independent-synthetic-at90/1')


def wire(root):
    # Transport only. No joins to actions. The separate judge is delivered only after the final native record.
    native=iter((root/'runtime.jsonl').read_bytes().splitlines(True))
    refs=json.loads((root/'judges.json').read_bytes())
    check(key(refs)==json.loads((root/'plan.json').read_bytes())['inputs']['judges.json'],'judge digest')
    refs=iter(refs)
    for reg in json.loads((root/'registration.json').read_bytes()):
        yield encode(reg)
        for raw in native:
            yield raw
            if json.loads(raw)['channel']=='positions':
                break
        yield encode(settle(reg,next(refs)))
    check(next(native,None) is None and next(refs,None) is None,'extra episode')


def receive(root):
    # Separate interpreter, only stdin and stdout/stderr. Commit before opening any old answer.
    seen=[]
    barrier=False
    with (root/'events.jsonl').open('xb') as dest, subprocess.Popen(
            [sys.executable,'-B','-m','harness.runtime_link'],stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.PIPE) as proc:
        it=iter(wire(root))
        while True:
            ready=proc.stdout.readline()
            if not ready:
                break
            if ready==b'NEXT\n':
                check(not barrier,'rank requested before input was delivered')
                raw=next(it,None)
                if raw is None:
                    proc.stdin.close()
                    continue
                seen.append(raw)
                barrier=json.loads(raw).get('channel')=='route_inputs'
                proc.stdin.write(raw)
                proc.stdin.flush()
            else:
                if json.loads(ready)['kind']=='input':
                    check(barrier,'unbound input')
                    barrier=False
                dest.write(ready)
        log=proc.stderr.read()
        check(not proc.wait() and proc.stdin.closed and not barrier,log.decode()[-2000:])
    report=json.loads(log)
    check(report['incoming']==digest(b''.join(seen)) and
          report['outgoing']==digest((root/'events.jsonl').read_bytes()),'receiver digest')
    put(root/'receiver-seal.json',report)


def control(root,mode,seal):
    dev=mode.startswith('fixture')
    verify=mode.endswith('verify')
    if not verify:
        put(root/'started.json',dict(seal=seal,fixture=dev))
    try:
        if not dev:
            old.verify_sources(root,seal)
        plan=design(root,dev,dev and not verify)
        tmp=root.parent/('dev-build-'+root.name if dev else 'formal-build')
        if not verify:
            if dev:
                cap.scratch(tmp)
            capture(root,tmp)
            receive(root)
            audit=subprocess.run([sys.executable,'-B','-m','patrol.runtime_review',str(root)],capture_output=True)
            check(not audit.returncode,audit.stderr.decode()[-2000:])
            report=json.loads(audit.stdout)
            put(root/'audit.json',report)
        else:
            from patrol.runtime_review import review
            report=review(root)
            check(encode(report)==(root/'audit.json').read_bytes(),'audit drift')
        check(report['accepted'] and report['metrics']['choose']==plan['calls'],'lane 1')
        assembly=None
        if not dev:
            if not verify:
                build.compile_copy(tmp,root)
            assembly=build.verify_build(root)
        receipt=dict(seal=seal,plan=key(plan),audit=key(report),receiver=digest((root/'receiver-seal.json').read_bytes()),
                     fixture=dev,synthetic=True,trainable=0,observed=report['metrics'],build=assembly,
                     assembly_evidence=None if dev else digest((root/'assembly.json').read_bytes()),
                     accepted=bool(assembly) and not dev)
        if not verify:
            put(root/'receipt.json',receipt)
        check((root/'receipt.json').read_bytes()==encode(receipt),'receipt drift')
        return receipt
    except Exception as exc:
        if not verify:
            put(root/'STOP.json',dict(seal=seal,reason=str(exc),accepted=False))
        raise


if __name__=='__main__':
    root,mode,seal=sys.argv[1:]
    check(mode in ('run','verify','fixture','fixture-verify'),'mode')
    if mode.endswith('verify'):
        old.guard(True)
    print(json.dumps(control(Path(root),mode,seal),sort_keys=True))
