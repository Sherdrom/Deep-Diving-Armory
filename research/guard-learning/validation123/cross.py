"""Inverse indexes by actor, closure and round. Does not invoke the forward reader."""
from collections import defaultdict
from origin import fields,check,eq,pin,sha,parse,SEATS,SIDES


def reverse_life(E,kinds,ids):
    dead={}
    gone={}
    def data(n):
        return E[n]["data"]
    for n in kinds["life_end"]:
        d=data(n)
        slot=ids.index(d["state"]["id"])
        t=E[n]["tick"]
        check(slot not in dead and d["same"] and d["state"]["dead"] is True,"death-event",n)
        eq(d["key"],dict(slot=slot,id=ids[slot],tick=t),"event-ref",n)
        dead[slot]=(t,n,d["key"])
    for n in kinds["life_removed"]:
        slot=ids.index(data(n)["key"]["id"])
        check(slot not in gone and slot in dead and dead[slot][1]<n and data(n)["key"]==dead[slot][2],
              "removal-key",n)
        gone[slot]=(E[n]["tick"],n)
    M={E[n]["tick"]:n for n in kinds["life_motion"]}
    P={E[n]["tick"]:n for n in kinds["life_sample"]}
    endpoint,=kinds["life_endpoint"]
    last=E[endpoint]["tick"]
    for k,step in (("eligibility",1),("life_sample",30),("life_motion",1)):
        eq([E[n]["tick"] for n in kinds[k]],list(range(0,last+1,step)),"time-grid",k)
    for n in kinds["eligibility"]:
        fields(data(n),"single",n,declared=True,sandbox=True,clients=0,member=False)
    check(last in P and P[last]<endpoint,"end-grid")
    lengths=[[],[]]
    lost=[[],[]]
    for z,tab in enumerate((M,P)):
        for i,a in enumerate(ids):
            gone_at=dead[i][0] if i in dead else last+1
            alive_rows=[]
            missing_rows=[]
            for t,n in reversed(list(tab.items())):
                group=data(n)
                cells=[(p["state"] if z else p)["id"] for p in group["positions"]]
                refs=[r for r in group["refs"] if r["slot"]==i]
                if t>=gone_at:
                    check(a not in cells and n>dead[i][1] and refs==[dead[i][2]],"dead-span",n)
                    missing_rows.append(n)
                else:
                    check(not refs and cells.count(a)==1,"actor-span",n)
                    alive_rows.append(n)
                check(len(group["refs"])+len(cells)==3,"roster-sum",n)
            lengths[z].append(len(alive_rows))
            lost[z].append(len(missing_rows))
    ends=[]
    for i,(t,n,key) in sorted(dead.items()):
        u,r=gone.get(i,(None,None))
        check(M[t-1]<n<M[t] and (u is None or M[u-1]<r<M[u]),"death-clock",n)
        ends.append(dict(key=key,death=n,lastLiveMotion=M[t-1],firstRef=M[t],lastLivePoll=P[max(x for x in P if x<t)],
                         firstRefPoll=P[min(x for x in P if x>=t)],removed=r,removedFrame=u,
                         delay=None if u is None else u-t,
                         removalBoundary=[] if u is None else [M.get(u+d) for d in (-1,0,1)],
                         refsBeforeRemoval=sum(1 for x in M if x>=t and (u is None or x<u)),
                         refsFromRemoval=sum(1 for x in M if u is not None and x>=u)))
    down=[0]*3
    stopping=[]
    for t,n in P.items():
        rows={}
        for line in data(n)["raw"]:
            kv=dict(w.split("=",1) for w in line.split()[1:])
            i=ids.index(int(kv["id"]))
            check(i not in rows and kv["dead"]=="False" and kv["removed"]=="False","raw-roster",n)
            rows[i]=kv["down"]=="True",int(kv["lastattacker"])
            down[i]+=int(rows[i][0])
        absent={i for i in dead if dead[i][0]<=t}
        eq(sorted(rows),sorted({0,1,2}-absent),"poll-active",n)
        if 2 in absent:
            out,by=True,data(dead[2][1])["state"]["lastattacker"]
        else:
            out,by=rows[2]
        hit=out and by in ids[:2]
        if hit or 2 in absent or {0,1}<=absent or t==5400:
            stopping.append((t,hit))
    check(len(stopping)==1 and stopping[0][0]==last,"earlier-stop",endpoint)
    flag=stopping[0][1]
    fields(data(endpoint),"end-check",endpoint,terminal=True,win=flag,refs=data(P[last])["refs"],
           states=[s["state"] for s in data(P[last])["positions"]])
    return dict(end=last,endpoint=endpoint,terminalFlag=flag,finalPoll=P[last],polls=len(P),
                eligibility=len(kinds["eligibility"]),frames=len(M),motionDirect=lengths[0],motionRefs=lost[0],
                rawDirect=lengths[1],rawRefs=lost[1],downOnly=down,ends=ends,requests=kinds["life_request"])


def by_close(R,E,kinds,ids,game,proof):
    buckets=defaultdict(list)
    def d(n):
        return R[n]["data"]
    def tick(n):
        return R[n]["frame"]
    for ordinal,(n,r) in enumerate(R.items(),1):
        check(ordinal==r["ordinal"] and 0<=tick(n)<=proof["end"],"journal-clock",n)
        buckets[r["channel"]].append(n)
    check(list(R)==list(range(min(R),max(R)+1)) and buckets["starts"]==[min(R)]
          and buckets["closure"]==[max(R)-2],"fragmented",game)
    eq(d(min(R))["ids"],ids[:2],"head",game)
    tail=d(max(R)-2)
    fields(tail,"tail",game,episode=game,end=proof["end"],sampled=proof["end"],lost=False,fallbacks=0)
    answer={}
    check(len(kinds["choice"])==len(buckets["ranks"])==len(kinds["life_request"])==
          len(buckets["execution"])==len(buckets["actions"])==len(buckets["before"]),"fresh-count",game)
    for slot,s in enumerate(SEATS):
        def own(k):
            return [n for n in buckets[k] if d(n).get("seat",d(n).get("actor"))==s]
        actions=own("actions")
        ranks=own("ranks")
        calls=own("enter")
        cb=own("callback")
        check(len(actions)==len(ranks)==tail["counts"][s],"action-count",s)
        for x in proof["ends"]:
            if x["key"]["slot"]==slot:
                check(all(tick(n)<=x["key"]["tick"] for n in calls+cb+actions),"post-death",s)
        tab=[]
        used=set()
        for n in reversed(actions):
            close=d(n)
            seq=close["seq"]
            rank,=[v for v in ranks if d(v)["seq"]==seq]
            pos=buckets["ranks"].index(rank)
            request=kinds["life_request"][pos]
            pick=kinds["choice"][pos]
            t=tick(rank)
            check(pick==request+2 and request+1==kinds["proposal"][pos] and
                  t==E[request]["tick"]==close["start"] and tick(n)==close["end"],"request-order",rank)
            fields(E[request]["data"],"request",request,id=ids[slot],slot=slot,seq=seq)
            rec=d(rank)
            fields(rec,"actor",rank,episode=game,id=ids[slot],seat=s,legal=close["legal"])
            index=max(range(len(rec["scores"])),key=rec["scores"].__getitem__)
            value=rec["legal"][index]
            check(value==rec["pick"]["actual"]==close["target"]==d(rank+1)["goal"],"original",rank)
            fields(E[pick]["data"],"choice",pick,n=pos+1,index=index,target=value)
            wire=d(rank-1)["wire"]
            bind=sha(wire.encode())
            fields(parse(wire)["context"],"context",rank,game=game,seat=s,legal=rec["legal"],seq=seq,frame=t)
            for j in (request+1,pick):
                fields(E[j]["data"]["ticket"],"wire-join",j,game=game,seat=s,seq=seq,frame=t,binding=bind)
            earlier=[m for m in actions if m<rank-2]
            check(len(earlier)==seq-1 and rank+2<n,"sequence",rank)
            pv=d(earlier[-1]) if earlier else None
            fields(d(rank-2),"prior",rank,seat=s,previous=pv)
            fields(close,"close",n,episode=game,previousSeq=pv["seq"] if pv else None)
            enter=max(u for u in calls if u<rank)
            check(enter not in used and tick(enter)==t and rank-enter in (3,4),"enter",rank)
            used.add(enter)
            if rank-enter==4:
                check(earlier[-1]==enter+1 and pv["reason"]=="native_deadline","expiry",enter)
            traffic=[[u,tick(u)] for u in cb if d(u)["seq"]==seq]
            for u,at in traffic:
                check(rank+2<u<n and tick(u-1)==at==tick(u+1)==tick(u+2) and
                      d(u)==d(u+1)==d(u+2) and value==d(u)["goal"] and d(u-1)["active"]==seq,"movement",u)
            fields(close,"issued",n,requests=len(traffic),issued=traffic[0][1] if traffic else None)
            later=[v for v in own("before") if v>n]
            reply=[later[0],tick(later[0])] if later else None
            tab.append(dict(seq=seq,time=t,request=request,enter=enter,before=rank-2,rank=rank,execution=rank+1,
                            previous=close["previousSeq"],target=value,K=len(close["legal"]),close=n,end=tick(n),
                            outcome=close["outcome"],reason=close["reason"],expiredInside=R[n-1]["channel"]=="enter",
                            delivered=reply,valid=len(close["legal"])>1 and close["issued"] is not None and
                            close["outcome"]!="censored",callbackCount=len(traffic),callbackHash=pin(traffic),
                            firstCallback=traffic[:1],lastCallback=traffic[-1:]))
        tab.reverse()
        cache=[]
        for n in calls:
            if n not in used:
                current=max((v for v in tab if v["execution"]<n),key=lambda a:a["execution"])
                fields(d(n+1),"cache",n,target=current["target"],seat=s,call=d(n)["call"])
                cache.append([n,tick(n),current["seq"],n<current["close"]])
        req=[[v["request"],v["time"]] for v in tab]
        q=dict(calls=len(calls),cache=cache,tickets=tab,switches=own("switches"),fresh=len(ranks),
               candidates=sum(len(d(n)["legal"]) for n in ranks),cached=len(cache),
               sent=sum(d(n)["issued"] is not None for n in actions),closed=len(actions),
               valid=sum(v["valid"] for v in tab),received=sum(d(n)["previous"]!=None for n in own("before")),
               callbacks=len(cb),firstNew=req[:1],lastNew=req[-1:],firstCache=cache[:1],
               firstVisible=[[n,tick(n)] for n in own("before") if d(n)["previous"]][:1],
               deadlineRows=[[n-1,n,n+1,tick(n)] for n in actions if R[n-1]["channel"]=="enter"])
        for x in proof["ends"]:
            z={}
            for k,cut in (("afterDeath",x["key"]["tick"]),("afterRemoval",x["removedFrame"])):
                if cut is None:
                    continue
                fresh=[v for v in req if v[1]>cut]
                more=[[n,tick(n)] for n in cb if tick(n)>cut]
                z[k]=dict(new=len(fresh),cached=sum(v[1]>cut for v in cache),callbacks=len(more),
                          firstCallback=more[:1],lastCallback=more[-1:],firstNew=fresh[:1],
                          closed=sum(tick(n)>cut for n in actions))
            q.setdefault("continuity",{})[str(x["key"]["slot"])]=z
        answer[s]=q
    total=sum(a["callbacks"] for a in answer.values())
    check(all(len(buckets[k])==total for k in ("seek_enter","seek_return","callback","callback_return")),
          "callback-sum",game)
    return answer


def compare(b,report):
    events=b["events"]
    rt=b["runtime"]
    ready,=[n for n,x in enumerate(events,1) if x["kind"]=="ready"]
    fields(report,"host",ready,pid=b["pid"],boot=1,ready=ready,done=len(events),
           cold=events[ready-1]["data"]["elapsed"],bootToReady=events[ready-1]["wall"]-events[0]["wall"],
           managed=events[-1]["wall"])
    check(all(x["pid"]==b["pid"] for x in events) and events[-1]["kind"]=="done","process")
    for k in SIDES:
        eq([x["data"] for x in rt if x["channel"]==k],b["side"][k],"table",k)
    ids0=set()
    end=ready
    cursor=world=0
    retained=False
    for i,job in enumerate(b["jobs"]):
        g=job["episode"]
        E={n:e for n,e in enumerate(events,1) if e["game"]==g and e["kind"]!="done"}
        R={n:x for n,x in enumerate(rt,1) if x["episode"]==g}
        check(min(E)==end+1 and max(E)==end+len(E) and min(R)==cursor+1,"round-gap",g)
        end,cursor=max(E),max(R)
        kinds=defaultdict(list)
        for n,x in E.items():
            kinds[x["kind"]].append(n)
        def one(k):
            n,=kinds[k]
            return n
        def d(k):
            return E[one(k)]["data"]
        def wall(k):
            return E[one(k)]["wall"]
        phase=("between","final")[i]
        keys="binding load loaded graph stage life_start life_endpoint before_clear drained scratch unloaded isolated clear_check clear scan round_end ack".split()+[phase+"_check",phase]
        lines={k:one(k) for k in keys}
        check(list(lines.values())==sorted(lines.values()),"phases",g)
        fields(d("binding"),"deployment",g,episode=g,deployment=pin(job),index=i)
        ids=d("stage")["ids"]
        proof=reverse_life(E,kinds,ids)
        record=by_close(R,E,kinds,ids,g,proof)
        observed=report["games"][i]
        eq(proof,observed["life"],"life-projection",g)
        for seat in SEATS:
            for field,value in record[seat].items():
                eq(observed["ledger"][seat][field],value,"ticket-projection",f"{g}/{seat}/{field}")
        pre=d("before_clear")
        mem=[pre["mem"],d("clear")["mem"],d(phase)["mem"]]
        old=d("clear")["old"]
        rest=d(phase)["old"]
        check(len(old)==len(rest)==6*(i+1) and len(d("loaded")["old"])==6*i and
              not any(r and not c for r,c in zip(rest,old)),"reverse-weak",g)
        retained |= sum(old)>0
        empty=[]
        for k in ("isolated","clear_check",phase+"_check"):
            check(len(d(k)["counts"])==len(pre["counts"]) and set(d(k)["counts"])==set(pre["counts"])
                  and not any(d(k)["counts"].values()) and not any(any(v) for v in d(k)["table"].values()),
                  "active",k)
            empty.append(one(k))
        check(not d("unloaded")["unsubscribed"] and not d("scan")["paths"] and
              d("drained")["counters"][3]==len(R),"teardown",g)
        eq(observed["cleanup"],dict(before=pre["counts"],entryTable=pre["table"],drained=d("drained"),
           unloaded=d("unloaded"),empty=empty,weakLoad=d("loaded")["old"],inactive=d("stage")["inactive"],
           weakClear=old,weakRecheck=rest,mem=mem,scan=d("scan")),"resource-projection",g)
        stage=E[one("stage")]["worlds"]
        idle=round((d("stage")["global"]-d("load")["global"])*60)-(stage-world)
        eq(idle,observed["lobbySteps"],"lobby-steps",g)
        for event in E.values():
            if event["kind"]=="life_sample":
                for key,lim in (("physics",.0006),("global",.000006),("round",.9)):
                    check(abs(60*(event["data"][key]-d("stage")[key])-event["tick"])<lim,"clock",key)
        goal=stage+proof["end"]
        check(E[one("binding")]["worlds"]==world and E[end]["worlds"]==goal,"continuity",g)
        fields(observed,"game-projection",g,episode=g,scope=lines,ids=ids,overlap=sorted(ids0.intersection(ids)),
               runtime=[min(R),cursor],events=[min(E),end],setup=stage-world,baseWorld=world,stagedWorld=stage,
               endWorld=goal,physicsStart=d("stage")["physics"],physicsEnd=E[proof["finalPoll"]]["data"]["physics"],
               roundStart=d("stage")["round"],roundEnd=E[proof["finalPoll"]]["data"]["round"],
               globalLoad=d("load")["global"],globalEnd=E[proof["finalPoll"]]["data"]["global"])
        eq(observed["seconds"],dict(loadToLoaded=wall("loaded")-wall("load"),loadedToStage=wall("stage")-wall("loaded"),
           stageToEnd=wall("life_endpoint")-wall("stage"),loadReported=d("life_endpoint")["load"],
           advance=d("life_endpoint")["sim"],clearGC=d("clear")["seconds"],approvalWait=d("ack")["seconds"],
           teardownElapsedAtRecheck=d(phase)["seconds"],afterAck=wall(phase)-wall("ack")),"timing",g)
        ids0.update(ids)
        world=goal
    check(end==len(events)-1 and cursor==len(rt) and len(report["games"])==2 and
          retained==report["retained"],"whole-boundary")
    return pin(report)
