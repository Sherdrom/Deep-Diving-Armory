"""Process and episode clocks, independent terminal boundary and resource witnesses."""
from intake import ZERO, need, eq, match


def single(rows, kind):
    hits=[n for n,e in rows if e["kind"]==kind]
    need(len(hits)==1,"require-"+kind,str(hits))
    return hits[0]


def endcheck(part, ids, life, start, stop, rooms):
    samples=[(n,x) for n,x in part if x["kind"]==("life_sample" if life else "sample")]
    end=stop["tick"]
    need(0<end<=5400 and end%30==0,"end-clock")
    eq([x["tick"] for _,x in samples],list(range(0,end+1,30)),"sample-clock",end)
    dead=set()
    gone=set()
    missing=[]
    for n,x in samples:
        d=x["data"]
        t=x["tick"]
        for k,tol in (("round",.015),("global",1e-7),("physics",1e-5)):
            need(abs(d[k]-start[k]-t/60)<=tol,"sample-"+k,n)
        states=[]
        need(len(d["raw"])==len(d["positions"])==3,"unsupported-roster",n)
        for j,(line,point) in enumerate(zip(d["raw"],d["positions"])):
            tokens=line.split()
            fields=dict(z.split("=",1) for z in tokens[1:])
            need(tokens[0]=="DDARAID" and len(fields)==len(tokens)-1 and
                 fields["id"]==str(ids[j]),"sample-id",n)
            if point is None:
                need(not life and j<2 and j in dead and line==f"DDARAID id={ids[j]} removed=True",
                     "unproven-removal",n)
                gone.add(j)
                missing.append(n)
                states.append(dict(id=ids[j],removed=True,dead=None,down=None,captured=None,
                                   lastattacker=None,hull=None))
                continue
            need(j not in gone and fields["removed"]=="False","reappeared",n)
            state=dict(id=ids[j],lastattacker=int(fields["lastattacker"]),hull=int(fields["hull"]))
            for k in ("dead","down","captured"):
                need(fields[k] in ("False","True"),"sample-value",n)
                state[k]=fields[k]=="True"
            if life:
                eq(point["state"],state,"life-state",n)
                need(not state["dead"] and point["removed"] is False and point["position"]["id"]==ids[j],
                     "life-identity",n)
            else:
                state["removed"]=False
                match(point,"sample-state",n,id=ids[j],last=state["lastattacker"],dead=state["dead"],
                      down=state["down"],hull=state["hull"])
                need(j not in dead or state["dead"],"resurrection",n)
                if state["dead"]:
                    dead.add(j)
            states.append(state)
        if not t:
            eq([v["hull"] for v in states],rooms,"first-placement",n)
        e=states[2]
        hit=(e["dead"] or e["down"]) and e["lastattacker"] in ids[:2]
        fixed=hit or e["dead"] or t==5400
        flags=[v["dead"] for v in states[:2]]
        need(fixed or None not in flags or False in flags,"uncertain-end",n)
        need((fixed or all(flags))==(t==end),"not-first-end",n)
    match(stop["data"],"end-record",end,terminal=True,win=hit,states=states)
    return dict(sampleRows=[samples[0][0],samples[-1][0]],samples=len(samples),
                removedRows=len(missing),firstRemoved=missing[:1],
                globalEnd=d["global"],physicsEnd=d["physics"],roundEnd=d["round"])


def life_scope(part,by,ids,job,end,count):
    sl=single(part,"life_start")
    match(by[sl]["data"],"life-start",sl,episode=job["episode"],ids=ids,rule=job["lifeRule"],mode="outside-crew")
    for k in ("eligibility","life_motion"):
        block=[x for _,x in part if x["kind"]==k]
        eq([x["tick"] for x in block],list(range(end+1)),"life-clock",k)
        for x in block:
            if k=="eligibility":
                match(x["data"],"eligibility",x["tick"],declared=True,sandbox=True,clients=0,
                      manager=True,bots="Normal",member=False,mode="outside-crew")
            else:
                eq([u["id"] for u in x["data"]["positions"]],ids,"motion",x["tick"])
                eq(x["data"]["refs"],[],"unexpected-death",x["tick"])
    seq=[x["kind"] for _,x in part if x["kind"] in ("life_request","proposal","choice")]
    eq(seq,["life_request","proposal","choice"]*count,"life-count",job["episode"])


def timeline(b):
    ev=b["events"]
    life=b["source"]=="121-N"
    jobs=b["jobs"]
    tracked=b["tracking"]=="six-per-game"
    need((b["source"],b["tracking"]) in {("108-formal","six-per-game"),("121-N","not-instrumented"),
          ("fixture","six-per-game"),("fixture","not-instrumented")},"unsupported-profile")
    need(type(b["pid"]) is int and b["pid"]>0 and jobs and
         len(set(j["episode"] for j in jobs))==len(jobs),"session-id")
    rows=list(enumerate(ev,1))
    ready=single(rows,"ready")
    need(single(rows,"boot")==1 and single(rows,"done")==len(ev),"process-envelope")
    base=ev[ready-1]
    match(base["data"],"not-ready",ready,peer=None,clients=0,started=False,steam=False,errors=[])
    prev_wall=prev_world=0
    for n,x in rows:
        match(x,"pid",n,pid=b["pid"])
        need(type(x["worlds"]) is int and type(x["tick"]) is int and x["worlds"]>=prev_world and
             x["wall"]>=prev_wall,"process-clock",n)
        prev_wall,prev_world=x["wall"],x["worlds"]
        if n<=ready:
            match(x,"dirty-prefix",n,game="",tick=0,worlds=0)
            need(x["kind"] in ("boot","ready","binding","hook","content"),"prefix-kind",n)
    loads=[n for n,x in rows if x["kind"]=="load"]
    need(len(loads)==len(jobs) and loads[0]==ready+1,"load-count")
    loads.append(len(ev))
    games=[]
    world=0
    old_ids=set()
    glob=phys=0.
    for ix,j in enumerate(jobs):
        g=j["episode"]
        lo,hi=loads[ix:ix+2]
        part=rows[lo-1:hi-1]
        by=dict(part)
        ld,st,en,cl=[single(part,k) for k in ("loaded","stage","life_endpoint" if life else "endpoint","clear")]
        need(lo<ld<st<en<cl==hi-1,"phase-order",g)
        reg=[(n,x["data"]) for n,x in part if x["kind"]=="command" and x["data"]["cmd"].startswith("stage action")]
        need(len(reg)==2 and ld<reg[0][0]<st and en<reg[1][0]<cl,"register-order",g)
        match(reg[0][1],"register",g,cmd=f"stage actions {g} N",answer=["DDAACTIONS "+g])
        match(reg[1][1],"actionend",g,cmd="stage actionend",answer=["DDAACTIONS ended"])
        a,l,s,z,c=[by[k]["data"] for k in (lo,ld,st,en,cl)]
        t=by[en]["tick"]
        w=by[st]["worlds"]
        local=0
        for n,x in part:
            match(x,"event-game",n,game=g)
            tick=x["tick"]
            need(local<=tick<=t and (n>st or tick==0) and (n<en or tick==t),"local-clock",n)
            local=tick
            if n>=st:
                eq(x["worlds"],w+tick,"world-clock",n)
            if n<=ld:
                eq(x["worlds"],world,"reset-world",n)
            k=x["kind"]
            if k in (("life_sample","life_motion","life_start","eligibility","choice","life_request","proposal")
                     if life else ("sample","choice")):
                need(st<n<en,"outside-play",n)
            else:
                need(k in ("load","loaded","stage","clear","scratch","placement","command","graph",
                           "life_endpoint" if life else "endpoint"),"unsupported-event",n)
        need(j["mode"]=="N" and j["opening"]==j["start"]["level_seed"] and
             j["start"]["mode"]=="sandbox","job",g)
        match(a,"load-identity",lo,seed=j["opening"],sub=j["start"]["sub_path"])
        match(l,"loaded-identity",ld,level=j["opening"],sub=j["fixture"]["layout"],round=0)
        setup=w-world
        pumps=60*(s["global"]-a["global"])-setup
        need(abs(a["global"]-glob)<1e-7 and 0<=round(pumps)<=120 and abs(pumps-round(pumps))<1e-5
             and abs(s["physics"]-phys-setup/60)<1e-5 and abs(s["round"]-setup/60)<.015,"setup-clock",g)
        ids=s["ids"]
        need(len(ids)==len(set(ids))==len(j["profile"])==3 and all(type(v) is int and v>0 for v in ids),
             "stage-ids",g)
        eq(s["profile"],[dict(p,id=str(i)) for p,i in zip(j["profile"],ids)],"role-bind",g)
        if life:
            life_scope(part,by,ids,j,t,z["decisions"])
        sampled=endcheck(part,ids,life,s,by[en],j["rooms"])
        glob,phys=sampled["globalEnd"],sampled["physicsEnd"]
        world=w+t
        match(c,"residue",cl,**dict.fromkeys(ZERO,0),started=False,level=False,peer=None,errors=[])
        need(type(c["pending"]) is int and c["pending"]>=0,"pending-counter",cl)
        for d,m in ((l,ix),(c,ix+1)):
            need(len(d["old"])==(6*m if tracked else 0) and
                 all(type(v) is bool for v in d["old"]),"weak-coverage",cl)
        need(0<=s["inactive"]<=sum(l["old"]),"stale-ref",st)
        need(0<=c["seconds"]<=by[cl]["wall"]-by[en]["wall"] and z["sim"]>0 and z["load"]>0,
             "reported-duration",g)
        choices=[n for n,x in part if x["kind"]=="choice"]
        eq(z["decisions"],len(choices),"choice-count",en)
        phase=dict(load=lo,loaded=ld,stage=st,endpoint=en,clear=cl,register=reg[0][0],actionend=reg[1][0])
        timing=dict(loadToLoaded=by[ld]["wall"]-by[lo]["wall"],loadedToStage=by[st]["wall"]-by[ld]["wall"],
                    stageToEndpoint=by[en]["wall"]-by[st]["wall"],endpointToClear=by[cl]["wall"]-by[en]["wall"],
                    loadReported=z["load"],simReported=z["sim"],clearReported=c["seconds"],
                    precedingGap=by[lo]["wall"]-ev[lo-2]["wall"])
        games.append(dict(episode=g,opening=j["opening"],geometry=j["geometry"],phase=phase,
            ids=ids,reusedIDs=sorted(old_ids.intersection(ids)),stageWorlds=w,worlds=world,end=t,
            pendingBefore=c["pending"],postEvents=c["events"],weakAlive=sum(c["old"]) if tracked else None,
            weakTracked=len(c["old"]) if tracked else None,choices=choices,seconds=timing,
            weakFlags=c["old"] if tracked else None,weakAtLoaded=l["old"] if tracked else None,
            inactiveAtStage=s["inactive"] if tracked else None,heapBytes=c["bytes"],setupWorlds=setup,
            lobbyPumps=round(pumps),globalLoad=a["global"],globalStage=s["global"],roundStage=s["round"],
            physicsStage=s["physics"],**sampled))
        old_ids.update(ids)
    match(ev[-1],"done",len(ev),game=g,tick=t,worlds=world)
    match(ev[-1]["data"],"done-data",len(ev),worlds=world,dev=False)
    if life:
        match(ev[-1]["data"],"done-N",len(ev),episode=g,requests=len(choices),updates=0,authorized=False)
    if tracked:
        eq(ev[-1]["data"]["old"],c["old"],"weak-tail",len(ev))
    return dict(pid=b["pid"],source=b["source"],boot=1,ready=ready,done=len(ev),
                bootWall=ev[0]["wall"],readyWall=base["wall"],readyElapsed=base["data"]["elapsed"],
                bootToReady=base["wall"]-ev[0]["wall"],doneWall=ev[-1]["wall"],games=games)
