"""Handwritten, non-engine tapes. Tests never derive data from the batch."""
from copy import deepcopy
import json
import boundary
from origin import SEATS,SIDES,check,eq,sha,pin,Difference


def tables(b):
    b["side"]={k:[deepcopy(r["data"]) for r in b["runtime"] if r["channel"]==k] for k in SIDES}
    return b


def pair(quiet=False,expiry=True,retain=True):
    ids=[31,47,62]
    tape=[]
    stream=[]
    jobs=[]
    old=[]
    g=""
    def event(kind,**data):
        tape.append(dict(kind=kind,wall=(len(tape)+1)/100,game=g,pid=1234,worlds=w+t,tick=t,data=deepcopy(data)))
    t=w=0
    event("boot")
    event("ready",elapsed=.02,peer=None,started=False,steam=False,clients=0,errors=[])
    for idx,g in enumerate(("toy-A","toy-B")):
        j=dict(episode=g,opening="demo",geometry="demo:1:3",mode="N",lifeRule="n8-single-life/1",
               start={"sub_path":"fixture"},fixture={"layout":"demo"},
               profile=[{"role":x} for x in ("h0","h1","other")],rooms=[1,1,3])
        jobs.append(j)
        t=0
        w=240*idx
        event("binding",episode=g,index=idx,deployment=pin(j),source="native-route-v6",authorized=False,cursor=0)
        event("load",seed="demo",sub="fixture",**{"global":w/60})
        event("loaded",level="demo",sub="demo",round=0,old=old)
        w+=180
        event("command",cmd="stage actions "+g+" N",answer=["DDAACTIONS "+g])
        event("graph",ids=[1,2,3],links=[[1,2],[0,2],[0,1]])
        event("stage",ids=ids,profile=[dict(p,id=str(i)) for p,i in zip(j["profile"],ids)],
              inactive=sum(old),round=3,physics=w/60,**{"global":w/60})
        begin=len(stream)
        fresh=[0,0]
        calls=[0,0]
        prev=[None,None]

        def emit(channel,**data):
            stream.append(dict(channel=channel,episode=g,ordinal=len(stream)-begin+1,frame=t,data=deepcopy(data)))

        def close(i,expired=False):
            seq=fresh[i]
            row=dict(episode=g,actor=SEATS[i],seq=seq,start=(31 if seq==2 else 2-i),end=t,
                     issued=(31 if seq==2 else 2-i),origin=1,target=3,legal=[2,3],requests=seq,
                     previousSeq=1 if seq==2 else None,reason="native_deadline" if expired else "entered",
                     outcome="failed" if expired else "completed")
            emit("actions",**row)
            prev[i]=row

        def seek(i):
            emit("seek_enter",seat=SEATS[i],active=fresh[i],goal=3)
            for k in ("callback","callback_return","seek_return"):
                emit(k,seat=SEATS[i],seq=fresh[i],goal=3)

        def enter(i,cached=False,expired=False):
            calls[i]+=1
            s=SEATS[i]
            emit("enter",seat=s,call=calls[i],origin=1)
            if not cached:
                if expired:
                    close(i,True)
                emit("before",seat=s,previous=prev[i])
                fresh[i]+=1
                a=fresh[i]
                ticket=dict(game=g,seat=s,frame=t,call=a,seq=a)
                context=dict(ticket,origin=1,legal=[2,3],geometry=j["geometry"],opening="demo")
                packet=dict(version="route-descriptor/1",rows=[dict(id=u,values=[1,1,1,1,1,.4]) for u in (2,3)])
                wire=json.dumps(dict(context=context,packet=packet),separators=(",",":"))
                ticket.update(binding=sha(wire.encode()))
                event("life_request",slot=i,id=ids[i],seq=a)
                event("proposal",ticket=ticket,mask=[True,True],sample=None)
                event("choice",ticket=ticket,n=sum(fresh),source="native-route-v6",index=1,nIndex=1,target=3,original=3)
                emit("route_inputs",wire=wire,binding=ticket["binding"])
                emit("ranks",episode=g,seat=s,seq=a,id=ids[i],frame=t,room=1,legal=[2,3],scores=[2,3],
                     original=3,pick={"actual":3,"status":"peer"},previousSeq=1 if a==2 else None)
                emit("execution",seat=s,seq=a,origin=1,goal=3,legal=[2,3])
            emit("return",seat=s,call=calls[i],target=3)
            if not cached:
                seek(i)

        emit("starts",episode=g,ids=ids[:2],initial=[[0,0,0,u,1] for u in j["rooms"]])
        key=dict(id=47,slot=1,tick=12)
        for t in range(61):
            if not (idx and quiet):
                if t==1:enter(1)
                if t==2:enter(0)
                if t==4:enter(0,True)
                if t==6:close(1)
                if t==30 and not expiry:close(0)
                if t==31:enter(0,expired=expiry)
                if t==49:seek(0)
                if t==52:close(0)
            if idx and t==12:
                event("life_end",key=key,same=True,cause=None,killer=None,
                      state=dict(id=47,dead=True,down=False,captured=False,hull=1,lastattacker=62))
            event("eligibility",declared=True,sandbox=True,clients=0,member=False,manager=True,
                  bots="Normal",mode="outside-crew")
            if t==0:
                event("life_start",episode=g,ids=ids,mode="outside-crew",rule=j["lifeRule"])
            if idx and t==44:event("life_removed",key=key)
            refs=[key] if idx and t>=12 else []
            pos=[dict(id=v,hull=j["rooms"][i],x=0,y=0) for i,v in enumerate(ids) if not (refs and i==1)]
            event("life_motion",positions=pos,refs=refs)
            if t%30==0:
                live=[]
                raw=[]
                cells=[]
                for v in pos:
                    hit=t==60 and v["id"]==62
                    state=dict(id=v["id"],dead=False,down=hit,captured=False,lastattacker=31 if hit else 0,hull=v["hull"])
                    raw.append("DDARAID "+" ".join(f"{k}={a}" for k,a in state.items())+" removed=False entrantVitalityLoss=0.000")
                    cells.append(dict(position=v,state=state,loss="0.000",removed=False))
                    live.append(state)
                event("life_sample",positions=cells,refs=refs,raw=raw,bodies=1,round=3+t/60,physics=(w+t)/60,
                      **{"global":(w+t)/60})
        event("life_endpoint",terminal=True,win=True,decisions=sum(fresh),states=live,refs=refs,load=1,sim=1)
        pre=dict.fromkeys(boundary.COUNTS,0)
        pre.update(session=1,world=1,actors=3,life=1,subscribed=3)
        nums=[t,t,0,len(stream)-begin+3,fresh[0]]+fresh+calls
        event("before_clear",counts=pre,table=dict(boundary.TABLE,n=[2,0,0],bindings=[True]*3,counters=nums),
              mem=dict(rss=100,heap=50,gen2=0))
        event("command",cmd="stage actionend",answer=["DDAACTIONS ended"])
        emit("closure",episode=g,end=t,sampled=t,counts=dict(zip(SEATS,fresh)),lost=False,fallbacks=0)
        emit("senses",episode=g,observations=[])
        emit("positions",episode=g,positions=[])
        event("drained",**dict(boundary.TABLE,bindings=[True]*3,counters=nums))
        event("scratch")
        empty=dict.fromkeys(boundary.COUNTS,0)
        event("unloaded",pending=dict(empty,events=4),unsubscribed=0)
        clean=dict(counts=empty,table=boundary.TABLE,**{"global":(w+t)/60})
        event("isolated",**clean)
        event("clear_check",**clean)
        old+= [False,retain,False,False,False,False]
        event("clear",old=old,seconds=.3,mem=dict(rss=100,heap=50,gen2=2))
        event("scan",paths={},roots=1,nodes=2)
        event("round_end",index=idx,episode=g,requests=sum(fresh),cursor=0,updates=0,authorized=False)
        event("ack",index=idx,seconds=.01)
        phase="final" if idx else "between"
        event(phase+"_check",**clean)
        event(phase,old=old,seconds=1.1,mem=dict(rss=100,heap=50,gen2=4))
    event("done",worlds=w+t,requests=sum(fresh),updates=0,authorized=False)
    return tables(dict(pid=1234,scope="handwritten",jobs=jobs,events=tape,runtime=stream))


def manual():
    runs=[]
    for name,kw in (("same-numbers",{}),("quiet-second",dict(quiet=True)),
                    ("between-calls",dict(expiry=False)),("all-collected",dict(retain=False))):
        b=pair(**kw)
        a=boundary.inspect(b,pin(b))
        x=a["games"][1]
        h=x["ledger"]["h0"]
        check(x["overlap"]==[31,47,62] and x["life"]["motionRefs"]==[0,49,0] and
              x["life"]["ends"][0]["refsFromRemoval"]==17 and
              h["fresh"]==(0 if kw.get("quiet") else 2) and
              len(h["deadlineRows"])==int(not kw.get("quiet") and kw.get("expiry",True)) and
              a["retained"]==kw.get("retain",True),"fixture-answer",name)
        runs.append(dict(name=name,tape=b,report=a))
    return runs


def errors(base):
    # Rebind the enclosing digest and mirrors for every semantic mutation.
    results=[]
    for name,why in [
        ("same-epoch","job-pair"),("wrong-deployment","bound"),("wrong-PID","pid"),
        ("game","journal-game"),("payload","payload-game"),("callback","callback"),
        ("stale-first","prior"),("old-twin","prior"),("old-cache","stale-cache"),
        ("switch-seat","action-join"),("expiry-reason","expiry"),("duplicate-index","ordinal"),
        ("anticipate","death-key"),("missing-death","motion-refs"),("same-id-substitution","death-identity"),
        ("down-only","death-identity"),("new-after-death","post-death-request"),("call-after-death","late-call"),
        ("broken-removal","unproven-removal"),("revive","motion-id"),("poll-gap","poll-refs"),
        ("missing-end","phases"),("missing-clear","phases"),("left-subscription","subscription"),
        ("left-event","active-table"),("old-handle","bridge"),("hide-weak","weak-width"),("lost-row","sidecar")]:
        b=deepcopy(base)
        e=b["events"]
        r=b["runtime"]
        def ev(k,t=None):
            return next(x for x in e if x["game"]=="toy-B" and x["kind"]==k and (t is None or x["tick"]==t))

        def row(k,t=None,g="toy-B"):
            return next(x for x in r if x["episode"]==g and x["channel"]==k and (t is None or x["frame"]==t))
        if name=="same-epoch":b["jobs"][1]["episode"]="toy-A"
        if name=="wrong-deployment":ev("binding")["data"]["deployment"]=pin(b["jobs"][0])
        if name=="wrong-PID":ev("life_removed")["pid"]=1111
        if name=="game":row("callback")["episode"]="toy-A"
        if name=="payload":row("actions")["data"]["episode"]="toy-A"
        if name=="callback":row("callback")["data"]["seat"]="h0"
        if name in ("stale-first","old-twin"):
            row("before",2 if name=="stale-first" else 31)["data"]["previous"]=deepcopy(row("actions",31,"toy-A")["data"])
        if name=="old-cache":row("before")["channel"]="return"
        if name=="switch-seat":row("actions",31,"toy-A")["data"]["actor"]="h1"
        if name=="expiry-reason":row("actions",31)["data"]["reason"]="retry"
        if name=="duplicate-index":row("execution")["ordinal"]-=1
        if name=="anticipate":ev("life_end")["data"]["key"]["tick"]-=1
        if name=="missing-death":e.remove(ev("life_end"))
        if name=="same-id-substitution":ev("life_end")["data"]["same"]=False
        if name=="down-only":ev("life_end")["data"]["state"].update(dead=False,down=True)
        if name=="new-after-death":ev("life_request",31)["data"].update(slot=1,id=47)
        if name=="call-after-death":row("callback",49)["data"]["seat"]="h1"
        if name=="broken-removal":ev("life_removed")["data"]["key"]["tick"]=44
        if name=="revive":ev("life_motion",45)["data"]["positions"][0]["id"]=47
        if name=="poll-gap":ev("life_sample",30)["data"]["refs"]=[]
        if name=="missing-end":e.remove(ev("life_endpoint"))
        if name=="missing-clear":e.remove(ev("clear_check"))
        if name=="left-subscription":ev("unloaded")["data"]["unsubscribed"]=1
        if name=="left-event":ev("final_check")["data"]["counts"]["events"]=1
        if name=="old-handle":ev("isolated")["data"]["table"]["bindings"][1]=True
        if name=="hide-weak":ev("loaded")["data"]["old"].pop()
        tables(b)
        if name=="lost-row":b["side"]["actions"].pop()
        digest=pin(b)
        try:
            boundary.inspect(b,digest)
        except Difference as exc:
            eq(exc.code,why,"wrong-rejection",name+" "+str(exc))
            results.append(dict(name=name,reason=str(exc),binding=digest))
        else:
            raise AssertionError("false acceptance: "+name)
    return results
