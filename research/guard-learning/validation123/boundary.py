"""Join one resident process to two local epochs and three teardown checkpoints each."""
from origin import check,eq,fields,SEATS,SIDES,pin
from life import forward
from trace import join,compact

COUNTS=("session world level started entities items characters subs bodies ways events unique buffered "
        "coroutines peer clients respawn traitor guards guardSession subscribed actors life rosterRefs lights "
        "smoke pickBodies distances mains patrolRecord previous errors").split()
TABLE=dict(n=[0]*3,handles=[False]*4,bindings=[False]*3,counters=[0]*9,labels=[False]*5)
PHASES=("binding load loaded graph stage life_start life_endpoint before_clear drained scratch unloaded "
        "isolated clear_check clear scan round_end ack").split()


def terminal_table(d,n):
    eq(d["counts"],dict.fromkeys(COUNTS,0),"active-table",n)
    eq(d["table"],TABLE,"bridge",n)


def body(E,R,j,index,prev):
    g=j["episode"]
    label=("between","final")[index]
    keys=PHASES+[label+"_check",label]
    phase=[(v["kind"],n) for n,v in E.items() if v["kind"] in keys]
    eq([k for k,n in phase],keys,"phases",g)
    slots=dict(phase)
    check(slots["binding"]==min(E) and slots[label]==max(E),"batch-range",g)
    def data(k):
        return E[slots[k]]["data"]
    def wall(k):
        return E[slots[k]]["wall"]
    s=data("stage")
    ids=s["ids"]
    base=E[slots["binding"]]["worlds"]
    staged=E[slots["stage"]]["worlds"]
    fields(data("binding"),"bound",g,episode=g,index=index,deployment=pin(j),
           source="native-route-v6",authorized=False,cursor=0)
    fields(data("load"),"opening",g,seed=j["opening"],sub=j["start"]["sub_path"])
    fields(data("loaded"),"loaded",g,level=j["opening"],sub=j["fixture"]["layout"],round=0)
    check(j["mode"]=="N" and j["lifeRule"]=="n8-single-life/1" and len(ids)==len(set(ids))==3
          and all(type(i) is int and i>0 for i in ids),"actor-set",g)
    eq(s["profile"],[dict(p,id=str(i)) for i,p in zip(ids,j["profile"])],"roster",g)
    registered=[(n,x["data"]) for n,x in E.items() if x["kind"]=="command" and x["data"]["cmd"].startswith("stage action")]
    check(len(registered)==2 and slots["loaded"]<registered[0][0]<slots["stage"] and
          slots["before_clear"]<registered[1][0]<slots["drained"],"registration-order",g)
    eq(registered[0][1],dict(cmd=f"stage actions {g} N",answer=["DDAACTIONS "+g]),"registration",g)
    eq(registered[1][1],dict(cmd="stage actionend",answer=["DDAACTIONS ended"]),"release",g)
    last=0
    end=E[slots["life_endpoint"]]["tick"]
    for n,x in E.items():
        fields(x,"epoch",n,game=g)
        t=x["tick"]
        check(last<=t<=end and (n>slots["stage"] or t==0) and (n<slots["life_endpoint"] or t==end),
              "local-time",n)
        check((n>slots["loaded"] or x["worlds"]==base) and
              (n<slots["stage"] or x["worlds"]==staged+t),"world-time",n)
        if n<=slots["stage"] or n>=slots["life_endpoint"]:
            check(x["kind"] in keys+["command","placement"],"phase-scope",n)
        last=t
    setup=staged-base
    load=data("load")
    idle=(s["global"]-load["global"])*60-setup
    check(180<=setup<=536 and abs(s["round"]-setup/60)<.015 and
          s["physics"]>=0 and
          abs(load["global"]-prev["global"])<1e-7 and 0<=round(idle)<=120 and abs(idle-round(idle))<1e-5
          and base==prev["worlds"],"load-time",g)
    life=forward(E,j,slots)
    last_sample=E[life["finalPoll"]]["data"]
    books=compact(join(R,E,j,slots,life),life)
    route=[books[s]["fresh"] for s in SEATS]
    calls=[books[s]["calls"] for s in SEATS]
    fields(data("round_end"),"end-binding",g,episode=g,index=index,requests=sum(route),
           authorized=False,cursor=0,updates=0)
    fields(data("ack"),"ack",g,index=index)
    check(slots["round_end"]+1==slots["ack"]==slots[label]-2,"approval-window",g)
    check(0<=data("ack")["seconds"]<25,"ack-limit",g)
    before,drained,unloaded=data("before_clear"),data("drained"),data("unloaded")
    fields(before["counts"],"not-live",g,session=1,world=1,actors=3,life=1,clients=0,peer=0)
    for v in (before["counts"],unloaded["pending"]):
        check(set(v)==set(COUNTS) and all(type(a) is int and a>=0 for a in v.values()),"counter-domain",g)
    fields(before["table"],"bridge-ownership",g,bindings=[True]*3)
    check(before["table"]["n"][0]==2 and before["table"]["counters"][5:]==route+calls,"active-bridge",g)
    fields(drained,"drain",g,n=[0]*3,handles=[False]*4,bindings=[True]*3,
           counters=[end,end,0,len(R),route[0]]+route+calls)
    check(unloaded["unsubscribed"]==unloaded["pending"]["subscribed"]==0,"subscription",g)
    for k in ("isolated","clear_check",label+"_check"):
        terminal_table(data(k),slots[k])
        check(abs(data(k)["global"]-last_sample["global"])<1e-7,"frozen-clock",k)
    before_flags=data("loaded")["old"]
    old=data("clear")["old"]
    after=data(label)["old"]
    check(len(before_flags)==6*index and len(old)==len(after)==6*(index+1) and
          all(type(v) is bool for v in before_flags+old+after),"weak-width",g)
    check(not any(x and not y for arr,prior in ((before_flags,prev["weak"]),(old[:6*index],before_flags),(after,old))
                  for x,y in zip(arr,prior)) and 0<=s["inactive"]<=sum(before_flags),"revived-ref",g)
    scan=data("scan")
    check(scan["paths"]=={} and scan["roots"]>0 and scan["nodes"]>0,"strong-root",g)
    mem=[d["mem"] for d in (before,data("clear"),data(label))]
    check(all(d["heap"]>0 and d["rss"]>0 for d in mem) and
          all(b["gen2"]>=a["gen2"]+2 for a,b in zip(mem,mem[1:])),"gc",g)
    ep=data("life_endpoint")
    times=dict(loadToLoaded=wall("loaded")-wall("load"),loadedToStage=wall("stage")-wall("loaded"),
               stageToEnd=wall("life_endpoint")-wall("stage"),loadReported=ep["load"],advance=ep["sim"],
               clearGC=data("clear")["seconds"],approvalWait=data("ack")["seconds"],
               teardownElapsedAtRecheck=data(label)["seconds"],afterAck=wall(label)-wall("ack"))
    check(all(v>=0 for v in times.values()),"duration",g)
    clock=dict(worlds=staged+end,physics=last_sample["physics"],weak=after,ids=ids)
    clock["global"]=last_sample["global"]
    result=dict(episode=g,events=[min(E),max(E)],runtime=[min(R),max(R)],ids=ids,
          overlap=sorted(set(ids).intersection(prev["ids"])),scope=slots,setup=setup,lobbySteps=round(idle),
          baseWorld=base,stagedWorld=staged,endWorld=staged+end,globalLoad=load["global"],
          globalEnd=clock["global"],physicsStart=s["physics"],physicsEnd=clock["physics"],
          roundStart=s["round"],roundEnd=last_sample["round"],seconds=times,life=life,ledger=books,
          cleanup=dict(before=before["counts"],entryTable=before["table"],drained=drained,
              unloaded=unloaded,empty=[slots[k] for k in ("isolated","clear_check",label+"_check")],
              weakLoad=before_flags,inactive=s["inactive"],weakClear=old,weakRecheck=after,mem=mem,scan=scan))
    return result,clock


def inspect(b,external_pin):
    check(pin(b)==external_pin,"external-pin")
    jobs=b["jobs"]
    check(len(jobs)==2 and jobs[0]["episode"]!=jobs[1]["episode"] and
          dict(jobs[0],episode=jobs[1]["episode"])==jobs[1],"job-pair")
    events=b["events"]
    raw=b["runtime"]
    groups=[i for i,x in enumerate(events,1) if x["kind"]=="binding"]+[len(events)]
    starts=[i for i,x in enumerate(raw,1) if x["channel"]=="starts"]+[len(raw)+1]
    check(len(groups)==len(starts)==3 and starts[0]==1,"split")
    for i,x in enumerate(events,1):
        fields(x,"pid",i,pid=b["pid"])
        if i>1:
            check(x["wall"]>=events[i-2]["wall"] and x["worlds"]>=events[i-2]["worlds"],"process-clock",i)
    pre=events[:groups[0]-1]
    check(pre[0]["kind"]=="boot" and pre[-1]["kind"]=="ready" and
          all(x["kind"] in ("hook","content") for x in pre[1:-1]) and
          all(x["game"]=="" and x["tick"]==x["worlds"]==0 for x in pre),"process-preamble")
    fields(pre[-1]["data"],"offline","ready",peer=None,started=False,steam=False,clients=0,errors=[])
    facts=[]
    prev={"global":0,"physics":0,"worlds":0,"weak":[],"ids":[]}
    for i,j in enumerate(jobs):
        E={n:events[n-1] for n in range(groups[i],groups[i+1])}
        R={n:raw[n-1] for n in range(starts[i],starts[i+1])}
        fact,prev=body(E,R,j,i,prev)
        facts.append(fact)
    last=events[-1]
    fields(last,"tail",len(events),kind="done",worlds=prev["worlds"],game=jobs[-1]["episode"],tick=facts[-1]["life"]["end"])
    fields(last["data"],"tail-counts",len(events),worlds=prev["worlds"],updates=0,authorized=False,
           requests=len(facts[-1]["life"]["requests"]))
    for k in SIDES:
        eq(b["side"][k],[x["data"] for x in raw if x["channel"]==k],"sidecar",k)
    return dict(pid=b["pid"],boot=1,ready=len(pre),done=len(events),cold=pre[-1]["data"]["elapsed"],
                bootToReady=pre[-1]["wall"]-pre[0]["wall"],managed=last["wall"],games=facts,
                retained=any(any(x["cleanup"]["weakClear"]) for x in facts))
