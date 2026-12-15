"""Read-only supplement to modules_reader. One fresh invocation per sealed game, no engine imports."""
from bisect import bisect_right
from collections import Counter, defaultdict
import math


HEADER = "schema game seat actor frame ordinal kind taskId seq proposal graphEvent moduleOrdinal seek data"
CHECKS = "no_task live no_continuation native_attempt occupied path ladder spent range status observer".split()
LIVE = {"busy", "no_task", "stale", "inside", "inactive", "unissued"}


def check(ok, why):
    if not ok:
        raise ValueError("authority " + why)


def integer(x):
    return type(x) is int and x > 0


def real(x):
    return type(x) in (int, float) and math.isfinite(x)


def keys(d, names):
    check(type(d) is dict and set(d) == set(names.split()), "fields " + names)


def flags(d, names, optional=False):
    check(all(type(d[k]) is bool or (optional and d[k] is None) for k in names.split()), "boolean")


def ids(d, names):
    check(all(d[k] is None or integer(d[k]) for k in names.split()), "identifier")


def same(a, b, why):
    check(type(a) is type(b) and a == b, why)


def body(b):
    if b is None:
        return
    keys(b, "hull x y climbing primary secondary person canClimb handsDisabled inWater")
    ids(b, "hull primary secondary person")
    flags(b, "climbing canClimb handsDisabled inWater", True)
    check(real(b["x"]) and real(b["y"]), "body position")


def ladder(node):
    return node and node["ladder"]


def path(p):
    if p is None:
        return
    keys(p, "count unreachable finished current next lastHull lastInMap here linked same")
    check(type(p["count"]) is int and p["count"] >= 0, "path count")
    ids(p, "lastHull")
    flags(p, "unreachable finished")
    flags(p, "linked same lastInMap here", True)
    a, b = p["current"], p["next"]
    check((p["linked"] is None) == (not a or not b) and
          (p["here"] is None) == (a is None) and
          (p["lastInMap"] is None) == (p["count"] == 0), "path references")
    for n in (a, b):
        if n is None:
            continue
        keys(n, "id hull x y inMap gap ladder")
        ids(n, "hull")
        flags(n, "inMap gap")
        check(integer(n["id"]) and real(n["x"]) and real(n["y"]), "path node")
        l = ladder(n)
        if l is None:
            continue
        keys(l, "id x y sameSub removed inventory positive")
        flags(l, "sameSub removed inventory")
        flags(l, "positive", True)
        check(integer(l["id"]) and ((l["x"] is l["y"] is l["positive"] is None)
              if l["removed"] else (real(l["x"]) and real(l["y"]) and l["positive"] is not None)),
              "ladder identity")
    x, y = ladder(a), ladder(b)
    check((p["same"] is None) == (not x or not y), "component availability")
    if p["same"]:
        check(x == y, "same component")


def blocked(*bits):
    """Inverted nullable AND. Unknown is not proof of failure."""
    if False in bits:
        return True
    return None if None in bits else False


def geometry(b, a, n, l, result):
    # World coordinates are float32 before subtraction. Preserve native comparisons at the boundary.
    dy = n["y"]-a["y"]
    margin = min(50-abs(b["x"]-l["x"]), abs(dy)-50, 20-abs(a["x"]-n["x"]),
                 100-abs(a["y"]-b["y"]), (n["y"]-b["y"])*(1 if dy > 0 else -1))
    check(type(result) is bool and (abs(margin) <= 0.01 or result == (margin > 0)), "geometry")


def first_block(d, state, cont, last, spent, no_task):
    """Rebuild the original short circuit. Later structural facts are not executed tests."""
    f, u, reason = d["flags"], d["raw"], d["reason"]
    keys(f, " ".join(CHECKS))
    keys(u, "continuation lastInteraction attempted geometry live currentMatch nextMatch interactable canInteract observer")
    flags(f, " ".join(CHECKS), True)
    flags(u, "attempted geometry currentMatch nextMatch interactable canInteract observer", True)
    check(u["live"] is None or u["live"] in LIVE, "live")
    check(u["continuation"] == cont and (cont is None or all(real(x) for x in u["continuation"])), "continuation")
    same(u["lastInteraction"], last, "observer frame")
    b, p = state["body"], state["path"]
    a, n = p and p["current"], p and p["next"]
    both = bool(a and n)
    l = ladder(a) if both else None
    expected = dict(no_task=no_task, live=None if no_task else u["live"] is not None,
                    no_continuation=None if cont is None else cont != [1, 1, 1, 0],
                    native_attempt=last == state["frame"], spent=None if l is None else l["id"] in spent)
    same(u["attempted"], expected["spent"], "attempt history")
    if no_task:
        check(u["live"] is None, "early live")
    if b and all(b[k] is not None for k in ("climbing", "canClimb", "handsDisabled", "inWater")):
        expected["occupied"] = bool(b["climbing"] or not b["canClimb"] or b["handsDisabled"] or
                                    b["primary"] or b["secondary"] or b["person"] or b["inWater"])
    if b or p:
        expected["path"] = (not both or p["unreachable"] or p["finished"] or p["count"] < 2 or
                            p["lastHull"] != d["goal"] or not p["lastInMap"] or not p["here"] or
                            not p["linked"] or any(t["gap"] or not t["inMap"] for t in (a, n)))
    incompatible = not l or not p["same"] or l["removed"] or not l["sameSub"] or l["inventory"] or not l["positive"]
    expected["ladder"] = None if not both else True if incompatible else blocked(u["currentMatch"], u["nextMatch"])
    if l and not l["removed"] and b:
        geometry(b, a, n, l, u["geometry"])
    else:
        check(u["geometry"] is None, "unexpected geometry")
    expected["range"] = blocked(u["geometry"], u["interactable"], u["canInteract"])
    expected["observer"] = None if u["observer"] is None else not u["observer"]
    for k, value in expected.items():
        same(f[k], value, "flag " + k)
    cause = None
    for k in CHECKS:
        if cause is not None:
            if k in ("status", "observer"):
                check(f[k] is None, "late check " + k)
            continue
        if k == "ladder" and not incompatible:
            check(u["currentMatch"] is not None, "missing current getter")
        if k == "range" and u["geometry"] is True:
            check(u["interactable"] is not None, "missing interactable")
        if f[k] is True:
            cause = {"live": u["live"], "status": "missing_status", "observer": "no_observer"}.get(k, k)
        elif f[k] is None:
            raise ValueError("authority unproven first check " + k)
    reached = CHECKS.index(next((k for k in CHECKS if f[k] is True), "observer"))
    check((u["currentMatch"] is not None) == (reached >= 6 and not incompatible) and
          (u["nextMatch"] is not None) == (u["currentMatch"] is True), "ladder getter order")
    check((u["interactable"] is not None) == (reached >= 8 and u["geometry"] is True) and
          (u["canInteract"] is not None) == (u["interactable"] is True), "interaction getter order")
    check(reason == cause and d["eligible"] is (cause is None), "first blocker")
    return cause


def callback_pairs(runtime, game):
    pairs, opened = [], None
    for i,r in enumerate(runtime, 1):
        check(r["episode"] == game, "runtime game")
        k, d = r["channel"], r["data"]
        if k == "callback":
            check(opened is None, "nested callback")
            check(i>1 and runtime[i-2]["channel"]=="seek_enter" and
                  runtime[i-2]["frame"]==r["frame"] and
                  runtime[i-2]["data"]["seat"]==d["seat"] and
                  runtime[i-2]["data"]["active"]==d["seq"] and
                  runtime[i-2]["data"]["goal"]==d["goal"], "seek entry")
            opened = (i,r["frame"],d)
        if k == "callback_return":
            check(opened and opened[1:] == (r["frame"], d), "callback pairing")
            check(i<len(runtime) and runtime[i]["channel"]=="seek_return" and
                  runtime[i]["frame"]==r["frame"] and runtime[i]["data"]==d, "seek return")
            pairs.append((opened[0], i, r["frame"], d))
            opened = None
    check(opened is None, "missing callback return")
    return pairs


def motion_table(events, game):
    result, endings = {}, {}
    for i, row in enumerate(events, 1):
        check(row["game"] == game, "events game")
        if row["kind"] in ("life_end","life_removed"):
            key = row["kind"],row["data"]["key"]["id"]
            check(key not in endings, "duplicate retirement")
            endings[key] = row["tick"]
        if row["kind"] != "life_motion":
            continue
        check(type(row["tick"]) is int and row["tick"]>=0 and row["tick"] not in result, "invalid motion tick")
        pos = row["data"]["positions"]
        check(all(integer(v["id"]) and type(v["hull"]) is int and real(v["x"]) and
                  real(v["y"]) for v in pos), "motion fields")
        result[row["tick"]] = i, {v["id"]:v for v in pos}
        check(len(pos)==len(result[row["tick"]][1]), "duplicate position")
    return result, endings


def interaction(r, stack, step, total):
    d, k = r["data"], r["kind"]
    keys(d, "joint call parent source item type current next body path ran result seen")
    flags(d, "current next ran result seen", True)
    body(d["body"])
    path(d["path"])
    check(integer(d["item"]) and integer(d["call"]) and type(d["type"]) is str and d["type"], "item")
    for node in ("current","next"):
        l = ladder(d["path"] and d["path"][node])
        same(d[node], None if not l else l["id"] == d["item"], "attempt object")
    if k=="attempt":
        check(d["ran"] is d["result"] is d["seen"] is None, "premature response")
        parent = stack[-1]["data"]["call"] if stack else None
        source = ("nested" if parent else "native" if step and r["seat"]==step["seat"] and "post" not in step
                  else "g2" if step and r["seat"]==step["seat"] and step.get("apply") else "outside")
        same(d["parent"], parent, "call parent")
        same(d["source"], source, "call source")
        same(d["call"], total+1, "attempt order")
        same(r["seek"], step["seek"] if source in ("native","g2") else None, "attempt scope")
        stack.append(r)
        return
    check(stack, "return without attempt")
    start = stack.pop()
    for field in ("frame","actor","seat","seek","seq","taskId","proposal"):
        same(start[field], r[field], "return "+field)
    for field in ("call","item","type","source","parent"):
        same(start["data"][field], d[field], "return "+field)
    check(d["seen"] is not None and d["ran"] is not None and (d["result"] is not None) == d["ran"], "return status")
    return start



def timeline(game, mode, people, graph, modules, joint, records):
    """Use the previous joint prefix for each side-channel row. Never join on frame alone."""
    current, ge, cursor = {}, {}, []
    turns, obs, proposals, tasks, gates = defaultdict(list), {}, {}, {}, []
    g = m = 0
    tickets = {(v["ticket"]["seat"], v["ticket"]["seq"]):v for v in records}
    check(len(tickets)==len(records), "duplicate execution")
    for j, r in enumerate(joint, 1):
        s, k, d = r["seat"], r["kind"], r["data"]
        check(people[s]==r["actor"] and game==r["game"], "joint owner")
        cursor.append((dict(current), dict(ge), m or None))
        if r["schema"]=="intent-graph/1":
            check(r==graph[g] and r["mode"]=="active", "graph mirror")
            g += 1
            ge[s] = r["event"]
            if k == "observation":
                obs[s] = j,g,r
            elif k == "proposal":
                oj, line, before = obs.pop(s)
                x = before["data"]
                turns[s].append((oj,line,g,before,r))
                if d["goal"] is not None:
                    proposals[s,r["event"]] = (g, [x["x"][x["ids"].index(d["goal"])][9],
                                                   x["scene"][15],x["scene"][6],x["scene"][7]])
            elif k in ("commit", "keep"):
                task = (s,r["taskId"],r["seq"])
                if k=="commit":
                    check(s not in current and task not in tasks, "duplicate task")
                    ticket = tickets[s, r["seq"]]
                    t = d["task"]
                    check(ticket["ticket"]["binding"]==t["binding"] and ticket["actual"]==t["goal"]
                          and ticket["ticket"]["game"]==game and ticket["source"]=="graph", "ticket")
                    tasks[task] = dict(seat=s, actor=people[s], taskId=task[1], seq=task[2],
                                       goal=t["goal"], commit=g, binding=t["binding"], calls=0, tags=set())
                else:
                    check(current[s][:3]==task, "renewed lease")
                current[s] = task+(d["proposal"],)
            elif k=="end":
                key = current.pop(s)[:3]
                tasks[key].update(end=g, reason=d["reason"], endJoint=j)
        else:
            check(r==modules[m] and r["mode"]==mode and r["ordinal"]==m+1, "module mirror")
            m += 1
            if r["module"]=="interaction" and k in ("skip","ladder"):
                gates.append((j, r, g))
    cursor.append((current, ge, m or None))
    check(not obs and not current and (g,m)==(len(graph),len(modules)), "incomplete timeline")
    return cursor, proposals, tasks, gates, turns


def validate_prefix(authority, joint, game, people, cursor):
    frame = prefix = 0
    for i,r in enumerate(authority,1):
        keys(r, HEADER)
        s, d = r["seat"], r["data"]
        check(r["schema"]=="intent-authority/1" and r["game"]==game and s in people, "identity")
        same(people[s], r["actor"], "actor")
        same(i,r["ordinal"],"ordinal")
        j = d["joint"]
        check(type(j) is int and prefix<=j<=len(joint) and type(r["frame"]) is int and
              r["frame"]>=frame, "chronology")
        frame, prefix = r["frame"],j
        check((not j or joint[j-1]["frame"]<=frame) and
              (j==len(joint) or joint[j]["frame"]>=frame), "joint clock")
        current, ge, m = cursor[j]
        _, t, n, p = current.get(s,(s,None,None,None))
        for k,v in zip(("graphEvent","moduleOrdinal","taskId","seq","proposal"),(ge.get(s),m,t,n,p)):
            same(r[k],v,"prefix "+k)
        ids(r, "seek")


def check_next(step, r, motion, endings, task):
    d, f, a = r["data"], r["frame"], r["actor"]
    keys(d, "joint from reason body")
    body(d["body"])
    same(d["from"], step["frame"], "from")
    reason, b = d["reason"], d["body"]
    if task is not None:
        check((r["taskId"],r["seq"])==(task["taskId"],task["seq"]) and
              d["joint"] < task["endJoint"], "suffix after termination")
    if reason is not None:
        check(b is None and reason in ("dead","removed","task_end","round_end","lost","gap","unavailable"),
              "truncation")
        if reason in ("dead","removed"):
            k = "life_end" if reason=="dead" else "life_removed"
            check(endings.get((k,a), f+1) <= f, "unwitnessed retirement")
        if reason=="round_end":
            check(motion and f==max(motion) and (not task or task["reason"]=="episode_end"),
                  "unwitnessed round end")
        if reason=="lost":
            raise ValueError("authority recording lost")
        if reason == "gap":
            check(f > step["frame"]+1 and step["frame"]+1 not in motion, "clock gap")
        if reason == "unavailable":
            check(f == step["frame"]+1 and f in motion, "unavailable tick")
        if reason == "task_end" and task is not None:
            check(d["joint"]+1==task["endJoint"], "premature task end")
        return None
    check(b and f==step["frame"]+1 and f in motion, "next tick")
    index, by_id = motion[f]
    v = by_id.get(a)
    check(v and v["hull"]==(b["hull"] or 0) and v["x"]==b["x"] and v["y"]==b["y"], "independent motion")
    return index


def link_gate(step, r, entry, graph, proposals, last, spent):
    j, record, line = entry
    d, s, f = r["data"], r["seat"], r["frame"]
    keys(d,"joint goal module reason eligible flags raw")
    check(d["joint"]==j and d["module"]==record["ordinal"] and d["goal"]==step["goal"] and
          step["post"]["data"]["joint"] < j, "gate cursor")
    for k in ("frame","seat","actor","taskId","seq","proposal","graphEvent","moduleOrdinal"):
        same(r[k],record["ordinal" if k=="moduleOrdinal" else k],"gate "+k)
    check(record["data"].get("reason")==d["reason"] and record["data"]["goal"]==d["goal"] and
          d["eligible"] is (record["kind"]=="ladder"), "gate original")
    seek = graph[line-1]
    check(seek["kind"] in ("seek","unbound_seek") and seek["frame"]==f and seek["seat"]==s and
          seek["data"]["sent"] and not seek["data"]["final"] and seek["data"]["goal"]==step["goal"] and
          seek["data"].get("seq", seek["seq"])==step["seq"], "G1 seek")
    stamp = proposals.get((s,r["proposal"]))
    check(stamp is not None or r["proposal"] is None, "unbound proposal")
    why = first_block(d, dict(step["post"]["data"],frame=f), stamp[1] if stamp else None,
                      last.get(s), spent, r["taskId"] is None or r["seq"]!=step["seq"])
    step.update(gate=r, seekLine=line, proposalLine=stamp[0] if stamp else None,
                first=why or "eligible", apply=record["data"].get("apply",False))
    if why is None:
        item = ladder(step["post"]["data"]["path"]["current"])
        check(item and item["id"]==record["data"]["ladder"],"eligible object")
        step["item"] = item["id"]
        check(step["apply"] is (record["mode"]=="active" and record["data"]["requested"]), "apply")


def row_key(r):
    return r["seat"],r["taskId"],r["seq"]


def review_authority(*, game, mode, actors, graph, modules, joint, runtime, events, records, authority):
    """Supplementary checks only. Call after the signed G1, G2, motion and runtime reviews."""
    check(mode in ("active","shadow") and len(actors)==len(set(actors))==2 and
          all(integer(x) for x in actors), "roster")
    people = dict(zip(("h0","h1"), actors))
    cursor, props, tasks, gates, turns = timeline(game,mode,people,graph,modules,joint,records)
    validate_prefix(authority,joint,game,people,cursor)
    callbacks = callback_pairs(runtime,game)
    motion, endings = motion_table(events,game)
    check(len(callbacks)==len(gates)==sum(r["kind"] in ("seek","unbound_seek") and
          not r["data"]["final"] and r["data"]["sent"] for r in graph), "callback coverage")
    active = None
    pending, steps, stack, calls = {}, [], [], []
    last, seen, serial = {}, defaultdict(set), Counter()
    by_frame = defaultdict(list)
    for r in authority:
        k, s, f, n, d = r["kind"], r["seat"], r["frame"], r["seek"], r["data"]
        if k in ("attempt","return"):
            start = interaction(r,stack,active,len(calls)+len(stack))
            if start is None:
                continue
            pair = (start,r)
            calls.append(pair)
            # Even an invocation that bypassed the observer is evidence of a call.
            # Only confirmed writes enter LastInteraction and the consumed-item set.
            by_frame[s,f].append(pair)
            if d["seen"]:
                last[s] = f
                if r["taskId"] is not None:
                    seen[row_key(r)].add(d["item"])
            if d["source"] in ("native","g2"):
                check(start["frame"]==active["frame"] and row_key(start)==active["task"] and
                      start["proposal"]==active["pre"]["proposal"], "attempt lease")
            if d["source"]=="g2":
                check(active["item"]==d["item"] and d["seen"], "G2 attempt")
                q = active["gate"]["data"]["module"]
                result = modules[q]
                check(result["kind"]=="result" and result["module"]=="interaction" and
                      result["seat"]==s and result["frame"]==f and result["data"]["ladder"]==d["item"] and
                      (not d["ran"] or result["data"]["accepted"] is d["result"]) and
                      result["data"]["request"]==modules[q-1]["event"], "G2 result")
                active["applied"] = pair
                active = None
            elif d["source"]=="native":
                active["native"].append(pair)
            continue
        check(not stack, "open interaction")
        if k=="next":
            check((s,n) in pending, "missing or repeated next")
            step = pending.pop((s,n))
            check("gate" in step and step.get("apply")==("applied" in step), "premature next")
            step["motion"] = check_next(step,r,motion,endings,tasks.get(step["task"]))
            step["next"] = r
            continue
        if k=="pre":
            check(active is None and len(steps)<len(callbacks), "unpaired pre")
            serial[s] += 1
            same(n, serial[s], "seek number")
            i,j,t,c = callbacks[len(steps)]
            check(t==f and c["seat"]==s and d["goal"]==c["goal"] and
                  (r["seq"] is None or r["seq"]==c["seq"]), "runtime pre")
            active = dict(seat=s, frame=f, seek=n, seq=c["seq"], goal=c["goal"], callback=[i,j],
                          task=row_key(r), pre=r, native=[])
            steps.append(active)
            pending[s,n] = active
        elif k in ("post","gate"):
            check(active and (s,f,n,row_key(r))==(active["seat"],active["frame"],active["seek"],active["task"])
                  and active["goal"]==d["goal"], "seek binding")
            if k=="post":
                check("post" not in active, "duplicate return")
                active["post"] = r
            else:
                check("post" in active and "gate" not in active, "missing post")
                link_gate(active,r,gates[len(steps)-1],graph,props,last,seen[active["task"]])
                active["earlier"] = list(by_frame[s,f])
                if not active["apply"]:
                    active = None
        else:
            raise ValueError("authority unknown kind")
        if k in ("pre","post"):
            keys(d,"joint goal body path")
            body(d["body"])
            path(d["path"])
    check(not stack and not pending and not active and len(steps)==len(callbacks), "incomplete capture")
    return summarize(game,mode,steps,tasks,turns,calls,len(authority))


def outcome(end):
    return "not_run" if not end["ran"] else "true" if end["result"] else "false"


def section(p):
    return tuple((n and n["id"], (ladder(n) or {}).get("id")) for n in
                 (p["current"], p["next"])) if p else None


def summarize(game, mode, steps, tasks, turns, calls, length):
    counts, causes, missing, examples = Counter(), Counter(), Counter(), {}
    starts = {s:[t[0] for t in ts] for s, ts in turns.items()}
    for a, b in calls:
        d, u = a["data"], b["data"]
        counts["attempt."+d["source"]+"."+outcome(u)] += 1
        if not u["seen"]:
            counts["attempt.unseen"] += 1
        if d["source"] == "native":
            relation = "same" if d["current"] else "different" if d["current"] is False else "unknown"
            counts["native."+relation] += 1
    for step in steps:
        t = tasks.get(step["task"])
        s, f = step["seat"], step["frame"]
        gate, end = step["gate"], step["next"]
        why, d = step["first"], gate["data"]
        causes[why] += 1
        details = dict(seat=s,frame=f,actor=gate["actor"],seq=step["seq"],task=gate["taskId"],
                       goal=step["goal"],proposal=step["proposalLine"],callback=step["callback"],
                       pre=step["pre"]["ordinal"],post=step["post"]["ordinal"],
                       graphSeek=step["seekLine"],module=d["module"],gate=gate["ordinal"],
                       first=why,next=end["ordinal"],motion=step["motion"],cut=end["data"]["reason"])
        tags = {"sent","first."+why}
        if d["flags"]["no_continuation"]:
            tags.add("no_continuation")
        if section(step["pre"]["data"]["path"]) != section(step["post"]["data"]["path"]):
            tags.add("path_transition")
        if d["flags"]["occupied"]:
            tags.add("occupied")
        if any(bit is None for bit in d["flags"].values()):
            tags.add("partial_flags")
        if step.get("applied"):
            a, b = step["applied"]
            tags.add("g2_return."+outcome(b["data"]))
            details.update(g2Attempt=a["ordinal"],g2Return=b["ordinal"],item=step["item"])
            nxt = end["data"]["body"]
            if nxt and step["item"] in (nxt["primary"],nxt["secondary"]):
                tags.add("g2_selected")
                if nxt["climbing"]:
                    tags.add("g2_climbing")
        for name, bit in d["flags"].items():
            if bit is None:
                missing[name] += 1
        if d["flags"]["native_attempt"]:
            tags.add("observer_this_frame")
        if any(a["data"]["source"]=="outside" for a,b in step["earlier"]):
            tags.add("earlier_outside")
        for a,b in step["earlier"]:
            source = a["data"]["source"]
            if source in ("nested","outside"):
                tags.add("before_gate."+source)
            post = step["post"]["data"]["path"]
            current = ladder(post and post["current"])
            if current:
                tags.add("attempt_matches_post" if current["id"]==a["data"]["item"] else "attempt_other_post")
        if d["eligible"]:
            tags.add("eligible")
            if not step["earlier"] and not step["native"]:
                tags.add("eligible_without_observed_attempt")
            tags.add("applied" if step["apply"] else "not_applied")
        if step["native"]:
            tags.add("native")
            if any(pair[1]["data"]["ran"] for pair in step["native"]):
                tags.add("native_ran")
            else:
                tags.add("native_not_run")
        body_after = end["data"]["body"]
        if body_after is not None:
            tags.add("physical_next")
            details["position"] = [body_after[k] for k in ("x","y","hull")]
            details["selected"] = [body_after[k] for k in ("primary","secondary")]
            details["climbing"] = body_after["climbing"]
        else:
            tags.add("cut."+details["cut"])
        # Mark an earlier decision explicitly. A later decision must not stand in for the first.
        first = bisect_right(starts.get(s, []), d["joint"])
        j = bisect_right(starts.get(s, []), end["data"]["joint"])
        ts = turns.get(s, [])
        if first < j:
            tags.add("decision_before_motion")
            details["priorDecision"] = ts[first][2]
        elif j < len(ts):
            _, ol, pl, ob, p = ts[j]
            same_task = t is not None and row_key(ob)==step["task"]
            x = ob["data"]
            details.update(observation=ol, decision=pl, observedAt=ob["frame"],
                           sameTask=same_task, choice=p["data"]["choice"], newGoal=p["data"]["goal"],
                           path=x["path"], progress=x["scene"][5] if x["scene"][4] else None)
            if same_task and body_after and ob["frame"]>=end["frame"]:
                tags.add("continued_decision")
                if x["path"] is not None or x["scene"][4]:
                    tags.add("decision_with_feedback")
            elif not same_task:
                tags.add("changed_task")
        else:
            tags.add("no_later_observation")
        for a,b in step["native"]:
            before, reply = a["data"], b["data"]
            item = before["item"]
            relation = "same" if before["current"] else "different" if before["current"] is False else "unknown"
            tags.add("native."+relation)
            result = outcome(reply)
            tags.add("native_return."+result)
            case = dict(details, attempt=a["ordinal"],returned=b["ordinal"],item=item,
                        result=result,relation=relation,seen=reply["seen"])
            examples.setdefault("native_"+relation, case)
            if relation != "same":
                continue
            if result=="false" and not step["apply"]:
                tags.add("failed_no_module_retry")
                examples.setdefault("failed_no_module_retry",case)
            if body_after and item in (body_after["primary"],body_after["secondary"]):
                tags.add("same_selected")
                if body_after["climbing"]:
                    tags.add("same_climbing")
                    if before["body"] and before["body"]["climbing"] is False:
                        tags.add("began_climbing")
                    if result=="true" and "decision_with_feedback" in tags:
                        tags.add("positive_chain")
                        examples.setdefault("positive_chain",case)
        if "native" in tags and not step["apply"] and any(
                a["data"]["current"] and b["data"]["ran"] for a,b in step["native"]):
            tags.add("same_native_ran_without_module_retry")
        if "occupied" in tags and not step["apply"]:
            examples.setdefault("occupied", details)
        if t:
            check(step["goal"]==t["goal"], "goal changed in task")
            t["calls"] += 1
            t["tags"].update(tags)
        else:
            counts["unbound"] += 1
        for label in ("eligible", "eligible_without_observed_attempt", "applied",
                      "decision_with_feedback", "no_continuation", "earlier_outside"):
            if label in tags:
                examples.setdefault(label, details)
        for tag in sorted(tags):
            counts["seek."+tag] += 1
    unique = Counter()
    for t in tasks.values():
        if not t["calls"]:
            t["tags"].add("no_callback")
        t["tags"] = sorted(t["tags"])
        unique.update(t["tags"])
    return dict(schema="intent-authority-review/1", game=game, mode=mode, rows=length,
                tasks=len(tasks), callbacks=len(steps), attempts=len(calls), counts=dict(counts),
                first=dict(causes), unknownFlags=dict(missing), byTask=dict(unique),
                leases=list(tasks.values()), examples=examples)
