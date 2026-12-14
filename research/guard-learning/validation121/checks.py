"""Sixteen fixed algebra and binding contracts. No real record or learned tensor."""
import math
from decimal import Decimal as D,localcontext
from sources import EPS, Mismatch, need, sha, enc, fields
import primary as a
import reference as b


def exercise():
    results=[]
    def ok(name,condition):
        need(condition,"fixture:"+name)
        results.append(name)
    def reject(name,reason,fn):
        try:
            fn()
        except Mismatch as ex:
            ok(name,str(ex)==reason)
        else:
            raise Mismatch("accepted "+name)
    base=[1.,2.,0.]
    new=[-2.,2.,1.]
    tangent=[-.2,.1,.3]
    x=a.split(base,new,tangent,1)
    translated=a.split([t+20 for t in base],[t-30 for t in new],[v+8 for v in tangent],1)
    ok("logit-and-tangent-shifts",max(abs(x[k]-translated[k]) for k in ("B","L","KL","change"))<EPS)
    y=a.split(base,base,[0.]*3,1)
    ok("same-distribution",all(y[k]==0 for k in ("B","KL","change","L")))
    p=a.softmax(base)
    q=a.softmax(new)
    f=a.drift(p,q)
    g=a.drift(q,p)
    ok("asymmetric-KL",f["TV"]==g["TV"] and abs(f["KL"]-g["KL"])>EPS and
       abs(x["change"]+a.split(new,base,tangent,1)["change"])<EPS)
    ok("nonconstant-permutation",abs(x["B"]-a.split(base[::-1],new[::-1],tangent[::-1],1)["B"])<=EPS)
    ok("binary-analytic",abs(a.split([0,0],[0,math.log(3)],[0,1],1)["change"]-math.log(1.5))<EPS)
    ok("single-option",a.split([2],[3],[9],0)["change"]==0)
    ok("reward-sign",a.summarize([x],-1)["aligned"]["minusKL"]==x["KL"])
    with localcontext() as ctx:
        ctx.prec=50
        u=([D(0),D(0)],[D(".5")]*2,D(2).ln())
        v=([D(0),D(3).ln()],[D(".25"),D(".75")],D(4).ln())
        c=b.contribution(u,v,1,[D(1)],[.5],[.5])
        ok("decimal-analytic",abs(float(c["change"])-math.log(1.5))<EPS and
           abs(b.distances(u,v)["KL"]-c["KL"])<D("1e-40"))
    wire=dict(context=dict(game="synthetic",seat="h1",frame=1,seq=3,legal=[8,9]),
              packet=dict(version="route-descriptor/1",rows=[dict(id=k,values=[1,1,0,.5,0,.2]) for k in (8,9)]))
    def packet(doc=wire,seat="h1",key="synthetic",wrong=False):
        raw=enc(doc)
        return a.inputs(raw.decode(),"bad" if wrong else sha(raw),key,seat,3,1)
    ok("equal-rows-distinct-ids",len(packet()[1])==2)
    swapped=dict(wire,packet=dict(wire["packet"],rows=wire["packet"]["rows"][::-1]))
    reject("wrong-row-order","wire:order",lambda:packet(swapped))
    reject("bad-binding","wire:binding",lambda:packet(wrong=True))
    reject("foreign-seat","wire.seat",lambda:packet(seat="h0"))
    reject("foreign-episode","wire.game",lambda:packet(key="other"))
    reject("invalid-choice","shape",lambda:a.split(base,new,tangent,3))
    ok("boundary",a.classify(dict(L=1.,B=EPS/2,change=-1.))=="BORDERLINE")
    ok("sign-branches",a.classify(dict(L=1.,B=-.1,change=-1.))=="B_ALREADY_NEGATIVE" and
       a.classify(dict(L=1.,B=.2,change=-1.))=="KL_EXCEEDS_POSITIVE_B")
    need(len(results)==16,"fixture-count")
    return dict(scope="handwritten-only",passed=results,total=len(results))
