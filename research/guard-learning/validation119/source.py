"""Pinned, read-only native journals. No engine, training or transport imports."""
import hashlib
import json
import math
import re
from pathlib import Path
from zipfile import ZipFile

BASE = "ecbccd4aca81fc06fe10ddac9bf4deede2767aa7"
LIB = Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives"
SEATS = ("h0","h1")
SOURCES = [
    dict(name="probe115-pass-20261214-JN9StBSI",
         archive="01ff56c8ddd7d17f8afac54f7c311026efbbe1daf4da46971f79e6b8bef1fa75",
         receipt="0bbd807f1d25351f5da2b71dbf162ff1c937c56e48ea3093b6bf09e7fcea09cb",
         model="845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6",
         state="46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9",
         game="p115-27255-01",opening="27255",geometry="deep_meet_on_the_battleground:71:40",cursor=160,step=8),
    dict(name="probe117-pass-20261214-OpTZKo3I",
         archive="c040bbcdcae409bb637259800dcf1ebbe26a8d00e692d7fc50d095e65724d6d2",
         receipt="fb56582d4bb3fd056f955aeffb2ee4b137e528bd3d6680c5af4d00757c33294a",
         model="3b626f7894531c7d4d31b93c3c377ff345af57bbda36d4ca95b6623d03bc4d8e",
         state="5dba222310088ce86ce2d8a0d840c9e650e07599bfa2b2d6fb86803d0d4d9749",
         game="p117-27255-01",opening="27255",geometry="deep_meet_on_the_battleground:71:40",cursor=204,step=9)]
TAPS = dict(GuardSystem="1dc2e9b5a21a21386d6bc662d6afe2e841fc93e4def5fe2eda5b15c1223b7f98",
            ActionExecutor="e2e3b255ec74bac1e199b6d05b6952a938192c9c574e5c771ca613dc9f458095",
            RuntimeTap="42b00532054aecb44305ebb6be10eafc6be1cce10d04b7c4a96bc58368ba88ce",
            GuardPolicy="d002d9ce202a5ae12773171f3ef701772b83ab8bc0083fb5417f5d56ef982e20")
SIDES = "starts actions closure ranks route_inputs switches senses positions".split()


def require(ok,where):
    if not ok:
        raise ValueError(where)


def sha(x):
    return hashlib.sha256(x).hexdigest()


def enc(x):
    return (json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


def parse(x):
    def unique(items):
        require(len(items)==len(dict(items)),"duplicate key")
        return dict(items)
    return json.loads(x,object_pairs_hook=unique,parse_constant=lambda _:require(False,"nonfinite"))


def match(d,where,**expected):
    for k,v in expected.items():
        require(k in d and enc(d[k])==enc(v),where+"."+k)


def load(src):
    path=LIB/(src["name"]+".zip")
    require(sha(path.read_bytes())==src["archive"],"transport")
    with ZipFile(path) as z:
        require(len(z.namelist())==len(set(z.namelist())),"duplicate member")
        def get(n,h=None):
            data=z.read(src["name"]+"/"+n)
            require(h is None or sha(data)==h,n)
            return data
        rec=parse(get("receipt.json",src["receipt"]))
        ep=parse(get("episode.json",rec["record"]))
        game=src["game"]
        match(rec,"receipt",episode=game,status="PASS",updates=0,authorized=False)
        match(ep,"episode",episode=game,source="native-development",schema="ordered-six-episode/2",
              model=src["model"],checkpoint=src["state"],initialCursor=src["cursor"],seed=110)
        ids=ep["actors"]
        require(len(ids)==len(set(ids))==3 and all(type(x)==int and x>0 for x in ids),"actors")
        match(rec["result"],"id",pid=ep["pid"],ids=ids)
        job,=parse(get("jobs.json",rec["plan"]))
        match(job,"job",episode=game,mode="N",lifeRule="n8-single-life/1",tier=8)
        match(job["fixture"],"roster",hunters=2)
        journal=str(job["seed"])
        require(journal==src["opening"] and job["geometry"]==src["geometry"],"opening")
        source=parse(get("source.json",rec["source"]))
        for k,h in TAPS.items():
            require([v for n,v in source["tree"].items() if n.endswith("/EnemyAI/"+k+".cs")]==[h],k)
        match(source,"adapter",adapter=sha(get("ChoiceBridge.cs")))
        match(parse(get("state.json",src["state"])),"state",cursor=src["cursor"],step=src["step"],
              policy=src["model"],seed=110,model=parse(get("policy.json",src["model"])))
        def journal_rows(tag):
            name=tag+".jsonl"
            data=get(journal+"/"+name,rec["raw"][name])
            require(not data or data.endswith(b"\n"),name+" partial")
            return [parse(x) for x in data.splitlines()]
        ev,raw=map(journal_rows,("events","runtime"))
        for channel in SIDES:
            require(enc(journal_rows(channel))==enc([r["data"] for r in raw if r["channel"]==channel]),
                    channel+" sidecar")
    match(ep["evidence"],"binding",**{n:rec["raw"][n] for n in ("events.jsonl","runtime.jsonl")})
    return src,rec,ep,job,ev,raw


def state(row,entry,body,actor,where):
    words=row.split()
    require(words.pop(0)=="DDARAID",where)
    pairs=[w.split("=",1) for w in words]
    require(all(len(k)==2 for k in pairs) and len(dict(pairs))==len(pairs),where+" fields")
    d=dict(pairs)
    s=entry["state"]
    require(s["id"]==actor==body["id"] and entry["position"]==body and body["hull"]==s["hull"]
            and math.isfinite(float(d["entrantVitalityLoss"])) and float(d["entrantVitalityLoss"])==float(entry["loss"])
            and not entry["removed"] and d["removed"]=="False" and not s["dead"] and
            all(d[k]==str(s[k]) for k in ("dead","down","captured","id","hull","lastattacker")),where+" actor")
    names=d.get("demand","").split(",")
    def label(i):
        return names[i] if i<len(names) and re.fullmatch("[A-Za-z_]+",names[i]) else None
    return s,dict(field4=label(3),field5=label(4),down=s["down"],captured=s["captured"])


def timeline(ev,ep,method):
    ids=ep["actors"]
    game=ep["episode"]
    keys=[e["kind"] for e in ev]
    phases="boot binding load stage life_start life_endpoint clear done".split()
    require(all(keys.count(k)==1 for k in phases) and
            [k for k in keys if k in phases]==phases and keys[-2:]==["clear","done"],"phases")
    stage=ev[keys.index("stage")]
    require(stage["data"]["ids"]==ids and ev[0]["data"].get("fixture",False) is False,"stage")
    match(ev[1]["data"],"binding",episode=game,policy=ep["model"],state=ep["checkpoint"],cursor=ep["initialCursor"])
    match(ev[keys.index("life_start")]["data"],"single life",episode=game,ids=ids,rule="n8-single-life/1")
    load=keys.index("load")
    seen={}
    samples=[]
    deaths={}
    enabled=[]
    triplets=[]
    ticks=[]
    stops=[]
    removed=set()
    previous=(-1,-1,-1)
    for line,x in enumerate(ev,1):
        t,k,d=x["tick"],x["kind"],x["data"]
        at="events:"+str(line)
        match(x,at,pid=ep["pid"],game="" if line<=load else game)
        clock=(t,x["worlds"],x["wall"])
        require(type(t)==int and 0<=t<=5400 and all(a>=b for a,b in zip(clock,previous)),at+" time")
        previous=clock
        if k.startswith("life_") or k in ("neural","choice","eligibility"):
            require(x["worlds"]==stage["worlds"]+t,at+" world")
        if k=="eligibility":
            match(d,at,clients=0,sandbox=True,declared=True,mode=ev[keys.index("life_start")]["data"]["mode"])
            require((not d["manager"] and d["mode"]=="no-manager") or
                    (d["manager"] and not d["member"] and d["bots"]=="Normal" and d["mode"]=="outside-crew"),at)
            enabled.append(t)
        if k=="life_end":
            slot=d["key"]["slot"]
            require(slot not in deaths and d["same"] is True and d["state"]["dead"] is True and
                    d["key"]==dict(slot=slot,id=ids[slot],tick=t) and d["state"]["id"]==ids[slot],at)
            deaths[slot]=dict(d,line=line)
        if k=="life_removed":
            slot=d["key"]["slot"]
            require(slot not in removed and d["key"]==deaths[slot]["key"],at)
            removed.add(slot)
        if k=="life_request":
            slot=d["slot"]
            require(t==len(ticks) and slot in (0,1) and slot not in deaths and d["id"]==ids[slot] and
                    keys[line:line+2]==["neural","choice"] and ev[line]["tick"]==ev[line+1]["tick"]==t>0,at)
            ticket=ev[line]["data"]["ticket"]
            match(ticket,at,game=game,seat=SEATS[slot],frame=t,seq=d["seq"])
            match(ev[line+1]["data"],at,ticket=ticket,n=len(triplets)+1)
            triplets.append((line+1,ev[line]["data"],ev[line+1]["data"]))
        if k=="life_motion":
            require(d["refs"]==[deaths[i]["key"] for i in sorted(deaths)],at+" life references")
            require(t==len(ticks) and [p["id"] for p in d["positions"]]==
                    [a for i,a in enumerate(ids) if i not in deaths],at+" motion")
            ticks.append(t)
            seen[t]=d["positions"]
        if k=="life_sample":
            live=[i for i in range(3) if i not in deaths]
            require(t==len(ticks)-1 and t==len(samples)*30 and len(live)==len(d["raw"])==len(d["positions"]) and
                    d["refs"]==[deaths[i]["key"] for i in sorted(deaths)] and t in seen and
                    all(abs(d[key]-stage["data"][key]-t/60)<tol
                        for key,tol in (("round",.015),("global",1e-7),("physics",1e-5))),at+" sample")
            current={i:v["state"] for i,v in deaths.items()}
            names={s:None for s in SEATS}
            for j,i in enumerate(live):
                current[i],tag=state(d["raw"][j],d["positions"][j],seen[t][j],ids[i],at)
                if i<2:
                    names[SEATS[i]]=tag
            samples.append(dict(t=t,event=line,**names))
            e=current[2]
            if method=="scan":
                win=(e["down"] or e["dead"]) and e["lastattacker"] in ids[:2]
                if win or e["dead"] or (current[0]["dead"] and current[1]["dead"]) or t==5400:
                    stops.append((t,win))
            else:
                # A live entrant only ends a round on an attributed incapacitation,
                # both hunters gone, or expiry. Death attribution still decides success.
                attributed=e["lastattacker"] in {ids[0],ids[1]}
                hit=attributed and (2 in deaths or e["down"])
                if hit or 2 in deaths or not {0,1}.difference(deaths) or t>=5400:
                    stops.append((t,hit))
    (T,won),=stops
    require(T>0 and samples[-1]["t"]==T==ev[-1]["tick"] and ticks==enabled==list(range(T+1))
            and keys.count("choice")==len(triplets)==keys.count("neural"),"coverage")
    end=keys.index("life_endpoint")
    require(ev[end]["tick"]==T and samples[-1]["event"]==end,"first endpoint")
    terminal=ev[samples[-1]["event"]-1]["data"]
    states=[p["state"] for p in terminal["positions"]]
    match(ev[end]["data"],"endpoint",win=won,terminal=True,decisions=len(triplets),states=states,refs=terminal["refs"])
    match(ep["verdict"],"result",ticks=T,win=won,complete=True,states=states,refs=terminal["refs"],line=end+1,samples=[r["event"] for r in samples])
    match(ev[-1]["data"],"cursor",cursor=ep["nextCursor"],policy=ep["model"])
    require(ep["nextCursor"]==ep["initialCursor"]+len(triplets) and list(deaths.values())==ep["deaths"],
            "clock/deaths")
    return T,samples,triplets

def tickets(raw,ep,job,triplets,method):
    """Bind one wire to its actual consumption. Never use a destination as a ticket."""
    loc=[i for i,r in enumerate(raw,1) if r["channel"]=="route_inputs"]
    byhash={q["ticket"]["binding"]:(n,q,a) for n,q,a in triplets}
    require(len(loc)==len(byhash)==len(triplets)==len(ep["requests"]),"ticket coverage")
    found={}
    for i,(line,q) in enumerate(zip(loc,ep["requests"])):
        row=raw[line-1]
        at="runtime:"+str(line)
        wire=row["data"]["wire"]
        h=sha(wire.encode())
        require(row["data"]["binding"]==h and h in byhash,at+" wire")
        n,nn,choice=triplets[i] if method=="scan" else byhash[h]
        doc=parse(wire)
        c=doc["context"]
        seat,seq,t,legal=c["seat"],c["seq"],c["frame"],c["legal"]
        match(c,at,frame=row["frame"],game=ep["episode"],opening=job["opening"],geometry=job["geometry"])
        tk=dict(game=c["game"],seat=seat,seq=seq,call=c["call"],frame=t,binding=h)
        idx=nn["index"]
        require(type(idx)==int and (0<=idx<len(legal) if legal else idx==-1),at+" index")
        goal=legal[idx] if legal else 0
        mask=[True]*len(legal)
        rows=doc["packet"]["rows"]
        require(doc["packet"]["version"]=="route-descriptor/1" and [x["id"] for x in rows]==legal
                and all(type(k)==int and k>0 and k!=c["origin"] for k in legal)
                and len(set(legal))==len(rows)<=64 and all(len(x["values"])==6 and
                all(type(v) in (int,float) and 0<=v<=1 for v in x["values"]) for x in rows),at+" matrix")
        counter=ep["initialCursor"]+i
        u=(int(sha(f"sample/110/{counter}".encode())[:13],16)+.5)/2**52
        match(nn,at,ticket=tk,policy=ep["model"],target=goal,counter=counter,draw=u,
              maskHash=sha(enc(mask).strip()))
        probs=nn["evaluation"]["probabilities"]
        require(len(probs)==len(legal) and (not probs or (abs(math.fsum(probs)-1)<2e-12 and
                all(0<=p<=1 for p in probs) and
                next((k for k in range(len(probs)) if math.fsum(probs[:k+1])>u),len(probs)-1)==idx)),
                at+" sample")
        match(nn["evaluation"],at,index=idx,probability=nn["probability"])
        require(not legal or nn["probability"]==probs[idx],at+" probability")
        match(choice,at,n=i+1,ticket=tk,policy=ep["model"],index=idx,target=goal,count=len(legal))
        match(q,at,input=line,neural=n,choice=n+1,rank=line+1,before=line-1,wire=h,
              seat=seat,seq=seq,frame=t,packet=doc["packet"],context=c,mask=mask,counter=counter,
              consumed=idx,index=idx,target=goal,draw=u,ticketData=tk,ticket=sha(enc(tk)))
        found[line]=dict(seat=seat,seq=seq,frame=t,call=c["call"],origin=c["origin"],target=goal,
                         legal=legal,wire=h,choice=n+1,counter=counter)
    return found
