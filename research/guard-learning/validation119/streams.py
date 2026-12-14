"""Two independent ways to attribute native callback rows to ranked executions."""
from collections import Counter,defaultdict
from source import require,match,SEATS


def envelope(raw,game,T,ids):
    require(raw[0]["channel"]=="starts" and raw[0]["frame"]==0 and
            [r["channel"] for r in raw[-3:]]==["closure","senses","positions"],"journal ends")
    match(raw[0]["data"],"starts",episode=game,ids=ids[:2])
    last=0
    for n,x in enumerate(raw,1):
        t=x["frame"]
        require(x["episode"]==game and x["ordinal"]==n and type(t)==int and last<=t<=T and
                (1<=t or n==1),"order:"+str(n))
        last=t
    for x in raw[-3:]:
        require(x["frame"]==T and x["data"]["episode"]==game,"final frame")
    match(raw[-3]["data"],"closure",end=T,sampled=T,lost=False,fallbacks=0)


def scan(raw,tickets,game,ids,T):
    """Line-ordered state machine. Callbacks belong to the live execution at dispatch."""
    envelope(raw,game,T,ids)
    active={s:[] for s in SEATS}
    latest=dict.fromkeys(SEATS)
    outer=Counter()
    count=Counter()
    rank=Counter()
    records={}
    cache=[]
    switches=[]
    masks={s:bytearray(T+1) for s in SEATS}
    windows={s:bytearray(T+1) for s in SEATS}
    p=1
    def take(tag):
        nonlocal p
        r=raw[p]
        require(r["channel"]==tag and r["frame"]==t,"expected "+tag+":"+str(p+1))
        p+=1
        return r["data"]
    def finish(owner=None):
        a=take("actions")
        s=a["actor"]
        require((owner is None or s==owner) and active[s],"orphan closure")
        key=active[s].pop(0)
        rec=records[key]
        start=raw[rec["execution"]-1]
        x=start["data"]
        sent=rec["callbacks"]
        match(a,"closure:"+str(p),episode=game,seq=key[1],origin=x["origin"],target=x["goal"],
              legal=x["legal"],start=start["frame"],end=t,previousSeq=rec["previous"],
              requests=len(sent),issued=raw[sent[0]-1]["frame"] if sent else None)
        rec["close"]=p
        if rec["input"] and sent:
            for f in range(a["issued"],t+1):
                windows[s][f]=1
    def begin(s,goal,origin,inp,previous):
        x=take("execution")
        count[s]+=1
        key=(s,count[s])
        match(x,"start:"+str(p),seat=s,seq=key[1],goal=goal,origin=origin,
              legal=tickets[inp]["legal"] if inp else None)
        active[s].append(key)
        records[key]=dict(execution=p,input=inp,source=latest[s],callbacks=[],close=None,
                          received=None,previous=previous)

    while p<len(raw)-3:
        t=raw[p]["frame"]
        tag=raw[p]["channel"]
        if tag=="actions":
            finish()
        elif tag=="switches":
            d=take(tag)
            s=d["actor"]
            require(active[s] and active[s][-1]==(s,d["seq"]) and d["episode"]==game
                    and d["frame"]==t,"switch")
            switches.append(p)
        elif tag=="seek_enter":
            d=take(tag)
            s=d["seat"]
            goal=d["goal"]
            require(latest[s] and tickets[latest[s]]["target"]==goal and
                    d["active"]==(count[s] if active[s] else 0),"seek:"+str(p))
            if not active[s]:
                begin(s,goal,d["origin"],None,None)
            key,=active[s]
            r=records[key]
            require(raw[r["execution"]-1]["data"]["goal"]==goal,"dispatch target")
            cb=take("callback")
            match(cb,"callback:"+str(p),seat=s,seq=key[1],goal=goal)
            calls=r["callbacks"]
            require(not calls or raw[calls[-1]-1]["frame"]<t,"duplicate dispatch")
            calls.append(p)
            require(take("callback_return")==cb and take("seek_return")==cb,"incomplete dispatch")
            if r["input"]:
                masks[s][t]=1
        else:
            d=take("enter")
            s=d["seat"]
            outer[s]+=1
            require(d["call"]==outer[s],"outer")
            if raw[p]["channel"]=="return":
                require(latest[s] is not None,"unbound cache")
                cache.append([p,latest[s]])
                target=tickets[latest[s]]["target"]
            else:
                if raw[p]["channel"]=="actions":
                    finish(s)
                before=take("before")
                previous=None
                if count[s] and not active[s]:
                    rec=records[s,count[s]]
                    previous=raw[rec["close"]-1]["data"]
                    require(rec["received"] is None and previous["outcome"]!="censored","bad delivery")
                    rec["received"]=p
                match(before,"before:"+str(p),seat=s,previous=previous)
                take("route_inputs")
                q=tickets[p]
                n=p
                rank[s]+=1
                match(q,"ticket:"+str(n),seat=s,call=rank[s],seq=count[s]+1,frame=t,origin=d["origin"])
                target=q["target"] or None
                latest[s]=n if target else None
                prev=previous["seq"] if previous else None
                rk=take("ranks")
                match(rk,"rank:"+str(p),episode=game,id=ids[SEATS.index(s)],seat=s,room=q["origin"],
                      frame=t,seq=count[s]+1,legal=q["legal"],previousSeq=prev)
                match(rk["pick"],"pick",actual=q["target"],status="external")
                if target:
                    begin(s,target,d["origin"],n,prev)
                    if len(active[s])>1:
                        finish(s)
            match(take("return"),"return",seat=s,call=outer[s],target=target)
    require(not any(active.values()) and sum(rank.values())==len(tickets),"not closed")
    match(raw[-3]["data"],"counts",counts={s:count[s] for s in SEATS})
    sets=lambda m:{s:{i for i,v in enumerate(m[s]) if v} for s in SEATS}
    return records,cache,switches,sets(masks),sets(windows)


def index(raw,tickets,game,ids,T):
    """Reverse join. Match each closure to one execution then enumerate its independent
    callback and before indexes. Build interval masks with sets rather than a clock scan."""
    envelope(raw,game,T,ids)
    by=defaultdict(list)
    consumed=set()
    for row in raw[1:-3]:
        by[row["channel"]].append(row["ordinal"])
    def get(i,label):
        require(1<i<=len(raw)-3 and raw[i-1]["channel"]==label and i not in consumed,
                "unexpected or reused "+label+":"+str(i))
        consumed.add(i)
        return raw[i-1]["data"]
    def tick(i):
        return raw[i-1]["frame"]
    def key(i):
        d=raw[i-1]["data"]
        return d.get("seat",d.get("actor")),d["seq"]
    def unique(label):
        result={key(i):i for i in by[label]}
        require(len(result)==len(by[label]),"duplicate "+label)
        return result
    starts=unique("execution")
    ends=unique("actions")
    require(starts.keys()==ends.keys(),"unequal execution and closure sets")
    callbacks=defaultdict(list)
    for ln in by["callback"]:
        callbacks[key(ln)].append(ln)
    receives={}
    for ln in by["before"]:
        d=raw[ln-1]["data"]
        if d["previous"] is not None:
            k=d["seat"],d["previous"]["seq"]
            require(k in ends and ends[k]<ln and k not in receives and
                    raw[ends[k]-1]["data"]==d["previous"] and d["previous"]["outcome"]!="censored",
                    "receipt:"+str(ln))
            receives[k]=ln
    masks={s:set() for s in SEATS}
    windows={s:set() for s in SEATS}
    records={}
    outer=Counter()
    calls=Counter()
    cache=[]
    ranks={}
    for ln in by["enter"]:
        d=get(ln,"enter")
        s=d["seat"]
        require(s in SEATS,"seat")
        outer[s]+=1
        require(outer[s]==d["call"],"outer order")
        j=ln+1
        if raw[j-1]["channel"]=="return":
            inp=max(n for n,q in tickets.items() if n<ln and q["seat"]==s)
            target=tickets[inp]["target"]
            require(target,"empty cache")
            cache.append([ln,inp])
        else:
            if raw[j-1]["channel"]=="actions":
                require(key(j)[0]==s,"cross-seat close")
                j+=1
            b=get(j,"before")
            inp=j+1
            get(inp,"route_inputs")
            q=tickets[inp]
            calls[s]+=1
            seq=1+sum(k[0]==s and i<ln for k,i in starts.items())
            match(q,"join:"+str(inp),seat=s,origin=d["origin"],frame=tick(ln),seq=seq,call=calls[s])
            prev=seq-1 if seq>1 and ends[s,seq-1]<j else None
            require(b["seat"]==s and (not prev and b["previous"] is None or
                    prev and receives.get((s,prev))==j),"before index")
            rk=get(inp+1,"ranks")
            match(rk,"ranks",episode=game,seat=s,frame=tick(ln),seq=seq,room=d["origin"],
                  id=ids[SEATS.index(s)],legal=q["legal"],previousSeq=prev)
            target=q["target"]
            match(rk["pick"],"selected",actual=target,status="external")
            j=inp+2
            if target:
                require(starts[s,seq]==j,"rank to execution")
                ranks[s,seq]=inp
                j+=1
                if raw[j-1]["channel"]=="actions":
                    require(key(j)==(s,seq-1),"replacement order")
                    j+=1
        match(get(j,"return"),"return",seat=s,call=d["call"],target=target or None)
        require(tick(j)==tick(ln),"split call")
    require(set(tickets)==set(by["route_inputs"]),"input set")
    for s in SEATS:
        keys=sorted(k for k in starts if k[0]==s)
        require(keys==[(s,n) for n in range(1,len(keys)+1)] and
                all([ix[k] for k in keys]==sorted(ix[k] for k in keys) for ix in (starts,ends)),
                "sequence")
        require(len(keys)==raw[-3]["data"]["counts"][s],"seat count")
    for k,j in ends.items():
        s,n=k
        i=starts[k]
        x=get(i,"execution")
        a=get(j,"actions")
        inp=ranks.get(k)
        src=max(m for m,q in tickets.items() if q["seat"]==s and m<i)
        q=tickets[src]
        callsHere=callbacks[k]
        prev=None
        require(i<j and q["target"]==x["goal"] and q["target"]>0,"source")
        if inp:
            require(inp==src and q["seq"]==n and x["legal"]==q["legal"] and
                    x["origin"]==q["origin"],"rank")
            prev=raw[inp]["data"]["previousSeq"]
        else:
            require(x["legal"] is None and callsHere and callsHere[0]==i+1
                    and n>1 and ends[s,n-1]<i,"restore")
        match(a,"actions:"+str(j),episode=game,start=tick(i),end=tick(j),target=x["goal"],
              origin=x["origin"],legal=x["legal"],previousSeq=prev,requests=len(callsHere),
              issued=tick(callsHere[0]) if callsHere else None)
        frames=set()
        for b in callsHere:
            cb=get(b,"callback")
            seek=b-2 if (not inp and b==i+1) else b-1
            se=get(seek,"seek_enter")
            match(se,"seek",seat=s,goal=x["goal"],active=0 if seek<i else n)
            if seek<i:
                require(se["origin"]==x["origin"],"restore origin")
            require(i<b<j-2 and tick(seek)==tick(b+2) and cb==x_subset(x) and tick(b) not in frames
                    and get(b+1,"callback_return")==get(b+2,"seek_return")==cb,"dispatch:"+str(b))
            frames.add(tick(b))
        if inp and frames:
            masks[s]|=frames
            windows[s].update(range(min(frames),tick(j)+1))
        records[k]=dict(execution=i,input=inp,source=src,callbacks=callsHere,close=j,
                        received=receives.get(k),previous=prev)
    for i in by["switches"]:
        d=get(i,"switches")
        k=key(i)
        require(starts[k]<i<ends[k] and d["frame"]==tick(i) and d["episode"]==game
                and k[1]==max(n for (s,n),j in starts.items() if s==k[0] and j<i),"switch ownership")
    require(consumed==set(range(2,len(raw)-2)),"unexplained rows")
    return records,cache,by["switches"],masks,windows


def x_subset(x):
    return {k:x[k] for k in ("seat","seq","goal")}
