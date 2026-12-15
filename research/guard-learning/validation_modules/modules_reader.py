"""Offline and sealed-host reader. No game code, producer model functions, or optimizer."""
from collections import Counter, deque
import math

from math_reader import FEATURES, CHILD, PARENT, pinned, weights, proposal, score, context, binary_features
from reference import require, same, match, strict, model, forward, fraction, finite
from stream import follow, index_runtime

G1, G2 = "intent-graph/1", "intent-modules/1"
NAMES = list(FEATURES)


def eq(a, b, why):
    require(same(a, b), why)


def fields(obj, why, **kw):
    eq({k: obj[k] for k in kw}, kw, why)


def local_points(d, goal):
    """Index the directed graph from its nearest origin point. Collapse coincident locations."""
    nodes = {a["id"]: a for a in d["graph"]}
    require(len(nodes) == len(d["graph"]) and list(nodes) == sorted(nodes), "waypoints")
    x, y, w, h = (d[k] for k in ("ax", "ay", "width", "height"))
    require(w > 0 and h > 0, "geometry")
    roots = [((n["x"]-x)**2+(n["y"]-y)**2, k) for k,n in nodes.items() if n["hull"] == d["origin"]]
    levels = {min(roots)[1]: 0} if roots else {}
    queue = deque(levels)
    while queue:
        k = queue.popleft()
        for dest in nodes[k]["links"]:
            if dest not in levels:
                levels[dest] = levels[k]+1
                queue.append(dest)
    locations = {}
    for k,n in nodes.items():
        if n["hull"] == goal and k in levels and n["links"] and not n["transit"]:
            u, v = n["x"], n["y"]
            if abs(u)*2 <= w and abs(v)*2 <= h:
                locations.setdefault((u,v), k)
    ids = [locations[p] for p in sorted(locations)]
    eq([d["ids"], d["overflow"]], [ids, len(ids)>64], "point domain")
    rows = []
    for k in ids if len(ids)<=64 else []:
        n = nodes[k]
        u, v = n["x"]*2/w, n["y"]*2/h
        rows.append([u,v,abs(u),abs(v),min(1.,math.hypot(n["x"]-x,n["y"]-y)/1500),
                     min(1.,len(n["links"])/4),min(1.,levels[k]/24),1-max(abs(u),abs(v))])
    return ids, rows


def tickets(game, graph, runtime, events, records):
    """No second selector. Bind the graph action to the actual wire, host and executor."""
    bindings = [r for r in graph if r["kind"]=="rank_bind"]
    wire = [(i,r["data"]) for i,r in enumerate(runtime,1) if r["channel"]=="route_inputs"]
    labels = [(i,r) for i,r in enumerate(events,1) if r["kind"] in ("proposal","choice")]
    require(len(bindings)==len(wire)==len(labels)//2 and len(labels)%2==0, "ticket count")
    if records is not None:
        require(len(records)==len(bindings), "host ranks")
    for i,(r,(line,x)) in enumerate(zip(bindings,wire)):
        d = r["data"]
        ticket = dict(game=game,seat=r["seat"],frame=r["frame"],seq=d["rankSeq"],
                      call=d["rankCall"],binding=d["binding"])
        eq(x["binding"],d["binding"],"wire order")
        (p,a),(q,b) = labels[2*i:2*i+2]
        eq([a["kind"],b["kind"]],["proposal","choice"],"host response")
        fields(a["data"],"parent consumption",ticket=ticket,source="graph",sample=None)
        fields(b["data"],"response",ticket=ticket,source="graph",index=d["index"],target=d["target"],n=i+1)
        if records is not None:
            fields(records[i],"journal",ticket=ticket,counter=None,sample=None,source="graph",input=line,
                   proposal=p,choice=q,actual=d["target"],legal=d["legal"])


class Reader:
    def __init__(self, game, actors, modes, brain, heads, point):
        self.game, self.actors, self.modes = game, actors, modes
        self.brain, self.heads = brain, heads
        self.c, self.errors = Counter(), [0.]
        self.gnum, self.enum, self.expected = Counter(), Counter(), deque()
        self.last, self.mind, self.ranks, self.chosen = {}, {}, {}, {}
        self.task, self.pending, self.attempts, self.results = {}, {}, set(), {}
        self.msg, self.num, self.inbox = None, 0, {}
        self.points, self.locations, self.sent = {}, {}, set()
        self.references = []
        self.point_ends = []
        self.closed_points = []
        for r in point:
            s, n = r["seat"], r["seq"]
            fields(r,"point identity",game=game,actor=actors[s])
            if r["kind"] in ("choice","fallback"):
                require((s,n) not in self.points,"duplicate point")
                self.points[s,n] = r
            else:
                require((s,n) in self.points, "point lease")
                self.locations.setdefault((s,n), []).append(r)

    def check_graph(self,r):
        s, k, d, f = (r[key] for key in ("seat","kind","data","frame"))
        self.gnum[s] += 1
        if k=="observation":
            self.last[s] = dict(d, goal=d["dest"] if d["canKeep"] else None)
            for (seat,field,room),(t,ordinal) in list(self.inbox.items()):
                if seat != s:
                    continue
                age = d["now"]-t
                require(age >= -1e-7,"future message")
                value = d[field][d["ids"].index(room)]
                match(value,max(0.,age),"received "+field,2e-6)
                self.c["observed."+field] += 1
                if len(self.references)<8:
                    self.references.append([ordinal,s,r["event"],field,room])
                del self.inbox[seat,field,room]
        elif k=="proposal":
            ob = self.last[s]
            result = forward(self.brain,ob,ob["before"])
            self.mind[s,r["event"]] = (ob,result)
        elif k=="rank_bind" and d["target"]:
            key = s,d["rankSeq"]
            require(key not in self.ranks, "duplicate bind")
            self.ranks[key] = r
        elif k in ("commit","keep","end"):
            t = d["task"]
            if k=="commit":
                key = s,t["seq"]
                rank = self.ranks[key]["data"]
                eq(rank["proposal"],d["proposal"],"commit reference")
                if "space" in self.modes:
                    eq(self.chosen.pop(key),t["point"],"committed location")
                else:
                    x = self.points[key]["data"]
                    eq(x["selected"] or x["original"],t["point"],"old location")
                for item in self.locations.get(key,[]):
                    eq([item["goal"],item["data"]["id"]],[t["goal"],t["point"]],"actual point")
                    self.c["lease."+item["kind"]] += 1
            if k!="end":
                self.task[s] = (t,d["proposal"])
            for h in self.modes:
                self.expected.append((s,h,k,d,f))
            if k=="end" and not self.modes:
                self.task.pop(s)
        elif k=="seek" and d["sent"]:
            self.sent.add((s,r["seq"]))
        elif k=="point_end" and "space" in self.modes:
            self.point_ends.append((s,r["seq"],d["id"],d["reason"]))

    def spatial(self,r,d,active):
        s,n = r["seat"],d["rankSeq"]
        key = s,n
        rank = self.ranks[key]
        b = rank["data"]
        fields(r,"prepare before commit",proposal=b["proposal"],taskId=None,seq=None,frame=rank["frame"])
        require(key not in self.chosen,"point twice")
        ob,result = self.mind[s,b["proposal"]]
        goal = b["target"]
        original = ob["defaults"][ob["ids"].index(goal)]
        fields(d,"point binding",goal=goal,binding=b["binding"],original=original)
        old = self.points.get(key)
        require(old is not None,"missing point")
        if old["kind"]=="fallback":
            require(d["reason"] in ("unavailable","position"),"invalid fallback")
            fields(old["data"],"fallback evidence",binding=b["binding"],why=d["reason"])
            ids,rows,legacy = [],[],-1
        else:
            fields(old,"old ticket",frame=r["frame"],goal=goal)
            v = old["data"]
            fields(v,"old point",origin=b["origin"],binding=b["binding"],original=original)
            ids,rows = local_points(v,goal)
            legacy = ids.index(v["selected"]) if v["selected"] is not None else -1
            why = "overflow" if len(ids)>64 else "single" if len(ids)==1 else "empty" if not ids else None
            require(d["reason"] in ("busy",why),"point eligibility")
        fields(d,"domain",overflow=len(ids)>64,ids=ids,legacy=legacy)
        match(d["rows"],rows,"spatial features")
        values = self.compute("space",ob,result,rows) if d["reason"] is None else []
        self.errors.append(match(d["scores"],values,"space score"))
        chosen = proposal("space",values)
        applied = active and chosen is not None
        index = chosen if applied else legacy
        final = ids[index] if index>=0 else original
        fields(d,"point control",choice=chosen,index=index,applied=applied,point=final)
        if old["kind"]=="choice":
            eq(v["applied"],legacy>=0 and legacy==index,"legacy point used")
        self.chosen[key] = final
        self.c["space.applied"] += applied
        self.c["space.changed"] += index!=legacy

    def compute(self,head,ob,result,rows):
        fusion,g,_ = context(ob,result)
        self.c["reads."+head] += 1
        self.c["scalars."+head] += len(rows)
        return [score(self.heads[head],fusion,g,row) for row in rows]

    def decision(self,r,d,task,prop):
        s,h = r["seat"],r["module"]
        if d.get("reason") is not None:
            require(d["local"] is None and d["score"] is None, "score without opportunity")
            self.c[h+".unavailable."+d["reason"]] += 1
            return None
        require(task and d["goal"]==task["goal"],"no scoring task")
        ob,res = self.mind[s,prop]
        _,_,node = context(ob,res)
        if h=="cooperation":
            a = binary_features(h,ob,res)
        else:
            require((s,r["seq"]) in self.sent,"unissued decision")
            v,m,o = d["status"]
            require(finite(v) and finite(m) and m>0 and finite(o),"missing health")
            a = fraction(v,m)+fraction(o,100)
            if h=="state":
                a += [node[13],node[6],ob["scene"][7],ob["scene"][13]]
            else:
                dx,dy = abs(d["actorX"]-d["itemX"]), d["toY"]-d["fromY"]
                match([d["dx"],d["dy"]],[dx,dy],"segment")
                require(dx<=50 and abs(dy)>=50 and d["from"]!=d["to"],"ladder domain")
                require(node[9]==1 and ob["scene"][15]==1 and ob["scene"][6:8]==[1,0],"no continuation")
                a += [min(1.,dx/200),min(1.,abs(dy)/400),int(dy>0),ob["scene"][5] if ob["scene"][4] else 0.]
        match(d["local"],a,"local "+h)
        value, = self.compute(h,ob,res,[a])
        self.errors.append(match(d["score"],value,"score "+h))
        yes = proposal(h,value)
        self.c[h+".positive"] += yes
        return yes

    def module(self,r,i):
        s,h,k,d,f = (r[x] for x in ("seat","module","kind","data","frame"))
        self.enum[s] += 1
        require(h in self.modes and set(r)==set(
            "schema game seat actor frame event ordinal graphEvent module mode kind taskId seq proposal data".split()),
            "module fields")
        fields(r,"order and owner",schema=G2,game=self.game,actor=self.actors[s],ordinal=i,
               event=self.enum[s],graphEvent=self.gnum[s] or None,mode=self.modes[h])
        active = r["mode"]=="active"
        self.c[h+"."+k] += 1
        if k=="point" and h=="space":
            self.spatial(r,d,active)
            return
        t,p = self.task.get(s,(None,None))
        fields(r,"task and proposal",taskId=t and t["id"],seq=t and t["seq"],proposal=p)
        key = s,h
        if k in ("commit","keep","end"):
            require(self.expected, "no transition")
            seat,head,kind,x,at = self.expected.popleft()
            eq([seat,head,kind,at],[s,h,k,f],"transition")
            if k=="end":
                old = self.pending.pop(key,None)
                eq(d,dict(reason=x["reason"],unobserved=old and old[0]),"end pending")
                if not self.expected:
                    del self.task[s]
            else:
                eq(d,{k:t[k] for k in ("goal","point","binding","deadline")},"lease renewal")
        elif k=="point_end" and h=="space":
            fields(d,"end point",goal=t["goal"],point=t["point"])
            self.closed_points.append((s,t["seq"],t["point"],d["reason"]))
        elif h=="cooperation":
            if k=="request":
                require(self.msg is None,"overlapping messages")
                self.num += 1
                include = self.decision(r,d,t,p)
                fields(d,"broadcast",message=self.num,include=include,
                       outgoing=None if active and include is False else d["goal"])
                self.msg = r,set()
                self.c["cooperation.reserved"] += d["outgoing"] is not None
            else:
                require(self.msg is not None, "unknown message")
                start,receivers = self.msg
                x = start["data"]
                fields(d,"message",message=self.num,room=x["room"],now=x["now"])
                require(start["frame"]==f,"async message")
                if k=="receive":
                    require(s not in receivers and s!=start["seat"],"self or duplicate receive")
                    fields(d,"receipt identity",sender=start["seat"],senderTask=start["taskId"],
                           senderProposal=start["proposal"])
                    require(d["goal"] is None or d["goal"]==x["outgoing"],"unrequested claim")
                    receivers.add(s)
                    for field,room in (("peer",d["room"]),("claim",d["goal"])):
                        if room is not None:
                            self.inbox[s,field,room]=(d["now"],i)
                else:
                    require(k=="sent" and s==start["seat"] and d["goal"]==x["outgoing"] and
                            type(d["accepted"]) is int and d["accepted"]>=len(receivers),"broadcast completion")
                    self.c["cooperation.accepted"] += d["accepted"]
                    self.msg = None
        elif h=="state" and k=="query":
            yes = bool(self.decision(r,d,t,p))
            require(type(d["legacy"]) is bool, "legacy")
            added = active and yes and not d["legacy"]
            fields(d,"gait",requested=yes,added=added,returned=added or d["legacy"])
            self.c["state.added"] += added
            if d["reason"] is None:
                self.pending.setdefault(key,(r["event"],p,f,None))
        elif h=="interaction" and k=="skip":
            require(d["reason"],"no skip reason")
            self.c["skip."+d["reason"]] += 1
        elif h=="interaction" and k=="ladder":
            yes = self.decision(r,d,t,p)
            fields(d,"interaction",requested=yes,apply=yes and active)
            if yes and active:
                ident = s,r["taskId"],d["ladder"]
                require(key not in self.pending and ident not in self.attempts and s not in self.results,"duplicate interaction")
                self.attempts.add(ident)
                self.results[s]=(r["event"],d["ladder"],f)
        elif h=="interaction" and k=="result":
            eq([d["request"],d["ladder"],f],list(self.results.pop(s)),"interaction request")
            require(type(d["accepted"]) is bool,"result")
            self.c["interaction.accepted"] += d["accepted"]
            self.pending[key]=(r["event"],p,f,d["ladder"])
        elif k=="successor" and h in ("state","interaction"):
            trigger,previous,at,ladder = self.pending.pop(key)
            require(f>at and all(finite(d[a]) for a in ("x","y","x0","y0")),"successor")
            fields(d,"result anchor",trigger=trigger,sourceProposal=previous,at=at,ladder=ladder)
            self.c[h+".moved"] += (d["x0"],d["y0"])!=(d["x"],d["y"])
            if ladder is not None:
                self.c["interaction.climbed"] += d["climbing"] and d["selected"]==ladder
            else:
                fields(d,"status successor",climbing=None,selected=None)
        else:
            raise ValueError("unknown module event")

    def run(self,graph,modules,joint):
        a=b=0
        for row in joint:
            kind = row["kind"]
            if self.expected:
                require(row["schema"]==G2 and kind==self.expected[0][2],"missing lifecycle")
            if self.msg is not None:
                require(kind in ("receive","sent"),"message order")
            if row["schema"]==G1:
                eq(row,graph[a],"G1 mirror")
                a += 1
                self.check_graph(row)
            else:
                eq(row,modules[b],"G2 mirror")
                b += 1
                self.module(row,b)
        require(len(graph)==a and len(modules)==b and not self.msg and not self.expected
                and not self.task and not self.chosen and not self.results and not self.pending,
                "unclosed evidence")
        if "space" in self.modes:
            require(set(self.ranks)==set(self.points) and self.c["space.point"]==len(self.ranks),"point coverage")
            require(self.point_ends==self.closed_points,"point termination")
        return dict(heads=dict(self.c),maxG2=max(self.errors),messageTransitions=self.references)


def audit(*,game,mode,actors,graph,modules,joint,intent,point,runtime,events,records,g1,g2):
    brain = model(g1,PARENT)
    heads = weights(strict(pinned(g2,CHILD)))
    require(len(actors)==len(set(actors))==2 and all(type(a) is int and a>0 for a in actors),"actors")
    people = dict(zip(("h0","h1"),actors))
    active = {name:mode for name in NAMES} if mode in ("shadow","active") else {
        name:"active" for name in NAMES if name==mode}
    calls,seen = index_runtime(runtime,game,people)
    require(len(intent)==len(calls) and len({(r["seat"],r["call"]) for r in intent})==len(intent),"intent count")
    for r in intent:
        c = calls[r["seat"],r["call"]]
        fields(r,"intent",game=game,actor=people[r["seat"]],frame=c["frame"],mode="resume",
               ranked="wire" in c)
    counter = Counter()
    worst = max(follow(brain,game,s,actor,"active",[r for r in graph if r["seat"]==s],
                       calls,seen,counter) for s,actor in people.items())
    require(sum(counter.get(k,0) for k in set(r["kind"] for r in graph))==len(graph),"unknown seat")
    tickets(game,graph,runtime,events,records)
    reader = Reader(game,people,active,brain,heads,point)
    answer = reader.run(graph,modules,joint)
    return dict(answer,game=game,mode=mode,graph=dict(counter),maxG1=worst)


def review_game(*,game,mode,actors,graph,modules,joint,intent,point,runtime,events,records,g1,g2):
    require(mode in ("shadow","active") and type(records) is list, "native interface")
    return audit(game=game,mode=mode,actors=actors,graph=graph,modules=modules,joint=joint,
                 intent=intent,point=point,runtime=runtime,events=events,records=records,g1=g1,g2=g2)
