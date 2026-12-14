"""Handwritten rows only. No calls to a trainer or game code."""
from sources import raw, sha, Fault, need, EPS, check_token, check_result, require_rows, parent


def examples(reader):
    x=[1.,1.,1.,.5,1.,.4]
    y=[0.,.2,.7,.25,.5,.6]
    z=[1.,.2,1.,.5,1.,.4]
    tiny=[1.,.9999999999999999,1.,.5,1.,.4]
    m=dict(schema='ordered-six-residual/1',base=[1,0,0,4,1,.5],theta=[.03]*56+[.1]*8,
           parent='a'*64,step=3)
    flat=dict(m,theta=[.03]*56+[0.]*8)
    state=dict(schema='six-checkpoint/1',policy=sha(raw(m)),previous='b'*64,model=m,seed=110,cursor=12,step=3)
    tests=[
     ('repeat',m,[x,y,x],[True]*3,[[0,2],[1]],[]),
     ('reordered',m,[y,x,x],[True]*3,[[0],[1,2]],[]),
     ('single_class',m,[x,x,x],[True]*3,[[0,1,2]],[]),
     ('equal_score',flat,[x,z],[True]*2,[[0],[1]],[[0,1]]),
     ('masked_repeat',m,[x,x,y],[True,False,True],[[0],[2]],[]),
     ('single_legal',m,[y,x],[False,True],[[1]],[]),
     ('not_rounded',flat,[tiny,x],[True]*2,[[0],[1]],[[0,1]]),
     ('integer_double',m,[x,[1,1,1,.5,1,.4]],[True]*2,[[0,1]],[]),
     ('two_groups',m,[x,x,y,y],[True]*4,[[0,1],[2,3]],[])]
    ok={}
    for label,model,rows,mask,groups,ties in tests:
        r=reader.forward(model,rows,mask,.03)
        info=reader.classify(rows,mask,r,r)
        need(info['groups']==groups and info['sameScoreOtherInput']==ties,label)
        need(len(r['gradients'])==info['K'] and all(len(v)==64 for v in r['gradients']),label)
        need(all(b or p==0 for b,p in zip(mask,r['probabilities'])) and mask[r['index']],label)
        if len(groups)==1:
            need(info['gradFlag']=='zero' and abs(info['mass']-int(len(groups[0])>1))<EPS,label)
        if label=='repeat':
            need(info['gradFlag']=='nonzero' and info['classSize']==2,label)
        ok[label]=[info,r]
    need(abs(ok['repeat'][0]['mass']-ok['reordered'][0]['mass'])<EPS,'permutation')
    token=dict(game='toy',seat='h0',seq=1,frame=8,binding='a'*64)
    a=dict(ticket=token,policy='b'*64,counter=12,maskHash=sha(raw([True]*2).rstrip()))
    def check(answer):
        check_token(answer,token,'b'*64,12,[True]*2)
    check(a)
    prior=('a'*64,'b'*64)
    parent(m,state,prior,3,12)
    pred=ok['repeat'][1]
    ev=dict(pred,probability=pred['probabilities'][pred['index']])
    refuse=[
      ('mask_short','mask',lambda:require_rows([x,y],[True])),
      ('mask_type','mask',lambda:require_rows([x],[1])),
      ('all_hidden','mask',lambda:require_rows([x],[False])),
      ('missing_column','six columns',lambda:require_rows([x[:-1]],[True])),
      ('bad_value','six columns',lambda:require_rows([x[:3]+[.3]+x[4:]],[True])),
      ('parent','wrong parent',lambda:parent(dict(m,parent='c'*64),state,prior,3,12)),
      ('parent_state','wrong parent',lambda:parent(m,dict(state,previous='d'*64),prior,3,12)),
      ('wrong_seat','wrong ticket',lambda:check(dict(a,ticket=dict(token,seat='h1')))),
      ('wrong_wire','wrong ticket',lambda:check(dict(a,ticket=dict(token,binding='c'*64)))),
      ('wrong_game','wrong ticket',lambda:check(dict(a,ticket=dict(token,game='foreign')))),
      ('policy','wrong policy',lambda:check(dict(a,policy='c'*64))),
      ('counter','wrong counter',lambda:check(dict(a,counter=13))),
      ('mask_hash','mask hash',lambda:check(dict(a,maskHash='d'*64))),
      ('wrong_pick','draw result',lambda:check_result(pred,ev,1,12)),
      ('wrong_p','forward mismatch',lambda:check_result(pred,dict(ev,probabilities=[.4,.3,.3]),0,12))]
    bad={}
    for label,reason,test in refuse:
        try:
            test()
        except Fault as e:
            need(e.args[0]==reason,'unexpected reason',label,e.args)
            bad[label]=reason
        else:
            raise Fault('not rejected',label)
    need(len(ok)+len(bad)<=24,'fixture budget')
    return dict(positive=ok,rejections=bad)
