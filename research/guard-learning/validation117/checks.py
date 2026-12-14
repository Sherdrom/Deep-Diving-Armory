"""Pure, hand-authored cases; no game, no outcome and no extra models."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from copy import deepcopy
import shadow as s


def example(nets,empty=False,start=204,version=9):
    m=dict(schema=s.VERSION,archive="0"*64,root="fake",journal="A",episode="synthetic-test",
           geometry="hand",opening="test",behavior=version,model=s.MODELS[version],
           state=s.STATES[version],seed=110,start=start,entry="1"*64,
           files=dict.fromkeys(("events","runtime","route_inputs","ranks"),"2"*64))
    game=m["episode"]
    ev=[]
    raw=[]
    def event(kind,d,t=0):
        ev.append(dict(kind=kind,tick=t,data=d,pid=42,game="" if kind in ("boot","binding") else game))
    def put(channel,data,t=0):
        raw.append(dict(episode=game,channel=channel,ordinal=len(raw)+1,frame=t,data=data))
    ids=[101,303,407]
    event("boot",dict(entry=m["entry"]))
    event("binding",dict(episode=game,cursor=start,policy=m["model"],state=m["state"]))
    event("load",dict(seed="test"))
    event("stage",dict(ids=ids))
    event("life_start",dict(ids=ids,episode=game))
    put("starts",dict(episode=game,ids=ids[:2]))
    x=[0.,1.,0.,.5,.25,.6]
    y=[1.,0.,0.,1.,0.,.4]
    slots=[] if empty else [(0,[],[],1,1),(1,[x],[True],1,1),
                             (0,[x,x],[True,True],2,1),(1,[x,y,x],[True,False,True],2,2)]
    for i,(a,xs,mask,call,seq) in enumerate(slots):
        k=len(xs)
        t=i+1
        seat="h"+str(a)
        legal=[10,7,9][:k]
        ctx=dict(game=game,opening="test",geometry="hand",frame=t,seat=seat,call=call,
                 seq=seq,origin=3,legal=legal)
        packet=dict(version="route-descriptor/1",rows=[dict(id=j,values=row) for j,row in zip(legal,xs)])
        wire=s.encode(dict(context=ctx,packet=packet)).decode()
        ticket=dict(game=game,seat=seat,seq=seq,frame=t,call=call,binding=s.sha(wire.encode()))
        counter=start+i
        u=s.uniform(counter)
        # All enabled rows in each fixture are identical; probabilities known analytically.
        scores=s.forward(nets[version],xs,mask)[0]
        p=[float(on)/sum(mask) for on in mask]
        idx=-1 if k==0 else 0 if k==1 or u<.5 else k-1
        best=0 if k else -1
        goal=legal[idx] if k else 0
        prob=p[idx] if k else 0
        event("life_request",dict(slot=a,id=ids[a],seq=seq),t)
        event("neural",dict(policy=m["model"],ticket=ticket,counter=counter,draw=u,index=idx,
            legacy=best,maskHash=s.sha(s.encode(mask)),target=goal,probability=prob,
            evaluation=dict(scores=scores,probabilities=p,index=idx,probability=prob,greedy=best)),t)
        event("choice",dict(n=i+1,ticket=ticket,index=idx,count=k,target=goal,nIndex=best,
              original=10 if k else 0,policy=m["model"]),t)
        outer=call+int(a==1 and seq==2)
        put("enter",dict(call=outer,origin=3,seat=seat),t)
        put("before",dict(seat=seat,previous=None),t)
        put("route_inputs",dict(wire=wire,binding=ticket["binding"],mask=mask),t)
        put("ranks",dict(episode=game,seat=seat,seq=seq,frame=t,id=ids[a],room=3,
              legal=legal,scores=[1.]*k,original=10 if k else 0,pick=dict(actual=goal,status="external")),t)
        if k:
            put("execution",dict(seat=seat,seq=seq,origin=3,goal=goal,legal=legal),t)
        put("return",dict(seat=seat,call=outer,target=goal or None),t)
        if i==1:
            put("enter",dict(call=2,seat=seat,origin=3),t)
            put("return",dict(seat=seat,call=2,target=goal),t)
            put("callback",dict(seat=seat,seq=seq,goal=goal),t)
            put("callback_return",dict(seat=seat,seq=seq,goal=goal),t)
            put("seek_return",dict(seat=seat,seq=seq,goal=goal),t)
    for tag in ("closure","senses","positions"):
        put(tag,dict(episode=game),8)
    event("done",dict(policy=m["model"],cursor=start+len(slots)),8)
    env={k:[x["data"] for x in raw if x["channel"]==k] for k in ("route_inputs","ranks")}
    return m,dict(env,events=ev,runtime=raw)


def cases():
    result=[]
    nets=s.models(s.LIB)
    def ok(case,passed):
        s.need(passed,"positive:"+case)
        result.append(dict(name=case,passed=True))
    m,b=example(nets)
    r=s.compare(m,b,nets)
    ok("204/global-clock",r["next"]==208 and r["cache"]["cached"]==1)
    ok("empty-forced-masked",[(x["k"],x["counter"]) for x in r["rows"]]==[(0,204),(1,205),(2,206),(2,207)])
    ok("tie",r["rows"][2]["child"]["greedy"]==0 and r["summary"]["all"]["common"]==0)
    ok("first-strict",s.select([.5,.5],.5)==1 and s.select([0.,.5,.5],0.)==1)
    empty=s.compare(*example(nets,empty=True),nets)
    ok("zero-requests",empty["next"]==204 and empty["summary"]["all"]["common"] is None)
    other=s.compare(*example(nets,start=395,version=8),nets)
    ok("variable-start",other["start"]==395 and other["next"]==399)
    ok("ordered-intersection",s.overlap([.25,.5,.25],[.5,.5,0])==.5)
    ok("permutation",s.overlap([.25,.25,.5],[.5,0,.5])==.25)
    def bad(name,reason,fn):
        plan,copy=deepcopy((m,b))
        fn(plan,copy)
        try:
            s.compare(plan,copy,nets)
        except ValueError as err:
            s.need(str(err).startswith(reason),f"reason:{name}:{err}")
            result.append(dict(name=name,blocked=str(err)))
        else:
            raise ValueError("not blocked:"+name)
    def evt(env,k):
        return [x["data"] for x in env["events"] if x["kind"]==k][2]
    bad("wrong-step","manifest-model",lambda p,x:p.update(model=s.MODELS[8]))
    bad("synthetic-step-nine","manifest-model",lambda p,x:p.update(state="0"*64))
    bad("wrong-counter","clock:",lambda p,x:evt(x,"neural").update(counter=205))
    bad("wrong-draw","clock:",lambda p,x:evt(x,"neural").update(draw=.01))
    bad("wrong-model","policy-mask:",lambda p,x:evt(x,"neural").update(policy=s.MODELS[8]))
    bad("wrong-seat","actor:",lambda p,x:evt(x,"life_request").update(slot=1))
    bad("wrong-wire","wire:",lambda p,x:x["route_inputs"][2].update(binding="0"*64))
    bad("wrong-order","rank:",lambda p,x:x["ranks"][2].update(legal=[7,10]))
    bad("wrong-probability","probabilities:",lambda p,x:evt(x,"neural")["evaluation"].update(probabilities=[.4,.6]))
    bad("wrong-mask","policy-mask:",lambda p,x:evt(x,"neural").update(maskHash="0"*64))
    bad("bad-receipt","consumption",lambda p,x:evt(x,"choice").update(index=-1))
    bad("missing-row","route_inputs-copy",lambda p,x:x["route_inputs"].pop())
    s.need(len(result)==20,"budget")
    return result


if __name__=="__main__":
    sys.stdout.buffer.write(s.encode(cases())+b"\n")

