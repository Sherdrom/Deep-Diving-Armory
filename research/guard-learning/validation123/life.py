"""Forward pass. Death takes effect at the event, never at loss of vision or removal."""
from math import isfinite
from origin import check,eq,fields


def state(x,n):
    check(set(x)==set("id hull lastattacker dead down captured".split()) and
          all(type(x[k]) is int for k in ("id","hull","lastattacker")) and
          all(type(x[k]) is bool for k in ("dead","down","captured")),"state-shape",n)


def raw_actor(line,cell,position,n):
    words=line.split()
    kv=dict(x.split("=",1) for x in words[1:])
    check(words[0]=="DDARAID" and len(kv)==len(words)-1,"raw-row",n)
    kv.pop("demand",None)
    check(kv.pop("removed")=="False" and cell["removed"] is False,"raw-removed",n)
    loss=float(kv.pop("entrantVitalityLoss"))
    check(isfinite(loss) and loss==float(cell["loss"]),"loss",n)
    eq(position,cell["position"],"direct-position",n)
    s=cell["state"]
    state(s,n)
    check(not s["dead"] and s["hull"]==position["hull"] and s["id"]==position["id"],"live-state",n)
    eq(kv,{k:str(v) for k,v in s.items()},"raw-state",n)
    return s


def forward(E,job,slots):
    g=job["episode"]
    st=slots["stage"]
    e=E[st]
    ids=e["data"]["ids"]
    last=slots["life_endpoint"]
    mode=None
    deaths={}
    removed={}
    refs={}
    orders=[]
    motion={}
    polls={}
    direct=[0]*3
    down=[0]*3
    seen=[0]*3
    required=False
    tick=-1
    qualified=-1
    terminal=None
    for n in range(st+1,last+1):
        x=E[n]
        t,d,k=x["tick"],x["data"],x["kind"]
        if terminal is not None:
            check(n==last and k=="life_endpoint" and t==tick,"late-end",n)
            fields(d,"terminal",n,terminal=True,win=terminal,states=live,refs=keys,decisions=len(orders))
            break
        if k=="life_sample":
            check(required and t==tick and t==30*len(polls),"poll-order",n)
            required=False
            eq(d["refs"],keys,"poll-refs",n)
            check(len(d["raw"])==len(d["positions"])==len(active) and d["bodies"]>0,"poll-size",n)
            live=[]
            for j,i in enumerate(active):
                s=raw_actor(d["raw"][j],d["positions"][j],positions[j],n)
                direct[i]+=1
                down[i]+=int(s["down"])
                live.append(s)
            if not t:
                eq([v["hull"] for v in live],job["rooms"],"opening-hulls",n)
                check(not any(v["down"] or v["lastattacker"] or v["captured"] for v in live),"opening",n)
            for field,lim in (("global",1e-7),("round",.015),("physics",1e-5)):
                check(abs(d[field]-e["data"][field]-t/60)<lim,"sample-clock",f"{n}/{field}")
            entrant=deaths[2][1] if 2 in deaths else live[active.index(2)]
            win=(entrant["down"] or entrant["dead"]) and entrant["lastattacker"] in ids[:2]
            if win or entrant["dead"] or (0 in deaths and 1 in deaths) or t==5400:
                terminal=win
            polls[t]=n
            continue
        check(not required and t==tick+1 and 0<=t<=5400,"motion-order",n)
        if k=="eligibility":
            check(qualified==tick,"qualifier-order",n)
            qualified=t
            fields(d,"ineligible",n,declared=True,sandbox=True,clients=0,member=False)
            want="outside-crew" if d["manager"] else "no-manager"
            check((not d["manager"] or d["bots"]=="Normal") and d["mode"]==want and
                  mode in (None,want),"life-mode",n)
            mode=want
        elif k=="life_start":
            check(not t and qualified==0,"life-start",n)
            fields(d,"life-roster",n,episode=g,ids=ids,mode=mode,rule="n8-single-life/1")
        elif k=="life_end":
            i=d["key"]["slot"]
            check(type(i) is int and 0<=i<3 and t>0 and i not in deaths,"duplicate-death",n)
            eq(d["key"],dict(id=ids[i],tick=t,slot=i),"death-key",n)
            state(d["state"],n)
            check(d["same"] is True and d["state"]["dead"] is True and d["state"]["id"]==ids[i],
                  "death-identity",n)
            deaths[i]=(n,d["state"])
            refs[i]=d["key"]
        elif k=="life_removed":
            i=d["key"]["slot"]
            check(i in deaths and i not in removed and refs[i]==d["key"],"unproven-removal",n)
            removed[i]=n
        elif k=="life_request":
            i=d["slot"]
            check(i in (0,1) and i not in deaths and t>0,"post-death-request",n)
            check(ids[i]==d["id"],"request-id",n)
            for m,kind in ((n+1,"proposal"),(n+2,"choice")):
                fields(E[m],"ticket-order",m,kind=kind,tick=t)
                fields(E[m]["data"]["ticket"],"event-ticket",m,game=g,seat=f"h{i}",seq=d["seq"],frame=t)
            orders.append(n)
        elif k in ("proposal","choice"):
            check(orders and orders[-1]+(1 if k=="proposal" else 2)==n,"orphan-choice",n)
        elif k=="life_motion":
            check(qualified==t and slots["life_start"]<n,"eligibility-gap",n)
            tick=t
            motion[t]=n
            keys=[refs[i] for i in sorted(refs)]
            eq(d["refs"],keys,"motion-refs",n)
            active=[i for i in range(3) if i not in refs]
            positions=d["positions"]
            eq([p["id"] for p in positions],[ids[i] for i in active],"motion-id",n)
            for j,i in enumerate(active):
                check(isfinite(positions[j]["x"]) and isfinite(positions[j]["y"]),"coordinate",n)
                seen[i]+=1
            required=t%30==0
        else:
            check(False,"unexpected-life",n)
    check(terminal is not None and not required and max(polls)==tick,"missing-first-end",last)
    ends=[]
    for i,(n,_) in sorted(deaths.items()):
        t=refs[i]["tick"]
        rm=removed.get(i)
        rt=E[rm]["tick"] if rm else None
        ends.append(dict(key=refs[i],death=n,lastLiveMotion=motion[t-1],firstRef=motion[t],
            lastLivePoll=polls[(t-1)//30*30],firstRefPoll=polls[((t+29)//30)*30],
            removed=rm,removedFrame=rt,delay=rt-t if rm else None,
            removalBoundary=[motion.get(v) for v in (rt-1,rt,rt+1)] if rm else None,
            refsBeforeRemoval=rt-t if rm else tick-t+1,refsFromRemoval=tick-rt+1 if rm else 0))
    return dict(end=tick,endpoint=last,terminalFlag=terminal,finalPoll=polls[tick],polls=len(polls),
                eligibility=qualified+1,frames=len(motion),motionDirect=seen,motionRefs=[len(motion)-v for v in seen],
                rawDirect=direct,rawRefs=[len(polls)-v for v in direct],downOnly=down,ends=ends,requests=orders)
