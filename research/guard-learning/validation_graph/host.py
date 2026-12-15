"""Pure .NET isolated receiver fixtures. No entry point or plug-in from the game."""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess

from legacy import digest, history
from reference import require, strict, same

HERE = Path(__file__).resolve().parent


def compile_run(tmp, sources, stdin, args):
    runtime=Path(shutil.which("dotnet")).resolve()
    sdk=runtime.parent/"sdk"
    compiler=next(p for p in sorted(sdk.glob("11.*/Roslyn/bincore/csc.dll"),reverse=True))
    framework=next(p for p in sorted((runtime.parent/"packs/Microsoft.NETCore.App.Ref").glob("11.*/ref/net11.0"),reverse=True))
    env=dict(os.environ,DOTNET_CLI_TELEMETRY_OPTOUT="1",DOTNET_NOLOGO="1",
             DOTNET_CLI_HOME=str(tmp),DOTNET_EnableDiagnostics="0")
    for name,content in sources.items():
        (tmp/name).write_text(content)
    (tmp/"reader.runtimeconfig.json").write_text(json.dumps(dict(runtimeOptions=dict(
        tfm="net11.0",framework=dict(name="Microsoft.NETCore.App",version="11.0.0")))))
    subprocess.run([runtime,compiler,"-nologo","-target:exe","-out:reader.dll","-nostdlib+",
                    *("-r:"+str(ref) for ref in sorted(framework.glob("*.dll"))),*sources],
                    env=env,cwd=tmp,check=True,timeout=45)
    return subprocess.check_output([runtime,"reader.dll",*args],env=env,cwd=tmp,
        input=json.dumps(stdin,separators=(",",":"),allow_nan=False).encode(),timeout=80).decode().splitlines()


def fixture_resident(text):
    # Retain the archived ticket checks. Replace just the selection segment in this throwaway harness.
    proc=text[text.index("    int Evaluate("):text.index("    const BindingFlags F")]
    anchor="        int pick=n;"
    require(proc.count(anchor)==1,"resident projection")
    proc=proc.replace(anchor, """        int? response=port.Take(wire,seat,seq,frame,origin,legal);
        if(response.HasValue) {
            int chosen=response.Value;
            publish("choice",new {ticket,source="graph",n=++Count,nIndex=n,original,
                index=chosen,target=chosen<0?0:legal[chosen]});
            return chosen;
        }
        int pick=n;""")
    return text[:text.index("    internal static JsonDocument Load()")]+"""
    readonly GraphReceiver port;
    internal Resident(string name,int index,GraphReceiver receiver,Action<string,object> emit) {
        game=name; port=receiver; publish=emit;
        Check(App.GetData("probe.evaluate")==null,"stale");
        if(port.Mode!="active") policy=new HotPolicy(game,index);
        App.SetData("probe.evaluate",(Func<string,string,int,int,int,int,int[],double[],int>)Evaluate);
    }
    internal void End() {port.Finish(calls);}
""" +proc+"}\n"


def binding(step, game, actor, active, event):
    # Deliberately pick a different target when possible. This only tests transport.
    row=step["choice"]
    ticket=row["ticket"]
    legal=step["legal"]
    index=(row["index"]+1)%len(legal) if legal else -1
    target=legal[index] if legal else 0
    data=dict(legal=legal,source="graph",index=index,viaRank=active,choice="patrol" if legal else "empty")
    common=dict(schema="intent-graph/1",game=game,seat=step["seat"],actor=actor,frame=step["frame"],
                mode="active" if active else "shadow",taskId=None,seq=None,call=step["outer"])
    p=dict(common,event=event,kind="proposal",data=dict(data,mask=[True]*len(legal),goal=target or None))
    b=dict(common,event=event+1,kind="rank_bind",data=dict(data,target=target,origin=step["origin"],
           rankCall=ticket["call"],rankSeq=ticket["seq"],binding=ticket["binding"],proposal=event))
    return p,b


def case(game,mode):
    steps=[]
    picks=[]
    numbers=Counter()
    for row in game["rows"]:
        s=row["seat"]
        active=mode=="active"
        if mode!="off":
            p,b=binding(row,game["game"],game["actors"][int(s[1])],active,numbers[s]+1)
            steps.extend([p,b] if active else [p])
            numbers[s]+=2 if active else 1
        selected=row["choice"].copy()
        if active:
            selected.update(index=b["data"]["index"],target=b["data"]["target"],source="graph")
        picks.append(selected)
        steps.append(dict(row,expected=selected["index"]))
    return dict(game,rows=None,mode=mode,steps=steps),picks


def examples(game):
    base,_=case(game,"active")
    def vector(*blocks):
        return dict(base,steps=list(blocks))
    p,b,e=base["steps"][:3]
    bad=[]
    def deny(name,why,*rows):
        bad.append((name,vector(*rows),why))
    deny("early","missing bind",p,e)
    deny("orphan","unexpected bind",dict(b,event=1))
    deny("missing selector","not drained",p,b)
    deny("wrong event","ordinal",dict(p,event=2))
    deny("slot","owner",dict(p,mode="shadow"))
    deny("actor","owner",dict(p,actor=p["actor"]+1))
    deny("episode","owner",dict(p,game="old"))
    deny("reuse","unexpected bind",p,b,e,dict(b,event=3))
    deny("changed wire","rank identity",p,b,dict(e,wire=e["wire"]+" "))
    deny("unserved","unserved proposal",p,b,dict(p,event=3,kind="commit"))
    deny("task","proposal identity",p,dict(b,taskId=1))
    deny("choose vs rank","proposal identity",p,dict(b,call=b["call"]+1))
    deny("keep with ranking","authority",dict(p,data=dict(p["data"],choice="keep")))
    deny("shadow bind","unexpected bind",dict(b,event=1,mode="shadow"))
    bad[-1][1]["mode"]="shadow"
    deny("no parent fallback","missing bind",e)
    for k,v in (("rankSeq",90),("rankCall",90),("origin",90),("binding","0"*64),
                ("proposal",0),("target",1),("legal",b["data"]["legal"][::-1])):
        why="proposal reference" if k in ("proposal","target","legal") else "rank identity"
        deny(k,why,p,dict(b,data=dict(b["data"],**{k:v})),e)
    deny("mask","selection",dict(p,data=dict(p["data"],mask=[False]*len(e["legal"]))))
    wire=strict(e["wire"])
    wire["packet"]["rows"].reverse()
    raw=json.dumps(wire)
    deny("rebound row order","wire rows",p,dict(b,data=dict(b["data"],binding=digest(raw.encode()))),
         dict(e,wire=raw))
    deny("native winner","native maximum",p,b,dict(e,original=-1))
    return bad


def transitions(game):
    # Keep is not a rank. The empty rank increments rankCall without consuming an execution number.
    result=dict(game,rows=None,mode="active",steps=[])
    previous=deepcopy(game["rows"][0])
    actor=game["actors"][int(previous["seat"][1])]
    total=[]
    for n,(call,seq,rooms) in enumerate(((1,1,[20]),(3,2,[]),(4,2,[40,50])),1):
        row=deepcopy(previous)
        c=dict(game=game["game"],frame=call,seat=row["seat"],seq=seq,call=n,origin=10,legal=rooms)
        wire=json.dumps(dict(context=c,packet=dict(version="route-descriptor/1",
                        rows=[dict(id=i,values=[0]*6) for i in rooms])))
        ticket=dict(game=c["game"],seat=c["seat"],call=n,seq=seq,frame=call,binding=digest(wire.encode()))
        choice=dict(ticket=ticket,n=n,nIndex=0 if rooms else -1,original=rooms[0] if rooms else 0,index=0)
        row.update(legal=rooms,origin=10,seq=seq,outer=call,frame=call,wire=wire,
                   original=choice["original"],scores=[0]*len(rooms),choice=choice)
        p,b=binding(row,game["game"],actor,True,len(result["steps"])-n+2)
        idx=b["data"]["index"]
        result["steps"].extend([p,b,dict(row,expected=idx)])
        total.append(dict(choice,index=idx,target=b["data"]["target"],source="graph"))
        if n==1:
            keep=dict(p,event=3,frame=2,call=2,taskId=1,seq=1,
                      data=dict(p["data"],choice="keep",index=None,viaRank=False))
            result["steps"]+=[keep,dict(keep,event=4,kind="keep")]
    return result,total


def verify_host(tmp,raw,pin,archive):
    sources,games,stats=history(tmp,archive)
    sources["Resident.cs"]=fixture_resident(sources["Resident.cs"])
    for f in ("GraphReceiver.cs","Harness.cs"):
        sources[f]=(HERE/f).read_text()
    (tmp/"model.json").write_bytes(raw)
    tests=[case(g,m) for g in games for m in ("off","shadow","active")]
    one=next(g for g in games if g["rows"] and len(g["rows"][0]["legal"])>1)
    tests.append(transitions(one))
    bad=examples(one)
    todo=[(str(n),obj,None) for n,(obj,_) in enumerate(tests)]+bad
    for name,obj,why in todo:
        obj["steps"]=[json.dumps(x,separators=(",",":")) if "kind" in x else x for x in obj["steps"]]
    lines=compile_run(tmp,sources,[b for _,b,_ in todo],["model.json",pin])
    require(len(lines)==len(todo),"host count")
    parents={}
    for i,(name,obj,why) in enumerate(todo):
        answer=strict(lines[i])
        require(answer["why"]==why, "response "+name+" "+str(answer["why"]))
        if why is not None:
            continue
        actions=answer["actions"]
        picks=[a["datum"] for a in actions if a["kind"]=="choice"]
        draws=[a["datum"] for a in actions if a["kind"]=="proposal"]
        require(same(picks,tests[i][1]) and answer["observed"]==len(picks),"selector "+name)
        require(answer["trace"]==sum(type(s) is str for s in obj["steps"]),"callback count")
        if obj["mode"]=="off":
            require([d["sample"]["counter"] for d in draws]==list(range(len(picks))),"cursor")
            parents[obj["game"]]=actions
        elif obj["mode"]=="shadow":
            require(same(parents[obj["game"]],actions),"parent drift")
        else:
            require(not draws,"active parent draw")
    return dict(legacy=stats, syntheticCases=len(tests), denied=len(bad), oldSHA256=digest(archive.read_bytes()))
