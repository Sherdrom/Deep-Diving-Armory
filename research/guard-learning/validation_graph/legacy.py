"""Read the frozen parent traces. Never run any archived script or native entry point."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from reference import require, same, strict

ARCHIVE = Path.home()/"Library/Application Support/Deep-Diving-Armory/ResearchArchives/patrol-spatial-20261215-70de7da2d539.zip"
PARENT = "673af5f450a82e7c843a32732897ec3ca5c7d7739aea82fbd5b38c42b74ece56"
SOURCES = {"Resident.cs":"3d970984d99ac7bb6a990309a38d0e96eb762a96a617502a215309b3e2153e9b",
           "Scorer.cs":"11083ee578759eda8bd038c84026159d4d9aeca6265cb57c8e9d227c29d65a4a",
           "HotPolicy.cs":"1c91c8ff784d18254454bab5c7442440d57d3a0af4ee98d7de72bff3e59c7466"}
ROUTE = "a4f838220c3c1df13d6622e856d9784f4bf8fd16bc4ab4cb4f4093c25294e91e"


def digest(b):
    return sha256(b).hexdigest()


def replay(game, rows, events, stats):
    """Join choice, physical request, closure and delivery in their *observed* order."""
    ids = rows[0]["data"]["ids"]
    people = dict(zip(("h0","h1"),ids))
    choices = [x for x in events if x["game"]==game and x["kind"]=="choice"]
    endpoints = [x for x in events if x["game"]==game and x["kind"]=="life_endpoint"]
    require(len(endpoints)==1 and endpoints[0]["data"]["terminal"] and
            endpoints[0]["tick"]==rows[-1]["frame"], "endpoint")
    calls, tickets, done, delivered, callbacks = {}, {}, {}, set(), Counter()
    steps = []
    ranks = Counter()
    for no,r in enumerate(rows,1):
        d,k,f = r["data"],r["channel"],r["frame"]
        require(r["ordinal"]==no and r["episode"]==game,"ordinal")
        seat = d.get("seat",d.get("actor"))
        key = (seat,d.get("seq"))
        if k=="enter":
            require(seat in people and seat not in calls,"enter")
            calls[seat] = dict(call=d["call"],frame=f,origin=d["origin"])
            stats["enters"]+=1
        elif k=="before":
            pending=calls[seat]
            require("receipt" not in pending,"before twice")
            prior=d["previous"]
            pending["receipt"]=None
            if prior is not None:
                ref=seat,prior["seq"]
                require(ref in done and ref not in delivered and prior["end"]<=f and
                        same(done[ref],prior),"previous receipt")
                delivered.add(ref)
                pending["receipt"]=ref
        elif k=="route_inputs":
            wire=d["wire"]
            c=strict(wire)["context"]
            s=c["seat"]
            call=calls[s]
            require("receipt" in call and "wire" not in call and call["frame"]==f,"input timing")
            call.update(wire=wire,binding=digest(wire.encode()))
            require(d["binding"]==call["binding"],"wire digest")
        elif k=="ranks":
            call=calls[seat]
            wire=call["wire"]
            c=strict(wire)["context"]
            ranks[seat]+=1
            old=choices[len(steps)]
            ticket=dict(game=game,seat=seat,seq=key[1],frame=f,call=ranks[seat],binding=call["binding"])
            require(same([c[t] for t in ("game","seat","seq","frame","call","origin","legal")],
                     [game,seat,key[1],f,ranks[seat],call["origin"],d["legal"]]) and
                    d["id"]==people[seat] and old["tick"]==f and same(old["data"]["ticket"],ticket) and
                    d["pick"]["actual"]==old["data"]["target"],"rank")
            if call["receipt"] is not None:
                stats["receivedBeforeRank"]+=1
            call["target"]=d["pick"]["actual"]
            steps.append(dict(wire=wire,seat=seat,seq=key[1],frame=f,origin=c["origin"],original=d["original"],
                              legal=d["legal"],scores=d["scores"],expected=old["data"]["index"],
                              outer=call["call"],choice=old["data"]))
            stats["outerNotRank"]+=call["call"]!=c["call"]
            stats["seqNotRank"]+=key[1]!=c["call"]
        elif k=="return":
            call=calls.pop(seat)
            require(call["call"]==d["call"] and ("target" not in call or d["target"]==call["target"]), "return")
        elif k=="execution":
            require(key not in tickets,"ticket replay")
            tickets[key]=(f,d["goal"],d["legal"])
            if d["legal"] is not None:
                require(key[1]==steps[-1]["seq"] and seat==steps[-1]["seat"] and
                        d["goal"]==steps[-1]["choice"]["target"] and d["legal"]==steps[-1]["legal"],"executed target")
            else:
                stats["resumed"]+=1
        elif k=="callback":
            require(key in tickets and key not in done and tickets[key][1]==d["goal"],"callback")
            callbacks[key]+=1
        elif k=="actions":
            require(key not in done and (d["start"],d["target"],d["legal"])==tickets[key] and
                    d["end"]==f and d["episode"]==game and d["requests"]==callbacks[key],"closed")
            if seat in calls and d["reason"]=="native_deadline":
                stats["expireInCall"]+=1
            done[key]=d
    require(not calls and len(steps)==len(choices) and set(tickets)==set(done),"drain")
    stats.update(games=1,zero=int(not steps),ranks=len(steps),closures=len(done),
                 delivered=len(delivered),callbacks=sum(callbacks.values()))
    return dict(game=game,actors=ids,rows=steps)


def history(tmp, archive=ARCHIVE):
    b=archive.read_bytes()
    require(digest(b)==PARENT,"parent archive")
    games, sources, stats = [], {}, Counter()
    with ZipFile(BytesIO(b)) as z:
        for child in sorted(p for p in z.namelist() if p.endswith(".zip")):
            with ZipFile(BytesIO(z.read(child))) as src:
                for name,pin in SOURCES.items():
                    raw=src.read("evidence/run/pending/projected/"+name)
                    require(digest(raw)==pin,name)
                    sources[name]=raw.decode()
                for slot in "ab":
                    root="evidence/run/output/"+slot+"/"
                    work=tmp/str(len(games))
                    (work/"capture").mkdir(parents=True)
                    stream=list(map(strict,src.read(root+"capture/runtime.jsonl").splitlines()))
                    events=list(map(strict,src.read(root+"capture/events.jsonl").splitlines()))
                    packets=[src.read(root+"packet%d.json"%i) for i in (0,1)]
                    for i,b in enumerate(packets):
                        p=strict(b)
                        require(p["step"]==219 and p["model"]==ROUTE and digest(p["weights"].encode())==ROUTE,"packet")
                        (work/("packet%d.json"%i)).write_bytes(b)
                        game=p["game"]
                        data=replay(game,[r for r in stream if r["episode"]==game],events,stats)
                        games.append(dict(data,index=i,dir=str(work),packets=list(map(digest,packets))))
    require(len({g["game"] for g in games})==8 and stats["ranks"]==136 and stats["closures"]==149,
            "historical coverage")
    return sources,games,stats
