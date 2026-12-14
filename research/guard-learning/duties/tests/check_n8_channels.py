"""No-execution verifier for the R100 precondition. Pure parsing only."""
from hashlib import sha256
import json, os, re, sys
from pathlib import Path
from zipfile import ZipFile

H=lambda b:sha256(b).hexdigest()
F=lambda p:H(p.read_bytes())
J=lambda p:json.loads(p.read_bytes())
STORE=Path.home()/'Library/Application Support/Deep-Diving-Armory/ResearchArchives'
PINS={'runtime-link-20261214-u3RQ53yb.zip':'ed9ab6cefac9cc1336d22295d7dd784b0e8f9501b133fbe87fb8feb5ff854af5',
      'runtime-gate-20261214-ukhvkco.zip':'14492ef6b8e65b32e2d51c78dcd2c5338c397238eab6f25eab7ac81104262f55',
      'native-window-20261214-p3T9Rvzg.zip':'b10ed79b48bec74798a3ed3ee77fd976398e10f0b8a0ec2f5b8437169a42235c',
      'bind-window-20261214-RKAY1uyg.zip':'b477e8ef286984aa2a6a3d16823cc05dc62e1e89e8089cc89274c555ae4769b3'}
PORTS=['UDP:39904','UDP:39905','TCP:39906','UDP:39907']


def verify_design(p):
    s=J(p/'source.json')
    d=J(p/'plan.json')
    assert s['archives']==PINS and all(F(p/n)==h for n,h in J(p/'design.json').items())
    for i,n in zip(['93','95','96','97'],PINS):
        assert F(STORE/n)==PINS[n]
        with ZipFile(STORE/n) as z:
            fetch=lambda f:z.read(('evidence/research/guard-learning/duties/' if i=='95' else '')+f)
            j=lambda f:json.loads(fetch(f+'.json'))
            rec=j('receipt')
            assert [H(fetch(k)) for k in ('design.json' if i in ('95','97') else 'sealed.sha256','receipt.json')]==s['ids'][i]
            if i in ('93','96','97'):
                for line in fetch('SHA256SUMS').decode().splitlines():
                    h,name=line.split(maxsplit=1)
                    assert H(fetch(name))==h
            if i=='93':
                assert rec['accepted'] and s['build']==rec['build'] and rec['build']['required_edges']==31
            if i=='95':
                assert rec['status']==s['deps']=='DEPENDENCIES_ONLY' and not rec['start_authorized']
                assert rec['groups']['candidate']['temp']['ok'] and rec['groups']['candidate']['mutex']['ok']
            if i=='96':
                assert s['old96']==rec and rec['status']=='STOP' and rec['clean'] and rec['dispatches']==0
                assert all(j('shutdown-verified').values()) and j('retired')['copy_removed']
                assert j('fault')['signatures']['24']==['System.Net.Sockets.Socket.Bind']
                assert J(p/'origin.json')==j('origin')
                base=fetch('profile.sb').decode().split('(deny network-outbound')[0].replace(j('plan')['work'],d['root'])
                assert [(v['seed'],v['geometry']) for v in j('plan')['jobs']]==[(v['seed'],v['geometry']) for v in d['episodes']]
            if i=='97':
                assert s['old97']==rec and rec['status']=='BLOCKED' and rec['cleanup'] and rec['candidate'] is None
                assert 'AccessDenied 13' in j('control')['proof']['game'] and 'HttpRequestException' in j('control')['proof']['fault-11']
                assert j('release')['scratch_removed'] and j('release')['runtime_match'] and all(j('release')['ports_absent'].values())
                assert j('sources')['files']==s['runtime'] and d['runtime']==j('plan')['runtime']
                assert fetch('calls.txt')==(p/'calls.txt').read_bytes()
                assert all(d['tree'][k]==v for k,v in j('plan')['tree'].items()
                           if not k.startswith('hostapp/') and k!='Peer.dll')
    rules=['(deny network-outbound (remote ip "*:*"))','(deny network-inbound (local ip "*:*"))',
           '(deny network-bind (local ip "*:*"))','(allow network-outbound (remote tcp4 "localhost:39906"))',
           '(allow network-inbound (local tcp4 "localhost:39906"))',
           '(allow network-bind (local tcp4 "localhost:39906") (local udp4 "*:39904"))']
    assert (p/'server.sb').read_text()==base+'\n'.join(rules)+'\n'
    assert re.fullmatch(r'n100-[0-9a-f]{32}',d['tag'])
    assert (p/'probe.sb').read_text()==(p/'server.sb').read_text().replace('lidgrenSocketBind',d['tag'])
    assert d['ports']==PORTS and d['limit']==dict(gate=1,mutex=1,starts=1,games=2,frames=5400,seconds=900,cutoff=720,monitor=780)
    assert d['tree'][d['probe_host_config']]==F(p/'host.runtimeconfig.json')
    assert J(p/'host.runtimeconfig.json')['runtimeOptions']['configProperties']['System.Net.DisableIPv6'] is True
    assert d['env']['BAROTRAUMA_MCP_SERVER_URL']=='http://127.0.0.1:39906' and d['env']['MONOMOD_HelperDropPath']==d['root']+'/tmp'
    assert d['env']['TMPDIR']==d['root']+'/tmp/' and d['env']['HOME']==d['root']+'/home'
    return d


def evaluate(d,r):
    e=r['proof']
    local='127.0.0.1:39906'
    host=r.get('parent')
    child=r.get('child')
    denied=lambda name:bool(re.fullmatch(r'SocketException [A-F0-9]{8} AccessDenied (1|13)',e.get(name,'')))
    ep=e.get('connection','').split()
    channels=dict(
        identity=bool(host and child and host!=child and r['ownership'] and e.get('parent','').splitlines()==
                      [d['runtime']['Parent'],f'{host} {child}'] and e.get('peer','').splitlines()==[d['runtime']['Peer'],str(child)]),
        runtime_config=e.get('switches')=='host disable=True IPv4=True IPv6=False',
        files=e.get('inside')=='removed' and e.get('outside','').startswith('UnauthorizedAccessException '),
        dependencies=e.get('mkstemp')=='empty removed closed' and e.get('mutex')=='new owned released reopened released',
        unused_port=e.get('unrelated','').startswith('bind SocketException 80004005 AccessDenied 13 '),
        udp=bool(r.get('udp_owner') and e.get('game','').startswith('bound 0.0.0.0:39904 rcv=131071 snd=131071 blocking=False ioctl=')),
        tcp=bool(r.get('tcp_owner') and e.get('listener')==local and len(ep)==2 and ep[1]==local and
              re.fullmatch(r'127\.0\.0\.1:[0-9]+',ep[0]) and sorted(r.get('tcp_endpoints',[]))==
              sorted([[child,local],[child,local+'->'+ep[0]],[host,ep[0]+'->'+local]]) and
              e.get('http')=='200 nonce matched' and e.get('peerHttp')=='GET /health authenticated reply sent'),
        overlap=r['held'],udp_rx_denied=r['marker'] and denied('rx'),udp_tx_denied=denied('tx'),
        closed=bool(r.get('group_gone') and r['released']==dict.fromkeys(PORTS,True) and r['files_clean'] and r['unchanged']),
        complete=bool(r['before']==dict.fromkeys(PORTS,True) and r['request_count']==1 and r['error'] is None and
                      r.get('exit')==0 and e.get('done')=='child exited' and r.get('sandbox_error') is None))
    return dict(checks=channels,failed=[k for k,v in channels.items() if not v],passed=all(channels.values()))


def verify(p):
    plan=verify_design(p)
    assert J(p/'lock.json')==dict(seal=F(p/'design.json'),profile=F(p/'probe.sb'))
    assert J(p/'decision.json')==evaluate(plan,J(p/'observations.json'))
    return J(p/'decision.json')


def guard(event,args):
    if event.startswith(('socket.','ctypes.','subprocess.','os.spawn','os.exec','os.posix_spawn')) or event in (
        'os.system','os.fork','os.remove','os.rename','os.mkdir','os.rmdir','os.kill','os.killpg','os.link','os.symlink'):
        raise RuntimeError('read only')
    if event=='open' and args[2] & (os.O_CREAT|os.O_TRUNC|os.O_RDWR|os.O_WRONLY):
        raise RuntimeError('no writes')


if __name__=='__main__':
    sys.addaudithook(guard)
    if not __debug__:raise SystemExit('checks required')
    p=Path(__file__).resolve().parent
    result=verify(p)
    print(json.dumps(result))
