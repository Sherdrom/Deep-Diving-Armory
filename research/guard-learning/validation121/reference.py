"""Reverse-indexed witness reader and decimal reference. No primary calculation imports."""
from decimal import Decimal as D, localcontext
import math
from sources import (GAMES, EDGES, CLOCK, COUNTS, MODELS, SIGN, EPS, OBS, need, same, fields,
                     enc, read, digest, sha, pair)


def distribution(m,rows):
    # Decimal from the actual binary input. tanh is reconstructed via exp.
    w=[D(x) for x in m["theta"]]
    b=[D(x) for x in m["base"]]
    def evaluate(row):
        x=list(map(D,row))
        value=sum(c*v for c,v in zip(b,x))
        for k in range(8):
            j=k*7
            z=w[j+6]+sum(w[j+a]*v for a,v in enumerate(x))
            h=1-D(2)/((2*z).exp()+1)
            value+=h*w[56+k]
        return value
    s=list(map(evaluate,rows))
    masses=[v.exp() for v in s]
    z=sum(masses)
    return s,[v/z for v in masses],z.ln()


def distances(dist1,dist2):
    s,p,z=dist1
    t,q,y=dist2
    # log Z_new - log Z_old - E_old[delta]; TV via positive excess only.
    return {"KL":y-z-sum(a*(v-u) for a,v,u in zip(p,t,s)),
            "TV":sum((a-b for a,b in zip(p,q) if a>b),D(0))}


def read_back(i,data):
    ep,job,old,new,ev,rt,proof,witness=data
    ids={}
    for pos,row in enumerate(rt,1):
        if row["channel"]=="route_inputs":
            need(row["ordinal"]==pos,GAMES[i]+":ordinal")
            ids[row["data"]["binding"]]=pos
    indexed={r["ticket"]:r for r in ep["requests"]}
    bycounter={r["counter"]:r for r in proof}
    n=CLOCK[i+1]-CLOCK[i]
    need(len(ids)==len(indexed)==len(bycounter)==len(witness)==n,GAMES[i]+":reference-width")
    for counter,item in enumerate(witness,CLOCK[i]):
        label=f"ref/{counter}"
        q=indexed.pop(item["ticket"])
        pos=ids.pop(item["binding"])
        record=rt[pos-1]
        action=ev[item["choice"]-1]
        network=ev[item["choice"]-2]
        fields(action,label,kind="choice",game=ep["episode"],tick=item["frame"])
        fields(network,label,kind="neural",game=ep["episode"],tick=item["frame"])
        issued=action["data"]
        data_out=network["data"]
        ticket=issued["ticket"]
        need(digest(ticket)==item["ticket"]==q["ticket"],label+":key")
        fields(data_out,label,counter=counter,ticket=ticket,policy=MODELS[i][0],index=item["index"])
        fields(item,label,counter=counter,choice=q["choice"],input=pos,seat=q["seat"],frame=q["frame"],
               probability=q["probability"],mask=digest(q["mask"]))
        fields(q,label,counter=counter,wire=item["binding"],ticketData=ticket,pg=True,
               index=issued["index"],consumed=issued["index"],input=pos)
        encoded=record["data"]["wire"]
        need(sha(encoded.encode())==ticket["binding"]==item["binding"],label+":wire")
        wire=read(encoded)
        same(wire,dict(packet=q["packet"],context=q["context"]),label+":packet")
        legal=q["context"]["legal"]
        idx=issued["index"]
        need(legal==[x["id"] for x in q["packet"]["rows"]] and
             0<=idx<len(legal) and issued["target"]==legal[idx] and
             q["mask"]==[True]*len(legal) and len(legal)==item["count"]>1,label+":legal")
        matrix=[x["values"] for x in q["packet"]["rows"]]
        need(digest(matrix)==item["matrix"],label+":matrix")
        u=bycounter.pop(counter)
        fields(u,label,binding=item["binding"])
        ref={k:item[k] for k in ("counter","seat","frame","input","choice")}
        more={k:item[k] for k in ("binding","index","mask","matrix","receivedAt","outcome")}
        yield ref,dict(ref,**more,K=item["count"]),matrix,data_out,u["gradient"],item["gradient"]
    need(not ids and not indexed and not bycounter,GAMES[i]+":orphan")


def contribution(a,b,k,delta,archived,second):
    s,p,z=a
    t,q,y=b
    gap=[v-u for u,v in zip(s,t)]
    # B via centered log odds. L via two previously stored unsigned log gradients.
    oldlog=[x.ln() for x in p]
    newlog=[x.ln() for x in q]
    actual=newlog[k]-oldlog[k]
    rel=sum(p[j]*(newlog[k]-newlog[j]-oldlog[k]+oldlog[j]) for j in range(len(p)))
    kl=sum(x*(u-v) for x,u,v in zip(p,oldlog,newlog))
    l=sum(dx*D(g) for dx,g in zip(delta,archived))
    l2=sum(dx*D(g) for dx,g in zip(delta,second))
    need(abs(l-l2)<=D(str(EPS)) and abs(actual-rel+kl)<D("1e-40"),"ref:identity")
    return dict(chosenDelta=gap[k],oldMeanDelta=sum(g*x for g,x in zip(gap,p)),B=rel,KL=kl,
                L=l,remainder=rel-l,change=actual,logOld=oldlog[k],logNew=newlog[k],dot=l2)


def summary(lines,sign):
    n=len(lines)
    names="chosenDelta oldMeanDelta B KL L remainder change logOld logNew".split()
    raw={k:sum(x[k] for x in lines)/n for k in names}
    aligned={k:sum(sign*x[k] for x in lines)/n for k in ("L","remainder","B","change")}
    aligned["minusKL"]=sum(-sign*x["KL"] for x in lines)/n
    need(abs(raw["B"]-raw["KL"]-raw["change"])<D("1e-39"),"ref:mean")
    return dict(n=n,raw=raw,aligned=aligned)


def floats(x):
    if isinstance(x,D):
        return float(x)
    if isinstance(x,list):
        return [floats(v) for v in x]
    if isinstance(x,dict):
        return {k:floats(v) for k,v in x.items()}
    return x


def audit():
    with localcontext() as ctx:
        ctx.prec=50
        sources=[pair(i) for i in range(3)]
        models=[x[2] for x in sources]+[sources[-1][3]]
        records={}
        table={}
        groups={}
        for i,game in enumerate(GAMES):
            delta=[D(b)-D(a) for a,b in zip(models[i]["theta"],models[i+1]["theta"])]
            rows=[]
            cells={k:[] for k in EDGES}
            for key,base,inputs,sample,g,h in read_back(i,sources[i]):
                dists=[distribution(m,inputs) for m in models]
                for j,edge in enumerate(EDGES):
                    cells[edge].append((key,distances(dists[j],dists[j+1])))
                s,p,z=dists[i]
                measured=sample["evaluation"]
                for k,values in (("scores",s),("probabilities",p)):
                    need(len(measured[k])==len(values) and all(abs(v-D(a))<=D(str(OBS))
                         for v,a in zip(values,measured[k])),"ref:"+k)
                u=(D(int(sha(("sample/110/"+str(base["counter"])).encode())[:13],16))+D(".5"))/(2**52)
                need(D(sample["draw"])==u and sum(p[:base["index"]])<=u<sum(p[:base["index"]+1]),
                     "ref:draw")
                rows.append(dict(base,**contribution(dists[i],dists[i+1],base["index"],delta,g,h)))
            table[game]={}
            for label,cell in cells.items():
                result={}
                for measure in ("TV","KL"):
                    values=[item[measure] for _,item in cell]
                    maximum=max(values)
                    # All tied binary/decimal maxima have to be actual rows on the same plateau.
                    tied=[ref for ref,d in cell if abs(maximum-d[measure])<=D(str(EPS))]
                    result[measure]=dict(maximum=maximum,mean=sum(values)/len(cell),
                                         at=cell[values.index(maximum)][0],withinTolerance=tied)
                table[game][label]=result
            records[game]=rows
            groups[game]={"all":summary(rows,SIGN[i])}
            for s,n in zip(("h0","h1"),COUNTS[i]):
                local=[q for q in rows if q["seat"]==s]
                need(len(local)==n,"ref:seat-count")
                groups[game][s]=summary(local,SIGN[i])
        r=groups[GAMES[-1]]["all"]["raw"]
        if min(abs(r[k]) for k in ("L","B","change"))<=D(str(EPS)):
            verdict="BORDERLINE"
        elif not (r["L"]>0 and r["change"]<0):
            verdict="NO_POSITIVE_TO_NEGATIVE"
        elif r["B"]<0:
            verdict="B_ALREADY_NEGATIVE"
        else:
            need(r["KL"]>r["B"],"ref:cost")
            verdict="KL_EXCEEDS_POSITIVE_B"
        return floats(dict(rows=records,groups=groups,drift=table,verdict=verdict))
