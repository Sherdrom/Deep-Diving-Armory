"""Second reader. Partition by identity first, work backwards from ends and closures."""
from collections import defaultdict
from intake import SEATS, SIDES, ZERO, eq, match, need, parse, sha, pin


def compare(b,report):
    ev=b["events"]
    rt=b["runtime"]
    idx=defaultdict(list)
    bygame=defaultdict(list)
    keys=[j["episode"] for j in b["jobs"]]
    need(len(keys)==len(set(keys)) and len(keys)==len(report["games"]),"partition")
    for line,x in enumerate(ev,1):
        idx[x["game"],x["kind"]].append(line)
        eq(x["pid"],b["pid"],"owner",line)
    for line,x in enumerate(rt,1):
        bygame[x["episode"]].append(line)
    eq(list(bygame),keys,"streams","runtime")
    eq({k[0] for k in idx}==set(keys+[""]),True,"streams","events")
    for k in SIDES:
        eq([x["data"] for x in rt if x["channel"]==k],b["sidecars"][k],"parallel",k)
    def one(g,k):
        values=idx[g,k]
        need(len(values)==1,"reverse-"+k,g)
        return values[0]
    r=one("","ready")
    match(report,"host",r,pid=b["pid"],source=b["source"],boot=one("","boot"),ready=r,
          readyWall=ev[r-1]["wall"],readyElapsed=ev[r-1]["data"]["elapsed"],
          bootWall=ev[0]["wall"],bootToReady=ev[r-1]["wall"]-ev[0]["wall"],
          done=one(keys[-1],"done"),doneWall=ev[-1]["wall"])
    need(r>1 and ev[-1]["kind"]=="done" and ev[0]["kind"]=="boot" and
         all(a["wall"]<=c["wall"] for a,c in zip(ev,ev[1:])),"reverse-wall")
    cursor=0
    clear=r
    world=0
    prior=set()
    nlife=b["source"]=="121-N"
    for job,out in zip(b["jobs"],report["games"]):
        g=job["episode"]
        lo,l,s,z,c=[one(g,k) for k in ("load","loaded","stage","life_endpoint" if nlife else "endpoint","clear")]
        need(clear+1==lo<l<s<z<c,"reverse-boundary",g)
        need(all(x["game"]==g for x in ev[lo-1:c]),"reverse-mixed",g)
        clear=c
        commands={ev[i-1]["data"]["cmd"]:i for i in idx[g,"command"]}
        eq(out["phase"],dict(load=lo,loaded=l,stage=s,endpoint=z,clear=c,
          register=commands[f"stage actions {g} N"],actionend=commands["stage actionend"]),"stages",g)
        def data(n):
            return ev[n-1]["data"]
        def wall(n):
            return ev[n-1]["wall"]
        eq(out["seconds"],dict(loadToLoaded=wall(l)-wall(lo),loadedToStage=wall(s)-wall(l),
           stageToEndpoint=wall(z)-wall(s),endpointToClear=wall(c)-wall(z),loadReported=data(z)["load"],
           simReported=data(z)["sim"],clearReported=data(c)["seconds"],precedingGap=wall(lo)-wall(lo-1)),
           "timing",g)
        ids=data(s)["ids"]
        ticks=ev[c-1]["worlds"]-ev[s-1]["worlds"]
        need(ticks==ev[z-1]["tick"]==ev[c-1]["tick"] and ev[lo-1]["worlds"]==world and
             ev[lo-1]["tick"]==ev[s-1]["tick"]==0,"reverse-local",g)
        samples=idx[g,"life_sample" if nlife else "sample"]
        miss=[]
        for k,line in enumerate(samples):
            e=ev[line-1]
            need(e["tick"]==30*k and e["worlds"]==ev[s-1]["worlds"]+30*k,"tick",line)
            a=data(line)
            cells=[(p["state"] if nlife else p) for p in a["positions"]]
            for i,p in enumerate(cells):
                if p is None:
                    need(i!=2 and a["raw"][i]==f"DDARAID id={ids[i]} removed=True","absence",line)
                    miss.append(line)
                else:
                    need(ids[i]==p["id"],"actor",line)
            target=cells[2]
            caught=target["down"] and target["lastattacker" if nlife else "last"] in ids[:2]
            early=caught or target["dead"] or all(p is not None and p["dead"] for p in cells[:2])
            need(bool(early or k==180)==(line==samples[-1]),"reverse-terminal",line)
        need(samples[-1]<z and (len(samples)-1)*30==ticks and data(z)["terminal"] is True,"terminal",g)
        tracked=b["tracking"]=="six-per-game"
        old=data(c)["old"]
        need(all(data(c)[key]==0 for key in ZERO) and not data(c)["started"] and
             not data(c)["level"] and data(c)["peer"] is None and data(c)["errors"]==[],"active",g)
        match(out,"projection",g,episode=g,ids=ids,opening=job["opening"],geometry=job["geometry"],
              reusedIDs=sorted(set(ids)&prior),end=ticks,worlds=ev[c-1]["worlds"],stageWorlds=ev[s-1]["worlds"],
              setupWorlds=ev[s-1]["worlds"]-world,samples=len(samples),sampleRows=[samples[0],samples[-1]],
              globalLoad=data(lo)["global"],globalStage=data(s)["global"],globalEnd=a["global"],
              physicsStage=data(s)["physics"],physicsEnd=a["physics"],roundStage=data(s)["round"],roundEnd=a["round"],
              firstRemoved=miss[:1],removedRows=len(miss),weakFlags=old if tracked else None,
              weakTracked=len(old) if tracked else None,weakAlive=old.count(True) if tracked else None,
              weakAtLoaded=data(l)["old"] if tracked else None,inactiveAtStage=data(s)["inactive"] if tracked else None,
              heapBytes=data(c)["bytes"],pendingBefore=data(c)["pending"],postEvents=0,choices=idx[g,"choice"])
        prior.update(ids)
        world=out["worlds"]
        block=bygame[g]
        eq(block,list(range(cursor+1,cursor+len(block)+1)),"fragmented",g)
        cursor=block[-1]
        chans=defaultdict(list)
        def row(n):
            return rt[n-1]
        def d(n):
            return row(n)["data"]
        for ordinal,n in enumerate(block,1):
            x=row(n)
            need(x["ordinal"]==ordinal and 0<=x["frame"]<=ticks,"reverse-ordinal",n)
            chans[x["channel"]].append(n)
        eq(chans["starts"],[block[0]],"reverse-start",g)
        eq(chans["closure"],[cursor-2],"reverse-end",g)
        eq(d(block[0])["ids"],ids[:2],"registration",g)
        eq(out["runtime"],[block[0],cursor],"range",g)
        eq(out["closure"],cursor-2,"end-index",g)
        need(d(cursor-2)["end"]==d(cursor-2)["sampled"]==ticks,"horizon",g)
        events=idx[g,"choice"]
        need(len(events)==len(chans["ranks"])==len(chans["execution"])==len(chans["actions"])
             ==data(z)["decisions"]==len(chans["before"])==len(chans["route_inputs"]),"cardinality",g)
        consumed=set()
        callback_count=0
        tail=0
        for seat,actor in zip(SEATS,ids):
            def own(k):
                return [n for n in chans[k] if d(n).get("actor",d(n).get("seat"))==seat]
            calls=own("enter")
            close=own("actions")
            ranks=own("ranks")
            need(len(close)==len(ranks)==len(own("execution"))==d(cursor-2)["counts"][seat],"ticket-count",seat)
            eq([d(n)["call"] for n in calls],list(range(1,len(calls)+1)),"counter",seat)
            tickets=[]
            caches=[]
            for i,n in enumerate(reversed(close)):
                seq=len(close)-i
                u=d(n)
                match(u,"inverse-closure",n,episode=g,actor=seat,seq=seq,end=row(n)["frame"])
                rn=ranks[seq-1]
                m=events[chans["ranks"].index(rn)]
                rr=d(rn)
                tick=row(rn)["frame"]
                prev=seq-1 if seq>1 else None
                target=u["target"]
                match(rr,"inverse-rank",rn,episode=g,id=actor,seat=seat,seq=seq,previousSeq=prev,frame=tick,
                      legal=u["legal"],room=u["origin"],original=target)
                match(d(rn+1),"inverse-exec",rn,seq=seq,seat=seat,goal=target)
                need(row(rn-1)["channel"]=="route_inputs" and row(rn-2)["channel"]=="before" and
                     row(rn+1)["channel"]=="execution" and row(rn+2)["channel"]=="return" and rn+2<n,
                     "inverse-route",rn)
                ctx=parse(d(rn-1)["wire"])["context"]
                match(ctx,"inverse-wire",rn,game=g,seat=seat,seq=seq,call=seq,frame=tick,
                      legal=rr["legal"],opening=job["opening"],geometry=job["geometry"])
                need(d(rn-1)["binding"]==sha(d(rn-1)["wire"].encode()),"inverse-hash",rn)
                j=max(range(len(rr["scores"])),key=rr["scores"].__getitem__)
                match(data(m),"inverse-choice",m,target=rr["legal"][j],index=j,n=chans["ranks"].index(rn)+1)
                need(target==data(m)["target"] and tick==ev[m-1]["tick"],"inverse-pick",m)
                if nlife:
                    match(data(m)["ticket"],"inverse-ticket",m,seat=seat,seq=seq,call=seq,
                          frame=tick,game=g,binding=d(rn-1)["binding"])
                prior_closes=[q for q in close if q<rn-2]
                need(len(prior_closes)==seq-1,"closure-before",rn)
                match(d(rn-2),"inverse-prior",rn,seat=seat,previous=d(prior_closes[-1]) if prev else None)
                enter=max(q for q in calls if q<rn)
                need(rn-enter in (3,4) and row(enter)["frame"]==tick,"enter-association",rn)
                if rn-enter==4:
                    need(enter+1==prior_closes[-1] and d(enter+1)["reason"]=="native_deadline","deadline",rn)
                consumed.add(enter)
                cb=[q for q in own("callback") if d(q)["seq"]==seq]
                for q in cb:
                    need(rn+2<q<n and row(q-1)["channel"]=="seek_enter" and
                         row(q+1)["channel"]=="callback_return" and row(q+2)["channel"]=="seek_return",
                         "inverse-call",q)
                    match(d(q-1),"inverse-seek",q,active=seq,seat=seat,goal=target)
                    for off in (0,1,2):
                        match(d(q+off),"inverse-callback",q,seat=seat,seq=seq,goal=target)
                issued=row(cb[0])["frame"] if cb else None
                match(u,"inverse-coverage",n,issued=issued,requests=len(cb),start=tick,previousSeq=prev)
                callback_count+=len(cb)
                nxt=ranks[seq]-2 if seq<len(ranks) else None
                ticket=dict(enter=enter,before=rn-2,descriptor=rn-1,rank=rn,eventChoice=m,execution=rn+1,
                            seq=seq,call=d(enter)["call"],start=tick,previous=prev,origin=rr["room"],target=target,
                            issued=issued,callbacks=len(cb),firstCallback=cb[0] if cb else None,
                            lastCallback=cb[-1] if cb else None,closed=n,end=row(n)["frame"],reason=u["reason"],
                            outcome=u["outcome"],insideEnter=row(n-1)["channel"]=="enter",
                            delivered=[nxt,row(nxt)["frame"]] if nxt is not None else None)
                tickets.insert(0,ticket)
            for q in calls:
                if q not in consumed:
                    active=[v for v in tickets if v["execution"]<q<v["closed"]]
                    need(len(active)==1 and row(q+1)["channel"]=="return","orphan-cache",q)
                    match(d(q+1),"inverse-cache",q,seat=seat,call=d(q)["call"],target=active[0]["target"])
                    caches.append([q,row(q)["frame"],active[0]["seq"]])
            replies=[v["delivered"] for v in tickets if v["delivered"]]
            tail+=len(tickets)-len(replies)
            eq(out["seats"][seat],dict(actor=actor,enters=len(calls),tickets=tickets,cache=caches,
               switches=own("switches"),fresh=len(ranks),cached=len(caches),closed=len(close),firstCache=caches[:1],
               firstDelivery=replies[:1],delivered=len(replies),callbacks=len(own("callback")),
               issued=sum(d(n)["issued"] is not None for n in close)),"inverse-tickets",g+"/"+seat)
        need(callback_count==len(chans["callback"])==len(chans["callback_return"])==len(chans["seek_return"])
             ==len(chans["seek_enter"]) and out["openAtEnd"]==0 and tail==out["unclaimedReceipts"],
             "conservation",g)
    need(clear==len(ev)-1 and cursor==len(rt),"end-of-process")
    return pin(report)
