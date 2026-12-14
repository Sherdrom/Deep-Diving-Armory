"""118-V independent ledger, adapted from 114-V/check and 115-V/validate.
Static reader only. Parameterized for the externally pinned live ninth step.
No imports from an execution record, grant assignment, trainer or engine.
"""
from pathlib import PurePosixPath
from decimal import Decimal as D, localcontext
import hashlib
import io
import json
import math
from pathlib import Path
import re
import zipfile

BASE = Path.home() / "Library/Application Support/Deep-Diving-Armory/ResearchArchives"
POLICY = BASE / "policy110-20261214-8FdRtjJx.zip"
ZIP110 = "0db9e89df6bbcd409c725f043dbf2bb243964b6686278937e2584d7c5e7c7996"
P8 = "845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6"
S8 = "46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9"
RULE = "n8-single-life/1"
COLS = "own_age24 received_age24 reservation_age5 inverse_hops neighbor_age24 degree5".split()
SEATS = ("h0", "h1")

START = 204
MODEL = "3b626f7894531c7d4d31b93c3c377ff345af57bbda36d4ca95b6623d03bc4d8e"
STATE = "5dba222310088ce86ce2d8a0d840c9e650e07599bfa2b2d6fb86803d0d4d9749"
SIDE = "starts closure senses positions ranks route_inputs actions switches".split()
ORDER = "boot binding content ready load loaded stage life_start life_endpoint clear done".split()
GAME = "75b302925372d358d38a4a52ef24df9058bbcf590e54138a8d078ff3789c3a62"
REFERENCE = "631c93ce9f3c64d4be3df7d50c6542009c7c5b7bde6128a1a2cd7821afd2dbec"


class Reject(ValueError):
    def __init__(self, where, reason):
        self.where, self.reason = where, reason
        super().__init__(where + " / " + reason)


def test(ok, path, reason):
    if not ok:
        raise Reject(path, reason)


def enc(x):
    return (json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(x):
    return sha(enc(x))


def decode(b, path):
    def strict(pairs):
        d = {}
        for k, v in pairs:
            test(k not in d, path + "." + k, "duplicate-key")
            d[k] = v
        return d

    def invalid(_):
        raise Reject(path, "nonfinite")
    try:
        return json.loads(b, object_pairs_hook=strict, parse_constant=invalid)
    except (UnicodeError, json.JSONDecodeError):
        raise Reject(path, "json") from None


def equal(a, b, path, err):
    if enc(a) == enc(b):
        return
    if type(a) is type(b) is dict:
        for key in sorted(a.keys() | b.keys()):
            test(key in a and key in b, path + "." + key, err)
            equal(a[key], b[key], path + "." + key, err)
    if type(a) is type(b) is list and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            equal(x, y, path + "[%d]" % i, err)
    raise Reject(path, err)


def fields(obj, expected, path, err):
    test(type(obj) is dict, path, err)
    for key, val in expected.items():
        test(key in obj, path + "." + key, err)
        equal(obj[key], val, path + "." + key, err)


def pinned(path, pin):
    test(path.is_file() and not path.is_symlink(), str(path), "not-regular")
    b = path.read_bytes()
    test(sha(b) == pin, path.name, "external-digest")
    return b


def snapshot(path=POLICY):
    with zipfile.ZipFile(io.BytesIO(pinned(path, ZIP110))) as z:
        def get(name, pin):
            b = z.read("primary/" + name + "-8.json")
            test(sha(b) == pin, name, "snapshot")
            return decode(b, name)
        m, state = get("model", P8), get("state", S8)
        test(decode(z.read("finish.json"), "finish")["final"] == S8, "finish", "not-final")
        fields(state, dict(cursor=160, step=8, seed=110, policy=P8, model=m), "state", "anchor")
        test(len(m["theta"]) == 64 and m["base"] == [1,0,0,4,1,.5], "model", "shape")
        return m


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def dot(a, b):
    s = 0.
    for i, x in zip(a, b):
        s += i*x
    return s


def choose(scores, draw):
    if not scores:
        return [], -1, -1
    greedy = scores.index(max(scores))
    masses = [math.exp(v-scores[greedy]) for v in scores]
    p = [v/math.fsum(masses) for v in masses]
    idx = next((i for i in range(len(p)) if math.fsum(p[:i+1]) > draw), len(p)-1)
    return p, greedy, idx


def behavior(m, rows, counter, out, path):
    test(len(rows) <= 64, path, "width")
    for j, x in enumerate(rows):
        test(type(x) is list and len(x) == 6 and all(finite(v) and 0 <= v <= 1 for v in x)
             and x[3] in [1/i for i in range(1,7)] and x[5] in [.2,.4,.6,.8,1],
             path + ".rows[%d]" % j, "descriptor")
    draw = (int(sha(f"sample/110/{counter}".encode())[:13], 16)+.5)/2**52
    base = [dot(m["base"], x) for x in rows]
    w = m["theta"]
    scores = [b + dot(w[56:], [math.tanh(dot(w[h:h+6], x)+w[h+6]) for h in range(0,56,7)])
              for b,x in zip(base,rows)]
    probs, best, pick = choose(scores, draw)
    _, legacy, zero = choose(base, draw)
    fields(out, dict(policy=MODEL, maskHash=sha(enc([True]*len(rows)).strip()), counter=counter,
                     draw=draw, legacy=legacy, index=pick), path, "policy-draw")
    ev = out["evaluation"]
    fields(ev, dict(index=pick, greedy=best), path+".evaluation", "policy-draw")
    for k, vals in (("scores", scores), ("probabilities", probs)):
        test(len(ev[k]) == len(vals), path+"."+k, "shape")
        for i, (v,x) in enumerate(zip(ev[k], vals)):
            test(finite(v) and abs(v-x) <= 2e-12 and (k!="probabilities" or 0<v<=1),
                 f"{path}.{k}[{i}]", "behavior")
    test(finite(out["probability"]) and finite(ev["probability"]) and
         out["probability"] == ev["probability"] == (ev["probabilities"][pick] if rows else 0)
         and (len(rows)>1 or out["probability"] == len(rows)), path, "chosen-probability")
    return pick, best, legacy, zero


def grad(m, rows, pick):
    """Independent 52-digit pair-difference Jacobian, without gradient updates."""
    if len(rows) < 2:
        return [0.]*64
    with localcontext() as ctx:
        ctx.prec = 52
        w = list(map(D, m["theta"]))
        jac, masses = [], []
        for row in rows:
            x = list(map(D, row)) + [D(1)]
            y, der = [], []
            for i in range(8):
                a = (2 * sum(v*q for v,q in zip(w[7*i:], x))).exp()
                h = (a-1)/(a+1)
                y.append(h)
                der.extend(w[56+i]*(1-h*h)*v for v in x)
            jac.append(der+y)
            masses.append((sum(v*D(b) for v,b in zip(x,m["base"])) +
                           sum(v*b for v,b in zip(y,w[56:]))).exp())
        return [float(sum(a*(jac[pick][j]-row[j]) for a,row in zip(masses,jac))/sum(masses))
                for j in range(64)]


def live_state(line, pos, body, p):
    tokens = line.split()
    test(tokens[:1] == ["DDARAID"], p, "state-kind")
    d = {}
    for word in tokens[1:]:
        k, sep, v = word.partition("=")
        test(sep and k not in d and v, p, "raw-field")
        d[k] = v
    d.pop("demand", None)
    test(set(d) == set("id hull dead down captured lastattacker entrantVitalityLoss removed".split())
         and d["removed"] == d["dead"] == "False" and all(d[k] in ("True","False") for k in ("down","captured")),
         p, "raw-shape")
    st = {k:int(d[k]) for k in ("id","hull","lastattacker")}
    st.update({k:d[k]=="True" for k in ("dead","down","captured")})
    loss = float(d["entrantVitalityLoss"])
    test(finite(loss) and finite(pos["loss"]) and loss == pos["loss"], p, "sample-loss")
    fields(pos, dict(removed=False,position=body,state=st), p, "sample-state")
    fields(body, dict(id=st["id"],hull=st["hull"]), p, "sample-actor")
    return st


def life(events, game, pid, ids):
    """Walk one ordered life ledger. Never read a declared episode outcome here."""
    test(len(events)>=5 and [x["kind"] for x in events[:2]]==["boot","binding"] and
         events[-1]["kind"]=="done", "events", "envelope")
    equal(events[1]["data"],dict(episode=game,cursor=START,policy=MODEL,state=STATE),
          "events:2", "snapshot-binding")
    deaths, gone, samples, consumed = {}, set(), [], []
    stage = expected = verdict = None
    started = due = False
    tick = -1
    line = 0
    for line,e in enumerate(events,1):
        k,t,d = e["kind"],e["tick"],e["data"]
        p = f"events:{line}/{k}"
        test(type(e["pid"]) is int and e["pid"]==pid and e["game"] in ("",game) and type(t) is int, p, "event-owner")
        if line <= 2:
            continue
        if k == "stage":
            test(not stage and d["ids"]==ids and e["game"]==game, p, "stage")
            stage = e
            continue
        if k == "life_start":
            test(stage and not started and t==0 and e["game"]==game and
                 d["mode"] in ("no-manager","outside-crew"), p, "single-life")
            fields(d,dict(ids=ids,episode=game,rule=RULE),p,"single-life")
            started = True
            continue
        if k in ("hook","content","ready","load","loaded","command","clear","done"):
            test((not started or verdict is not None) and (k!="done" or line==len(events)),
                 p, "event-phase")
            continue
        test(started and not verdict and e["game"]==game and
             e["worlds"]==stage["worlds"]+t and 0<=t<=5400, p, "event-clock")
        active = [i for i in range(3) if i not in deaths]
        refs = [deaths[i]["key"] for i in sorted(deaths)]
        if expected:
            test(k=="life_endpoint" and t==tick, p, "first-terminal")
            fields(d,dict(terminal=True,win=expected["win"],decisions=len(consumed),
                          refs=refs,states=expected["states"]),p,"first-terminal")
            verdict = dict(expected,line=line)
        elif due:
            test(k=="life_sample" and t==tick==30*len(samples) and d["bodies"]>0 and
                 all(abs(d[key]-stage["data"][key]-t/60)<err for key,err in
                     (("round",.015),("global",1e-7),("physics",1e-5))),p,"sample-clock")
            equal(d["refs"],refs,p,"sample-refs")
            test(len(d["raw"])==len(d["positions"])==len(active),p,"sample-coverage")
            states = [live_state(s,x,m,p+f".raw[{j}]") for j,(s,x,m) in
                      enumerate(zip(d["raw"],d["positions"],motion))]
            test(t or (len(active)==3 and not any(s["down"] or s["captured"] or
                                                 s["lastattacker"] for s in states)),p,"initial-state")
            samples.append(line)
            entrant = deaths[2]["state"] if 2 in deaths else states[-1]
            win = (entrant["down"] or entrant["dead"]) and entrant["lastattacker"] in ids[:2]
            if win or entrant["dead"] or {0,1} <= deaths.keys() or t==5400:
                expected = dict(source="107/at90-single-life/1",ticks=t,win=win,states=states,
                                refs=refs,samples=list(samples),complete=True)
            due = False
        else:
            test(t==tick+1,p,"step")
            if k=="life_motion":
                motion=d["positions"]
                equal(d["refs"],refs,p,"motion-refs")
                test([m["id"] for m in motion]==[ids[i] for i in active] and
                     all(finite(m["x"]) and finite(m["y"]) for m in motion),p,"active-domain")
                tick=t
                due=t%30==0
            elif k=="life_end":
                i=d["key"]["slot"]
                st=d["state"]
                test(type(i) is int and i in active and t>0 and d["same"] is True and
                     set(st)==set("id hull dead down captured lastattacker".split()) and
                     st["id"]==ids[i] and st["dead"] is True and
                     all(type(st[x]) is bool for x in ("down","captured")) and
                     all(type(st[x]) is int for x in ("lastattacker","hull")) and
                     (d["cause"] is None or type(d["cause"]) is str) and
                     (d["killer"] is None or type(d["killer"]) is int),p,"unproven-death")
                equal(d["key"],dict(slot=i,id=ids[i],tick=t),p,"death-key")
                deaths[i]=dict(d,line=line)
            elif k=="life_removed":
                i=d["key"]["slot"]
                test(i in deaths and i not in gone and d["key"]==deaths[i]["key"],p,"removal")
                gone.add(i)
            elif k=="life_request":
                i=d["slot"]
                test(type(i) is int and i in (0,1) and i in active and ids[i]==d["id"] and t>0,
                     p,"dead-or-foreign-consumption")
                a,b=events[line:line+2]
                test(a["kind"]=="neural" and b["kind"]=="choice" and a["tick"]==b["tick"]==t,
                     p,"request-triplet")
                tk=a["data"]["ticket"]
                fields(tk,dict(game=game,seat=SEATS[i],seq=d["seq"],frame=t),p,"request-actor")
                equal(b["data"]["ticket"],tk,p,"consumed-ticket")
                consumed.append((line,a["data"],b["data"]))
            elif k in ("choice","neural"):
                test(consumed and line==consumed[-1][0]+(1 if k=="neural" else 2),p,"orphan")
            else:
                raise Reject(p,"unexpected-event")
    test(verdict is not None and not due, "events:eof", "incomplete-terminal")
    fields(events[-1]["data"],dict(cursor=START+len(consumed)),"events:done","cursor")
    return verdict, list(deaths.values()), consumed, sorted(gone)


def read_zip(file, pin):
    b = file.read_bytes()
    if sha(b) != pin:
        raise ValueError("archive pin")
    f = zipfile.ZipFile(io.BytesIO(b))
    if len(f.namelist()) != len(set(f.namelist())):
        raise ValueError("duplicate ZIP entries")
    return f


class Files:
    def __init__(self, z, prefix):
        test(re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?",prefix)
             and all(s not in (".","..") for s in prefix.split("/")), "prefix", "unsafe")
        self.z, self.root = z, prefix+"/"

    def read(self, name):
        p = PurePosixPath(name)
        test(not p.is_absolute() and str(p)==name and ".." not in p.parts and
             re.fullmatch(r"[A-Za-z0-9_./-]+", name), "member", "unsafe")
        test(self.root+name in self.z.NameToInfo, name, "missing")
        item = self.z.getinfo(self.root+name)
        test((item.external_attr >> 28) != 10 and not item.is_dir(),name,"link")
        return self.z.read(item)

    def has(self, name):
        return self.root+name in self.z.NameToInfo

    def obj(self, name):
        return decode(self.read(name),name)

    def hashes(self, mapping, sub=""):
        for name,h in mapping.items():
            test(sha(self.read(sub+name))==h,sub+name,"file-binding")


def rows(f, name):
    return [decode(b, f"{name}:{i}") for i,b in enumerate(f.read(name).splitlines(),1)]


def validate_quality(a,r,s,bindings,j,positive):
    # Checked identically for the terminal candidate and a marked in-memory shape test.
    fields(s,dict(authorized=False,updates=0),"receipt","authority")
    test(a["trainable"] is False,"assembled.trainable","original-quality")
    test(type(positive) is bool and r["trainable"] is positive and s["trainingEligible"] is positive
         and s["status"]==("PASS" if positive else "FIXTURE_ONLY"),"receipt","quality")
    equal(r,dict(a,trainable=positive),"episode","quality-only")
    fields(s,dict(episode=a["episode"],record=digest(r),assembled=digest(a),verdict=digest(a["verdict"])),
           "receipt","record-binding")
    if positive:
        one=dict(folder=".",journal=j,episode=a["episode"],receipt=digest(s),
                 **{k:s[k] for k in ("plan","source","freeze","record","verdict")})
        equal(bindings,dict(schema="native-grant/1",state=STATE,policy=MODEL,start=START,
                            entries=[one]),"bindings","binding")
    else:
        test(bindings is None,"bindings","fixture-grant")


def no_extra(obj,path):
    if type(obj) is dict:
        for k,v in obj.items():
            test(k.lower() not in ("reward","rewards","returns","teamreward","labels","payoff"),
                 path+"."+k,"duplicate-reward")
            no_extra(v,path+"."+k)
    elif type(obj) is list:
        for i,v in enumerate(obj):
            no_extra(v,f"{path}[{i}]")


def reward_copy(s,win):
    value=1 if win else -1
    test("reward" in s and type(s["reward"]) is int and s["reward"]==value,
         "receipt.reward","reward-copy")
    no_extra({k:v for k,v in s.items() if k!="reward"},"receipt")
    return value


def ownership(f,j,fixture,pid,job,spec,src,s):
    d=j+"/"
    intent,w,finish=f.obj(d+"intent.json"),f.obj(d+"watch.json"),f.obj("finish.json")
    exe=spec["exe"]
    fields(intent,dict(job=job,fixture=fixture,dev=False,policy=MODEL,entry=spec["entry"],
            freeze=s["freeze"],exe=exe,profile=spec["sandbox"],key=j,began=w["began"]),"intent","launch-binding")
    equal(intent["behaviorPlan"],s["behaviorPlan"],"intent","plan")
    profile=f.read(d+"policy.sb").decode()
    test(sha(profile.encode())==spec["sandbox"] and all(k in profile for k in (
        "(deny network*)","(deny process-fork)","(deny process-exec)","(deny file-write*)","(deny file-read*",
        "/ResearchArchives",'/evidence"',f'(allow process-exec (literal "{exe}"))'))
        and "(allow network" not in profile and "(allow process-fork" not in profile,"profile","boundary")
    test(w.get("fixture",False) is fixture and w["trust"]==src["base"]["trust"] and
         w["pid"]==pid==w["waitPid"]==finish["pid"] and not w["fault"] and not w.get("storageFault")
         and w["exit"]==0 and w["gone"] and w["deleted"] and finish["deleted"]
         and w["after"]["code"]==finish["absent"]["code"]==1 and finish["baseline"]==src["base"]
         and w["started"]+w["elapsed"]<=w["reapedAt"]+1e-6 and w["reapedAt"]<=w["removedAt"]
         <=finish["end"]<=w["began"]+600 and s["total"]==finish["end"]-w["began"]
         and 0<w["staged"]<180 and w["elapsed"]<=w["limit"]<=900 and w["maxRSSBytes"]>0,
         "watch","ownership")
    ready=w["ready"]
    test(int(ready[0])==pid and w["started"]<=float(ready[1])<w["cold"] and
         w["started"]+w["staged"]<w["cold"]<=w["started"]+180 and w["hard"]<w["began"]+600 and
         abs(float(ready[2])-w["cold"])<1e-6 and abs(float(ready[3])-w["hard"])<1e-6,
         "watch","time")
    prev=w["started"]
    seen=False
    boundary=[dict(kind="spawn",data=dict(pid=pid,exe=exe,started=prev))]
    for n,x in enumerate(w["samples"]):
        test(x["pid"]==pid and x["parent"]==w["owner"] and x["birth"]==w["birth"]>0 and
             prev<x["at"]<=w["reapedAt"] and not x["ip"] and not x["children"],f"watch:{n}","sample")
        if x["kind"]=="reaped":
            test(n+1==len(w["samples"]) and x["code"]==2 and x["state"]==5,"watch","reap")
        else:
            test(x["kind"]=="live" and x["code"]==0 and x["state"] in (2,3)
                 and x["exe"] in (exe,"/usr/bin/sandbox-exec") and x["fds"]>0,"watch","live")
            seen |= x["exe"]==exe
        prev=x["at"]
        boundary.append(dict(kind="sample",data={k:v for k,v in x.items() if k!="kind"}))
    test(seen,"watch","absent")
    boundary.extend([dict(kind="wait",data=dict(pid=pid,elapsed=w["elapsed"],exit=0)),
                     dict(kind="gone",data=dict(pid=pid,gone=True))])
    equal(rows(f,d+"boundary.jsonl"),boundary,"boundary","watch-order")
    equal(rows(f,d+"guard.jsonl"),[dict(kind="ready",data=ready),dict(kind="staged",data=w["staged"]),
        dict(kind="tail",data=dict(pid=pid,wait=pid,gone=True,fault=""))],"guard","cleanup")


def event_map(ev,job,spec,engine,pid,ids,fixture):
    """Validate added rows in place. Map the 114-V reader's projected lines back to raw indices."""
    kinds=[e["kind"] for e in ev]
    equal([k for k in kinds if k in ORDER], ORDER, "events","phase")
    def one(k):
        return ev[kinds.index(k)]["data"]
    stage=kinds.index("stage")
    load=kinds.index("load")
    boot=one("boot")
    test(boot.get("fixture",False) is fixture and
         (fixture or "fixture-only" not in boot["exe"]),"boot","origin-class")
    exe=spec["exe"]
    fields(boot,dict(entry=spec["entry"],exe=exe,version="1.15.38.1",sha=GAME,
                     engine=str(PurePosixPath(exe).with_name("DedicatedServer.dll"))),"boot","image")
    test(engine["DedicatedServer.dll"]==GAME and not any(one("ready")[k] for k in
         ("clients","errors","peer","steam","started")),"ready","engine")
    content=one("content")
    test(not content["errors"] and job["build"] in [x["sha"] for x in content["mods"]] and
         all(engine[str(PurePosixPath(x["path"]).relative_to(PurePosixPath(exe).parent))]==x["sha"]
             for x in content["mods"]) and any(e["kind"]=="hook" and
             e["data"]["method"]=="DDA.EnemyAI.GuardSystem.Update" for e in ev),"content","plugins")
    equal(content["packages"],["Vanilla","LuaCsForBarotrauma","Deep-Diving-Armory","GunsmithFramework",
          "Press-R-to-Reload","Vanilla_Components_Expanded"],"content","packages")
    fields(one("load"),dict(seed=job["opening"]),"load","opening")
    world=one("loaded")
    test(world["level"]==job["opening"] and world["sub"]==job["fixture"]["layout"] and
         world["round"]==world["difficulty"]==0 and min(world[k] for k in ("bodies","entities","ways"))>0,
         "loaded","world")
    profile=one("stage")["profile"]
    equal([int(x["id"]) for x in profile],ids,"stage","actor")
    equal([{k:v for k,v in x.items() if k!="id"} for x in profile],job["profile"],"stage","profile")
    test(not any(one("clear")[k] for k in
         "entities items characters subs level bodies coroutines events seats errors started peer clients".split()),
         "clear","residue")
    test(kinds[stage+1:stage+3]==["eligibility","life_start"] and ev[stage]["worlds"]>=180,
         "stage","eligibility-start")
    fields(one("done"),dict(policy=MODEL,dev=False,plan=spec["behaviorPlan"],seed=110,step=9,state=STATE,start=START),"done","behavior")
    mode=one("life_start")["mode"]
    checks=0
    line_map=[0]
    projection=[]
    strings=0
    for i,e in enumerate(ev):
        path=f"events:{i+1}"
        k,t,d=e["kind"],e["tick"],e["data"]
        fields(e,dict(pid=pid,game="" if i<load else job["episode"]),path,"event-owner")
        test(type(t) is int and type(e["worlds"]) is int and finite(e["wall"]) and
             (i==0 or all(e[n]>=ev[i-1][n] for n in ("tick","wall","worlds"))),path,"clock")
        if k=="eligibility":
            test(set(d)==set("declared sandbox clients manager bots member mode".split()) and
                 d["sandbox"] is True and d["declared"] is True and type(d["member"]) is bool and
                 type(d["manager"]) is bool and type(d["bots"]) is str and type(d["clients"]) is int
                 and d["clients"]==0 and d["mode"]==mode and t==checks and
                 e["worlds"]==ev[stage]["worlds"]+t and
                 ((not d["manager"] and mode=="no-manager") or
                  (d["manager"] and d["bots"]=="Normal" and not d["member"] and mode=="outside-crew"))
                 and (kinds[i+1] in ("life_removed","life_motion") if t else i==stage+1),
                 path,"eligibility")
            checks+=1
            continue
        if k=="life_sample":
            cells=[]
            for l,cell in enumerate(d["positions"]):
                loss=cell["loss"]
                if type(loss) is str:
                    match=[v[20:] for v in d["raw"][l].split() if v.startswith("entrantVitalityLoss=")]
                    test(re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?",loss) and match==[loss],path,"loss-string")
                    loss=float(loss)
                    strings+=1
                cells.append(dict(cell,loss=loss))
            e=dict(e,data=dict(d,positions=cells))
        line_map.append(i+1)
        projection.append(e)
    test(checks==ev[-1]["tick"]+1 and ev[0]["worlds"]==ev[1]["worlds"]==0,"events","eligibility-coverage")
    try:
        verdict,deaths,consumed,gone=life(projection,job["episode"],pid,ids)
    except Reject as err:
        def original(match):
            n=int(match[1])
            return "events:"+str(line_map[n] if n<len(line_map) else n)
        raise Reject(re.sub(r"events:([0-9]+)",original,err.where),err.reason) from None
    verdict["samples"]=[line_map[l] for l in verdict["samples"]]
    verdict["line"]=line_map[verdict["line"]]
    for death in deaths:
        death["line"]=line_map[death["line"]]
    for i,o,c in consumed:
        test(line_map[i+2]==line_map[i]+2,"events","split-ticket")
    consumed=[(line_map[i],o,c) for i,o,c in consumed]
    return verdict,deaths,consumed,dict(checks=checks,mode=mode),strings


def judge_copy(ev, ids, verdict, deaths):
    """Derive 114-E poll checksum with explicit death references, using original line numbers."""
    stage=next(e for e in ev if e["kind"]=="stage")
    polls=[]
    removed=[]
    total=0
    for line,e in enumerate(ev,1):
        d=e["data"]
        if e["kind"]=="life_removed":
            removed.append(dict(line=line,tick=e["tick"],key=d["key"],delay=e["tick"]-d["key"]["tick"]))
        if e["kind"]!="life_sample":
            continue
        states={}
        for pos in d["positions"]:
            st=pos["state"]
            test(all(0<=st[k]<=65535 for k in ("hull","lastattacker")),"sample","range")
            states[str(st["id"])]={k:st[k] for k in ("dead","down","lastattacker","hull")}
            total+=1
        for x in deaths:
            if x["line"]>=line:
                continue
            state=x["state"]
            value=dict(dead=True,deathLine=x["line"])
            if state["id"]==ids[2]:
                value.update(down=state["down"],lastattacker=state["lastattacker"])
            states[str(state["id"])]=value
        polls.append(dict(episode=e["game"],pid=e["pid"],ticks=e["tick"],
                          seconds=d["round"]-stage["data"]["round"],states=states))
    return dict(ticks=verdict["ticks"],win=verdict["win"],quality="complete",terminal=True,
                samples=len(polls),complete=len(polls),setup=stage["worlds"],frames=verdict["ticks"]+1,
                rawRows=total,referenceRows=3*len(polls)-total,missing=0,gaps=[],deaths=deaths,
                removed=removed,polls=digest(polls),seconds=polls[-1]["seconds"])


def runtime(raw,job,ids,consumed,until,model):
    # Outer calls include cached returns. Only a rank consumes a new global sample.
    seq=dict.fromkeys(SEATS,0)
    outer=seq.copy()
    ranks=seq.copy()
    last=dict.fromkeys(SEATS,None)
    actions={}
    pending={s:[] for s in seq}
    restored=[]
    reused=[]
    picked=[]
    ptr=0
    t=0

    def take(*tags,new=False):
        nonlocal ptr,t
        loc=f"runtime:{ptr+1}"
        test(ptr<len(raw),loc,"short")
        x=raw[ptr]
        ptr+=1
        fields(x,dict(episode=job["episode"],ordinal=ptr),loc,"journal-owner")
        test(set(x)=={"episode","ordinal","frame","channel","data"} and x["channel"] in tags
             and type(x["frame"]) is int and t<=x["frame"]<=until and (new or x["frame"]==t),loc,"order")
        t=x["frame"]
        return x["channel"],x["data"]

    def peek(tag):
        return ptr<len(raw) and raw[ptr]["channel"]==tag

    def start(s,room,g,legal,prev):
        seq[s]+=1
        n=seq[s]
        _,x=take("execution")
        test(type(room) is int and room>0 and g>0 and g!=room,f"runtime:{ptr}","origin")
        equal(x,dict(seat=s,seq=n,origin=room,goal=g,legal=legal),f"runtime:{ptr}","execution")
        actions[s,n]=dict(seat=s,seq=n,target=g,origin=room,execution=ptr,frame=t,legal=legal,
                           previousSeq=prev,callbacks=[],returned=[],receivedAt=None,receivedFrame=None)
        pending[s].append(n)
        return n

    def close(x,owner=None):
        s=x["actor"]
        loc=f"runtime:{ptr}"
        test(s in pending and owner in (None,s) and pending[s],loc,"orphan-close")
        n=pending[s].pop(0)
        a=actions[s,n]
        cb=a["callbacks"]
        first=raw[cb[0]-1]["frame"] if cb else None
        fields(x,dict(episode=job["episode"],seq=n,origin=a["origin"],target=a["target"],start=a["frame"],
                      end=t,legal=a["legal"],previousSeq=a["previousSeq"],requests=len(cb),issued=first),loc,"closure")
        test(x["outcome"] in ("interrupted","completed","failed","censored") and
             type(x["reason"]) is str,loc,"outcome")
        a.update(close=ptr,issued=first,end=t,requests=len(cb),outcome=x["outcome"],reason=x["reason"])

    _,startrow=take("starts")
    fields(startrow,dict(episode=job["episode"],ids=ids[:2]),"runtime:1","start")
    while True:
        tag,x=take("enter","seek_enter","actions","switches","closure",new=True)
        loc=f"runtime:{ptr}"
        if tag=="closure":
            fields(x,dict(episode=job["episode"],counts=seq,sampled=until,end=until,lost=False,fallbacks=0),loc,"coverage")
            test(t==until and not any(pending.values()),loc,"pending")
            break
        if tag=="switches":
            s=x["actor"]
            test(s in pending and pending[s] and x["episode"]==job["episode"] and
                 x["seq"]==seq[s] and x["frame"]==t,loc,"switch")
            continue
        if tag=="actions":
            close(x)
            continue
        s=x["seat"]
        test(s in seq and type(x["origin"]) is int and x["origin"]>0,loc,"seat-origin")
        if tag=="seek_enter":
            test(last[s] and x["goal"]==last[s][0] and x["active"]==(seq[s] if pending[s] else 0),
                 loc,"seek")
            if not pending[s]:
                goal,source,binding=last[s]
                test(not any(c["binding"]==binding for c in restored),loc,"duplicate-cache")
                n=start(s,x["origin"],goal,None,None)
                restored.append(dict(seat=s,frame=t,sourceSeq=source,executionSeq=n,binding=binding))
            a=actions[s,seq[s]]
            test(not a["callbacks"] or raw[a["callbacks"][-1]-1]["frame"]<t,loc,"retry")
            for c in ("callback","callback_return","seek_return"):
                _,d=take(c)
                equal(d,dict(seat=s,seq=seq[s],goal=a["target"]),f"runtime:{ptr}","callback")
                if c=="callback":
                    a["callbacks"].append(ptr)
                elif c=="callback_return":
                    a["returned"].append(ptr)
            continue
        outer[s]+=1
        fields(x,dict(call=outer[s]),loc,"outer-call")
        if peek("return"):
            _,d=take("return")
            test(last[s] is not None,loc,"cache-target")
            equal(d,dict(call=outer[s],seat=s,target=last[s][0]),loc,"cached-return")
            reused.append(dict(frame=t,seat=s,binding=last[s][2],outer=outer[s]))
            continue
        if peek("actions"):
            close(take("actions")[1],s)
        _,before=take("before")
        prev=None
        if seq[s] and not pending[s]:
            older=actions[s,seq[s]]
            prev=raw[older["close"]-1]["data"]
            test(prev["end"]<=t and prev["outcome"]!="censored" and older["receivedAt"] is None,loc,"delivery")
            older.update(receivedAt=ptr,receivedFrame=t)
        equal(before,dict(seat=s,previous=prev),f"runtime:{ptr}","previous")
        _,obs=take("route_inputs")
        inp=ptr
        ranks[s]+=1
        call,n=ranks[s],seq[s]+1
        h=sha(obs["wire"].encode())
        test(h==obs["binding"],loc,"wire")
        wire=decode(obs["wire"],loc)
        legal=wire["context"]["legal"]
        test(type(legal) is list and all(type(k) is int and k>0 and k!=x["origin"] for k in legal)
             and len(set(legal))==len(legal),loc,"legal")
        ctx=dict(game=job["episode"],opening=job["opening"],geometry=job["geometry"],seat=s,call=call,
                 frame=t,seq=n,origin=x["origin"],legal=legal)
        rows6=[v["values"] for v in wire["packet"]["rows"]]
        test(len(rows6)==len(legal),loc,"rows")
        packet=dict(version="route-descriptor/1",rows=[dict(id=k,values=v) for k,v in zip(legal,rows6)])
        equal(wire,dict(context=ctx,packet=packet),loc,"ordered-six")
        idx=len(picked)
        test(idx<len(consumed),loc,"request-count")
        line,out,ch=consumed[idx]
        place=f"events:{line+1}/runtime:{ptr}"
        tk=dict(game=job["episode"],seat=s,seq=n,frame=t,call=call,binding=h)
        equal(out["ticket"],tk,place,"join")
        test(set(out)==set("ticket policy maskHash counter draw legacy index target probability evaluation".split())
             and set(out["evaluation"])==set("scores probabilities greedy index probability".split()),place,"fields")
        pick,best,legacy,zero=behavior(model,rows6,START+idx,out,place)
        goal=legal[pick] if legal else 0
        fields(out,dict(target=goal),place,"goal")
        _,rank=take("ranks")
        scores=rank["scores"]
        test(len(scores)==len(legal) and all(map(finite,scores)),loc,"scores")
        ni=scores.index(max(scores)) if scores else -1
        original=legal[ni] if legal else 0
        prevseq=prev["seq"] if prev else None
        fields(rank,dict(episode=job["episode"],seat=s,frame=t,id=ids[SEATS.index(s)],seq=n,
                         room=x["origin"],legal=legal,original=original,previousSeq=prevseq),loc,"ranks")
        fields(rank["pick"],dict(actual=goal,status="external"),loc,"rank-choice")
        equal(ch,dict(n=idx+1,count=len(legal),nIndex=ni,index=pick,original=original,policy=MODEL,
                      target=goal,ticket=tk),place,"consumption")
        last[s]=(goal,n,h) if legal else None
        if legal:
            start(s,x["origin"],goal,legal,prevseq)
            if len(pending[s])>1:
                close(take("actions")[1],s)
        _,ret=take("return")
        equal(ret,dict(seat=s,call=outer[s],target=goal or None),loc,"return")
        picked.append(dict(seat=s,seq=n,call=call,frame=t,context=ctx,packet=packet,previous=prev,wire=h,
            ticket=digest(tk),ticketData=tk,choice=line+2,neural=line+1,input=inp,rank=inp+1,before=inp-1,
            returnLine=ptr,counter=idx+START,draw=out["draw"],probability=out["probability"],index=pick,
            consumed=pick,target=goal,legacy=legacy,greedy=best,original=original,zeroIndex=zero,
            zeroTarget=legal[zero] if legal else 0,different=pick!=zero,count=len(legal),mask=[True]*len(legal),
            pg=len(legal)>1,closure=None,action=None,callbacks=[]))
    for tag in ("senses","positions"):
        fields(take(tag)[1],dict(episode=job["episode"]),tag,"scope")
    test(len(picked)==len(consumed) and ptr==len(raw),"runtime","coverage")
    for q in picked:
        if q["count"]:
            a=actions[q["seat"],q["seq"]]
            cb=q["callbacks"]=a["callbacks"]
            q["closure"]=raw[a["close"]-1]["data"]
            act={k:a[k] for k in ("seat","seq","frame","target","execution","close","requests","issued",
                                  "end","outcome","receivedAt","receivedFrame")}
            act.update(firstCallback=cb[0] if cb else None,lastCallback=cb[-1] if cb else None,
                       index=q["index"],count=q["count"],input=q["input"],rank=q["rank"],choice=q["choice"])
            q["action"]=act
            if a["receivedAt"]:
                q["nextInput"]=a["receivedAt"]+1
    return picked,list(actions.values()),restored,reused


def gate(bundle):
    a,r,s,j=bundle["a"],bundle["r"],bundle["s"],bundle["j"]
    test(a["episode"]==("fixture-only-117" if bundle["fixture"] else "p117-27255-01"),"episode","source")
    validate_quality(a,r,s,bundle["grant"],j,not bundle["fixture"])
    test(set(s)==set("assembled authorized behaviorPlan behaviorStep decoded episode finish freeze plan raw record result reward source stats status total trainingEligible updates verdict".split()),
         "receipt","receipt-fields")
    no_extra(a,"assembled")
    test(set(a)==set("schema episode pid actors seed columns model checkpoint initialCursor nextCursor requests source trainable evidence verdict deaths".split()),
         "assembled","record-fields")
    job=bundle["job"]
    fields(a,dict(episode=job["episode"],schema="ordered-six-episode/2",model=MODEL,
                  checkpoint=STATE,columns=COLS,seed=110,initialCursor=START),"assembled","anchor")
    ids=a["actors"]
    test(len(ids)==3 and len(set(ids))==3 and all(type(i) is int and i>0 for i in ids)
         and type(a["pid"]) is int and a["pid"]>0,"assembled","actors")
    fields(s["result"],dict(pid=a["pid"],ids=ids,seed=job["seed"]),"result","identity")
