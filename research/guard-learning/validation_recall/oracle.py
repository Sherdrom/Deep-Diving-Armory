"""Independent scalar reference for the offline location-history experiment."""
import math
from pathlib import Path
import sys
from dataclasses import dataclass

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"validation_modules"))
from math_reader import CHILD, PARENT, pinned, weights, score, proposal
from reference import strict, require, finite, model, forward, mean, domain

ARCH = "f25ef4f84688b48775ba8d70813c67d629721e79417d33782402a3e88a74e79a"
DESIGN = "80ff876d245ffa8d55e696fc835ee0d95c412fa38ffa620f2a52a111716c61bf"


def parents():
    arch = strict(pinned((ROOT/"intent_recall/architecture.json").read_bytes(), ARCH))
    pinned((ROOT/"intent_recall/DESIGN.md").read_bytes(), DESIGN)
    require((arch["parent"],arch["modules"])==(PARENT,CHILD),"contract")
    return (model((ROOT/"intent_graph/model.json").read_bytes(),PARENT),
            weights(strict(pinned((ROOT/"intent_modules/model.json").read_bytes(),CHILD))))


def projection(data, pin):
    cfg = strict(pinned(data,pin))
    matrix = cfg.pop("projection")
    require(cfg == dict(schema="patrol-recall/1", origin="synthetic-recall/1", parent=PARENT,
                        modules=CHILD, columns=["remaining","remainingWhenCovered"]), "projection ABI")
    require(type(matrix) is list and len(matrix)==32 and all(type(r) is list and len(r)==2
            and all(finite(x) and abs(x)<=32 for x in r) for r in matrix),"projection weights")
    return matrix


@dataclass(frozen=True)
class Observation:
    now: float
    rooms: tuple
    here: int
    visits: tuple
    signal: tuple = None  # goal, age, confirmed, covered


def history(prefix, current):
    """Replay strictly committed views. Use an event log, not the candidate's memory implementation."""
    latest = {}
    clock = 0
    for view in (*prefix,current):
        t, ids, here, own, cue = view.now, view.rooms, view.here, view.visits, view.signal
        require(finite(t) and t>=clock,"clock")
        clock = t
        require(type(here) is int and here in ids and len(own)==len(ids)==len(set(ids)) and
                all(type(i) is int and i>0 for i in ids),"graph")
        require(all(a is None or finite(a) and a>=0 for a in own),"age")
        reached = {i:t-a for i,a in zip(ids,own) if a is not None}
        reached[here] = t

        def valid(room, when):
            return (room in ids and 0<=t-when<4 and
                    (room not in reached or reached[room] < when-1e-5))

        latest = {i:stamp for i,stamp in latest.items() if valid(i,stamp[0])}
        if cue:
            room,age,confirmed,covered = cue
            require(type(room) is int and room>0 and finite(age) and age>=0 and
                    type(confirmed) is type(covered) is bool, "signal")
        rows = []
        for i in ids:
            if i not in latest or (cue and i==room and age<4):
                rows.append((0.,0.))
            else:
                when,shared = latest[i]
                remaining = 1-(t-when)*0.25
                rows.append((remaining,remaining if shared else 0.))
        if cue and confirmed and age<4 and valid(room,t-age):
            if room not in latest or t-age>latest[room][0]+1e-5:
                latest[room] = t-age,covered
    return rows


def restrict(o, rows, has_mask=True):
    """Read mask for this decision only. Never update the stored prefix here."""
    ids, scene, x = o["ids"], o["scene"], o["x"]
    require(len(rows)==len(ids)==len(x) and all(0<=a<=1 and b in (0,a) for a,b in rows),"recall rows")
    require(sum(r[9] for r in x)==scene[0] and sum(r[10] for r in x)==scene[10],"flag mismatch")
    allowed = {i for i,bit in zip(o["legal"],o["mask"]) if bit} if has_mask else set()
    if scene[0] or scene[8] or scene[10] or len(allowed)<2:
        return [(0.,0.)]*len(ids)
    distance, _ = domain(ids,o["links"],o["at"])
    return [row if room in allowed and distance.get(i,0)>0 and not (x[i][5] and x[i][4]<1)
            else (0.,0.) for i,(room,row) in enumerate(zip(ids,rows))]


def scalar(w, o, state, matrix, rows):
    base = forward(w,o,state)
    ids, x, links, at, goal = (o[k] for k in ("ids","x","links","at","goal"))
    reg = sorted(domain(ids,links,at)[0])
    require(len(rows)==len(ids),"recall width")

    pre = []
    def layer(name, inputs, add=None, linear=False):
        y = []
        if add is not None:
            pre.append([])
        for i,params in enumerate(w[name]):
            require(len(params)==len(inputs)+1, "layer shape")
            u = math.fsum(a*b for a,b in zip(params,inputs+[1.]))
            if add is not None:
                pre[-1].append(u)
                u += add[i]
            y.append(u if linear else math.tanh(u))
        return y

    context = layer("graphContext",base["encoder"])
    nodes = [v+context for v in x]
    offsets = [[p*a+q*b for p,q in matrix] for a,b in rows]
    for key in ("neighbor1","neighbor2"):
        new = []
        for i,v in enumerate(nodes):
            inputs = v+mean([nodes[n] for n in links[i]],len(v))
            new.append(layer(key,inputs,offsets[i] if key=="neighbor1" else None))
        nodes = new
        if key=="neighbor1":
            first = nodes
    fused = layer("fusion",base["after"]+nodes[at]+mean([nodes[n] for n in reg],32)+
                  (nodes[goal] if goal is not None else [0.]*32))
    value = layer("value",layer("critic",fused),linear=True)[0]
    def evaluate(i):
        features = fused+nodes[i]+x[i]+[float(i==goal), 0. if i==goal else x[i][10]]
        return layer("score",layer("actor",features),linear=True)[0]
    scores = [evaluate(i) for i in range(len(ids))]
    candidates = [ids.index(n) for n,ok in zip(o["legal"],o["mask"]) if ok]
    if goal is not None:
        candidates.insert(0,goal)
    target = max(candidates,key=scores.__getitem__) if candidates else None
    result = dict(encoded=base["encoder"],u=pre,offsets=offsets,first=first,nodes=nodes,fused=fused,after=base["after"],value=value,
                  allScores=scores,goal=None if target is None else ids[target])
    if not any(any(r) for r in offsets):
        require(all(base[k]==result[k] for k in ("nodes","fused","after","value","allScores","goal")),
                "nonzero baseline drift")
    return result


def module_scores(heads, o, result, local):
    require(result["goal"] is not None,"missing selected node")
    selected = result["nodes"][o["ids"].index(result["goal"])]
    out = {}
    for name, features in local.items():
        scores = [score(heads[name],result["fused"],selected,row) for row in features]
        out[name] = scores, proposal(name,scores if name=="space" else scores[0])
    return out
