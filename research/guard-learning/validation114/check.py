"""114-V.1. Read a pinned, single-episode evidence set. No trainer or engine imports."""
import argparse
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
MODEL = "845c2264fd5cea9a6085392f7ed2db975d8c4f0f61fff435b68ad5e637c79ec6"
STATE = "46a6b90bd7672301022cbcba2bf8dd5d48b5b6563e59886efac3310bf0072ae9"
RULE = "n8-single-life/1"
COLS = "own_age24 received_age24 reservation_age5 inverse_hops neighbor_age24 degree5".split()
SEATS = ("h0", "h1")
MAIN = ("jobs.json", "source.json", "freeze.json", "episode.json", "receipt.json")
RAW = ("events.jsonl", "runtime.jsonl")
VERSION = "single-life-pretraining-audit/114-V.1"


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
        m, state = get("model", MODEL), get("state", STATE)
        test(decode(z.read("finish.json"), "finish")["final"] == STATE, "finish", "not-final")
        fields(state, dict(cursor=160, step=8, seed=110, policy=MODEL, model=m), "state", "anchor")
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
    equal(events[1]["data"],dict(episode=game,cursor=160,policy=MODEL,state=STATE),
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
    fields(events[-1]["data"],dict(cursor=160+len(consumed)),"events:done","cursor")
    return verdict, list(deaths.values()), consumed, sorted(gone)


def journal(raw, events, game, ids, pin, m, verdict, deaths, consumed):
    """Join by source position and ticket, never by outcome or nearest timestamp."""
    end = verdict["ticks"]
    times = {SEATS[d["key"]["slot"]]: d["key"]["tick"] for d in deaths if d["key"]["slot"]<2}
    seq, calls = dict.fromkeys(SEATS,1), dict.fromkeys(SEATS,0)
    runs, last_target, pending, cache, decisions = {}, {}, {}, [], []
    allow = set("starts enter before route_inputs ranks execution return seek_enter callback callback_return seek_return actions closure senses positions".split())
    last = -1
    for i, entry in enumerate(raw,1):
        p=f"runtime:{i}"
        fields(entry,dict(episode=game,ordinal=i),p,"journal-owner")
        t=entry["frame"]
        test(type(t) is int and last<=t<=end and entry["channel"] in allow,p,"journal-order")
        last=t
    def take(i,channel,t=None):
        p=f"runtime:{i}/{channel}"
        test(1<=i<=len(raw) and raw[i-1]["channel"]==channel and
             (t is None or raw[i-1]["frame"]==t),p,"journal-order")
        return raw[i-1]["data"]
    fields(take(1,"starts",0),dict(episode=game,ids=ids[:2]),"runtime:1","actors")
    closed=False
    i=2
    while i<=len(raw):
        e=raw[i-1]
        k,t,d=e["channel"],e["frame"],e["data"]
        p=f"runtime:{i}/{k}"
        if k in ("positions","senses"):
            fields(d,dict(episode=game),p,"aux-scope")
        elif k=="closure":
            test(not closed and not pending and t==end,p,"closure")
            fields(d,dict(episode=game,end=end,lost=False,fallbacks=0,
                          counts={s:seq[s]-1 for s in SEATS}),p,"closure-count")
            closed=True
        elif closed:
            raise Reject(p,"after-closure")
        elif k=="enter":
            seat=d["seat"]
            test(seat in SEATS and seat not in pending,p,"enter-owner")
            calls[seat]+=1
            n,c=seq[seat],calls[seat]
            fields(d,dict(call=c),p,"call")
            before=take(i+1,"before",t)
            test(before["seat"]==seat,p,"before-owner")
            prev=before["previous"]
            if prev is not None:
                prior=runs.get((seat,n-1))
                test(prior and prior["receivedAt"] is None and prior["close"]<i+1 and
                     prior["end"]<=t,p,"unproved-delivery")
                equal(prev,take(prior["close"],"actions"),p,"unproved-delivery")
                prior.update(receivedAt=i+1,receivedFrame=t)
            obs=take(i+2,"route_inputs",t)
            wire=obs["wire"]
            bound=sha(wire.encode())
            test(bound==obs["binding"],p,"wire")
            obj=decode(wire,p+".wire")
            test(set(obj)=={"context","packet"},p,"wire-fields")
            ctx,packet=obj["context"],obj["packet"]
            legal=ctx["legal"]
            test(type(legal) is list and type(d["origin"]) is int and d["origin"]>0 and
                 all(type(x) is int and x>0 and x!=d["origin"] for x in legal) and
                 len(set(legal))==len(legal),p,"legal")
            equal(ctx,dict(game=game,opening=pin["opening"],geometry=pin["geometry"],seat=seat,
                           call=c,seq=n,frame=t,origin=d["origin"],legal=legal),p,"context")
            rows=[x["values"] for x in packet["rows"]]
            equal(packet,dict(version="route-descriptor/1",rows=[dict(id=x,values=v) for x,v in zip(legal,rows)]),
                  p,"row-order")
            test(len(rows)==len(legal),p,"row-count")
            j=len(decisions)
            test(j<len(consumed),p,"extra-consumption")
            line,out,ch=consumed[j]
            loc=f"events:{line+1}/runtime:{i+2}"
            tk=dict(game=game,seat=seat,seq=n,call=c,frame=t,binding=bound)
            equal(tk,out["ticket"],loc,"stream-join")
            test(set(out)==set("ticket policy maskHash counter draw legacy index target probability evaluation".split())
                 and set(out["evaluation"])==set("scores probabilities greedy index probability".split()),loc,"neural-fields")
            pick,best,legacy,zero=behavior(m,rows,160+j,out,loc)
            target=legal[pick] if legal else 0
            fields(out,dict(target=target),loc,"target")
            rank=take(i+3,"ranks",t)
            scores=rank["scores"]
            test(len(scores)==len(legal) and all(map(finite,scores)),p,"rank")
            ni=scores.index(max(scores)) if scores else -1
            original=legal[ni] if legal else 0
            fields(rank,dict(seat=seat,id=ids[SEATS.index(seat)],episode=game,frame=t,seq=n,
                             previousSeq=prev["seq"] if prev else None,room=ctx["origin"],legal=legal,
                             original=original,pick=dict(actual=target,status="external")),p,"rank")
            equal(ch,dict(n=j+1,ticket=tk,index=pick,count=len(rows),target=target,nIndex=ni,
                          original=original,policy=MODEL),loc,"consumption")
            ret=i+4
            if legal:
                ex=take(ret,"execution",t)
                equal(ex,dict(seat=seat,seq=n,origin=ctx["origin"],goal=target,legal=legal),p,"execution")
                pending[seat]=runs[seat,n]=dict(seat=seat,seq=n,execution=ret,frame=t,target=target,
                    origin=ctx["origin"],legal=legal,callbacks=[],returns=[],receivedAt=None,receivedFrame=None)
                last_target[seat]=(n,target,bound)
                seq[seat]+=1
                ret+=1
                if ret<=len(raw) and raw[ret-1]["channel"]=="actions":
                    ret+=1
            fields(take(ret,"return",t),dict(call=c,seat=seat,target=target or None),p,"return")
            decisions.append(dict(before=i+1,input=i+2,rank=i+3,returnLine=ret,seat=seat,seq=n,call=c,frame=t,
                neural=line+1,choice=line+2,ticket=digest(tk),ticketData=tk,wire=bound,context=ctx,
                packet=packet,count=len(rows),mask=[True]*len(rows),index=pick,consumed=pick,target=target,
                counter=160+j,draw=out["draw"],probability=out["probability"],previous=prev,greedy=best,
                original=original,legacy=legacy,pg=len(rows)>1,zeroIndex=zero,
                zeroTarget=legal[zero] if legal else 0,different=pick!=zero))
            i+=3+bool(legal)
            if i+1==ret:
                i=ret
        elif k=="return":
            test(decisions and decisions[-1]["returnLine"]==i and raw[i-2]["channel"]=="actions",p,"orphan-return")
        elif k=="execution":
            s=d["seat"]
            test(s in last_target and s not in pending and t<times.get(s,5401),p,"cache-owner")
            old,goal,binding=last_target.pop(s)
            n=seq[s]
            fields(d,dict(seq=n,legal=None,goal=goal),p,"cache")
            cache.append(dict(seat=s,sourceSeq=old,executionSeq=n,frame=t,binding=binding))
            pending[s]=runs[s,n]=dict(seat=s,seq=n,frame=t,execution=i,target=goal,legal=None,
                                       origin=d["origin"],callbacks=[],returns=[],receivedAt=None,receivedFrame=None)
            seq[s]+=1
        elif k=="seek_enter":
            s=d["seat"]
            test(s in pending and t<=times.get(s,5400) and pending[s]["target"]==d["goal"] and d["active"]==pending[s]["seq"],p,"seek-owner")
            a=pending[s]
            cb=dict(seat=s,seq=a["seq"],goal=a["target"])
            if raw[i]["channel"]=="callback":
                for offset,tag in enumerate(("callback","callback_return"),1):
                    equal(take(i+offset,tag,t),cb,p,"callback")
                a["callbacks"].append(i+1)
                a["returns"].append(i+2)
                i+=2
            equal(take(i+1,"seek_return",t),cb,p,"seek-return")
            i+=1
        elif k=="actions":
            s=d["actor"]
            test(s in pending,p,"orphan-close")
            a=pending.pop(s)
            sent=a["callbacks"]
            first=raw[sent[0]-1]["frame"] if sent else None
            fields(d,dict(episode=game,seq=a["seq"],origin=a["origin"],target=a["target"],legal=a["legal"],
                          start=a["frame"],end=t,issued=first,requests=len(sent)),p,"close")
            test(type(d["outcome"]) is str and d["outcome"],p,"outcome")
            a.update(close=i,end=t,issued=first,outcome=d["outcome"],requests=len(sent))
        else:
            raise Reject(p,"orphan-channel")
        i+=1
    test(closed and len(decisions)==len(consumed) and not pending,"runtime:eof","coverage")
    for q in decisions:
        q.update(callbacks=[],action=None,closure=None)
        if q["count"]:
            a=runs[q["seat"],q["seq"]]
            q["closure"]=take(a["close"],"actions")
            q["callbacks"]=a["callbacks"]
            q["action"]={k:v for k,v in a.items() if k not in ("legal","callbacks","returns","origin")}
            q["action"].update(firstCallback=a["callbacks"][0] if a["callbacks"] else None,
                               lastCallback=a["callbacks"][-1] if a["callbacks"] else None,
                               index=q["index"],count=q["count"],input=q["input"],rank=q["rank"],choice=q["choice"])
            if a["receivedAt"]:
                q["nextInput"]=a["receivedAt"]+1
    return decisions,list(runs.values()),cache


def audit(folder, manifest, pin, model):
    spec=decode(pinned(manifest,pin),"manifest")
    j=spec["journal"]
    test(re.fullmatch("[a-zA-Z0-9]+",j) and folder.is_dir() and not folder.is_symlink()
         and not (folder/j).is_symlink() and spec["schema"]==VERSION,"manifest","journal")
    names=list(MAIN)+[j+"/"+x for x in RAW]
    test(set(spec["files"])==set(names),"manifest","allowlist")
    data={k:pinned(folder/k,spec["files"][k]) for k in names}
    jobs,src,fz,r,s=[decode(data[k],k) for k in MAIN]
    game=spec["episode"]
    pid,ids=spec["pid"],spec["actors"]
    test(type(pid) is int and pid>0 and len(ids)==len(set(ids))==3 and
         all(type(x) is int and x>0 for x in ids) and game and not game.startswith(("p111-","p112-")),
         "manifest","identity")
    test(type(jobs) is list and len(jobs)==1,"jobs","single")
    test(type(spec["seed"]) is int and type(game) is str and type(src) is dict and
         type(fz) is dict and "base" in src and "base" in fz, "manifest","identity")
    fields(jobs[0],dict(episode=game,lifeRule=RULE,mode="N",seed=spec["seed"]),"jobs","identity")
    for key in ("opening","geometry"):
        test(type(spec[key]) is str and spec[key],"manifest",key)
        if key in jobs[0]:
            equal(jobs[0][key],spec[key],"jobs."+key,"identity")
    fake=spec["origin"]=="handwritten"
    test(fake or spec["origin"]=="native-development","manifest","source")
    test(fake==game.startswith("fixture-") and type(src) is dict and src["base"]==fz["base"]
         and fz["fixture"] is fake and r["source"]==("fixture-only" if fake else "native-development")
         and s["status"]==("FIXTURE_ONLY" if fake else "PASS")
         and (fake or (src.get("scope")!="synthetic-only" and j!="fixture")),"source","source-class")
    test(s["trainingEligible"] is False and r["trainable"] is False,"receipt","permission")
    fields(fz,dict(seed=spec["seed"],model=MODEL,state=STATE,cursor=160),"freeze","anchor")
    for name in ("jobs.json","source.json"):
        equal(fz["files"][name],spec["files"][name],"freeze."+name,"frozen-source")
    fields(r,dict(schema="ordered-six-episode/2",episode=game,seed=110,pid=pid,actors=ids,
                  columns=COLS,initialCursor=160,checkpoint=STATE,model=MODEL),"episode","anchor")
    fields(s,dict(episode=game,record=digest(r),freeze=spec["files"]["freeze.json"]),"receipt","binding")
    fields(s["result"],dict(pid=pid,ids=ids),"receipt.result","identity")
    test(not (set(r)|set(s)) & {"reward","rewards","terminal","returns","labels","teamReward"},
         "episode","duplicate-reward")
    test(set(r)==set("schema episode pid actors seed columns model checkpoint initialCursor nextCursor requests source trainable evidence verdict deaths".split()),"episode","record-fields")
    logs=[]
    for name in RAW:
        b=data[j+"/"+name]
        test(sha(b)==s["raw"][name]==r["evidence"][name],name,"digest")
        logs.append([decode(row,f"{name}:{n}") for n,row in enumerate(b.splitlines(),1)])
    events,raw=logs
    test(events[0]["data"]["fixture"] is fake,"events:1","source-class")
    v,deaths,consumed,gone=life(events,game,pid,ids)
    dec,actions,cache=journal(raw,events,game,ids,spec,model,v,deaths,consumed)
    equal(r["verdict"],v,"episode.verdict","first-terminal")
    equal(r["deaths"],deaths,"episode.deaths","death-coverage")
    test(len(r["requests"])==len(dec),"episode.requests","request-coverage")
    equal(r["nextCursor"],160+len(dec),"episode.nextCursor","cursor")
    if "updates" in s:
        equal(s["updates"],0,"receipt.updates","permission")
    if "states" in s["result"]:
        fields(s["result"]["states"],dict(ticks=v["ticks"],win=v["win"],terminal=True),
               "receipt.result.states","first-terminal")
    terms=[]
    for n,(q,record) in enumerate(zip(dec,r["requests"])):
        at=f"episode.requests[{n}]"
        for part in (q,record,q["action"] or {},record["action"] or {}):
            test(not set(part)&{"reward","returns","labels","teamReward","rewards"},at,"duplicate-reward")
        fields(record,{k:x for k,x in q.items() if k!="action"},at,"request-binding")
        if q["action"] is None:
            equal(record["action"],None,at+".action","empty-execution")
            test(record["feedbackChain"] is False and "nextInput" not in record,at,"phantom-feedback")
        else:
            fields(record["action"],q["action"],at+".action","action-binding")
            sent=q["action"]["issued"] is not None
            valid=q["pg"] and sent and q["closure"]["outcome"]!="censored"
            fields(record["action"],dict(valid=valid,reason=q["closure"]["reason"],original=q["original"]),at,"action-binding")
            if q["action"]["receivedAt"] is not None:
                test(record["feedbackChain"] is bool(valid and record["action"].get("successor")),at,"feedback-chain")
            if q["action"]["receivedAt"] is None:
                test(record.get("feedbackChain") is False and "nextInput" not in record,at,"phantom-feedback")
        rows=[x["values"] for x in q["packet"]["rows"]]
        g=grad(model,rows,q["index"])
        terms.append(dict(seat=q["seat"],frame=q["frame"],call=q["call"],seq=q["seq"],ticket=q["ticket"],
            line=q["neural"]-1,input=q["input"],counter=q["counter"],mask=q["mask"],rows=rows,
            index=q["index"],draw=q["draw"],p=q["probability"],gradient=g,action=q["action"],
            previousSeq=q["previous"]["seq"] if q["previous"] else None))
    reward=1 if v["win"] else -1
    vec=[reward*math.fsum(x["gradient"][i] for x in terms) for i in range(64)]
    return dict(schema=VERSION,manifest=pin,origin=spec["origin"],episode=game,pid=pid,actors=ids,
                start=160,nextCursor=160+len(terms),requests=terms,actions=actions,cache=cache,
                deaths=deaths,removed=gone,verdict=v,teamReward=reward,denominator=1,
                feedback="SIGNAL" if any(vec) else "SKIP_NO_SIGNAL",gradient=vec,
                authorized=False,trainable=False,updates=0)


def check(folder, manifest, pin, model):
    try:
        return audit(folder,manifest,pin,model)
    except (KeyError,IndexError,TypeError,OverflowError,ValueError) as e:
        if isinstance(e,Reject):
            raise
        raise Reject("input",type(e).__name__+":"+str(e)[:80]) from None


if __name__=="__main__":
    a=argparse.ArgumentParser()
    a.add_argument("--folder",required=True,type=Path)
    a.add_argument("--manifest",required=True,type=Path)
    a.add_argument("--sha256",required=True)
    a.add_argument("--policy110",type=Path,default=POLICY)
    args=a.parse_args()
    try:
        result=check(args.folder,args.manifest,args.sha256,snapshot(args.policy110))
    except Reject as err:
        print(enc(dict(rejected=err.reason,at=err.where)).decode(),end="")
        raise SystemExit(1)
    print(enc(result).decode(),end="")
