"""Seal, accept once, or audit files only. Never invokes a host, port check or game."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from harness.experience import check, encode, key
from harness import n8_intake as intake
from patrol import n8_controller as core
from tests import test_n8_controller as test

SOURCE = [('listener-audit-20261214-0EdEWHff.zip','892f7ed6356aac61c6279a32abdd60bf21da5e5154f37839f78f11d1b582f7f5'),
          ('runtime-link-20261214-u3RQ53yb.zip','ed9ab6cefac9cc1336d22295d7dd784b0e8f9501b133fbe87fb8feb5ff854af5')]
SCENARIOS = {'ok':None,'identity':['Refusal','roster'],'clock':['Refusal','clock'],
             'receipt':['ValueError','receipt binding'],'endpoint':['Refusal','at90 binding'],
             'dirty':['Refusal','round state'],'sidecar':['Refusal','independent sidecars'],
             'plugin':['ValueError','assembly identity'],'clients':['Refusal','health'],
             'sink':['AuditFault','audit unavailable']}
REL = Path('research/guard-learning/duties')


def sha(b):
    return hashlib.sha256(b).hexdigest()


def write(p, b):
    p.parent.mkdir(exist_ok=True,parents=True)
    with p.open('xb') as f:
        f.write(b if isinstance(b,bytes) else encode(b))


def read(p):
    return json.loads(p.read_bytes())


def sources(base):
    for name,digest in SOURCE:
        check(sha((base/name).read_bytes())==digest,'archive identity')
    with ZipFile(base/SOURCE[0][0]) as z:
        members={n:s for s,n in (x.split('  ') for x in z.read('SHA256SUMS').decode().splitlines())}
        check(len(z.namelist())==52 and set(z.namelist())==set(members)|{'SHA256SUMS'}
              and all(sha(z.read(n))==s for n,s in members.items()),'101 contents')
        receipt=json.loads(z.read('receipt.json'))
        fault=json.loads(z.read('fault.json'))
        check(members['receipt.json']=='ca335a49094a2b406b8d2552de948c882d531756c07f4d9bfd1d777b36b2bc42'
              and members['design.json']==receipt['design'] and receipt['status']=='BLOCKED'
              and receipt['cleanup'] and not receipt['launches'] and not receipt['dispatches']
              and len(receipt['gate']['checks'])==12 and all(receipt['gate']['checks'].values())
              and not fault['normalRefusalReached'] and fault['frames'][-1]==['live101.py',139,'call'],
              '101 boundary')
    with ZipFile(base/SOURCE[1][0]) as z:
        rows=list(map(json.loads,z.read('development/runtime.jsonl').splitlines()))
        reg=json.loads(z.read('development/registration.json'))
        judges=json.loads(z.read('development/judges.json'))
        check(len(reg)==len(judges)==2 and len(rows)==87 and
              all(g['source']=='synthetic' for g in reg),'fixture scope')
        fixture={g['game']:dict(registration=g,referee=j,runtime=[r for r in rows if r['episode']==g['game']])
                 for g,j in zip(reg,judges)}
    return dict(files=SOURCE,receipt=members['receipt.json'],design=receipt['design'],
                prior='BLOCKED',count=52,prior_fault=fault,fixture=key(fixture)),fixture


def hashes(folder):
    return {str(f.relative_to(folder)):sha(f.read_bytes()) for f in sorted(folder.rglob('*')) if f.is_file()}


def seal(folder, base, development):
    origin,fixture=sources(base)
    folder.mkdir()
    write(folder/'origin.json',origin)
    write(folder/'fixture.json',fixture)
    write(folder/'plan.json',test.plan())
    write(folder/'development.json',read(development))
    names = ['tests/__init__.py','tests/check_n8_controller.py','tests/test_decision_link.py',
             'tests/test_n8_controller.py','patrol/n8_controller.py','patrol/n8_listeners.py',
             'patrol/link_review.py','patrol/link_study.py','patrol/route_review.py',
             'patrol/route_study.py','patrol/route_capture.py','harness/room_proxy.py',
             'harness/n8_intake.py','harness/experience.py','harness/action_replay.py',
             'harness/action_rollout.py','harness/route_events.py','harness/decision_link.py',
             'harness/runtime_link.py']
    for name in names:
        write(folder/REL/name,(HERE/name).read_bytes())
    write(folder/'verify.sh',b'''set -eu
cd "$(dirname "$0")"
shasum -a 256 -c SHA256SUMS >/dev/null
exec python3 -I -B research/guard-learning/duties/tests/check_n8_controller.py verify .
''')
    write(folder/'design.json',dict(scope='N8/isolated-memory-only',flows=SCENARIOS,
            max_flows=12,max_episodes=2,max_contracts=64,source='synthetic',
            files=hashes(folder),training=False,launch_authority=False))


def contracts(observed):
    cases=observed['cases']
    expected={'mods':None,'status':None,'mods-client':'target','status-client':'target',
              'unbound':'unbound','unbound-status':'unbound','wrong-job':'episode',
              'unknown':'operation','wrong-phase':'phase','deadline':'reserve','extra':'arguments',
              'audit-io':'target','audit-readonly':'target','audit-io-allow':'audit unavailable',
              'audit-readonly-allow':'audit unavailable'}
    check(set(cases)==set(expected),'case inventory')
    for n,why in expected.items():
        c=cases[n]
        error=('AuditFault' if n.endswith('-allow') else 'Refusal') if why else None
        check((c['error'],c['reason'],c['transport'],c['unchanged'])==(error,why,int(not why),True),
              'case '+n)
        if n.startswith('audit-'):
            origin='RuntimeError' if 'readonly' in n else 'OSError'
            check(c['cause']==('' if n.endswith('-allow') else 'AuditFault/')+origin
                  and c['next']==dict(op='game_status',error='AuditFault',reason='audit unavailable',
                                     cause=None,transport=0,unchanged=True),'latched fault')
    check([(x['error'],x['reason'],x['transport']) for x in observed['bound']]==[
        (None,None,1),('Refusal','episode',0),('Refusal','target',0)],'job control')
    check(observed['legacy']==['AttributeError/job']+['target guard']*3+
          ['RuntimeError/read only masks ValueError/target guard','status returned before guard','ValueError','RuntimeError']
          and observed['mutants']==['accepted mutant','wrong refusal'],'historical causes and mutants')
    return len(cases)+4+len(observed['bound'])+len(observed['legacy'])+len(observed['mutants'])


def inspect_flow(plan, fixture, name, data):
    rows, counts=data['trace'],data['calls']
    ev=[x['event'] for x in rows]
    sent=[x for x in rows if x['event']=='transport']
    check(data['failure']==SCENARIOS[name] and data['reaped']==1 and
          counts==dict(Counter(x['op'] for x in sent)) and all(x['target']=='server' for x in sent),
          'expected refusal or transport')
    check(ev[:5]==['preflight','initialize','host','launch-intent','transport'] and
          sent[0]['op']=='launch_game' and sent[-1]['op']=='stop_game'
          and counts['launch_game']==counts['stop_game']==ev.count('reaped')==1,'lifecycle')
    check(rows[0]['ticket']==dict(core=sha(Path(core.__file__).read_bytes()),plan=key(plan),isolated=True,
              checks=['status','status-client','mods-client'],transport=[1,0,0]),'child attestation')
    check(rows[1]['isolation']==key(dict(plan=key(plan),source='synthetic',
                checks=dict.fromkeys(core.ISOLATION,True))),'synthetic preconditions')
    for i,x in enumerate(rows):
        if x['event']=='transport' and x['op'] not in ('launch_game','stop_game'):
            check(ev[i-1]=='send' and ev[i+1] in ('return','reject')
                  and rows[i-1]['op']==x['op']==rows[i+1]['op'],'audit envelope')
    starts=0 if name in ('clients','plugin') else 2 if name=='ok' else 1
    jobs=[j['episode'] for j in plan['jobs'][:starts]]
    check(counts.get('start_sub_test',0)==starts and
          [r['episode'] for r in rows if r['event']=='dispatch']==jobs,'dispatch count')
    if name!='ok':
        check(not data['reports'] and 'accepted' not in ev and 'closed' not in ev and ev[-1]=='reaped'
              and ('abort' in ev)==(name!='sink'),'failed flow')
        check(not any(r.get('episode')=='dev-silent' for r in rows),'no second episode')
        if name in ('endpoint','sidecar','receipt','sink'):
            pkt,=data['packets']
            try:
                core.review(plan,plan['jobs'][0],44,pkt)
            except ValueError as exc:
                check([type(exc).__name__,str(exc)]==SCENARIOS[name],'wrong packet rejection')
            else:
                check(name=='sink','accepted corrupt packet')
        return
    milestones=[x for x in ev if x not in ('send','return','transport','sample')]
    check(milestones==['preflight','initialize','host','launch-intent','plugins','empty']+
          ['dispatch','registered','duties','plugins','cleared','accepted']*2+['reaped','closed'],'order')
    check(len(data['reports'])==len(data['packets'])==2 and counts['step_frames']==200 and
          counts['end_round']==2 and counts['game_status']==211 and counts['list_mods']==3
          and counts['run_console_command']==214,'two episodes')
    for i,(packet,report,job) in enumerate(zip(data['packets'],data['reports'],plan['jobs'])):
        episode=job['episode']
        check({k:packet[k] for k in ('registration','runtime','referee')}==fixture[episode],'source match')
        check(core.review(plan,job,44,packet)==report,'read-only reception')
        ledger=[r for r in rows if r.get('episode')==episode]
        duty=[dict(id=actor,tier=8,station='Hunter',route=6,executor='registered',barrier='None')
              for actor in (31,52)]
        check([r['digest'] for r in ledger if r['event']=='duties']==[key(duty)],'duty identity')
        samples=[r for r in ledger if r['event']=='sample']
        check([r['digest'] for r in samples]==[key(p) for p in packet['polls']]
              and [r['frame'] for r in samples]==list(range(0,(600,5400)[i]+1,30))
              and ledger[-1]['digest']==key(report),'sample order')
        # Cross-check outcome and ranked/issued/noncensored denominator independently.
        samples=packet['polls']
        for n,p in enumerate(samples):
            f=p['states']
            success=(f['88']['dead'] or f['88']['down']) and f['88']['lastattacker'] in (31,52)
            last=success or f['88']['dead'] or all(f[a]['dead'] for a in ('31','52')) or n==180
            check(last==(n+1==len(samples)),'first terminal')
        actions=[x['data'] for x in packet['runtime'] if x['channel']=='actions']
        valid=[x for x in actions if len(x['legal'] or [])>1 and x['issued'] is not None
               and x['outcome']!='censored']
        check(report['valid_with_endpoint']==len(valid)==(4,0)[i] and
              report['at90']==dict(ticks=n*30,win=success) and success is (i==0),'independent labels')


def audit(folder):
    design=read(folder/'design.json')
    check(HERE==(folder/REL).resolve() and design['flows']==SCENARIOS and
          all(sha((folder/f).read_bytes())==s for f,s in design['files'].items()),'seal')
    check(read(folder/'lock.json')==dict(design=key(design),scope='offline-once'),'lock')
    plan, fixture = read(folder/'plan.json'),read(folder/'fixture.json')
    source=read(folder/'origin.json')
    check(source['fixture']==key(fixture) and source['files']==[list(x) for x in SOURCE]
          and plan==test.plan() and plan['source']=='synthetic','binding')
    outputs=folder/'evidence'
    count=contracts(read(outputs/'contracts.json'))+3*len(SCENARIOS)
    check(len(SCENARIOS)<=12 and count<=64,'budget')
    flows={}
    for name in SCENARIOS:
        x=read(outputs/(name+'.json'))
        inspect_flow(plan,fixture,name,x)
        flows[name]=dict(starts=x['calls'].get('start_sub_test',0),stops=x['calls']['stop_game'],
                         refusal=x['failure'],reports=[r['valid_with_endpoint'] for r in x['reports']])
    check(len(hashes(outputs))==len(flows)+1,'extra output')
    return dict(result='OFFLINE_ONLY',source='synthetic',authority=False,design=key(design),
                contracts=count,flows=flows,materials=hashes(outputs),native=0,eligible=0)


def accept(folder):
    design=read(folder/'design.json')
    check(HERE==(folder/REL).resolve() and all(sha((folder/f).read_bytes())==s
          for f,s in design['files'].items()),'preseal')
    write(folder/'lock.json',dict(design=key(design),scope='offline-once'))
    for name in ['contracts',*SCENARIOS]:
        cmd=[sys.executable,'-I','-B',str(core.SMOKE)]
        cmd+=['contracts'] if name=='contracts' else ['flow',name]
        p=subprocess.run(cmd,input=(folder/'fixture.json').read_bytes() if name!='contracts' else b'',
                         capture_output=True,timeout=30)
        if p.returncode or p.stderr:
            write(folder/'failure.json',dict(stage=name,code=p.returncode,stderrDigest=sha(p.stderr)))
            raise ValueError('isolated worker')
        write(folder/'evidence'/(name+'.json'),p.stdout)
    result=subprocess.run([sys.executable,'-I','-B',__file__,'audit',str(folder)],
                          capture_output=True,timeout=30)
    if result.returncode or result.stderr:
        write(folder/'failure.json',dict(stage='audit',code=result.returncode,stderrDigest=sha(result.stderr)))
        raise ValueError('independent audit')
    write(folder/'receipt.json',result.stdout)
    print(result.stdout.decode())


if __name__=='__main__':
    check(sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize,'interpreter')
    cmd=sys.argv[1]
    folder=Path(sys.argv[2]).resolve()
    if cmd=='seal':
        seal(folder,Path(sys.argv[3]),Path(sys.argv[4]))
    elif cmd=='accept':
        accept(folder)
    elif cmd in ('verify','audit'):
        intake.guard(True)
        result=audit(folder)
        if cmd=='verify':
            check(read(folder/'receipt.json')==result,'receipt')
        sys.stdout.buffer.write(encode(result))
    else:
        raise ValueError('mode')
