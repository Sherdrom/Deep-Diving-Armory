"""Chronological scoped runtime parser. Only the observed N protocols are supported."""
import math
from intake import SEATS, SIDES, need, eq, match, pin, sha, parse
from phases import timeline


def numbers(v,n):
    return len(v)==n and all(type(x) in (int,float) and math.isfinite(x) for x in v)


def ledger(b, game, j, rows):
    g=game["episode"]
    life=b["source"]=="121-N"
    ev=b["events"]
    ids=game["ids"]
    end=game["end"]
    for ix,(n,x) in enumerate(rows):
        match(x,"runtime-game",n,episode=g)
        match(x,"ordinal",n,ordinal=ix+1)
        need(type(x["frame"]) is int and (rows[ix-1][1]["frame"] if ix else 0)<=x["frame"]<=end,
             "runtime-clock",n)
        if "episode" in x["data"]:
            match(x["data"],"payload-game",n,episode=g)
    first=rows[0][1]
    match(first,"starts",g,channel="starts",frame=0)
    match(first["data"],"starts-map",g,episode=g,ids=ids[:2])
    eq([[t[0],t[3]] for t in first["data"]["initial"]],[[0,v] for v in j["rooms"]],"spawn",g)
    eq([r["channel"] for _,r in rows[-3:]],["closure","senses","positions"],"tail",g)
    for n,r in rows[-3:]:
        match(r,"tail-clock",n,frame=end)
        match(r["data"],"tail-game",n,episode=g)
    for n,r in rows[-2:]:
        v=r["data"]["observations" if r["channel"]=="senses" else "positions"]
        need(all(0<=a[0]<=end and (r["channel"]!="senses" or a[1] in ids[:2]) for a in v),
             "tail-scope",n)
    seats={s:dict(enters=0,cache=[],tickets=[],switches=[],actor=ids[ix]) for ix,s in enumerate(SEATS)}
    active={}
    previous={}
    i=1
    choice=0
    def take(k,t):
        nonlocal i
        n,x=rows[i]
        match(x,"order-"+k,n,channel=k,frame=t)
        i+=1
        return n,x["data"]
    def close(seat,t,inside):
        n,a=take("actions",t)
        need(seat in active,"orphan-close",n)
        rec=active.pop(seat)
        match(a,"close-binding",n,episode=g,actor=seat,seq=rec["seq"],start=rec["start"],end=t,
              origin=rec["origin"],target=rec["target"],legal=rec["legal"],previousSeq=rec["previous"],
              requests=rec["callbacks"],issued=rec["issued"])
        if inside:
            match(a,"in-call-expiry",n,outcome="failed",reason="native_deadline")
        rec.update(closed=n,end=t,reason=a["reason"],outcome=a["outcome"],insideEnter=inside)
        del rec["legal"]
        previous[seat]=a
    while i<len(rows)-3:
        n,x=rows[i]
        channel=x["channel"]
        d,t=x["data"],x["frame"]
        s=d.get("seat",d.get("actor"))
        need(s in seats,"seat",n)
        acc=seats[s]
        if channel=="enter":
            take("enter",t)
            acc["enters"]+=1
            match(d,"call-sequence",n,call=acc["enters"])
            if rows[i][1]["channel"]=="return":
                need(s in active,"cache-without-live",n)
                m,u=take("return",t)
                match(u,"cache-binding",m,seat=s,call=d["call"],target=active[s]["target"])
                acc["cache"].append([n,t,active[s]["seq"]])
                continue
            if rows[i][1]["channel"]=="actions":
                close(s,t,True)
            need(s not in active,"overlap",n)
            a,pre=take("before",t)
            need(s not in previous or previous[s]["outcome"]!="censored","post-censor",a)
            match(pre,"prior",a,seat=s,previous=previous.get(s))
            prev=previous[s]["seq"] if s in previous else None
            if prev is not None:
                acc["tickets"][-1]["delivered"]=[a,t]
            w,desc=take("route_inputs",t)
            wire=desc["wire"]
            h=sha(wire.encode())
            match(desc,"wire-hash",w,binding=h)
            parsed=parse(wire)
            ctx,pkt=parsed["context"],parsed["packet"]
            legal=[row["id"] for row in pkt["rows"]]
            need(legal and len(legal)==len(set(legal)) and pkt["version"]=="route-descriptor/1"
                 and all(numbers(row["values"],6) for row in pkt["rows"]),"unsupported-list",w)
            seq=len(acc["tickets"])+1
            match(ctx,"context",w,game=g,opening=j["opening"],geometry=j["geometry"],seat=s,seq=seq,
                  call=seq,frame=t,origin=d["origin"],legal=legal)
            rn,r=take("ranks",t)
            match(r,"rank-binding",rn,episode=g,seat=s,id=acc["actor"],frame=t,seq=seq,
                  room=d["origin"],legal=legal,previousSeq=prev)
            need(numbers(r["scores"],len(legal)),"scores",rn)
            idx=r["scores"].index(max(r["scores"]))
            target=legal[idx]
            match(r,"rank-original",rn,original=target)
            match(r["pick"],"pick",rn,actual=target)
            need(choice<len(game["choices"]),"missing-choice",rn)
            line=game["choices"][choice]
            choice+=1
            event=ev[line-1]
            match(event,"clock-choice",line,tick=t)
            match(event["data"],"event-choice",line,n=choice,index=idx,target=target)
            if life:
                ticket=dict(game=g,seat=s,seq=seq,call=seq,frame=t,binding=h)
                match(event["data"],"N-ticket",line,ticket=ticket,nIndex=idx,original=target,source="native-route-v6")
                match(ev[line-2],"proposal",line-1,kind="proposal",tick=t)
                match(ev[line-2]["data"],"proposal-ticket",line-1,ticket=ticket,mask=[True]*len(legal),sample=None)
                match(ev[line-3],"life-ticket",line-2,kind="life_request",tick=t)
                match(ev[line-3]["data"],"life-seat",line-2,id=acc["actor"],slot=SEATS.index(s),seq=seq)
            else:
                need(wire.count(',"packet":')==1 and wire.endswith("}"),"packet-format",w)
                match(event["data"],"packet-choice",line,count=len(legal),
                      input=sha(wire.split(',"packet":')[1][:-1].encode()))
            ex,e=take("execution",t)
            match(e,"execution",ex,seat=s,seq=seq,goal=target,origin=d["origin"],legal=legal)
            m,u=take("return",t)
            match(u,"return",m,seat=s,call=d["call"],target=target)
            rec=dict(enter=n,before=a,descriptor=w,rank=rn,eventChoice=line,execution=ex,seq=seq,
                     call=d["call"],start=t,previous=prev,legal=legal,origin=d["origin"],target=target,
                     issued=None,callbacks=0,delivered=None,firstCallback=None,lastCallback=None)
            acc["tickets"].append(rec)
            active[s]=rec
        elif channel=="seek_enter":
            need(s in active,"unbound-seek",n)
            rec=active[s]
            take(channel,t)
            match(d,"seek-ticket",n,active=rec["seq"],goal=rec["target"])
            for k in ("callback","callback_return","seek_return"):
                m,u=take(k,t)
                match(u,k+"-binding",m,seat=s,seq=rec["seq"],goal=rec["target"])
            rec["callbacks"]+=1
            if rec["issued"] is None:
                rec["issued"],rec["firstCallback"]=t,n+1
            rec["lastCallback"]=n+1
        elif channel=="switches":
            need(s in active,"switch",n)
            match(d,"switch-binding",n,episode=g,seq=active[s]["seq"],frame=t)
            take(channel,t)
            acc["switches"].append(n)
        elif channel=="actions":
            close(s,t,False)
        else:
            need(False,"unsupported-"+channel,n)
    need(not active,"dangling-action",g)
    eq(choice,len(game["choices"]),"extra-choice",g)
    match(rows[-3][1]["data"],"closure",g,end=end,sampled=end,lost=False,fallbacks=0,
          counts={s:len(v["tickets"]) for s,v in seats.items()})
    for s,v in seats.items():
        tickets=v["tickets"]
        firsts=[q for q in tickets if q["delivered"]]
        v.update(fresh=len(tickets),cached=len(v["cache"]),issued=sum(q["issued"] is not None for q in tickets),
                 closed=len(tickets),delivered=len(firsts),callbacks=sum(q["callbacks"] for q in tickets),
                 firstCache=v["cache"][:1],firstDelivery=[q["delivered"] for q in firsts[:1]])
        need(v["enters"]==v["cached"]+v["fresh"],"call-balance",s)
    game.update(runtime=[rows[0][0],rows[-1][0]],closure=rows[-3][0],seats=seats,
                openAtEnd=len(active),unclaimedReceipts=sum(q["delivered"] is None for v in seats.values()
                                                         for q in v["tickets"]))


def audit(b,expected):
    need(pin(b)==expected,"manifest")
    need(b["schema"]=="resident-boundary/1","schema")
    result=timeline(b)
    rows=list(enumerate(b["runtime"],1))
    starts=[i for i,(_,x) in enumerate(rows) if x["channel"]=="starts"]
    need(starts and starts[0]==0 and len(starts)==len(b["jobs"]),"runtime-split")
    for g,j,left,right in zip(result["games"],b["jobs"],starts,starts[1:]+[len(rows)]):
        ledger(b,g,j,rows[left:right])
    for k in SIDES:
        eq(b["sidecars"][k],[x["data"] for _,x in rows if x["channel"]==k],"sidecar",k)
    return result
