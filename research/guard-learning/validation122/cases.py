"""Handwritten protocol records only. No executable, world, strategy or historical row."""
import json
from copy import deepcopy
from intake import SEATS, SIDES, ZERO, Reject, need, eq, pin, sha
from boundary import audit


def sides(b):
    b["sidecars"]={k:[r["data"] for r in b["runtime"] if r["channel"]==k] for k in SIDES}


def pair(empty=False,deadline=True,retain=False):
    ev,rt,jobs=[],[],[]
    b=dict(schema="resident-boundary/1",source="fixture",tracking="six-per-game",pid=1234,
           jobs=jobs,events=ev,runtime=rt)
    game=""
    def event(k,t,w,**d):
        ev.append(dict(pid=1234,kind=k,data=d,tick=t,worlds=w,game=game,wall=len(ev)+1))
    event("boot",0,0)
    event("ready",0,0,elapsed=1.99,clients=0,started=False,steam=False,peer=None,errors=[])
    ids=[31,47,62]
    flags=[]
    for i,game in enumerate(("fixture-A","fixture-B")):
        w=i*450
        c=w+60
        opening="fixture-same"
        geometry="fixture-layout:1:4"
        profile=[dict(role=s) for s in ("h0","h1","other")]
        jobs.append(dict(episode=game,mode="N",opening=opening,geometry=geometry,profile=profile,rooms=[1,1,4],
                         start=dict(mode="sandbox",level_seed=opening,sub_path="fixture"),
                         fixture=dict(layout="fixture-layout")))
        event("load",0,w,seed=opening,sub="fixture",**{"global":w/60})
        event("loaded",0,w,level=opening,sub="fixture-layout",round=0,old=flags)
        event("command",0,c,cmd=f"stage actions {game} N",answer=["DDAACTIONS "+game])
        event("stage",0,c,ids=ids,profile=[dict(q,id=str(v)) for q,v in zip(profile,ids)],
              inactive=sum(flags),round=1,physics=c/60,**{"global":c/60})
        begin=len(rt)
        def emit(k,t,**d):
            rt.append(dict(episode=game,frame=t,ordinal=len(rt)-begin+1,channel=k,data=d))
        emit("starts",0,episode=game,ids=ids[:2],initial=[[0,0,0,n] for n in (1,1,4)])
        choices=[]
        legal=[6,9]
        def fresh(t,seq,call,previous):
            emit("before",t,seat="h0",previous=deepcopy(previous))
            ctx=dict(game=game,opening=opening,geometry=geometry,frame=t,seq=seq,seat="h0",call=seq,origin=1,legal=legal)
            pkt=dict(version="route-descriptor/1",rows=[dict(id=v,values=[0,1,0,.4,.2,1]) for v in legal])
            wire=json.dumps(dict(context=ctx,packet=pkt),separators=(",",":"))
            emit("route_inputs",t,wire=wire,binding=sha(wire.encode()))
            emit("ranks",t,seat="h0",id=31,room=1,frame=t,seq=seq,legal=legal,episode=game,scores=[1,3],
                 original=9,pick=dict(actual=9),previousSeq=seq-1 or None)
            emit("execution",t,seat="h0",seq=seq,origin=1,goal=9,legal=legal)
            emit("return",t,seat="h0",call=call,target=9)
            emit("seek_enter",t,seat="h0",active=seq,origin=1,goal=9)
            for k in ("callback","callback_return","seek_return"):
                emit(k,t,seat="h0",seq=seq,goal=9)
            choices.append((t,dict(n=seq,index=1,count=2,target=9,input=sha(wire.split(',"packet":')[1][:-1].encode()))))
        def ended(seq,start,end,reason):
            rec=dict(episode=game,actor="h0",seq=seq,start=start,end=end,origin=1,target=9,legal=legal,requests=1,
                     previousSeq=seq-1 or None,issued=start,outcome="failed" if reason=="native_deadline" else "completed",
                     reason=reason)
            emit("actions",end,**rec)
            return rec
        if not (i and empty):
            emit("enter",1,seat="h0",origin=1,call=1)
            fresh(1,1,1,None)
            emit("enter",2,seat="h0",origin=1,call=2)
            emit("return",2,seat="h0",call=2,target=9)
            if not deadline:
                prior=ended(1,1,355,"entered")
            emit("enter",361,seat="h0",origin=1,call=3)
            if deadline:
                prior=ended(1,1,361,"native_deadline")
            fresh(361,2,3,prior)
            ended(2,361,380,"entered")
        for t in range(0,391,30):
            for tc,info in choices:
                if t-30<tc<=t:
                    event("choice",tc,c+tc,**info)
            states=[dict(id=v,dead=t==390 and v==62,down=False,captured=False,removed=False,
                         lastattacker=0,hull=4 if v==62 else 1) for v in ids]
            raw=["DDARAID "+" ".join(f"{k}={v}" for k,v in q.items()) for q in states]
            positions=[dict(id=q["id"],dead=q["dead"],down=False,last=0,hull=q["hull"]) for q in states]
            event("sample",t,c+t,raw=raw,positions=positions,round=1+t/60,physics=(c+t)/60,**{"global":(c+t)/60})
        event("endpoint",390,w+450,terminal=True,win=False,decisions=len(choices),states=states,load=3,sim=2)
        event("command",390,w+450,cmd="stage actionend",answer=["DDAACTIONS ended"])
        flags=flags+[False,retain,False,False,False,False]
        event("clear",390,w+450,**dict.fromkeys(ZERO,0),started=False,level=False,peer=None,old=flags,
              pending=5,errors=[],seconds=.2,bytes=1)
        emit("closure",390,episode=game,end=390,sampled=390,lost=False,fallbacks=0,counts={"h0":len(choices),"h1":0})
        emit("senses",390,episode=game,observations=[])
        emit("positions",390,episode=game,positions=[])
    event("done",390,900,worlds=900,dev=False,old=flags)
    sides(b)
    return b


BAD=[
    ("old-callback","runtime-game"), ("foreign-close","payload-game"), ("wrong-seat","callback-binding"),
    ("old-feedback","prior"), ("old-cache","cache-without-live"), ("no-clear","require-clear"),
    ("no-end","require-endpoint"), ("reversed","ordinal"), ("missing-count","residue"),
    ("positive-residue","residue"), ("pid-swap","pid"), ("reused-game","session-id"),
    ("wrong-start","starts-map"), ("no-close","dangling-action"), ("missing-return","order-callback_return"),
    ("late-expiry","overlap"), ("fake-expiry","in-call-expiry"), ("unknown-refs","weak-coverage"),
    ("wrong-seq","execution"), ("wrong-context","context"), ("wrong-choice","event-choice"),
    ("wrong-previous","prior"), ("broken-world","world-clock"), ("stale-ordinal","ordinal"),
    ("counter","closure"), ("lost-sidecar","sidecar")
]


def mutate(name,b):
    tape=b["runtime"]
    ev=b["events"]
    def r(k,i=0,game="fixture-B"):
        return [v for v in tape if v["episode"]==game and v["channel"]==k][i]
    def e(k):
        return next(v for v in ev if v["game"]=="fixture-B" and v["kind"]==k)
    renumber=False
    if name=="old-callback":r("callback")["episode"]="fixture-A"
    if name=="foreign-close":r("actions")["data"]["episode"]="fixture-A"
    if name=="wrong-seat":r("callback")["data"]["seat"]="h1"
    if name=="old-feedback":r("before")["data"]["previous"]=r("actions",1,"fixture-A")["data"]
    if name=="old-cache":
        a=tape.index(r("enter"))
        del tape[a+1:a+5]
        renumber=True
    if name=="no-clear":ev.remove(e("clear"))
    if name=="no-end":ev.remove(e("endpoint"))
    if name=="reversed":
        a=tape.index(r("callback"))
        tape[a],tape[a+1]=tape[a+1],tape[a]
    if name=="missing-count":del e("clear")["data"]["events"]
    if name=="positive-residue":e("clear")["data"]["seats"]=1
    if name=="pid-swap":e("stage")["pid"]+=1
    if name=="reused-game":b["jobs"][1]["episode"]="fixture-A"
    if name=="wrong-start":r("starts")["data"]["ids"].reverse()
    if name in ("no-close","missing-return"):
        tape.remove(r("actions",1) if name=="no-close" else r("callback_return"))
        renumber=True
    if name=="late-expiry":
        a=tape.index(r("actions"))
        tape[a],tape[a+1]=tape[a+1],tape[a]
        renumber=True
    if name=="fake-expiry":r("actions")["data"]["reason"]="entered"
    if name=="unknown-refs":e("clear")["data"]["old"]=[]
    if name=="wrong-seq":r("execution")["data"]["seq"]=2
    if name=="wrong-context":r("route_inputs")["data"]=r("route_inputs",0,"fixture-A")["data"]
    if name=="wrong-choice":e("choice")["data"]["index"]=0
    if name=="wrong-previous":r("before",1)["data"]["previous"]=r("actions",0,"fixture-A")["data"]
    if name=="broken-world":e("choice")["worlds"]+=1
    if name=="stale-ordinal":r("starts")["ordinal"]=27
    if name=="counter":r("closure")["data"]["counts"]["h0"]=1
    if renumber:
        for i,x in enumerate(tape[tape.index(r("starts")):],1):
            x["ordinal"]=i
    sides(b)
    if name=="lost-sidecar":b["sidecars"]["actions"].pop()


def exercise():
    good={}
    for name,opts in (("reuse-deadline",{}),("no-decisions",dict(empty=True)),
                      ("older-delivery",dict(deadline=False)),("reachable-inactive",dict(retain=True))):
        b=pair(**opts)
        y=audit(b,pin(b))
        game=y["games"][-1]
        seat=game["seats"]["h0"]
        need(game["reusedIDs"]==[31,47,62] and game["pendingBefore"]==5 and not game["postEvents"]
             and game["weakAlive"]==(2 if opts.get("retain") else 0),"fixture-output",name)
        need(seat["fresh"]==(0 if opts.get("empty") else 2),"fixture-choice",name)
        if seat["fresh"]:
            a,z=seat["tickets"]
            need(a["previous"] is None and a["delivered"]==[z["before"],361] and z["previous"]==1 and
                 z["delivered"] is None and a["insideEnter"]==opts.get("deadline",True),"fixture-reply",name)
        good[name]=(b,y)
    bad={}
    for name,code in BAD:
        b=pair()
        mutate(name,b)
        h=pin(b)
        try:
            audit(b,h)
        except Reject as ex:
            eq(ex.code,code,"wrong-reason",f"{name} {ex}")
            bad[name]=dict(reason=str(ex),digest=h)
        else:
            need(False,"not-rejected",name)
    need(len(bad)+len(good)<=32,"test-budget")
    return good,bad
