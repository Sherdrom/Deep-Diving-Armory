"""Development-only projection of already signed rows. No policy or reward computation."""
from collections import Counter, defaultdict, deque

from modules_reader import G1, fields, require, same

FLAGS = dict(scope="development_only", trainable=False)


def pick(d, *keys):
    return {k:d[k] for k in keys}


def decision(ob, p):
    """Keep wins an exact tie, followed by the first unmasked candidate in wire order."""
    fields(p, "actor domain", legal=ob["legal"], mask=ob["mask"], source="graph")
    ids, mask, scores = p["legal"], p["mask"], p["scores"]
    require(len(set(ids)) == len(ids) == len(mask) == len(scores)
            and all(type(x) is bool for x in mask), "domain width")
    require(not ob["canKeep"] or 0 <= ob["dest"] < len(ob["ids"]), "keep index")
    keep = ob["ids"][ob["dest"]] if ob["canKeep"] else None
    require((keep is None) == (p["keepScore"] is None), "keep availability")
    options = [] if keep is None else [(p["keepScore"], keep, None)]
    options += [(scores[i], room, i) for i,room in enumerate(ids) if mask[i]]
    require(len({x[1] for x in options}) == len(options), "duplicated alternative")
    _, goal, index = max(options, key=lambda x:x[0], default=(None,None,-1))
    fields(p, "deterministic choice", goal=goal, index=index, viaRank=index is not None)
    require((index is None) == (p["choice"] == "keep"), "keep choice")
    return dict(pick(p, "legal","mask","scores","keepScore","goal","index","choice"),
                keep=keep, options=len(options), rule="first_max_keep_first")


def execution_index(seat, rt):
    """The runtime clock brackets calls. Do not compare its line numbers to joint lines."""
    starts, closed, switches, refs = {}, {}, {}, defaultdict(dict)
    callbacks = defaultdict(deque)
    entered = last = outstanding = None
    for line, r in rt:
        k, d, frame = r["channel"], r["data"], r["frame"]
        if d.get("seat",d.get("actor")) != seat:
            continue
        seq = d.get("seq")
        if k == "enter":
            entered = d["call"]
            refs[entered]["enter"] = line
        elif k == "before":
            refs[entered]["before"] = line
        elif k == "return":
            require(entered == d["call"], "runtime return")
            refs[entered]["return"] = line
            last, entered = entered, None
        elif k == "execution":
            require(seq not in starts and d["legal"] is not None, "unbound execution")
            starts[seq] = dict(frame=frame, runtime=line, call=entered, goal=d["goal"])
        elif k == "callback":
            require(outstanding is None, "nested callback")
            outstanding = (line, seq, frame, d["goal"])
        elif k == "callback_return":
            require(outstanding and outstanding[1:] == (seq,frame,d["goal"]), "callback return")
            callbacks[seq,frame,d["goal"]].append((outstanding[0],line))
            outstanding = None
        elif k == "switches":
            require(seq not in switches, "duplicate switch")
            switches[seq] = dict(runtime=line, **pick(d,"frame","next","safety"))
        elif k == "actions":
            require(seq in starts and seq not in closed, "duplicate or orphan close")
            closed[seq] = dict(pick(d, "issued","end","outcome","reason","requests"),
                               runtime=line, execution=starts[seq], switch=switches.get(seq),
                               insideCall=entered, lastReturnedCall=last)
    require(entered is outstanding is None and starts.keys() == closed.keys()
            and switches.keys() <= closed.keys(), "truncated runtime")
    return refs, closed, callbacks


def deliver(inbox, ob, turn):
    """Only the last receive for a particular field and room can supply its next age."""
    for (name,room), msg in inbox.items():
        i = ob["ids"].index(room)
        age = ob["now"] - msg["now"]
        col, scale = (2,24) if name == "peer" else (4,5)
        require(msg["joint"] < turn["obsJoint"] and age >= -1e-7 and ob[name][i] is not None and
                abs(ob[name][i] - age) <= 2e-6 and ob["x"][i][col+1] == 1 and
                abs(ob["x"][i][col] - min(1., max(0., age)/scale)) <= 2e-6,
                "unconfirmed received observation")
        msg["visibility"][name] = dict(status="observed", proposal=turn["proposal"],
                                       joint=turn["obsJoint"], frame=turn["frame"])
        turn["received"].append(dict(field=name, room=room, receiveJoint=msg["joint"]))
    inbox.clear()


def enqueue(inbox, msg):
    msg["visibility"] = {}
    for name, room in (("peer",msg["room"]), ("claim",msg["goal"])):
        if room is None:
            continue
        old = inbox.get((name,room))
        if old:
            old["visibility"][name] = dict(status="overwritten", byJoint=msg["joint"])
        msg["visibility"][name] = dict(status="no_next_observation")
        inbox[name,room] = msg


def module_event(e, r, mode, pending, inbox):
    """Only suggestion fields record the network's choice. Attribute actual effects separately."""
    name, k, d = r["module"], r["kind"], r["data"]
    active = mode == "active"
    if k == "point":
        valid = d["reason"] is None
        choice = max(range(len(d["ids"])), key=d["scores"].__getitem__) if valid else None
        fields(d, "point reduction", choice=choice, applied=active and valid,
               index=choice if active and valid else d["legacy"])
        e.update(pick(d, "ids","choice","legacy","applied","index","point","reason","goal","rankSeq"),
                 legal=valid, taskSeq=d["rankSeq"])
    elif k in ("query","request","ladder"):
        valid = d["reason"] is None
        require(valid == (d["score"] is not None and d["local"] is not None), "head opportunity")
        yes = d["score"] > 0 if valid else None
        e.update(pick(d,"reason","goal","score"), legal=valid, suggestion=yes)
        if k == "request":
            fields(d, "transmission", include=yes, outgoing=None if active and yes is False else d["goal"])
            e.update(pick(d, "message","room","outgoing","now"))
        elif k == "query":
            fields(d, "gait override", requested=bool(yes), added=active and bool(yes) and not d["legacy"],
                   returned=d["legacy"] or active and bool(yes))
            e.update(pick(d, "added","legacy","returned"))
            if valid:
                pending.setdefault((name,r["seq"]), e)
        else:
            fields(d, "ladder", requested=yes, apply=active and yes)
            e.update(pick(d,"apply","ladder"))
    elif k == "skip":
        e.update(legal=False, reason=d["reason"])
    elif k == "sent":
        e.update(pick(d, "message","room","goal","accepted"))
    elif k == "receive":
        e.update(pick(d, "message","room","goal","now","sender","senderTask","senderProposal"))
        enqueue(inbox, e)
    elif k == "result":
        e.update(pick(d, "request","ladder","accepted"))
        pending[name,r["seq"]] = e
    elif k == "successor":
        query = pending.pop((name,r["seq"]))
        fields(d, "successor", trigger=query["event"], at=query["frame"],
               sourceProposal=query["ownerProposal"])
        require(e["frame"] > query["frame"], "noncausal successor")
        e.update(pick(d,"trigger","sourceProposal","room","x0","y0","x","y"),
                 ownerProposal=d["sourceProposal"], triggerJoint=query["joint"])
        query["successorJoint"] = e["joint"]
    elif k == "end":
        query = pending.pop((name,r["seq"]), None)
        fields(d, "unobserved trigger", unobserved=query and query["event"])
        e.update(pick(d, "reason","unobserved"))
        if query:
            query["unobservedAtEnd"] = e["joint"]
    elif k == "point_end":
        e.update(pick(d,"reason","inside","point"))
    else:
        require(k in ("commit","keep"), "unknown module event")


def link_observations(turns, end):
    for i,t in enumerate(turns):
        nxt = turns[i+1] if i+1 < len(turns) else None
        stop = nxt["frame"] if nxt else end
        seconds = nxt["now"] - t["now"] if nxt else None
        require(stop >= t["frame"] and (not nxt or
                (nxt["obsJoint"] > t["returnJoint"] and seconds >= 0)), "next observation")
        t["next"] = dict(proposal=nxt and nxt["proposal"], obsJoint=nxt and nxt["obsJoint"],
                         frameGap=stop-t["frame"], seconds=seconds, boundary="next" if nxt else "episode_end")
        t.update(ownedJoint=[], intervalJoint=[])


def track(game, seat, actor, mode, rows, calls, rt, points, end, dead):
    refs, closed, callbacks = execution_index(seat, rt)
    turns, tasks, events = [], {}, []
    by_call = {r["call"]:r["event"] for _,_,r in rows if r["kind"] == "proposal"}
    pending, inbox, latest = {}, {}, {}
    turn = ob = active = delivered = None
    for line, source, r in rows:
        s, k, d, n = r["schema"], r["kind"], r["data"], r["seq"]
        if s == G1 and k == "enter":
            require(ob is None, "nested observation")
            continue
        if s == G1 and k == "observation":
            call = r["call"]
            require(call == len(turns)+1 and ob is None, "call order")
            signal = calls[seat,call]
            fields(signal, "personal runtime", frame=r["frame"], origin=d["origin"], available=d["available"])
            fields(d, "prior delivery", delivered=delivered)
            prior = d["task"]
            require((r["taskId"],r["seq"]) == ((prior["id"],prior["seq"]) if prior else (None,None)),
                    "prior task identity")
            clue = d["signal"]["goal"] if d["signal"] is not None else None
            marked = [room for room,x in zip(d["ids"], d["x"]) if x[10]]
            require(marked == ([] if clue is None else [clue]) and
                    d["scene"][10] == int(clue is not None), "signal goal")
            if d["canKeep"]:
                require(prior and prior["goal"] == d["ids"][d["dest"]], "keep goal")
            ob = d
            turn = dict(FLAGS, frame=r["frame"], call=call, obsGraph=source, obsJoint=line, proposal=by_call[call],
                        obsEvent=r["event"],
                        now=d["now"], origin=d["origin"], runtime=refs[call], received=[],
                        available=d["available"], delivered=delivered, priorTask=r["taskId"],
                        priorSeq=r["seq"], signalGoal=clue)
            scene = d["scene"]
            turn["observed"] = dict(ongoing=bool(scene[0]), issued=bool(scene[15]), final=bool(scene[8]),
                                    progress=scene[5] if scene[4] else None,
                                    blocked=bool(scene[7]) if scene[6] else None)
            turns.append(turn)
            deliver(inbox, d, turn)
            if delivered is not None:
                tasks[delivered].setdefault("deliveredVisible", dict(proposal=turn["proposal"], joint=line))
            if d["available"] is not None:
                tasks[d["available"]].setdefault("firstAvailable", dict(proposal=turn["proposal"], joint=line))
            continue
        window = turn and turn["proposal"]
        if s == G1 and k == "proposal":
            require(ob is not None and window == r["event"] and "policy" not in turn, "proposal order")
            turn.update(policy=decision(ob,d), proposalJoint=line, proposalGraph=source)
            continue
        if s == G1 and k == "return":
            require(ob is not None and "adopted" in turn and r["call"] == turn["call"], "missing adoption")
            fields(d, "returned action", goal=turn["policy"]["goal"], proposal=window, ranked="wire" in signal)
            require(d["goal"] == (signal["target"] or None), "runtime target")
            turn.update(returnJoint=line, returnGraph=source)
            ob = None
            continue
        if s == G1 and k in ("commit","keep","empty"):
            fields(d, "task proposal", proposal=window)
            require(ob is not None and "adopted" not in turn, "duplicate adoption")
            if k == "empty":
                require(n is None and not turn["policy"]["options"], "nonempty target")
            else:
                t = d["task"]
                fields(t, "task identity", id=r["taskId"], seq=n, goal=turn["policy"]["goal"])
                if k == "commit":
                    require(active is None and n not in tasks and n in closed, "duplicate/open task")
                    action = closed[n]
                    fields(action["execution"], "execution", call=r["call"], goal=t["goal"], frame=r["frame"])
                    require(t["binding"] == signal["binding"] and signal["wire"]["seq"] == n, "task ticket")
                    tasks[n] = dict(FLAGS, **pick(t,"id","seq","binding","goal","point","start","issuedAt"),
                                    commitJoint=line, openedBy=window, keeps=0, action=action, spatial=[])
                    active = n
                else:
                    require(n == active and "wire" not in signal and turn["policy"]["choice"] == "keep",
                            "keep without active task")
                    fields(tasks[n], "keep changed ticket", **pick(t,"id","binding","point","goal"))
                    tasks[n]["keeps"] += 1
                latest[n] = window
            turn.update(adopted=k, adoptionJoint=line, task=r["taskId"], seq=n)
            continue
        if s == G1 and k in ("feedback","rank_bind"):
            require(ob is not None and d["proposal"] == window, "ranking order")
            if k == "rank_bind":
                fields(d, "ranking", binding=signal["binding"], legal=turn["policy"]["legal"],
                       index=turn["policy"]["index"], target=turn["policy"]["goal"] or 0)
                turn["rankJoint"] = line
            else:
                fields(d, "actual feedback", previous=signal["previous"])
                delivered = d["previous"] and d["previous"]["seq"]
                turn.update(feedbackJoint=line, feedbackAfterChoice=delivered)
                if delivered is not None:
                    require("delivery" not in tasks[delivered], "duplicate delivery")
                    tasks[delivered]["delivery"] = dict(joint=line, graph=source, frame=r["frame"],
                        intervalProposal=window, runtimeBefore=refs[r["call"]]["before"])
            continue
        owner = latest.get(n)
        e = dict(FLAGS, **pick(r,"frame","event","taskId","seq"), kind=k, joint=line,
                 intervalProposal=window, ownerProposal=owner)
        if s == G1:
            e.update(graph=source)
            require(n == active and (n is not None or k == "listen"), "orphan graph event")
            if k == "end":
                task = tasks[n]
                fields(d["task"], "task end", **pick(task,"id","seq","binding","goal"))
                e["reason"] = d["reason"]
                task["end"] = dict(e)
                active = None
            elif k == "seek":
                fields(d, "seek target", goal=tasks[n]["goal"], point=tasks[n]["point"])
                e.update(pick(d,"final","sent","phase"))
                if d["sent"] and not d["final"]:
                    queue = callbacks[n,r["frame"],d["goal"]]
                    require(queue, "missing callback")
                    e["callback"], e["callbackReturn"] = queue.popleft()
                    tasks[n].setdefault("firstSend", dict(e))
                elif d["sent"]:
                    tasks[n].setdefault("firstFinal", dict(e))
            elif k == "enter_room":
                tasks[n]["entry"] = dict(e)
            elif k == "point_end":
                e["reason"] = d["reason"]
            elif k == "listen":
                e.update(pick(d,"keep","valid","now"))
            else:
                raise ValueError("unknown graph event: "+k)
        else:
            if k == "point":
                owner = window
            require(owner == r["proposal"], "G2 proposal binding")
            if n is not None:
                require(tasks[n]["id"] == r["taskId"], "G2 task identity")
            e.update(module=r["module"], modules=source, ownerProposal=owner)
            module_event(e,r,mode,pending,inbox)
        events.append(e)
    require(ob is active is None and not pending and tasks.keys() == closed.keys() and
            not any(callbacks.values()) and len(turns) == len(refs) == len(by_call), "incomplete seat")
    link_observations(turns, end)
    proposals = {t["proposal"]:t for t in turns}
    for e in events:
        for key, target in (("ownerProposal","ownedJoint"), ("intervalProposal","intervalJoint")):
            if e[key] is not None:
                proposals[e[key]][target].append(e["joint"])
    for i,r in enumerate(points, 1):
        if r["seat"] == seat:
            task = tasks[r["seq"]]
            require(task["goal"] == r["goal"], "spatial target")
            if r["kind"] == "choice":
                fields(r["data"], "spatial binding", binding=task["binding"])
            else:
                require(r["data"]["id"] == task["point"], "spatial point")
            task["spatial"].append(dict(pick(r,"frame","kind"), spatial=i, reason=r["data"].get("reason")))
    for n,task in tasks.items():
        action = task["action"]
        require("end" in task and task.get("firstSend",{}).get("frame") == action["issued"],
                "task dispatch/termination")
        action["openedBy"] = task["openedBy"]
        action["runtimeInterval"] = by_call.get(action["insideCall"] or action["lastReturnedCall"])
        require(task["end"]["frame"] >= action["end"] and task["spatial"] and
                task["spatial"][0]["kind"] == "choice", "task chronology")
        if "delivery" in task:
            require(action["runtime"] < task["delivery"]["runtimeBefore"], "premature receipt")
        if "deliveredVisible" in task:
            require(task["delivery"]["joint"] < task["deliveredVisible"]["joint"], "receipt leakage")
        arrivals = [p for p in task["spatial"] if p["kind"] == "enter"]
        require(len(arrivals) == int(action["reason"] == "entered"), "spatial entry")
        if arrivals:
            require(arrivals[0]["frame"] == action["end"], "entry clock")
            task["afterEntryFrames"] = task["end"]["frame"] - action["end"]
            require(task["afterEntryFrames"] >= 0, "entry after task")
        if "entry" in task:
            require(arrivals and task["entry"]["frame"] == action["end"], "graph entry")
        task["termination"] = classify(task["end"]["reason"])
    return dict(FLAGS, game=game, seat=seat, actor=actor, mode=mode, personalDeath=dead,
                personalBoundary="death_sample" if dead else "alive_at_endpoint",
                episodeFrame=end, firstFrame=turns[0]["frame"] if turns else None,
                lastFrame=turns[-1]["frame"] if turns else None, decisions=turns,
                events=events, tasks=list(tasks.values()))


def classify(reason):
    return {"episode_end":"episode_cut", "reached":"completed", "expired":"deadline",
            "timeout":"timeout", "contact":"handoff", "policy_change":"handoff",
            "reassigned":"reassigned", "retired":"personal_stop"}.get(reason,"unclassified")


def join_messages(seats):
    """Messages cross actor namespaces only here. An accepted count alone proves no receipt."""
    messages = {}
    for line, seat, e in sorted((e["joint"],s,e) for s,t in seats.items()
                                for e in t["events"] if "message" in e):
        key, kind = e["message"], e["kind"]
        if kind == "request":
            require(key not in messages, "duplicate message")
            messages[key] = seat, e
            continue
        sender, request = messages[key]
        require("sentJoint" not in request and e["frame"] == request["frame"] and
                (e["goal"] is None or e["goal"] == request["outgoing"]), "message order")
        e["requestJoint"] = request["joint"]
        if kind == "receive":
            require(sender != seat and "receiveJoint" not in request, "duplicate/self receipt")
            fields(e,"sender", sender=sender, senderTask=request["taskId"],
                   senderProposal=request["ownerProposal"])
            request.update(receiveJoint=line, recipient=seat)
        else:
            require(kind == "sent" and seat == sender and e["goal"] == request["outgoing"]
                    and e["accepted"] >= int("receiveJoint" in request), "send mismatch")
            request.update(sentJoint=line, accepted=e["accepted"])
    require(all("sentJoint" in e for _,e in messages.values()), "missing send")


def authority(tracks):
    """Count decision opportunities and their distinct pre-decision tickets separately."""
    counts = Counter()
    tickets = defaultdict(set)
    for a in tracks:
        for d in a["decisions"]:
            p, clue = d["policy"], d["signalGoal"]
            allowed = {room for room,ok in zip(p["legal"],p["mask"]) if ok}
            if d["priorTask"] is None:
                counts["noTask"] += 1
                if clue in allowed:
                    counts["noTaskSignal"] += 1
                    counts["noTaskSelected"] += int(p["goal"] == clue)
                continue
            if p["keep"] is None:
                counts["notKeepable"] += 1
                continue
            key = (a["game"],a["seat"],a["actor"],d["priorTask"],d["priorSeq"])
            alternatives = allowed - {p["keep"]}
            for name, eligible, chosen in (
                ("keepable", True, p["goal"] == p["keep"]),
                ("anyRedirect", bool(alternatives), p["goal"] in alternatives),
                ("differentSignal", clue in alternatives, p["goal"] == clue),
            ):
                if eligible:
                    counts[name] += 1
                    tickets[name].add(key)
                    if chosen:
                        counts[name+"Chosen"] += 1
                        tickets[name+"Chosen"].add(key)
    result = dict(noTask=dict(decisions=counts["noTask"], legalSignal=counts["noTaskSignal"],
                              selected=counts["noTaskSelected"]), notKeepable=counts["notKeepable"])
    for name in ("keepable","anyRedirect","differentSignal"):
        result[name] = dict(decisions=counts[name], tasks=len(tickets[name]),
                            selected=counts[name+"Chosen"], selectedTasks=len(tickets[name+"Chosen"]))
    return result


def summary(tracks):
    tracks = list(tracks)
    turns = [d for a in tracks for d in a["decisions"]]
    tasks = [t for a in tracks for t in a["tasks"]]
    events = [e for a in tracks for e in a["events"]]
    heads = {}
    for head, kinds in (("space",("point",)), ("cooperation",("request",)),
                        ("state",("query",)), ("interaction",("skip","ladder"))):
        raw = [(i,e) for i,a in enumerate(tracks) for e in a["events"]
               if e.get("module") == head and e["kind"] in kinds]
        legal = [(i,e) for i,e in raw if e["legal"]]
        def unique(items):
            return len({(i,e["ownerProposal"]) for i,e in items if e["ownerProposal"] is not None})
        heads[head] = dict(raw=len(raw), unowned=sum(e["ownerProposal"] is None for _,e in raw),
                           rawOwners=unique(raw), legal=len(legal), owners=unique(legal),
                           unavailable=Counter(e["reason"] for _,e in raw if not e["legal"]))
    return dict(authority=authority(tracks), seats=len(tracks), noDecision=sum(not t["decisions"] for t in tracks),
                deaths=sum(t["personalDeath"] is not None for t in tracks),
                beforeFirstObservation=sum(e["intervalProposal"] is None for e in events),
                decisions=len(turns), nextDecisions=sum(t["next"]["proposal"] is not None for t in turns),
                single=sum(t["policy"]["options"]==1 for t in turns),
                multi=sum(t["policy"]["options"]>1 for t in turns),
                empty=sum(not t["policy"]["options"] for t in turns),
                keeps=sum(t["adopted"]=="keep" for t in turns), tasks=len(tasks),
                dispatched=sum("firstSend" in t for t in tasks),
                callbacks=sum("callback" in e for e in events),
                finalSeeks=sum(e.get("sent") and e["final"] for e in events if e["kind"]=="seek"),
                entry=sum("afterEntryFrames" in t for t in tasks),
                graphEntry=sum("entry" in t for t in tasks),
                zeroTail=sum(t.get("afterEntryFrames")==0 for t in tasks),
                finalStarted=sum("firstFinal" in t for t in tasks),
                actionReasons=Counter(t["action"]["reason"] for t in tasks),
                taskTermination=Counter(t["termination"] for t in tasks),
                taskReasons=Counter(t["end"]["reason"] for t in tasks),
                closedInNewInterval=sum(t["end"]["intervalProposal"]!=t["end"]["ownerProposal"] for t in tasks),
                firstAvailable=sum("firstAvailable" in t for t in tasks),
                delivered=sum("delivery" in t for t in tasks),
                visibleDelivery=sum("deliveredVisible" in t for t in tasks),
                deliveredWithoutPriorAvailable=sum("delivery" in t and "firstAvailable" not in t for t in tasks),
                undelivered=Counter(t["action"]["reason"] for t in tasks if "delivery" not in t),
                heads=heads, pointsApplied=sum(e.get("applied",False) for e in events),
                messages=sum(e["kind"]=="sent" for e in events),
                receives=sum(e["kind"]=="receive" for e in events),
                sendNoReceive=sum(e["kind"]=="request" and "receiveJoint" not in e for e in events),
                scoredSends=sum(e["kind"]=="request" and e["legal"] for e in events),
                activeOmit=sum(t["mode"]=="active" and e["kind"]=="request" and
                               e["suggestion"] is False for t in tracks for e in t["events"]),
                sameFrameVisible=sum(e["kind"]=="receive" and any(v.get("frame") == e["frame"]
                                      for v in e["visibility"].values()) for e in events),
                included=sum(e["kind"]=="request" and e["outgoing"] is not None for e in events),
                visibility={k:Counter(e["visibility"][k]["status"] for e in events
                                      if k in e.get("visibility",{})) for k in ("peer","claim")},
                runSuggested=sum(e["kind"]=="query" and e["suggestion"] is True for e in events),
                runAdded=sum(e.get("added",False) for e in events),
                runAddedWithSuccessor=sum(e.get("added",False) and "successorJoint" in e for e in events),
                successors=sum("successorJoint" in e for e in events),
                pendingAtEnd=sum("unobservedAtEnd" in e for e in events))
