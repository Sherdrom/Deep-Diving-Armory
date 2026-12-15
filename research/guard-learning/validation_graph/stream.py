"""One-pass G1 reader. Cross-check the graph callback against independent runtime rows."""
from collections import Counter
from hashlib import sha256

from reference import ZERO, domain, finite, forward, match, require, same, strict


def index_runtime(rows, game, actors):
    """Capture only what was already received at each prefix, including in-call expiry."""
    current, calls, closed = {}, {}, {}
    rank_count = Counter()
    executed, callbacks, seen = {}, Counter(), set()
    newest={}
    for r in rows:
        k,d,f=r["channel"],r["data"],r["frame"]
        s=d.get("seat",d.get("actor"))
        if k=="enter":
            key=s,d["call"]
            require(s in actors and s not in current and key not in calls, "runtime call")
            last=closed.get((s,newest.get(s)))
            available=last["seq"] if last and last["outcome"]!="censored" else None
            current[s]=calls[key]=dict(frame=f,origin=d["origin"],rankCall=rank_count[s]+1,
                                      available=available,nextSeq=newest.get(s,0)+1)
        elif k=="actions":
            t=s,d["seq"]
            require(t in executed and t not in closed and d["episode"]==game and d["end"]==f and
                    executed[t]==(d["start"],d["target"]) and callbacks[t]==d["requests"], "closure")
            closed[t]=d
        elif k=="before":
            require("previous" not in current[s] and "rank" not in current[s],"late receipt")
            previous=d["previous"]
            if previous is not None:
                t=s,previous["seq"]
                require(t in closed and same(previous,closed[t]) and previous["end"]<=f,"unseen receipt")
            current[s]["previous"]=previous
        elif k=="route_inputs":
            wire=d["wire"]
            parsed=strict(wire)
            c=parsed["context"]
            s=c["seat"]
            call=current[s]
            rank_count[s]+=1
            require("previous" in call and "wire" not in call and same(
                [game,s,rank_count[s],call["origin"],call["frame"]],
                [c["game"],c["seat"],c["call"],c["origin"],c["frame"]]) and c["frame"]==f,
                "runtime rank")
            binding=sha256(wire.encode()).hexdigest()
            require(binding==d["binding"] and
                    [row["id"] for row in parsed["packet"]["rows"]]==c["legal"],"runtime binding")
            call.update(wire=c,binding=binding)
        elif k=="ranks":
            call=current[s]
            c=call["wire"]
            require("rank" not in call and same([d["id"],d["seq"],d["legal"],d["room"],f],
                [actors[s],c["seq"],c["legal"],c["origin"],c["frame"]]), "runtime domain")
            call["rank"]=d["pick"]["actual"]
        elif k=="execution":
            key=s,d["seq"]
            require(s in actors and key not in executed and key[1]==newest.get(s,0)+1,"execution")
            newest[s]=key[1]
            executed[key]=(f,d["goal"])
            if d["legal"] is not None:
                call=current[s]
                require(call["rank"]==d["goal"] and call["wire"]["seq"]==d["seq"] and
                        d["legal"]==call["wire"]["legal"],"execution target")
                call["executed"]=True
        elif k=="callback":
            t=s,d["seq"]
            require(t in executed and t not in closed and executed[t][1]==d["goal"],"callback")
            callbacks[t]+=1
            seen.add((s,d["seq"],d["goal"],f))
        elif k=="return":
            call=current.pop(s)
            require(call is calls[s,d["call"]] and call["frame"]==f and
                    ("wire" in call)==("rank" in call)==("previous" in call),"runtime return")
            call["target"]=d["target"]
            if "rank" in call:
                require((call["rank"] or None)==(d["target"] or None) and
                        bool(call["rank"])==bool(call.get("executed")),"rank return")
    require(not current and set(executed)==set(closed),"dangling execution")
    return calls,seen


def clamp(x):
    return min(1.,max(0.,x))


def observation(d, task, last_time, previous_gap, issued):
    """Rebuild 14+16+6 from the contemporaneous primitives, never from the proposal."""
    ids,at,links=d["ids"],d["at"],d["links"]
    dist,legal=domain(ids,links,at)
    require(ids[at]==d["origin"] and same(d["legal"],[ids[i] for i in legal]), "observation legal")
    now=d["now"]
    require(finite(now) and now>=0 and (last_time is None or last_time<=now), "time")
    can=d["canKeep"]
    require(type(can) is bool, "keep flag")
    goal=d["dest"] if can else None
    if can:
        require(d["cache"] and task and ids[goal]==task["goal"] and
                (goal==at or d["active"]==task["seq"]) and d["deadline"]>now, "stale keep")
    signal=d["signal"]
    nodes=[]
    for i,room in enumerate(ids):
        row=[]
        for key,scale in (("own",24),("peer",24),("claim",5)):
            age=d[key][i]
            require(age is None or finite(age) and age>=0, "visit age")
            row.extend([1. if age is None else clamp(age/scale),float(age is not None)])
        hops=dist.get(i,0)
        nodes.append(row+[1./hops if hops else 0.,clamp(len(links[i])/5),int(i==at),int(i==goal),
            int(signal is not None and signal["goal"]==room),clamp(d["width"][i]/2000),
            clamp(d["height"][i]/500),clamp(d["gap"][i]/1500)])
    match(d["x"],nodes,"node input")
    progress=can and previous_gap is not None
    scene=[int(can),clamp((d["deadline"]-now)/6) if can else 0.,
           clamp((now-task["issuedAt"])/6) if can else 0.,nodes[goal][13] if can else 0.,
           int(progress),max(-1.,min(1.,(previous_gap-d["gap"][goal])/375)) if progress else 0.,
           int(d["path"] is not None),int(d["path"] is False),int(can and at==goal),
           0. if last_time is None else clamp(now-last_time),int(signal is not None),
           clamp(signal["age"]/4) if signal else 0.,clamp(signal["duration"]) if signal else 0.,
           int(bool(signal and signal["confirmed"])),int(bool(signal and signal["covered"])),
           int(can and issued)]
    match(d["scene"],scene,"scene input")
    return dict(d,x=nodes,scene=scene,goal=goal)


def follow(w,game,seat,actor,mode,rows,calls,seen,stats):
    h=ZERO
    task=turn=last_time=gap=delivered=None
    proposal=reply=None
    invalidated=None
    sent=set()
    frame=-1
    choices=mission=0
    worst=0.
    active=mode=="active"
    for i,row in enumerate(rows,1):
        kind,d,at,call=(row[k] for k in ("kind","data","frame","call"))
        require(type(at) is int and at>=frame and same(
            [row[k] for k in ("schema","game","seat","actor","mode","event")],
            ["intent-graph/1",game,seat,actor,mode,i]), "graph owner")
        frame=at
        if invalidated is not None:
            require(kind=="end" and d["reason"]=="invalid" and frame==invalidated, "invalid point retained")
            invalidated=None
        stats[kind]+=1
        if kind!="commit":
            require(same([row["taskId"],row["seq"]],[task["id"],task["seq"]] if task else [None,None]),
                    "mission identity")
        if kind=="enter":
            choices+=1
            require(turn is None and same(call,choices) and (seat,call) in calls, "nested call")
            turn=calls[seat,call]
            require(same([at,d["origin"],d["rankCall"]],[turn["frame"],turn["origin"],turn["rankCall"]]),
                    "enter identity")
            require(d["rankSeq"]==turn["nextSeq"] and
                    ("wire" not in turn or d["rankSeq"]==turn["wire"]["seq"]), "rank sequence")
            proposal=reply=ob=result=bound=None
            feedback=False
        elif kind in ("observation","proposal","feedback","rank_bind","commit","keep","empty","legacy_cache","return"):
            require(turn is not None and same([call,at],[choices,turn["frame"]]), "call identity")
            ranked="wire" in turn
            if kind=="observation":
                require(ob is None and proposal is None and d["origin"]==turn["origin"], "observation order")
                require(same(d["delivered"],delivered), "feedback history")
                require(same(d["available"],turn["available"]), "available before observation")
                if task is not None and d["dest"]>=0 and d["ids"][d["dest"]]==task["goal"]:
                    task=dict(task,deadline=d["deadline"])
                require(same(task,d["task"]),"previous task")
                match(d["before"],h,"personal memory")
                # A closed cross-room ticket can have issued=null while the same mission
                # still owns its point. First dispatch is a fact of that mission.
                ob=observation(d,task,last_time,gap,task is not None and task["seq"] in sent)
                result=forward(w,ob,h)
                match(d["extra"],result["extra"],"extra input")
            elif kind=="proposal":
                require(ob is not None and proposal is None and not feedback,"proposal order")
                proposal=i
                require(same([d[k] for k in ("choice","index","goal","legal","mask","source","viaRank")],
                        [result["choice"],result["index"],result["goal"],ob["legal"],ob["mask"],"graph",
                         active and result["choice"]!="keep"]), "actor")
                for name in ("scores","value","fused","after","keepScore"):
                    if result[name] is None:
                        require(d[name] is None, "no keep")
                    else:
                        worst=max(worst,match(d[name],result[name],"result "+name))
                if active:
                    require(d["viaRank"]==ranked and result["goal"]==(turn["target"] or None),"active rank")
            elif kind=="feedback":
                require(ranked and not feedback and proposal is not None and bound is None and
                        d["proposal"]==proposal and same(d["previous"],turn["previous"]), "delivery order")
                feedback=True
                delivered=None if d["previous"] is None else d["previous"]["seq"]
                if delivered is not None:
                    stats["previous"]+=1
            elif kind=="rank_bind":
                require(active and ranked and feedback and bound is None and reply is None,"bind authority")
                c=turn["wire"]
                require(same([d[k] for k in ("proposal","source","viaRank","rankSeq","rankCall","origin",
                              "legal","index","target","binding")],
                    [proposal,"graph",True,c["seq"],c["call"],ob["origin"],ob["legal"],result["index"],
                     result["goal"] or 0,turn["binding"]]),"binding")
                bound=i
            elif kind in ("commit","keep","empty","legacy_cache"):
                require(proposal is not None and d["proposal"]==proposal and reply is None, "task proposal")
                reply=kind
                if kind=="commit":
                    mission+=1
                    require(ranked and (bound is not None)==active and task is None, "commit order")
                    task=d["task"]
                    require(same([task["id"],task["seq"],task["goal"],task["binding"],task["start"],
                                  d["binding"],d["source"],row["taskId"],row["seq"]],
                            [mission,turn["wire"]["seq"],turn["target"],turn["binding"],at,
                             turn["binding"],"graph" if active else "parent",mission,turn["wire"]["seq"]]), "commit")
                    require(task["original"]==ob["defaults"][ob["ids"].index(task["goal"])],"representative")
                    match(task["issuedAt"],ob["now"],"start clock")
                    match(task["originalDeadline"],ob["now"]+6,"original deadline")
                    match(task["deadline"],task["originalDeadline"],"commit deadline")
                    gap=task["gap"]
                elif kind=="keep":
                    require(not ranked and task and turn["target"]==task["goal"] and
                            same(d["task"],dict(task,gap=d["task"]["gap"],deadline=d["deadline"])), "reissued")
                    task=d["task"]
                    gap=task["gap"]
                    match(gap,ob["gap"][ob["ids"].index(task["goal"])],"gap")
                elif kind=="empty":
                    require(ranked and not turn["target"] and not task, "empty")
                else:
                    require(not active and not ranked,"unranked")
            elif kind=="return":
                require((reply is not None)==(ob is not None) and ranked==feedback and
                        (bound is not None)==(active and ranked) and
                        same([d["proposal"],d["ranked"],d["goal"],d["binding"]],
                             [proposal,ranked,turn["target"] or None,turn.get("binding")]), "turn not drained")
                if ob is not None:
                    h=result["after"]
                    last_time=ob["now"]
                turn=None
        elif kind=="end":
            require(task is not None and same(d["task"],task), "end identity")
            task=gap=None
            if d["reason"]=="retired":
                h=ZERO
        elif kind=="seek":
            require(task and d["goal"]==task["goal"] and d["point"]==task["point"], "seek task")
            if d["sent"]:
                if not d["final"]:
                    require((seat,task["seq"],task["goal"],at) in seen, "unobserved callback")
                    sent.add(task["seq"])
                task=dict(task,phase="final" if d["final"] else "transit")
        elif kind=="point_end":
            require(task and d["id"]==task["point"], "point end")
            if d["reason"]=="invalid" and active:
                invalidated=frame
            elif d["reason"]=="invalid":
                task=dict(task,point=task["original"])
                gap=None
        elif kind=="enter_room":
            task=dict(task,phase="final")
            require(same(d["task"],task),"entered")
        elif kind=="listen":
            require(d["keep"] is (active and d["valid"]) and same(d["task"],task),"listen authority")
            if d["keep"]:
                require(task and d["goal"]==task["goal"] and d["path"] is not False and
                        d["patrolling"] and d["now"]<d["deadline"],"invalid listen")
                stats["listenKept"]+=1
        else:
            require(kind=="unbound_seek" and not (active and d["sent"]), "unknown graph event")
    require(turn is None and task is None and invalidated is None and
            choices==sum(k[0]==seat for k in calls),"unfinished")
    return worst
