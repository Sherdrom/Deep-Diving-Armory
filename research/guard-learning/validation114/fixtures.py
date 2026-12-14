"""Hand-authored ledger examples. No game, simulation, or native observations."""
import json
import math
from copy import deepcopy
from pathlib import Path

from check import MODEL, STATE, VERSION, RULE, COLS, SEATS, enc, digest, sha

# These are static test vectors, in legal order. No trajectory was replayed.
A = [.6, 0., 0., .5, .5, .4]
B = [.5, 1., 1., .5, .5, .4]
C = [.35, .1, .1, .5, .6, .6]
D = [.3, .9, 1., .5, .6, .6]
E = [.2, .7, .7, .5, .5, .4]
NAMES = ("joined", "parallel", "loss", "quiet")


def scripted(model, kind):
    # Two complete alternatives with the same dummy key. Never aggregate them.
    busy=kind in ("joined","parallel")
    game="fixture-114-"+("paired" if busy else kind)
    actors=[7001,7002,7003]
    pid=900001
    origin=10
    meta=dict(schema=VERSION,episode=game,journal="journal",actors=actors,pid=pid,
              origin="handwritten",seed=114,opening="handwritten-114",geometry="dummy:10:20")
    job=dict(episode=game,lifeRule=RULE,mode="N",seed=114,opening=meta["opening"],geometry=meta["geometry"])
    events,rt,qs,death,samples=[],[],[],[],[]
    known={}
    refs=[]
    def event(k,t,**d):
        events.append(dict(pid=pid,game=game,kind=k,tick=t,worlds=t+180,wall=len(events)/100.,data=d))
        return len(events)
    def row(k,t,**d):
        rt.append(dict(episode=game,ordinal=len(rt)+1,frame=t,channel=k,data=d))
        return len(rt)
    def pos(id):
        return dict(id=id,hull=10,x=0.,y=0.,path=0)
    def state(id,dead=False,down=False,lastattacker=0):
        return dict(id=id,hull=10,dead=dead,down=down,captured=False,lastattacker=lastattacker)
    def end(slot,t):
        id=actors[slot]
        d=dict(key=dict(slot=slot,id=id,tick=t),state=state(id,dead=True),same=True,cause=None,killer=None)
        death.append(dict(d,line=event("life_end",t,**d)))
        refs.append(d["key"])
    def score(rows,draw):
        # Double-precision wire producer, separate from the decimal checker.
        w=model["theta"]
        def l(w,x):
            v=0.
            for j,a in enumerate(x):
                v+=w[j]*a
            return v
        base=[l(model["base"],x) for x in rows]
        z=[base[i]+l(w[56:],[math.tanh(l(w[7*h:],x)+w[7*h+6]) for h in range(8)])
           for i,x in enumerate(rows)]
        def sample(vals):
            a=[math.exp(x-max(vals)) for x in vals]
            prob=[x/math.fsum(a) for x in a]
            picked=next((i for i in range(len(vals)) if draw<math.fsum(prob[:i+1])),len(vals)-1)
            return dict(scores=vals,probabilities=prob,greedy=vals.index(max(vals)) if vals else -1,
                        index=picked,probability=prob[picked] if vals else 0.)
        return sample(z),sample(base)
    def choice(t,s,call,seq,rows,received=None):
        i=len(qs)
        seat=SEATS[s]
        legal=list(range(30,30+len(rows)))
        mask=[True]*len(rows)
        ctx=dict(game=game,seat=seat,frame=t,call=call,seq=seq,opening=meta["opening"],
                 geometry=meta["geometry"],origin=origin,legal=legal)
        packet=dict(version="route-descriptor/1",rows=[dict(id=k,values=x) for k,x in zip(legal,rows)])
        wire=enc(dict(context=ctx,packet=packet)).decode().strip()
        binding=sha(wire.encode())
        ticket=dict(game=game,seat=seat,call=call,seq=seq,frame=t,binding=binding)
        number=160+i
        draw=(int(sha(("sample/110/%d"%number).encode())[:13],16)+.5)/4503599627370496
        ev,z=score(rows,draw)
        idx=ev["index"]
        goal=legal[idx] if rows else 0
        original=legal[0] if rows else 0
        event("life_request",t,slot=s,id=actors[s],seq=seq)
        neural=event("neural",t,ticket=ticket,policy=MODEL,maskHash=sha(enc(mask).strip()),
                     counter=number,draw=draw,legacy=z["greedy"],index=idx,target=goal,
                     probability=ev["probability"],evaluation=ev)
        picked=event("choice",t,n=i+1,ticket=ticket,index=idx,count=len(rows),target=goal,
                     nIndex=0 if rows else -1,original=original,policy=MODEL)
        row("enter",t,call=call,seat=seat,origin=origin)
        previous=deepcopy(received["closure"]) if received else None
        before=row("before",t,seat=seat,previous=previous)
        if received:
            received["action"].update(receivedAt=before,receivedFrame=t)
            received["nextInput"]=before+1
        inp=row("route_inputs",t,wire=wire,binding=binding)
        rank=row("ranks",t,seat=seat,episode=game,seq=seq,frame=t,id=actors[s],legal=legal,original=original,
                 scores=[0]*len(rows),room=origin,pick=dict(actual=goal,status="external"),
                 previousSeq=previous["seq"] if previous else None)
        ex=None
        if legal:
            ex=row("execution",t,seat=seat,seq=seq,origin=origin,goal=goal,legal=legal)
        ret=row("return",t,call=call,seat=seat,target=goal or None)
        q=dict(seat=seat,seq=seq,frame=t,call=call,mask=mask,wire=binding,context=ctx,packet=packet,previous=previous,
               input=inp,rank=rank,before=before,returnLine=ret,choice=picked,neural=neural,original=original,
               count=len(rows),pg=len(rows)>1,consumed=idx,index=idx,target=goal,ticket=digest(ticket),
               ticketData=ticket,legacy=z["greedy"],greedy=ev["greedy"],probability=ev["probability"],
               zeroIndex=z["index"],zeroTarget=legal[z["index"]] if legal else 0,different=idx!=z["index"],
               counter=number,draw=draw,feedbackChain=False,callbacks=[],closure=None,action=None,
               errors=dict(scores=0.,probabilities=0.))
        qs.append(q)
        if legal:
            known[s,seq]=(t,goal,legal,ex,q)
        return q

    def finish(s,n,t,issued):
        begin,g,legal,ex,q=known[s,n]
        a=SEATS[s]
        cb=[]
        if issued:
            row("seek_enter",begin,seat=a,active=n,origin=origin,goal=g)
            for k in ("callback","callback_return","seek_return"):
                ln=row(k,begin,seat=a,goal=g,seq=n)
                if k=="callback":cb.append(ln)
        close=dict(episode=game,actor=a,seq=n,target=g,origin=origin,legal=legal,start=begin,end=t,
                   issued=begin if issued else None,requests=len(cb),outcome="interrupted",reason="policy_change",
                   lastRoom=10,openPath=0,previousSeq=None,roomChanges=0,samples=1,unreachable=0)
        line=row("actions",t,**close)
        if q:
            q["callbacks"]=cb
            q["closure"]=close
            q["action"]=dict(seat=a,seq=n,execution=ex,frame=begin,close=line,end=t,target=g,
                      firstCallback=cb[0] if cb else None,lastCallback=cb[-1] if cb else None,requests=len(cb),
                      issued=close["issued"],outcome=close["outcome"],reason=close["reason"],index=q["index"],
                      count=q["count"],input=q["input"],rank=q["rank"],choice=q["choice"],receivedAt=None,
                      receivedFrame=None,valid=bool(cb and len(legal)>1),successor=None,full=False,original=q["original"])
    event("boot",0,fixture=True)
    event("binding",0,episode=game,cursor=160,policy=MODEL,state=STATE)
    clock={"round":0.,"global":0.,"physics":0.}
    event("stage",0,ids=actors,**clock)
    event("life_start",0,episode=game,rule=RULE,ids=actors,mode="no-manager")
    row("starts",0,episode=game,ids=actors[:2])
    for t in range(31):
        if t==1 and busy:
            choice(1,1,1,1,[])
        if t==2 and busy:
            earlier=choice(2,1,2,1,[C,D,E] if kind=="joined" else [A,B])
            finish(1,1,3,True)
        if t==4 and kind!="quiet":
            choice(4,0,1,1,[A,B])
            finish(0,1,4,False)
            end(0,4)
        if t==5 and kind!="quiet":
            event("life_removed",5,key=refs[0])
        if t==6 and busy:
            forced=choice(6,1,3,2,[B],earlier)
            finish(1,2,7,True)
        if t==6 and kind=="loss":
            choice(6,1,1,1,[C,D,E])
            finish(1,1,7,True)
        if t==8 and busy:
            g=forced["target"]
            ex=row("execution",8,seat="h1",seq=3,origin=origin,legal=None,goal=g)
            known[1,3]=(8,g,None,ex,None)
            finish(1,3,9,True)
        if t==10 and busy:
            choice(10,1,4,4,[B,A])
            finish(1,4,11,True)
        if t==29 and not busy:
            end(2,29)
        alive=[i for i in actors if i not in [ref["id"] for ref in refs]]
        bodies=[pos(i) for i in alive]
        event("life_motion",t,positions=bodies,refs=list(refs))
        if t in (0,30):
            raw=[]
            states=[]
            for i in alive:
                hit=t==30 and i==actors[2] and busy
                st=state(i,down=hit,lastattacker=actors[1] if hit else 0)
                raw.append("DDARAID "+" ".join(k+"="+str(v) for k,v in st.items())+
                           " removed=False entrantVitalityLoss=0.000")
                states.append(st)
            cells=[dict(position=x,state=y,removed=False,loss=0.) for x,y in zip(bodies,states)]
            samples.append(event("life_sample",t,raw=raw,positions=cells,refs=list(refs),bodies=3,
                                 **{k:t/60 for k in clock}))
    line=event("life_endpoint",30,states=states,refs=refs,terminal=True,win=busy,decisions=len(qs))
    verdict=dict(source="107/at90-single-life/1",ticks=30,win=busy,states=states,refs=refs,samples=samples,
                 complete=True,line=line)
    event("clear",30)
    event("done",30,cursor=160+len(qs))
    row("closure",30,counts={s:sum(key[0]==i for key in known) for i,s in enumerate(SEATS)},
        end=30,episode=game,fallbacks=0,lost=False,sampled=30)
    rec=dict(schema="ordered-six-episode/2",episode=game,pid=pid,actors=actors,seed=110,
             columns=COLS,model=MODEL,checkpoint=STATE,initialCursor=160,nextCursor=160+len(qs),
             requests=qs,source="fixture-only",trainable=False,verdict=verdict,deaths=death)
    receipt=dict(status="FIXTURE_ONLY",episode=game,result=dict(pid=pid,ids=actors,
                 states=dict(ticks=30,win=busy,terminal=True)),trainingEligible=False,updates=0)
    return json.loads(enc(dict(events=events,runtime=rt,meta=meta,record=rec,receipt=receipt,jobs=[job])))


def publish(path,data):
    path.mkdir()
    root=path/"evidence"
    (root/"journal").mkdir(parents=True)
    spec=data["meta"]
    docs={"jobs.json":data["jobs"],"source.json":dict(base="handwritten-114",scope="synthetic-only")}
    docs["freeze.json"]=dict(base="handwritten-114",fixture=True,cursor=160,seed=114,model=MODEL,state=STATE,
                            files={k:digest(v) for k,v in docs.items()})
    lines={k+".jsonl":b"".join(map(enc,data[k])) for k in ("events","runtime")}
    raw={k:sha(v) for k,v in lines.items()}
    docs["episode.json"]=dict(data["record"],evidence=raw)
    docs["receipt.json"]=dict(data["receipt"],record=digest(docs["episode.json"]),
                              freeze=digest(docs["freeze.json"]),raw=raw)
    bs={k:enc(v) for k,v in docs.items()}
    bs.update({"journal/"+k:v for k,v in lines.items()})
    for k,b in bs.items():
        (root/k).write_bytes(b)
    manifest=dict(spec,files={k:sha(v) for k,v in bs.items()})
    (path/"manifest.json").write_bytes(enc(manifest))
    return digest(manifest)


FAULTS = {
    "two-valid-streams": "stream-join",
    "wrong-episode": "journal-owner",
    "wrong-seat": "request-actor",
    "lost-before-death": "request-coverage",
    "death-first-same-tick": "dead-or-foreign-consumption",
    "forged-delivery": "action-binding",
    "receipt-from-peer": "unproved-delivery",
    "cache-as-draw": "policy-draw",
    "early-win-declared-late": "first-terminal",
    "skip-first-win": "first-terminal",
    "double-return": "duplicate-reward",
    "action-return": "duplicate-reward",
    "model-mismatch": "anchor",
    "fake-native": "source-class",
    "down-as-death": "unproven-death",
    "wrong-mask": "request-binding",
    "illegal-choice": "consumption",
    "wrong-probability": "behavior",
    "missing-callback-return": "callback",
    "wrong-closure": "close",
    "second-terminal": "event-clock",
    "clock-gap": "event-clock",
    "wrong-cursor-end": "cursor",
    "forged-eligibility": "permission"
}


def corrupt(name, cases):
    f=deepcopy(cases["joined"])
    r=f["record"]
    q=r["requests"]
    raw,e=f["runtime"],f["events"]
    previous=q[1]
    dead=q[2]
    ix=dead["neural"]-2
    death=r["deaths"][0]["line"]-1
    if name=="two-valid-streams":
        f["runtime"]=deepcopy(cases["parallel"]["runtime"])
    elif name=="wrong-episode":
        raw[1]["episode"]="fixture-114-loss"
    elif name=="wrong-seat":
        e[ix]["data"].update(slot=1,id=7002)
    elif name=="lost-before-death":
        del q[2]
    elif name=="death-first-same-tick":
        e.insert(ix,e.pop(death))
    elif name=="forged-delivery":
        dead["action"]["receivedAt"]=q[3]["before"]
    elif name=="receipt-from-peer":
        raw[q[3]["before"]-1]["data"]["previous"]=dead["closure"]
    elif name=="cache-as-draw":
        e[q[-1]["neural"]-1]["data"]["counter"]+=1
    elif name=="early-win-declared-late":
        r["verdict"]["ticks"]=60
        f["receipt"]["result"]["states"]["ticks"]=60
    elif name=="skip-first-win":
        e[r["verdict"]["line"]-1]["tick"]=31
        e[r["verdict"]["line"]-1]["worlds"]+=1
    elif name=="double-return":
        r["rewards"]=[1,1]
    elif name=="action-return":
        dead["reward"]=1
    elif name=="model-mismatch":
        r["model"]="0"*64
    elif name=="fake-native":
        f["meta"]["origin"]="native-development"
        r["source"]="native-development"
        f["receipt"]["status"]="PASS"
    elif name=="down-as-death":
        e[death]["data"]["state"].update(dead=False,down=True)
    elif name=="wrong-mask":
        previous["mask"][0]=False
    elif name=="illegal-choice":
        e[dead["choice"]-1]["data"]["index"]=2
    elif name=="wrong-probability":
        e[dead["neural"]-1]["data"]["evaluation"]["probabilities"][0]+=.01
    elif name=="missing-callback-return":
        raw[previous["callbacks"][0]]["data"]["seq"]=2
    elif name=="wrong-closure":
        raw[dead["action"]["close"]-1]["data"]["requests"]=1
    elif name=="second-terminal":
        e.insert(-2,deepcopy(e[-3]))
    elif name=="clock-gap":
        e[5]["worlds"]+=1
    elif name=="wrong-cursor-end":
        r["nextCursor"]+=1
    elif name=="forged-eligibility":
        f["receipt"]["trainingEligible"]=True
    else:
        raise KeyError(name)
    return f
