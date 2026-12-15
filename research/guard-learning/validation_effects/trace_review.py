"""Cross-check the four historical task ledgers. Never fabricate authority rows for old games."""
from bisect import bisect_right
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sys
import zipfile


SOURCE = "92b38012bb4eb9d58d98c7584700ea2d2b97d2262108ebb7ae68bbd2b95e48f7"
FULL = "700c6cf59cb806802769f3a862aceb114f16959904f34fcdef825c2cac6516e1"


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def votes(raw, result, tag, totals, opportunities):
    """Use G1 evidence exclusively for option counts, including unused alternatives."""
    seat = result["seat"]
    turns = result["decisions"]
    ids = {k: [i for i,r in raw if r["kind"] == k and "module" not in r]
           for k in ("observation", "proposal", "return")}
    lookup = dict(raw)
    need(all(len(x)==len(turns) for x in ids.values()), "decision count")
    for v, (o, p, z) in enumerate(zip(*ids.values())):
        t = turns[v]
        before, suggested, returned = (lookup[i] for i in (o,p,z))
        b, d = before["data"], suggested["data"]
        # Compare observations with the executed return, independently of the derived policy.
        need(o < p < z and (o,p,z)==(t["obsJoint"],t["proposalJoint"],t["returnJoint"]), "turn bounds")
        need(t["proposal"]==suggested["event"]==returned["data"]["proposal"], "proposal identity")
        nxt = ids["observation"][v+1] if v+1<len(turns) else None
        need(nxt==t["next"]["obsJoint"] and (nxt is None or z<nxt), "next decision")
        old = b["task"]
        can = b["canKeep"]
        executed = returned["data"]["goal"]
        old_target = old["goal"] if old else None
        allowed = {i for i,bit in zip(b["legal"],b["mask"]) if bit}
        need(len(b["legal"])==len(b["mask"])==len(d["scores"]), "mask width")
        need((b["legal"],b["mask"])==(d["legal"],d["mask"]), "proposal domain")
        ranked = [(d["keepScore"],old_target)] if can else []
        ranked += [(score,g) for g,score in zip(b["legal"],d["scores"]) if g in allowed]
        need(ranked and max(ranked,key=lambda pair:pair[0])[1]==executed==d["goal"], "actor choice")
        clue = b["signal"] and b["signal"]["goal"]
        need([i for i,x in zip(b["ids"],b["x"]) if x[10]]==([] if clue is None else [clue]), "clue")
        totals["decisions"] += 1
        totals["single" if len(ranked)==1 else "multi"] += 1
        if not old:
            totals["noTask"] += 1
            totals["legalSignal"] += clue in allowed
            totals["selected"] += clue in allowed and executed==clue
            continue
        key = (tag,seat,before["actor"],old["id"],old["seq"])
        need(key[-2:]==(t["priorTask"],t["priorSeq"]), "lease before proposal")
        if not can:
            totals["notKeepable"] += 1
            continue
        alternatives = allowed - {old_target}
        opportunities["keepable"].append((key,executed==old_target))
        if alternatives:
            opportunities["anyRedirect"].append((key,executed in alternatives))
            if clue in alternatives:
                opportunities["differentSignal"].append((key,executed==clue))
    return ids


def seat_check(raw, track, runtime, tag, totals, opportunities, ends, statuses):
    seat = track["seat"]
    ids = votes(raw,track,tag,totals,opportunities)
    lookup = dict(raw)
    tasks = {t["seq"]:t for t in track["tasks"]}
    events = {e["joint"]:e for e in track["events"]}
    adoptions = defaultdict(list)
    for i, r in raw:
        if r["kind"] in ("keep","commit") and "module" not in r:
            adoptions[r["seq"]].append((i,r["data"]["proposal"]))
    need(tasks.keys()==adoptions.keys(), "ticket domain")
    obs = ids["observation"]
    for i,r in raw:
        if r["kind"]!="end" or "module" in r:
            continue
        seq = r["seq"]
        t = tasks[seq]
        j, owner = adoptions[seq][-1]
        pos = bisect_right(obs,i)-1
        current = lookup[ids["proposal"][pos]]["event"]
        e = t["end"]
        need(j<i and (owner,current,i)==(e["ownerProposal"],e["intervalProposal"],e["joint"]), "end ownership")
        need(r["data"]["task"]["binding"]==t["binding"], "closing wrong task")
        if current != owner:
            need(j < obs[pos] < ids["proposal"][pos] < i < ids["return"][pos], "switch order")
            ends.append([tag,seat,seq,i,owner,current])
        totals["tasks"] += 1

    # Search the future, not the previously maintained inbox. The next write to
    # the same field/room competes with the first observation, even in one frame.
    future = {}
    next_obs = None
    deliveries = set()
    for i,r in reversed(raw):
        d = r["data"]
        if r["kind"]=="observation":
            next_obs = i
        if r["kind"]=="feedback" and d["previous"]:
            feedback = d["previous"]
            t = tasks[feedback["seq"]]
            line = t["delivery"]["runtimeBefore"]
            need(runtime[line-1]["data"]["previous"]==feedback, "not delivered on wire")
            need(runtime[t["action"]["runtime"]-1]["data"]==feedback, "not a real closure")
            need(t["action"]["runtime"]<line and next_obs==t["deliveredVisible"]["joint"],"delivery order")
            need(lookup[next_obs]["data"]["delivered"]==feedback["seq"],"not seen")
            need(t["delivery"]["joint"]==i and feedback["seq"] not in deliveries,"duplicate feedback")
            deliveries.add(feedback["seq"])
            totals["delivered"] += 1
        if r["kind"]!="receive":
            continue
        e = events[i]
        totals["receives"] += 1
        if not obs:
            need(e["ownerProposal"] is e["intervalProposal"] is None,"invented recipient decision")
            totals["noDecisionInbox"] += 1
        for name,room,col,scale in (("claim",d["goal"],4,5),("peer",d["room"],2,24)):
            if room is None:
                continue
            other = future.get((name,room))
            future[name,room] = i
            proof = e["visibility"][name]
            if other and (not next_obs or other < next_obs):
                status = "overwritten"
                need(proof["byJoint"]==other, "overwrite order")
            elif not next_obs:
                status = "no_next_observation"
            else:
                status = "observed"
                x = lookup[next_obs]["data"]
                age = x["now"]-d["now"]
                node = x["x"][x["ids"].index(room)]
                need(next_obs==proof["joint"] and node[col+1]==1 and age>=-1e-7 and
                     abs(node[col]-min(1,max(0,age)/scale)) < 2e-6, "receipt visibility")
            need(proof["status"]==status,"receipt category")
            statuses[name][status] += 1


def audit(source, full):
    need(sha256(source.read_bytes()).hexdigest()==SOURCE, "four-game source pin")
    need(sha256(full.read_bytes()).hexdigest()==FULL, "full ledger pin")
    doc = json.loads(full.read_bytes())
    totals, ends, opportunities = Counter(), [], defaultdict(list)
    statuses = defaultdict(Counter)
    head = defaultdict(Counter)
    owners = defaultdict(set)
    by_game = {}
    with zipfile.ZipFile(source) as z:
        for g in doc["games"]:
            tag = g["tag"]
            def stream(key):
                return [json.loads(b) for b in z.read("evidence/run/output/"+tag[0]+"/capture/"+key+".jsonl").splitlines()]
            joint = stream("joint"+tag[1])
            runtime = stream("runtime")
            for s,track in g["seats"].items():
                raw = [(i,r) for i,r in enumerate(joint,1) if r["seat"]==s]
                need(all(r["actor"]==track["actor"] and r["game"]==g["game"] for i,r in raw),"seat")
                seat_check(raw,track,runtime,tag,totals,opportunities,ends,statuses)
            for r in joint:
                if "module" not in r or r["kind"] not in ("point","request","query","ladder","skip"):
                    continue
                m,d = r["module"],r["data"]
                head[m]["raw"] += 1
                if d.get("reason") is None:
                    need(r["proposal"] is not None and r["kind"]!="skip", "unowned head")
                    head[m]["legal"] += 1
                    owners[m].add((tag,r["actor"],r["seat"],r["proposal"]))
            by_game[tag] = dict(decisions=sum(r["kind"]=="observation" for r in joint),
                                callbacks=sum(r["channel"]=="callback" and r["episode"]==g["game"] for r in runtime),
                                inFlightEnds=sum(x[0]==tag for x in ends))
    expected = doc["coverage"]
    for name in ("decisions","single","multi","receives","tasks","delivered"):
        need(totals[name]==expected[name],name)
    need(totals["noDecisionInbox"]==42 and statuses==expected["visibility"], "message accounting")
    need(len(ends)==expected["closedInNewInterval"]==7 and sum(x["callbacks"] for x in by_game.values())==9885,
         "execution boundaries")
    authority = {"noTask":dict(decisions=totals["noTask"],legalSignal=totals["legalSignal"],
                              selected=totals["selected"]), "notKeepable":totals["notKeepable"]}
    for name,rows in opportunities.items():
        authority[name] = dict(decisions=len(rows), tasks=len({k for k,_ in rows}),
                               selected=sum(ok for _,ok in rows),selectedTasks=len({k for k,ok in rows if ok}))
    need(authority==expected["authority"], "decision authority")
    for m,c in head.items():
        c["owners"] = len(owners[m])
        c.setdefault("legal",0)
        need(all(c[k]==expected["heads"][m][k] for k in ("raw","legal","owners")),"head "+m)
    return dict(schema="intent-trajectory-reverse/1",source=SOURCE,full=FULL,totals=totals,byGame=by_game,
                authority=authority,inFlightEnds=ends,heads=head,visibility=statuses)


if __name__=="__main__":
    print(json.dumps(audit(*map(Path,sys.argv[1:])),sort_keys=True,separators=(",",":")))
