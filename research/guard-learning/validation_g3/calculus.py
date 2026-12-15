"""Independent readout calculus on an already audited 100-game projection. No update."""
from collections import Counter
from decimal import Decimal as D, localcontext
import math
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from export_batch import encode, ROOT, KINDS
from g3_reader import CONTRACT, Replay, TAGS, SEATS, old, reference, stream, require, fields, eq, match


def pin(raw):
    return sha256(raw).hexdigest()


def vector(w, features):
    require(all(len(row)==len(features)+1 for row in w),"feature width")
    return [math.tanh(math.fsum([row[-1]]+[a*b for a,b in zip(row[:-1],features)]))
            for row in w]


def term(w,o,y,p,end):
    # Differentiate log softmax as pairwise chosen-minus-alternative differences.
    # Calculate its class-normalized masses anew from the frozen linear readouts.
    def affine(name,x):
        return sum(D(k)*D(v) for k,v in zip(w[name][0],x+[1]))

    items=[]
    for i,node in enumerate(o["ids"]):
        held=i==o["goal"]
        if not held and (node not in o["legal"] or not o["mask"][o["legal"].index(node)]):
            continue
        cue=not held and bool(o["x"][i][10])
        features=y["fused"]+y["nodes"][i]+o["x"][i]+[int(held),int(cue)]
        act=vector(w["actor"],features)
        score=affine("score",act)
        match(float(score),y["allScores"][i],"last layer")
        items.append((node,(held,cue),act,score.exp()))
    require(len(items)>1,"sample cardinality")
    counts=Counter(g for _,g,_,_ in items)
    mass=[e/counts[g] for _,g,_,e in items]
    total=sum(mass)
    selected,=[i for i,t in enumerate(items) if t[0]==y["goal"]]
    prob=mass[selected]/total
    lp=prob.ln()
    b=p["data"]["g3"]
    match(float(lp),b["logProb"],"selected log probability")
    for (node,(held,_),_,_),m in zip(items,mass):
        q=b["pKeep"] if held else b["p"][o["legal"].index(node)]
        match(float(m/total),q,"categorical probability")
    v=vector(w["critic"],y["fused"])
    value=affine("value",v)
    match(float(value),y["value"],"value")
    delta=end["frame"]-p["frame"]
    require(delta>=0,"after terminal")
    target=D("0.99")**(D(delta)/60)*(1 if end["win"] else -1)
    error=value-target
    chosen=list(map(D,items[selected][2]))
    actor=[sum(m*(a-D(row[2][j])) for m,row in zip(mass,items))*error/total
           for j,a in enumerate(chosen)]
    grad=actor+[error*D(x) for x in v]+[error]
    return grad,error*lp+error**2/2


def terms(game,w):
    tag=game["tag"]
    state={s:(reference.ZERO,None) for s in SEATS}
    turns={}
    replay=Replay(tag)
    end=game["terminal"]
    require(type(end["win"]) is bool and type(end["frame"]) is int and
            0<=end["frame"]<=5400 and end["frame"]%30==0,"terminal")
    for r in game["graph"]:
        s,k,d=r["seat"],r["kind"],r["data"]
        require(s in SEATS and k in KINDS and 0<=r["frame"]<=end["frame"],"projection")
        fields(r,"seat",game=game["game"],mode="active",actor=game["actors"][SEATS.index(s)])
        if k=="observation":
            h,now=state[s]
            match(d["before"],h,"personal carry")
            task=d["task"]
            o=stream.observation(d,task,now,task["gap"] if task else None,bool(d["scene"][15]))
            require(s not in turns,"unclosed view")
            turns[s]=(o,reference.forward(w,o,h),r["call"],False)
        elif k=="proposal":
            o,y,c,used=turns[s]
            require(not used and c==r["call"],"proposal binding")
            y=replay.decide(s,o,y,r)
            match(d["after"],y["after"],"personal GRU")
            match(d["scores"],y["scores"],"actor")
            turns[s]=(o,y,c,True)
            if d["g3"]["draw"] is not None:
                yield term(w,o,y,r,end)
        elif k=="return":
            if s not in turns:
                require(d["proposal"] is None and d["goal"] is None,"no-room return")
                continue
            o,y,c,used=turns.pop(s)
            require(used and c==r["call"],"return binding")
            eq(d["goal"],y["goal"],"actual goal")
            state[s]=(y["after"],o["now"])
    require(not turns,"truncated decision")


def calculate_stream(header,games,sink):
    """Emit one canonical batch in ordinal order, retaining only one episode and 65 sums."""
    fields(header,"projection pins",schema="intent-batch/1",batch="g3-first-100-001",
           contract=CONTRACT,graphModel=old.PARENT,modulesModel=old.CHILD)
    require(set(header)=={"schema","batch","contract","graphModel","modulesModel","source","archive"},
            "projection keys")
    w=reference.model((ROOT/"intent_graph/model.json").read_bytes(),old.PARENT)
    digest=sha256()
    def emit(chunk):
        digest.update(chunk)
        if sink is not None:
            require(sink.write(chunk)==len(chunk),"short batch write")
    before,after=encode(dict(header,games=[])).split(b'"games":[]')
    emit(before+b'"games":[')
    names=set()
    samples=0
    g=[D(0)]*65
    loss=D(0)
    with localcontext() as context:
        context.prec=48
        for i,game in enumerate(games):
            require(i<len(TAGS) and game["tag"]==TAGS[i] and game["seed"]==27255,"lane order")
            require(game["game"] not in names,"duplicate game")
            names.add(game["game"])
            for grad,objective in terms(game,w):
                require(len(grad)==65,"term width")
                g=[a+b for a,b in zip(g,grad)]
                loss+=objective
                samples+=1
            if i:
                emit(b",")
            emit(encode(game)[:-1])
        require(len(names)==100,"incomplete batch")
        require(samples,"zero samples")
        emit(b"]"+after)
        g=[v/200 for v in g]
        loss/=200
        norm=sum(v*v for v in g).sqrt()
        clip=[float(v/max(norm,D(1))) for v in g]
    return dict(schema="intent-gradient/1",data=digest.hexdigest(),denominator=200,samples=samples,
                loss=float(loss),gradient=list(map(float,g))),clip


def calculate(batch):
    return calculate_stream({k:v for k,v in batch.items() if k!="games"},batch["games"],None)


def compare(batch, independent, measured):
    return compare_digest(pin(encode(batch)),independent,measured)


def compare_digest(digest, independent, measured):
    ref, clipped=independent
    eq([ref["data"],ref["samples"],ref["denominator"]],
       [digest,measured["samples"],measured["denominator"]],"batch denominator")
    require(len(ref["gradient"])==len(clipped)==65,"gradient width")
    error=match(measured["gradient"],ref["gradient"],"readout gradient")
    limit=match(measured["clipped"],clipped,"global norm clip")
    loss=match(measured["loss"],ref["loss"],"batch loss")
    return dict(samples=ref["samples"],data=ref["data"],gradientError=error,clippedError=limit,
                lossError=loss,independent=pin(encode(ref)),independentVector=pin(encode(ref["gradient"])),
                trainerVector=pin(encode(measured["gradient"])),trainerClipped=pin(encode(measured["clipped"])))
