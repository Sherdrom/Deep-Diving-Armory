"""File-only preflight. The R93 fixtures stay synthetic. No host tools or process start."""
from harness import n8_intake as a
from harness.experience import check,key,encode
from patrol.n8_copy import PREV
from patrol.n8_session import control,identity
import json


def test_files():
    base=PREV/'development'
    raw=a.lines(base/'runtime.jsonl')
    receipts=[]
    jobs=[]
    for g,j in zip(a.load(base/'registration.json'),a.load(base/'judges.json')):
        rows=[x for x in raw if x['episode']==g['game']]
        tape,report=a.audit(g,rows,j,a.r93.episode)
        check(tape==list(a.r93.stream([g,*rows,j])) and g['source']=='synthetic','fixture')
        a.reject(a.audit,g,rows,j,a.native_receiver())
        receipts.append(report)
        jobs.append(dict(episode=g['game']))
    check([x['valid_with_endpoint'] for x in receipts]==[4,0],'fixture flow')
    def path(fail):
        trace=[]
        def one(i,job):
            trace.append(i)
            return dict(receipts[i-1],episode='wrong') if fail else receipts[i-1]
        args=(jobs,one,lambda:trace.append('close'))
        if fail: a.reject(control,*args)
        else: control(*args)
        return trace
    check(path(True)==[1,'close'] and path(False)==[1,2,'close'],'stop before second dispatch')
    return dict(source='synthetic',receipts=[key(v) for v in receipts],failure=[1,'close'],normal=[1,2,'close'])


def test_contract():
    # Handwritten controller-only identifiers, never published or applied to a game.
    job=dict(episode='unit-94',seed=1,mode='N',tier=8,fixture=dict(home=8,target=10),geometry='unit',
             build='fixture',profile=[])
    actors=[dict(team=str(i==2 and 1 or 0),id=str(x)) for i,x in enumerate([5,2,4])]
    g=identity(job,17,actors)
    check(g['hunters']==[2,5] and g['entrant']==4,'actor identity')
    polls=[]
    for t in (0,30):
        states={str(i):dict(dead=False,down=i==4 and t==30,hull=10 if i==4 else 8,
                          lastattacker=5 if i==4 and t else 0) for i in [2,5,4]}
        polls.append(dict(episode='unit-94',ticks=t,states=states,pid=17,seconds=t/60))
    j=dict(episode='unit-94',hunters=[2,5],entrant=4,at90=dict(final=states,ticks=30,win=True))
    r=dict(registration=key(g),source=a.JUDGE,pid=17,profile=[],episode='unit-94',mode='N',build='fixture',
           verified=True,seed=1,actors=[2,5],polls=key(polls),judge=j,frames=30,fixture=job['fixture'])
    check(a.judge(g,job,r,polls)['judge']==j,'at90 binding')
    a.reject(a.judge,g,job,dict(r,episode='other'),polls)
    a.reject(a.judge,g,job,dict(r,judge=dict(j,at90=dict(j['at90'],win=False))),polls)
    a.reject(a.judge,g,job,dict(r,judge=dict(j,entrant=5)),polls)
    a.reject(a.judge,g,job,r,polls[1:])
    a.reject(a.bound,dict(g,source='synthetic'),job,17)
    a.reject(a.bound,g,job,19)


if __name__=='__main__':
    a.guard(True)
    test_contract()
    print(json.dumps(test_files(),sort_keys=True))
