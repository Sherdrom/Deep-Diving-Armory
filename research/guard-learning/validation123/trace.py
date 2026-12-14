"""Streaming ticket ledger. File indices are absolute, one-based within each tape."""
import math
from origin import SEATS,check,eq,fields,parse,sha,pin


def legal_domain(graph,origin):
    ids=graph["ids"]
    links=graph["links"]
    check(ids==sorted(set(ids)) and len(links)==len(ids) and origin in ids,"graph")
    first=ids.index(origin)
    hops={first:0}
    fringe=[first]
    for i in fringe:
        if hops[i]>=6:
            continue
        for j in links[i]:
            check(0<=j<len(ids) and i in links[j] and j!=i,"link",i)
            if j not in hops:
                hops[j]=1+hops[i]
                fringe.append(j)
    return [(v,1/hops[k],min(len(links[k]),5)/5) for k,v in enumerate(ids) if k!=first and k in hops and links[k]]


def join(R,E,job,slots,life):
    game=job["episode"]
    ids=E[slots["stage"]]["data"]["ids"]
    graph=E[slots["graph"]]["data"]
    end=life["end"]
    deaths={x["key"]["slot"]:x["key"]["tick"] for x in life["ends"]}
    check(len(R)>=4,"runtime-missing",game)
    lo,hi=min(R),max(R)
    last=0
    for n,x in R.items():
        fields(x,"journal-game",n,episode=game)
        fields(x,"ordinal",n,ordinal=n-lo+1)
        t=x["frame"]
        check(last<=t<=end,"frame-order",n)
        last=t
        d=x["data"]
        if "episode" in d:
            fields(d,"payload-game",n,episode=game)
        seat=d.get("actor",d.get("seat"))
        if seat:
            check(seat in SEATS,"seat",n)
            check(t<=deaths.get(SEATS.index(seat),end),"late-call",n)
    fields(R[lo],"start",lo,frame=0,channel="starts")
    start=R[lo]["data"]
    fields(start,"start-ids",lo,episode=game,ids=ids[:2])
    eq([[x[0],x[3],x[4]] for x in start["initial"]],[[0,u,1] for u in job["rooms"]],"spawn",lo)
    for n,k in zip(range(hi-2,hi+1),("closure","senses","positions")):
        fields(R[n],"tail",n,channel=k,frame=end)
        fields(R[n]["data"],"tail-key",n,episode=game)
    obs=R[hi-1]["data"]["observations"]
    pos=R[hi]["data"]["positions"]
    for v in obs:
        check(v[1] in ids[:2] and 0<=v[0]<=deaths.get(ids.index(v[1]),end),"late-sense",hi-1)
    check(all(0<=v[0]<=deaths.get(0,end) for v in pos),"late-position",hi)
    books={s:dict(calls=0,cache=[],tickets=[],switches=[]) for s in SEATS}
    active={}
    prior={}
    i=lo+1
    order=0

    def take(kind):
        nonlocal i
        fields(R[i],"order-"+kind,i,frame=t,channel=kind)
        i+=1
        return R[i-1]["data"]

    def close(s,inside):
        n=i
        d=take("actions")
        check(s in active,"no-active-close",n)
        a=active.pop(s)
        cb=a.pop("traffic")
        fields(d,"action-join",n,episode=game,actor=s,seq=a["seq"],start=a["time"],end=t,
               issued=cb[0][1] if cb else None,requests=len(cb),target=a["target"],origin=a.pop("origin"),
               legal=a.pop("legal"),previousSeq=a["previous"])
        if inside:
            check(cb and a["time"]<t and d["reason"]=="native_deadline" and d["outcome"]=="failed",
                  "expiry",n)
        if d["outcome"]=="censored":
            check(t==end and d["reason"]=="episode_end","truncation",n)
        a.update(close=n,end=t,outcome=d["outcome"],reason=d["reason"],expiredInside=inside,
                 callbacks=cb,delivered=None,valid=bool(cb) and a["K"]>1 and d["outcome"]!="censored")
        prior[s]=d

    while i<hi-2:
        n=i
        x=R[n]
        ch,t,d=x["channel"],x["frame"],x["data"]
        s=d.get("seat",d.get("actor"))
        check(s in books and t>0,"unscoped",n)
        q=books[s]
        slot=SEATS.index(s)
        if ch=="enter":
            take(ch)
            q["calls"]+=1
            fields(d,"call-id",n,call=q["calls"])
            if R[i]["channel"]=="return":
                ret=take("return")
                # A planner can retain its last goal after reaching the room.
                # Such a return does not create or reopen an execution.
                check(q["tickets"],"stale-cache",n)
                source=q["tickets"][-1]
                fields(ret,"cache-target",n,seat=s,call=q["calls"],target=source["target"])
                q["cache"].append([n,t,source["seq"],s in active])
                continue
            if R[i]["channel"]=="actions":
                close(s,True)
            check(s not in active,"overlap",n)
            before=i
            pv=prior.get(s)
            fields(take("before"),"prior",before,seat=s,previous=pv)
            if pv is not None:
                check(pv["outcome"]!="censored" and not q["tickets"][-1]["delivered"],"unavailable",before)
                q["tickets"][-1]["delivered"]=[before,t]
            seq=len(q["tickets"])+1
            a=take("route_inputs")
            wire=a["wire"]
            digest=sha(wire.encode())
            check(digest==a["binding"],"wire",before+1)
            p=parse(wire)
            domain=legal_domain(graph,d["origin"])
            legal=[u[0] for u in domain]
            check(0<len(legal)<=64,"unsupported-legal",n)
            eq(p["context"],dict(game=game,seat=s,frame=t,call=seq,seq=seq,origin=d["origin"],legal=legal,
                geometry=job["geometry"],opening=job["opening"]),"context",n)
            packet=p["packet"]
            check(packet["version"]=="route-descriptor/1" and len(packet["rows"])==len(legal),"packet",n)
            for v,(room,inv,deg) in zip(packet["rows"],domain):
                vals=v["values"]
                check(v["id"]==room and len(vals)==6 and all(type(u) in (float,int) and 0<=u<=1 for u in vals)
                      and (vals[3],vals[5])==(inv,deg),"six-columns",n)
            rank=take("ranks")
            previous=pv["seq"] if pv else None
            fields(rank,"rank",n,episode=game,seq=seq,id=ids[slot],seat=s,frame=t,room=d["origin"],
                   previousSeq=previous,legal=legal)
            scores=rank["scores"]
            check(len(scores)==len(legal) and all(math.isfinite(u) for u in scores),"scores",n)
            idx=scores.index(max(scores))
            target=legal[idx]
            check(rank["pick"]["status"] in ("sham","peer","restored","prefix","missing","ambiguous") and
                  rank["original"]==rank["pick"]["actual"]==target,"N-target",n)
            check(order<len(life["requests"]),"missing-proposal",n)
            req=life["requests"][order]
            order+=1
            ticket=dict(game=game,seat=s,frame=t,call=seq,seq=seq,binding=digest)
            eq(E[req+1]["data"],dict(ticket=ticket,mask=[True]*len(legal),sample=None),"proposal",req+1)
            eq(E[req+2]["data"],dict(ticket=ticket,n=order,nIndex=idx,index=idx,original=target,target=target,
                                      source="native-route-v6"),"choice",req+2)
            fields(take("execution"),"execution",n,seat=s,seq=seq,origin=d["origin"],legal=legal,goal=target)
            fields(take("return"),"return",n,seat=s,call=d["call"],target=target)
            rec=dict(seq=seq,time=t,request=req,enter=n,before=before,rank=before+2,execution=before+3,
                     origin=d["origin"],previous=previous,target=target,K=len(legal),legal=legal,traffic=[])
            q["tickets"].append(rec)
            active[s]=rec
        elif ch=="seek_enter":
            take(ch)
            check(s in active,"orphan-seek",n)
            a=active[s]
            fields(d,"seek",n,goal=a["target"],active=a["seq"])
            for k in ("callback","callback_return","seek_return"):
                fields(take(k),k,n,seat=s,seq=a["seq"],goal=a["target"])
            a["traffic"].append([n+1,t])
        elif ch=="switches":
            take(ch)
            check(s in active,"orphan-switch",n)
            fields(d,"switch",n,actor=s,episode=game,frame=t,seq=active[s]["seq"])
            q["switches"].append(n)
        elif ch=="actions":
            close(s,False)
        else:
            check(False,"unexpected-runtime",n)
    check(not active and order==len(life["requests"]),"dangling",game)
    counts={s:len(q["tickets"]) for s,q in books.items()}
    fields(R[hi-2]["data"],"closure",hi-2,counts=counts,end=end,sampled=end,lost=False,fallbacks=0)
    return books


def compact(books,life):
    # Serialization only. Both traversals independently reconstruct each callback row and tick.
    for seat,q in books.items():
        tickets=q["tickets"]
        new=[[v["request"],v["time"]] for v in tickets]
        cb=[r for v in tickets for r in v["callbacks"]]
        q.update(fresh=len(new),candidates=sum(v["K"] for v in tickets),cached=len(q["cache"]),
                 sent=sum(bool(v["callbacks"]) for v in tickets),closed=len(tickets),
                 valid=sum(v["valid"] for v in tickets),received=sum(v["delivered"] is not None for v in tickets),
                 callbacks=len(cb),firstNew=new[:1],lastNew=new[-1:],firstCache=q["cache"][:1],
                 firstVisible=[v["delivered"] for v in tickets if v["delivered"]][:1],
                 deadlineRows=[[v["close"]-1,v["close"],v["close"]+1,v["end"]]
                               for v in tickets if v["expiredInside"]])
        check(q["fresh"]+q["cached"]==q["calls"],"request-balance",seat)
        for end in life["ends"]:
            tick=end["key"]["tick"]
            rem=end["removedFrame"]
            table={}
            for label,cut in (("afterDeath",tick),("afterRemoval",rem)):
                if cut is None:
                    continue
                later=[x for x in cb if x[1]>cut]
                table[label]=dict(new=sum(t>cut for _,t in new),cached=sum(t>cut for _,t,_,_ in q["cache"]),
                    callbacks=len(later),firstCallback=later[:1],lastCallback=later[-1:],
                    firstNew=[x for x in new if x[1]>cut][:1],closed=sum(v["end"]>cut for v in tickets))
            q.setdefault("continuity",{})[str(end["key"]["slot"])]=table
        for v in tickets:
            seq=v.pop("callbacks")
            v.update(callbackCount=len(seq),callbackHash=pin(seq),firstCallback=seq[:1],lastCallback=seq[-1:])
    return books
