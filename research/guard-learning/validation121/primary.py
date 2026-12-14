"""Binary64 analytic push-forward in the actual, finite parent-to-child direction."""
import math
from sources import (PINS, MODELS, GAMES, EDGES, CLOCK, COUNTS, SIGN, EPS, OBS, need, fields,
                     same, read, enc, digest, sha, pair, real)


def inputs(wire,binding,game,seat,seq,frame):
    need(sha(wire.encode())==binding,"wire:binding")
    payload=read(wire)
    ctx=payload["context"]
    fields(ctx,"wire",game=game,seat=seat,seq=seq,frame=frame)
    rows=payload["packet"]["rows"]
    legal=ctx["legal"]
    need(2<=len(rows)==len(legal)<=64 and len(set(legal))==len(legal),"wire:domain")
    need([r["id"] for r in rows]==legal,"wire:order")
    fields(payload["packet"],"wire",version="route-descriptor/1")
    xs=[r["values"] for r in rows]
    need(all(len(x)==6 and all(real(v) and 0<=v<=1 for v in x) for x in xs),"wire:shape")
    return payload,xs


def tickets(i,data):
    ep,job,old,new,ev,rt,proof,witness=data
    game=GAMES[i]
    def rows(table,key,kind):
        return [(n,x) for n,x in enumerate(table,1) if x[key]==kind]
    wires=rows(rt,"channel","route_inputs")
    consumed=rows(ev,"kind","choice")
    neural=rows(ev,"kind","neural")
    n=CLOCK[i+1]-CLOCK[i]
    need(len(wires)==len(consumed)==len(neural)==len(rows(ev,"kind","life_request"))==n,
         game+":coverage")
    ids=set()
    counts={"h0":0,"h1":0}
    for j,((line,row),(decision,chosen)) in enumerate(zip(wires,consumed)):
        q=ep["requests"][j]
        u=proof[j]
        v=witness[j]
        no=CLOCK[i]+j
        key=f"{game}/{no}"
        obs=row["data"]
        binding=obs["binding"]
        nn,ne=neural[j]
        req=ev[nn-2]
        r=ne["data"]
        a=chosen["data"]
        t=row["frame"]
        s=r["ticket"]["seat"]
        need(s in counts and binding not in ids and nn+1==decision,key+":join")
        ids.add(binding)
        counts[s]+=1
        seq=counts[s]
        fields(row,key,episode=game,ordinal=line)
        fields(req,key,kind="life_request")
        fields(req["data"],key,slot=int(s[1]),seq=seq,id=ep["actors"][int(s[1])])
        for event in (req,ne,chosen):
            fields(event,key,game=game,tick=t,pid=ep["pid"])
        packet,xs=inputs(obs["wire"],binding,game,s,seq,t)
        ctx=packet["context"]
        fields(ctx,key,geometry=job["geometry"],opening=job["opening"],call=seq)
        tk=dict(game=game,seat=s,frame=t,seq=seq,call=seq,binding=binding)
        mask=[True]*len(xs)
        k=r["index"]
        need(type(k) is int and 0<=k<len(xs),key+":index")
        goal=ctx["legal"][k]
        draw=(int(sha(f"sample/110/{no}".encode())[:13],16)+.5)/2**52
        fields(r,key,policy=MODELS[i][0],ticket=tk,counter=no,draw=draw,
               maskHash=sha(enc(mask).strip()),target=goal)
        fields(a,key,policy=MODELS[i][0],ticket=tk,index=k,n=j+1,count=len(xs),target=goal)
        fields(q,key,context=ctx,packet=packet["packet"],wire=binding,ticketData=tk,ticket=digest(tk),
               mask=mask,pg=True,count=len(xs),counter=no,draw=draw,seat=s,seq=seq,frame=t,
               index=k,consumed=k,input=line,neural=nn,choice=decision,target=goal,probability=r["probability"])
        fields(rt[line],key,channel="ranks",episode=game,frame=t)
        rank=rt[line]["data"]
        fields(rank,key,seat=s,seq=seq,legal=ctx["legal"])
        fields(rank["pick"],key,actual=goal,status="external")
        act=q["action"]
        fields(rt[act["close"]-1],key,channel="actions",data=q["closure"])
        fields(q["closure"],key,actor=s,seq=seq,target=goal,outcome=act["outcome"],episode=game)
        if act["receivedAt"] is not None:
            delivery=rt[act["receivedAt"]-1]
            fields(delivery,key,channel="before")
            fields(delivery["data"],key,seat=s,previous=q["closure"])
        fields(u,key,counter=no,binding=binding)
        fields(v,key,counter=no,binding=binding,seat=s,frame=t,choice=decision,index=k,mask=digest(mask),
               matrix=digest(xs),input=line,count=len(xs),ticket=digest(tk),close=act["close"],
               outcome=act["outcome"],receivedAt=act["receivedAt"])
        ref=dict(counter=no,seat=s,frame=t,input=line,choice=decision)
        meta=dict(ref,binding=binding,index=k,K=len(xs),mask=digest(mask),matrix=digest(xs),
                  receivedAt=act["receivedAt"],outcome=act["outcome"])
        yield ref,meta,xs,r,u["gradient"]
    same(list(counts.values()),list(COUNTS[i]),game+":seats")


def dot(a,b):
    val=0.
    for x,y in zip(a,b):
        val+=x*y
    return val


def score(m,xs,direction=None):
    w=m["theta"]
    scores=[]
    tangent=[]
    for x in xs:
        h=[math.tanh(dot(x,w[j:j+6])+w[j+6]) for j in range(0,56,7)]
        scores.append(dot(m["base"],x)+dot(w[56:],h))
        if direction is not None:
            tangent.append(math.fsum(direction[56+l]*y+w[56+l]*(1-y*y)*
                           (math.fsum(a*b for a,b in zip(x,direction[l*7:l*7+6]))+direction[l*7+6])
                           for l,y in enumerate(h)))
    return scores,tangent


def softmax(logits):
    peak=max(logits)
    w=[math.exp(x-peak) for x in logits]
    z=math.fsum(w)
    return [x/z for x in w]


def drift(p,q):
    return dict(TV=math.fsum(abs(x-y) for x,y in zip(p,q))/2,
                KL=math.fsum(x*(math.log(x)-math.log(y)) for x,y in zip(p,q)))


def split(s,t,ds,a):
    need(len(s)==len(t)==len(ds)>0 and type(a) is int and 0<=a<len(s),"shape")
    p,q=softmax(s),softmax(t)
    d=[y-x for x,y in zip(s,t)]
    mean=math.fsum(x*y for x,y in zip(p,d))
    b=d[a]-mean
    l=ds[a]-math.fsum(x*y for x,y in zip(p,ds))
    kl=drift(p,q)["KL"]
    actual=math.log(q[a])-math.log(p[a])
    need(kl>=-EPS and abs(actual-(b-kl))<=EPS,"log-identity")
    return dict(chosenDelta=d[a],oldMeanDelta=mean,L=l,remainder=b-l,B=b,KL=kl,
                change=actual,logOld=math.log(p[a]),logNew=math.log(q[a]))


def original(s,r,x):
    p=softmax(s)
    v=r["evaluation"]
    a=next((i for i in range(len(p)) if math.fsum(p[:i+1])>r["draw"]),len(p)-1)
    fields(v,x,index=a,greedy=s.index(max(s)),probability=r["probability"])
    need(a==r["index"] and len(s)==len(v["scores"])==len(v["probabilities"]) and
         v["probabilities"][a]==r["probability"],x+":selection")
    errs={name:max(abs(y-z) for y,z in zip(seq,v[name])) for name,seq in (("scores",s),("probabilities",p))}
    need(max(errs.values())<=OBS,x+":behavior")
    return errs


def summarize(rows,sign):
    n=len(rows)
    result={k:math.fsum(x[k] for x in rows)/n for k in
            ("chosenDelta","oldMeanDelta","L","remainder","B","KL","change","logOld","logNew")}
    aligned={k:sign*result[k] for k in ("L","remainder","B","change")}
    aligned["minusKL"]=-sign*result["KL"]
    need(abs(aligned["L"]+aligned["remainder"]+aligned["minusKL"]-aligned["change"])<=EPS,"signed")
    return dict(n=n,raw=result,aligned=aligned)


def classify(r):
    if any(abs(r[k])<=EPS for k in ("L","change","B")):
        return "BORDERLINE"
    if r["L"]<0 or r["change"]>0:
        return "NO_POSITIVE_TO_NEGATIVE"
    return "KL_EXCEEDS_POSITIVE_B" if r["B"]>0 else "B_ALREADY_NEGATIVE"


def cell(entries):
    out={}
    for k in ("TV","KL"):
        high=max(x[k] for _,x in entries)
        need(high>=-EPS,"distance")
        out[k]=dict(mean=math.fsum(x[k] for _,x in entries)/len(entries),maximum=high,
                    at=next(ref for ref,x in entries if x[k]==high))
    return out


def audit():
    sources=[pair(i) for i in range(3)]
    transitions=[(a,b,[y-x for x,y in zip(a["theta"],b["theta"])]) for _,_,a,b,*_ in sources]
    details={}
    cross={}
    sums={}
    checks=dict(scores=0.,probabilities=0.,tangentDot=0.,identity=0.)
    for i,data in enumerate(sources):
        game=GAMES[i]
        path=[]
        cells={e:[] for e in EDGES}
        for ref,meta,xs,r,grad in tickets(i,data):
            # Cross rows receive features and anonymous source indices, no labels or actions.
            for j,(old,new,direction) in enumerate(transitions):
                s,tan=score(old,xs,direction if i==j else None)
                t,_=score(new,xs)
                cells[EDGES[j]].append((ref,drift(softmax(s),softmax(t))))
                if i!=j:
                    continue
                x=f"{game}/{meta['counter']}"
                for k,value in original(s,r,x).items():
                    checks[k]=max(checks[k],value)
                values=split(s,t,tan,meta["index"])
                direct=math.fsum(g*d for g,d in zip(grad,direction))
                mismatch=abs(values["L"]-direct)
                need(mismatch<=EPS,x+":unsigned-dot")
                checks["tangentDot"]=max(checks["tangentDot"],mismatch)
                checks["identity"]=max(checks["identity"],abs(values["B"]-values["KL"]-values["change"]))
                path.append(dict(meta,**values,dot=direct))
        for label in cells:
            need(len(cells[label])==len(path)==CLOCK[i+1]-CLOCK[i],game+":"+label)
        cross[game]={label:cell(values) for label,values in cells.items()}
        details[game]=path
        sums[game]={k:summarize([x for x in path if k=="all" or x["seat"]==k],SIGN[i])
                    for k in ("all","h0","h1")}
        need(sums[game]["h0"]["n"]+sums[game]["h1"]["n"]==len(path),game+":partition")
    return dict(groups=sums,drift=cross,rows=details,checks=checks,
                verdict=classify(sums[GAMES[-1]]["all"]["raw"]))
