"""No host, sockets or game. Keep all test material synthetic."""
from harness.experience import check,encode,key
from harness.n8_intake import guard,reject
from patrol.n8_session import control
from patrol.n8_live96 import Window
from patrol.n8_window import environment,ROOT,CAP,GAME,PORT,PACK,load
from tests.test_n8_session import test_contract,test_files


def test_scope():
    env=environment()
    check(env['MONOMOD_HelperDropPath']==str(ROOT/'tmp') and env['N8_RESEARCH_OUTPUT']==str(CAP)
          and env['BAROTRAUMA_GAME_DIR']==str(GAME) and env['BAROTRAUMA_MCP_SERVER_URL']==
          f'http://127.0.0.1:{PORT+2}','local settings')
    # No process or MCP call is reachable with an unbound target.
    obj=Window.__new__(Window)
    obj.pid=None
    for name in ['launch_game','reload_mod','start_sub_test','stop_game','connect']:
        reject(lambda: obj.call(name,target='client'))
    jobs=load(PACK/'plan.json')['jobs']
    check([j['seed'] for j in jobs]==[27255,27262] and
          all(j['episode'].startswith('n96-') for j in jobs),'new identities')
    trace=[]
    def bad(i,job):
        trace.append(i)
        return dict(episode=job['episode'],at90=dict(win=None),valid_with_endpoint=0,counts={})
    reject(control,jobs,bad,lambda:trace.append('shutdown'))
    check(trace==[1,'shutdown'],'missing terminal')


if __name__=='__main__':
    guard(True)
    test_contract()
    test_scope()
    print(encode(dict(fixture=test_files(),wrong_episode=True,wrong_actor=True,wrong_outcome=True,
                      bad_clock=True,wrong_target=True,incomplete_stops=True,driver=True,starts=0)).decode())
