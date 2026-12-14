"""One controlled bind comparison. No game, MCP, native SDK, start or retry entry."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time
from zipfile import ZipFile

ROOT=Path('/private/tmp/dda-n97.RKAY1uyg')
SDK=Path('/usr/local/share/dotnet/dotnet')
ARCH=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
OLD='native-window-20261214-p3T9Rvzg.zip'
PIN='b10ed79b48bec74798a3ed3ee77fd976398e10f0b8a0ec2f5b8437169a42235c'
ADD='(allow network-bind (local udp4 "*:39874"))\n'
GROUPS=['control','candidate']
CHANNELS=['host','peer','files','unrelated','game','ready','checked','observed','done','fault-8','fault-11']
PORTS=['UDP:39874','UDP:39875','TCP:39876','UDP:39877']


def require(test,why):
    if not test: raise ValueError(why)


def sha(f):
    return sha256(f.read_bytes()).hexdigest()


def get(f):
    return json.loads(f.read_bytes())


def put(f,value):
    with f.open('x') as out:
        print(json.dumps(value,sort_keys=True,separators=(',',':')),file=out)


def files(root):
    return {str(p.relative_to(root)):sha(p) for p in root.rglob('*') if p.is_file()}


def design(p):
    plan=get(p/'plan.json')
    sealed=get(p/'design.json')
    require({'sources.json','calls.txt','BindWindow.cs.in','bind_gate.py','candidate.sb','control.sb',
             'policy.diff','prepare.py','plan.json'}<=sealed.keys(),'missing design')
    require(all(not Path(k).is_absolute() and len(Path(k).parts)==1 and sha(p/k)==h
                for k,h in sealed.items()),'design changed')
    require(sha(Path(__file__))==sealed['bind_gate.py'],'different reader')
    source=get(p/'sources.json')
    require(source['archives'][OLD]==PIN and source['prior']['status']=='STOP' and
            source['prior']['clean'] and source['prior']['dispatches']==0 and
            source['prior']['seal']==source['old_seal'] and source['prior']['excluded']==1856 and
            source['prior_fault']['25'][0].endswith('BindSocket') and
            'DEPENDENCIES_ONLY' in source['dependencies'],'provenance')
    for n,h in source['archives'].items():
        require(Path(n).name==n and sha(ARCH/n)==h,'prior archive')
    require(sha(ARCH/'runtime-link-20261214-u3RQ53yb.zip')==source['prior93'][0],'build')
    with ZipFile(ARCH/OLD) as z:
        require(sha256(z.read('receipt.json')).hexdigest()==source['old_receipt'] and
                sha256(z.read('profile.sb')).hexdigest()==plan['source_profile'],'R96 receipt/profile')
        old=json.loads(z.read('plan.json'))
        require(old['prior']==source['prior93'] and old['ports']==[39864,39865,39866],'R93/96')
        tag=plan['env']['N97_MARK']
        require(re.fullmatch('n97-[0-9a-f]{32}',tag),'not own marker')
        expected=z.read('profile.sb').decode().replace(old['work'],str(ROOT/'check')).replace(
            'lidgrenSocketBind',tag).replace('39866','39876')
    require(expected==(p/'control.sb').read_text() and (p/'candidate.sb').read_text()==expected+ADD,
            'policy change outside exact bind')
    require(plan['root']==str(ROOT/'check') and plan['groups']==GROUPS and plan['max_per_group']==1
            and plan['server']==dict(public=False,port=39874,queryport=39875,dual=False,enableupnp=False,
            autoRestart=False,steam_query_arg=0,peer='IPv4Any',control='127.0.0.1:39876')
            and plan['negative']==39877 and plan['runtime']['Peer'].startswith('8.0.0 X64 ')
            and plan['runtime']['Parent'].startswith('11.0.1 Arm64 '),'unsupported execution')
    return plan


def inspect_ports():
    # No test binds outside the profile. Only open-file metadata; no process names or arguments.
    result={}
    for port in PORTS:
        s=subprocess.run(['/usr/sbin/lsof','-nP','-i'+port,'-Fp'],timeout=4,capture_output=True)
        require(s.returncode in (0,1) and not s.stderr and bool(s.stdout)==(s.returncode==0),'lsof')
        result[port]=set(int(x[1:]) for x in s.stdout.splitlines() if x.startswith(b'p'))
    return result


def unused():
    return all(not pids for pids in inspect_ports().values())


def gate_status(row,plan):
    d=row['proof']
    require(row['exit']==0 and not row['error'] and row['released'] and row['outside_empty']
            and row['private_empty'] and row['group_gone'],'failed cleanup or process')
    require(set(d)==set(CHANNELS[:-2]) and d['host'].splitlines()[0]==plan['runtime']['Parent']
            and d['peer'].splitlines()[0]==plan['runtime']['Peer'] and
            d['host'].splitlines()[1]==f"{row['parent']} {row['child']}" and
            int(d['peer'].splitlines()[1])==row['child'],'missing runtime proof')
    require(d['files'].startswith('inside-created-removed outside-denied UnauthorizedAccessException ')
            and ' AccessDenied ' in d['unrelated'] and d['unrelated'].startswith('error SocketException '),
            'sentinels')
    require(d['done']=='own-loopback-200 peer-exited' and d['ready']=='127.0.0.1:39876'
            and d['checked']=='checked' and re.fullmatch(r'(True|False|unbound) 127\.0\.0\.1:\d+ 127\.0\.0\.1:39876',
            d['observed']),'control')
    bound=d['game'].startswith('bound 0.0.0.0:39874 ')
    require(bound or (d['game'].startswith('error SocketException ') and ' AccessDenied ' in d['game']),
            'unexpected game socket result')
    require('blocking=False' in d['game'] and row['owners']==([39874,39876] if bound else [39876])
            and row['local_marker']==bound and (d['observed'].startswith('unbound ')==(not bound)),
            'ownership or marker')
    return dict(bind=bound,local_readable=None if not bound else d['observed'].startswith('True '),
                files=True,unrelated_denied=True,loopback=True,closed=True)


def run_one(p,plan,group):
    root=Path(plan['root'])
    blank=Path(plan['env']['N97_BLANK'])
    tmp=root/'tmp'
    game=root/'game'
    require(root.resolve()==root and blank.resolve()==blank and blank.parent==Path('/private/tmp')
            and blank.name.startswith('dda-blank97.') and all(d.stat().st_uid==os.getuid() and
            not d.stat().st_mode&0o077 for d in [ROOT,blank]),'private directories')
    require(not any(blank.iterdir()) and not any(tmp.iterdir()) and not any(k.is_symlink() for k in root.rglob('*'))
            and files(game)==plan['tree'] and sha(SDK)==plan['host'],'probe or environment')
    require(unused(),'occupied before probe')
    row=dict(group=group,policy=sha(p/(group+'.sb')),owners=[],local_marker=False,error=None)
    put(p/(group+'-lock.json'),dict(seal=sha(p/'design.json'),profile=row['policy'],no_users=True))
    proc=subprocess.Popen(['/usr/bin/sandbox-exec','-f',p/(group+'.sb'),SDK,game/'hostapp/Parent.dll'],
        cwd=game,start_new_session=True,env=plan['env'],stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    row['parent']=proc.pid
    try:
        limit=time.monotonic()+12
        while not ((tmp/'ready').exists() and (tmp/'host').exists()):
            require(proc.poll() is None and time.monotonic()<limit and
                    not any(tmp.glob('fault-*')),'listener not established')
            time.sleep(.025)
        host,child=map(int,(tmp/'host').read_text().splitlines()[1].split())
        require(host==proc.pid and child!=host and os.getsid(child)==host and os.getpgid(child)==host
                and (tmp/'peer').read_text().splitlines()==[plan['runtime']['Peer'],str(child)]
                and (tmp/'host').read_text().splitlines()[0]==plan['runtime']['Parent'],'wrong owners')
        row['child']=child
        bound=(tmp/'game').read_text().startswith('bound ')
        owners=inspect_ports()
        for port,ids in owners.items():
            expected=port=='TCP:39876' or (bound and port=='UDP:39874')
            require(ids==({child} if expected else set()),'socket owner mismatch')
            if expected:row['owners'].append(int(port.split(':')[1]))
        require(proc.poll() is None and os.getsid(child)==host,'lost child')
        if bound:
            # Local witness from this supervisor only. No new exceptions for the sandboxed pair.
            with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as marker:
                require(marker.sendto(b'97',('127.0.0.1',39874))==2,'loopback marker')
                row['local_marker']=True
        (tmp/'checked').write_text('checked')
        proc.wait(timeout=10)
    except Exception as e:
        row['error']=str(e) if isinstance(e,ValueError) else type(e).__name__
    finally:
        for sig in [signal.SIGTERM,signal.SIGKILL]:
            try:os.killpg(proc.pid,sig)
            except ProcessLookupError:break
            time.sleep(.15)
            proc.poll()
        _,stderr=proc.communicate(timeout=4)
        row['exit']=proc.returncode
        row['diagnostic']=stderr.decode(errors='replace')[:320]
        try:os.killpg(proc.pid,0);row['group_gone']=False
        except ProcessLookupError:row['group_gone']=True
        row['proof']={k:(tmp/k).read_text() for k in CHANNELS if (tmp/k).is_file()}
        for k in row['proof']:(tmp/k).unlink()
        row['outside_empty']=not any(blank.iterdir())
        row['private_empty']=not any(tmp.iterdir())
        row['released']=unused()
        put(p/(group+'.json'),row)
    return gate_status(row,plan)


def outcome(groups):
    if not groups or groups[0]['bind']:return 'CONTROL_NOT_LOCALIZED'
    if len(groups)!=2:return 'CANDIDATE_NOT_VERIFIED'
    if not groups[1]['bind']:return 'CANDIDATE_BIND_DENIED'
    if groups[1]['local_readable']:return 'DATAGRAM_READABLE_DESPITE_INGRESS_DENY'
    # A single missing marker is not a proof against reception on every interface.
    return 'REQUIRE_INDEPENDENT_WILDCARD_ISOLATION'


def run(seal):
    p=ROOT/'pack'
    plan=design(p)
    require(sha(p/'design.json')==seal and files(p)==dict(get(p/'design.json'),**{'design.json':seal}),'locked')
    put(p/'locked.json',dict(seal=seal))
    groups=[]
    try:
        for name in GROUPS:
            require(design(p)==plan,'plan drift')
            groups.append(run_one(p,plan,name))
            if name=='control' and groups[0]['bind']:break
        status=outcome(groups)
    except Exception as e:
        status=str(e) if isinstance(e,ValueError) else type(e).__name__
    blank=Path(plan['env']['N97_BLANK'])
    if blank.is_dir() and not any(blank.iterdir()):blank.rmdir()
    record=dict(reason=status,verified=groups,ports_free=unused(),blank_removed=not blank.exists(),
                seal=seal,real_runtime_checks=0,server_starts=0,dispatches=0)
    put(p/'binding.json',record)
    print(json.dumps(record))


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='run':run(sys.argv[2])
    else:raise SystemExit('only the designated, sealed comparison')
