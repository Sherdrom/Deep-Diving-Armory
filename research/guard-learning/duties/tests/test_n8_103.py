"""No native process, network or file writes. Test only messages and process fakes."""
import json
import sys
from pathlib import Path
from unittest.mock import Mock,patch
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from patrol import n8_native_edge as edge, n8_guard103 as supervisor
from patrol import n8_controller as core
from harness.experience import check,key
from tests.test_n8_controller import isolate,Edge,plan
from tests.check_n8_channels import guard

def reject(f,reason):
    try:f()
    except ValueError as ex:
        check(str(ex)==reason,'wrong cause')
        return reason
    raise AssertionError('admitted')


def run():
    isolate()
    d=plan()
    c=core.Window(d,Edge())
    # Waiting calls are subjected to Window.call(), including target and episode.
    c.open()
    a=edge.Native(d)
    a.pid=44
    a.launch_time=a.now()
    a.owner=c.edge.owner
    a.log=c.edge.log
    received=[]
    def transport(m,p):
        check(m=='tools/call' and p['arguments']==dict(target='server'),'framing')
        received.append(p['name'])
        return dict(content=[dict(text=json.dumps(dict(online=True,running=True,pids=[44],buildApprovalForm=False,
             health=dict(pid=44,inRound=True,clientCount=0,alive=True,screen="GameScreen",
                          isMultiplayer=True,connected=True,connecting=False,localCharacterId=None,
                          mainMenu=False,pendingLogs=0,seq=2))))])
    a.request=transport
    c.edge=a
    c.phase='setup'
    c.job=d['jobs'][0]
    errors=[reject(lambda:c.request('game_status',target='client'),'target'),
        reject(lambda:c.call('game_status',episode='other'),'episode'),
        reject(lambda:a.rpc('game_status',target='client'),'server transport')]
    check(not received,'guard bypass')
    a.job=c.job
    a.business_start=a.now()
    a.transfer=dict(job=key(c.job),time=a.now(),count=0,episode=c.job['episode'],owner=a.owner(),seen=False,isolation='mock')
    with patch.object(edge,'log') as sink, patch.object(a,'check_transfer') as check_owner:
        a.wait_round(44,True,lambda:c.request('game_status').get('health'))
        check(check_owner.call_count>=2 and a.transfer is None,'round boundary')
        check(received==['game_status'] and sink.call_count==1,'status callback')
    a.request=lambda m,p:dict(isError=True,content=[])
    errors.append(reject(lambda:a.rpc('game_status',target='server'),'rpc game_status'))
    line='DDARAID id=81 removed=False dead=False down=True lastattacker=2 hull=3'
    check(edge.state_reply(line,[81])['81']['lastattacker']==2,'raidstate')
    errors.append(reject(lambda:edge.state_reply(line+'\n'+line,[81]),'state fields'))
    # Synthetic, never written into the native channel.
    fixture=json.loads(Path(sys.argv[1]).read_bytes())
    fake=Edge(fixture)
    reports=core.run(d,fake)
    for j,packet in zip(d['jobs'],fake.packets):
        check(core.review(d,j,44,packet)['episode']==j['episode'],'receipt')
        errors.append(reject(lambda:core.review(d,j,44,dict(packet,job=key('wrong'))),'registration'))
    # First stdio request may fail before Window.host is assigned.
    proc=Mock(pid=902)
    proc.stdin.closed=False
    proc.poll.return_value=0
    a.proc=proc
    check(a.reap(None) and proc.stdin.close.call_count==1 and proc.wait.call_count==1,'partial host')
    proc.returncode=None
    with patch.object(supervisor,'gone',side_effect=[False,True,True,True]),\
         patch.object(supervisor.ch,'owned',return_value=True),patch.object(supervisor.os,'killpg') as signal,\
         patch.object(supervisor.time,'sleep'):
        supervisor.drain(proc)
        signal.assert_called_once_with(proc.pid,supervisor.signal.SIGTERM)
    return dict(kind='OFFLINE_ONLY',negative=errors,transport=received,
                receipts=[x['valid_with_endpoint'] for x in reports],early_reap=True,monitor=True)


if __name__=='__main__':print(json.dumps(run(),sort_keys=True))
