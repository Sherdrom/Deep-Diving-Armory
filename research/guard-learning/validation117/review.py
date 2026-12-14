"""Independent endpoint partition and forward audit. No call to the primary evaluator."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from functools import reduce
from itertools import accumulate
from bisect import bisect_right
from math import tanh, exp, log, fsum
import shadow as s

BASE="c8ff08d1b3e9fe2e7dde5999d25bc1bb660293be"
CODE=("shadow.py","review.py","checks.py","batch.py","README.md")
ROOT=Path(__file__).resolve().parents[1]


def filehash(p):
    return s.sha(p.read_bytes())


def obj(p):
    return s.parse(p.read_bytes())


def sealed(root):
    d=obj(root/"design.json")
    s.need(d["base"]==BASE and d["schema"]==s.VERSION,"design")
    s.exact(d["sources"],s.ZIPS,"sources")
    s.exact(d["files"],{name:filehash(root/name) for name in ["plan.json","tests.json","verify.sh"]+
                        ["code/"+k for k in CODE]},"sealed")
    cases=obj(root/"tests.json")
    s.need(len(cases)==20 and len({r["name"] for r in cases})==20 and
           sum("blocked" in r for r in cases)==12 and all(r.get("passed") or r.get("blocked") for r in cases),"tests")
    return d


def linear(w,x):
    return reduce(lambda a,z:a+z[0]*z[1],zip(w,x),0.)


def reverse(net,X,mask):
    """Compute each logit in binary64 and check independently with a decimal tanh identity."""
    w=net["theta"]
    a=[]
    high=[]
    with localcontext() as ctx:
        ctx.prec=46
        wd=list(map(D,w))
        for x in X:
            h=[tanh(linear(w[i:i+6],x)+w[i+6]) for i in range(0,56,7)]
            a.append(linear(net["base"],x)+linear(w[56:],h))
            xd=list(map(D,x))
            b=sum(D(v)*q for v,q in zip(net["base"],xd))
            for k in range(8):
                factor=(2*sum(u*v for u,v in zip(wd[k*7:k*7+7],xd+[D(1)]))).exp()
                b+=wd[56+k]*(factor-1)/(factor+1)
            high.append(b)
        legal=[i for i,keep in enumerate(mask) if keep]
        if not legal:
            return [],[],[],-1,0.
        peak=max(a[i] for i in legal)
        g=next(i for i in legal if a[i]==peak)
        mass=[exp(y-peak) if on else 0. for on,y in zip(mask,a)]
        total=reduce(float.__add__,mass,0.)
        p=[q/total for q in mass]
        den=sum(high[i].exp() for i in legal)
        prob=[float(v.exp()/den) if keep else 0. for v,keep in zip(high,mask)]
        delta=max([abs(i-j) for i,j in zip(prob,p)]+[abs(i-float(j)) for i,j in zip(a,high)])
        s.need(delta<=s.TOL,"decimal")
    edges=[F(min(1.,v)) if i<legal[-1] else F(1) for i,v in enumerate(accumulate(p))]
    return a,p,edges,g,delta


def partition(a,b):
    """Exact integration on the sorted union of rational breakpoints."""
    points=sorted({F(0),F(1),*a,*b})
    result=F(0)
    for l,r in zip(points,points[1:]):
        u=(l+r)/2
        if bisect_right(a,u)!=bisect_right(b,u):
            result+=r-l
    return result


def audit_one(q,offset,ctx,x,mask,out,ch,rank,m,nets):
    count=m["start"]+offset
    u=(int.from_bytes(bytes.fromhex(s.sha(("sample/110/%d"%count).encode()))[:7],"big")>>4)
    u=(u+.5)/4503599627370496
    s.exact([q["counter"],q["draw"],out["counter"],out["draw"]],[count,u,count,u],"draw")
    s.need(q["columns"]==s.sha(s.encode([x,mask])) and out["maskHash"]==s.sha(s.encode(mask)) and
           q["k"]==sum(mask) and len(mask)==len(x)==len(ctx["legal"])<=64,"projection")
    nidx=next((i for i,y in enumerate(rank["scores"]) if y==max(rank["scores"])),-1)
    s.need(nidx==q["hand"]==ch["nIndex"] and rank["original"]==ch["original"]==
           (ctx["legal"][nidx] if nidx>=0 else 0),"N")
    dist=[]
    best=[]
    sampled=[]
    massN=[]
    higherr=0.
    cuts=[]
    for side,i in (("parent",8),("child",9)):
        a,p,ends,g,dev=reverse(nets[i],x,mask)
        higherr=max(higherr,dev)
        cuts.append(ends)
        idx=bisect_right(ends,F(u)) if ends else -1
        item=q[side]
        s.need(item["greedy"]==g and item["pick"]==idx and item["distribution"]==s.sha(s.encode(p)),
               f"distribution:{offset}/{i}")
        if m["behavior"]==i:
            ev=out["evaluation"]
            s.need(idx==out["index"]==ch["index"]==ev["index"] and ev["greedy"]==g
                   and out["target"]==ch["target"]==rank["pick"]["actual"]==
                   (ctx["legal"][idx] if idx>=0 else 0) and ch["n"]==offset+1,"observed")
            for key,expected in (("probabilities",p),("scores",a)):
                recorded=ev[key]
                gap=max([abs(y-z) for y,z in zip(recorded,expected)]+[0.])
                s.need(len(recorded)==len(x) and gap<=s.TOL and q["error"][key]==gap,"numeric")
            s.need(abs(out["probability"]-(p[idx] if p else 0.))<=s.TOL and
                   out["probability"]==ev["probability"],"selected")
        if p:
            kl=fsum(y*log(y*q["k"]) for y in p if y)
            s.need(max(p)==item["top"] and item["greedyN"] is (g==nidx) and item["drawN"] is (idx==nidx)
                   and abs(item["entropyGap"]-kl)<s.TOL and abs(item["excess"]-max(p)+1/q["k"])<s.TOL
                   and abs(item["sameModelIndependent"]-fsum(y*(1-y) for y in p))<s.TOL and
                   item["massN"]==p[nidx],"uncertainty")
        dist.append(p)
        best.append(g)
        sampled.append(idx)
    s.need(q["different"] is (sampled[0]!=sampled[1]),"difference")
    if q["k"]>1:
        integral=partition(*cuts)
        s.exact(q["fraction"],[integral.numerator,integral.denominator],"exact-cuts")
        tv=1-fsum(min(x,y) for x,y in zip(*dist))
        independent=fsum(x*(1-y) for x,y in zip(*dist))
        s.need(tv<=float(integral)+s.TOL and float(integral)==q["common"] and
               abs(tv-q["tv"])<s.TOL and abs(independent-q["independent"])<s.TOL,"coupling")
    return higherr


def check_group(qs,claim):
    group=[q for q in qs if q["k"]>=2]
    s.need(len(qs)==claim["requests"] and len(group)==claim["multi"] and
           sum(x["k"] for x in qs)==claim["legal"] and sum(x["k"]==0 for x in qs)==claim["empty"] and
           sum(x["k"]==1 for x in qs)==claim["forced"] and
           sum(q["different"] for q in group)==claim["changed"] and
           sum(q["parent"]["greedy"]!=q["child"]["greedy"] for q in group)==claim["greedyChanges"],
           "denominator")
    def same(key,values):
        got=sum(F(x) for x in values)/len(group) if group else None
        s.need((got is None and key is None) or (got is not None and abs(float(got)-key)<s.TOL),"mean")
    for name in ("tv","independent","common"):
        same(claim[name],[q[name] for q in group])
    same(claim["drawRate"],[q["different"] for q in group])
    same(claim["uniformTop"],[1/q["k"] for q in group])
    for side in ("parent","child"):
        for name in ("top","entropyGap","sameModelIndependent","excess","massN"):
            same(claim[side][name],[q[side][name] for q in group])
        for name in ("greedyN","drawN"):
            s.need(claim[side][name]==sum(q[side][name] for q in group),"hand direction")


def audit(m,env,res,nets):
    raw=env["runtime"]
    ev=env["events"]
    s.exact(res["anchor"],{str(k):dict(model=s.MODELS[k],state=s.STATES[k]) for k in (8,9)},"pair")
    s.need(res["schema"]==s.VERSION and res["source"]==m["archive"] and res["episode"]==m["episode"] and
           res["behavior"]==m["behavior"] and ev[0]["data"]["entry"]==m["entry"] and
           all(e["pid"]==ev[0]["pid"] for e in ev),"identity")
    s.exact(ev[1]["data"],dict(episode=m["episode"],cursor=m["start"],policy=m["model"],state=m["state"]),
            "binding")
    ids,=[x["data"]["ids"] for x in ev if x["kind"]=="stage"]
    s.need(raw[0]["data"]["ids"]==ids[:2] and len(set(ids))==3 and
           all(x["ordinal"]==i and x["episode"]==m["episode"] for i,x in enumerate(raw,1)),"scope")
    route=[i for i,x in enumerate(raw) if x["channel"]=="route_inputs"]
    req=[i for i,x in enumerate(ev) if x["kind"]=="life_request"]
    rows=res["rows"]
    total=len(rows)
    s.need(len(route)==len(req)==total==len(env["ranks"])==len(env["route_inputs"])==
           sum(x["kind"]=="neural" for x in ev)==sum(x["kind"]=="choice" for x in ev),"all calls")
    s.need(m["start"]==res["start"] and m["start"]+total==ev[-1]["data"]["cursor"]==res["next"]
           and ev[-1]["kind"]=="done" and ev[-1]["data"]["policy"]==m["model"],"cursor")
    s.need(res["cache"]==dict(cached=sum(x["channel"]=="enter" for x in raw)-total,
           restored=sum(x["channel"]=="execution" and x["data"]["legal"] is None for x in raw)),"cache")
    higherr=0.
    seen=set()
    count=dict.fromkeys(s.SEATS,0)
    seq=dict.fromkeys(s.SEATS,1)
    previous=-1
    for offset,(i,j,q) in enumerate(zip(route,req,rows)):
        packet=raw[i]["data"]
        rank=raw[i+1]["data"]
        s.exact([packet,rank],[env["route_inputs"][offset],env["ranks"][offset]],"sidecars")
        obj=s.parse(packet["wire"])
        ctx=obj["context"]
        xs=[r["values"] for r in obj["packet"]["rows"]]
        mask=packet.get("mask",[True]*len(xs))
        seat=ctx["seat"]
        count[seat]+=1
        for item in raw[previous+1:i]:
            if item["channel"]=="execution":
                who=item["data"]["seat"]
                s.need(item["data"]["seq"]==seq[who],"exec-sequence")
                seq[who]+=1
        previous=i
        line,nn,choice=ev[j:j+3]
        out,ch=nn["data"],choice["data"]
        h=s.sha(packet["wire"].encode())
        s.need(i+1==q["input"] and j+1==q["request"] and h==packet["binding"]==q["binding"] and
               h not in seen and seat==q["seat"]==rank["seat"]==raw[i-1]["data"]["seat"] and
               nn["kind"]=="neural" and choice["kind"]=="choice" and
               nn["game"]==line["game"]==choice["game"]==ctx["game"]==m["episode"] and
               rank["id"]==ids[s.SEATS.index(seat)] and ctx["seq"]==seq[seat] and count[seat]==ctx["call"] and
               ctx["geometry"]==m["geometry"] and ctx["opening"]==m["opening"] and
               ctx["frame"]==line["tick"]==nn["tick"]==choice["tick"]==raw[i]["frame"]==q["frame"] and
               ctx["legal"]==rank["legal"]==[r["id"] for r in obj["packet"]["rows"]] and
               out["policy"]==ch["policy"]==m["model"],"request identity")
        seen.add(h)
        ticket=dict(game=m["episode"],seat=seat,frame=q["frame"],call=ctx["call"],seq=ctx["seq"],binding=h)
        s.exact([out["ticket"],ch["ticket"]],[ticket,ticket],"ticket")
        s.exact(line["data"],dict(slot=s.SEATS.index(seat),id=rank["id"],seq=ctx["seq"]),"owner")
        higherr=max(higherr,audit_one(q,offset,ctx,xs,mask,out,ch,rank,m,nets))
    st=res["summary"]
    check_group(rows,st["all"])
    for a in s.SEATS:
        check_group([q for q in rows if q["seat"]==a],st["seats"][a])
    first=next((i for i,x in enumerate(rows) if x["different"]),total)
    s.exact([q["prefix"] for q in rows],["shared"]*first+([] if first==total else
            ["first"]+["conditional"]*(total-first-1)),"prefix")
    s.need(st["shared"]==first and st["conditional"]==max(total-first-1,0),"split")
    s.exact(st["first"],None if first==total else {k:rows[first][k] for k in
            ("counter","seat","frame","input","request")},"first")
    s.exact(st["maxError"],{k:max((q["error"][k] for q in rows),default=None)
            for k in ("scores","probabilities")},"error")
    return dict(orderedRequests=total,endpointPartitions=st["all"]["multi"],
                exactFractionMismatches=0,decimalMax=higherr)


def verify():
    plan=sealed(ROOT)
    names=sorted([*plan["files"],"design.json","primary.json"])
    meta=s.manifest(obj(ROOT/"plan.json"))
    env=s.streams(s.LIB/(s.NATIVE+".zip"),meta)
    result=obj(ROOT/"primary.json")
    report=audit(meta,env,result,s.models(s.LIB))
    s.need(report["orderedRequests"]==44 and result["summary"]["all"]["legal"]==1522,"known coverage")
    return dict(version=s.VERSION,status="PASS",scope="seen inputs only",primary="uniform common draw mismatch",
                design=filehash(ROOT/"design.json"),plan=filehash(ROOT/"plan.json"),review=report,
                summary=result["summary"],cache=result["cache"],files={n:filehash(ROOT/n) for n in names},
                budget=plan["budget"],authority=False)


if __name__=="__main__":
    s.need(sys.flags.isolated and sys.dont_write_bytecode,"flags")
    sys.addaudithook(s.guard)
    if (ROOT/"first-error.json").exists():
        sealed(ROOT)
        reply=dict(version=s.VERSION,status="STOP",files={str(p.relative_to(ROOT)):filehash(p)
              for p in sorted(ROOT.rglob("*")) if p.is_file() and p.name!="receipt.json"})
    else:
        reply=verify()
    sys.stdout.buffer.write(s.encode(reply)+b"\n")

